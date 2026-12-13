import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from options_lab.portfolio.barbell import (  # noqa: E402
    BarbellConfig,
    render_markdown_report,
    run_barbell_advisor,
)
from options_lab.strategies.jdb.portfolio import generate_synthetic_multi_ticker_bars  # noqa: E402
from options_lab.strategies.timeflies.backtest import SYMBOL_PROFILES, generate_synthetic_rut_daily_bars  # noqa: E402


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
        self.assertEqual(cap["timeflies_target_bp_usd"], 1_000.0)
        self.assertEqual(cap["jdb_sleeve_usd"], 17_000.0)
        self.assertEqual(cap["jdb_1r_usd"], 510.0)
        # ^RUT fits ~$1k BP inside $3k cash sleeve with ~2k cash buffer
        self.assertEqual(cap["tf_selected_symbol"], "^RUT")
        self.assertGreater(cap["tf_deployed_bp_usd"], 500.0)
        self.assertLessEqual(cap["tf_deployed_bp_usd"], 1_300.0)
        self.assertGreater(cap["tf_cash_buffer_usd"], 1_500.0)
        self.assertIsNotNone(report["barbell_backtest"])

        md = render_markdown_report(report)
        self.assertIn("Unified EU Options Barbell Action Plan", md)
        self.assertIn("Cash Sleeve", md)
        self.assertIn("Deployed Buying Power", md)
        self.assertIn("Sleeve 2 (`$17,000`", md)
        self.assertEqual(cap["jdb_instrument_mode"], "both")
        self.assertTrue(cap["account_tier"].startswith("SMALL ("))

    def test_barbell_small_account_guardrail_and_modes(self) -> None:
        jdb_w = generate_synthetic_multi_ticker_bars()
        cat_map = {k: "Synthetic" for k in jdb_w}
        tb, tiv = generate_synthetic_rut_daily_bars(320)
        tf_map = {
            "^GSPC": (tb, tiv, SYMBOL_PROFILES["^GSPC"]),
            "^RUT": (tb, tiv, SYMBOL_PROFILES["^RUT"]),
        }
        # Default guardrail blocks Barbell on accounts > $35,000
        bcfg_blocked = BarbellConfig(
            total_account=200_000.0,
            timeflies_capital=12_000.0,
            timeflies_target_bp=6_000.0,
            jdb_risk_pct_of_sleeve=0.02,
            jdb_instrument="mes",
            jdb_short_regime_ticker="LEADER_A",
        )
        with self.assertRaises(ValueError) as ctx:
            run_barbell_advisor(jdb_w, {}, cat_map, tf_map, bcfg_blocked, include_backtest=False)
        self.assertIn("restricted to small accounts", str(ctx.exception))

        # Explicit allow_large_barbell=True override still works when requested
        bcfg_large = BarbellConfig(
            total_account=200_000.0,
            timeflies_capital=12_000.0,
            timeflies_target_bp=6_000.0,
            jdb_risk_pct_of_sleeve=0.02,
            jdb_instrument="mes",
            jdb_short_regime_ticker="LEADER_A",
            allow_large_barbell=True,
        )
        rep_large = run_barbell_advisor(jdb_w, {}, cat_map, tf_map, bcfg_large, include_backtest=False)
        cap_l = rep_large["capital_allocation"]
        self.assertEqual(cap_l["jdb_instrument_mode"], "mes")
        self.assertEqual(cap_l["jdb_sleeve_usd"], 188_000.0)
        self.assertTrue(cap_l["account_tier"].startswith("LARGE ("))
        md_l = render_markdown_report(rep_large)
        self.assertIn("CME Micro Futures", md_l)

        # Small account ($20k) with options and jdb_original modes both succeed
        bcfg_opt = BarbellConfig(
            total_account=20_000.0,
            timeflies_capital=3_000.0,
            timeflies_target_bp=1_000.0,
            jdb_instrument="options",
            jdb_short_regime_ticker="LEADER_A",
        )
        rep_opt = run_barbell_advisor(jdb_w, {}, cat_map, tf_map, bcfg_opt, include_backtest=False)
        self.assertEqual(rep_opt["capital_allocation"]["jdb_instrument_mode"], "options")
        self.assertIn("EU Vertical Option Spread", render_markdown_report(rep_opt))

        bcfg_orig = BarbellConfig(
            total_account=20_000.0,
            timeflies_capital=3_000.0,
            timeflies_target_bp=1_000.0,
            jdb_instrument="jdb_original",
            jdb_short_regime_ticker="LEADER_A",
        )
        rep_orig = run_barbell_advisor(jdb_w, {}, cat_map, tf_map, bcfg_orig, include_backtest=False)
        self.assertEqual(rep_orig["capital_allocation"]["jdb_instrument_mode"], "jdb_original")
        self.assertIn("Original JDB Cake", render_markdown_report(rep_orig))


if __name__ == "__main__":
    unittest.main()
