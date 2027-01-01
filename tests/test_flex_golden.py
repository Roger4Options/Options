"""
Golden-file regression suite against a realistic anonymised IBKR EU (PLN base) Flex XML statement.

Exercises the full pipeline (XML parser -> combo grouper -> strategy classifier -> reconciler ->
portfolio journal -> PIT-38 tax summary -> strict idempotency) against real-world IBKR EU quirks.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from options_lab.app.journal import compute_pit38_summary, compute_portfolio_analytics
from options_lab.broker.ibkr_flex_parser import parse_flex_statement_xml
from options_lab.broker.reconcile import apply_flex_reconciliation, preview_flex_reconciliation
from options_lab.portfolio.positions import load_positions

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "flex_real" / "ibkr_eu_pln_anonymised.xml"


class TestFlexGoldenEUStatement(unittest.TestCase):
    def test_golden_eu_statement_end_to_end_invariants(self) -> None:
        xml_text = FIXTURE_PATH.read_text(encoding="utf-8")
        snap = parse_flex_statement_xml(xml_text)

        # 1. Account masking & zero raw account leakage across warnings/payload
        self.assertEqual(snap["masked_account_id"], "U***411")
        self.assertNotIn("U0000411", " ".join(snap["warnings"]))
        self.assertEqual(snap["base_currency"], "PLN")
        self.assertAlmostEqual(snap["net_liquidation_base"], 78000.0, places=2)
        self.assertAlmostEqual(snap["usd_to_base_fx"], 4.0, places=4)

        # 2. Multi-currency cash (BASE_SUMMARY excluded; PLN, EUR, USD preserved)
        ccys = {c["currency"]: c["ending_cash"] for c in snap["cash_balances"]}
        self.assertEqual(set(ccys.keys()), {"PLN", "EUR", "USD"})
        self.assertAlmostEqual(ccys["EUR"], 2000.0, places=2)

        # 3. NAV history & deposits separation
        nav_sum = snap.get("nav_summary")
        self.assertIsNotNone(nav_sum)
        assert nav_sum is not None
        self.assertTrue(nav_sum["has_deposit_data"])
        self.assertAlmostEqual(nav_sum["net_deposits_base"], 37000.0, places=2)
        self.assertAlmostEqual(nav_sum["value_change_base"], 20000.0, places=2)

        # 4. Open positions: SUMMARY + LOT deduplicated cleanly (1 MCD spread + XEON + IB01 = 3)
        open_by_sym = {p["symbol"]: p for p in snap["positions"]}
        self.assertEqual(set(open_by_sym.keys()), {"MCD", "XEON", "IB01"})
        self.assertEqual(open_by_sym["MCD"]["open_date"], "2026-12-09")
        self.assertEqual(open_by_sym["MCD"]["instrument"], "option_spread")
        self.assertAlmostEqual(open_by_sym["MCD"]["cost_basis_usd"], 422.0, places=2)
        self.assertAlmostEqual(open_by_sym["MCD"]["unrealized_pnl_usd"], -72.0, places=2)
        self.assertEqual(open_by_sym["XEON"]["inferred_sleeve"], "haa")
        self.assertEqual(open_by_sym["XEON"]["instrument"], "etf_ucits")
        self.assertEqual(open_by_sym["IB01"]["inferred_sleeve"], "haa")

        # 5. Closed trades: all 5 LOD types deduplicated -> 5 distinct closed trades
        closed_by_sym = {t["symbol"]: t for t in snap["closed_trades"]}
        self.assertEqual(set(closed_by_sym.keys()), {"QQQ", "XSP", "SOXX", "RUT", "MES"})
        self.assertEqual(closed_by_sym["XSP"]["inferred_sleeve"], "timeflies")
        self.assertEqual(closed_by_sym["XSP"]["instrument"], "option_combo")
        self.assertEqual(closed_by_sym["SOXX"]["inferred_sleeve"], "jdb")
        self.assertEqual(closed_by_sym["SOXX"]["instrument"], "option_combo")
        self.assertEqual(closed_by_sym["RUT"]["inferred_sleeve"], "timeflies")
        self.assertEqual(closed_by_sym["RUT"]["instrument"], "option_5leg")

        # 6. Reconcile into positions.json and verify journal, tax, and idempotency invariants
        with tempfile.TemporaryDirectory() as tmp:
            pos_path = Path(tmp) / "positions.json"
            apply_flex_reconciliation(pos_path, snap)
            all_pos = load_positions(pos_path)
            closed_pos = {p.symbol: p for p in all_pos if p.status == "closed"}

            # Never fabricate risk == abs(pnl) and never mislabel 4-leg combos as Jade Lizard
            for sym, p in closed_pos.items():
                self.assertNotEqual(p.sleeve, "jade_lizard", f"False jade_lizard on {sym}")
                self.assertNotEqual(p.instrument, "option_4leg", f"False option_4leg on {sym}")
                pnl_abs = abs(float(p.realized_pnl_usd or 0.0))
                if pnl_abs > 1.0:
                    self.assertGreater(abs(p.risk_usd - pnl_abs), 0.1, f"Bogus risk == |pnl| on {sym}")

            # QQQ debit spread retains exact $800 opening debit and true +40.4% return
            self.assertAlmostEqual(closed_pos["QQQ"].buying_power_usd, 800.0, places=2)
            self.assertAlmostEqual(closed_pos["QQQ"].risk_usd, 800.0, places=2)
            self.assertAlmostEqual(closed_pos["QQQ"].realized_pnl_usd or 0.0, 323.0, places=2)
            # RUT 5-leg TimeFlies round-trip merges all 10 fills into 1 closed trade (+$3.32 net)
            self.assertAlmostEqual(closed_pos["RUT"].realized_pnl_usd or 0.0, 3.32, places=2)
            self.assertEqual(closed_pos["RUT"].risk_usd, 0.0)
            # MES future has CME margin BP and 0 unknown stop-loss risk
            self.assertGreater(closed_pos["MES"].buying_power_usd, 1000.0)
            self.assertEqual(closed_pos["MES"].risk_usd, 0.0)

            # Journal Avg R only averages known-risk trades (QQQ: +323/800 = +0.40R)
            jrn = compute_portfolio_analytics(all_pos, {}, initial_capital=19500.0)
            self.assertEqual(jrn["closed_count"], 5)
            self.assertAlmostEqual(jrn["avg_r"], 0.40, places=2)

            # PIT-38 Belka tax summary aggregates all 5 taxable 2026 trades cleanly
            tax = compute_pit38_summary(all_pos)
            self.assertEqual(tax["2026"]["taxable_trades"], 5)
            self.assertGreater(tax["2026"]["taxable_pnl_pln"], 0.0)

            # Strict idempotency: second preview reports ZERO pending changes
            diff2 = preview_flex_reconciliation(snap, all_pos)
            total_diff = (
                len(diff2["new_open_positions"])
                + len(diff2["updated_open_positions"])
                + len(diff2["closed_open_positions"])
                + len(diff2["new_closed_trades"])
            )
            self.assertEqual(total_diff, 0, f"Non-idempotent second preview: {diff2}")

    def test_read_time_lifecycle_derives_open_and_completed_from_positions_json(self) -> None:
        from options_lab.core.types import SignalRecordDict
        from options_lab.portfolio.lifecycle import derive_signal_lifecycle, project_signals_with_positions
        from options_lab.portfolio.positions import Position

        mcd_open = Position(
            id="JDB-2026-12-09-MCD-IBKR",
            sleeve="jdb",
            status="open",
            symbol="MCD",
            category="IBKR_OPT",
            instrument="option_spread",
            direction="short",
            qty=1,
            entry_date="2026-12-09",
            buying_power_usd=422.0,
            risk_usd=422.0,
            source="ibkr_flex",
        )
        rut_closed = Position(
            id="TF-2026-12-31-^RUT",
            sleeve="timeflies",
            status="closed",
            symbol="^RUT",
            category="TimeFlies_Income",
            instrument="option_5leg",
            direction="neutral",
            qty=1,
            entry_date="2026-12-31",
            exit_date="2026-12-31",
            buying_power_usd=1359.0,
            risk_usd=245.0,
            realized_pnl_usd=3.32,
            source="ibkr_flex",
        )
        base_sig: SignalRecordDict = {
            "signal_key": "small_20k:jdb:MCD:W:2026-12-04:C2_FIB50_SHORT",
            "profile": "small_20k",
            "sleeve": "jdb",
            "symbol": "MCD",
            "category": "Quality_Multiple_Risk",
            "timeframe": "W",
            "setup_type": "C2_FIB50_SHORT",
            "direction": "short",
            "tier": "TIER1",
            "score": 85,
            "trigger_price": 285.0,
            "stop_price": 300.0,
            "target_price": 240.0,
            "k1_price": 265.0,
            "last_price": 282.0,
            "day_high": 284.0,
            "day_low": 280.0,
            "distance_pct": 1.0,
            "state": "APPROACHING",
            "notified_state": "",
            "execution_summary": "",
            "wait_note": "",
            "payload": {},
            "created_at": "2026-12-05T10:00:00",
            "updated_at": "2026-12-05T10:00:00",
        }
        tf_sig: SignalRecordDict = base_sig.copy()
        tf_sig.update(
            {
                "signal_key": "small_20k:timeflies:^RUT:2027-01-08:TIMEFLIES_5LEG",
                "sleeve": "timeflies",
                "symbol": "^RUT",
                "direction": "neutral",
                "state": "ARMED",
                "payload": {"front_expiry": "2027-01-08"},
            }
        )
        self.assertEqual(derive_signal_lifecycle(base_sig, [mcd_open, rut_closed]), "OPEN")
        self.assertEqual(derive_signal_lifecycle(tf_sig, [mcd_open, rut_closed]), "CYCLE_DONE")
        projected = project_signals_with_positions([base_sig, tf_sig], [mcd_open, rut_closed])
        # Both IBKR-open MCD and closed-cycle ^RUT project to FILLED without mutating SQLite!
        self.assertEqual(projected[0]["state"], "FILLED")
        self.assertEqual(projected[1]["state"], "FILLED")
        # Original input dicts are untouched (pure read-time projection)
        self.assertEqual(base_sig["state"], "APPROACHING")
        self.assertEqual(tf_sig["state"], "ARMED")


if __name__ == "__main__":
    unittest.main()
