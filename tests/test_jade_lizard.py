"""Offline unit tests for Defined-Risk Jade Lizard (standalone CLI strategy)."""

from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from options_lab import cli  # noqa: E402
from options_lab.core.data import Bar  # noqa: E402
from options_lab.strategies.jade_lizard.advisor import (  # noqa: E402
    JadeLizardAdvisorConfig,
    render_jade_lizard_comparison_markdown,
    render_jade_lizard_markdown,
    run_jade_lizard_advisor,
    run_jade_lizard_preset_comparison,
)
from options_lab.strategies.jade_lizard.backtest import (  # noqa: E402
    JADE_LIZARD_PRESETS,
    JadeLizardConfig,
    build_jade_lizard_structure,
    get_jade_lizard_preset,
    run_jade_lizard_backtest,
)
from options_lab.strategies.timeflies.backtest import generate_synthetic_rut_daily_bars  # noqa: E402


def _make_trend_bars(n: int = 240, *, start_px: float = 500.0, slope: float = 0.001, end_date: dt.date | None = None) -> list[Bar]:
    bars: list[Bar] = []
    d = end_date or dt.date(2026, 11, 20)
    dates: list[dt.date] = []
    cur = d
    while len(dates) < n:
        if cur.weekday() < 5:
            dates.append(cur)
        cur -= dt.timedelta(days=1)
    dates.reverse()
    px = start_px
    for dt_i in dates:
        px = max(50.0, px * (1.0 + slope))
        bars.append(Bar(dt_i, round(px * 0.998, 2), round(px * 1.005, 2), round(px * 0.995, 2), round(px, 2)))
    return bars


class TestJadeLizardStrategy(unittest.TestCase):
    def test_build_structure_zero_upside_risk_and_defined_bpr(self) -> None:
        cfg = JadeLizardConfig(symbol="XSP", call_width_pct=0.010)
        rich = build_jade_lizard_structure(dt.date(2026, 6, 5), 600.0, 0.24, 1.0, cfg)
        self.assertEqual(len(rich["legs"]), 4)
        self.assertEqual(rich["leg_contracts_per_lot"], 4)
        self.assertTrue(rich["no_upside_risk"])
        self.assertGreaterEqual(rich["net_credit_usd"], rich["call_width_usd"])
        self.assertGreaterEqual(rich["upside_profit_cushion_usd"], 0.0)
        self.assertGreater(rich["bpr_per_lot_usd"], 0.0)
        self.assertGreater(rich["greeks"]["theta_per_day_usd"], 0.0)
        self.assertLess(rich["downside_breakeven"], rich["strikes"]["short_put"])

        # Ultra-low IV cannot finance the call spread width -> fails zero-upside-risk invariant
        cheap = build_jade_lizard_structure(dt.date(2026, 6, 5), 600.0, 0.07, 1.0, cfg)
        self.assertFalse(cheap["no_upside_risk"])
        self.assertLess(cheap["net_credit_usd"], cheap["call_width_usd"])
        self.assertEqual(cheap["upside_profit_cushion_usd"], 0.0)
        self.assertGreater(cheap["upside_max_risk_usd"], 0.0)

    def test_backtest_validation_and_empty_short_series(self) -> None:
        cfg = JadeLizardConfig(initial_capital=0.0)
        with self.assertRaises(ValueError):
            run_jade_lizard_backtest([], {}, {"strike_step": 1.0}, cfg)

        short_bars = _make_trend_bars(30)
        res = run_jade_lizard_backtest(short_bars, {}, {"strike_step": 1.0}, JadeLizardConfig())
        self.assertEqual(res["trades"], 0)
        self.assertEqual(res["final_equity_usd"], 20_000.0)
        self.assertEqual(res["strategy"], "JADE_LIZARD")

    def test_backtest_filter_counters_and_synthetic_run(self) -> None:
        # Downtrend bars should trigger skipped.below_ma200 once SMA200 warms up (>=200 bars)
        down = _make_trend_bars(280, start_px=700.0, slope=-0.0015)
        iv_map = {b.date: 0.24 for b in down}
        res_dn = run_jade_lizard_backtest(down, iv_map, {"strike_step": 1.0}, JadeLizardConfig(require_above_ma200=True))
        res_dn_no_ma = run_jade_lizard_backtest(
            down, iv_map, {"strike_step": 1.0}, JadeLizardConfig(require_above_ma200=False)
        )
        self.assertGreater(res_dn["skipped"]["below_ma200"], 0)
        self.assertLess(res_dn["trades"], res_dn_no_ma["trades"])

        # High IV cap should trigger skipped.iv_cap
        up = _make_trend_bars(240, start_px=500.0, slope=0.001)
        high_iv = {b.date: 0.45 for b in up}
        res_hi = run_jade_lizard_backtest(up, high_iv, {"strike_step": 1.0}, JadeLizardConfig(max_iv_cap=0.35))
        self.assertGreater(res_hi["skipped"]["iv_cap"], 0)
        self.assertEqual(res_hi["trades"], 0)

        # Full synthetic run executes trades with finite stats
        tf_bars, tf_iv = generate_synthetic_rut_daily_bars(400)
        res_syn = run_jade_lizard_backtest(
            tf_bars,
            tf_iv,
            {"strike_step": 5.0},
            JadeLizardConfig(symbol="SYN_RUT", initial_capital=100_000.0, max_bpr_allocation_pct=0.25),
        )
        self.assertGreater(res_syn["trades"], 10)
        self.assertGreater(res_syn["win_rate_pct"], 50.0)
        self.assertGreater(res_syn["total_costs_usd"], 0.0)

    def test_advisor_verdicts_holiday_snapping_and_markdown(self) -> None:
        with self.assertRaises(ValueError):
            run_jade_lizard_advisor([], {}, {"strike_step": 1.0}, JadeLizardAdvisorConfig(), include_backtest=False)

        # 1. ENTER_JADE_LIZARD on healthy uptrend with rich positive VRP
        # Pick 2026-11-13 so +42d = 2026-12-25 (Christmas Friday -> snaps to Thursday 2026-12-24!)
        up = _make_trend_bars(240, start_px=500.0, slope=0.001, end_date=dt.date(2026, 11, 13))
        iv_ok = {b.date: 0.24 for b in up}
        rep_enter = run_jade_lizard_advisor(
            up,
            iv_ok,
            {"strike_step": 1.0},
            JadeLizardAdvisorConfig(account_size=30_000.0, max_bpr_per_tranche_pct=0.20),
            include_backtest=False,
        )
        self.assertEqual(rep_enter["proposal"]["verdict"], "ENTER_JADE_LIZARD")
        self.assertGreaterEqual(rep_enter["proposal"]["lots"], 1)
        self.assertTrue(rep_enter["proposal"]["no_upside_risk"])
        # Christmas Day 2026-12-25 must snap to Thursday 2026-12-24
        self.assertEqual(rep_enter["proposal"]["expiry"], "2026-12-24")

        md = render_jade_lizard_markdown(rep_enter)
        self.assertIn("Defined-Risk Jade Lizard", md)
        self.assertIn("ENTER_JADE_LIZARD", md)
        self.assertIn("ZERO RISK", md)

        # 2. STAND_DOWN_HIGH_IV
        rep_hi = run_jade_lizard_advisor(
            up, {b.date: 0.42 for b in up}, {"strike_step": 1.0}, JadeLizardAdvisorConfig(), include_backtest=False
        )
        self.assertEqual(rep_hi["proposal"]["verdict"], "STAND_DOWN_HIGH_IV")

        # 3. STAND_DOWN_NEG_VRP (low IV vs volatile bars)
        rep_neg = run_jade_lizard_advisor(
            up, {b.date: 0.01 for b in up}, {"strike_step": 1.0}, JadeLizardAdvisorConfig(), include_backtest=False
        )
        self.assertEqual(rep_neg["proposal"]["verdict"], "STAND_DOWN_NEG_VRP")

        # 4. STAND_DOWN_BELOW_MA200
        down = _make_trend_bars(240, start_px=700.0, slope=-0.0015)
        rep_ma = run_jade_lizard_advisor(
            down, {b.date: 0.24 for b in down}, {"strike_step": 1.0}, JadeLizardAdvisorConfig(), include_backtest=False
        )
        self.assertEqual(rep_ma["proposal"]["verdict"], "STAND_DOWN_BELOW_MA200")

        # 5. STAND_DOWN_NO_UPSIDE_CREDIT (require_positive_vrp=False so zero-upside-risk check fires cleanly)
        rep_upside = run_jade_lizard_advisor(
            up,
            {b.date: 0.08 for b in up},
            {"strike_step": 1.0},
            JadeLizardAdvisorConfig(require_positive_vrp=False),
            include_backtest=False,
        )
        self.assertEqual(rep_upside["proposal"]["verdict"], "STAND_DOWN_NO_UPSIDE_CREDIT")

        # 6. SKIP_BPR_TOO_LARGE
        rep_bpr = run_jade_lizard_advisor(
            up,
            iv_ok,
            {"strike_step": 1.0},
            JadeLizardAdvisorConfig(account_size=5_000.0, max_bpr_per_tranche_pct=0.10),
            include_backtest=False,
        )
        self.assertEqual(rep_bpr["proposal"]["verdict"], "SKIP_BPR_TOO_LARGE")

        # 7. STAND_DOWN_FEE_TRAP
        rep_fee = run_jade_lizard_advisor(
            up,
            iv_ok,
            {"strike_step": 1.0},
            JadeLizardAdvisorConfig(account_size=30_000.0, max_bpr_per_tranche_pct=0.20, max_fee_drag_pct=1.0),
            include_backtest=False,
        )
        self.assertEqual(rep_fee["proposal"]["verdict"], "STAND_DOWN_FEE_TRAP")

    def test_cli_jade_lizard_command_smoke_offline(self) -> None:
        up = _make_trend_bars(240, start_px=500.0, slope=0.001)
        iv_ok = {b.date: 0.24 for b in up}
        with tempfile.TemporaryDirectory() as tmp:
            md_out = Path(tmp) / "jl.md"
            json_out = Path(tmp) / "jl.json"
            with mock.patch(
                "options_lab.strategies.jade_lizard.advisor.load_symbol_and_vol_series",
                return_value=(up, iv_ok, {"strike_step": 1.0}),
            ):
                rc = cli.main(
                    [
                        "jade-lizard",
                        "--symbol",
                        "XSP",
                        "--account",
                        "25000",
                        "--no-backtest",
                        "--md-out",
                        str(md_out),
                        "--json-out",
                        str(json_out),
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertTrue(md_out.exists())
            self.assertTrue(json_out.exists())
            payload = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(payload["symbol"], "XSP")
            self.assertIn("proposal", payload)

    def test_presets_config_overrides_low_iv_guard_and_comparison(self) -> None:
        self.assertEqual(set(JADE_LIZARD_PRESETS.keys()), {"standard", "mid_28dte", "fast_21dte", "high_iv"})
        fast = get_jade_lizard_preset("FAST_21DTE")
        self.assertEqual((fast.dte, fast.exit_dte, fast.call_width_pct), (21, 7, 0.006))
        with self.assertRaises(ValueError):
            get_jade_lizard_preset("unknown_preset")

        bt_cfg = JadeLizardConfig.from_preset("mid_28dte", symbol="^GSPC", dte=30)
        self.assertEqual(bt_cfg.symbol, "^GSPC")
        self.assertEqual(bt_cfg.dte, 30)  # explicit override wins over preset 28
        self.assertEqual(bt_cfg.exit_dte, 10)
        self.assertAlmostEqual(bt_cfg.call_width_pct, 0.008)

        # high_iv preset must trigger STAND_DOWN_LOW_IV when ATM IV < 18%
        up = _make_trend_bars(240, start_px=500.0, slope=0.001)
        acfg_hi = JadeLizardAdvisorConfig.from_preset("high_iv")
        self.assertFalse(acfg_hi.require_above_ma200)
        self.assertAlmostEqual(acfg_hi.min_iv_floor_pct, 18.0)
        rep_lo = run_jade_lizard_advisor(
            up, {b.date: 0.14 for b in up}, {"strike_step": 1.0}, acfg_hi, include_backtest=False
        )
        self.assertEqual(rep_lo["proposal"]["verdict"], "STAND_DOWN_LOW_IV")

        # All-presets comparison engine & markdown renderer
        iv_ok = {b.date: 0.24 for b in up}
        comp = run_jade_lizard_preset_comparison(
            up, iv_ok, {"strike_step": 1.0}, account_size=25_000.0, include_backtest=False
        )
        self.assertEqual(comp["preset"], "all")
        self.assertEqual([r["preset"] for r in comp["presets"]], ["standard", "mid_28dte", "fast_21dte", "high_iv"])
        md = render_jade_lizard_comparison_markdown(comp)
        self.assertIn("All-Presets Comparison", md)
        for pname in JADE_LIZARD_PRESETS:
            self.assertIn(pname, md)

    def test_cli_jade_lizard_preset_all_and_single_override_offline(self) -> None:
        up = _make_trend_bars(240, start_px=500.0, slope=0.001)
        iv_ok = {b.date: 0.24 for b in up}
        with tempfile.TemporaryDirectory() as tmp:
            md_all = Path(tmp) / "all.md"
            json_all = Path(tmp) / "all.json"
            md_fast = Path(tmp) / "fast.md"
            json_fast = Path(tmp) / "fast.json"
            with mock.patch(
                "options_lab.strategies.jade_lizard.advisor.load_symbol_and_vol_series",
                return_value=(up, iv_ok, {"strike_step": 1.0}),
            ):
                rc1 = cli.main(
                    [
                        "jade-lizard",
                        "--preset",
                        "all",
                        "--symbol",
                        "XSP",
                        "--account",
                        "20000",
                        "--no-backtest",
                        "--md-out",
                        str(md_all),
                        "--json-out",
                        str(json_all),
                    ]
                )
                rc2 = cli.main(
                    [
                        "jade-lizard",
                        "--preset",
                        "fast_21dte",
                        "--dte",
                        "24",
                        "--no-backtest",
                        "--md-out",
                        str(md_fast),
                        "--json-out",
                        str(json_fast),
                    ]
                )
            self.assertEqual(rc1, 0)
            self.assertEqual(rc2, 0)
            p_all = json.loads(json_all.read_text(encoding="utf-8"))
            self.assertEqual(p_all["preset"], "all")
            self.assertEqual(len(p_all["presets"]), 4)
            p_fast = json.loads(json_fast.read_text(encoding="utf-8"))
            self.assertEqual(p_fast["preset"], "fast_21dte")
            self.assertEqual(p_fast["proposal"]["exit_dte"], 7)


if __name__ == "__main__":
    unittest.main()
