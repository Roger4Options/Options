"""Comprehensive regression tests for Audit 3: Security, Edge Cases, Concurrency, Resilience & SDLC."""

from __future__ import annotations

import datetime as dt
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


class TestAudit3Hardening(unittest.TestCase):
    def test_windows_balloon_passes_smart_quotes_via_env_not_script_interpolation(self) -> None:
        from options_lab.app.notifier import AlertConfig, AlertNotifier

        notifier = AlertNotifier(AlertConfig(console_enabled=False, desktop_notifications_enabled=True))
        captured: dict[str, object] = {}

        def _fake_spawn(cmd: list[str], *, env: dict[str, str] | None = None) -> bool:
            captured["cmd"] = cmd
            captured["env"] = env
            return True

        with mock.patch("options_lab.app.notifier._spawn_reaped", side_effect=_fake_spawn):
            ok = notifier._send_windows_balloon("Alert\u2019; Start-Process calc #", "Msg\u2018; whoami")
        self.assertTrue(ok)
        cmd = captured["cmd"]
        env = captured["env"]
        assert isinstance(cmd, list) and isinstance(env, dict)
        script = cmd[-1]
        self.assertIn("$env:OL_NOTIFY_TITLE", script)
        self.assertIn("$env:OL_NOTIFY_MSG", script)
        self.assertNotIn("Start-Process", script)
        self.assertNotIn("whoami", script)
        self.assertIn("Start-Process", env["OL_NOTIFY_TITLE"])

    def test_telegram_token_format_and_corrupt_alert_config(self) -> None:
        from options_lab.app.notifier import AlertConfig, AlertNotifier, load_alert_config

        notifier = AlertNotifier(AlertConfig(console_enabled=False, telegram_bot_token="bad/../../token", telegram_chat_id="1"))
        self.assertFalse(notifier._send_telegram("t", "m"))

        with tempfile.TemporaryDirectory() as tmp:
            bad_cfg = Path(tmp) / "alerts.json"
            bad_cfg.write_text("[]", encoding="utf-8")
            cfg = load_alert_config(bad_cfg)
            self.assertTrue(cfg.console_enabled)

    def test_rss_xml_rejects_doctype_entity_and_deep_nesting(self) -> None:
        from options_lab.app.jdb_feed import parse_rss_or_atom

        dtd_xml = '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]><rss><channel><item><title>&lol;</title></item></channel></rss>'
        with self.assertRaises(ValueError):
            parse_rss_or_atom(dtd_xml)

        deep_xml = "<a>" * 40 + "hi" + "</a>" * 40
        with self.assertRaises(ValueError):
            parse_rss_or_atom(deep_xml)

    def test_jdb_feed_detects_parabolic_watch_conflict(self) -> None:
        from options_lab.app.jdb_feed import compare_ticker_jdb_vs_engine

        fake_eng = {
            "close_display": 14.26,
            "display_ccy": "GBP",
            "quote_ccy": "GBp",
            "exchange": "LSE (London)",
            "primary_opportunity": "MONITOR",
            "direction": "neutral",
            "score": 45,
            "badges": ["PARABOLIC_WATCH"],
            "summary": "Parabolic extension > 1.7x W-SMA200",
        }
        with (
            mock.patch("options_lab.app.jdb_feed.load_or_fetch_yahoo_bars", return_value=[]),
            mock.patch("options_lab.app.jdb_feed.analyze_single_ticker", return_value=fake_eng),
        ):
            cmp = compare_ticker_jdb_vs_engine(
                "RR.L",
                {"direction": "LONG", "sentiment": "BULLISH", "setup_hints": [], "levels": {}},
                ROOT,
            )
        self.assertEqual(cmp["verdict"], "CONFLICT")
        self.assertEqual(cmp["engine_primary"], "PARABOLIC_WATCH")

    def test_file_lock_does_not_grow_lock_file_and_atomic_json_rejects_nan(self) -> None:
        from options_lab.core.storage import atomic_write_json, file_lock

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "data.json"
            lock_file = Path(tmp) / ".data.json.lock"
            for _ in range(10):
                with file_lock(target):
                    pass
            self.assertLessEqual(lock_file.stat().st_size, 1)

            with self.assertRaises(ValueError):
                atomic_write_json(target, {"x": float("nan")})

    def test_lse_gbp_fx_conversion_in_option_proposals_and_valuation_rally(self) -> None:
        from options_lab.app.market_feed import LiveQuote
        from options_lab.app.valuation import _estimate_open_unrealized
        from options_lab.core.instruments import build_jdb_original_proposal, build_vertical_spread_proposal
        from options_lab.portfolio.positions import Position

        class _Cfg:
            min_rr = 5.0
            spread_maturity_years = 0.5
            original_option_maturity_years = 1.0
            spread_half_spread_pct = 0.05
            risk_free_rate = 0.04

        # RR.L quoted in GBp pence (1425 GBp = 14.25 GBP ~= $18.10 USD)
        sp_uk = build_vertical_spread_proposal("long", 1425.0, 2200.0, 0.30, 500.0, _Cfg(), symbol="RR.L")
        sp_us = build_vertical_spread_proposal("long", 1425.0, 2200.0, 0.30, 500.0, _Cfg(), symbol="SPY")
        self.assertLess(sp_uk["cost_per_contract_usd"], sp_us["cost_per_contract_usd"] * 0.05)

        orig_uk = build_jdb_original_proposal("long", 1425.0, 1300.0, 2400.0, 0.30, 100_000.0, 2_000.0, _Cfg(), symbol="RR.L")
        self.assertLess(orig_uk["ladder_cost_1set_usd"], 500.0)

        # LSE stock bought at 600 GBp and rallied 10x to 6000 GBp must show big profit, not -90% loss
        pos = Position(
            id="JDB-2025-01-01-RR.L", sleeve="jdb", status="open", symbol="RR.L", category="EU",
            instrument="linear_shares", direction="long", qty=100, entry_date="2025-01-01",
            buying_power_usd=762.0, risk_usd=200.0, entry_price=600.0,
        )
        q = LiveQuote("RR.L", 6000.0, 6050.0, 5950.0, 5980.0, 0.3, "REGULAR", "2026-12-23T14:00:00")
        mk = _estimate_open_unrealized(pos, q, today=dt.date(2026, 12, 23))
        self.assertGreater(mk["unrealized_pnl_usd"], 5000.0)

    def test_utc_evening_does_not_trigger_next_day_timeflies_exit_early(self) -> None:
        from options_lab.app.db import SignalDB
        from options_lab.app.market_feed import LiveQuote
        from options_lab.app.watcher import evaluate_fast_tick
        from options_lab.portfolio.positions import add_position

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            db = SignalDB(p / "s.db")
            pos_path = p / "positions.json"
            add_position(
                pos_path, sleeve="timeflies", symbol="XSP", category="TimeFlies_Income",
                instrument="option_5leg", direction="neutral", qty=1, buying_power_usd=900.0, risk_usd=162.0,
                entry_price=600.0, exit_by_date="2026-12-23", entry_date="2026-12-17",
            )
            # Tuesday Dec 22 20:30 ET = Wednesday Dec 23 01:30 UTC! Must NOT fire EXIT_2DTE yet!
            tue_evening_utc = dt.datetime(2026, 12, 23, 1, 30, tzinfo=dt.UTC)
            quotes = {"XSP": LiveQuote("XSP", 600.0, 601.0, 599.0, 600.0, 0.0, "CLOSED", tue_evening_utc.isoformat())}
            evaluate_fast_tick(db, "small_20k", quotes, pos_path, now_utc=tue_evening_utc)
            ev_types = [a["event_type"] for a in db.list_alerts(limit=10)]
            self.assertNotIn("EXIT_2DTE", ev_types)

    def test_corrupt_json_csv_recovery_and_position_guards(self) -> None:
        from options_lab.app.db import SignalDB
        from options_lab.app.discovery import load_custom_tickers, validate_symbol
        from options_lab.app.watcher import build_dashboard_snapshot
        from options_lab.core.data import Bar, load_or_fetch_yahoo_bars
        from options_lab.portfolio.positions import add_position, close_position, load_positions

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            pos_path = p / "positions.json"
            pos_path.write_text("{corrupt json", encoding="utf-8")
            self.assertEqual(load_positions(pos_path), [])

            ct_path = p / "custom_tickers.json"
            ct_path.write_text("123", encoding="utf-8")
            self.assertEqual(load_custom_tickers(ct_path), [])

            db = SignalDB(p / "s.db")
            db.set_meta("capital_summary_json", "{bad")
            db.set_meta("last_live_quotes_json", '{"SPY": {"symbol": "SPY", "price": 100.0}}')
            snap = build_dashboard_snapshot(db, ROOT / "config" / "profiles.json", pos_path)
            self.assertEqual(snap["positions_summary"]["open_positions"], [])

            # Empty cached CSV falls back to Yahoo fetch cleanly
            cdir = p / "cache"
            cdir.mkdir()
            (cdir / "SPY_15y_1d.csv").write_text("", encoding="utf-8")
            sample = [Bar(dt.date(2026, 12, 22), 100.0, 101.0, 99.0, 100.5)]
            with mock.patch("options_lab.core.data.fetch_yahoo_bars", return_value=sample):
                loaded = load_or_fetch_yahoo_bars("SPY", years=15, cache_dir=cdir)
            self.assertEqual(len(loaded), 1)

            # Sleeve normalization ("mr" -> "mean_reversion") and NaN rejection
            pos_path.unlink()
            added = add_position(
                pos_path, sleeve="mr", symbol="SPY", category="CME_Micro_MR",  # type: ignore[arg-type]
                instrument="cme_micro_future", direction="long", qty=1, buying_power_usd=1300.0, risk_usd=400.0,
            )
            self.assertEqual(added.sleeve, "mean_reversion")
            self.assertTrue(added.id.startswith("MR-"))
            with self.assertRaises(ValueError):
                close_position(pos_path, added.id, float("nan"))

        for bad_sym in ("..", ".", "../etc", ".hidden", "A..B"):
            with self.assertRaises(ValueError):
                validate_symbol(bad_sym)

    def test_math_pricing_indicators_strategy_empty_and_security_guards(self) -> None:
        from options_lab.app.scheduler import build_windows_scheduler_spec, maybe_run_scheduled_jobs
        from options_lab.app.web import _validate_watchlist_path
        from options_lab.core.indicators import compute_bollinger, compute_rsi
        from options_lab.core.paths import resolve_user_data_dir
        from options_lab.core.pricing import bs_price_and_greeks, round_exchange_strike
        from options_lab.strategies.jade_lizard.advisor import JadeLizardAdvisorConfig, run_jade_lizard_advisor
        from options_lab.strategies.jade_lizard.backtest import JadeLizardConfig, run_jade_lizard_backtest
        from options_lab.strategies.vix_curl.backtest import VixCurlConfig, run_vix_curl_b1_backtest

        # Pricing NaN & option_type validation
        self.assertEqual(bs_price_and_greeks(float("nan"), 100.0, 0.5, 0.04, 0.2, "call")[0], 0.0)
        with self.assertRaises(ValueError):
            bs_price_and_greeks(100.0, 100.0, 0.5, 0.04, 0.2, "straddle")  # type: ignore[arg-type]
        self.assertGreater(round_exchange_strike(0.1), 0.0)

        # Flat RSI returns 50.0, period<=0 safe
        self.assertEqual(compute_rsi([100.0] * 20, period=14)[-1], 50.0)
        self.assertEqual(compute_rsi([100.0] * 5, period=0), [None] * 5)
        self.assertEqual(compute_bollinger([100.0] * 5, period=0)[0], [None] * 5)

        # Short/empty bars in Jade Lizard & VIX Curl return complete schema without crashing
        jl_res = run_jade_lizard_backtest([], {}, {"strike_step": 1.0}, JadeLizardConfig())
        self.assertEqual(jl_res["trades"], 0)
        self.assertTrue(math.isfinite(jl_res["profit_factor"]))
        with self.assertRaises(ValueError):
            run_jade_lizard_advisor([], {}, {"strike_step": 1.0}, JadeLizardAdvisorConfig(), include_backtest=False)
        vc_res = run_vix_curl_b1_backtest([], [], VixCurlConfig())
        for req_k in ("cagr_pct", "total_return_pct", "max_dd_pct", "sharpe", "avg_hold_days", "total_costs_usd"):
            self.assertIn(req_k, vc_res)

        # Directory path rejected in watchlist validation
        with self.assertRaises(ValueError):
            _validate_watchlist_path(ROOT, "config/watchlists")

        # Scheduler rejects metacharacters, falls back to -m options_lab without run.py, skips NYSE holidays
        with self.assertRaises(ValueError):
            build_windows_scheduler_spec(ROOT, python_exe="python & calc", profile="small_20k")
        with tempfile.TemporaryDirectory() as tmp:
            spec = build_windows_scheduler_spec(Path(tmp), python_exe="python", profile="small_20k")
            self.assertIn("-m options_lab", spec["tasks"][0]["schtasks_create"])
            self.assertNotIn("run.py", spec["tasks"][0]["command"])

        # Good Friday 2026-04-03 16:30 ET (= 20:30 UTC) must NOT trigger Friday slow sync!
        fake_ctrl = mock.MagicMock()
        fake_ctrl._op_lock = None
        fake_ctrl.root_dir = ROOT
        good_fri_utc = dt.datetime(2026, 4, 3, 20, 30, tzinfo=dt.UTC)
        with mock.patch("options_lab.app.jdb_feed.load_social_config", return_value={}):
            res = maybe_run_scheduled_jobs(fake_ctrl, now_utc=good_fri_utc)
        self.assertEqual(res["actions"], [])
        fake_ctrl.sync_now.assert_not_called()

        # Wheel site-packages root maps user data dir to ~/.options_lab/data
        sp_root = Path(tempfile.gettempdir()) / "venv" / "lib" / "site-packages"
        with mock.patch.dict("os.environ", {"OPTIONS_LAB_HOME": ""}, clear=False):
            udir = resolve_user_data_dir(sp_root)
        self.assertEqual(udir, Path.home() / ".options_lab" / "data")


if __name__ == "__main__":
    unittest.main()
