import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from options_lab.app.db import SignalDB  # noqa: E402
from options_lab.app.market_feed import LiveQuote, is_timeflies_entry_window, is_us_market_hours  # noqa: E402
from options_lab.app.signal_engine import evaluate_fast_tick  # noqa: E402
from options_lab.app.web import SignalAppController  # noqa: E402
from options_lab.portfolio.positions import add_position, load_positions  # noqa: E402


class TestSignalApp(unittest.TestCase):
    def test_market_hours_and_timeflies_window_helpers(self) -> None:
        # Wednesday 16:00 UTC -> inside U.S. regular hours, not TimeFlies Thu window
        wed = dt.datetime(2026, 12, 16, 16, 0, tzinfo=dt.timezone.utc)
        self.assertTrue(is_us_market_hours(wed))
        self.assertFalse(is_timeflies_entry_window(wed))

        # Thursday 19:30 UTC (20:30 CET) -> inside both
        thu = dt.datetime(2026, 12, 17, 19, 30, tzinfo=dt.timezone.utc)
        self.assertTrue(is_us_market_hours(thu))
        self.assertTrue(is_timeflies_entry_window(thu))

        # Saturday -> closed
        sat = dt.datetime(2026, 12, 12, 16, 0, tzinfo=dt.timezone.utc)
        self.assertFalse(is_us_market_hours(sat))

    def test_c2_state_machine_deduplicates_alerts_and_invalidates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            db = SignalDB(tdir / "signals.db")
            pos_path = tdir / "positions.json"
            sig_key = "small_20k:jdb:IWM:W:T2_C2_FIB50_SHORT"
            db.upsert_armed_signal(
                {
                    "signal_key": sig_key,
                    "profile": "small_20k",
                    "sleeve": "jdb",
                    "symbol": "IWM",
                    "category": "US_Indices",
                    "timeframe": "W",
                    "setup_type": "C2_FIB50_SHORT",
                    "direction": "short",
                    "tier": "TIER2",
                    "score": 89,
                    "trigger_price": 280.35,
                    "stop_price": 289.70,
                    "target_price": 219.97,
                    "k1_price": 260.22,
                    "last_price": 263.25,
                    "distance_pct": 6.5,
                    "state": "ARMED",
                    "execution_summary": "SELL 1x M2K",
                    "wait_note": "Bounce to 280.35",
                    "payload": {"default_risk_usd": 510.0},
                }
            )

            # Tick 1: Approaching within 1.5% (277.0 vs 280.35 = +1.21%) -> APPROACHING + 1 WARN alert
            q1 = {"IWM": LiveQuote("IWM", 277.0, 277.5, 274.0, 275.0, 0.73, "REGULAR", "2026-12-14T16:00:00+00:00")}
            r1 = evaluate_fast_tick(db, "small_20k", q1, pos_path)
            self.assertEqual(db.get_signal(sig_key)["state"], "APPROACHING")
            self.assertEqual(len(r1["alerts_emitted"]), 1)
            self.assertEqual(r1["alerts_emitted"][0]["event_type"], "APPROACHING")

            # Tick 2: Still approaching -> ZERO duplicate alert!
            r2 = evaluate_fast_tick(db, "small_20k", q1, pos_path)
            self.assertEqual(len(r2["alerts_emitted"]), 0)

            # Tick 3: Intraday high tags 280.60 (>= 280.35, < 289.70 SL) -> ENTRY_SIGNAL + 1 ACTION alert
            q3 = {"IWM": LiveQuote("IWM", 279.9, 280.6, 276.5, 275.0, 1.78, "REGULAR", "2026-12-14T17:00:00+00:00")}
            r3 = evaluate_fast_tick(db, "small_20k", q3, pos_path)
            self.assertEqual(db.get_signal(sig_key)["state"], "ENTRY_SIGNAL")
            self.assertEqual(len(r3["alerts_emitted"]), 1)
            self.assertEqual(r3["alerts_emitted"][0]["event_type"], "ENTRY_SIGNAL")

            # Tick 4: Repeated ENTRY_SIGNAL -> ZERO duplicate alert!
            r4 = evaluate_fast_tick(db, "small_20k", q3, pos_path)
            self.assertEqual(len(r4["alerts_emitted"]), 0)

            # Tick 5: Blows past 289.70 SL -> INVALIDATED + 1 INFO alert
            q5 = {"IWM": LiveQuote("IWM", 290.5, 291.0, 285.0, 275.0, 5.6, "REGULAR", "2026-12-14T18:00:00+00:00")}
            r5 = evaluate_fast_tick(db, "small_20k", q5, pos_path)
            self.assertEqual(db.get_signal(sig_key)["state"], "INVALIDATED")
            self.assertEqual(len(r5["alerts_emitted"]), 1)
            self.assertEqual(r5["alerts_emitted"][0]["event_type"], "INVALIDATED")

    def test_timeflies_window_and_open_position_exits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            db = SignalDB(tdir / "signals.db")
            pos_path = tdir / "positions.json"

            # TimeFlies armed signal
            tf_key = "small_20k:timeflies:XSP:W:TIMEFLIES_5LEG"
            db.upsert_armed_signal(
                {
                    "signal_key": tf_key,
                    "profile": "small_20k",
                    "sleeve": "timeflies",
                    "symbol": "XSP",
                    "category": "TimeFlies_Income",
                    "timeframe": "W",
                    "setup_type": "TIMEFLIES_5LEG",
                    "direction": "neutral",
                    "tier": "TIMEFLIES",
                    "score": 80,
                    "trigger_price": 706.6,
                    "stop_price": 671.3,
                    "target_price": 717.2,
                    "last_price": 706.6,
                    "state": "ARMED",
                    "execution_summary": "1x XSP",
                    "payload": {"vol_symbol": "^VIX", "max_iv_cap_pct": 25.0, "atm_iv_pct": 23.0},
                }
            )

            # Open JDB position with K1 & SL levels + Open TimeFlies position expiring today
            add_position(
                pos_path, sleeve="jdb", symbol="FXI", category="EU_Global_Indices",
                instrument="option_spread", direction="long", qty=2, buying_power_usd=356.0, risk_usd=356.0,
                entry_price=31.46, stop_price=30.30, k1_price=39.90, target_price=56.75,
            )
            add_position(
                pos_path, sleeve="timeflies", symbol="XSP", category="TimeFlies_Income",
                instrument="option_5leg", direction="neutral", qty=1, buying_power_usd=623.0, risk_usd=112.0,
                exit_by_date="2026-12-17",
            )

            thu_utc = dt.datetime(2026, 12, 17, 19, 30, tzinfo=dt.timezone.utc)
            quotes = {
                "XSP": LiveQuote("XSP", 707.0, 708.0, 705.0, 706.6, 0.05, "REGULAR", "2026-12-17T19:30:00+00:00"),
                "^VIX": LiveQuote("^VIX", 21.5, 22.0, 21.0, 22.0, -2.2, "REGULAR", "2026-12-17T19:30:00+00:00"),
                "FXI": LiveQuote("FXI", 40.2, 40.5, 39.0, 38.5, 4.4, "REGULAR", "2026-12-17T19:30:00+00:00"),
            }
            res = evaluate_fast_tick(db, "small_20k", quotes, pos_path, now_utc=thu_utc)
            ev_types = {e["event_type"] for e in res["alerts_emitted"]}
            self.assertIn("ENTRY_SIGNAL", ev_types)   # TimeFlies Thu window + VIX 21.5 <= 25
            self.assertIn("HANDOFF_K1", ev_types)     # FXI hit K1 = 39.90
            self.assertIn("EXIT_2DTE", ev_types)      # Open XSP hit exit_by_date 2026-12-17

            # Second tick emits zero duplicate alerts
            res2 = evaluate_fast_tick(db, "small_20k", quotes, pos_path, now_utc=thu_utc)
            self.assertEqual(len(res2["alerts_emitted"]), 0)

    def test_controller_mark_filled_and_close_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            ctrl = SignalAppController(
                root_dir=ROOT,
                profile_name="small_20k",
                db_path=tdir / "signals.db",
                positions_path=tdir / "positions.json",
            )
            sig_key = "small_20k:jdb:IWM:W:T2_C2_FIB50_SHORT"
            ctrl.db.upsert_armed_signal(
                {
                    "signal_key": sig_key,
                    "profile": "small_20k",
                    "sleeve": "jdb",
                    "symbol": "IWM",
                    "category": "US_Indices",
                    "timeframe": "W",
                    "setup_type": "C2_FIB50_SHORT",
                    "direction": "short",
                    "tier": "TIER2",
                    "score": 89,
                    "trigger_price": 280.35,
                    "stop_price": 289.70,
                    "target_price": 219.97,
                    "k1_price": 260.22,
                    "last_price": 280.40,
                    "state": "ENTRY_SIGNAL",
                    "execution_summary": "SELL 1x M2K",
                    "payload": {"default_risk_usd": 467.0},
                }
            )
            fill_res = ctrl.mark_filled(sig_key, {"instrument": "cme_micro_future", "qty": 1, "buying_power_usd": 900.0, "risk_usd": 467.0})
            self.assertEqual(fill_res["status"], "FILLED")
            self.assertEqual(ctrl.db.get_signal(sig_key)["state"], "FILLED")

            # Verify saved into positions.json with exact stop/k1/target
            positions = load_positions(tdir / "positions.json")
            self.assertEqual(len(positions), 1)
            self.assertEqual(positions[0].stop_price, 289.70)
            self.assertEqual(positions[0].k1_price, 260.22)

            # Re-syncing upsert must NOT overwrite FILLED state back to ARMED
            ctrl.db.upsert_armed_signal(
                {
                    "signal_key": sig_key,
                    "profile": "small_20k",
                    "sleeve": "jdb",
                    "symbol": "IWM",
                    "category": "US_Indices",
                    "timeframe": "W",
                    "setup_type": "C2_FIB50_SHORT",
                    "direction": "short",
                    "tier": "TIER2",
                    "score": 89,
                    "trigger_price": 280.35,
                    "stop_price": 289.70,
                    "target_price": 219.97,
                    "state": "ARMED",
                }
            )
            self.assertEqual(ctrl.db.get_signal(sig_key)["state"], "FILLED")

            # Close position via controller
            close_res = ctrl.close_open_position(fill_res["position_id"], 620.0)
            self.assertEqual(close_res["realized_pnl_usd"], 620.0)


if __name__ == "__main__":
    unittest.main()
