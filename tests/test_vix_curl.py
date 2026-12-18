"""Unit tests for VIX Panic Spike Mean-Reversion (VIX Curl) backtester & advisor."""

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
from options_lab.strategies.vix_curl.advisor import (  # noqa: E402
    _snap_friday_expiry,
    evaluate_vix_curl_snapshot,
    render_vix_curl_markdown,
    run_vix_curl_advisor,
)
from options_lab.strategies.vix_curl.backtest import (  # noqa: E402
    VixCurlConfig,
    run_vix_curl_b1_backtest,
    run_vix_curl_b2_backtest,
)


def _make_series(vix_vals: list[float], start_px: float = 550.0) -> tuple[list[Bar], list[Bar]]:
    start = dt.date(2025, 1, 2)
    spy: list[Bar] = []
    vix: list[Bar] = []
    px = start_px
    for i, v in enumerate(vix_vals):
        d = start + dt.timedelta(days=i)
        spy.append(Bar(d, px - 1.0, px + 2.0, px - 2.0, px))
        vix.append(Bar(d, v, v + 0.5, max(1.0, v - 0.5), v))
        px += 0.2
    return spy, vix


class TestVixCurlStrategy(unittest.TestCase):
    def test_calm_regime_stands_down(self) -> None:
        spy, vix = _make_series([15.0] * 30)
        snap = evaluate_vix_curl_snapshot(spy, vix, VixCurlConfig())
        self.assertEqual(snap["b1"]["status"], "STAND_DOWN_CALM")
        self.assertEqual(snap["b2"]["status"], "STAND_DOWN_CALM")
        self.assertFalse(snap["timeflies_handover_active"])

    def test_spike_without_curl_arms_and_waits(self) -> None:
        spy, vix = _make_series([16.0] * 25 + [22.0, 26.0, 28.0, 29.0, 28.5])
        snap = evaluate_vix_curl_snapshot(spy, vix, VixCurlConfig())
        self.assertEqual(snap["b1"]["status"], "ARMED_WAIT_CURL")
        self.assertEqual(snap["b2"]["status"], "ARMED_WAIT_CURL")
        self.assertTrue(snap["timeflies_handover_active"])

    def test_spike_and_curl_triggers_b1_and_b2_entries(self) -> None:
        spy, vix = _make_series([16.0] * 25 + [24.0, 28.0, 30.0, 29.0, 25.0])
        snap = evaluate_vix_curl_snapshot(spy, vix, VixCurlConfig(account_size=20_000.0))
        self.assertEqual(snap["b1"]["status"], "ENTER_B1_XSP")
        self.assertEqual(snap["b2"]["status"], "ENTER_B2_MES")
        self.assertGreater(snap["b1"]["est_credit"], 0.5)
        self.assertGreaterEqual(snap["b1"]["qty"], 1)
        self.assertLess(snap["b2"]["mes_stop"], snap["b2"]["mes_entry"])

    def test_holiday_expiry_snapping_avoids_christmas_and_new_years(self) -> None:
        # 2026-11-25 + 30d = 2026-12-25 (Christmas Friday) -> must roll back to 2026-12-24
        exp_xmas = _snap_friday_expiry(dt.date(2026, 11, 25), target_dte=30)
        self.assertEqual(exp_xmas, dt.date(2026, 12, 24))
        # 2026-12-02 + 30d = 2027-01-01 (New Year's Friday) -> must roll back to 2026-12-31
        exp_ny = _snap_friday_expiry(dt.date(2026, 12, 2), target_dte=30)
        self.assertEqual(exp_ny, dt.date(2026, 12, 31))

    def test_backtests_advisor_and_markdown_render(self) -> None:
        # 200 days with 3 distinct VIX spike-and-crush cycles
        vix_seq = [16.0] * 30 + [26.0, 29.0, 25.0, 21.0, 18.0] + [15.0] * 40
        vix_seq = vix_seq * 3
        spy, vix = _make_series(vix_seq, start_px=520.0)
        cfg = VixCurlConfig(account_size=20_000.0)

        bt1 = run_vix_curl_b1_backtest(spy, vix, cfg, vix_threshold=25.0)
        bt2 = run_vix_curl_b2_backtest(spy, vix, cfg, vix_threshold=25.0)
        self.assertGreater(bt1["trades"], 0)
        self.assertGreater(bt2["trades"], 0)

        rep = run_vix_curl_advisor(spy, vix, cfg, include_backtest=True)
        self.assertEqual(len(rep["backtest_15y"]), 4)
        md = render_vix_curl_markdown(rep)
        self.assertIn("VIX Panic Spike", md)
        self.assertIn("B1", md)
        self.assertIn("B2", md)


if __name__ == "__main__":
    unittest.main()
