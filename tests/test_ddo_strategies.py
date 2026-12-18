import datetime as dt
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from options_lab.strategies.ddo.advisor import (  # noqa: E402
    DDOAdvisorConfig,
    _snap_to_trading_friday,
    render_ddo_weekly_markdown,
    run_ddo_weekly_advisor,
)
from options_lab.strategies.ddo.backtest import (  # noqa: E402
    DDOBacktestConfig,
    build_ddo_structure,
    run_ddo_backtest,
)
from options_lab.strategies.timeflies.backtest import SYMBOL_PROFILES, generate_synthetic_rut_daily_bars  # noqa: E402


class TestDDOStrategies(unittest.TestCase):
    def test_build_all_three_ddo_structures(self) -> None:
        as_of = dt.date(2026, 11, 6)
        cps = build_ddo_structure("DDO_CPS", as_of, 6000.0, 0.20, 5.0)
        self.assertEqual(len(cps["legs"]), 2)
        self.assertGreater(cps["net_credit_usd"], 0.0)
        self.assertGreater(cps["bpr_per_lot_usd"], 0.0)
        self.assertGreater(cps["strikes"]["short_put"], cps["strikes"]["long_put"])

        bwbf = build_ddo_structure("DDO_BWBF", as_of, 6000.0, 0.20, 5.0)
        self.assertEqual(len(bwbf["legs"]), 3)
        self.assertGreater(bwbf["bpr_per_lot_usd"], 0.0)
        self.assertAlmostEqual(bwbf["strikes"]["w_out"], 2.0 * bwbf["strikes"]["w_in"], places=1)

        r1122 = build_ddo_structure("DDO_1122", as_of, 6000.0, 0.20, 5.0)
        self.assertEqual(len(r1122["legs"]), 4)
        self.assertGreater(r1122["bpr_per_lot_usd"], 0.0)
        self.assertGreater(r1122["strikes"]["trap_long"], r1122["strikes"]["trap_short"])
        self.assertGreater(r1122["strikes"]["hedge_short2"], r1122["strikes"]["hedge_long2"])

    def test_holiday_expiry_snapping_rolls_back_christmas_and_new_years(self) -> None:
        # 2026-12-18 + 7d = 2026-12-25 (Christmas) -> Thu 2026-12-24
        self.assertEqual(_snap_to_trading_friday(dt.date(2026, 12, 18), 7), dt.date(2026, 12, 24))
        # 2026-12-18 + 14d = 2027-01-01 (New Year's) -> Thu 2026-12-31
        self.assertEqual(_snap_to_trading_friday(dt.date(2026, 12, 18), 14), dt.date(2026, 12, 31))

    def test_synthetic_backtest_advisor_and_neg_vrp_guard(self) -> None:
        bars, ivs = generate_synthetic_rut_daily_bars(320)
        prof = SYMBOL_PROFILES["^RUT"]

        bt = run_ddo_backtest(
            bars, ivs, prof,
            DDOBacktestConfig(strategy="DDO_CPS", symbol="^RUT", initial_capital=50_000.0, require_above_ma200=False),
        )
        self.assertGreater(bt["trades"], 5)

        rep = run_ddo_weekly_advisor(
            bars, ivs, prof,
            DDOAdvisorConfig(account_size=100_000.0, symbol="^RUT", max_bpr_per_tranche_pct=0.20, require_above_ma200=False),
            include_backtest=False,
        )
        self.assertEqual(len(rep["proposals"]), 3)
        md = render_ddo_weekly_markdown(rep)
        self.assertIn("DDO_CPS", md)
        self.assertIn("DDO_BWBF", md)
        self.assertIn("DDO_1122", md)

        # Force negative VRP -> all 3 proposals must stand down
        low_ivs = {d: 0.08 for d in ivs}
        rep_neg = run_ddo_weekly_advisor(
            bars, low_ivs, prof,
            DDOAdvisorConfig(account_size=100_000.0, symbol="^RUT", require_positive_vrp=True, require_above_ma200=False),
            include_backtest=False,
        )
        self.assertTrue(all(p["verdict"] == "STAND_DOWN_NEG_VRP" for p in rep_neg["proposals"]))


if __name__ == "__main__":
    unittest.main()
