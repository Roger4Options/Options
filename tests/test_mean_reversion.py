"""Unit tests for Connors RSI(2) + IBS Daily & Weekly Mean-Reversion Scanner & Backtester."""

from __future__ import annotations

import datetime as dt
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from options_lab.core.data import Bar  # noqa: E402
from options_lab.strategies.mean_reversion.rsi2_ibs import (  # noqa: E402
    RSI2IBSConfig,
    evaluate_ticker_snapshot,
    render_rsi2_ibs_markdown,
    run_rsi2_ibs_backtest,
    run_rsi2_ibs_scanner,
)


def _make_bull_dip_bars(n: int = 260) -> list[Bar]:
    """Build a steady uptrend above SMA200 followed by a sharp 2-day oversold pullback."""
    start = dt.date(2025, 1, 2)
    bars: list[Bar] = []
    px = 400.0
    for i in range(n):
        d = start + dt.timedelta(days=i)
        if i < n - 2:
            px += 0.35
            bars.append(Bar(d, px - 0.5, px + 1.0, px - 1.0, px))
        elif i == n - 2:
            px -= 6.0
            bars.append(Bar(d, px + 5.0, px + 5.5, px - 0.5, px))
        else:
            px -= 7.0
            # Close right near the low so IBS < 0.25 and RSI(2) < 10
            bars.append(Bar(d, px + 6.0, px + 6.5, px - 0.2, px))
    return bars


def _make_bear_bars(n: int = 260) -> list[Bar]:
    """Build a steady downtrend below SMA200."""
    start = dt.date(2025, 1, 2)
    bars: list[Bar] = []
    px = 500.0
    for i in range(n):
        d = start + dt.timedelta(days=i)
        px -= 0.4
        bars.append(Bar(d, px + 0.5, px + 1.0, px - 1.0, px))
    return bars


class TestRSI2IBSScanner(unittest.TestCase):
    def test_bull_dip_triggers_enter_long(self) -> None:
        bars = _make_bull_dip_bars()
        cfg = RSI2IBSConfig(account_size=20_000.0, risk_pct_per_trade=0.05)
        snap = evaluate_ticker_snapshot("SPY", bars, cfg, timeframe="D")
        self.assertTrue(snap["above_trend"])
        self.assertLess(snap["rsi2"], 10.0)
        self.assertLess(snap["ibs"], 0.25)
        self.assertIn(snap["status"], ("ENTER_LONG", "ENTER_LONG_USE_SPREAD"))
        self.assertLess(snap["stop_price"], snap["close"])
        self.assertGreater(snap["stop_price"], 0.0)

    def test_bear_trend_stands_down(self) -> None:
        bars = _make_bear_bars()
        cfg = RSI2IBSConfig(account_size=20_000.0)
        snap = evaluate_ticker_snapshot("SPY", bars, cfg, timeframe="D")
        self.assertFalse(snap["above_trend"])
        self.assertEqual(snap["status"], "STAND_DOWN_BEAR")

    def test_scanner_backtest_and_markdown_render(self) -> None:
        # Build 450 bars with periodic sharp dips so both daily and weekly scans + backtest execute
        start = dt.date(2024, 1, 2)
        bars: list[Bar] = []
        px = 400.0
        for i in range(450):
            d = start + dt.timedelta(days=i)
            if i > 220 and i % 40 in (0, 1):
                px -= 6.5
                bars.append(Bar(d, px + 5.5, px + 6.0, px - 0.2, px))
            else:
                px += 0.55
                bars.append(Bar(d, px - 0.4, px + 1.1, px - 0.9, px))

        cfg = RSI2IBSConfig(account_size=20_000.0, risk_pct_per_trade=0.05)
        bt = run_rsi2_ibs_backtest("SPY", bars, cfg, timeframe="D")
        self.assertEqual(bt["symbol"], "SPY")
        self.assertEqual(bt["micro"], "MES")
        self.assertGreater(bt["trades"], 0)

        rep = run_rsi2_ibs_scanner({"SPY": bars}, cfg, include_backtest=True)
        self.assertEqual(len(rep["daily_scan"]), 1)
        self.assertEqual(len(rep["weekly_scan"]), 1)
        self.assertEqual(len(rep["backtest_15y_daily"]), 1)

        md = render_rsi2_ibs_markdown(rep)
        self.assertIn("RSI(2) + IBS", md)
        self.assertIn("SPY", md)
        self.assertIn("MES", md)


if __name__ == "__main__":
    unittest.main()
