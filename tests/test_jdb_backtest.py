import datetime as dt
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from options_lab.core.data import Bar, resample_bars  # noqa: E402
from options_lab.core.pricing import black_scholes_price  # noqa: E402
from options_lab.strategies.jdb.backtest import (  # noqa: E402
    JDBBacktester,
    StrategyConfig,
    compute_bollinger,
    compute_ema,
    compute_rsi,
    compute_sma,
    generate_jdb_synthetic_weekly_bars,
    measure_ma_streak,
)


class TestJDBBacktest(unittest.TestCase):
    def test_one_bad_candle_rule(self) -> None:
        # 75 bars above MA=100, with 1 minor breach (-1.5%) at index 40 -> full streak 75
        closes = [105.0] * 75
        ma = [100.0] * 75
        closes[40] = 98.5  # -1.5% minor breach (within 3% tolerance)
        streak, _ = measure_ma_streak(closes, ma, 74, "above", max_bad_candles=1, max_bad_breach_pct=0.03)
        self.assertEqual(streak, 75)

        # A second breach breaks the streak at index 40 (bars 41..74 -> 34 bars)
        closes[20] = 98.5
        streak2, _ = measure_ma_streak(closes, ma, 74, "above", max_bad_candles=1, max_bad_breach_pct=0.03)
        self.assertEqual(streak2, 54)  # 21..74 inclusive = 54 bars (tolerating idx 40, stopping at idx 20)

        # Outlier breach (>3%) is NOT tolerated
        closes2 = [105.0] * 75
        closes2[60] = 90.0  # -10% outlier
        streak3, _ = measure_ma_streak(closes2, ma, 74, "above", max_bad_candles=1, max_bad_breach_pct=0.03)
        self.assertEqual(streak3, 14)

    def test_retracement_and_stop_hysteresis_defaults_match_spec(self) -> None:
        cfg = StrategyConfig()
        # Pre-sized hysteresis defaults: 55% deeper Golden Pocket entry, 78% stop above 61.8-70% sweep zone, 2.5% structural stop buffer
        self.assertAlmostEqual(cfg.retracement_entry_fib, 0.55, places=4)
        self.assertAlmostEqual(cfg.retracement_stop_fib, 0.78, places=4)
        self.assertAlmostEqual(cfg.stop_buffer_pct, 0.025, places=4)
        # Explicit overrides for classic strict parameters still work cleanly
        strict = StrategyConfig(retracement_entry_fib=0.50, retracement_stop_fib=0.6944, stop_buffer_pct=0.005)
        self.assertAlmostEqual(strict.retracement_entry_fib, 0.50, places=4)
        self.assertAlmostEqual(strict.retracement_stop_fib, 0.6944, places=4)

    def test_indicators_are_strictly_causal(self) -> None:
        vals = [100.0 + i * 0.5 for i in range(60)]
        sma = compute_sma(vals, 20)
        ema = compute_ema(vals, 20)
        bb_u, bb_m, bb_l = compute_bollinger(vals, 20, 2.0)
        rsi = compute_rsi(vals, 14)

        self.assertIsNone(sma[18])
        self.assertIsNotNone(sma[19])
        self.assertAlmostEqual(sma[19], ema[19], places=8)
        self.assertGreater(bb_u[19], bb_m[19])
        self.assertLess(bb_l[19], bb_m[19])
        self.assertIsNotNone(rsi[14])
        self.assertGreater(rsi[14], 90.0)

    def test_black_scholes_put_call_parity(self) -> None:
        s, k, t, r, v = 100.0, 110.0, 0.5, 0.04, 0.35
        c = black_scholes_price(s, k, t, r, v, "call")
        p = black_scholes_price(s, k, t, r, v, "put")
        # C - P = S - K * exp(-rT)
        self.assertAlmostEqual(c - p, s - k * math.exp(-r * t), places=6)

    def test_resampling_weekly(self) -> None:
        start = dt.date(2025, 1, 6)  # Monday
        daily = [
            Bar(start + dt.timedelta(days=0), 100, 105, 99, 102),
            Bar(start + dt.timedelta(days=1), 102, 108, 101, 107),
            Bar(start + dt.timedelta(days=7), 107, 112, 104, 110),
        ]
        weekly = resample_bars(daily, "W")
        self.assertEqual(len(weekly), 2)
        self.assertEqual(weekly[0].open, 100)
        self.assertEqual(weekly[0].high, 108)
        self.assertEqual(weekly[0].low, 99)
        self.assertEqual(weekly[0].close, 107)

    def test_synthetic_bubble_triggers_jdb_signals_and_respects_no_big_loss(self) -> None:
        bars = generate_jdb_synthetic_weekly_bars()
        cfg_opt = StrategyConfig(use_cake_cherry=True, min_rr=3.0)
        res_opt = JDBBacktester(bars, "W", cfg_opt).run()

        self.assertGreaterEqual(res_opt["trades_executed"], 1)
        self.assertGreater(res_opt["final_equity"], cfg_opt.initial_capital)
        # "No Big Loss" invariant: worst trade loss cannot materially exceed -1.0R (minor slippage allowed)
        self.assertGreaterEqual(res_opt["worst_r_loss"], -1.15)

        # Verify Cake+Cherry option hand-offs occurred on winning short
        winning_trades = [t for t in res_opt["trades"] if t["pnl"] > 0]
        self.assertTrue(len(winning_trades) >= 1)
        self.assertEqual(len(winning_trades[0]["option_strikes"]), 3)

    def test_min_stop_distance_and_notional_cap_guardrails(self) -> None:
        bars = generate_jdb_synthetic_weekly_bars()
        bt = JDBBacktester(bars, "W", StrategyConfig(min_stop_dist_pct=0.02, max_position_notional_pct=0.50))
        # Pathological 0.15% stop distance must be rejected (returns 0.0 R/R)
        self.assertEqual(bt._effective_rr_with_cake_cherry(106.10, 106.26, 58.46, "short", 250, True), 0.0)


if __name__ == "__main__":
    unittest.main()
