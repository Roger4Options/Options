import datetime as dt
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from options_lab.app.db import SignalDB  # noqa: E402
from options_lab.app.events import evaluate_signal_event_risk, get_upcoming_macro_events  # noqa: E402
from options_lab.app.journal import (  # noqa: E402
    check_candidate_correlation_cap,
    compute_directional_exposure,
    compute_portfolio_analytics,
    compute_signal_max_return,
    compute_signal_simulated_pnl,
    export_positions_csv,
)
from options_lab.app.market_feed import (  # noqa: E402
    LiveQuote,
    is_timeflies_entry_window,
    is_us_market_holiday,
    is_us_market_hours,
)
from options_lab.app.scheduler import (  # noqa: E402
    build_weekly_digest,
    build_windows_scheduler_spec,
    maybe_run_scheduled_jobs,
    render_windows_tasks_ps1,
    send_weekly_digest,
)
from options_lab.app.signal_engine import evaluate_fast_tick  # noqa: E402
from options_lab.app.visualizer import evaluate_custom_broker_spread, suggest_narrowed_spreads  # noqa: E402
from options_lab.app.web import SignalAppController, _make_handler  # noqa: E402
from options_lab.core.data import Bar, resample_bars  # noqa: E402
from options_lab.portfolio.positions import add_position, load_positions  # noqa: E402


class TestSignalApp(unittest.TestCase):
    def test_market_hours_and_timeflies_window_helpers(self) -> None:
        # Wednesday 16:00 UTC -> inside U.S. regular hours, not TimeFlies Thu window
        wed = dt.datetime(2026, 12, 16, 16, 0, tzinfo=dt.UTC)
        self.assertTrue(is_us_market_hours(wed))
        self.assertFalse(is_timeflies_entry_window(wed))

        # Thursday 19:30 UTC (20:30 CET) -> inside both
        thu = dt.datetime(2026, 12, 17, 19, 30, tzinfo=dt.UTC)
        self.assertTrue(is_us_market_hours(thu))
        self.assertTrue(is_timeflies_entry_window(thu))

        # Saturday -> closed
        sat = dt.datetime(2026, 12, 12, 16, 0, tzinfo=dt.UTC)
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

            thu_utc = dt.datetime(2026, 12, 17, 19, 30, tzinfo=dt.UTC)
            quotes = {
                "XSP": LiveQuote("XSP", 707.0, 708.0, 705.0, 706.6, 0.05, "REGULAR", "2026-12-17T19:30:00+00:00"),
                "^VIX": LiveQuote("^VIX", 21.5, 22.0, 21.0, 22.0, -2.2, "REGULAR", "2026-12-17T19:30:00+00:00"),
                "FXI": LiveQuote("FXI", 40.2, 40.5, 39.0, 38.5, 4.4, "REGULAR", "2026-12-17T19:30:00+00:00"),
            }
            res = evaluate_fast_tick(db, "small_20k", quotes, pos_path, now_utc=thu_utc)
            ev_types = {e["event_type"] for e in res["alerts_emitted"]}
            # Because an open TimeFlies trade already exists, new TimeFlies entry is BLOCKED_OPEN (#6), while exits fire!
            self.assertEqual(db.get_signal(tf_key)["state"], "BLOCKED_OPEN")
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

    def test_regression_bugs_1_2_6_7_8_14_15(self) -> None:
        # #15: Holidays & NY DST (Thanksgiving Thu 2026-11-26 is closed; Summer EDT 19:30 UTC = 15:30 ET is open)
        self.assertTrue(is_us_market_holiday(dt.date(2026, 11, 26)))
        self.assertTrue(is_us_market_holiday(dt.date(2026, 12, 25)))
        self.assertTrue(is_us_market_holiday(dt.date(2026, 7, 3)))  # July 4 Sat -> observed Fri
        thx = dt.datetime(2026, 11, 26, 19, 30, tzinfo=dt.UTC)
        self.assertFalse(is_us_market_hours(thx))
        self.assertFalse(is_timeflies_entry_window(thx))
        # Summer EDT: Thu Jul 16, 2026 20:30 UTC = 16:30 EDT (after 16:00 close -> False!)
        summer_after_close = dt.datetime(2026, 7, 16, 20, 30, tzinfo=dt.UTC)
        self.assertFalse(is_timeflies_entry_window(summer_after_close))
        # Summer EDT: Thu Jul 16, 2026 19:00 UTC = 15:00 EDT (inside 13:30-16:00 ET -> True!)
        summer_in_window = dt.datetime(2026, 7, 16, 19, 0, tzinfo=dt.UTC)
        self.assertTrue(is_timeflies_entry_window(summer_in_window))

        # #7: drop_incomplete drops unfinished Wednesday weekly bar
        daily = [
            Bar(dt.date(2026, 12, 11), 100, 102, 99, 101),  # Fri week 50
            Bar(dt.date(2026, 12, 14), 101, 103, 100, 102), # Mon week 51 (in-progress)
            Bar(dt.date(2026, 12, 16), 102, 104, 101, 103), # Wed week 51 (in-progress)
        ]
        res_midweek = resample_bars(daily, "W", drop_incomplete=True, reference_date=dt.date(2026, 12, 16))
        self.assertEqual(len(res_midweek), 1)
        self.assertEqual(res_midweek[-1].date, dt.date(2026, 12, 11))

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            db = SignalDB(tdir / "s.db")
            pos_path = tdir / "p.json"
            db.set_meta("capital_summary_json", json.dumps({"timeflies_sleeve_usd": 3000.0, "timeflies_target_bp_usd": 1000.0, "jdb_max_open_risk_usd": 1000.0}))

            # #1: Cycle-scoped TimeFlies keys allow Week-2 entry after Week-1 FILLED + pruned
            k_w1 = "small_20k:timeflies:XSP:2026-12-18:TIMEFLIES_5LEG"
            k_w2 = "small_20k:timeflies:XSP:2026-12-24:TIMEFLIES_5LEG"
            base_tf = dict(profile="small_20k", sleeve="timeflies", symbol="XSP", category="TF", timeframe="W",
                           setup_type="TIMEFLIES_5LEG", direction="neutral", tier="TIMEFLIES",
                           trigger_price=700, stop_price=670, target_price=715, last_price=700,
                           payload={"vol_symbol": "^VIX", "max_iv_cap_pct": 25.0})
            db.upsert_armed_signal(dict(base_tf, signal_key=k_w1))
            db.set_signal_status(k_w1, "FILLED")
            db.upsert_armed_signal(dict(base_tf, signal_key=k_w2))
            pruned = db.prune_stale_profile_signals("small_20k", {k_w2})
            self.assertEqual(pruned, 1)
            thu = dt.datetime(2026, 12, 17, 19, 30, tzinfo=dt.UTC)
            q_tf = {"XSP": LiveQuote("XSP", 700, 701, 699, 700, 0, "R", ""), "^VIX": LiveQuote("^VIX", 18, 18, 18, 18, 0, "R", "")}
            r_tf = evaluate_fast_tick(db, "small_20k", q_tf, pos_path, now_utc=thu)
            self.assertEqual(db.get_signal(k_w2)["state"], "ENTRY_SIGNAL")
            self.assertEqual(len(r_tf["alerts_emitted"]), 1)

            # Negative VRP hard guard: live IV (22%) < 20d RVol (27%) -> BLOCKED_NEG_VRP, 0 entry alerts!
            k_neg = "small_20k:timeflies:XSP:2026-12-31:TIMEFLIES_5LEG"
            db.upsert_armed_signal(dict(base_tf, signal_key=k_neg, payload={"vol_symbol": "^VIX", "max_iv_cap_pct": 25.0, "rvol_20d_pct": 27.0, "vrp_pts": -5.0}))
            q_neg = {"XSP": LiveQuote("XSP", 700, 701, 699, 700, 0, "R", ""), "^VIX": LiveQuote("^VIX", 22.0, 22.5, 21.5, 22.0, 0, "R", "")}
            r_neg = evaluate_fast_tick(db, "small_20k", q_neg, pos_path, now_utc=thu)
            self.assertEqual(db.get_signal(k_neg)["state"], "BLOCKED_NEG_VRP")
            self.assertEqual(len(r_neg["alerts_emitted"]), 0)

            # #2: Tier 1 SPY short with live R/R = 3.60x (< 5.0x gate) MUST NOT fire ENTRY_SIGNAL
            k_spy = "small_20k:jdb:SPY:W:2026-12-04:T1_C2_FIB50_SHORT"
            db.upsert_armed_signal(dict(signal_key=k_spy, profile="small_20k", sleeve="jdb", symbol="SPY",
                                        category="US_Indices", timeframe="W", setup_type="C2_FIB50_SHORT",
                                        direction="short", tier="TIER1", trigger_price=734.18, stop_price=752.63,
                                        target_price=570.24, last_price=705.0, payload={"min_rr": 5.0}))
            q_spy = {"SPY": LiveQuote("SPY", 713.0, 714.0, 711.0, 705.0, 1.1, "R", "")}
            evaluate_fast_tick(db, "small_20k", q_spy, pos_path)
            self.assertNotEqual(db.get_signal(k_spy)["state"], "ENTRY_SIGNAL")

            # #6: Open position blocks duplicate symbol (BLOCKED_HELD) and emits ZERO ACTION alerts
            add_position(pos_path, sleeve="jdb", symbol="FXI", category="China", instrument="option_spread",
                         direction="long", qty=2, buying_power_usd=356.0, risk_usd=356.0)
            k_fxi = "small_20k:jdb:FXI:M:2026-11-30:T1_C3_BB_BULL_LONG"
            db.upsert_armed_signal(dict(signal_key=k_fxi, profile="small_20k", sleeve="jdb", symbol="FXI",
                                        category="China", timeframe="M", setup_type="C3_BB_BULL_LONG",
                                        direction="long", tier="TIER1", trigger_price=31.78, stop_price=30.30,
                                        target_price=56.75, last_price=31.46,
                                        payload={"min_rr": 5.0, "recommended_risk_usd": 356.0}))
            q_fxi = {"FXI": LiveQuote("FXI", 31.46, 31.80, 31.20, 31.50, -0.1, "R", "")}
            r_blk = evaluate_fast_tick(db, "small_20k", q_fxi, pos_path)
            self.assertEqual(db.get_signal(k_fxi)["state"], "BLOCKED_HELD")
            self.assertEqual(len(r_blk["alerts_emitted"]), 0)

            # #8 & #14: CSRF blocks text/plain POST (403) while valid JSON+header succeeds & uses exact fill defaults
            ctrl = SignalAppController(ROOT, profile_name="small_20k", db_path=tdir / "w.db", positions_path=tdir / "wp.json")
            ctrl.db.upsert_armed_signal(dict(
                signal_key="k_fill", profile="small_20k", sleeve="jdb", symbol="FXI", category="China",
                timeframe="M", setup_type="C3_BB_BULL_LONG", direction="long", tier="TIER1",
                trigger_price=31.78, stop_price=30.30, target_price=56.75, last_price=31.46,
                payload={"recommended_instrument": "option_spread", "recommended_qty": 2,
                         "recommended_bp_usd": 356.0, "recommended_risk_usd": 356.0},
            ))
            srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(ctrl))
            port = srv.server_address[1]
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                bad_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/signals/dismiss",
                    data=b'{"signal_key":"k_fill"}', headers={"Content-Type": "text/plain"}, method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as http_err:
                    urllib.request.urlopen(bad_req, timeout=5)
                self.assertEqual(http_err.exception.code, 403)
                self.assertEqual(ctrl.db.get_signal("k_fill")["state"], "ARMED")

                # Valid POST to /api/signals/fill uses exact recommended_risk_usd=356 & qty=2
                good_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/signals/fill",
                    data=b'{"signal_key":"k_fill"}',
                    headers={"Content-Type": "application/json", "X-OptionsLab-Client": "1"},
                    method="POST",
                )
                with urllib.request.urlopen(good_req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                saved = load_positions(tdir / "wp.json")
                self.assertEqual(saved[0].instrument, "option_spread")
                self.assertEqual(saved[0].qty, 2)
                self.assertEqual(saved[0].risk_usd, 356.0)

                # Entry Visualizer API: test TimeFlies payoff chart + JDB candlestick chart via HTTP GET
                ctrl.db.upsert_armed_signal(dict(
                    signal_key="k_tf_viz", profile="small_20k", sleeve="timeflies", symbol="XSP",
                    category="TimeFlies_Income", timeframe="W", setup_type="TIMEFLIES_5LEG", direction="neutral",
                    tier="TIMEFLIES", trigger_price=706.6, stop_price=671.3, target_price=717.2, last_price=706.6,
                    payload={"vol_symbol": "^VIX", "atm_iv_pct": 23.2, "max_iv_cap_pct": 25.0, "rvol_20d_pct": 27.8, "deployed_bp_usd": 623.0},
                ))
                tf_viz = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/signals/chart?key=k_tf_viz", timeout=5).read().decode("utf-8"))
                self.assertTrue(tf_viz["ok"])
                self.assertEqual(tf_viz["chart"]["chart_type"], "timeflies_payoff")
                self.assertEqual(len(tf_viz["chart"]["points"]), 9)
                self.assertFalse(tf_viz["chart"]["vol_metrics"]["vrp_pass"])  # 23.2 - 27.8 < 0

                if (ROOT / "data" / "cache" / "FXI_30y_1d.csv").exists():
                    jdb_viz = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/signals/chart?key=k_fill", timeout=5).read().decode("utf-8"))
                    self.assertTrue(jdb_viz["ok"])
                    self.assertEqual(jdb_viz["chart"]["chart_type"], "jdb_candles")
                    self.assertGreaterEqual(len(jdb_viz["chart"]["bars"]), 20)
                    self.assertIn("ema20", jdb_viz["chart"]["bars"][-1])
                    self.assertEqual(jdb_viz["chart"]["levels"]["stop"], 30.30)
                    self.assertGreaterEqual(len(jdb_viz["chart"]["spread_suggestions"]), 1)

                # #2: HTTP POST /api/tools/spread-check
                sa_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/tools/spread-check",
                    data=json.dumps({
                        "direction": "short", "long_strike": 650, "short_strike": 570,
                        "long_bid": 26.0, "long_ask": 26.6, "short_bid": 13.4, "short_ask": 13.8, "risk_usd": 1500,
                    }).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-OptionsLab-Client": "1"},
                    method="POST",
                )
                sa_res = json.loads(urllib.request.urlopen(sa_req, timeout=5).read().decode("utf-8"))
                self.assertTrue(sa_res["ok"])
                self.assertEqual(sa_res["audit"]["verdict"], "PASS_5X")
                self.assertTrue(sa_res["audit"]["liquidity_ok"])

                # #3: HTTP GET /api/journal/export.csv
                csv_text = urllib.request.urlopen(f"http://127.0.0.1:{port}/api/journal/export.csv", timeout=5).read().decode("utf-8")
                self.assertIn("ID,Sleeve,Status,Symbol", csv_text)
                self.assertIn("FXI", csv_text)

                # #5: HTTP POST /api/actions/send-digest
                dg_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/actions/send-digest",
                    data=json.dumps({"digest_type": "full", "force": True}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-OptionsLab-Client": "1"},
                    method="POST",
                )
                dg_res = json.loads(urllib.request.urlopen(dg_req, timeout=5).read().decode("utf-8"))
                self.assertTrue(dg_res["ok"])
                self.assertTrue(dg_res["result"]["sent"])
                self.assertIn("directional_exposure", dg_res["state"])
            finally:
                srv.shutdown()
                srv.server_close()

    def test_events_blackout_spread_narrower_and_journal_analytics(self) -> None:
        # #1: Macro events & single-stock earnings blackout
        mac = get_upcoming_macro_events(as_of=dt.date(2026, 12, 13), window_days=8, macro_path=ROOT / "config" / "macro_events.json")
        self.assertTrue(any(e["type"] == "FOMC" and e["date"] == "2026-12-16" for e in mac))
        tf_risk = evaluate_signal_event_risk("XSP", "timeflies", as_of=dt.date(2026, 12, 13), upcoming_macro=mac)
        self.assertTrue(tf_risk["has_warning"])
        self.assertIn("FOMC", tf_risk["badge"])

        nvda_risk = evaluate_signal_event_risk("NVDA", "jdb", as_of=dt.date(2026, 12, 13), earnings_date="2026-12-18")
        self.assertTrue(nvda_risk["has_warning"])
        self.assertIn("EARNINGS IN 5D", nvda_risk["badge"])

        # #2: Spread narrower & wide-spread rejection
        suggs = suggest_narrowed_spreads("short", 684.54, 508.62, 0.28, 510.0)
        self.assertEqual(len(suggs), 3)
        wide_fail = evaluate_custom_broker_spread("short", 650, 570, 20.0, 26.0, 10.0, 14.0, 1500.0)
        self.assertEqual(wide_fail["verdict"], "FAIL_WIDE_SPREAD")

        # #3: Live unrealized PnL on CME M2K short + closed-trade journal metrics & CSV
        with tempfile.TemporaryDirectory() as tmp:
            pfile = Path(tmp) / "p.json"
            p_open = add_position(
                pfile, sleeve="jdb", symbol="IWM", category="US_Indices", instrument="cme_micro_future",
                direction="short", qty=1, buying_power_usd=900.0, risk_usd=467.0, entry_price=280.0,
            )
            p_win = add_position(
                pfile, sleeve="timeflies", symbol="XSP", category="TimeFlies_Income", instrument="option_5leg",
                direction="neutral", qty=1, buying_power_usd=623.0, risk_usd=112.0,
            )
            from options_lab.portfolio.positions import close_position
            close_position(pfile, p_win.id, realized_pnl_usd=62.0, exit_date="2026-12-16")

            quotes = {"IWM": LiveQuote("IWM", 270.0, 272.0, 269.0, 275.0, -1.8, "REGULAR", "2026-12-17T16:00:00+00:00")}
            jrn = compute_portfolio_analytics(load_positions(pfile), quotes, initial_capital=20_000.0)
            # Short 1x M2K from 280 -> 270 = +100 index pts * $5 = +$500 unrealized!
            self.assertEqual(jrn["open_marks"][p_open.id]["unrealized_pnl_usd"], 500.0)
            self.assertEqual(jrn["total_realized_pnl_usd"], 62.0)
            self.assertEqual(jrn["win_rate_pct"], 100.0)
            self.assertEqual(len(jrn["equity_curve"]), 2)
            # Without IBKR NLV history, curve tracks real cumulative realized P&L from $0 (never template $20k)
            self.assertEqual(jrn["equity_curve_source"], "realized_pnl")
            self.assertEqual(jrn["equity_curve"][0]["equity"], 0.0)
            self.assertEqual(jrn["equity_curve"][1]["equity"], 62.0)

            # With >=2 real IBKR daily NLV points across year boundary, compute both period & YTD breakdown
            jrn_nav = compute_portfolio_analytics(
                load_positions(pfile),
                quotes,
                initial_capital=18_600.0,
                broker_nav_history=[
                    {"date": "2025-12-29", "nlv_base": 21400.0, "nlv_usd": 5130.0, "base_currency": "PLN"},
                    {"date": "2025-12-31", "nlv_base": 21240.0, "nlv_usd": 5090.0, "base_currency": "PLN"},
                    {"date": "2026-06-15", "nlv_base": 50000.0, "nlv_usd": 12000.0, "base_currency": "PLN", "net_deposit_base": 20000.0, "net_deposit_usd": 4800.0},
                    {"date": "2026-12-29", "nlv_base": 77680.0, "nlv_usd": 18620.0, "base_currency": "PLN", "net_deposit_base": 17000.0, "net_deposit_usd": 4070.0},
                ],
            )
            self.assertEqual(jrn_nav["equity_curve_source"], "ibkr_nav")
            self.assertEqual(jrn_nav["equity_curve"][0]["equity"], 5130.0)
            self.assertEqual(jrn_nav["equity_curve"][-1]["equity"], 18620.0)
            eq_sum = jrn_nav.get("equity_curve_summary") or {}
            ytd = eq_sum.get("ytd")
            assert isinstance(ytd, dict)
            self.assertEqual(ytd["year"], "2026")
            self.assertEqual(ytd["from_date"], "2025-12-31")
            self.assertEqual(ytd["net_deposits_base"], 37000.0)
            self.assertAlmostEqual(float(ytd["value_change_base"]), 19440.0, places=2)
            csv_out = export_positions_csv(load_positions(pfile))
            self.assertIn("62.0", csv_out)

    def test_directional_correlation_cap_weekly_digest_and_scheduler(self) -> None:
        # #4: Portfolio Net Beta & Cross-Sector Correlation Check
        with tempfile.TemporaryDirectory() as tmp:
            pfile = Path(tmp) / "p.json"
            add_position(
                pfile, sleeve="jdb", symbol="SPY", category="US_Indices", instrument="option_spread",
                direction="short", qty=1, buying_power_usd=500.0, risk_usd=500.0,
            )
            add_position(
                pfile, sleeve="jdb", symbol="NVDA", category="Semiconductors_AI", instrument="option_spread",
                direction="short", qty=1, buying_power_usd=550.0, risk_usd=550.0,
            )
            # Non-equity hedge (GLD) should NOT count toward correlated equity bucket
            add_position(
                pfile, sleeve="jdb", symbol="GLD", category="Bonds_Commodities_FX", instrument="option_spread",
                direction="long", qty=1, buying_power_usd=400.0, risk_usd=400.0,
            )
            exp = compute_directional_exposure(load_positions(pfile), jdb_capital=17_000.0, directional_cap_pct=0.06)
            # Cap = 6% of 17,000 = $1,020. Correlated equity short = $500 + $550 = $1,050 (6.18%) -> breached!
            self.assertEqual(exp["long_risk_usd"], 400.0)
            self.assertEqual(exp["short_risk_usd"], 1050.0)
            self.assertEqual(exp["net_direction"], "SHORT")
            self.assertEqual(exp["equity_short_risk_usd"], 1050.0)
            self.assertEqual(exp["uncorrelated_risk_usd"], 400.0)
            self.assertTrue(exp["cap_breached"])
            self.assertIsNotNone(exp["warning_message"])

            # Candidate check: adding another correlated equity short breaches; adding Bonds_Commodities_FX does not
            cand_short = check_candidate_correlation_cap(exp, "EU_Global_Indices", "short", 500.0)
            self.assertTrue(cand_short["would_breach"])
            self.assertIn("Corr Cap", cand_short["badge"])
            cand_gold = check_candidate_correlation_cap(exp, "Bonds_Commodities_FX", "short", 500.0)
            self.assertFalse(cand_gold["would_breach"])

            # #5: Weekly Digest (deduplicated once/day) + Scheduled Jobs + Windows Task Scheduler PS1
            ctrl = SignalAppController(
                root_dir=ROOT,
                profile_name="small_20k",
                db_path=Path(tmp) / "signals.db",
                positions_path=pfile,
            )
            thu_utc = dt.datetime(2026, 12, 17, 19, 0, tzinfo=dt.UTC)  # Thu 14:00 ET (20:00 CET)
            d = build_weekly_digest(ctrl, digest_type="auto", now_utc=thu_utc)
            self.assertEqual(d["digest_type"], "thursday_timeflies")
            self.assertIn("TimeFlies Digest", d["title"])
            self.assertIn("CORR WARNING", d["summary_text"])

            sched1 = maybe_run_scheduled_jobs(ctrl, now_utc=thu_utc)
            self.assertIn("sent_thursday_timeflies_digest", sched1["actions"])
            # Second call same Thursday must NOT double-send
            sched2 = maybe_run_scheduled_jobs(ctrl, now_utc=thu_utc)
            self.assertEqual(sched2["actions"], [])

            # Force send still works
            res_force = send_weekly_digest(ctrl, digest_type="thursday_timeflies", force=True, now_utc=thu_utc)
            self.assertTrue(res_force["sent"])

            # Windows Task Scheduler spec & PowerShell script rendering
            spec = build_windows_scheduler_spec(ROOT, python_exe="python", profile="small_20k")
            self.assertEqual(len(spec["tasks"]), 3)
            ps1_install = render_windows_tasks_ps1(spec, uninstall=False)
            self.assertIn("OptionsLab_IntradayWatch", ps1_install)
            self.assertIn("OptionsLab_ThuTimeFliesDigest", ps1_install)
            self.assertIn("OptionsLab_FriJDBSyncDigest", ps1_install)
            ps1_remove = render_windows_tasks_ps1(spec, uninstall=True)
            self.assertIn("schtasks /Delete", ps1_remove)

    def test_empirical_252d_correlation_separates_uncorrelated_equities(self) -> None:
        import math

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            cache.mkdir()
            pfile = Path(tmp) / "positions.json"

            # Build 120 daily closes where QQQ/PLTR track SPY, MCD is orthogonal to SPY,
            # and YUM is orthogonal to SPY but tightly correlated with MCD.
            base_day = dt.date(2026, 6, 1)
            dates = [base_day + dt.timedelta(days=i) for i in range(120)]

            def _write_csv(sym: str, rets: list[float]) -> None:
                px = 100.0
                lines = ["date,open,high,low,close,volume"]
                for d, r in zip(dates, rets, strict=True):
                    px *= 1.0 + r
                    lines.append(f"{d.isoformat()},{px:.4f},{px:.4f},{px:.4f},{px:.4f},1000")
                (cache / f"{sym}_30y_1d.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")

            spy_r = [0.012 * math.sin(i * 0.45) + 0.004 * math.cos(i * 1.1) for i in range(120)]
            qqq_r = [1.35 * r + 0.001 * math.sin(i * 2.3) for i, r in enumerate(spy_r)]
            pltr_r = [1.75 * r + 0.006 * math.cos(i * 2.9) for i, r in enumerate(spy_r)]
            # Orthogonal carrier wave (zero correlation with spy_r)
            orth_r = [0.011 * math.sin(i * 1.73 + 0.7) for i in range(120)]
            mcd_r = list(orth_r)
            yum_r = [0.95 * r + 0.001 * math.sin(i * 3.7) for i, r in enumerate(orth_r)]
            xle_r = [0.012 * math.cos(i * 2.41) for i in range(120)]

            for sym, series in [
                ("SPY", spy_r),
                ("QQQ", qqq_r),
                ("PLTR", pltr_r),
                ("MCD", mcd_r),
                ("YUM", yum_r),
                ("XLE", xle_r),
            ]:
                _write_csv(sym, series)

            add_position(
                pfile, sleeve="jdb", symbol="QQQ", category="IBKR", instrument="option_spread",
                direction="short", qty=1, buying_power_usd=1410.0, risk_usd=1410.0,
            )
            add_position(
                pfile, sleeve="jdb", symbol="PLTR", category="IBKR", instrument="option_spread",
                direction="short", qty=1, buying_power_usd=861.0, risk_usd=861.0,
            )
            add_position(
                pfile, sleeve="jdb", symbol="MCD", category="IBKR", instrument="option_spread",
                direction="short", qty=1, buying_power_usd=424.0, risk_usd=424.0,
            )

            exp = compute_directional_exposure(
                load_positions(pfile), jdb_capital=17_000.0, directional_cap_pct=0.06, cache_dir=cache
            )
            self.assertEqual(exp["correlation_method"], "empirical_252d")
            self.assertEqual(exp["short_risk_usd"], 2695.0)
            # MCD excluded from correlated equity bucket; only QQQ + PLTR ($2,271) count
            self.assertEqual(exp["equity_short_risk_usd"], 2271.0)
            self.assertEqual(exp["uncorrelated_risk_usd"], 424.0)
            by_sym = {pc["symbol"]: pc for pc in exp["position_correlations"]}
            self.assertFalse(by_sym["MCD"]["is_correlated"])
            self.assertTrue(by_sym["QQQ"]["is_correlated"])
            self.assertTrue(by_sym["PLTR"]["is_correlated"])

            # Uncorrelated candidate (XLE) should NOT breach the correlated equity cap
            cand_xle = check_candidate_correlation_cap(
                exp, "Sectors_Macro", "short", 510.0, symbol="XLE", cache_dir=cache
            )
            self.assertFalse(cand_xle["would_breach"])
            self.assertIsNotNone(cand_xle.get("corr_spy"))

            # Correlated candidate (QQQ) SHOULD breach and report 252d SPY correlation
            cand_qqq = check_candidate_correlation_cap(
                exp, "US_Indices", "short", 510.0, symbol="QQQ", cache_dir=cache
            )
            self.assertTrue(cand_qqq["would_breach"])
            self.assertIn("252d SPY r=", cand_qqq["warning"] or "")

            # Pairwise peer check: adding YUM (same direction, corr(YUM, MCD) >= 0.45) flags MCD + YUM as correlated
            add_position(
                pfile, sleeve="jdb", symbol="YUM", category="IBKR", instrument="option_spread",
                direction="short", qty=1, buying_power_usd=300.0, risk_usd=300.0,
            )
            exp2 = compute_directional_exposure(
                load_positions(pfile), jdb_capital=17_000.0, directional_cap_pct=0.06, cache_dir=cache
            )
            by_sym2 = {pc["symbol"]: pc for pc in exp2["position_correlations"]}
            self.assertTrue(by_sym2["MCD"]["is_correlated"])
            self.assertTrue(by_sym2["YUM"]["is_correlated"])
            self.assertEqual(by_sym2["MCD"]["max_peer_symbol"], "YUM")

    def test_signal_max_return_and_all_instrument_unrealized_pnl(self) -> None:
        # 1. Signal max return: TimeFlies (+10% BP), JDB CME Micro Future, and JDB Option Spread
        tf_mr = compute_signal_max_return(
            {
                "sleeve": "timeflies",
                "symbol": "XSP",
                "payload": {
                    "recommended_instrument": "option_5leg",
                    "recommended_bp_usd": 620.0,
                    "recommended_risk_usd": 111.6,
                    "profit_target_usd": 62.0,
                },
            }
        )
        self.assertEqual(tf_mr["max_return_usd"], 62.0)
        self.assertEqual(tf_mr["return_on_bp_pct"], 10.0)
        self.assertAlmostEqual(tf_mr["max_r"], 0.56, places=2)

        fut_mr = compute_signal_max_return(
            {
                "sleeve": "jdb",
                "symbol": "IWM",
                "direction": "short",
                "trigger_price": 280.0,
                "stop_price": 289.3,
                "target_price": 220.0,
                "payload": {
                    "recommended_instrument": "cme_micro_future",
                    "recommended_qty": 1,
                    "recommended_bp_usd": 900.0,
                    "recommended_risk_usd": 465.0,
                },
            }
        )
        # 1x M2K short 280 -> 220 = 600 index pts * $5 = $3,000 max return
        self.assertEqual(fut_mr["max_return_usd"], 3000.0)
        self.assertGreater(fut_mr["max_r"], 6.0)
        self.assertGreater(fut_mr["return_on_bp_pct"], 300.0)

        sp_mr = compute_signal_max_return(
            {
                "sleeve": "jdb",
                "symbol": "NVDA",
                "direction": "short",
                "trigger_price": 150.0,
                "stop_price": 160.0,
                "target_price": 100.0,
                "payload": {
                    "recommended_instrument": "option_spread",
                    "recommended_qty": 1,
                    "recommended_bp_usd": 500.0,
                    "recommended_risk_usd": 500.0,
                    "recommended_max_profit_usd": 2500.0,
                },
            }
        )
        self.assertEqual(sp_mr["max_return_usd"], 2500.0)
        self.assertEqual(sp_mr["max_r"], 5.0)
        self.assertEqual(sp_mr["return_on_bp_pct"], 500.0)
        self.assertTrue(sp_mr["label"].startswith("+500.0%"))

        # 1b. Simulated PnL if entered at strategy trigger (JDB short moved in favor + TimeFlies inside tent)
        sim_jdb = compute_signal_simulated_pnl(
            {
                "sleeve": "jdb",
                "symbol": "IWM",
                "direction": "short",
                "trigger_price": 280.0,
                "last_price": 270.0,
                "stop_price": 289.3,
                "k1_price": 260.0,
                "target_price": 220.0,
                "payload": {
                    "recommended_instrument": "cme_micro_future",
                    "recommended_qty": 1,
                    "recommended_bp_usd": 900.0,
                    "recommended_risk_usd": 465.0,
                },
            }
        )
        self.assertTrue(sim_jdb["available"])
        self.assertEqual(sim_jdb["sim_pnl_usd"], 500.0)
        self.assertGreater(sim_jdb["sim_return_pct"], 50.0)
        self.assertEqual(sim_jdb["viz"]["kind"], "jdb_payoff_track")
        self.assertTrue(sim_jdb["viz"]["in_profit"])

        sim_tf = compute_signal_simulated_pnl(
            {
                "sleeve": "timeflies",
                "symbol": "XSP",
                "direction": "neutral",
                "trigger_price": 600.0,
                "last_price": 601.0,
                "stop_price": 580.0,
                "target_price": 620.0,
                "payload": {
                    "recommended_instrument": "option_5leg",
                    "recommended_bp_usd": 620.0,
                    "recommended_risk_usd": 111.6,
                    "profit_target_usd": 62.0,
                },
            }
        )
        self.assertTrue(sim_tf["available"])
        self.assertEqual(sim_tf["viz"]["kind"], "timeflies_tent")
        self.assertTrue(sim_tf["viz"]["inside_tent"])

        # 2. Live unrealized PnL across option_spread (BS est), option_5leg (tent est), and cme_micro_future (exact)
        with tempfile.TemporaryDirectory() as tmp:
            pfile = Path(tmp) / "p.json"
            p_sp = add_position(
                pfile, sleeve="jdb", symbol="NVDA", category="Semiconductors_AI", instrument="option_spread",
                direction="short", qty=1, buying_power_usd=500.0, risk_usd=500.0,
                entry_price=150.0, stop_price=160.0, target_price=100.0,
            )
            p_tf = add_position(
                pfile, sleeve="timeflies", symbol="XSP", category="TimeFlies_Income", instrument="option_5leg",
                direction="neutral", qty=1, buying_power_usd=620.0, risk_usd=112.0,
                entry_price=600.0, stop_price=580.0, target_price=620.0,
            )
            quotes = {
                "NVDA": LiveQuote("NVDA", 135.0, 138.0, 134.0, 140.0, -3.5, "REGULAR", "2026-12-14T16:00:00+00:00"),
                "XSP": LiveQuote("XSP", 601.0, 603.0, 599.0, 600.0, 0.17, "REGULAR", "2026-12-14T16:00:00+00:00"),
            }
            jrn = compute_portfolio_analytics(load_positions(pfile), quotes, initial_capital=20_000.0)
            # NVDA dropped from 150 -> 135 on a short spread: must show positive estimated unrealized PnL
            self.assertGreater(jrn["open_marks"][p_sp.id]["unrealized_pnl_usd"], 0.0)
            self.assertTrue(jrn["open_marks"][p_sp.id]["is_estimate"])
            # XSP sits right in the middle of the TimeFlies tent: positive estimated theta accrual
            self.assertGreater(jrn["open_marks"][p_tf.id]["unrealized_pnl_usd"], 0.0)
            self.assertTrue(jrn["open_marks"][p_tf.id]["is_estimate"])
            self.assertIsNotNone(jrn["total_unrealized_pnl_usd"])
            self.assertIsNotNone(jrn["total_unrealized_pct"])
            self.assertIsNotNone(jrn["total_unrealized_r"])
            self.assertTrue(jrn["has_estimated_marks"])

    def test_monthly_dominant_ma_priority_over_weekly(self) -> None:
        # When both M and W exist for the same (ticker, direction), M must take priority over W
        from unittest.mock import patch

        from options_lab.app.signal_engine import sync_armed_setups

        fake_jdb = {
            "macro_regime": {
                "regime_verdict": "BULL",
                "pct_above_weekly_ema20": 60.0,
                "pct_above_weekly_ma200": 70.0,
                "semis_below_weekly_ema20": "1/6",
            },
            "tier1_actionable_picks": [
                {
                    "ticker": "TLT", "category": "Bonds_Commodities_FX", "timeframe": "W",
                    "component": "C1_MA_BREAK_LONG", "direction": "long", "score": 90,
                    "signal_date": "2026-12-11", "signal_entry": 81.79, "last_close": 82.26,
                    "stop": 78.0, "target": 105.0, "live_rr_at_close": 6.0, "pct_from_entry": 0.5,
                },
                {
                    "ticker": "QQQ", "category": "US_Indices", "timeframe": "W",
                    "component": "C1_MA_BREAK_SHORT", "direction": "short", "score": 95,
                    "signal_date": "2026-12-11", "signal_entry": 600.0, "last_close": 598.0,
                    "stop": 620.0, "target": 480.0, "live_rr_at_close": 6.0, "pct_from_entry": -0.3,
                },
                {
                    "ticker": "QQQ", "category": "US_Indices", "timeframe": "M",
                    "component": "C1_MA_BREAK_SHORT", "direction": "short", "score": 80,
                    "signal_date": "2026-11-30", "signal_entry": 605.0, "last_close": 598.0,
                    "stop": 630.0, "target": 470.0, "live_rr_at_close": 5.4, "pct_from_entry": -1.1,
                },
            ],
            "tier2_armed_limit_picks": [],
            "possible_setups_now": [
                {
                    "ticker": "TLT", "category": "Bonds_Commodities_FX", "timeframe": "M",
                    "setup_type": "C1_MA_BREAK_LONG", "direction": "long", "status": "APPROACHING_C1_LONG",
                    "last_close": 82.26, "trigger_level": 84.50, "distance_pct": 2.7,
                    "stop": 78.0, "target": 115.0, "est_rr": 5.0,
                    "why_possible": "Approaching Monthly EMA20", "what_to_wait_for": "Monthly close > 84.50",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            db = SignalDB(Path(tmp) / "signals.db")
            pfile = Path(tmp) / "positions.json"
            with (
                patch("options_lab.app.sync.fetch_watchlist_bars", return_value=({}, {})),
                patch("options_lab.app.sync.run_advisor", return_value=fake_jdb),
                patch("options_lab.app.sync.get_cached_earnings_date", return_value=None),
                patch("options_lab.app.sync.build_strategy_board", return_value={"cards": []}),
            ):
                sync_armed_setups(
                    db,
                    "jdb_original_100k",
                    ROOT / "config" / "profiles.json",
                    ROOT / "data" / "cache",
                    pfile,
                    refresh_cache=False,
                )
            sigs = db.list_signals("jdb_original_100k")
            tlt_sigs = [s for s in sigs if s["symbol"] == "TLT"]
            qqq_sigs = [s for s in sigs if s["symbol"] == "QQQ"]
            # TLT: Monthly Possible (84.50) must outrank Weekly Tier 1 (81.79)
            self.assertEqual(len(tlt_sigs), 1)
            self.assertEqual(tlt_sigs[0]["timeframe"], "M")
            self.assertEqual(tlt_sigs[0]["trigger_price"], 84.50)
            # QQQ: Monthly Tier 1 (score 80) must outrank Weekly Tier 1 (score 95)
            self.assertEqual(len(qqq_sigs), 1)
            self.assertEqual(qqq_sigs[0]["timeframe"], "M")
            self.assertIn("Monthly Dominant MA priority", qqq_sigs[0]["wait_note"])

    def test_cme_emini_support_and_auto_most_efficient_selector(self) -> None:
        from types import SimpleNamespace

        from options_lab.core.instruments import (
            build_futures_proposal,
            build_vertical_spread_proposal,
            select_most_efficient_instrument,
        )

        acfg = SimpleNamespace(futures_max_margin_pct=0.30, spread_maturity_years=0.5, spread_half_spread_pct=0.05, risk_free_rate=0.04)

        # 1. Large account ($500k, 1R=$10k) on SPY -> fits Full E-Mini ES (1x) -> Auto picks cme_emini_future!
        fp_large = build_futures_proposal("SPY", "short", 600.0, 615.0, 500.0, account_size=500_000.0, risk_usd=10_000.0, acfg=acfg)
        sp_large = build_vertical_spread_proposal("short", 600.0, 500.0, 0.22, risk_usd=10_000.0, acfg=acfg)
        self.assertTrue(fp_large["fits_full_emini"])
        self.assertGreaterEqual(fp_large["full_contracts"], 1)
        best_large = select_most_efficient_instrument({"futures_proposal": fp_large, "option_spread": sp_large}, default_1r_usd=10_000.0)
        self.assertEqual(best_large["best_instrument"], "cme_emini_future")
        self.assertIn("ES", best_large["best_label"])

        # 2. Small account ($15k, 1R=$300) on SPY -> 1x MES stop risk ($750) > $300 -> Auto picks option_spread!
        fp_small = build_futures_proposal("SPY", "short", 600.0, 615.0, 500.0, account_size=15_000.0, risk_usd=300.0, acfg=acfg)
        sp_small = build_vertical_spread_proposal("short", 600.0, 500.0, 0.22, risk_usd=300.0, acfg=acfg)
        self.assertFalse(fp_small["fits_1r"])
        best_small = select_most_efficient_instrument({"futures_proposal": fp_small, "option_spread": sp_small}, default_1r_usd=300.0)
        self.assertEqual(best_small["best_instrument"], "option_spread")

        # 3. Exact live unrealized PnL & Max Return for cme_emini_future (1x ES short 600 -> 590 = +100 pts * $50 = +$5,000)
        with tempfile.TemporaryDirectory() as tmp:
            pfile = Path(tmp) / "p.json"
            p_es = add_position(
                pfile, sleeve="jdb", symbol="SPY", category="US_Indices", instrument="cme_emini_future",
                direction="short", qty=1, buying_power_usd=15_000.0, risk_usd=7_500.0, entry_price=600.0,
            )
            quotes = {"SPY": LiveQuote("SPY", 590.0, 595.0, 589.0, 600.0, -1.67, "REGULAR", "2026-12-14T16:00:00+00:00")}
            jrn = compute_portfolio_analytics(load_positions(pfile), quotes, initial_capital=500_000.0)
            self.assertEqual(jrn["open_marks"][p_es.id]["unrealized_pnl_usd"], 5000.0)
            self.assertIn("ES", jrn["open_marks"][p_es.id]["mark_note"])

        mr_es = compute_signal_max_return(
            {
                "sleeve": "jdb", "symbol": "SPY", "direction": "short",
                "trigger_price": 600.0, "stop_price": 615.0, "target_price": 500.0,
                "payload": {"recommended_instrument": "cme_emini_future", "recommended_qty": 1, "recommended_bp_usd": 15_000.0, "recommended_risk_usd": 7_500.0},
            },
            account_usd=500_000.0,
        )
        # 1x ES short 600 -> 500 = 1000 pts * $50 = $50,000 max return
        self.assertEqual(mr_es["max_return_usd"], 50_000.0)
        self.assertEqual(mr_es["return_on_acct_pct"], 10.0)

    def test_quick_take_profit_50pct_bp_with_more_than_half_dte_left(self) -> None:
        from options_lab.app.journal import _evaluate_quick_tp_50

        with tempfile.TemporaryDirectory() as tmp:
            pfile = Path(tmp) / "p.json"
            # Entered 2026-12-09 with ~120d DTE, BP $1,000 -> 50% BP = $500
            p = add_position(
                pfile, sleeve="jdb", symbol="PLTR", category="Technology", instrument="option_spread",
                direction="short", qty=1, buying_power_usd=1000.0, risk_usd=861.0,
                entry_price=188.0, notes="1 Bear Put spread 160P/120P ~120d", entry_date="2026-12-09",
            )
            # Case A: 10 days held (110/120 = 91.7% DTE left > 50%) AND +55% BP ($550) -> TRIGGERED!
            q_hit = _evaluate_quick_tp_50(p, unrealized_pnl_usd=550.0, unrealized_bp_pct=55.0, today=dt.date(2026, 12, 19))
            self.assertTrue(q_hit["triggered"])
            self.assertEqual(q_hit["badge"], "SUGGEST CLOSE · 50% TP")
            self.assertEqual(q_hit["remaining_dte"], 110)

            # Case B: Same profit (+55% BP), but 70 days held (50/120 = 41.7% DTE left <= 50%) -> NOT triggered
            q_late = _evaluate_quick_tp_50(p, unrealized_pnl_usd=550.0, unrealized_bp_pct=55.0, today=dt.date(2027, 2, 17))
            self.assertFalse(q_late["triggered"])
            self.assertFalse(q_late["more_than_half_time_left"])

            # Case C: Lots of time left, but only +25% BP -> NOT triggered
            q_low = _evaluate_quick_tp_50(p, unrealized_pnl_usd=250.0, unrealized_bp_pct=25.0, today=dt.date(2026, 12, 19))
            self.assertFalse(q_low["triggered"])

    def test_mean_reversion_sleeve_in_signal_engine_and_positions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = SignalDB(Path(tmp) / "s.db")
            pfile = Path(tmp) / "p.json"
            db.upsert_armed_signal(
                {
                    "signal_key": "small_20k:MR:SPY:D:RSI2_IBS:2026-12-18",
                    "profile": "small_20k",
                    "sleeve": "mean_reversion",
                    "symbol": "SPY",
                    "category": "CME_Micro_MR",
                    "timeframe": "D",
                    "setup_type": "RSI2_IBS_LONG",
                    "direction": "long",
                    "tier": "MR_DAILY",
                    "score": 92,
                    "trigger_price": 580.0,
                    "stop_price": 565.0,
                    "target_price": 590.0,
                    "k1_price": 590.0,
                    "last_price": 580.0,
                    "distance_pct": 0.0,
                    "state": "ENTRY_SIGNAL",
                    "execution_summary": "BUY 1x MES @ ~5800 | SL ~5650",
                    "wait_note": "RSI(2)=6.2, IBS=0.14",
                    "payload": {
                        "micro": "MES",
                        "rsi2": 6.2,
                        "ibs": 0.14,
                        "above_trend": True,
                        "mr_status": "ENTER_LONG",
                        "recommended_instrument": "cme_micro_future",
                        "recommended_qty": 1,
                        "recommended_bp_usd": 1350.0,
                        "recommended_risk_usd": 525.0,
                    },
                }
            )
            now_t = dt.datetime(2026, 12, 18, 15, 0, tzinfo=dt.UTC)

            # 1. Live price above stop -> stays ENTRY_SIGNAL
            q_ok = {"SPY": LiveQuote("SPY", 580.5, 581.0, 579.0, 580.0, 0.09, "REGULAR", now_t.isoformat())}
            evaluate_fast_tick(db, "small_20k", q_ok, pfile, now_utc=now_t)
            self.assertEqual(db.get_signal("small_20k:MR:SPY:D:RSI2_IBS:2026-12-18")["state"], "ENTRY_SIGNAL")

            # 2. Log open mean_reversion position -> prefix MR- and signal transitions to BLOCKED_HELD
            pos = add_position(
                pfile, sleeve="mean_reversion", symbol="SPY", category="CME_Micro_MR",
                instrument="cme_micro_future", direction="long", qty=1,
                buying_power_usd=1350.0, risk_usd=525.0, entry_price=580.0, stop_price=565.0, target_price=590.0,
            )
            self.assertTrue(pos.id.startswith("MR-"))
            evaluate_fast_tick(db, "small_20k", q_ok, pfile, now_utc=now_t)
            self.assertEqual(db.get_signal("small_20k:MR:SPY:D:RSI2_IBS:2026-12-18")["state"], "BLOCKED_HELD")

            # 3. Live low breaches stop -> INVALIDATED + open-position EXIT_SL alert emitted
            q_sl = {"SPY": LiveQuote("SPY", 564.0, 580.0, 563.5, 580.0, -2.76, "REGULAR", now_t.isoformat())}
            evaluate_fast_tick(db, "small_20k", q_sl, pfile, now_utc=now_t)
            self.assertEqual(db.get_signal("small_20k:MR:SPY:D:RSI2_IBS:2026-12-18")["state"], "INVALIDATED")
            alerts = db.list_alerts(limit=10)
            self.assertTrue(any(a["event_type"] == "EXIT_SL" and a["symbol"] == "SPY" for a in alerts))

    def test_visualizer_fib_retracement_and_strategy_aware_overlays(self) -> None:
        from options_lab.app.visualizer import _compute_c2_fib_overlay, _strategy_overlay_profile

        # 1. Exact algebraic Fib recovery from C2 55% entry (155.0) & 78% stop (178.0) -> Low=100, High=200
        fib = _compute_c2_fib_overlay(
            {"setup_type": "C2_FIB50_SHORT", "payload": {}},
            trig=155.0,
            stop=178.0,
        )
        self.assertIsNotNone(fib)
        self.assertAlmostEqual(fib["anchor_low"], 100.0, places=1)
        self.assertAlmostEqual(fib["anchor_high"], 200.0, places=1)
        self.assertAlmostEqual(fib["golden_pocket_low"], 150.0, places=1)
        self.assertAlmostEqual(fib["golden_pocket_high"], 161.8, places=1)
        self.assertAlmostEqual(fib["entry_fib_pct"], 55.0, places=1)
        self.assertAlmostEqual(fib["stop_fib_pct"], 78.0, places=1)
        self.assertEqual(len(fib["levels"]), 7)

        # Explicit legacy payload ratios (50% / 69.44%) also recover exact Low=100, High=200
        fib_legacy = _compute_c2_fib_overlay(
            {"setup_type": "C2_FIB50_SHORT", "payload": {"entry_fib": 0.50, "stop_fib": 0.6944}},
            trig=150.0,
            stop=169.44,
        )
        self.assertIsNotNone(fib_legacy)
        self.assertAlmostEqual(fib_legacy["anchor_low"], 100.0, places=1)
        self.assertAlmostEqual(fib_legacy["anchor_high"], 200.0, places=1)
        self.assertEqual(len(fib_legacy["levels"]), 6)

        # 2. Non-C2 setups should not emit Fibonacci retracement
        self.assertIsNone(_compute_c2_fib_overlay({"setup_type": "C3_BB_BULL_LONG", "payload": {}}, 100.0, 95.0))

        # 3. Strategy-aware overlay profiles suppress irrelevant clutter
        ov_c2 = _strategy_overlay_profile("jdb", "C2_FIB50_SHORT")
        self.assertTrue(ov_c2["show_fib"])
        self.assertFalse(ov_c2["show_bb"])

        ov_c3 = _strategy_overlay_profile("jdb", "C3_BB_BULL_LONG")
        self.assertTrue(ov_c3["show_bb"])
        self.assertFalse(ov_c3["show_fib"])

        ov_c4 = _strategy_overlay_profile("jdb", "C4_RSI_DIV_SHORT")
        self.assertEqual(ov_c4["oscillator"], "rsi14")

        ov_mr = _strategy_overlay_profile("mean_reversion", "RSI2_IBS_LONG")
        self.assertTrue(ov_mr["show_sma5"])
        self.assertTrue(ov_mr["show_sma200"])
        self.assertFalse(ov_mr["show_bb"])
        self.assertEqual(ov_mr["oscillator"], "rsi2")

        # 4. Open-position chart payload & SignalAppController.get_position_chart work cleanly
        from options_lab.app.web import SignalAppController
        with tempfile.TemporaryDirectory() as tmp:
            pfile = Path(tmp) / "p.json"
            pos = add_position(
                pfile, sleeve="timeflies", symbol="IWM", category="TimeFlies",
                instrument="option_5leg", direction="neutral", qty=1,
                buying_power_usd=950.0, risk_usd=171.0, entry_price=259.0,
                entry_date="2026-12-17", exit_by_date="2026-12-23",
            )
            ctrl = SignalAppController(ROOT, db_path=Path(tmp) / "s.db", positions_path=pfile)
            ctrl.db.set_meta("last_live_quotes_json", json.dumps({"IWM": {"price": 260.5}}))
            chart = ctrl.get_position_chart(pos.id)
            self.assertTrue(chart["is_open_position"])
            self.assertEqual(chart["position_id"], pos.id)
            self.assertEqual(chart["entry_date"], "2026-12-17")
            self.assertEqual(chart["chart_type"], "timeflies_payoff")
            self.assertEqual(chart["spot"], 260.5)


if __name__ == "__main__":
    unittest.main()
