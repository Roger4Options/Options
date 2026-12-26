"""Offline unit tests for Hybrid Asset Allocation (HAA) & BAA-G12 standalone CLI strategy."""

from __future__ import annotations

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
from options_lab.strategies.haa.advisor import (  # noqa: E402
    HAAAdvisorConfig,
    format_currency,
    normalize_currency,
    render_haa_comparison_markdown,
    render_haa_markdown,
    run_haa_advisor,
    run_haa_preset_comparison,
)
from options_lab.strategies.haa.backtest import (  # noqa: E402
    EU_UCITS_MAP,
    HAA_PRESETS,
    HAAConfig,
    evaluate_haa_allocation,
    generate_synthetic_haa_bars,
    get_haa_preset,
    run_haa_backtest,
    score_13612u,
    score_13612w,
    score_sma13_ratio,
    to_monthly_closes,
)


class TestHAAStrategy(unittest.TestCase):
    def test_momentum_math_13612u_13612w_and_sma13(self) -> None:
        months = [(2024, m) for m in range(1, 13)] + [(2025, 1)]
        # Constant +10% step only on final month -> r1=r3=r6=r12=0.10 => 13612U = 0.10, 13612W = 0.10
        series = {ym: (110.0 if i == 12 else 100.0) for i, ym in enumerate(months)}
        self.assertAlmostEqual(score_13612u(series, months, 12) or 0.0, 0.10, places=6)
        self.assertAlmostEqual(score_13612w(series, months, 12) or 0.0, 0.10, places=6)
        sma13 = (12 * 100.0 + 110.0) / 13.0
        self.assertAlmostEqual(score_sma13_ratio(series, months, 12) or 0.0, (110.0 / sma13) - 1.0, places=6)
        # Insufficient lookback returns None
        self.assertIsNone(score_13612u(series, months, 6))
        self.assertIsNone(score_13612w(series, months, 6))
        self.assertIsNone(score_sma13_ratio(series, months, 6))

    def test_presets_and_canary_offensive_vs_defensive_switching(self) -> None:
        self.assertEqual(set(HAA_PRESETS.keys()), {"balanced", "growth", "baa_g12"})
        self.assertEqual(get_haa_preset("GROWTH").top_k, 2)
        with self.assertRaises(ValueError):
            get_haa_preset("nonexistent")

        bmap = generate_synthetic_haa_bars(36)
        cfg = HAAConfig.from_preset("balanced")
        mdata = {s: to_monthly_closes(bmap[s]) for s in cfg.required_symbols}
        common = sorted(set.intersection(*(set(m.keys()) for m in mdata.values())))

        # Month 13 -> TIP uptrend -> OFFENSIVE; Month 20 -> TIP dip -> DEFENSIVE
        d_off = evaluate_haa_allocation(common, mdata, 13, cfg)
        self.assertEqual(d_off["regime"], "OFFENSIVE")
        self.assertAlmostEqual(sum(d_off["weights"].values()), 1.0, places=4)

        d_def = evaluate_haa_allocation(common, mdata, 20, cfg)
        self.assertEqual(d_def["regime"], "DEFENSIVE")
        self.assertEqual(sum(d_def["weights"].values()), 1.0)
        self.assertTrue(set(d_def["weights"].keys()).issubset({"IEF", "BIL"}))

    def test_backtest_validation_short_series_and_all_presets(self) -> None:
        bmap = generate_synthetic_haa_bars(36)
        with self.assertRaises(ValueError):
            run_haa_backtest(bmap, HAAConfig(initial_capital=0.0))
        with self.assertRaises(ValueError):
            run_haa_backtest({}, HAAConfig())

        short_map = {s: bars[:10] for s, bars in bmap.items()}
        empty = run_haa_backtest(short_map, HAAConfig())
        self.assertEqual(empty["months"], 0)
        self.assertEqual(empty["final_equity_usd"], 20_000.0)

        for pname in HAA_PRESETS:
            res = run_haa_backtest(bmap, HAAConfig.from_preset(pname))
            self.assertEqual(res["preset"], pname)
            self.assertGreater(res["months"], 12)
            self.assertGreater(res["rebalances"], 0)
            self.assertGreater(res["final_equity_usd"], 15_000.0)
            self.assertGreater(res["defensive_pct"], 0.0)

    def test_eu_ucits_mapping_covers_entire_keller_universe(self) -> None:
        all_syms = {s for pr in HAA_PRESETS.values() for s in pr.required_symbols}
        for sym in all_syms:
            self.assertIn(sym, EU_UCITS_MAP, f"Missing EU UCITS mapping for {sym}")

    def test_advisor_deposit_collateral_sizing_and_markdown_rendering(self) -> None:
        bmap = generate_synthetic_haa_bars(36)
        acfg = HAAAdvisorConfig.from_preset("balanced", account_size=20_000.0, monthly_deposit_usd=1_000.0, collateral_pct=0.70)
        rep = run_haa_advisor(bmap, acfg, include_backtest=True)
        self.assertEqual(rep["total_after_deposit_usd"], 21_000.0)
        self.assertEqual(rep["haa_budget_usd"], 14_700.0)
        self.assertEqual(rep["cash_buffer_usd"], 6_300.0)
        self.assertAlmostEqual(rep["est_margin_power_usd"], 6_300.0 + 14_700.0 * 0.70, places=2)
        self.assertAlmostEqual(sum(a["target_usd"] for a in rep["allocations"]), 14_700.0, delta=2.0)

        md = render_haa_markdown(rep)
        self.assertIn("Hybrid Asset Allocation", md)
        self.assertIn("EU UCITS Ticker", md)
        self.assertIn("$21,000", md)

        comp = run_haa_preset_comparison(bmap, account_size=20_000.0, monthly_deposit_usd=1_000.0, include_backtest=True)
        self.assertEqual([r["preset"] for r in comp["presets"]], ["balanced", "growth", "baa_g12"])
        md_all = render_haa_comparison_markdown(comp)
        self.assertIn("All-Presets Comparison", md_all)
        for pname in HAA_PRESETS:
            self.assertIn(pname, md_all)

    def test_cli_haa_single_and_all_presets_offline(self) -> None:
        bmap = generate_synthetic_haa_bars(36)
        with tempfile.TemporaryDirectory() as tmp:
            md1, j1 = Path(tmp) / "haa_all.md", Path(tmp) / "haa_all.json"
            md2, j2 = Path(tmp) / "haa_g.md", Path(tmp) / "haa_g.json"
            with mock.patch(
                "options_lab.strategies.haa.advisor.load_haa_universe_bars",
                side_effect=lambda syms, **kwargs: {s: bmap[s] for s in syms},
            ):
                rc1 = cli.main(
                    ["haa", "--preset", "all", "--account", "20000", "--deposit", "1000", "--md-out", str(md1), "--json-out", str(j1)]
                )
                rc2 = cli.main(
                    ["haa", "--preset", "growth", "--account", "25000", "--deposit", "1000", "--no-backtest", "--md-out", str(md2), "--json-out", str(j2)]
                )
            self.assertEqual(rc1, 0)
            self.assertEqual(rc2, 0)
            p1 = json.loads(j1.read_text(encoding="utf-8"))
            self.assertEqual(p1["preset"], "all")
            self.assertEqual(len(p1["presets"]), 3)
            p2 = json.loads(j2.read_text(encoding="utf-8"))
            self.assertEqual(p2["preset"], "growth")
            self.assertEqual(p2["total_after_deposit_usd"], 26_000.0)

    def test_currency_formatting_pln_eur_usd_and_ike_spot_mode(self) -> None:
        self.assertEqual(format_currency(190_000.0, "pln"), "190,000 PLN")
        self.assertEqual(format_currency(1_000.0, "PLN", signed=True), "+1,000 PLN")
        self.assertEqual(format_currency(20_000.0, "EUR"), "€20,000")
        self.assertEqual(format_currency(20_000.0, "USD"), "$20,000")
        with self.assertRaises(ValueError):
            normalize_currency("GBP")

        bmap = generate_synthetic_haa_bars(36)
        acfg = HAAAdvisorConfig.from_preset(
            "balanced", account_size=190_000.0, monthly_deposit_usd=0.0, collateral_pct=1.0, currency="PLN"
        )
        rep = run_haa_advisor(bmap, acfg, include_backtest=False)
        self.assertEqual(rep["currency"], "PLN")
        md = render_haa_markdown(rep)
        self.assertIn("190,000 PLN", md)
        self.assertIn("100% Spot / IKE (No Margin)", md)
        self.assertIn("Target Allocation (PLN)", md)

        with tempfile.TemporaryDirectory() as tmp:
            md_pln, j_pln = Path(tmp) / "ike.md", Path(tmp) / "ike.json"
            with mock.patch(
                "options_lab.strategies.haa.advisor.load_haa_universe_bars",
                side_effect=lambda syms, **kwargs: {s: bmap[s] for s in syms},
            ):
                rc = cli.main(
                    [
                        "haa",
                        "--preset",
                        "balanced",
                        "--account",
                        "190000",
                        "--deposit",
                        "0",
                        "--collateral-pct",
                        "1.0",
                        "--currency",
                        "PLN",
                        "--no-backtest",
                        "--md-out",
                        str(md_pln),
                        "--json-out",
                        str(j_pln),
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertIn("190,000 PLN", md_pln.read_text(encoding="utf-8"))
            self.assertEqual(json.loads(j_pln.read_text(encoding="utf-8"))["currency"], "PLN")


if __name__ == "__main__":
    unittest.main()
