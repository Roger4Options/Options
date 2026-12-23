"""Regression tests covering all Phases 1–4 best-practices improvements."""

from __future__ import annotations

import ast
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
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from options_lab.app.db import SignalDB  # noqa: E402
from options_lab.app.discovery import (  # noqa: E402
    ADR_CANONICAL_MAP,
    analyze_single_ticker,
    deduplicate_cross_listed_symbols,
)
from options_lab.app.web import SignalAppController, _make_handler  # noqa: E402
from options_lab.core.calendar import is_us_market_holiday, snap_occ_friday_expiry  # noqa: E402
from options_lab.core.data import Bar  # noqa: E402
from options_lab.core.http import validate_public_https_url  # noqa: E402
from options_lab.core.instruments import build_vertical_spread_proposal, select_most_efficient_instrument  # noqa: E402
from options_lab.core.metrics import compute_max_drawdown_pct, compute_profit_factor  # noqa: E402
from options_lab.core.pricing import black_scholes_price  # noqa: E402
from options_lab.core.profiles import load_profiles_config, validate_profile_dict  # noqa: E402
from options_lab.core.storage import atomic_write_json, file_lock  # noqa: E402
from options_lab.portfolio.barbell import BarbellConfig, render_markdown_report  # noqa: E402
from options_lab.portfolio.positions import add_position  # noqa: E402
from options_lab.strategies.jdb.advisor import AdvisorConfig  # noqa: E402
from options_lab.strategies.jdb.options_check import load_setups_from_json  # noqa: E402


class TestBestPracticesReviewFixes(unittest.TestCase):
    def test_zero_upward_layer_violations_in_src(self) -> None:
        """Architecture DAG invariant: core must not import app/strategies/portfolio; strategies must not import app/portfolio."""
        src_root = ROOT / "src" / "options_lab"
        violations: list[str] = []
        for py in sorted(src_root.rglob("*.py")):
            parts = py.relative_to(src_root).parts
            layer = parts[0] if len(parts) > 1 else "root"
            tree = ast.parse(py.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("options_lab."):
                    target = node.module.split(".")[1]
                    if (layer == "core" and target != "core") or (layer == "strategies" and target in ("app", "portfolio")):
                        violations.append(f"{py.relative_to(ROOT)}:{node.lineno} ({layer} -> {node.module})")
        self.assertEqual(violations, [], f"Upward dependency violations found: {violations}")

    def test_discovery_passes_include_backtest_false_and_reads_tier1_keys(self) -> None:
        """Phase 1A: analyze_single_ticker must pass include_backtest=False and read tier1_actionable_picks."""
        bars = [
            Bar(dt.date(2025, 1, 2) + dt.timedelta(days=i), 100.0 + i * 0.1, 102.0 + i * 0.1, 99.0 + i * 0.1, 101.0 + i * 0.1)
            for i in range(280)
        ]
        captured_kwargs: dict[str, object] = {}

        def _fake_run_advisor(*args: object, **kwargs: object) -> dict[str, object]:
            captured_kwargs.update(kwargs)
            return {
                "tier1_actionable_picks": [
                    {
                        "timeframe": "W",
                        "direction": "long",
                        "component": "C1_MA_BREAK_LONG",
                        "signal_entry": 120.0,
                        "signal_stop": 110.0,
                        "signal_target": 180.0,
                    }
                ],
                "tier2_armed_limit_picks": [],
                "possible_setups_now": [],
            }

        with mock.patch("options_lab.app.discovery.run_advisor", side_effect=_fake_run_advisor):
            res = analyze_single_ticker("TEST", bars, category="Tech")

        self.assertIs(captured_kwargs.get("include_backtest"), False)
        self.assertEqual(res["primary_opportunity"], "JDB_TIER1_W")
        self.assertIn("JDB_TIER1_W", res["badges"])
        self.assertEqual(res["entry_price"], 120.0)
        self.assertEqual(res["stop_price"], 110.0)
        self.assertEqual(res["target_price"], 180.0)

    def test_instruments_selector_reads_canonical_spread_keys(self) -> None:
        acfg = AdvisorConfig(account_size=20_000.0, risk_per_trade=0.03)
        sp = build_vertical_spread_proposal("short", 200.0, 150.0, 0.30, 510.0, acfg)
        best = select_most_efficient_instrument({"option_spread": sp}, default_1r_usd=510.0)
        self.assertIn("Bear Put Spread", best["best_label"])
        self.assertGreater(best["max_profit_usd"], 0.0)

    def test_barbell_supports_auto_and_emini_instrument_modes(self) -> None:
        for mode in ("auto", "emini"):
            bcfg = BarbellConfig(jdb_instrument=mode)  # type: ignore[arg-type]
            self.assertEqual(bcfg.jdb_instrument, mode)
            fake_rep = {
                "generated_at": "2026-12-22T10:00:00",
                "as_of": "2026-12-22",
                "capital_allocation": {
                    "total_account_usd": 20000.0,
                    "account_tier": "SMALL",
                    "jdb_instrument_mode": mode,
                    "timeflies_sleeve_usd": 3000.0,
                    "timeflies_sleeve_pct": 15.0,
                    "timeflies_target_bp_usd": 1000.0,
                    "tf_deployed_bp_usd": 1000.0,
                    "tf_cash_buffer_usd": 2000.0,
                    "jdb_sleeve_usd": 17000.0,
                    "jdb_sleeve_pct": 85.0,
                    "tf_selected_symbol": "XSP",
                    "tf_weekly_target_usd": 100.0,
                    "tf_weekly_hard_stop_usd": 180.0,
                    "jdb_1r_usd": 510.0,
                    "jdb_1r_pct_of_total": 2.55,
                    "jdb_max_open_risk_usd": 1700.0,
                    "combined_max_risk_usd": 1880.0,
                    "combined_max_risk_pct_of_total": 9.4,
                },
                "combined_posture": {
                    "jdb_macro_verdict": "BULL",
                    "timeflies_vol_verdict": "OK",
                    "breadth_above_ema20_pct": 60,
                    "breadth_above_ma200_pct": 65,
                    "semis_below_ema20": "1/10",
                },
                "active_positions": {},
                "barbell_backtest": None,
                "sleeve1_timeflies": {"selected_candidate": None, "all_candidates": []},
                "sleeve2_jdb": {
                    "macro_regime": {},
                    "tier1_actionable_picks": [],
                    "tier2_armed_limit_picks": [],
                    "possible_setups_now": [],
                    "tier3_early_radar": [],
                },
            }
            md = render_markdown_report(fake_rep)
            self.assertIn(mode.upper(), md)

    def test_european_put_call_parity_and_ssrf_rfc1918_blocks(self) -> None:
        # Deep-ITM European put: C - P = S - K*e^(-rT)
        import math

        s, k, t, r, v = 80.0, 150.0, 1.0, 0.05, 0.20
        c = black_scholes_price(s, k, t, r, v, "call")
        p = black_scholes_price(s, k, t, r, v, "put")
        self.assertAlmostEqual(c - p, s - k * math.exp(-r * t), places=6)

        # SSRF blocks private RFC 1918, IPv6 ULA, loopback, HTTP, embedded credentials
        for bad_url in (
            "http://example.com/feed.xml",
            "https://10.0.0.1/secret",
            "https://192.168.1.10/admin",
            "https://172.16.0.5/internal",
            "https://[fd00::1]/meta",
            "https://user:pass@example.com/feed",
            "https://metadata.internal/latest",
        ):
            with self.assertRaises(ValueError):
                validate_public_https_url(bad_url, resolve_dns=False)
        self.assertEqual(
            validate_public_https_url("https://rss.app/feeds/abc.xml", resolve_dns=False),
            "https://rss.app/feeds/abc.xml",
        )

    def test_calendar_nyse_rule_7_2_nyd_metrics_and_sqlite_transaction_rollback(self) -> None:
        # NYSE Rule 7.2: when Jan 1 falls on Saturday (2028-01-01, 2022-01-01), NYSE stays OPEN on Friday Dec 31
        self.assertFalse(is_us_market_holiday(dt.date(2027, 12, 31)))
        self.assertFalse(is_us_market_holiday(dt.date(2021, 12, 31)))
        # When Jan 1 falls on Sunday (2023-01-01), NYSE observes Monday Jan 2 as a holiday
        self.assertTrue(is_us_market_holiday(dt.date(2023, 1, 2)))
        self.assertEqual(snap_occ_friday_expiry(dt.date(2026, 12, 18), 7), dt.date(2026, 12, 24))
        self.assertEqual(compute_max_drawdown_pct([100.0, 120.0, 90.0, 110.0]), 25.0)
        self.assertEqual(compute_profit_factor([100.0, 0.0]), 99.9)
        self.assertIsNone(compute_profit_factor([100.0], cap_when_no_losses=None))

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            db = SignalDB(tdir / "tx.db")
            try:
                with db.transaction():
                    db.set_meta("tx_key", "should_rollback")
                    raise RuntimeError("boom")
            except RuntimeError:
                pass
            self.assertEqual(db.get_meta("tx_key"), "")

            # Cross-process storage lock + atomic write
            jp = tdir / "state.json"
            with file_lock(jp):
                atomic_write_json(jp, {"ok": True})
            self.assertTrue(json.loads(jp.read_text(encoding="utf-8"))["ok"])

            # Positions input validation
            with self.assertRaises(ValueError):
                add_position(tdir / "p.json", "jdb", "SPY", "US", "option_spread", "long", 0, 500.0, 500.0)

            # Options-check uses ValueError (not assert) on invalid quote count
            bad_quotes = tdir / "bad_q.json"
            bad_quotes.write_text(json.dumps({"setups": [{"ticker": "SPY", "direction": "long", "spot": 500, "quotes": []}]}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_setups_from_json(bad_quotes)

    def test_profiles_validation_and_adr_deduplication(self) -> None:
        cfg = load_profiles_config(ROOT / "config" / "profiles.json")
        self.assertGreaterEqual(len(cfg["profiles"]), 6)
        with self.assertRaises(ValueError):
            validate_profile_dict("bad", {"account": -100, "jdb_risk": 0.01, "jdb_instrument": "both", "strategy_mode": "barbell"})
        with self.assertRaises(ValueError):
            validate_profile_dict("bad2", {"account": 20000, "jdb_risk": 0.01, "jdb_instrument": "invalid_inst", "strategy_mode": "barbell"})

        self.assertIn("RYCEY", ADR_CANONICAL_MAP)
        deduped, cat_out = deduplicate_cross_listed_symbols(
            ["RR.L", "RYCEY", "ASML.AS", "ASML", "NVDA"],
            {"RR.L": "EU_Defense", "RYCEY": "US_ADR", "ASML.AS": "Semis", "ASML": "Semis", "NVDA": "Semis"},
        )
        self.assertEqual(deduped, ["RR.L", "ASML.AS", "NVDA"])
        self.assertNotIn("RYCEY", cat_out)
        self.assertNotIn("ASML", cat_out)

    def test_http_strict_csp_js_modules_and_discovery_jdb_feed_routes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            alerts_path = tdir / "alerts.json"
            alerts_path.write_text('{"console_enabled": false, "desktop_notifications_enabled": false}\n', encoding="utf-8")
            ctrl = SignalAppController(
                root_dir=ROOT,
                profile_name="small_20k",
                db_path=tdir / "s.db",
                positions_path=tdir / "p.json",
                alerts_cfg_path=alerts_path,
                cache_dir=tdir / "cache",
            )
            srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(ctrl))
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                with urllib.request.urlopen(f"{base}/", timeout=5) as r:
                    csp = r.headers.get("Content-Security-Policy", "")
                    self.assertIn("script-src 'self';", csp)
                    self.assertNotIn("script-src 'self' 'unsafe-inline'", csp)

                # Serve /js/* modules & block path traversal
                for mod in (
                    "formatters.js",
                    "api.js",
                    "a11y.js",
                    "charts.js",
                    "action_desk.js",
                    "discovery.js",
                    "jdb_feed.js",
                    "portfolio.js",
                    "modals.js",
                ):
                    with urllib.request.urlopen(f"{base}/js/{mod}", timeout=5) as r:
                        self.assertEqual(r.status, 200)
                        self.assertIn("export ", r.read().decode("utf-8"))

                with self.assertRaises(urllib.error.HTTPError) as ctx404:
                    urllib.request.urlopen(f"{base}/js/../index.html", timeout=5)
                self.assertEqual(ctx404.exception.code, 404)

                # Discovery & JDB Feed GET routes + standardized 404 {"ok": false}
                for ep in ("/api/discovery/watchlist", "/api/jdb-feed"):
                    with urllib.request.urlopen(f"{base}{ep}", timeout=5) as r:
                        data = json.loads(r.read().decode("utf-8"))
                        self.assertTrue(data["ok"])

                with self.assertRaises(urllib.error.HTTPError) as ctx_unk:
                    urllib.request.urlopen(f"{base}/api/does-not-exist", timeout=5)
                self.assertEqual(ctx_unk.exception.code, 404)
                body404 = json.loads(ctx_unk.exception.read().decode("utf-8"))
                self.assertIs(body404.get("ok"), False)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_open_timeflies_position_chart_anchors_at_entry_and_tracks_live_position(self) -> None:
        from options_lab.app.visualizer import build_position_chart_payload
        from options_lab.portfolio.positions import Position

        pos = Position(
            id="TF-2026-12-17-IWM",
            sleeve="timeflies",
            status="open",
            symbol="IWM",
            category="TimeFlies_Income",
            instrument="option_5leg",
            direction="neutral",
            qty=1,
            entry_date="2026-12-17",
            buying_power_usd=271.78,
            risk_usd=49.0,
            entry_price=264.59,
            stop_price=247.72,
            target_price=266.03,
            exit_by_date="2026-12-22",
        )
        chart = build_position_chart_payload(pos, ROOT / "data" / "cache", live_price=267.59)
        self.assertEqual(chart["chart_type"], "timeflies_payoff")
        self.assertTrue(chart["is_open_position"])
        self.assertEqual(chart["entry_spot"], 264.59)
        self.assertEqual(chart["spot"], 267.59)
        self.assertAlmostEqual(chart["current_move_pct"], 1.13, places=2)
        self.assertFalse(chart["inside_breakevens"])
        self.assertIsNotNone(chart["est_live_pnl_usd"])
        self.assertLess(chart["est_live_pnl_usd"], 0.0)
        self.assertEqual(chart["hard_exit_date"], "2026-12-22")
        self.assertEqual(chart["front_expiry"], "2026-12-24")


if __name__ == "__main__":
    unittest.main()
