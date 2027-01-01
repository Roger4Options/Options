"""Offline coverage tests for CLI routing, JDB/Barbell reports, Discovery secular rules, and Web/HTTP mutation paths."""

from __future__ import annotations

import datetime as dt
import http.client
import json
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from options_lab import cli  # noqa: E402
from options_lab.app import events as events_mod  # noqa: E402
from options_lab.app.db import SignalDB  # noqa: E402
from options_lab.app.discovery import (  # noqa: E402
    analyze_single_ticker,
    detect_secular_opportunity,
    render_discovery_markdown,
    run_global_discovery,
)
from options_lab.app.web import SignalAppController, _make_handler  # noqa: E402
from options_lab.core import http as http_mod  # noqa: E402
from options_lab.core.data import Bar  # noqa: E402
from options_lab.portfolio.barbell import (  # noqa: E402
    BarbellConfig,
    run_barbell_advisor,
)
from options_lab.portfolio.barbell import print_terminal_summary as print_barbell_summary  # noqa: E402
from options_lab.portfolio.barbell import render_markdown_report as render_barbell_md  # noqa: E402
from options_lab.strategies.jdb import options_check as opt_check_mod  # noqa: E402
from options_lab.strategies.jdb.advisor import AdvisorConfig, run_advisor  # noqa: E402
from options_lab.strategies.jdb.backtest import StrategyConfig, generate_jdb_synthetic_weekly_bars  # noqa: E402
from options_lab.strategies.jdb.portfolio import JDBPortfolioBacktester, PortfolioConfig  # noqa: E402
from options_lab.strategies.jdb.report import print_terminal_report as print_jdb_summary  # noqa: E402
from options_lab.strategies.jdb.report import render_markdown_report as render_jdb_md  # noqa: E402
from options_lab.strategies.timeflies.advisor import SYMBOL_PROFILES  # noqa: E402
from options_lab.strategies.timeflies.backtest import generate_synthetic_rut_daily_bars  # noqa: E402


def _make_daily(n: int = 260, start_px: float = 100.0, slope: float = 0.002) -> list[Bar]:
    bars: list[Bar] = []
    d = dt.date(2024, 1, 2)
    px = start_px
    for _ in range(n):
        while d.weekday() >= 5:
            d += dt.timedelta(days=1)
        px = max(5.0, px * (1.0 + slope))
        bars.append(Bar(d, round(px * 0.995, 2), round(px * 1.01, 2), round(px * 0.99, 2), round(px, 2)))
        d += dt.timedelta(days=1)
    return bars


class TestCLIRoutingAndCoverage(unittest.TestCase):
    def test_cli_profiles_help_unknown_and_profile_overrides(self) -> None:
        self.assertEqual(cli.main(["--help"]), 0)
        self.assertEqual(cli.main(["profiles"]), 0)
        self.assertEqual(cli.main(["unknown_cmd_xyz"]), 2)

        # Barbell guardrail rejects pure-JDB profile without --force-barbell
        self.assertEqual(cli.main(["barbell", "--profile", "jdb_original_100k"]), 2)
        self.assertEqual(cli.main(["barbell", "--profile", "small_20k"]), 2)
        # TimeFlies guardrail rejects JDB-only profiles (including small_20k)
        self.assertEqual(cli.main(["timeflies", "--profile", "jdb_original_100k"]), 2)
        self.assertEqual(cli.main(["timeflies", "--profile", "small_20k"]), 2)

        # Smart plan router dispatches barbell vs jdb
        with mock.patch.object(cli.barbell_mod, "main", return_value=0) as m_bar:
            self.assertEqual(cli.main(["plan", "--profile", "small_20k_rut"]), 0)
            m_bar.assert_called_once()
        with mock.patch.object(cli.jdb_advisor_mod, "main", return_value=0) as m_jdb:
            self.assertEqual(cli.main(["plan", "--profile", "small_20k"]), 0)
            m_jdb.assert_called_once()
        with mock.patch.object(cli.jdb_advisor_mod, "main", return_value=0) as m_jdb_lg:
            self.assertEqual(cli.main(["plan", "--profile", "jdb_original_100k"]), 0)
            m_jdb_lg.assert_called_once()
        with mock.patch.object(cli.jdb_advisor_mod, "main", return_value=0) as m_jdb2:
            self.assertEqual(cli.main(["jdb"]), 0)
            m_jdb2.assert_called_once()
        with mock.patch.object(cli.tf_advisor_mod, "main", return_value=0) as m_tf:
            self.assertEqual(cli.main(["timeflies", "--profile", "small_20k_rut"]), 0)
            m_tf.assert_called_once()
        with mock.patch.object(cli.mr_mod, "main", return_value=0) as m_mr:
            self.assertEqual(cli.main(["mr", "--account", "20000"]), 0)
            m_mr.assert_called_once()
        with mock.patch.object(cli.vix_curl_mod, "main", return_value=0) as m_vc:
            self.assertEqual(cli.main(["vix-curl", "--account", "20000"]), 0)
            m_vc.assert_called_once()
        with mock.patch.object(cli.jdb_opt_mod, "main", return_value=0) as m_oc:
            self.assertEqual(cli.main(["options-check"]), 0)
            m_oc.assert_called_once()

    def test_cli_app_watch_digest_schedule_positions_discover_scan_jdb_feed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            # Positions list (empty), add, list, close
            pos_file = t / "positions.json"
            self.assertEqual(cli.main(["positions", "--file", str(pos_file), "list"]), 0)
            self.assertEqual(
                cli.main(
                    [
                        "positions", "--file", str(pos_file), "add",
                        "--sleeve", "jdb", "--symbol", "SPY", "--bp", "500", "--risk", "500",
                        "--entry", "500", "--stop", "480", "--target", "600",
                    ]
                ),
                0,
            )
            self.assertEqual(cli.main(["positions", "--file", str(pos_file), "list"]), 0)
            raw_pos = json.loads(pos_file.read_text(encoding="utf-8"))
            pos_list = raw_pos["positions"] if isinstance(raw_pos, dict) else raw_pos
            pos_id = pos_list[0]["id"]
            self.assertEqual(cli.main(["positions", "--file", str(pos_file), "close", "--id", pos_id, "--pnl", "250"]), 0)
            self.assertEqual(cli.main(["positions", "--file", str(pos_file), "list"]), 0)

            # Schedule show & exports (windows + unix)
            self.assertEqual(cli.main(["schedule", "show", "--platform", "windows"]), 0)
            self.assertEqual(cli.main(["schedule", "show", "--platform", "unix"]), 0)
            ps1_out = t / "tasks.ps1"
            cron_out = t / "tasks.cron"
            self.assertEqual(cli.main(["schedule", "export-ps1", "--out", str(ps1_out)]), 0)
            self.assertEqual(cli.main(["schedule", "export-cron", "--out", str(cron_out)]), 0)
            self.assertTrue(ps1_out.exists() and cron_out.exists())

            # App / watch / digest with custom strategy overrides
            with mock.patch.object(cli, "run_web_app", return_value=0) as m_app:
                self.assertEqual(cli.main(["app", "--strategy", "both", "--account", "25000", "--no-browser"]), 0)
                self.assertEqual(m_app.call_args.kwargs["profile_override"]["strategy_mode"], "barbell")
            with mock.patch.object(cli, "run_headless_watcher", return_value=0) as m_w:
                self.assertEqual(cli.main(["watch", "--strategy", "mean_reversion", "--once"]), 0)
                self.assertEqual(m_w.call_args.kwargs["profile_override"]["strategy_mode"], "mean_reversion_only")
            with mock.patch.object(cli, "run_headless_watcher", return_value=0) as m_w2:
                self.assertEqual(cli.main(["watch", "--strategy", "timeflies", "--once"]), 0)
                self.assertEqual(m_w2.call_args.kwargs["profile_override"]["strategy_mode"], "timeflies_only")
            with mock.patch.object(cli, "run_headless_watcher", return_value=0) as m_w3:
                self.assertEqual(cli.main(["watch", "--jdb-only", "--account", "50000", "--once"]), 0)
                self.assertEqual(m_w3.call_args.kwargs["profile_override"]["strategy_mode"], "jdb_only")

            with mock.patch.object(cli, "SignalAppController") as m_ctrl, mock.patch.object(
                cli, "build_weekly_digest", return_value={"markdown": "# Digest"}
            ), mock.patch.object(
                cli, "send_weekly_digest", return_value={"sent": True, "digest": {"markdown": "# Sent"}}
            ):
                m_ctrl.return_value.active_profile = "small_20k"
                self.assertEqual(cli.main(["digest", "--sync"]), 0)
                self.assertEqual(cli.main(["digest", "--send", "--force"]), 0)

            # Discover & scan offline
            syn_d = _make_daily(260, 100.0, 0.002)
            with mock.patch.object(
                cli, "run_global_discovery",
                return_value={
                    "generated_at": "2026-12-26T12:00:00",
                    "universe": "eu_uk_leaders",
                    "account_size": 20000.0,
                    "scanned_count": 1,
                    "total_candidates": 1,
                    "screener_added": 0,
                    "counts": {"opportunities": 1, "secular_leaders": 1, "jdb_setups": 0, "rsi2_ibs_entries": 0},
                    "opportunities": [analyze_single_ticker("RR.L", syn_d)],
                    "errors": {},
                },
            ):
                self.assertEqual(
                    cli.main(["discover", "--universe", "eu_uk_leaders", "--md-out", str(t / "d.md"), "--json-out", str(t / "d.json")]),
                    0,
                )

            with mock.patch("options_lab.core.data.load_or_fetch_yahoo_bars", return_value=syn_d), mock.patch.object(
                cli, "search_yahoo_tickers", return_value=[{"symbol": "RR.L", "name": "Rolls-Royce", "exchange": "LSE", "currency": "GBp"}]
            ), mock.patch.object(cli, "add_custom_ticker"):
                self.assertEqual(cli.main(["scan", "--search", "Rolls Royce", "--add"]), 0)
            self.assertEqual(cli.main(["scan"]), 2)

            # JDB feed config/list/add/sync
            with mock.patch.object(cli, "save_social_config", return_value={"handle": "JDB_trading", "active_source": "rss", "auto_add_to_watchlist": True}):
                self.assertEqual(cli.main(["jdb-feed", "config", "--handle", "JDB_trading", "--rss", "https://example.com/rss", "--auto-add", "on"]), 0)
            with mock.patch.object(cli, "build_jdb_feed_payload", return_value={"handle": "JDB_trading", "posts": [], "ticker_summary": [], "sentiment_summary": {}, "config": {}}), mock.patch.object(
                cli, "render_jdb_feed_markdown", return_value="# JDB Feed"
            ), mock.patch.object(cli, "sync_remote_jdb_feed", return_value={"note": "ok", "new_count": 0}), mock.patch.object(
                cli,
                "ingest_jdb_post",
                return_value={"post_id": "p1", "sentiment": "BULLISH", "sentiment_score": 2, "direction": "LONG", "post_kind": "IDEA", "comparisons": [], "auto_added": ["NVDA"]},
            ):
                self.assertEqual(cli.main(["jdb-feed", "list", "--md-out", str(t / "f.md")]), 0)
                self.assertEqual(cli.main(["jdb-feed", "sync", "--md-out", str(t / "f.md")]), 0)
                self.assertEqual(cli.main(["jdb-feed", "add", "--text", "$NVDA long", "--auto-add", "--md-out", str(t / "f.md")]), 0)

    def test_jdb_report_advisor_portfolio_and_barbell_across_modes(self) -> None:
        w_bars = generate_jdb_synthetic_weekly_bars()
        weekly_map = {"SPY": w_bars, "QQQ": w_bars, "NVDA": w_bars}
        cat_map = {"SPY": "US_Indices", "QQQ": "US_Indices", "NVDA": "Semiconductors"}

        # JDBPortfolioBacktester both linear & cake+cherry
        p_lin = JDBPortfolioBacktester(
            weekly_map, timeframe="W", pcfg=PortfolioConfig(strategy=StrategyConfig(use_cake_cherry=False)), category_by_ticker=cat_map
        ).run()
        p_cc = JDBPortfolioBacktester(
            weekly_map, timeframe="W", pcfg=PortfolioConfig(strategy=StrategyConfig(use_cake_cherry=True)), category_by_ticker=cat_map
        ).run()
        self.assertIn("trades_executed", p_lin)
        self.assertIn("trades_executed", p_cc)

        # Advisor + report markdown + terminal summary across all 4 instrument modes
        for mode in ("options", "mes", "both", "jdb_original"):
            acfg = AdvisorConfig(account_size=100_000.0 if mode == "jdb_original" else 20_000.0, instrument_mode=mode)
            rep = run_advisor(weekly_map, {}, cat_map, acfg, include_backtest=(mode == "options"))
            md = render_jdb_md(rep)
            self.assertIn("JDB", md)
            print_jdb_summary(rep)

        # Barbell advisor + markdown + terminal summary
        tf_bars, tf_iv = generate_synthetic_rut_daily_bars(320)
        tf_map = {"^RUT": (tf_bars, tf_iv, SYMBOL_PROFILES["^RUT"])}
        brep = run_barbell_advisor(weekly_map, {}, cat_map, tf_map, BarbellConfig(), include_backtest=False)
        bmd = render_barbell_md(brep)
        self.assertIn("Barbell", bmd)
        print_barbell_summary(brep)

    def test_discovery_all_four_secular_regimes_and_global_scan(self) -> None:
        # 1. Breakout: steady strong uptrend
        d_break = _make_daily(320, 100.0, 0.003)
        w_break = [Bar(b.date, b.open, b.high, b.low, b.close) for b in d_break[::5]]
        s_break = detect_secular_opportunity(w_break)
        self.assertEqual(s_break["status"], "SECULAR_BREAKOUT_LONG")

        # 2. Turnaround reclaim: 205 weeks drifting down (52w high ~95), then reclaim just above W-SMA200 without breaking 52w high
        w_turn: list[Bar] = []
        d = dt.date(2020, 1, 3)
        for i in range(225):
            if i < 180:
                px = 130.0 - (i * 0.25)  # drifts down to ~85
            elif i < 210:
                px = 112.0 - (i - 180) * 1.1  # 52w high at 112, drops below SMA200 to ~80
            else:
                px = 82.0 + (i - 210) * 1.6  # reclaims SMA200 (~101) to ~104.4, still below 52w high 112
            w_turn.append(Bar(d + dt.timedelta(days=7 * i), px * 0.99, px * 1.01, px * 0.98, px))
        s_turn = detect_secular_opportunity(w_turn)
        self.assertEqual(s_turn["status"], "TURNAROUND_RECLAIM_LONG")

        # 3. Parabolic watch: 210 flat weeks + sudden 2.2x vertical spike
        w_para: list[Bar] = []
        for i in range(220):
            px = 100.0 if i < 210 else 100.0 * (1.10 ** (i - 209))
            w_para.append(Bar(d + dt.timedelta(days=7 * i), px * 0.99, px * 1.01, px * 0.98, px))
        s_para = detect_secular_opportunity(w_para)
        self.assertIn(s_para["status"], ("SECULAR_BREAKOUT_LONG", "PARABOLIC_EXTENDED_WATCH"))

        # 4. Run global discovery offline + render markdown
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "config" / "watchlists").mkdir(parents=True)
            (t / "config" / "watchlists" / "eu_uk_leaders.json").write_text(
                json.dumps({"UK": ["RR.L"]}), encoding="utf-8"
            )
            with mock.patch("options_lab.app.discovery.load_or_fetch_yahoo_bars", return_value=d_break):
                rep = run_global_discovery(t, universe_id="eu_uk_leaders", extra_symbols=["GEV"])
            self.assertGreaterEqual(rep["scanned_count"], 1)
            md = render_discovery_markdown(rep)
            self.assertIn("Opportunity Discovery", md)

    def test_http_router_error_and_mutation_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "config" / "watchlists").mkdir(parents=True)
            (t / "config" / "profiles.json").write_text((ROOT / "config" / "profiles.json").read_text(encoding="utf-8"), encoding="utf-8")
            (t / "data").mkdir(parents=True)
            ctrl = SignalAppController(root_dir=t, profile_name="small_20k")
            handler_cls = _make_handler(ctrl)
            srv = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
            port = srv.server_address[1]
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                # 1. Missing CSRF header -> 403
                conn.request("POST", "/api/alerts/ack", body="{}", headers={"Host": f"127.0.0.1:{port}"})
                r1 = conn.getresponse()
                r1.read()
                self.assertEqual(r1.status, 403)

                # 2. Invalid JSON body -> 400
                hdrs = {
                    "Host": f"127.0.0.1:{port}",
                    "Origin": f"http://127.0.0.1:{port}",
                    "X-OptionsLab-Client": "1",
                    "Content-Type": "application/json",
                }
                conn.request("POST", "/api/alerts/ack", body="{bad json", headers=hdrs)
                r2 = conn.getresponse()
                r2.read()
                self.assertEqual(r2.status, 400)

                # 2b. Non-dict JSON body -> 400
                conn.request("POST", "/api/alerts/ack", body="[1,2,3]", headers=hdrs)
                r2b = conn.getresponse()
                r2b.read()
                self.assertEqual(r2b.status, 400)

                # 2c. Static assets, favicon, path traversal block, and GET API routes
                for route, expected in (
                    ("/", 200),
                    ("/styles.css", 200),
                    ("/app.js", 200),
                    ("/js/formatters.js", 200),
                    ("/js/../index.html", 404),
                    ("/favicon.ico", 204),
                    ("/api/state", 200),
                    ("/api/journal/export.csv", 200),
                    ("/api/discovery/watchlist", 200),
                    ("/api/jdb-feed", 200),
                    ("/api/signals/chart", 400),
                    ("/api/signals/chart?key=missing", 404),
                    ("/api/positions/chart", 400),
                    ("/api/positions/chart?id=missing", 404),
                    ("/api/does-not-exist", 404),
                ):
                    conn.request("GET", route, headers={"Host": f"127.0.0.1:{port}"})
                    rr = conn.getresponse()
                    rr.read()
                    self.assertEqual(rr.status, expected, f"GET {route} expected {expected}, got {rr.status}")

                # 4. Seed signal -> POST /api/signals/fill -> POST /api/positions/close round-trip
                ctrl.db.upsert_armed_signal(
                    {
                        "signal_key": "JDB:SPY:W:C1",
                        "profile": "small_20k",
                        "sleeve": "jdb",
                        "symbol": "SPY",
                        "category": "US_Indices",
                        "timeframe": "W",
                        "setup_type": "C1_LONG",
                        "direction": "long",
                        "tier": "TIER1",
                        "score": 85,
                        "trigger_price": 500.0,
                        "stop_price": 480.0,
                        "target_price": 600.0,
                        "k1_price": 530.0,
                        "last_price": 502.0,
                        "day_high": 505.0,
                        "day_low": 499.0,
                        "distance_pct": 0.4,
                        "state": "ENTRY_SIGNAL",
                        "notified_state": "ENTRY_SIGNAL",
                        "execution_summary": "Spread",
                        "wait_note": "",
                        "payload": {"default_risk_usd": 400.0},
                    }
                )
                conn.request(
                    "POST",
                    "/api/signals/fill",
                    body=json.dumps({"signal_key": "JDB:SPY:W:C1", "qty": 1, "buying_power_usd": 400.0, "risk_usd": 400.0}),
                    headers=hdrs,
                )
                r4 = conn.getresponse()
                body4 = json.loads(r4.read().decode("utf-8"))
                self.assertEqual(r4.status, 200)
                self.assertTrue(body4["ok"])
                pid = body4["result"]["position_id"]

                # Duplicate fill -> 400
                conn.request(
                    "POST",
                    "/api/signals/fill",
                    body=json.dumps({"signal_key": "JDB:SPY:W:C1", "qty": 1}),
                    headers=hdrs,
                )
                r4b = conn.getresponse()
                r4b.read()
                self.assertEqual(r4b.status, 400)

                conn.request(
                    "POST",
                    "/api/positions/close",
                    body=json.dumps({"id": pid, "pnl": 150.0}),
                    headers=hdrs,
                )
                r5 = conn.getresponse()
                body5 = json.loads(r5.read().decode("utf-8"))
                self.assertEqual(r5.status, 200)
                self.assertTrue(body5["ok"])

                # 5. Discovery watchlist add/remove, JDB feed config, alerts ack, spread-check, unknown POST
                for path, payload, exp in (
                    ("/api/discovery/watchlist", {"action": "add", "symbol": "RR.L", "category": "UK"}, 200),
                    ("/api/discovery/watchlist", {"action": "remove", "symbol": "RR.L"}, 200),
                    ("/api/jdb-feed/config", {"handle": "JDB_trading", "auto_add_to_watchlist": False}, 200),
                    ("/api/alerts/ack", {"id": 0}, 200),
                    (
                        "/api/tools/spread-check",
                        {
                            "direction": "long",
                            "long_strike": 100.0,
                            "short_strike": 115.0,
                            "long_bid": 4.8,
                            "long_ask": 5.0,
                            "short_bid": 2.8,
                            "short_ask": 3.0,
                            "risk_usd": 400.0,
                        },
                        200,
                    ),
                    ("/api/unknown/post", {}, 404),
                ):
                    conn.request("POST", path, body=json.dumps(payload), headers=hdrs)
                    rp = conn.getresponse()
                    rp.read()
                    self.assertEqual(rp.status, exp, f"POST {path} expected {exp}, got {rp.status}")

                conn.close()

                # 6. Direct controller flows: sync_custom validation + discovery inspect/chart
                with self.assertRaises(ValueError):
                    ctrl.sync_custom({"strategy": "jdb", "account": 20000, "jdb_instrument": "invalid_mode"})
                syn_d = _make_daily(260, 100.0, 0.002)
                with (
                    mock.patch("options_lab.core.data.load_or_fetch_yahoo_bars", return_value=syn_d),
                    mock.patch("options_lab.app.visualizer.load_or_fetch_yahoo_bars", return_value=syn_d),
                ):
                    insp = ctrl.discovery_inspect_symbol("RR.L")
                    self.assertEqual(insp["symbol"], "RR.L")
                    ch = ctrl.discovery_chart("RR.L")
                    self.assertTrue(ch["is_open_position"])
            finally:
                srv.shutdown()
                srv.server_close()

    def test_events_safe_http_and_jdb_options_check(self) -> None:
        # 1. Macro calendar status (missing, expired, expiring soon, valid)
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            self.assertTrue(events_mod.get_macro_calendar_status(dt.date(2026, 12, 26), t / "missing.json")["expired"])
            cal = t / "macro.json"
            cal.write_text(
                json.dumps({"valid_until": "2026-12-20", "events": [{"date": "2026-12-28", "type": "FOMC", "label": "FOMC"}]}),
                encoding="utf-8",
            )
            self.assertTrue(events_mod.get_macro_calendar_status(dt.date(2026, 12, 26), cal)["expired"])
            cal.write_text(
                json.dumps({"valid_until": "2027-01-05", "events": [{"date": "2026-12-28", "type": "FOMC", "label": "FOMC"}]}),
                encoding="utf-8",
            )
            st_soon = events_mod.get_macro_calendar_status(dt.date(2026, 12, 26), cal)
            self.assertFalse(st_soon["expired"])
            self.assertIn("expires in", st_soon["warning"])
            up = events_mod.get_upcoming_macro_events(dt.date(2026, 12, 26), window_days=8, macro_path=cal)
            self.assertGreaterEqual(len(up), 1)

            # Evaluate signal event risk for timeflies, JDB blackout, and JDB unknown
            r_tf = events_mod.evaluate_signal_event_risk("^RUT", "timeflies", dt.date(2026, 12, 26), upcoming_macro=up)
            self.assertTrue(r_tf["has_warning"])
            r_jdb = events_mod.evaluate_signal_event_risk("NVDA", "jdb", dt.date(2026, 12, 26), earnings_date="2026-12-30")
            self.assertEqual(r_jdb["kind"], "EARNINGS_BLACKOUT")
            r_unk = events_mod.evaluate_signal_event_risk("NVDA", "jdb", dt.date(2026, 12, 26), earnings_status="unknown")
            self.assertEqual(r_unk["kind"], "EARNINGS_UNKNOWN")
            self.assertEqual(events_mod.fetch_next_earnings_status("SPY")["status"], "not_applicable")

            # Cached earnings status offline
            db = SignalDB(t / "signals.db")
            self.assertEqual(events_mod.get_cached_earnings_status(db, "NVDA", allow_network=False)["status"], "unknown")
            self.assertEqual(events_mod.get_cached_earnings_status(db, "SPY", allow_network=False)["status"], "not_applicable")

        # 2. Safe HTTP SSRF & byte-cap validation
        self.assertEqual(http_mod.validate_public_https_url("https://example.com/feed"), "https://example.com/feed")
        for bad_url in (
            "http://example.com",
            "https://user:pass@example.com",
            "https://localhost/api",
            "https://127.0.0.1/api",
            "https://10.0.0.1/api",
            "https://169.254.169.254/latest",
        ):
            with self.assertRaises(ValueError):
                http_mod.validate_public_https_url(bad_url)
        self.assertEqual(http_mod._redact_url_for_log("https://api.example.com/v1?token=secret#frag"), "https://api.example.com/v1")

        class _FakeResp:
            def __init__(self, data: bytes) -> None:
                self._data = data

            def read(self, n: int = -1) -> bytes:
                return self._data[:n] if n >= 0 else self._data

        self.assertEqual(http_mod._read_capped(_FakeResp(b"hello"), 10), b"hello")
        with self.assertRaises(ValueError):
            http_mod._read_capped(_FakeResp(b"0123456789ABCDEF"), 10)

        # 3. JDB options-check offline CLI + equal_dollars allocation
        self.assertEqual(opt_check_mod.main(["--mode", "both", "--allocation", "equal_dollars"]), 0)
        with mock.patch.object(cli.jade_lizard_mod, "main", return_value=0) as m_jl:
            self.assertEqual(cli.main(["jade-lizard", "--demo"]), 0)
            m_jl.assert_called_once()
        with mock.patch.object(cli.haa_advisor_mod, "main", return_value=0) as m_haa:
            self.assertEqual(cli.main(["haa", "--demo"]), 0)
            m_haa.assert_called_once()


if __name__ == "__main__":
    unittest.main()
