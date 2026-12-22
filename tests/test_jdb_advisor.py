import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from options_lab.core.instruments import (  # noqa: E402
    build_futures_proposal,
    build_jdb_original_proposal,
    build_vertical_spread_proposal,
    format_execution_cell,
)
from options_lab.strategies.jdb.advisor import (  # noqa: E402
    AdvisorConfig,
    apply_sector_cap_selection,
    render_markdown_report,
    run_advisor,
)
from options_lab.strategies.jdb.portfolio import generate_synthetic_multi_ticker_bars  # noqa: E402


class TestJDBAdvisor(unittest.TestCase):
    def test_sector_cap_selection_limits_category_concentration(self) -> None:
        cands = [
            {"ticker": "NVDA", "category": "Semiconductors_AI", "score": 90},
            {"ticker": "SOXX", "category": "Semiconductors_AI", "score": 85},
            {"ticker": "AMD", "category": "Semiconductors_AI", "score": 80},
            {"ticker": "SPY", "category": "US_Indices", "score": 78},
        ]
        selected, deferred = apply_sector_cap_selection(cands, max_per_category=2)
        self.assertEqual([x["ticker"] for x in selected], ["NVDA", "SOXX", "SPY"])
        self.assertEqual([x["ticker"] for x in deferred], ["AMD"])

    def test_synthetic_advisor_runs_and_renders_markdown(self) -> None:
        bars_w = generate_synthetic_multi_ticker_bars()
        cat_map = {k: "Synthetic" for k in bars_w}
        acfg = AdvisorConfig(short_regime_ticker="LEADER_A", max_per_category=2)
        report = run_advisor(bars_w, {}, cat_map, acfg, include_backtest=True)

        self.assertIn("macro_regime", report)
        self.assertIn("possible_setups_now", report)
        self.assertTrue(report["macro_regime"]["shorts_allowed"])
        self.assertIsNotNone(report["validated_backtest_summary"]["linear_only"])
        md = render_markdown_report(report)
        self.assertIn("# JDB (`@JDB_trading`) Live Strategy Action Plan", md)
        self.assertIn("Macro & Leader Regime Dashboard", md)
        self.assertIn("Possible Setups Right Now", md)
        self.assertIn("EU Option Spreads", md)

    def test_vertical_spread_proposal_short_and_long(self) -> None:
        acfg = AdvisorConfig(account_size=20_000.0, risk_per_trade=0.05)
        bear = build_vertical_spread_proposal("short", 684.54, 508.62, 0.28, 1000.0, acfg)
        self.assertEqual(bear["strategy"], "Bear Put Spread")
        self.assertGreater(bear["long_strike"], bear["short_strike"])
        self.assertGreater(bear["est_debit"], 0.0)
        self.assertGreater(bear["est_spread_rr"], 1.0)
        self.assertLess(bear["breakeven"], bear["long_strike"])

        bull = build_vertical_spread_proposal("long", 31.46, 45.77, 0.25, 1000.0, acfg)
        self.assertEqual(bull["strategy"], "Bull Call Spread")
        self.assertLess(bull["long_strike"], bull["short_strike"])
        self.assertGreater(bull["est_debit"], 0.0)
        self.assertGreater(bull["est_spread_rr"], 1.0)
        self.assertGreater(bull["breakeven"], bull["long_strike"])

    def test_futures_proposal_small_medium_large_and_unsupported(self) -> None:
        # 1. Small account ($17k sleeve, 1R = $510) on wide-stop SPY (25 SPY pts = 250 MES pts -> $1,250 risk/MES > $510)
        acfg_small = AdvisorConfig(account_size=17_000.0, risk_per_trade=0.03, instrument_mode="mes")
        fp_small = build_futures_proposal("SPY", "short", 680.0, 705.0, 510.0, 17_000.0, 510.0, acfg_small)
        self.assertTrue(fp_small["supported"])
        self.assertEqual(fp_small["micro_symbol"], "MES")
        self.assertEqual(fp_small["micro_contracts"], 0)
        self.assertFalse(fp_small["fits_1r"])
        self.assertIn("use EU Option Spread instead", fp_small["summary"])

        # 2. Medium account ($100k sleeve, 1R = $3,000) -> 2x MES fits cleanly + Cake+Cherry note
        acfg_mid = AdvisorConfig(account_size=100_000.0, risk_per_trade=0.03, instrument_mode="mes")
        fp_mid = build_futures_proposal("SPY", "short", 680.0, 705.0, 510.0, 100_000.0, 3_000.0, acfg_mid)
        self.assertTrue(fp_mid["fits_1r"])
        self.assertEqual(fp_mid["micro_contracts"], 2)
        self.assertIn("2x MES", fp_mid["summary"])
        self.assertIn("Cake+Cherry", fp_mid["cake_cherry_note"])

        # 3. Large account ($500k sleeve, 1R = $15,000, 20 SPY pts = 200 MES pts = $1,000/MES -> 15 micros -> 1x ES + 5x MES)
        acfg_large = AdvisorConfig(account_size=500_000.0, risk_per_trade=0.03, instrument_mode="both")
        fp_large = build_futures_proposal("SPY", "short", 680.0, 700.0, 510.0, 500_000.0, 15_000.0, acfg_large)
        self.assertTrue(fp_large["fits_1r"])
        self.assertEqual(fp_large["micro_contracts"], 15)
        self.assertIn("1x ES + 5x MES", fp_large["summary"])

        # 4. Unsupported equity ticker (no direct CME Micro) -> clear options fallback
        fp_nvda = build_futures_proposal("NVDA", "short", 130.0, 145.0, 80.0, 100_000.0, 3_000.0, acfg_mid)
        self.assertFalse(fp_nvda["supported"])
        self.assertIn("EU Vertical Option Spread", fp_nvda["summary"])

    def test_format_execution_cell_modes(self) -> None:
        acfg = AdvisorConfig(account_size=100_000.0, risk_per_trade=0.03)
        item = {
            "option_spread": build_vertical_spread_proposal("short", 680.0, 510.0, 0.25, 3_000.0, acfg),
            "futures_proposal": build_futures_proposal("SPY", "short", 680.0, 705.0, 510.0, 100_000.0, 3_000.0, acfg),
        }
        inst_opt, sz_opt = format_execution_cell(item, "options")
        self.assertIn("Buy 660P / Sell", inst_opt)
        self.assertNotIn("MES", inst_opt)

        inst_mes, sz_mes = format_execution_cell(item, "mes")
        self.assertIn("MES", inst_mes)
        self.assertIn("2x MES", sz_mes)

        inst_both, sz_both = format_execution_cell(item, "both")
        self.assertIn("MES", inst_both)
        self.assertIn("Opts:", sz_both)
        self.assertIn("Fut:", sz_both)

    def test_jdb_original_cake_cherry_proposal_and_rendering(self) -> None:
        acfg = AdvisorConfig(account_size=100_000.0, risk_per_trade=0.01, instrument_mode="jdb_original")
        # Short C2 setup with $1k risk ($333 Cherry -> 0 affordable 12M put ladder sets on $280 stock -> M3 linear_only!)
        orig_s = build_jdb_original_proposal("short", 280.0, 290.0, 220.0, 0.25, 100_000.0, 1_000.0, acfg)
        self.assertEqual(orig_s["action"], "SHORT")
        self.assertEqual(orig_s["cake_shares"], 66)
        self.assertEqual(orig_s["ladder_sets_for_cherry"], 0)
        self.assertEqual(orig_s["actual_cherry_cost_usd"], 0.0)
        self.assertGreater(orig_s["strikes"]["K1"], orig_s["strikes"]["K2"])
        self.assertGreater(orig_s["strikes"]["K2"], orig_s["strikes"]["K3"])
        self.assertFalse(orig_s["passes_5x_staged"])
        self.assertEqual(orig_s["recommended_vehicle"], "linear_only")

        # Larger short account ($500k, $15k 1R -> $5k Cherry) can afford >= 1 put ladder set, showing tail > staged R/R
        orig_s_big = build_jdb_original_proposal("short", 280.0, 290.0, 220.0, 0.25, 500_000.0, 15_000.0, acfg)
        self.assertGreaterEqual(orig_s_big["ladder_sets_for_cherry"], 1)
        self.assertGreater(orig_s_big["tail_rr_plus20pct"], orig_s_big["staged_rr_at_target"])

        # Long C3 setup with tight 3.7% stop and 3% risk ($3k -> 2/3=$2k Cake -> $54.2k notional > $50k 50% cap!)
        orig_l = build_jdb_original_proposal("long", 31.46, 30.30, 56.75, 0.28, 100_000.0, 3_000.0, acfg)
        self.assertEqual(orig_l["action"], "BUY")
        self.assertTrue(orig_l["cake_notional_capped"])
        self.assertLessEqual(orig_l["cake_notional_usd"], 50_000.0)
        self.assertLess(orig_l["strikes"]["K1"], orig_l["strikes"]["K2"])
        self.assertLess(orig_l["strikes"]["K2"], orig_l["strikes"]["K3"])
        self.assertGreater(orig_l["tail_rr_plus20pct"], orig_l["staged_rr_at_target"])

        inst_o, sz_o = format_execution_cell({"jdb_original_proposal": orig_s}, "jdb_original")
        # Short IWM-like put ladder has linear R/R 6.0x >= 5x but unaffordable/overpriced 12M put ladder -> flags linear_only!
        self.assertIn("100% Linear", inst_o)
        self.assertIn("FAILS 5x", sz_o)

        # High-convexity long (FXI-like) passes >= 5x staged Cake+Cherry cleanly
        self.assertTrue(orig_l["passes_5x_staged"])
        self.assertEqual(orig_l["recommended_vehicle"], "cake_cherry")
        inst_ol, sz_ol = format_execution_cell({"jdb_original_proposal": orig_l}, "jdb_original")
        self.assertIn("BUY", inst_ol)
        self.assertIn("PASS", sz_ol)


if __name__ == "__main__":
    unittest.main()
