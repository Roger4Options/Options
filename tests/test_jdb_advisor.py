import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from jdb_advisor import (  # noqa: E402
    AdvisorConfig,
    apply_sector_cap_selection,
    build_vertical_spread_proposal,
    render_markdown_report,
    run_advisor,
)
from jdb_portfolio import generate_synthetic_multi_ticker_bars  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
