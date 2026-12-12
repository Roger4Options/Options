import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from options_lab.strategies.jdb.options_check import (  # noqa: E402
    LiveOptionQuote,
    LiveSetupCheck,
    evaluate_live_cake_cherry,
    evaluate_live_vertical_spread,
    load_setups_from_json,
)


class TestJDBOptionsCheck(unittest.TestCase):
    def test_jdb_textbook_long_example_passes_5x(self) -> None:
        # JDB's Nov 16, 2023 example: Stock 100 -> 200 (SL 90), 6M calls 150 ($5), 175 ($2.50), 200 ($1)
        setup = LiveSetupCheck(
            ticker="JDB_EXAMPLE",
            direction="long",
            spot=100.0,
            entry=100.0,
            stop=90.0,
            target=200.0,
            expiry="2027-06-18",
            quotes=(
                LiveOptionQuote(150.0, 4.9, 5.0, 30.0, 1000),
                LiveOptionQuote(175.0, 2.4, 2.5, 32.0, 1000),
                LiveOptionQuote(200.0, 0.95, 1.0, 34.0, 1000),
            ),
        )
        res = evaluate_live_cake_cherry(setup, risk_budget=1000.0, min_rr=5.0, fill_at="ask", allocation="equal_contracts")
        self.assertEqual(res["linear_rr"], 10.0)
        self.assertEqual(res["k1_multiple_at_K2"], 5.0)   # (175-150)/5 = 5x
        self.assertEqual(res["k2_multiple_at_K3"], 10.0)  # (200-175)/2.5 = 10x
        self.assertTrue(res["passes_jdb_5x_linear"])
        # At exact K3=200 (K3 runner=0), combined R/R is 4.96x; with +20% tail extension it exceeds 5x (5.75x)
        self.assertAlmostEqual(res["cake_cherry_intrinsic_rr_at_K3"], 4.96, places=2)
        self.assertGreater(res["cake_cherry_rr_with_20pct_tail"], 5.5)

    def test_live_quotes_json_loads_and_evaluates(self) -> None:
        setups = load_setups_from_json(ROOT / "data" / "quotes" / "live_option_quotes_2026_12_11.json")
        self.assertEqual(len(setups), 4)
        for s in setups:
            res = evaluate_live_cake_cherry(s, fill_at="ask")
            self.assertGreater(res["iv_skew_pts"], 0.0)
            self.assertGreater(res["max_half_spread_pct"], 0.0)
            sp = evaluate_live_vertical_spread(s, risk_budget=1000.0, fill_at="ask")
            self.assertEqual(sp["strategy"], "Bear Put Spread")
            self.assertGreater(sp["spread_rr"], res["cake_cherry_intrinsic_rr_at_K3"])
            self.assertGreater(sp["iv_skew_credit_pts"], 0.0)


if __name__ == "__main__":
    unittest.main()
