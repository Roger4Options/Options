"""Tests for SPY beta-weighted risk, 4-scenario stress preview, quote calibration, and Phase B calibration."""

from __future__ import annotations

import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from options_lab.app.journal import compute_directional_exposure  # noqa: E402
from options_lab.broker.quote_calibration import (  # noqa: E402
    record_quote_calibration,
    summarize_quote_calibration,
)
from options_lab.broker.types import LiveChainQuoteResultDict  # noqa: E402
from options_lab.portfolio.calibration import (  # noqa: E402
    compute_model_calibration,
    compute_portfolio_stress,
)
from options_lab.portfolio.positions import Position  # noqa: E402


class TestCalibrationAndStress(unittest.TestCase):
    def test_portfolio_stress_respects_defined_risk_and_beta_weighting(self) -> None:
        positions = [
            Position(
                id="JDB-1-QQQ",
                sleeve="jdb",
                status="open",
                symbol="QQQ",
                category="US_Indices",
                instrument="option_spread",
                direction="short",
                qty=1,
                entry_date="2026-12-01",
                buying_power_usd=1000.0,
                risk_usd=1000.0,
            ),
            Position(
                id="HAA-1-IB01",
                sleeve="haa",
                status="open",
                symbol="IB01",
                category="HAA_Collateral",
                instrument="etf_ucits",
                direction="long",
                qty=10,
                entry_date="2026-12-01",
                buying_power_usd=10_000.0,
                risk_usd=1500.0,
            ),
            Position(
                id="JL-1-XSP",
                sleeve="jade_lizard",
                status="open",
                symbol="XSP",
                category="Jade_Lizard",
                instrument="option_4leg",
                direction="neutral",
                qty=1,
                entry_date="2026-12-15",
                buying_power_usd=800.0,
                risk_usd=400.0,
            ),
        ]
        exp = compute_directional_exposure(positions, jdb_capital=17_000.0)
        self.assertEqual(exp["beta_weighted_direction"], "SHORT")
        self.assertEqual(exp["beta_weighted_net_risk_usd"], -1000.0)

        # Inject empirical betas & current open mark (-$400 unrealized on QQQ -> max remaining loss = -$600)
        exp["position_correlations"] = [
            {
                "symbol": "QQQ",
                "direction": "SHORT",
                "risk_usd": 1000.0,
                "corr_spy": 0.94,
                "beta_spy": 1.45,
                "max_peer_corr": None,
                "max_peer_symbol": None,
                "is_correlated": True,
                "method": "empirical_252d",
            }
        ]
        marks = {
            "JDB-1-QQQ": {
                "live_price": 680.0,
                "unrealized_pnl_usd": -400.0,
                "unrealized_r": -0.4,
                "unrealized_bp_pct": -40.0,
                "underlying_move_pct": 5.0,
                "is_estimate": False,
                "mark_note": "exact",
                "max_profit_usd": 3000.0,
                "max_rr": 3.0,
                "max_return_bp_pct": 300.0,
                "max_potential_note": "",
                "dte": 150,
                "days_to_exit": 150,
                "dte_label": "150d",
                "quick_tp_50": {"triggered": False, "badge": None, "note": None},
            }
        }
        scenarios = compute_portfolio_stress(positions, marks, exp, account_usd=20_000.0)
        self.assertEqual(len(scenarios), 4)
        by_id = {s["id"]: s for s in scenarios}
        # Crash (-10%): short QQQ profits strongly (outweighing XSP put spread downside)
        self.assertGreater(by_id["crash_10"]["pnl_usd"], 800.0)
        # Squeeze (+10%): QQQ defined loss strictly capped at -$600 remaining risk; JL has zero upside loss!
        self.assertGreaterEqual(by_id["squeeze_10"]["pnl_usd"], -600.0)
        self.assertIn("QQQ", by_id["crash_10"]["dominant_driver"])

    def test_option_spread_stress_uses_bs_strikes_and_dte_not_expiry_max(self) -> None:
        # OTM Bear Put Spread (QQQ 600P/540P @ spot 678, 170 DTE, currently worth $731 -> -$679 unrealized)
        pos = Position(
            id="JDB-QQQ-OTM",
            sleeve="jdb",
            status="open",
            symbol="QQQ",
            category="US_Indices",
            instrument="option_spread",
            direction="short",
            qty=1,
            entry_date="2026-12-10",
            buying_power_usd=1410.0,
            risk_usd=1410.0,
            entry_price=631.5,
            exit_by_date="2027-06-17",
            notes="QQQ 2027-06-17 Bear Put Spread 600P/540P",
        )
        exp = compute_directional_exposure([pos], jdb_capital=17_000.0)
        exp["position_correlations"] = [
            {
                "symbol": "QQQ",
                "direction": "SHORT",
                "risk_usd": 1410.0,
                "corr_spy": 0.94,
                "beta_spy": 1.45,
                "max_peer_corr": None,
                "max_peer_symbol": None,
                "is_correlated": True,
                "method": "empirical_252d",
            }
        ]
        marks = {
            "JDB-QQQ-OTM": {
                "live_price": 678.7,
                "unrealized_pnl_usd": -679.0,
                "unrealized_r": -0.48,
                "unrealized_bp_pct": -48.2,
                "underlying_move_pct": 7.5,
                "is_estimate": False,
                "mark_note": "Flex",
                "max_profit_usd": 4590.0,
                "max_rr": 3.3,
                "max_return_bp_pct": 325.0,
                "max_potential_note": "",
                "dte": 170,
                "days_to_exit": 170,
                "dte_label": "170d",
                "quick_tp_50": {"triggered": False, "badge": None, "note": None},
            }
        }
        by_id = {s["id"]: s for s in compute_portfolio_stress([pos], marks, exp, account_usd=20_000.0)}
        # On SPY -10% (QQQ -14.5% -> ~580 with 170 DTE remaining), instant BS gain must be realistic (~$1,500-$2,800),
        # NEVER close to full expiry max gain ($5,269)
        self.assertGreater(by_id["crash_10"]["pnl_usd"], 1200.0)
        self.assertLess(by_id["crash_10"]["pnl_usd"], 3200.0)
        # On SPY -5% (QQQ ~629, still OTM above 600P), instant BS gain must be modest (<$1,500)
        self.assertGreater(by_id["pullback_5"]["pnl_usd"], 400.0)
        self.assertLess(by_id["pullback_5"]["pnl_usd"], 1500.0)
        # On SPY +10%, loss strictly capped at remaining value (-$731)
        self.assertLess(by_id["squeeze_10"]["pnl_usd"], -300.0)
        self.assertGreaterEqual(by_id["squeeze_10"]["pnl_usd"], -731.0)

    def test_quote_calibration_recorder_ignores_bs_and_summarizes_live(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cal_path = Path(tmp) / "quote_calibration.jsonl"
            bs_chain: LiveChainQuoteResultDict = {
                "connected": False,
                "account_mode": "OFFLINE",
                "pricing_source": "bs_estimate",
                "symbol": "XSP",
                "strategy": "jade_lizard",
                "underlying_spot": 730.0,
                "price_kind": "credit",
                "net_mid": 2.1,
                "net_worst": 1.9,
                "net_greeks": {"delta": 1.0, "gamma": 0.0, "theta": 10.0, "vega": -5.0},
                "liquidity_ok": True,
                "oi_ok": True,
                "strategy_checks": {},
                "legs": [],
                "warnings": [],
            }
            self.assertIsNone(record_quote_calibration(cal_path, bs_chain, today=dt.date(2026, 12, 29)))

            # Live IBKR chain missing Bid/Ask (e.g. Error 10197 competing session) must NOT be logged
            empty_live: LiveChainQuoteResultDict = {
                **bs_chain,
                "connected": True,
                "account_mode": "PAPER",
                "pricing_source": "ibkr_delayed",
                "net_mid": 0.0,
                "net_worst": 0.0,
                "legs": [
                    {
                        "symbol": "RUT",
                        "con_id": 1,
                        "expiry": "2027-01-08",
                        "strike": 2705.0,
                        "right": "C",
                        "action": "BUY",
                        "qty": 1,
                        "label": "Long 2705C",
                        "bid": None,
                        "ask": None,
                        "mid": None,
                        "last": None,
                        "iv_pct": None,
                        "delta": None,
                        "gamma": None,
                        "theta": None,
                        "vega": None,
                        "open_interest": None,
                        "volume": None,
                        "half_spread_pct": None,
                        "liquidity_ok": False,
                        "oi_ok": True,
                        "pricing_source": "ibkr_delayed",
                        "warnings": [],
                    }
                ],
            }
            self.assertIsNone(record_quote_calibration(cal_path, empty_live, today=dt.date(2026, 12, 29)))

            live_chain: LiveChainQuoteResultDict = {
                **bs_chain,
                "connected": True,
                "account_mode": "PAPER",
                "pricing_source": "ibkr_delayed",
                "net_mid": 2.25,
                "net_worst": 2.05,
                "legs": [
                    {
                        "symbol": "XSP",
                        "con_id": 1,
                        "expiry": "2027-01-22",
                        "strike": 720.0,
                        "right": "P",
                        "action": "SELL",
                        "qty": 1,
                        "label": "Short 720P",
                        "bid": 4.0,
                        "ask": 4.2,
                        "mid": 4.1,
                        "last": 4.1,
                        "iv_pct": 16.0,
                        "delta": -0.25,
                        "gamma": 0.01,
                        "theta": -0.08,
                        "vega": 0.15,
                        "open_interest": 250,
                        "volume": 50,
                        "half_spread_pct": 2.44,
                        "liquidity_ok": True,
                        "oi_ok": True,
                        "pricing_source": "ibkr_delayed",
                        "warnings": [],
                    },
                    {
                        "symbol": "XSP",
                        "con_id": 2,
                        "expiry": "2027-01-22",
                        "strike": 705.0,
                        "right": "P",
                        "action": "BUY",
                        "qty": 1,
                        "label": "Long 705P",
                        "bid": 1.8,
                        "ask": 1.9,
                        "mid": 1.85,
                        "last": 1.85,
                        "iv_pct": 16.0,
                        "delta": -0.10,
                        "gamma": 0.005,
                        "theta": -0.04,
                        "vega": 0.08,
                        "open_interest": 180,
                        "volume": 20,
                        "half_spread_pct": 2.70,
                        "liquidity_ok": True,
                        "oi_ok": True,
                        "pricing_source": "ibkr_delayed",
                        "warnings": [],
                    },
                ],
            }
            rec = record_quote_calibration(cal_path, live_chain, today=dt.date(2026, 12, 29))
            self.assertIsNotNone(rec)
            summary = summarize_quote_calibration(cal_path)
            self.assertEqual(summary["total_samples"], 1)
            self.assertEqual(summary["by_strategy"][0]["strategy"], "jade_lizard")
            self.assertEqual(summary["by_strategy"][0]["avg_worst_slippage_usd"], 20.0)
            self.assertEqual(summary["by_strategy"][0]["liquidity_ok_pct"], 100.0)

    def test_phase_b_model_calibration_gates_small_n_and_flags_drift_and_overrides(self) -> None:
        positions: list[Position] = []
        # 12 closed TimeFlies trades: only 3 wins / 9 losses (25% WR vs 71% model -> DRIFT_WATCH!)
        for i in range(12):
            win = i < 3
            positions.append(
                Position(
                    id=f"TF-{i}",
                    sleeve="timeflies",
                    status="closed",
                    symbol="^RUT",
                    category="TimeFlies_Income",
                    instrument="option_5leg",
                    direction="neutral",
                    qty=1,
                    entry_date="2026-10-01",
                    exit_date="2026-10-07",
                    buying_power_usd=650.0,
                    risk_usd=120.0,
                    realized_pnl_usd=65.0 if win else -110.0,
                    commission_usd=-15.0,
                    model_entry_cost_usd=630.0,
                    model_commission_est_usd=10.0,
                    rule_flags=["OVERRIDE_NEG_VRP"] if i >= 8 else [],
                )
            )
        # 3 closed JDB trades (n < 10 -> stays COLLECTING, zero false drift alert!)
        for i in range(3):
            positions.append(
                Position(
                    id=f"JDB-{i}",
                    sleeve="jdb",
                    status="closed",
                    symbol="QQQ",
                    category="US_Indices",
                    instrument="option_spread",
                    direction="short",
                    qty=1,
                    entry_date="2026-11-01",
                    exit_date="2026-11-20",
                    buying_power_usd=500.0,
                    risk_usd=500.0,
                    realized_pnl_usd=-500.0,
                )
            )
        cal = compute_model_calibration(positions)
        self.assertEqual(cal["total_closed_trades"], 15)
        by_slv = {s["sleeve"]: s for s in cal["sleeves"]}
        self.assertEqual(by_slv["timeflies"]["status"], "EARLY_SIGNAL")
        self.assertEqual(by_slv["timeflies"]["drift_flag"], "DRIFT_WATCH")
        self.assertEqual(by_slv["timeflies"]["avg_slippage_usd"], 20.0)
        self.assertEqual(by_slv["timeflies"]["avg_fee_usd"], 15.0)
        self.assertEqual(by_slv["jdb"]["status"], "COLLECTING")
        self.assertEqual(by_slv["jdb"]["drift_flag"], "COLLECTING")
        self.assertEqual(cal["discipline"]["override_trades"], 4)
        self.assertEqual(cal["discipline"]["override_pnl_usd"], -440.0)
        self.assertTrue(any("TimeFlies Income" in a for a in cal["advisories"]))
        self.assertTrue(any("commissions" in a for a in cal["advisories"]))


if __name__ == "__main__":
    unittest.main()
