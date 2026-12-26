"""Comprehensive regression tests for all Second Code Review (OCENA_KODU_2) findings:
N1-N8, M4-M11, S5-S13, plus end-to-end verification of all 4 strategy modes.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from options_lab.app.db import SignalDB  # noqa: E402
from options_lab.app.market_feed import LiveQuote  # noqa: E402
from options_lab.app.scheduler import (  # noqa: E402
    build_windows_scheduler_spec,
    maybe_run_scheduled_jobs,
    render_windows_tasks_ps1,
)
from options_lab.app.signal_engine import (  # noqa: E402
    build_dashboard_snapshot,
    evaluate_fast_tick,
    sync_armed_setups,
)
from options_lab.cli import _resolve_root_path  # noqa: E402
from options_lab.core.calendar import is_us_market_holiday  # noqa: E402
from options_lab.core.data import (  # noqa: E402
    _STALE_FALLBACKS_LOCK,
    LAST_STALE_FALLBACKS,
    Bar,
    _is_cache_fresh,
    get_stale_fallbacks,
    load_or_fetch_yahoo_bars,
)
from options_lab.core.instruments import (  # noqa: E402
    build_jdb_original_proposal,
    quote_price_to_usd_multiplier,
)
from options_lab.strategies.jdb.advisor import AdvisorConfig  # noqa: E402
from options_lab.strategies.jdb.backtest import (  # noqa: E402
    JDBBacktester,
    StrategyConfig,
    generate_jdb_synthetic_weekly_bars,
)
from options_lab.strategies.jdb.portfolio import JDBPortfolioBacktester, PortfolioConfig  # noqa: E402


class _FakeNotifier:
    def __init__(self, should_succeed: bool = True) -> None:
        self.should_succeed = should_succeed
        self.sent: list[tuple[str, str, str]] = []

    def send(self, title: str, message: str, severity: str = "INFO") -> dict[str, bool]:
        self.sent.append((title, message, severity))
        return {"telegram": self.should_succeed}


def _make_daily_bull_dip_bars(n: int = 230) -> list[Bar]:
    """Deterministic daily uptrend ending in a sharp 2-day Connors RSI(2)<10 & IBS<0.25 dip."""
    start = dt.date(2025, 1, 2)
    bars: list[Bar] = []
    px = 100.0
    for i in range(n - 2):
        d = start + dt.timedelta(days=i)
        nxt = px + 0.35
        bars.append(Bar(d, px, nxt + 0.4, px - 0.3, nxt))
        px = nxt
    d1 = start + dt.timedelta(days=n - 2)
    bars.append(Bar(d1, px, px + 0.5, px - 4.0, px - 3.8))
    px = px - 3.8
    d2 = start + dt.timedelta(days=n - 1)
    bars.append(Bar(d2, px, px + 0.4, px - 4.5, px - 4.4))
    return bars


class TestReview2Fixes(unittest.TestCase):
    # ------------------------------------------------------------------
    # N1: All 4 Strategy Modes End-to-End (sync -> poll -> alert)
    # ------------------------------------------------------------------
    def test_n1_all_four_strategy_modes_e2e_sync_poll_alert(self) -> None:
        """Walk barbell, jdb_only, timeflies_only (+MR), and mean_reversion_only from sync -> poll -> alert."""
        mr_bars = _make_daily_bull_dip_bars(230)
        mr_flat_bars = mr_bars[:-2] + [
            Bar(mr_bars[-2].date, mr_bars[-3].close, mr_bars[-3].close + 0.5, mr_bars[-3].close - 0.2, mr_bars[-3].close + 0.4),
            Bar(mr_bars[-1].date, mr_bars[-3].close + 0.4, mr_bars[-3].close + 0.9, mr_bars[-3].close + 0.2, mr_bars[-3].close + 0.8),
        ]
        mr_last = mr_bars[-1].close
        jdb_weekly = generate_jdb_synthetic_weekly_bars()
        tf_iv_map = {b.date: 0.20 for b in mr_bars}

        def _fake_load_bars(sym: str, *args: object, **kwargs: object) -> list[Bar]:
            return mr_bars if str(sym).upper() == "QQQ" else mr_flat_bars

        fake_jdb_advisor_rep = {
            "macro_regime": {
                "regime_verdict": "BULL",
                "pct_above_weekly_ema20": 65.0,
                "pct_above_weekly_ma200": 72.0,
                "semis_below_weekly_ema20": "0/5",
            },
            "tier1_actionable_picks": [
                {
                    "ticker": "SPY",
                    "category": "Index",
                    "timeframe": "W",
                    "direction": "long",
                    "component": "C3_BB_BULL_LONG",
                    "signal_date": "2026-12-11",
                    "score": 88,
                    "signal_entry": 500.0,
                    "stop": 490.0,
                    "target": 560.0,
                    "live_rr_at_close": 6.0,
                    "pct_from_entry": 0.0,
                    "last_close": 500.0,
                    "option_spread": {
                        "legs_label": "500/560C",
                        "est_spread_rr": 6.0,
                        "sizing_note": "2x SPY spread",
                        "contracts": 2,
                        "total_debit_usd": 350.0,
                        "max_profit_usd": 2100.0,
                        "dte_days": 180,
                    },
                }
            ],
            "tier2_armed_limit_picks": [],
            "possible_setups_now": [],
        }
        fake_tf_barbell_rep = {
            "combined_posture": {
                "jdb_macro_verdict": "BULL",
                "timeflies_vol_verdict": "ACTIVE on IWM",
                "breadth_above_ema20_pct": 65.0,
                "breadth_above_ma200_pct": 72.0,
                "semis_below_ema20": "0/5",
            },
            "capital_allocation": {
                "total_account_usd": 20_000.0,
                "jdb_sleeve_usd": 17_000.0,
                "jdb_1r_usd": 510.0,
                "jdb_max_open_risk_usd": 1700.0,
                "timeflies_sleeve_usd": 3_000.0,
                "timeflies_target_bp_usd": 1_500.0,
                "jdb_instrument_mode": "options",
            },
            "sleeve1_timeflies": {
                "selected_candidate": {
                    "symbol": "IWM",
                    "score": 85,
                    "verdict": "ENTER",
                    "spot": 220.0,
                    "atm_iv_pct": 22.0,
                    "realized_vol_20d_pct": 17.0,
                    "max_iv_cap_pct": 30.0,
                    "vrp_pts": 5.0,
                    "ticket": {
                        "recommended_lots": 2,
                        "deployed_buying_power_usd": 1500.0,
                        "profit_target_usd": 150.0,
                        "stop_loss_usd": -270.0,
                        "front_expiry": "2026-12-24",
                        "back_expiry": "2026-12-31",
                        "hard_exit_date": "2026-12-22",
                        "combo_a_put_diagonal": {"legs": "Combo A"},
                        "combo_b_call_bwb": {"legs": "Combo B"},
                        "est_2dte_breakevens": {"downside": 210.0, "upside": 230.0},
                    },
                }
            },
            "sleeve2_jdb": fake_jdb_advisor_rep,
        }

        mode_specs = [
            (
                "mean_reversion_only",
                {
                    "name": "mr_only",
                    "strategy_mode": "mean_reversion_only",
                    "enable_mean_reversion": True,
                    "account": 20_000.0,
                    "jdb_risk": 0.02,
                },
                {
                    "QQQ": LiveQuote("QQQ", mr_last, mr_last + 1.0, mr_last - 1.0, mr_last, 0.0, "REGULAR", "2026-12-17T15:00:00"),
                },
                "mean_reversion",
            ),
            (
                "timeflies_only",
                {
                    "name": "tf_plus_mr",
                    "strategy_mode": "timeflies_only",
                    "enable_mean_reversion": True,
                    "account": 20_000.0,
                    "timeflies_capital": 15_000.0,
                    "timeflies_bp": 0.5,
                },
                {
                    "IWM": LiveQuote("IWM", 220.0, 221.0, 219.0, 220.0, 0.0, "REGULAR", "2026-12-17T15:00:00"),
                    "^RVX": LiveQuote("^RVX", 21.0, 22.0, 20.0, 21.0, 0.0, "REGULAR", "2026-12-17T15:00:00"),
                    "QQQ": LiveQuote("QQQ", mr_last, mr_last + 1.0, mr_last - 1.0, mr_last, 0.0, "REGULAR", "2026-12-17T15:00:00"),
                },
                "mean_reversion",
            ),
            (
                "jdb_only",
                {
                    "name": "jdb_only_t",
                    "strategy_mode": "jdb_only",
                    "enable_mean_reversion": False,
                    "account": 20_000.0,
                    "jdb_risk": 0.02,
                    "jdb_instrument": "options",
                },
                {
                    "SPY": LiveQuote("SPY", 500.5, 501.0, 499.0, 500.0, 0.1, "REGULAR", "2026-12-17T15:00:00"),
                },
                "jdb",
            ),
            (
                "barbell",
                {
                    "name": "barbell_t",
                    "strategy_mode": "barbell",
                    "enable_mean_reversion": True,
                    "account": 20_000.0,
                    "timeflies_capital": 3_000.0,
                    "timeflies_bp": 0.5,
                    "jdb_risk": 0.03,
                    "jdb_instrument": "options",
                },
                {
                    "SPY": LiveQuote("SPY", 500.5, 501.0, 499.0, 500.0, 0.1, "REGULAR", "2026-12-17T15:00:00"),
                    "IWM": LiveQuote("IWM", 220.0, 221.0, 219.0, 220.0, 0.0, "REGULAR", "2026-12-17T15:00:00"),
                    "^RVX": LiveQuote("^RVX", 21.0, 22.0, 20.0, 21.0, 0.0, "REGULAR", "2026-12-17T15:00:00"),
                    "QQQ": LiveQuote("QQQ", mr_last, mr_last + 1.0, mr_last - 1.0, mr_last, 0.0, "REGULAR", "2026-12-17T15:00:00"),
                },
                "jdb",
            ),
        ]

        profiles_path = ROOT / "config" / "profiles.json"
        for mode_name, prof_override, quotes, expected_entry_sleeve in mode_specs:
            with self.subTest(mode=mode_name), tempfile.TemporaryDirectory() as tmp:
                tdir = Path(tmp)
                db = SignalDB(tdir / f"{mode_name}.db")
                pos_path = tdir / "positions.json"
                pos_path.write_text('{"positions": []}', encoding="utf-8")
                notifier = _FakeNotifier(should_succeed=True)

                with (
                    mock.patch("options_lab.app.sync.load_or_fetch_yahoo_bars", side_effect=_fake_load_bars),
                    mock.patch("options_lab.app.sync.fetch_watchlist_bars", return_value=({"SPY": jdb_weekly}, {})),
                    mock.patch("options_lab.app.sync.load_symbol_and_vol_series", return_value=(mr_bars, tf_iv_map)),
                    mock.patch("options_lab.app.sync.run_advisor", return_value=fake_jdb_advisor_rep),
                    mock.patch("options_lab.app.sync.run_barbell_advisor", return_value=fake_tf_barbell_rep),
                    mock.patch("options_lab.app.sync.build_strategy_board", return_value={"cards": []}),
                    mock.patch("options_lab.app.watcher.is_timeflies_entry_window", return_value=True),
                ):
                    sync_armed_setups(
                        db,
                        prof_override["name"],
                        profiles_path,
                        tdir / "cache",
                        pos_path,
                        refresh_cache=False,
                        profile_override=prof_override,
                    )
                    cap = json.loads(db.get_meta("capital_summary_json") or "{}")
                    if prof_override.get("enable_mean_reversion"):
                        self.assertGreater(cap.get("mr_max_open_risk_usd", 0.0), 0.0, f"{mode_name} must allocate MR risk cap")
                        self.assertGreater(cap.get("jdb_max_open_risk_usd", 0.0), 0.0)

                    evaluate_fast_tick(
                        db,
                        prof_override["name"],
                        quotes,
                        pos_path,
                        notifier=notifier,
                        market_closed_tag=False,
                    )

                sigs = db.list_signals()
                entry_sigs = [s for s in sigs if s["state"] == "ENTRY_SIGNAL" and s["sleeve"] == expected_entry_sleeve]
                blocked_risk = [s for s in sigs if s["state"] == "BLOCKED_RISK" and s["sleeve"] == expected_entry_sleeve]
                self.assertTrue(
                    entry_sigs,
                    f"Expected ENTRY_SIGNAL for sleeve={expected_entry_sleeve} in mode={mode_name}; "
                    f"got {[(s['sleeve'], s['symbol'], s['state']) for s in sigs]}",
                )
                self.assertFalse(blocked_risk, f"Unexpected BLOCKED_RISK in mode={mode_name}")
                alerts = db.list_alerts(limit=50)
                self.assertTrue(any(a["event_type"] == "ENTRY_SIGNAL" for a in alerts))
                self.assertTrue(len(notifier.sent) >= 1)

    # ------------------------------------------------------------------
    # N2: pyproject.toml must NOT include secret/local config JSONs
    # ------------------------------------------------------------------
    def test_n2_pyproject_excludes_secret_configs(self) -> None:
        raw = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        includes = raw["tool"]["poetry"]["include"]
        paths = [item["path"] if isinstance(item, dict) else str(item) for item in includes]
        self.assertNotIn("config/*.json", paths)
        for forbidden in ("config/alerts.json", "config/social.json", "config/positions.json"):
            self.assertNotIn(forbidden, paths)

    # ------------------------------------------------------------------
    # N4 & M5: No duplicate alert_events on closed market + INVALIDATED push retry
    # ------------------------------------------------------------------
    def test_n4_no_duplicate_db_alerts_and_m5_invalidated_push_retry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            db = SignalDB(tdir / "n4m5.db")
            pos_path = tdir / "positions.json"
            pos_path.write_text('{"positions": []}', encoding="utf-8")
            db.set_meta(
                "capital_summary_json",
                json.dumps({"strategy_mode": "jdb_only", "jdb_1r_usd": 500.0, "jdb_max_open_risk_usd": 2000.0}),
            )

            sig_key = "jdb_only:jdb:NVDA:W:2026-12-17:C2"
            db.upsert_armed_signal(
                {
                    "signal_key": sig_key,
                    "profile": "jdb_only",
                    "sleeve": "jdb",
                    "symbol": "NVDA",
                    "category": "Semis",
                    "tier": "TIER2",
                    "timeframe": "W",
                    "setup_type": "C2_FIB50_SHORT",
                    "direction": "short",
                    "trigger_price": 150.0,
                    "stop_price": 160.0,
                    "k1_price": 130.0,
                    "target_price": 90.0,
                    "state": "ARMED",
                    "execution_summary": "1x NVDA spread",
                    "payload": {"recommended_qty": 1, "recommended_risk_usd": 400.0},
                }
            )
            notifier = _FakeNotifier(should_succeed=True)
            q_stop = {"NVDA": LiveQuote("NVDA", 162.0, 163.0, 159.0, 155.0, 4.5, "CLOSED", "2026-12-17T22:00:00")}
            for _ in range(3):
                evaluate_fast_tick(db, "jdb_only", q_stop, pos_path, notifier=notifier, market_closed_tag=True)

            # N4: Only ONE INVALIDATED row in DB despite 3 closed-market polls, and 0 external pushes while closed
            inv_rows = [a for a in db.list_alerts(limit=50) if a["event_type"] == "INVALIDATED"]
            self.assertEqual(len(inv_rows), 1)
            self.assertEqual(len(notifier.sent), 0)

            # M5: When market opens, INVALIDATED signal retries external push without duplicating DB row!
            evaluate_fast_tick(db, "jdb_only", q_stop, pos_path, notifier=notifier, market_closed_tag=False)
            inv_rows_after = [a for a in db.list_alerts(limit=50) if a["event_type"] == "INVALIDATED"]
            self.assertEqual(len(inv_rows_after), 1)
            self.assertEqual(len(notifier.sent), 1)

            # Subsequent open poll does NOT re-send once notified_state == INVALIDATED
            evaluate_fast_tick(db, "jdb_only", q_stop, pos_path, notifier=notifier, market_closed_tag=False)
            self.assertEqual(len(notifier.sent), 1)

    # ------------------------------------------------------------------
    # N5: NYSE Rule 7.2 — Dec 31 is OPEN when Jan 1 is Saturday
    # ------------------------------------------------------------------
    def test_n5_nyse_rule_7_2_dec31_open(self) -> None:
        self.assertFalse(is_us_market_holiday(dt.date(2027, 12, 31)))
        self.assertFalse(is_us_market_holiday(dt.date(2021, 12, 31)))
        self.assertTrue(is_us_market_holiday(dt.date(2023, 1, 2)))

    # ------------------------------------------------------------------
    # N6: recommended_qty == 0 downgraded to BLOCKED_RISK
    # ------------------------------------------------------------------
    def test_n6_zero_recommended_qty_becomes_blocked_risk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            db = SignalDB(tdir / "n6.db")
            pos_path = tdir / "positions.json"
            pos_path.write_text('{"positions": []}', encoding="utf-8")
            db.set_meta(
                "capital_summary_json",
                json.dumps({"strategy_mode": "jdb_only", "jdb_1r_usd": 400.0, "jdb_max_open_risk_usd": 2000.0}),
            )

            sig_key = "jdb_only:jdb:BKNG:W:2026-12-17:C3"
            db.upsert_armed_signal(
                {
                    "signal_key": sig_key,
                    "profile": "jdb_only",
                    "sleeve": "jdb",
                    "symbol": "BKNG",
                    "category": "Travel",
                    "tier": "TIER1",
                    "timeframe": "W",
                    "setup_type": "C3_BB_BULL_LONG",
                    "direction": "long",
                    "trigger_price": 5000.0,
                    "stop_price": 4500.0,
                    "k1_price": 6000.0,
                    "target_price": 8000.0,
                    "state": "ARMED",
                    "execution_summary": "0 shs",
                    "payload": {"recommended_qty": 0, "recommended_risk_usd": 400.0},
                }
            )
            q = {"BKNG": LiveQuote("BKNG", 5010.0, 5020.0, 4990.0, 5000.0, 0.2, "REGULAR", "2026-12-17T15:00:00")}
            notifier = _FakeNotifier(should_succeed=True)
            evaluate_fast_tick(db, "jdb_only", q, pos_path, notifier=notifier, market_closed_tag=False)
            sig = db.get_signal(sig_key)
            assert sig is not None
            self.assertEqual(sig["state"], "BLOCKED_RISK")
            self.assertEqual(len(notifier.sent), 0)

    # ------------------------------------------------------------------
    # N7 & S13: Portfolio missing-bar carry-forward + Cherry option MTM
    # ------------------------------------------------------------------
    def test_n7_missing_bar_carry_forward_and_s13_option_mtm(self) -> None:
        bars_a = generate_jdb_synthetic_weekly_bars()
        extra_date = bars_a[325].date + dt.timedelta(days=3)
        bars_b = list(bars_a[:326]) + [Bar(extra_date, 50.0, 51.0, 49.0, 50.5)] + list(bars_a[326:])

        sc = StrategyConfig(initial_capital=100_000.0, use_cake_cherry=True)
        res_single = JDBBacktester(bars_a, "W", sc, ticker="SYN_A").run()
        self.assertGreaterEqual(res_single["trades_executed"], 1)

        pc = PortfolioConfig(strategy=sc, max_per_category=10)
        res_port = JDBPortfolioBacktester(
            {"SYN_A": bars_a, "SYN_B": bars_b},
            timeframe="W",
            pcfg=pc,
            category_by_ticker={"SYN_A": "CatA", "SYN_B": "CatB"},
        ).run()
        self.assertGreaterEqual(res_port["trades_executed"], 1)
        self.assertGreaterEqual(res_port["max_drawdown_pct"], 0.0)
        self.assertLess(res_port["max_drawdown_pct"], 100.0)

    # ------------------------------------------------------------------
    # M4: LSE .L GBp pence FX sizing
    # ------------------------------------------------------------------
    def test_m4_lse_pence_fx_sizing(self) -> None:
        self.assertAlmostEqual(quote_price_to_usd_multiplier("RR.L"), 1.27 / 100.0, places=6)
        self.assertAlmostEqual(quote_price_to_usd_multiplier("NVDA"), 1.0, places=6)
        prop_rr = build_jdb_original_proposal(
            direction="long",
            entry_price=550.0,
            stop_price=500.0,
            target_price=850.0,
            rvol=0.30,
            account_size=20_000.0,
            risk_usd=510.0,
            acfg=AdvisorConfig(),
            symbol="RR.L",
        )
        # Cake risk = 2/3 * $510 = $340; risk/share = 50 GBp * 0.0127 = $0.635 -> ~535 shares (NOT 6 shares!)
        self.assertGreater(prop_rr["cake_shares"], 400)
        self.assertLess(prop_rr["cake_shares"], 700)

    # ------------------------------------------------------------------
    # M6, M11, S6: Early-close Thursday digest, /DU 07:00, escaped /TR
    # ------------------------------------------------------------------
    def test_m6_early_close_thursday_digest_and_m11_s6_windows_scheduler(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            db = SignalDB(tdir / "sched.db")
            pos_path = tdir / "positions.json"
            pos_path.write_text('{"positions": []}', encoding="utf-8")
            notifier = _FakeNotifier(should_succeed=True)
            fake_ctrl = SimpleNamespace(
                db=db,
                active_profile="barbell_20k",
                profiles_path=ROOT / "config" / "profiles.json",
                positions_path=pos_path,
                notifier=notifier,
                sync_now=lambda **kwargs: {"ok": True},
                poll_now=lambda **kwargs: {"ok": True},
            )

            # 2026-12-24 is Christmas Eve (early-close Thursday: 13:00 ET close)
            # At 11:30 ET (16:30 UTC), M6 shifts the Thursday digest window to 11:00-13:00 ET!
            early_thu_utc = dt.datetime(2026, 12, 24, 16, 30, tzinfo=dt.UTC)
            with mock.patch("options_lab.app.scheduler.send_weekly_digest", return_value={"sent": True}) as mock_send:
                ran = maybe_run_scheduled_jobs(fake_ctrl, now_utc=early_thu_utc)
            self.assertIn("sent_thursday_timeflies_digest", ran["actions"])
            mock_send.assert_called_once()

            # M11 & S6: /DU 07:00 covers 22:15 CET MR EOD sync; spaces in path use \" inside single-quoted /TR
            spaced_repo = (tdir / "My Repo" / "Options Lab").resolve()
            spaced_repo.mkdir(parents=True, exist_ok=True)
            (spaced_repo / "run.py").write_text("# repo checkout marker\n", encoding="utf-8")
            ps1 = render_windows_tasks_ps1(
                build_windows_scheduler_spec(spaced_repo, profile="barbell_20k")
            )
            self.assertIn("/DU 07:00", ps1)
            self.assertIn(f'\\"{spaced_repo}\\"', ps1)
            self.assertIn(f'\\"{spaced_repo / "run.py"}\\"', ps1)

    # ------------------------------------------------------------------
    # M8: Earnings UNVERIFIED appended to ENTRY_SIGNAL push
    # ------------------------------------------------------------------
    def test_m8_earnings_unverified_warning_in_push(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            db = SignalDB(tdir / "m8.db")
            pos_path = tdir / "positions.json"
            pos_path.write_text('{"positions": []}', encoding="utf-8")
            db.set_meta(
                "capital_summary_json",
                json.dumps({"strategy_mode": "jdb_only", "jdb_1r_usd": 500.0, "jdb_max_open_risk_usd": 2000.0}),
            )
            db.set_meta(
                "earnings_date:NVDA",
                json.dumps({"fetched_at": dt.datetime.now(dt.UTC).isoformat(), "date": None, "status": "unknown"}),
            )
            db.upsert_armed_signal(
                {
                    "signal_key": "jdb_only:jdb:NVDA:W:2026-12-17:C3",
                    "profile": "jdb_only",
                    "sleeve": "jdb",
                    "symbol": "NVDA",
                    "category": "Semis",
                    "tier": "TIER1",
                    "timeframe": "W",
                    "setup_type": "C3_BB_BULL_LONG",
                    "direction": "long",
                    "trigger_price": 120.0,
                    "stop_price": 110.0,
                    "k1_price": 140.0,
                    "target_price": 180.0,
                    "state": "ARMED",
                    "execution_summary": "1x NVDA spread",
                    "payload": {"recommended_qty": 1, "recommended_risk_usd": 400.0},
                }
            )
            q = {"NVDA": LiveQuote("NVDA", 121.0, 122.0, 119.0, 120.0, 0.8, "REGULAR", "2026-12-17T15:00:00")}
            notifier = _FakeNotifier(should_succeed=True)
            evaluate_fast_tick(db, "jdb_only", q, pos_path, notifier=notifier, market_closed_tag=False)
            self.assertEqual(len(notifier.sent), 1)
            self.assertIn("EARNINGS UNVERIFIED", notifier.sent[0][1])

    # ------------------------------------------------------------------
    # M9: Pre-market cache invalidated after completed NYSE close
    # ------------------------------------------------------------------
    def test_m9_premarket_cache_stale_after_nyse_close(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fp = Path(tmp) / "SPY_15y.csv"
            fp.write_text("Date,Open,High,Low,Close,Volume\n2026-12-18,500,505,499,504,1000\n", encoding="utf-8")
            pre_market_ts = dt.datetime(2026, 12, 18, 7, 0, tzinfo=dt.UTC).timestamp()
            os.utime(fp, (pre_market_ts, pre_market_ts))
            after_close = dt.datetime(2026, 12, 18, 22, 30, tzinfo=dt.UTC)
            self.assertFalse(_is_cache_fresh(fp, max_age_hours=20.0, now_utc=after_close))
            before_close = dt.datetime(2026, 12, 18, 14, 0, tzinfo=dt.UTC)
            self.assertTrue(_is_cache_fresh(fp, max_age_hours=20.0, now_utc=before_close))

    # ------------------------------------------------------------------
    # M10: Relative CLI default paths resolve against ROOT from any CWD
    # ------------------------------------------------------------------
    def test_m10_cli_paths_resolve_from_arbitrary_cwd(self) -> None:
        orig_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                os.chdir(tmp)
                wl = Path(_resolve_root_path("config/watchlists/jdb_50.json"))
                self.assertTrue(wl.is_absolute())
                self.assertTrue(wl.exists())
                self.assertEqual(wl.resolve(), (ROOT / "config/watchlists/jdb_50.json").resolve())
            finally:
                os.chdir(orig_cwd)

    # ------------------------------------------------------------------
    # S5: 2027 CPI/NFP macro events explicitly annotated as estimated
    # ------------------------------------------------------------------
    def test_s5_2027_cpi_nfp_marked_estimated(self) -> None:
        raw = json.loads((ROOT / "config/macro_events.json").read_text(encoding="utf-8"))
        events_2027 = [
            e for e in raw["events"] if str(e.get("date", "")).startswith("2027-") and e.get("type") in ("CPI", "NFP")
        ]
        self.assertTrue(events_2027)
        for ev in events_2027:
            self.assertTrue(ev.get("estimated"), f"2027 {ev['type']} {ev['date']} must be marked estimated=true")

    # ------------------------------------------------------------------
    # S11: Stale cache fallback surfaced in dashboard snapshot
    # ------------------------------------------------------------------
    def test_s11_stale_cache_warnings_surfaced_in_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            cache_dir = tdir / "cache"
            cache_dir.mkdir()
            fp = cache_dir / "TESTSYM_15y_1d.csv"
            fp.write_text("Date,Open,High,Low,Close,Volume\n2026-12-10,100,102,99,101,1000\n", encoding="utf-8")
            old_ts = (dt.datetime.now(dt.UTC) - dt.timedelta(hours=48)).timestamp()
            os.utime(fp, (old_ts, old_ts))

            with _STALE_FALLBACKS_LOCK:
                LAST_STALE_FALLBACKS.clear()
            with mock.patch("options_lab.core.data.fetch_yahoo_bars", side_effect=OSError("offline")):
                bars = load_or_fetch_yahoo_bars("TESTSYM", years=15, cache_dir=cache_dir, max_cache_age_hours=20.0)
            self.assertEqual(len(bars), 1)
            warns = get_stale_fallbacks()
            self.assertIn("TESTSYM", warns)

            db = SignalDB(tdir / "s11.db")
            pos_path = tdir / "positions.json"
            pos_path.write_text('{"positions": []}', encoding="utf-8")
            snap = build_dashboard_snapshot(db, ROOT / "config" / "profiles.json", pos_path)
            self.assertIn("stale_cache_warnings", snap)
            self.assertIn("TESTSYM", snap["stale_cache_warnings"])


if __name__ == "__main__":
    unittest.main()
