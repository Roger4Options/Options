"""Table-driven decision-matrix tests for live alert triggers (watcher) and open-position valuation."""

from __future__ import annotations

import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Literal, cast

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from options_lab.app.db import SignalDB  # noqa: E402
from options_lab.app.market_feed import LiveQuote  # noqa: E402
from options_lab.app.valuation import _estimate_open_unrealized  # noqa: E402
from options_lab.app.watcher import (  # noqa: E402
    _evaluate_jdb_signal,
    _evaluate_open_positions,
    _JdbTickContext,
    _SignalTickQuote,
)
from options_lab.core.types import SignalRecordDict  # noqa: E402
from options_lab.portfolio.positions import Position  # noqa: E402


def _make_sig(
    *,
    symbol: str = "NVDA",
    category: str = "Semiconductors_AI",
    direction: str = "short",
    tier: str = "TIER2",
    setup_type: str = "C2_FIB50_SHORT",
    state: str = "ARMED",
) -> SignalRecordDict:
    return cast(
        SignalRecordDict,
        {
            "signal_key": f"p:{symbol}",
            "profile": "small_20k",
            "sleeve": "jdb",
            "symbol": symbol,
            "category": category,
            "timeframe": "W",
            "setup_type": setup_type,
            "direction": direction,
            "tier": tier,
            "score": 80,
            "trigger_price": 100.0,
            "stop_price": 110.0,
            "target_price": 40.0,
            "k1_price": 80.0,
            "last_price": 99.0,
            "day_high": 100.0,
            "day_low": 98.0,
            "distance_pct": 1.0,
            "state": state,
            "notified_state": "",
            "execution_summary": "Bear Put Spread",
            "wait_note": "",
            "payload": {},
            "created_at": "2026-12-20T00:00:00",
            "updated_at": "2026-12-20T00:00:00",
        },
    )


class TestWatcherAndValuationMatrix(unittest.TestCase):
    def test_evaluate_jdb_signal_state_decision_matrix(self) -> None:
        # Table: (label, sig_kw, payload, tq, ctx, pending_in, expected_state, expected_pending_delta)
        base_ctx = _JdbTickContext(
            approach_threshold_pct=1.5,
            open_jdb_syms=frozenset(),
            sat_cats=frozenset(),
            rem_jdb_risk=1000.0,
        )
        cases: list[tuple[str, dict[str, Any], dict[str, Any], _SignalTickQuote, _JdbTickContext, float, str, float]] = [
            (
                "c2_short_stop_breached_invalidates",
                {"direction": "short", "tier": "TIER2", "setup_type": "C2_FIB50_SHORT"},
                {"min_rr": 5.0},
                _SignalTickQuote(px=109.0, hi=110.5, lo=105.0, trig=100.0, stop=110.0, target=40.0, dist_pct=-8.2),
                base_ctx,
                0.0,
                "INVALIDATED",
                0.0,
            ),
            (
                "c1_long_stop_breached_invalidates",
                {"direction": "long", "tier": "TIER1", "setup_type": "C1_MA_BREAK_LONG"},
                {"min_rr": 5.0},
                _SignalTickQuote(px=91.0, hi=95.0, lo=89.5, trig=100.0, stop=90.0, target=160.0, dist_pct=9.9),
                base_ctx,
                0.0,
                "INVALIDATED",
                0.0,
            ),
            (
                "c2_short_limit_hit_good_rr_fires_entry_and_reserves_risk",
                {"direction": "short", "tier": "TIER2", "setup_type": "C2_FIB50_SHORT"},
                {"min_rr": 5.0, "recommended_risk_usd": 400.0},
                _SignalTickQuote(px=100.0, hi=100.5, lo=98.0, trig=100.0, stop=110.0, target=40.0, dist_pct=0.0),
                base_ctx,
                0.0,
                "ENTRY_SIGNAL",
                400.0,
            ),
            (
                "c2_short_within_approach_threshold_approaching",
                {"direction": "short", "tier": "TIER2", "setup_type": "C2_FIB50_SHORT"},
                {"min_rr": 5.0},
                _SignalTickQuote(px=99.0, hi=99.5, lo=97.0, trig=100.0, stop=110.0, target=40.0, dist_pct=1.0),
                base_ctx,
                0.0,
                "APPROACHING",
                0.0,
            ),
            (
                "tier1_long_favorable_price_and_rr_fires_entry",
                {"direction": "long", "tier": "TIER1", "setup_type": "C1_MA_BREAK_LONG"},
                {"min_rr": 5.0, "recommended_risk_usd": 350.0},
                _SignalTickQuote(px=99.5, hi=100.0, lo=98.0, trig=100.0, stop=90.0, target=165.0, dist_pct=0.5),
                base_ctx,
                0.0,
                "ENTRY_SIGNAL",
                350.0,
            ),
            (
                "tier1_long_within_5pct_low_rr_approaching",
                {"direction": "long", "tier": "TIER1", "setup_type": "C1_MA_BREAK_LONG"},
                {"min_rr": 5.0},
                _SignalTickQuote(px=103.5, hi=104.0, lo=102.0, trig=100.0, stop=90.0, target=160.0, dist_pct=-3.4),
                base_ctx,
                0.0,
                "APPROACHING",
                0.0,
            ),
            (
                "near_lower_bb_long_touched_and_bounced_fires_entry",
                {"direction": "long", "tier": "POSSIBLE", "setup_type": "C3_BB_BULL_LONG"},
                {"status": "NEAR_LOWER_BB_LONG", "min_rr": 3.0, "recommended_risk_usd": 300.0},
                _SignalTickQuote(px=101.0, hi=102.0, lo=99.5, trig=100.0, stop=95.0, target=125.0, dist_pct=-1.0),
                base_ctx,
                0.0,
                "ENTRY_SIGNAL",
                300.0,
            ),
            (
                "near_flat_upper_bb_short_touched_fires_entry",
                {"direction": "short", "tier": "POSSIBLE", "setup_type": "C3_C4_TOP_SHORT"},
                {"status": "NEAR_FLAT_UPPER_BB_SHORT", "min_rr": 3.0},
                _SignalTickQuote(px=99.0, hi=100.5, lo=98.0, trig=100.0, stop=105.0, target=75.0, dist_pct=1.0),
                base_ctx,
                0.0,
                "ENTRY_SIGNAL",
                0.0,
            ),
            (
                "approaching_c1_long_breakout_fires_entry",
                {"direction": "long", "tier": "POSSIBLE", "setup_type": "C1_MA_BREAK_LONG"},
                {"status": "APPROACHING_C1_LONG", "min_rr": 3.0},
                _SignalTickQuote(px=101.0, hi=101.5, lo=99.0, trig=100.0, stop=95.0, target=125.0, dist_pct=-1.0),
                base_ctx,
                0.0,
                "ENTRY_SIGNAL",
                0.0,
            ),
            (
                "blocked_when_symbol_already_held",
                {"symbol": "NVDA", "direction": "short", "tier": "TIER2", "setup_type": "C2_FIB50_SHORT"},
                {"min_rr": 5.0},
                _SignalTickQuote(px=100.0, hi=100.5, lo=98.0, trig=100.0, stop=110.0, target=40.0, dist_pct=0.0),
                _JdbTickContext(1.5, frozenset({"NVDA"}), frozenset(), 1000.0),
                0.0,
                "BLOCKED_HELD",
                0.0,
            ),
            (
                "blocked_when_sector_saturated",
                {"category": "Semiconductors_AI", "direction": "short", "tier": "TIER2", "setup_type": "C2_FIB50_SHORT"},
                {"min_rr": 5.0},
                _SignalTickQuote(px=100.0, hi=100.5, lo=98.0, trig=100.0, stop=110.0, target=40.0, dist_pct=0.0),
                _JdbTickContext(1.5, frozenset(), frozenset({"Semiconductors_AI"}), 1000.0),
                0.0,
                "BLOCKED_SECTOR",
                0.0,
            ),
            (
                "blocked_when_remaining_risk_exhausted_by_pending",
                {"direction": "short", "tier": "TIER2", "setup_type": "C2_FIB50_SHORT"},
                {"min_rr": 5.0, "recommended_risk_usd": 500.0},
                _SignalTickQuote(px=100.0, hi=100.5, lo=98.0, trig=100.0, stop=110.0, target=40.0, dist_pct=0.0),
                base_ctx,
                600.0,
                "BLOCKED_RISK",
                0.0,
            ),
            (
                "blocked_when_recommended_qty_is_zero",
                {"direction": "short", "tier": "TIER2", "setup_type": "C2_FIB50_SHORT"},
                {"min_rr": 5.0, "recommended_qty": 0},
                _SignalTickQuote(px=100.0, hi=100.5, lo=98.0, trig=100.0, stop=110.0, target=40.0, dist_pct=0.0),
                base_ctx,
                0.0,
                "BLOCKED_RISK",
                0.0,
            ),
            # Entry-state hysteresis deadband (1.0%): active ENTRY_SIGNAL holds through minor pullback noise
            (
                "hysteresis_holds_entry_signal_on_minor_pullback_within_1pct",
                {"direction": "short", "tier": "TIER2", "setup_type": "C2_FIB50_SHORT", "state": "ENTRY_SIGNAL"},
                {"min_rr": 5.0},
                _SignalTickQuote(px=99.4, hi=99.6, lo=98.8, trig=100.0, stop=110.0, target=40.0, dist_pct=0.6),
                base_ctx,
                0.0,
                "ENTRY_SIGNAL",
                0.0,
            ),
            (
                "hysteresis_releases_entry_signal_when_drift_exceeds_1pct",
                {"direction": "short", "tier": "TIER2", "setup_type": "C2_FIB50_SHORT", "state": "ENTRY_SIGNAL"},
                {"min_rr": 5.0},
                _SignalTickQuote(px=98.6, hi=99.0, lo=98.0, trig=100.0, stop=110.0, target=40.0, dist_pct=1.4),
                base_ctx,
                0.0,
                "APPROACHING",
                0.0,
            ),
            (
                "hysteresis_does_not_hold_when_rr_drops_below_min_rr",
                {"direction": "short", "tier": "TIER2", "setup_type": "C2_FIB50_SHORT", "state": "ENTRY_SIGNAL"},
                {"min_rr": 5.0},
                _SignalTickQuote(px=99.5, hi=99.7, lo=99.0, trig=100.0, stop=110.0, target=60.0, dist_pct=0.5),
                base_ctx,
                0.0,
                "APPROACHING",
                0.0,
            ),
            (
                "hysteresis_never_overrides_stop_invalidation",
                {"direction": "short", "tier": "TIER2", "setup_type": "C2_FIB50_SHORT", "state": "ENTRY_SIGNAL"},
                {"min_rr": 5.0},
                _SignalTickQuote(px=109.5, hi=110.2, lo=108.0, trig=100.0, stop=110.0, target=40.0, dist_pct=-8.7),
                base_ctx,
                0.0,
                "INVALIDATED",
                0.0,
            ),
        ]

        for label, sig_kw, payload, tq, ctx, pend_in, exp_state, exp_delta in cases:
            with self.subTest(case=label):
                sig = _make_sig(**sig_kw)
                state, pend_out = _evaluate_jdb_signal(sig, payload, tq, ctx, pend_in)
                self.assertEqual(state, exp_state)
                self.assertAlmostEqual(pend_out - pend_in, exp_delta, places=6)

    def test_evaluate_open_positions_alert_matrix_and_deduplication(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = SignalDB(Path(tmp) / "m.db")
            now_utc = dt.datetime(2026, 12, 23, 16, 0, tzinfo=dt.UTC)  # 11:00 ET
            emitted: list[tuple[str, str, str, str]] = []

            def _emit(sev: str, key: str, sym: str, ev_type: str, _title: str, msg: str) -> bool:
                emitted.append((sev, key, ev_type, msg))
                return True

            positions = [
                # 1. TimeFlies 2-DTE exit due today
                Position("TF-1", "timeflies", "open", "IWM", "TimeFlies_Income", "option_5leg", "neutral", 1, "2026-12-17", 1000.0, 180.0, entry_price=220.0, exit_by_date="2026-12-23"),
                # 2. Mean-Reversion stop loss hit
                Position("MR-SL", "mean_reversion", "open", "QQQ", "CME_Micro_MR", "cme_micro_future", "long", 1, "2026-12-21", 1800.0, 400.0, entry_price=500.0, stop_price=485.0, target_price=512.0),
                # 3. Mean-Reversion exit target hit (above target / SMA5)
                Position("MR-TP", "mean_reversion", "open", "DIA", "CME_Micro_MR", "cme_micro_future", "long", 1, "2026-12-21", 1200.0, 300.0, entry_price=430.0, stop_price=415.0, target_price=438.0),
                # 4. JDB long stop hit
                Position("JDB-SL", "jdb", "open", "AMD", "Semiconductors_AI", "option_spread", "long", 1, "2026-12-01", 500.0, 500.0, entry_price=150.0, stop_price=140.0, k1_price=175.0, target_price=210.0),
                # 5. JDB short K1 + Target + Quick 50% TP hit
                Position("JDB-WIN", "jdb", "open", "PLTR", "HighBeta_Momentum", "option_spread", "short", 1, "2026-12-20", 500.0, 500.0, entry_price=100.0, stop_price=110.0, k1_price=80.0, target_price=60.0, exit_by_date="2027-06-20"),
                # 6. Closed position ignored
                Position("JDB-CL", "jdb", "closed", "SPY", "US_Indices", "option_spread", "long", 1, "2026-11-01", 500.0, 500.0, entry_price=500.0, stop_price=490.0),
            ]
            quotes = {
                "IWM": LiveQuote("IWM", 220.0, 221.0, 219.0, 220.0, 0.0, "REGULAR", now_utc.isoformat()),
                "QQQ": LiveQuote("QQQ", 484.0, 495.0, 483.0, 495.0, -2.2, "REGULAR", now_utc.isoformat()),
                "DIA": LiveQuote("DIA", 440.0, 441.0, 432.0, 433.0, 1.6, "REGULAR", now_utc.isoformat()),
                "AMD": LiveQuote("AMD", 139.0, 145.0, 138.0, 144.0, -3.5, "REGULAR", now_utc.isoformat()),
                "PLTR": LiveQuote("PLTR", 58.0, 62.0, 57.0, 65.0, -10.7, "REGULAR", now_utc.isoformat()),
                "SPY": LiveQuote("SPY", 450.0, 455.0, 445.0, 455.0, -1.0, "REGULAR", now_utc.isoformat()),
            }

            _evaluate_open_positions(db, positions, quotes, now_utc, _emit)
            ev_pairs = {(k, et) for _, k, et, _ in emitted}
            self.assertIn(("TF-1", "EXIT_2DTE"), ev_pairs)
            self.assertIn(("MR-SL", "EXIT_SL"), ev_pairs)
            self.assertIn(("MR-TP", "TARGET_HIT"), ev_pairs)
            self.assertIn(("JDB-SL", "EXIT_SL"), ev_pairs)
            self.assertIn(("JDB-WIN", "HANDOFF_K1"), ev_pairs)
            self.assertIn(("JDB-WIN", "TARGET_HIT"), ev_pairs)
            self.assertIn(("JDB-WIN", "QUICK_TP_50"), ev_pairs)
            self.assertFalse(any(k == "JDB-CL" for _, k, _, _ in emitted))
            # EU Debit Option Spread stop alerts note weekly-close confirmation since max loss is capped
            jdb_sl_msg = next(msg for _, k, et, msg in emitted if k == "JDB-SL" and et == "EXIT_SL")
            self.assertIn("weekly close", jdb_sl_msg)

            # Second pass on same day must deduplicate every alert (zero new emissions)
            count_first = len(emitted)
            _evaluate_open_positions(db, positions, quotes, now_utc, _emit)
            self.assertEqual(len(emitted), count_first)

    def test_estimate_open_unrealized_instrument_direction_matrix(self) -> None:
        today = dt.date(2026, 12, 25)
        matrix: list[tuple[str, str, Literal["timeflies", "jdb", "mean_reversion"], str, Literal["long", "short", "neutral"], float, float, int]] = [
            # (label, symbol, sleeve, instrument, direction, entry, live, expected_sign)
            ("us_shares_long_win", "AAPL", "jdb", "linear_shares", "long", 200.0, 220.0, 1),
            ("us_shares_short_win", "AAPL", "jdb", "linear_shares", "short", 200.0, 180.0, 1),
            ("lse_gbp_long_win", "RR.L", "jdb", "linear_shares", "long", 1000.0, 1200.0, 1),
            ("cme_micro_long_win", "SPY", "mean_reversion", "cme_micro_future", "long", 500.0, 510.0, 1),
            ("cme_micro_short_loss", "SPY", "jdb", "cme_micro_future", "short", 500.0, 510.0, -1),
            ("cme_emini_long_win", "QQQ", "jdb", "cme_emini_future", "long", 500.0, 515.0, 1),
            ("tf_inside_tent_profit", "IWM", "timeflies", "option_5leg", "neutral", 220.0, 221.0, 1),
            ("tf_outside_tent_loss", "IWM", "timeflies", "option_5leg", "neutral", 220.0, 245.0, -1),
            ("opt_spread_long_win", "SPY", "jdb", "option_spread", "long", 500.0, 550.0, 1),
            ("opt_spread_short_win", "NVDA", "jdb", "option_spread", "short", 140.0, 110.0, 1),
            ("jdb_orig_long_win", "AAPL", "jdb", "jdb_original", "long", 200.0, 230.0, 1),
            ("jdb_orig_short_loss", "AAPL", "jdb", "jdb_original", "short", 200.0, 230.0, -1),
        ]
        for label, sym, slv, inst, dr, ep, px, exp_sign in matrix:
            with self.subTest(case=label):
                pos = Position(
                    id=f"T-{label}",
                    sleeve=slv,
                    status="open",
                    symbol=sym,
                    category="US_Indices",
                    instrument=inst,
                    direction=dr,
                    qty=10 if inst in ("linear_shares", "jdb_original") else 1,
                    entry_date="2026-12-20",
                    buying_power_usd=1000.0,
                    risk_usd=500.0,
                    entry_price=ep,
                    stop_price=ep * 0.965 if slv == "timeflies" else (ep * 0.92 if dr == "long" else ep * 1.08),
                    target_price=ep * 1.035 if slv == "timeflies" else (ep * 1.25 if dr == "long" else ep * 0.75),
                )
                q = LiveQuote(sym, px, px, px, ep, 0.0, "REGULAR", "2026-12-25T15:00:00")
                mk = _estimate_open_unrealized(pos, q, today=today)
                self.assertIsNotNone(mk["unrealized_pnl_usd"])
                pnl = float(mk["unrealized_pnl_usd"] or 0.0)
                if exp_sign > 0:
                    self.assertGreater(pnl, 0.0)
                else:
                    self.assertLess(pnl, 0.0)


if __name__ == "__main__":
    unittest.main()
