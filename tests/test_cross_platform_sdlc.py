"""SDLC, Poetry packaging, and cross-platform (Windows / macOS / Linux) compatibility tests."""

from __future__ import annotations

import sys
import tomllib
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from options_lab.app.notifier import AlertConfig, AlertNotifier  # noqa: E402
from options_lab.app.scheduler import (  # noqa: E402
    build_windows_scheduler_spec,
    render_unix_crontab,
    render_windows_tasks_ps1,
)
from options_lab.cli import main as cli_main  # noqa: E402
from options_lab.cli import resolve_workspace_root  # noqa: E402


class TestCrossPlatformSDLC(unittest.TestCase):
    def test_pyproject_toml_valid_poetry_and_zero_runtime_deps(self) -> None:
        pyproject_path = ROOT / "pyproject.toml"
        self.assertTrue(pyproject_path.exists())
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        self.assertEqual(data["build-system"]["build-backend"], "poetry.core.masonry.api")
        poetry = data["tool"]["poetry"]
        self.assertEqual(poetry["name"], "options-lab")
        self.assertEqual(poetry["scripts"]["options-lab"], "options_lab.cli:main")
        # Pure stdlib runtime guarantee: only 'python' in main dependencies
        self.assertEqual(list(poetry["dependencies"].keys()), ["python"])
        # Package metadata & PEP 561 / __main__ hygiene
        import options_lab
        from options_lab.core.paths import resolve_workspace_root as core_resolve_root

        self.assertEqual(options_lab.__version__, poetry["version"])
        self.assertTrue((ROOT / "src" / "options_lab" / "py.typed").exists())
        self.assertTrue((ROOT / "src" / "options_lab" / "__main__.py").exists())
        self.assertEqual(core_resolve_root(), resolve_workspace_root())

        # Modular Phase B splits remain importable directly and via backward-compatible facades
        from options_lab.app import http_router, journal, valuation, web
        from options_lab.strategies.jdb import advisor as jdb_advisor
        from options_lab.strategies.jdb import report as jdb_report

        self.assertIs(web._make_handler, http_router._make_handler)
        self.assertIs(journal.compute_signal_max_return, valuation.compute_signal_max_return)
        self.assertIs(jdb_advisor.render_markdown_report, jdb_report.render_markdown_report)

        # No hardcoded parents[4] root assumptions left in strategy advisors
        for rel in (
            "src/options_lab/strategies/jade_lizard/advisor.py",
            "src/options_lab/strategies/haa/advisor.py",
            "src/options_lab/strategies/mean_reversion/advisor.py",
            "src/options_lab/strategies/vix_curl/advisor.py",
        ):
            self.assertNotIn("parents[4]", (ROOT / rel).read_text(encoding="utf-8"))

        # Standardized strategy docs filenames across standalone CLI strategies
        for strat_doc in ("jade_lizard", "haa"):
            self.assertTrue((ROOT / "docs" / strat_doc / "strategy_report.md").exists())
            self.assertTrue((ROOT / "docs" / strat_doc / "backtest_results_and_interpretation.md").exists())

    def test_installable_cli_resolves_root_and_runs_help(self) -> None:
        resolved = resolve_workspace_root()
        self.assertTrue((resolved / "run.py").exists())
        rc = cli_main(["--help"])
        self.assertEqual(rc, 0)

    def test_cross_platform_scheduler_renders_windows_and_unix_cron(self) -> None:
        spec = build_windows_scheduler_spec(ROOT, python_exe="python3", profile="small_20k")
        ps1 = render_windows_tasks_ps1(spec)
        cron = render_unix_crontab(spec)
        self.assertIn("schtasks /Create", ps1)
        self.assertIn("*/5 15-22 * * 1-5", cron)
        self.assertIn("30 19 * * 4", cron)
        self.assertIn("15 22 * * 5", cron)
        self.assertIn("digest --profile small_20k", cron)

    def test_cross_platform_desktop_notifier_dispatch_is_safe(self) -> None:
        cfg = AlertConfig(console_enabled=False, desktop_notifications_enabled=True)
        notifier = AlertNotifier(cfg)
        for plat in ("win32", "darwin", "linux"):
            with mock.patch.object(sys, "platform", plat), mock.patch("subprocess.Popen") as popen, mock.patch("shutil.which", return_value="/usr/bin/tool"):
                res = notifier.send("Test Title", "Test Body", severity="ACTION")
                self.assertTrue(res.get("desktop"))
                self.assertEqual(popen.call_count, 1)

    def test_pass1_and_pass2_audit_regression_fixes(self) -> None:
        import datetime as dt
        import json
        import tempfile

        from options_lab.app.db import SignalDB
        from options_lab.app.journal import compute_directional_exposure
        from options_lab.app.market_feed import LiveQuote
        from options_lab.app.scheduler import maybe_run_scheduled_jobs
        from options_lab.app.signal_engine import evaluate_fast_tick
        from options_lab.app.visualizer import build_position_chart_payload
        from options_lab.app.web import SignalAppController
        from options_lab.portfolio.positions import add_position, load_positions, summarize_open_positions

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            pfile = tmp_p / "positions.json"
            db_path = tmp_p / "signals.db"

            # Bug #1: Long JDB open position preserves matched setup_type (C3_BB_BULL_LONG) instead of overwriting!
            pos_long = add_position(
                pfile, sleeve="jdb", symbol="FXI", category="Intl_EM", instrument="option_spread",
                direction="long", qty=1, buying_power_usd=500.0, risk_usd=500.0,
                entry_price=31.0, stop_price=29.5, target_price=50.0, entry_date="2026-12-10",
            )
            with mock.patch("options_lab.app.visualizer.load_or_fetch_yahoo_bars", return_value=[]):
                ch = build_position_chart_payload(
                    pos_long, tmp_p, live_price=32.0,
                    matched_signal={"setup_type": "C3_BB_BULL_LONG", "timeframe": "M", "payload": {}},
                )
            self.assertEqual(ch["setup_type"], "C3_BB_BULL_LONG")
            self.assertTrue(ch["overlays"]["show_bb"])

            # Bug #2: mean_reversion open positions counted in summarize_open_positions & directional exposure (GLD excluded from equity beta)
            add_position(
                pfile, sleeve="mean_reversion", symbol="SPY", category="CME_Micro_MR", instrument="cme_micro_future",
                direction="long", qty=1, buying_power_usd=1350.0, risk_usd=525.0,
                entry_price=580.0, stop_price=565.0, k1_price=590.0, target_price=590.0, entry_date="2026-12-01",
            )
            add_position(
                pfile, sleeve="mean_reversion", symbol="GLD", category="CME_Micro_MR", instrument="cme_micro_future",
                direction="long", qty=1, buying_power_usd=1100.0, risk_usd=400.0,
                entry_price=330.0, stop_price=318.0, target_price=340.0, entry_date="2026-12-15",
            )
            loaded = load_positions(pfile)
            summ = summarize_open_positions(loaded, tf_sleeve_usd=3000.0, tf_target_bp_usd=1000.0, jdb_max_open_risk_usd=1700.0)
            self.assertEqual(summ["mr_open_count"], 2)
            self.assertEqual(summ["mr_used_risk_usd"], 925.0)
            exp = compute_directional_exposure(loaded, jdb_capital=17_000.0)
            # Equity long = FXI ($500) + SPY ($525) = $1,025; GLD ($400) goes to uncorrelated!
            self.assertEqual(exp["equity_long_risk_usd"], 1025.0)
            self.assertEqual(exp["uncorrelated_risk_usd"], 400.0)

            # Bug #3: MR open position emits EXIT_TIME (>= 7 trading days) and NEVER bogus HANDOFF_K1!
            db = SignalDB(db_path)
            now_t = dt.datetime(2026, 12, 18, 16, 0, tzinfo=dt.UTC)
            quotes = {
                "SPY": LiveQuote("SPY", 591.0, 592.0, 580.0, 585.0, 1.0, "REGULAR", now_t.isoformat()),
                "GLD": LiveQuote("GLD", 332.0, 333.0, 330.0, 331.0, 0.3, "REGULAR", now_t.isoformat()),
            }
            evaluate_fast_tick(db, "small_20k", quotes, pfile, now_utc=now_t)
            ev_types = [a["event_type"] for a in db.list_alerts(limit=20)]
            self.assertIn("EXIT_TIME", ev_types)
            self.assertIn("TARGET_HIT", ev_types)
            self.assertNotIn("HANDOFF_K1", ev_types)

            # Bug #4: Mon-Thu >= 16:15 ET auto-syncs daily MR sleeve
            ctrl = SignalAppController(ROOT, db_path=db_path, positions_path=pfile)
            ctrl.db.set_meta("capital_summary_json", json.dumps({"enable_mean_reversion": True}))
            with mock.patch.object(ctrl, "sync_now", return_value={"ok": True}) as m_sync:
                # Tuesday 2026-12-15 16:20 ET = 21:20 UTC
                tue_close = dt.datetime(2026, 12, 15, 21, 20, tzinfo=dt.UTC)
                sched_res = maybe_run_scheduled_jobs(ctrl, now_utc=tue_close)
                self.assertIn("ran_daily_mr_sync", sched_res["actions"])
                self.assertEqual(m_sync.call_count, 1)

            # Bug #9: Custom profile_override persists across SignalAppController restart
            ctrl.db.set_meta("profile_override_json", json.dumps({"name": "custom_barbell_25k_both", "account": 25000.0}))
            ctrl.db.set_meta("active_profile", "custom_barbell_25k_both")
            ctrl2 = SignalAppController(ROOT, db_path=db_path, positions_path=pfile)
            self.assertEqual(ctrl2.active_profile, "custom_barbell_25k_both")
            self.assertIsNotNone(ctrl2.profile_override)
            self.assertEqual(ctrl2.profile_override["account"], 25000.0)

    def test_virtual_global_all_watchlist_and_validation(self) -> None:
        from options_lab.app.web import _validate_watchlist_path
        from options_lab.strategies.jdb.portfolio import load_watchlist_metadata

        # Virtual global_all.json is valid and dynamically composes the 3 canonical packs
        validated = _validate_watchlist_path(ROOT, "config/watchlists/global_all.json")
        self.assertEqual(validated, "config/watchlists/global_all.json")
        syms, cats = load_watchlist_metadata(ROOT / validated)
        self.assertGreaterEqual(len(syms), 150)
        self.assertIn("SPY", cats)
        self.assertIn("RR.L", cats)

        # Non-existent arbitrary watchlists inside config/watchlists/ must be rejected
        with self.assertRaises(ValueError):
            _validate_watchlist_path(ROOT, "config/watchlists/does_not_exist.json")

    def test_wheel_paths_unified_calendar_and_split_signal_engine(self) -> None:
        import datetime as dt
        import tempfile

        from options_lab.app import http_router, signal_engine, sync, watcher
        from options_lab.core import calendar, paths
        from options_lab.strategies.timeflies.advisor import next_weekly_fridays as tf_next_fridays

        # Wheel layout (<site-packages>/options_lab/core/paths.py -> parents[2] has config/profiles.json)
        with tempfile.TemporaryDirectory() as tmp:
            sp = Path(tmp) / "site-packages"
            fake_paths_py = sp / "options_lab" / "core" / "paths.py"
            fake_paths_py.parent.mkdir(parents=True)
            fake_paths_py.write_text("", encoding="utf-8")
            (sp / "config").mkdir(parents=True)
            (sp / "config" / "profiles.json").write_text("{}", encoding="utf-8")
            other_cwd = Path(tmp) / "empty_cwd"
            other_cwd.mkdir()
            with (
                mock.patch.dict("os.environ", {"OPTIONS_LAB_HOME": ""}, clear=False),
                mock.patch.object(paths, "__file__", str(fake_paths_py)),
                mock.patch("pathlib.Path.cwd", return_value=other_cwd),
            ):
                self.assertEqual(paths.resolve_workspace_root(), sp.resolve())

        # Canonical next_weekly_fridays matches TimeFlies advisor across normal & holiday dates
        for d in (dt.date(2026, 11, 5), dt.date(2026, 12, 17), dt.date(2026, 11, 9)):
            f_c, b_c, exit_c = calendar.next_weekly_fridays(d, min_front_dte=6)
            f_t, b_t = tf_next_fridays(d, min_front_dte=6)
            self.assertEqual((f_c, b_c), (f_t, b_t))
            self.assertLess(exit_c, f_c)

        # Signal engine facade cleanly delegates to sync & watcher, and http_router exposes route tables
        self.assertIs(signal_engine.sync_armed_setups, sync.sync_armed_setups)
        self.assertIs(signal_engine.evaluate_fast_tick, watcher.evaluate_fast_tick)
        self.assertIn("/api/state", http_router._GET_API_ROUTES)
        self.assertIn("/api/custom-sync", http_router._POST_API_ROUTES)


if __name__ == "__main__":
    unittest.main()
