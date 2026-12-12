import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from barbell_advisor import (  # noqa: E402
    BarbellConfig,
    render_markdown_report,
    run_barbell_advisor,
)
from jdb_portfolio import generate_synthetic_multi_ticker_bars  # noqa: E402
from timeflies_backtest import SYMBOL_PROFILES, generate_synthetic_rut_daily_bars  # noqa: E402


class TestBarbellAdvisor(unittest.TestCase):
    def test_capital_split_and_sleeve_selection_3k_plus_rest(self) -> None:
        jdb_w = generate_synthetic_multi_ticker_bars()
        cat_map = {k: "Synthetic" for k in jdb_w}
        tb, tiv = generate_synthetic_rut_daily_bars(320)
        # Provide both ^GSPC ($6k/lot -> too large for $3k sleeve) and ^RUT ($3k/lot -> exact fit!)
        tf_map = {
            "^GSPC": (tb, tiv, SYMBOL_PROFILES["^GSPC"]),
            "^RUT": (tb, tiv, SYMBOL_PROFILES["^RUT"]),
        }
        bcfg = BarbellConfig(
            total_account=20_000.0,
            timeflies_capital=3_000.0,
            jdb_risk_pct_of_sleeve=0.03,
            jdb_short_regime_ticker="LEADER_A",
        )
        report = run_barbell_advisor(jdb_w, {}, cat_map, tf_map, bcfg, include_backtest=True)
        cap = report["capital_allocation"]

        self.assertEqual(cap["total_account_usd"], 20_000.0)
        self.assertEqual(cap["timeflies_sleeve_usd"], 3_000.0)
        self.assertEqual(cap["jdb_sleeve_usd"], 17_000.0)
        self.assertEqual(cap["jdb_1r_usd"], 510.0)
        # ^RUT fits $3k sleeve while ^GSPC ($6k) does not
        self.assertEqual(cap["tf_selected_symbol"], "^RUT")
        self.assertEqual(cap["tf_active_alloc_usd"], 3_000.0)
        self.assertIsNotNone(report["barbell_backtest"])

        md = render_markdown_report(report)
        self.assertIn("Unified EU Options Barbell Action Plan", md)
        self.assertIn("Sleeve 1 (`$3,000`)", md)
        self.assertIn("Sleeve 2 (`$17,000`", md)


if __name__ == "__main__":
    unittest.main()
