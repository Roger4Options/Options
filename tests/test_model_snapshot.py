"""Tests for Phase A entry-time model expectation snapshots & rule adherence capture."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from options_lab.app.db import SignalDB  # noqa: E402
from options_lab.app.journal import compute_directional_exposure  # noqa: E402
from options_lab.app.web import SignalAppController  # noqa: E402
from options_lab.broker.reconcile import apply_flex_reconciliation  # noqa: E402
from options_lab.broker.types import BrokerSnapshotDict  # noqa: E402
from options_lab.portfolio.model_snapshot import (  # noqa: E402
    estimate_model_commission_usd,
    extract_manual_model_snapshot,
    extract_signal_model_snapshot,
    sanitize_rule_flags,
)
from options_lab.portfolio.positions import add_position, load_positions  # noqa: E402


class TestModelSnapshotPhaseA(unittest.TestCase):
    def test_position_roundtrip_and_legacy_backwards_compatibility(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pfile = Path(tmp) / "positions.json"
            # Legacy JSON without any model_* or rule_flags fields must load cleanly
            legacy = {
                "positions": [
                    {
                        "id": "JDB-2026-12-01-SPY",
                        "sleeve": "jdb",
                        "status": "open",
                        "symbol": "SPY",
                        "category": "US_Indices",
                        "instrument": "option_spread",
                        "direction": "short",
                        "qty": 1,
                        "entry_date": "2026-12-01",
                        "buying_power_usd": 500.0,
                        "risk_usd": 500.0,
                    }
                ]
            }
            pfile.write_text(json.dumps(legacy), encoding="utf-8")
            loaded = load_positions(pfile)
            self.assertEqual(len(loaded), 1)
            self.assertIsNone(loaded[0].model_entry_cost_usd)
            self.assertEqual(loaded[0].rule_flags, [])

            # New position with full Phase A fields persists & reloads cleanly
            pos = add_position(
                pfile,
                sleeve="jade_lizard",
                symbol="XSP",
                category="Jade_Lizard",
                instrument="option_4leg",
                direction="neutral",
                qty=1,
                buying_power_usd=804.0,
                risk_usd=400.0,
                model_entry_cost_usd=790.0,
                model_target_r=0.5,
                model_entry_iv_pct=15.4,
                model_entry_vrp_pts=-2.1,
                model_commission_est_usd=8.0,
                rule_flags=["OVERRIDE_NEG_VRP", "override_stand_down"],
            )
            self.assertEqual(pos.rule_flags, ["OVERRIDE_NEG_VRP", "OVERRIDE_STAND_DOWN"])
            reloaded = {p.id: p for p in load_positions(pfile)}[pos.id]
            self.assertEqual(reloaded.model_entry_cost_usd, 790.0)
            self.assertEqual(reloaded.model_target_r, 0.5)
            self.assertEqual(reloaded.model_entry_iv_pct, 15.4)
            self.assertEqual(reloaded.model_entry_vrp_pts, -2.1)
            self.assertEqual(reloaded.model_commission_est_usd, 8.0)
            self.assertEqual(reloaded.rule_flags, ["OVERRIDE_NEG_VRP", "OVERRIDE_STAND_DOWN"])

    def test_extract_signal_snapshot_and_rule_flags(self) -> None:
        self.assertEqual(sanitize_rule_flags(["good_flag", "bad flag;drop", 123, "GOOD_FLAG"]), ("GOOD_FLAG",))
        self.assertEqual(estimate_model_commission_usd("option_5leg", 2), 20.0)
        self.assertEqual(estimate_model_commission_usd("etf_ucits", 100), 4.0)

        # 1. Clean TimeFlies ENTRY_SIGNAL with negative VRP override
        tf_sig = {
            "sleeve": "timeflies",
            "symbol": "^RUT",
            "category": "TimeFlies_Income",
            "direction": "neutral",
            "state": "BLOCKED_NEG_VRP",
            "payload": {"deployed_bp_usd": 620.0, "atm_iv_pct": 19.3, "vrp_pts": -1.4},
        }
        tf_snap = extract_signal_model_snapshot(
            tf_sig, {}, instrument="option_5leg", qty=1, bp_usd=650.0, risk_usd=117.0
        )
        self.assertEqual(tf_snap["model_entry_cost_usd"], 620.0)
        self.assertEqual(tf_snap["model_target_r"], 0.56)
        self.assertEqual(tf_snap["model_entry_iv_pct"], 19.3)
        self.assertEqual(tf_snap["model_entry_vrp_pts"], -1.4)
        self.assertEqual(tf_snap["model_commission_est_usd"], 10.0)
        self.assertIn("OVERRIDE_NEG_VRP", tf_snap["rule_flags"])

        # 2. Pre-trigger JDB short that breaches correlation cap + zero recommended size
        with tempfile.TemporaryDirectory() as tmp:
            pfile = Path(tmp) / "positions.json"
            add_position(
                pfile,
                sleeve="jdb",
                symbol="QQQ",
                category="US_Indices",
                instrument="option_spread",
                direction="short",
                qty=1,
                buying_power_usd=1100.0,
                risk_usd=1100.0,
            )
            exp = compute_directional_exposure(load_positions(pfile), jdb_capital=17_000.0)
            jdb_sig = {
                "sleeve": "jdb",
                "symbol": "IWM",
                "category": "US_Indices",
                "direction": "short",
                "state": "APPROACHING",
                "trigger_price": 280.0,
                "stop_price": 290.0,
                "target_price": 220.0,
                "payload": {"recommended_qty": 0, "recommended_bp_usd": 510.0},
            }
            jdb_snap = extract_signal_model_snapshot(
                jdb_sig,
                {"rule_flags": ["custom_note", "invalid;flag"]},
                instrument="option_spread",
                qty=1,
                bp_usd=520.0,
                risk_usd=520.0,
                exposure=exp,
            )
            self.assertEqual(jdb_snap["model_entry_cost_usd"], 510.0)
            self.assertEqual(jdb_snap["model_commission_est_usd"], 4.0)
            self.assertEqual(
                jdb_snap["rule_flags"],
                ("CUSTOM_NOTE", "OVERRIDE_CORR_CAP", "OVERRIDE_SIZE_ZERO", "PRE_TRIGGER_ENTRY"),
            )

    def test_manual_and_controller_fills_plus_flex_snapshot_inheritance(self) -> None:
        snap = extract_manual_model_snapshot(
            {"model_entry_cost_usd": 800.0, "model_target_r": 0.48, "model_entry_iv_pct": 16.0, "model_entry_vrp_pts": -0.5, "rule_flags": ["OVERRIDE_STAND_DOWN"]},
            sleeve="jade_lizard",
            instrument="option_4leg",
            qty=1,
            bp_usd=800.0,
            risk_usd=400.0,
        )
        self.assertEqual(snap["model_commission_est_usd"], 8.0)
        self.assertEqual(snap["rule_flags"], ("OVERRIDE_NEG_VRP", "OVERRIDE_STAND_DOWN"))

        with tempfile.TemporaryDirectory() as tmp:
            pfile = Path(tmp) / "positions.json"
            db_path = Path(tmp) / "signals.db"
            db = SignalDB(db_path)
            db.upsert_armed_signal(
                {
                    "signal_key": "small_20k:jdb:NVDA:W:short",
                    "profile": "small_20k",
                    "sleeve": "jdb",
                    "symbol": "NVDA",
                    "category": "Semiconductors_AI",
                    "tier": "TIER1",
                    "setup_type": "C2_FIB_BOUNCE_SHORT",
                    "timeframe": "W",
                    "direction": "short",
                    "state": "ENTRY_SIGNAL",
                    "last_price": 150.0,
                    "trigger_price": 150.0,
                    "stop_price": 160.0,
                    "k1_price": 135.0,
                    "target_price": 90.0,
                    "distance_pct": 0.0,
                    "execution_summary": "Opts: Buy 150P / Sell 120P",
                    "wait_note": "",
                    "payload": {"recommended_qty": 1, "recommended_bp_usd": 480.0, "recommended_risk_usd": 480.0},
                }
            )
            ctrl = SignalAppController(
                root_dir=ROOT,
                profile_name="small_20k",
                db_path=db_path,
                positions_path=pfile,
            )
            fill_res = ctrl.mark_filled(
                "small_20k:jdb:NVDA:W:short",
                {"instrument": "option_spread", "qty": 1, "buying_power_usd": 510.0, "risk_usd": 510.0},
            )
            positions = load_positions(pfile)
            self.assertEqual(len(positions), 1)
            man = positions[0]
            self.assertEqual(man.id, fill_res["position_id"])
            self.assertEqual(man.model_entry_cost_usd, 480.0)
            self.assertEqual(man.model_commission_est_usd, 4.0)
            self.assertEqual(man.rule_flags, [])

            # Manual Strategy Board fill also captures model snapshot
            jl_res = ctrl.log_manual_position(
                {
                    "symbol": "XSP",
                    "sleeve": "jade_lizard",
                    "instrument": "option_4leg",
                    "direction": "neutral",
                    "qty": 1,
                    "buying_power_usd": 810.0,
                    "risk_usd": 405.0,
                    "model_entry_cost_usd": 795.0,
                    "model_target_r": 0.5,
                    "model_entry_iv_pct": 15.2,
                    "model_entry_vrp_pts": 1.8,
                    "rule_flags": [],
                }
            )
            jl_pos = {p.id: p for p in load_positions(pfile)}[jl_res["position_id"]]
            self.assertEqual(jl_pos.model_entry_cost_usd, 795.0)
            self.assertEqual(jl_pos.model_entry_vrp_pts, 1.8)
            self.assertEqual(jl_pos.rule_flags, [])

            # 1. Exact manual match (same symbol + instrument): Flex leaves manual record & its model snapshot untouched
            flex_snap: BrokerSnapshotDict = {
                "as_of": man.entry_date,
                "masked_account_id": "U***999",
                "base_currency": "USD",
                "net_liquidation_base": 20_000.0,
                "net_liquidation_usd": 20_000.0,
                "usd_to_base_fx": 1.0,
                "cash_balances": [],
                "positions": [
                    {
                        "broker_ref": "IBKR-CON:999001",
                        "symbol": "NVDA",
                        "asset_class": "OPT",
                        "inferred_sleeve": "jdb",
                        "instrument": "option_spread",
                        "direction": "short",
                        "qty": 1,
                        "open_date": man.entry_date,
                        "expiry": "2027-06-17",
                        "description": "NVDA 150P/120P",
                        "position_value_usd": 505.0,
                        "cost_basis_usd": 512.0,
                        "unrealized_pnl_usd": -7.0,
                        "has_unrealized_pnl": True,
                        "fx_rate_to_base": 1.0,
                    }
                ],
                "closed_trades": [],
                "warnings": [],
            }
            # 1. Exact manual match (same symbol + instrument): Flex links manual fill into IBKR Flex
            # while preserving its model expectation snapshot & Stop/K1/Target levels!
            diff1 = apply_flex_reconciliation(pfile, flex_snap)
            self.assertEqual(diff1["new_open_positions"], [])
            linked_nvda = next(p for p in load_positions(pfile) if p.id == man.id)
            self.assertEqual(linked_nvda.source, "ibkr_flex")
            self.assertEqual(linked_nvda.broker_ref, "IBKR-CON:999001")
            self.assertEqual(linked_nvda.model_entry_cost_usd, 480.0)
            self.assertEqual(linked_nvda.model_commission_est_usd, 4.0)
            self.assertEqual(linked_nvda.stop_price, 160.0)
            self.assertEqual(linked_nvda.k1_price, 135.0)
            self.assertEqual(linked_nvda.target_price, 90.0)
            self.assertAlmostEqual(linked_nvda.broker_unrealized_pnl_usd or 0.0, -7.0, places=2)

            # 2. Separate unlinked manual XSP Jade Lizard: a new IBKR position on different contract inherits snapshot
            flex_snap_xsp: BrokerSnapshotDict = {
                **flex_snap,
                "positions": [
                    *flex_snap["positions"],
                    {
                        "broker_ref": "IBKR-CON:999002",
                        "symbol": "XSP",
                        "asset_class": "STK",
                        "inferred_sleeve": "jade_lizard",
                        "instrument": "linear_shares",
                        "direction": "neutral",
                        "qty": 2,
                        "open_date": jl_pos.entry_date,
                        "expiry": "",
                        "description": "XSP Separate Contract",
                        "position_value_usd": 820.0,
                        "cost_basis_usd": 810.0,
                        "unrealized_pnl_usd": 10.0,
                        "has_unrealized_pnl": True,
                        "fx_rate_to_base": 1.0,
                    },
                ],
            }
            apply_flex_reconciliation(pfile, flex_snap_xsp)
            after = load_positions(pfile)
            ibkr_xsp = next(p for p in after if p.source == "ibkr_flex" and p.symbol == "XSP")
            self.assertEqual(ibkr_xsp.model_entry_cost_usd, 795.0)
            self.assertEqual(ibkr_xsp.model_entry_vrp_pts, 1.8)
            self.assertTrue(any(p.id == jl_pos.id and p.source == "manual" for p in after))


if __name__ == "__main__":
    unittest.main()
