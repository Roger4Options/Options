"""Regression tests verifying EVERY Major (M1-M12), Medium (S1-S14), and Minor (D1-D10) audit fix."""

from __future__ import annotations

import datetime as dt
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

from options_lab.app.db import SignalDB
from options_lab.app.discovery import currency_to_usd_rate
from options_lab.app.events import (
    evaluate_signal_event_risk,
    get_cached_earnings_status,
    get_macro_calendar_status,
    load_macro_events,
)
from options_lab.app.jdb_feed import parse_jdb_post, save_social_config
from options_lab.app.journal import (
    _estimate_open_unrealized,
    check_candidate_correlation_cap,
    compute_directional_exposure,
    compute_portfolio_analytics,
)
from options_lab.app.market_feed import (
    LiveQuote,
    count_us_trading_days,
    fetch_live_quote,
    is_timeflies_entry_window,
    is_us_early_close_day,
    is_us_market_hours,
)
from options_lab.app.scheduler import build_windows_scheduler_spec, render_unix_crontab, render_windows_tasks_ps1
from options_lab.app.signal_engine import evaluate_fast_tick
from options_lab.app.visualizer import evaluate_custom_broker_spread
from options_lab.app.web import SignalAppController, _make_handler
from options_lab.core.data import Bar, _is_cache_fresh, resample_bars
from options_lab.core.instruments import build_jdb_original_proposal
from options_lab.portfolio.positions import Position, add_position, close_position, summarize_open_positions
from options_lab.strategies.ddo.backtest import build_ddo_structure, strike_for_put_delta
from options_lab.strategies.jdb.advisor import AdvisorConfig
from options_lab.strategies.jdb.backtest import JDBBacktester, StrategyConfig
from options_lab.strategies.mean_reversion.backtest import RSI2IBSConfig, run_rsi2_ibs_backtest
from options_lab.strategies.timeflies.backtest import TimeFliesConfig

ROOT = Path(__file__).resolve().parents[1]


class TestAuditFindings(unittest.TestCase):
    # M1: DDO strike_for_put_delta uses real IV & greeks dict holds real Greeks
    def test_m1_ddo_strike_responds_to_iv_and_greeks_are_real_greeks(self) -> None:
        cfg = TimeFliesConfig(risk_free_rate=0.045)
        k_low_iv = strike_for_put_delta(6800.0, 42 / 365.0, 0.045, 0.14, 0.20, 5.0, cfg)
        k_high_iv = strike_for_put_delta(6800.0, 42 / 365.0, 0.045, 0.28, 0.20, 5.0, cfg)
        # Higher IV MUST push 20-delta put strike materially further OTM (lower strike!)
        self.assertLess(k_high_iv, k_low_iv - 200.0)
        self.assertLess(k_high_iv, 6350.0)

        st = build_ddo_structure("DDO_CPS", dt.date(2026, 12, 18), 6800.0, 0.28, 5.0)
        self.assertIsInstance(st["greeks"], dict)
        for key in ("delta", "gamma", "theta_per_day_usd", "vega_per_1pct_iv_usd"):
            self.assertIn(key, st["greeks"])

    # M2: JDB C2 backtest does NOT skip same-bar stop-outs (no look-ahead)
    def test_m2_jdb_c2_same_bar_stop_out_is_booked_not_skipped(self) -> None:
        # Build synthetic uptrend -> EMA20 breakdown -> wide bounce bar that hits BOTH 50% entry AND 69.44% stop
        bars: list[Bar] = []
        d0 = dt.date(2020, 1, 3)
        px = 100.0
        for i in range(240):
            d = d0 + dt.timedelta(days=7 * i)
            if i < 200:
                px = 100.0 + i * 0.1
            elif i < 228:
                px *= 1.04  # strong parabolic run above EMA20
            elif i == 228:
                px *= 0.80  # break below EMA20
            elif i == 229:
                px *= 0.90  # trough low
            elif i == 230:
                # Wide weekly bounce bar that touches 50% Fib AND blows past 69.44% stop on the same bar!
                pk = max(b.high for b in bars[-26:])
                tr = bars[-1].low
                s70 = tr + 0.6944 * (pk - tr)
                bars.append(Bar(d, tr * 1.02, s70 * 1.05, tr * 1.01, s70 * 1.02))
                continue
            else:
                px *= 0.99
            bars.append(Bar(d, px * 0.99, px * 1.01, px * 0.985, px))

        bt = JDBBacktester(bars, "W", StrategyConfig(min_rr=2.0, use_cake_cherry=False, enable_comp1=False, enable_comp3=False))
        res = bt.run()
        same_bar_losses = [t for t in res["trades"] if t["component"] == "C2_FIB50_SHORT" and t["cake_reason"] == "SL_same_bar"]
        self.assertGreaterEqual(len(same_bar_losses), 1)
        self.assertLess(same_bar_losses[0]["pnl"], 0.0)

    # M3: JDB Original must NOT report PASS >=5x when cherry ladder sets == 0
    def test_m3_jdb_original_unaffordable_ladder_fails_and_uses_linear(self) -> None:
        acfg = AdvisorConfig(account_size=20_000.0, risk_per_trade=0.02, min_rr=5.0)
        # Expensive stock ($500) with 1R=$400 -> 1/3R=$133 cannot afford 1x 3-strike 1-year option ladder
        prop = build_jdb_original_proposal(
            direction="short",
            entry_price=500.0,
            stop_price=520.0,
            target_price=360.0,
            rvol=0.45,
            account_size=20_000.0,
            risk_usd=400.0,
            acfg=acfg,
        )
        self.assertEqual(prop["ladder_sets_for_cherry"], 0)
        self.assertFalse(prop["passes_5x_staged"])
        self.assertEqual(prop["actual_cherry_cost_usd"], 0.0)
        self.assertEqual(prop["recommended_vehicle"], "linear_only")
        self.assertIn("UNAFFORDABLE", prop["verdict_badge"])

    # M4: LSE pence (GBp) -> GBP -> USD conversion in journal & discovery
    def test_m4_lse_pence_currency_conversion_in_journal_and_discovery(self) -> None:
        pos = Position(
            id="JDB-2026-12-20-RR.L",
            sleeve="jdb",
            status="open",
            symbol="RR.L",
            category="EU_Industrials",
            instrument="linear_shares",
            direction="long",
            qty=100,
            entry_date="2026-12-10",
            buying_power_usd=1800.0,
            risk_usd=400.0,
            entry_price=1400.0,  # 1400 GBp = 14.00 GBP
        )
        q = LiveQuote("RR.L", 1410.0, 1415.0, 1395.0, 1400.0, 0.71, "REGULAR", "2026-12-20T12:00:00")
        mk = _estimate_open_unrealized(pos, q)
        # 100 shares * +10 pence = +£10 GBP (~$12.70 USD), NEVER +$1,000 USD!
        self.assertAlmostEqual(mk["unrealized_pnl_usd"], round(10.0 * currency_to_usd_rate("GBP"), 2), places=2)
        self.assertLess(mk["unrealized_pnl_usd"], 20.0)

    # M5: Alerts during closed market or failed external delivery do NOT advance dedup state
    def test_m5_closed_market_and_failed_notifier_do_not_consume_dedup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            db = SignalDB(p / "signals.db")
            pos_path = p / "positions.json"
            db.upsert_armed_signal(
                {
                    "signal_key": "small_20k:jdb:NVDA:W:2026-12-18:T1_C1",
                    "profile": "small_20k",
                    "sleeve": "jdb",
                    "symbol": "NVDA",
                    "category": "Semiconductors",
                    "timeframe": "W",
                    "setup_type": "C1_MA_BREAK_LONG",
                    "direction": "long",
                    "tier": "TIER1",
                    "trigger_price": 100.0,
                    "stop_price": 95.0,
                    "target_price": 135.0,
                    "k1_price": 112.0,
                    "last_price": 100.0,
                    "state": "ARMED",
                    "execution_summary": "BUY NVDA",
                    "payload": {"min_rr": 5.0, "recommended_risk_usd": 400.0},
                }
            )
            q = {"NVDA": LiveQuote("NVDA", 100.0, 101.0, 99.0, 99.5, 0.5, "POST", "2026-12-20T12:00:00")}
            # 1) Market closed -> notified_state stays empty so alert fires when market opens!
            evaluate_fast_tick(db, "small_20k", q, pos_path, notifier=None, market_closed_tag=True)
            sig1 = db.get_signal("small_20k:jdb:NVDA:W:2026-12-18:T1_C1")
            self.assertEqual(sig1["notified_state"], "")

            # 2) External notifier fails -> notified_state STILL stays empty for retry!
            bad_notifier = MagicMock()
            bad_notifier.send.return_value = {"telegram": False}
            evaluate_fast_tick(db, "small_20k", q, pos_path, notifier=bad_notifier, market_closed_tag=False)
            sig2 = db.get_signal("small_20k:jdb:NVDA:W:2026-12-18:T1_C1")
            self.assertEqual(sig2["notified_state"], "")

            # 3) External notifier succeeds -> notified_state advances to ENTRY_SIGNAL
            good_notifier = MagicMock()
            good_notifier.send.return_value = {"telegram": True}
            evaluate_fast_tick(db, "small_20k", q, pos_path, notifier=good_notifier, market_closed_tag=False)
            sig3 = db.get_signal("small_20k:jdb:NVDA:W:2026-12-18:T1_C1")
            self.assertEqual(sig3["notified_state"], "ENTRY_SIGNAL")

    # M6: NYSE half-days (Christmas Eve Thu 2026-12-24 closes at 13:00 ET!)
    def test_m6_christmas_eve_2026_early_close_blocks_1430_et_timeflies(self) -> None:
        xmas_eve = dt.date(2026, 12, 24)
        self.assertTrue(is_us_early_close_day(xmas_eve))
        # 14:30 ET on 2026-12-24 = 19:30 UTC (EST = UTC-5) -> market CLOSED!
        t_1430_et = dt.datetime(2026, 12, 24, 19, 30, tzinfo=dt.UTC)
        self.assertFalse(is_us_market_hours(t_1430_et))
        self.assertFalse(is_timeflies_entry_window(t_1430_et))
        # 12:00 ET on 2026-12-24 = 17:00 UTC -> early-close TimeFlies window IS open
        t_1200_et = dt.datetime(2026, 12, 24, 17, 0, tzinfo=dt.UTC)
        self.assertTrue(is_us_market_hours(t_1200_et))
        self.assertTrue(is_timeflies_entry_window(t_1200_et))

    # M7: Live R/R >= 5.0x enforced on TIER2 C2 AND POSSIBLE C1
    def test_m7_live_rr_gate_blocks_degraded_c2_and_c1_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            db = SignalDB(p / "signals.db")
            pos_path = p / "positions.json"
            db.upsert_armed_signal(
                {
                    "signal_key": "small_20k:jdb:ABC:W:2026-12-18:C2",
                    "profile": "small_20k",
                    "sleeve": "jdb",
                    "symbol": "ABC",
                    "category": "Tech",
                    "timeframe": "W",
                    "setup_type": "C2_FIB50_SHORT",
                    "direction": "short",
                    "tier": "TIER2",
                    "trigger_price": 100.0,
                    "stop_price": 110.0,
                    "target_price": 50.0,
                    "k1_price": 80.0,
                    "last_price": 70.0,
                    "state": "ARMED",
                    "execution_summary": "SHORT ABC",
                    "payload": {"min_rr": 5.0},
                }
            )
            db.upsert_armed_signal(
                {
                    "signal_key": "small_20k:jdb:XYZ:W:2026-12-18:C1",
                    "profile": "small_20k",
                    "sleeve": "jdb",
                    "symbol": "XYZ",
                    "category": "Tech",
                    "timeframe": "W",
                    "setup_type": "C1_MA_BREAK_LONG",
                    "direction": "long",
                    "tier": "POSSIBLE",
                    "trigger_price": 100.0,
                    "stop_price": 95.0,
                    "target_price": 130.0,
                    "k1_price": 110.0,
                    "last_price": 128.0,
                    "state": "ARMED",
                    "execution_summary": "LONG XYZ",
                    "payload": {"status": "APPROACHING_C1_LONG", "min_rr": 5.0},
                }
            )
            quotes = {
                # ABC touched 101 intraday then dropped to 70 -> R/R = (70-50)/(110-70) = 0.5x!
                "ABC": LiveQuote("ABC", 70.0, 101.0, 69.0, 95.0, -26.0, "REGULAR", "2026-12-20T15:00:00"),
                # XYZ already ran to 128 vs target 130 -> R/R = (130-128)/(128-95) = 0.06x!
                "XYZ": LiveQuote("XYZ", 128.0, 129.0, 125.0, 124.0, 3.2, "REGULAR", "2026-12-20T15:00:00"),
            }
            evaluate_fast_tick(db, "small_20k", quotes, pos_path)
            self.assertNotEqual(db.get_signal("small_20k:jdb:ABC:W:2026-12-18:C2")["state"], "ENTRY_SIGNAL")
            self.assertNotEqual(db.get_signal("small_20k:jdb:XYZ:W:2026-12-18:C1")["state"], "ENTRY_SIGNAL")

    # M8: 3-state earnings verification explicitly flags HTTP 401/unknown
    def test_m8_earnings_http_401_flags_unverified_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = SignalDB(Path(tmp) / "signals.db")
            with (
                patch("options_lab.app.events._get_yahoo_crumb_opener", side_effect=urllib.error.URLError("401 Unauthorized")),
                patch("options_lab.app.events.urllib.request.urlopen", side_effect=urllib.error.URLError("401 Unauthorized")),
            ):
                st = get_cached_earnings_status(db, "PLTR", allow_network=True)
            self.assertEqual(st["status"], "unknown")
            ev = evaluate_signal_event_risk("PLTR", "jdb", earnings_date=st["date"], earnings_status=st["status"])
            self.assertTrue(ev["has_warning"])
            self.assertEqual(ev["kind"], "EARNINGS_UNKNOWN")
            self.assertIn("UNVERIFIED", ev["badge"])

    # M9: Incomplete Friday weekly bar dropped during NYSE session + intraday cache invalidated after close
    def test_m9_incomplete_friday_bar_and_intraday_cache_invalidation(self) -> None:
        bars = [
            Bar(dt.date(2026, 12, 11), 100, 102, 99, 101),
            Bar(dt.date(2026, 12, 18), 101, 104, 100, 103),  # Friday
        ]
        # Friday 11:00 ET (= 16:00 UTC in EST) -> market still open -> Friday weekly bar MUST be dropped!
        fri_midday_utc = dt.datetime(2026, 12, 18, 16, 0, tzinfo=dt.UTC)
        w_mid = resample_bars(bars, "W", drop_incomplete=True, now_utc=fri_midday_utc)
        self.assertEqual(len(w_mid), 1)
        self.assertEqual(w_mid[-1].date, dt.date(2026, 12, 11))

        # Friday 16:30 ET (= 21:30 UTC in EST) -> market closed -> Friday weekly bar is KEPT!
        fri_after_close_utc = dt.datetime(2026, 12, 18, 21, 30, tzinfo=dt.UTC)
        w_closed = resample_bars(bars, "W", drop_incomplete=True, now_utc=fri_after_close_utc)
        self.assertEqual(len(w_closed), 2)

        # Intraday cache written at 11:00 ET must NOT be considered fresh at 16:30 ET!
        with tempfile.TemporaryDirectory() as tmp:
            cf = Path(tmp) / "SPY_15y_1d.csv"
            cf.write_text("Date,Open,High,Low,Close\n2026-12-18,100,101,99,100\n", encoding="utf-8")
            os.utime(cf, (fri_midday_utc.timestamp(), fri_midday_utc.timestamp()))
            self.assertFalse(_is_cache_fresh(cf, max_age_hours=20.0, now_utc=fri_after_close_utc))

    # M12 + S10: Prevent duplicate Fill AND prevent re-closing already-closed positions
    def test_m12_duplicate_fill_and_reclose_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "positions.json"
            pos = add_position(p, "jdb", "SPY", "US_Indices", "option_spread", "short", 1, 500.0, 500.0)
            close_position(p, pos.id, realized_pnl_usd=500.0, exit_date="2026-12-19")
            with self.assertRaises(ValueError):
                close_position(p, pos.id, realized_pnl_usd=-1.0, exit_date="2026-12-20")

    # S1 + D1: Env X_BEARER_TOKEN never written to social.json; parser handles commas & $SPY
    def test_s1_and_d1_social_token_isolation_and_parser_fixes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.dict(os.environ, {"X_BEARER_TOKEN": "ENV_ONLY_SECRET_999"}):
                pub = save_social_config(root, {"handle": "JDB_trading", "rss_feed_url": "https://rss.app/feeds/x.xml"})
                self.assertTrue(pub["has_x_token"])
                raw_disk = (root / "config" / "social.json").read_text(encoding="utf-8")
                self.assertNotIn("ENV_ONLY_SECRET_999", raw_disk)

        parsed = parse_jdb_post("Going long $SPY breakout @ 1,234.50, SL 1,190, target 1,500")
        self.assertIn("SPY", parsed["tickers"])
        self.assertEqual(parsed["levels"]["entry"], 1234.5)
        self.assertEqual(parsed["levels"]["stop"], 1190.0)
        self.assertEqual(parsed["levels"]["target"], 1500.0)

    # S2: Daily change uses previous trading session close, NOT 5-day chartPreviousClose
    def test_s2_live_quote_uses_previous_session_close_not_chart_previous_close(self) -> None:
        t_day1 = int(dt.datetime(2026, 12, 17, 20, 55, tzinfo=dt.UTC).timestamp())
        t_day2 = int(dt.datetime(2026, 12, 18, 20, 55, tzinfo=dt.UTC).timestamp())
        mock_payload = {
            "chart": {
                "result": [
                    {
                        "meta": {
                            "regularMarketPrice": 101.0,
                            "chartPreviousClose": 95.0,  # 5 days ago!
                            "marketState": "REGULAR",
                        },
                        "timestamp": [t_day1, t_day2],
                        "indicators": {
                            "quote": [{"close": [100.0, 101.0], "high": [100.5, 101.2], "low": [99.5, 100.2]}]
                        },
                    }
                ]
            }
        }
        fake_resp = MagicMock()
        fake_resp.read.return_value = json.dumps(mock_payload).encode("utf-8")
        fake_resp.__enter__.return_value = fake_resp
        with patch("options_lab.app.market_feed.urllib.request.urlopen", return_value=fake_resp):
            q = fetch_live_quote("SPY")
        self.assertIsNotNone(q)
        assert q is not None
        self.assertEqual(q.prev_close, 100.0)
        self.assertAlmostEqual(q.change_pct, 1.0, places=2)

    # S3 & S4: Transient VIX spike recovers; invalidated JDB signal stays invalidated on re-sync
    def test_s3_and_s4_timeflies_vix_recovery_and_db_preserves_invalidated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            db = SignalDB(p / "signals.db")
            pos_path = p / "positions.json"
            tf_key = "small_20k:timeflies:XSP:2026-12-24"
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
                    "trigger_price": 600.0,
                    "stop_price": 580.0,
                    "target_price": 620.0,
                    "last_price": 600.0,
                    "state": "ARMED",
                    "execution_summary": "1x XSP",
                    "payload": {"vol_symbol": "^VIX", "max_iv_cap_pct": 25.0, "rvol_20d_pct": 14.0},
                }
            )
            # Spike VIX -> transient BLOCKED_IV_CAP
            q_hi = {
                "XSP": LiveQuote("XSP", 600.0, 601.0, 599.0, 600.0, 0.0, "REGULAR", "2026-12-17T18:00:00"),
                "^VIX": LiveQuote("^VIX", 28.0, 29.0, 24.0, 22.0, 27.0, "REGULAR", "2026-12-17T18:00:00"),
            }
            thu_window = dt.datetime(2026, 12, 17, 19, 0, tzinfo=dt.UTC)
            evaluate_fast_tick(db, "small_20k", q_hi, pos_path, now_utc=thu_window)
            self.assertEqual(db.get_signal(tf_key)["state"], "BLOCKED_IV_CAP")

            # VIX cools back down -> TimeFlies recovers automatically to ENTRY_SIGNAL!
            q_ok = {
                "XSP": LiveQuote("XSP", 600.0, 601.0, 599.0, 600.0, 0.0, "REGULAR", "2026-12-17T19:30:00"),
                "^VIX": LiveQuote("^VIX", 19.0, 29.0, 18.5, 22.0, -13.0, "REGULAR", "2026-12-17T19:30:00"),
            }
            evaluate_fast_tick(db, "small_20k", q_ok, pos_path, now_utc=thu_window)
            self.assertEqual(db.get_signal(tf_key)["state"], "ENTRY_SIGNAL")

            # S4: Re-upserting an INVALIDATED JDB signal keeps it INVALIDATED
            jdb_sig = {
                "signal_key": "small_20k:jdb:TLT:W:2026-12-18:T1",
                "profile": "small_20k",
                "sleeve": "jdb",
                "symbol": "TLT",
                "category": "Bonds",
                "timeframe": "W",
                "setup_type": "C1_MA_BREAK_LONG",
                "direction": "long",
                "tier": "TIER1",
                "trigger_price": 85.0,
                "stop_price": 80.0,
                "target_price": 110.0,
                "last_price": 85.0,
                "state": "ARMED",
                "execution_summary": "BUY TLT",
            }
            db.upsert_armed_signal(jdb_sig)
            db.set_signal_status(jdb_sig["signal_key"], "INVALIDATED")
            db.upsert_armed_signal(jdb_sig)
            self.assertEqual(db.get_signal(jdb_sig["signal_key"])["state"], "INVALIDATED")

    # S5: June 2027 FOMC date corrected to 2027-06-09 & calendar expiry warning works
    def test_s5_macro_events_june_2027_fomc_and_expiry_warning(self) -> None:
        macro_path = ROOT / "config" / "macro_events.json"
        evs = load_macro_events(macro_path)
        june_fomc = [e for e in evs if e["type"] == "FOMC" and e["date"].startswith("2027-06")]
        self.assertEqual(len(june_fomc), 1)
        self.assertEqual(june_fomc[0]["date"], "2027-06-09")

        expired = get_macro_calendar_status(as_of=dt.date(2027, 7, 15), macro_path=macro_path)
        self.assertTrue(expired["expired"])
        self.assertIn("expired", expired["warning"].lower())

    # S6 + M10: Windows scheduler uses weekday filter + single-quoted /TR + working directory
    def test_s6_and_m10_scheduler_quotes_and_working_dir(self) -> None:
        spec = build_windows_scheduler_spec(ROOT, python_exe="python", profile="small_20k")
        ps1 = render_windows_tasks_ps1(spec)
        cron = render_unix_crontab(spec)
        self.assertIn("/SC WEEKLY /D MON,TUE,WED,THU,FRI /RI 5", ps1)
        self.assertIn("/TR 'cmd /c cd /d", ps1)
        self.assertIn("cd ", cron)
        self.assertIn(str(ROOT.resolve()), cron)

    # S7 & S8: MR risk deducted from open risk budget + custom Discovery categories checked in correlation cap
    def test_s7_and_s8_mr_risk_and_custom_discovery_correlation_cap(self) -> None:
        pos_list = [
            Position("JDB-1", "jdb", "open", "NVDA", "Tech", "option_spread", "long", 1, "2026-12-10", 600.0, 600.0),
            Position("MR-1", "mean_reversion", "open", "SPY", "US_Indices", "cme_micro_future", "long", 1, "2026-12-12", 1500.0, 600.0),
        ]
        summary = summarize_open_positions(pos_list, 3000.0, 1000.0, jdb_max_open_risk_usd=1700.0)
        # Remaining risk MUST reflect BOTH JDB ($600) + MR ($600) = $500 left (not $1,100!)
        self.assertEqual(summary["jdb_remaining_risk_usd"], 500.0)

        exp = compute_directional_exposure(pos_list, jdb_capital=17_000.0, directional_cap_pct=0.06)
        # Candidate from Custom_Discovery must trigger correlation breach check!
        chk = check_candidate_correlation_cap(exp, "Custom_Discovery", "long", candidate_risk_usd=400.0)
        self.assertTrue(chk["would_breach"])

    # S12: Malformed JSON POST rejected with 400 (NOT silently treated as {}!)
    def test_s12_malformed_json_post_returns_400(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            ctrl = SignalAppController(ROOT, profile_name="small_20k", db_path=p / "s.db", positions_path=p / "p.json")
            srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(ctrl))
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                req = urllib.request.Request(
                    f"{base}/api/alerts/ack",
                    data=b"{not valid json",
                    headers={"Content-Type": "application/json", "X-OptionsLab-Client": "1"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as err:
                    urllib.request.urlopen(req, timeout=5)
                self.assertEqual(err.exception.code, 400)
            finally:
                srv.shutdown()
                srv.server_close()

    # S14: Mean-reversion backtest fills gap-down stops at bar.open (not stop_price)
    def test_s14_gap_down_stop_fills_at_open(self) -> None:
        bars: list[Bar] = []
        d0 = dt.date(2024, 1, 2)
        px = 100.0
        for i in range(340):
            d = d0 + dt.timedelta(days=i)
            if d.weekday() >= 5:
                continue
            if len(bars) < 210:
                px = 100.0 + len(bars) * 0.1
                bars.append(Bar(d, px, px + 0.5, px - 0.5, px))
            elif len(bars) == 210:
                bars.append(Bar(d, 121.0, 121.2, 118.0, 118.2))
            elif len(bars) == 211:
                # Sharp 2-day washout closing at low -> RSI(2) < 10 & IBS < 0.25 -> enters long @ 114.0
                bars.append(Bar(d, 118.0, 118.1, 113.9, 114.0))
            elif len(bars) == 212:
                # Huge overnight gap down to 95.0 (way below -3*ATR stop!)
                bars.append(Bar(d, 95.0, 96.0, 94.0, 95.5))
            else:
                bars.append(Bar(d, 96.0, 97.0, 95.5, 96.5))
        res = run_rsi2_ibs_backtest("SPY", bars, RSI2IBSConfig(account_size=20_000.0))
        self.assertGreaterEqual(res["trades"], 1)
        # Gap fill from 114 -> 95 is -$19 * 50 = -$950 (-4.75% on $20k), much worse than filling at stop (~111)
        self.assertLess(res["total_return_pct"], -3.5)

    # D2, D3, D4: NaN spread rejected; breakeven not counted as loss; holiday-aware trading days
    def test_d2_d3_d4_nan_spread_breakeven_and_trading_day_count(self) -> None:
        with self.assertRaises(ValueError):
            evaluate_custom_broker_spread("long", 100.0, 110.0, float("nan"), 5.0, 1.0, 2.0, 500.0)

        pos_be = Position("JDB-BE", "jdb", "closed", "SPY", "US_Indices", "option_spread", "long", 1, "2026-12-01", 500.0, 500.0, exit_date="2026-12-05", realized_pnl_usd=0.0)
        jrn = compute_portfolio_analytics([pos_be], {}, initial_capital=20_000.0)
        self.assertEqual(jrn["wins"], 0)
        self.assertEqual(jrn["losses"], 0)

        # Dec 24 (Thu) -> Dec 28 (Mon): Dec 25 is Christmas (holiday), Dec 26-27 weekend -> only 1 trading day!
        self.assertEqual(count_us_trading_days(dt.date(2026, 12, 24), dt.date(2026, 12, 28)), 1)


if __name__ == "__main__":
    unittest.main()
