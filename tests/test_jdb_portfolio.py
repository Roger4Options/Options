import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from options_lab.core.data import load_csv_bars, save_csv_bars  # noqa: E402
from options_lab.strategies.jdb.backtest import StrategyConfig  # noqa: E402
from options_lab.strategies.jdb.portfolio import (  # noqa: E402
    JDBPortfolioBacktester,
    PortfolioConfig,
    generate_synthetic_multi_ticker_bars,
    load_watchlist,
    parse_components_flag,
)


class TestJDBPortfolio(unittest.TestCase):
    def test_watchlist_has_50_unique_tickers(self) -> None:
        wl_path = ROOT / "config" / "watchlists" / "jdb_50.json"
        all_tickers = load_watchlist(wl_path)
        self.assertEqual(len(all_tickers), 50)
        self.assertEqual(len(set(all_tickers)), 50)

        observed = load_watchlist(wl_path, observed_only=True)
        self.assertGreaterEqual(len(observed), 15)
        for expected in ("SOXX", "NVDA", "MSFT", "TLT", "GLD", "WKL.AS"):
            self.assertIn(expected, observed)

    def test_component_flag_parsing(self) -> None:
        self.assertEqual(parse_components_flag("ALL"), (True, True, True))
        self.assertEqual(parse_components_flag("C2"), (False, True, False))
        self.assertEqual(parse_components_flag("c1, c3"), (True, False, True))

    def test_multi_ticker_portfolio_shared_equity_and_risk_cap(self) -> None:
        bars_map = generate_synthetic_multi_ticker_bars()

        # Full portfolio with generous risk cap executes across all 3 synthetic leaders
        pcfg_full = PortfolioConfig(
            strategy=StrategyConfig(use_cake_cherry=True, min_rr=3.0),
            max_concurrent_positions=10,
            max_open_risk_pct=0.10,
        )
        res_full = JDBPortfolioBacktester(bars_map, "W", pcfg_full).run()
        self.assertEqual(res_full["tickers_loaded"], 3)
        self.assertEqual(len(res_full["by_ticker"]), 3)
        self.assertGreater(res_full["final_equity"], pcfg_full.strategy.initial_capital)
        self.assertGreaterEqual(res_full["worst_r_loss"], -1.15)

        # Component 2 only filter isolates strictly C2_FIB50_SHORT trades
        pcfg_c2 = PortfolioConfig(
            strategy=StrategyConfig(
                use_cake_cherry=False,
                min_rr=3.0,
                enable_comp1=False,
                enable_comp2=True,
                enable_comp3=False,
            ),
            max_concurrent_positions=10,
        )
        res_c2 = JDBPortfolioBacktester(bars_map, "W", pcfg_c2).run()
        self.assertGreaterEqual(res_c2["trades_executed"], 3)
        self.assertEqual(set(res_c2["by_component"].keys()), {"C2_FIB50_SHORT"})

        # Strict 1-position cap limits simultaneous overlapping linear trades
        pcfg_tight = PortfolioConfig(
            strategy=StrategyConfig(use_cake_cherry=False, min_rr=3.0),
            max_concurrent_positions=1,
            max_open_risk_pct=0.01,
        )
        res_tight = JDBPortfolioBacktester(bars_map, "W", pcfg_tight).run()
        self.assertGreaterEqual(res_tight["skipped_by_risk_cap"], 1)

    def test_category_cap_and_short_regime_filter(self) -> None:
        bars_map = generate_synthetic_multi_ticker_bars()
        same_cat = {sym: "Semiconductors_AI" for sym in bars_map}

        # Category cap of 1 forces skipped_by_category_cap >= 1 when staggered leaders overlap
        pcfg_cat = PortfolioConfig(
            strategy=StrategyConfig(use_cake_cherry=False, min_rr=3.0),
            max_concurrent_positions=10,
            max_per_category=1,
        )
        res_cat = JDBPortfolioBacktester(bars_map, "W", pcfg_cat, same_cat).run()
        self.assertGreaterEqual(res_cat["skipped_by_category_cap"], 1)

        # Short regime filter requiring LEADER_C < EMA20 blocks shorts while LEADER_C is still in uptrend
        pcfg_reg = PortfolioConfig(
            strategy=StrategyConfig(use_cake_cherry=False, min_rr=3.0),
            max_concurrent_positions=10,
            short_regime_ticker="LEADER_C",
            short_regime_ma="EMA20",
        )
        res_reg = JDBPortfolioBacktester(bars_map, "W", pcfg_reg, same_cat).run()
        self.assertGreaterEqual(res_reg["skipped_by_short_regime"], 1)

    def test_csv_cache_roundtrip(self) -> None:
        bars = generate_synthetic_multi_ticker_bars()["LEADER_A"][:10]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "cache" / "TEST_15y_1d.csv"
            save_csv_bars(p, bars)
            reloaded = load_csv_bars(p)
            self.assertEqual(len(reloaded), len(bars))
            self.assertEqual(reloaded[0].date, bars[0].date)
            self.assertAlmostEqual(reloaded[-1].close, bars[-1].close, places=4)


if __name__ == "__main__":
    unittest.main()
