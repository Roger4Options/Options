import datetime as dt
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from options_lab.core.pricing import bs_price_and_greeks  # noqa: E402
from options_lab.strategies.timeflies.backtest import (  # noqa: E402
    TimeFliesBacktester,
    TimeFliesConfig,
    construct_timeflies_legs,
    generate_synthetic_rut_daily_bars,
    surface_iv,
)


class TestTimeFliesBacktest(unittest.TestCase):
    def test_bs_greeks_match_finite_differences(self) -> None:
        s, k, t, r, v = 2200.0, 2150.0, 15.0 / 365.0, 0.04, 0.22
        for opt_type in ("call", "put"):
            px, delta, gamma, theta, vega = bs_price_and_greeks(s, k, t, r, v, opt_type)
            ds = 0.5
            px_up = bs_price_and_greeks(s + ds, k, t, r, v, opt_type)[0]
            px_dn = bs_price_and_greeks(s - ds, k, t, r, v, opt_type)[0]
            num_delta = (px_up - px_dn) / (2.0 * ds)
            num_gamma = (px_up - 2.0 * px + px_dn) / (ds * ds)

            dv = 0.001
            num_vega = (bs_price_and_greeks(s, k, t, r, v + dv, opt_type)[0] - px) / (dv * 100.0)

            dt_day = 1.0 / 365.0
            num_theta = bs_price_and_greeks(s, k, t - dt_day, r, v, opt_type)[0] - px

            self.assertAlmostEqual(delta, num_delta, places=3)
            self.assertAlmostEqual(gamma, num_gamma, places=4)
            self.assertAlmostEqual(vega, num_vega, places=2)
            self.assertAlmostEqual(theta, num_theta, places=1)

    def test_timeflies_5leg_geometry_and_positive_theta(self) -> None:
        cfg = TimeFliesConfig(strike_step=5.0, front_dte=8, back_dte=15)
        entry = dt.date(2026, 12, 10)
        spot = 2200.0
        legs, greeks, _ = construct_timeflies_legs(entry, spot, 0.22, cfg)

        self.assertEqual(len(legs), 5)
        k_ps, k_pl, k_c1, k_c2, k_c3 = [leg.strike for leg in legs]
        # Exact ordering: K_pl < K_ps < spot < K_c1 < K_c2 < K_c3
        self.assertLess(k_pl, k_ps)
        self.assertLess(k_ps, spot)
        self.assertLess(spot, k_c1)
        self.assertLess(k_c1, k_c2)
        self.assertLess(k_c2, k_c3)
        # Broken wing wider than inner wing (2x)
        self.assertGreater(k_c3 - k_c2, k_c2 - k_c1)
        # Back put expires strictly after front legs
        self.assertEqual((legs[1].expiry_date - legs[0].expiry_date).days, 7)
        # Core strategy property: strictly theta-positive
        self.assertGreater(greeks["theta_per_day_usd"], 0.0)

    def test_surface_iv_skew_and_term_structure(self) -> None:
        cfg = TimeFliesConfig()
        s = 2000.0
        t_front = 8.0 / 365.0
        t_back = 15.0 / 365.0
        iv_put = surface_iv(s, 1950.0, t_front, 0.20, cfg)
        iv_atm = surface_iv(s, 2000.0, t_front, 0.20, cfg)
        iv_call = surface_iv(s, 2050.0, t_front, 0.20, cfg)
        self.assertGreater(iv_put, iv_atm)
        self.assertGreater(iv_atm, iv_call)

        # Normal contango (VIX 18): back > front; Panic backwardation (VIX 35): front > back
        self.assertGreater(surface_iv(s, s, t_back, 0.18, cfg), surface_iv(s, s, t_front, 0.18, cfg))
        self.assertGreater(surface_iv(s, s, t_front, 0.35, cfg), surface_iv(s, s, t_back, 0.35, cfg))

    def test_synthetic_backtest_vix_filter_and_live_ticket(self) -> None:
        bars, iv_map = generate_synthetic_rut_daily_bars(400)
        cfg = TimeFliesConfig(fixed_lots=1, max_vix=28.0)
        bt = TimeFliesBacktester(bars, iv_map, cfg, "SYNTH_RUT")
        res = bt.run()

        self.assertGreater(res["trades"], 30)
        self.assertGreater(res["skipped_by_vix"], 0)
        self.assertGreater(res["win_rate_pct"], 50.0)

        ticket = bt.propose_live_ticket()
        self.assertEqual(len(ticket["legs"]), 5)
        self.assertGreater(ticket["profit_target_usd"], 0.0)
        self.assertLess(ticket["stop_loss_usd"], 0.0)


if __name__ == "__main__":
    unittest.main()
