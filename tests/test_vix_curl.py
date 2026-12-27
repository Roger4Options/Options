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
from options_lab.strategies.jdb.advisor import _compute_hysteresis_below_ma  # noqa: E402
from options_lab.strategies.timeflies.backtest import compute_iv_cooldown_state  # noqa: E402
from options_lab.strategies.vix_curl.advisor import (  # noqa: E402
    _snap_friday_expiry,
    evaluate_vix_curl_snapshot,
    render_vix_curl_markdown,
    run_vix_curl_advisor,
)
from options_lab.strategies.vix_curl.backtest import (  # noqa: E402
    VixCurlConfig,
    compute_days_since_rolling_high,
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

    def test_prolonged_bear_guard_halves_b1_and_skips_b2(self) -> None:
        # Peak on day 10 at 600, then 75 sessions grinding lower -> >= 63d off 126d high, then VIX 31 -> 28 curl
        start = dt.date(2025, 1, 2)
        spy: list[Bar] = []
        vix: list[Bar] = []
        for i in range(90):
            d = start + dt.timedelta(days=i)
            px = 580.0 + i * 2.0 if i <= 10 else max(480.0, 600.0 - (i - 10) * 1.1)
            v = 16.0
            if i == 86:
                v = 28.0
            elif i == 87:
                v = 31.0
            elif i == 88:
                v = 30.0
            elif i == 89:
                v = 28.0
            spy.append(Bar(d, px - 1.0, px + 1.5, px - 1.5, px))
            vix.append(Bar(d, v, v + 0.5, v - 0.5, v))

        days_off = compute_days_since_rolling_high(spy, 126)[-1]
        self.assertGreaterEqual(days_off, 63)

        cfg = VixCurlConfig(account_size=40_000.0)
        snap_prolonged = evaluate_vix_curl_snapshot(spy, vix, cfg)
        snap_unfiltered = evaluate_vix_curl_snapshot(
            spy, vix, VixCurlConfig(account_size=40_000.0, prolonged_bear_days_threshold=0)
        )
        self.assertTrue(snap_prolonged["is_prolonged_bear"])
        self.assertEqual(snap_prolonged["market_stress_regime"], "PROLONGED_BEAR")
        self.assertEqual(snap_prolonged["b1"]["status"], "ENTER_B1_XSP")
        self.assertIn("PROLONGED BEAR", snap_prolonged["b1"]["action_note"])
        self.assertLess(snap_prolonged["b1"]["qty"], snap_unfiltered["b1"]["qty"])
        self.assertEqual(snap_prolonged["b2"]["status"], "STAND_DOWN_PROLONGED_BEAR")

    def test_jdb_macro_hysteresis_prevents_whipsaw(self) -> None:
        ma = [100.0] * 6
        # Dip to 99.2 (-0.8% inside +/-1.5% deadband) stays Bull; 98.0 (-2%) flips Defensive;
        # bounce to 100.8 (+0.8%) stays Defensive; 102.0 (+2%) flips back Bull.
        self.assertFalse(_compute_hysteresis_below_ma([101.0, 99.2], ma[:2], 0.015))
        self.assertTrue(_compute_hysteresis_below_ma([101.0, 98.0], ma[:2], 0.015))
        self.assertTrue(_compute_hysteresis_below_ma([101.0, 98.0, 100.8], ma[:3], 0.015))
        self.assertFalse(_compute_hysteresis_below_ma([101.0, 98.0, 100.8, 102.0], ma[:4], 0.015))

    def test_timeflies_iv_cooldown_hysteresis(self) -> None:
        start = dt.date(2025, 1, 2)
        bars = [Bar(start + dt.timedelta(days=i), 500, 502, 498, 500) for i in range(5)]
        # Spike > 25% on day 2, cool to 24% (still > 23% resume floor -> cooldown active)
        iv_still_hot = {bars[i].date: v for i, v in enumerate([0.18, 0.22, 0.27, 0.245, 0.24])}
        self.assertTrue(compute_iv_cooldown_state(bars, iv_still_hot, max_iv_pct=25.0, hysteresis_pts=2.0))
        # Cool to 22.8% (<= 23% resume floor -> cooldown cleared)
        iv_cooled = {bars[i].date: v for i, v in enumerate([0.18, 0.22, 0.27, 0.24, 0.228])}
        self.assertFalse(compute_iv_cooldown_state(bars, iv_cooled, max_iv_pct=25.0, hysteresis_pts=2.0))


if __name__ == "__main__":
    unittest.main()
