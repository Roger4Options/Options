import datetime as dt
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from options_lab.strategies.timeflies.advisor import (  # noqa: E402
    TimeFliesAdvisorConfig,
    build_live_friday_ticket,
    next_weekly_fridays,
    render_markdown_report,
    run_timeflies_advisor,
)
from options_lab.strategies.timeflies.backtest import SYMBOL_PROFILES, generate_synthetic_rut_daily_bars  # noqa: E402


class TestTimeFliesAdvisor(unittest.TestCase):
    def test_next_weekly_fridays_snaps_to_real_fridays(self) -> None:
        # Normal non-holiday week: Thu Nov 5, 2026 -> Fri Nov 13 (8 DTE), Fri Nov 20 (15 DTE)
        f0, b0 = next_weekly_fridays(dt.date(2026, 11, 5), min_front_dte=6)
        self.assertEqual(f0, dt.date(2026, 11, 13))
        self.assertEqual(b0, dt.date(2026, 11, 20))
        self.assertEqual(f0.weekday(), 4)
        self.assertEqual(b0.weekday(), 4)

        # Holiday rollback (OCC/CBOE rule): Thu Dec 17, 2026 ->
        # Dec 25 (Christmas) rolls back to Thu Dec 24; Jan 1 (New Year's) rolls back to Thu Dec 31!
        f_xmas, b_ny = next_weekly_fridays(dt.date(2026, 12, 17), min_front_dte=6)
        self.assertEqual(f_xmas, dt.date(2026, 12, 24))
        self.assertEqual(b_ny, dt.date(2026, 12, 31))
        self.assertEqual(f_xmas.weekday(), 3)  # Thursday
        self.assertEqual(b_ny.weekday(), 3)    # Thursday

    def test_build_live_friday_ticket_and_guardrails(self) -> None:
        acfg = TimeFliesAdvisorConfig(account_size=20_000.0, max_utilization_pct=0.30)
        ticket = build_live_friday_ticket("^RUT", dt.date(2026, 12, 11), 2646.16, 0.25, SYMBOL_PROFILES["^RUT"], acfg)
        self.assertEqual(len(ticket["legs"]), 5)
        self.assertEqual(len(ticket["payoff_curve_2dte"]), 9)
        self.assertTrue(ticket["fits_30pct_guardrail"])
        # On $20k with 30% max util ($6k), $3k/lot RUT recommends 2 lots ($6k = 30%)
        self.assertEqual(ticket["recommended_lots"], 2)
        self.assertLessEqual(ticket["account_utilization_pct"], 30.0)
        self.assertGreater(ticket["initial_greeks_per_lot"]["theta_per_day_usd"], 0.0)

    def test_advisor_end_to_end_and_markdown_rendering(self) -> None:
        bars, ivs = generate_synthetic_rut_daily_bars(320)
        data_map = {"^RUT": (bars, ivs, SYMBOL_PROFILES["^RUT"])}
        report = run_timeflies_advisor(data_map, TimeFliesAdvisorConfig(account_size=20_000.0), include_backtest=True)
        self.assertEqual(len(report["candidates"]), 1)
        self.assertIsNotNone(report["recommended_pick"])
        md = render_markdown_report(report)
        self.assertIn("Simon Black TimeFlies — Weekly Live Action Plan", md)
        self.assertIn("Combo A (Put Diagonal)", md)
        self.assertIn("Combo B (Call BWB)", md)
        self.assertIn("Perfect Curve", md)

    def test_negative_vrp_hard_guard_blocks_entry(self) -> None:
        bars, ivs = generate_synthetic_rut_daily_bars(320)
        # Force ATM IV to 10% while realized vol is higher -> negative VRP (< 0)
        low_ivs = {d: 0.10 for d in ivs}
        data_map = {"^RUT": (bars, low_ivs, SYMBOL_PROFILES["^RUT"])}
        report = run_timeflies_advisor(data_map, TimeFliesAdvisorConfig(account_size=20_000.0), include_backtest=False)
        cand = report["candidates"][0]
        self.assertLess(cand["vrp_pts"], 0.0)
        self.assertEqual(cand["verdict"], "STAND_DOWN_NEG_VRP")


if __name__ == "__main__":
    unittest.main()
