import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

import run as run_cli  # noqa: E402

from options_lab.core.data import Bar, load_or_fetch_yahoo_bars, save_csv_bars  # noqa: E402
from options_lab.portfolio.barbell import BarbellConfig, render_markdown_report, run_barbell_advisor  # noqa: E402
from options_lab.portfolio.positions import (  # noqa: E402
    add_position,
    close_position,
    load_positions,
    summarize_open_positions,
)
from options_lab.strategies.jdb.portfolio import generate_synthetic_multi_ticker_bars  # noqa: E402
from options_lab.strategies.timeflies.backtest import SYMBOL_PROFILES, generate_synthetic_rut_daily_bars  # noqa: E402


class TestPositionsAndCLI(unittest.TestCase):
    def test_smart_cache_slices_30y_for_shorter_horizons(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            start = dt.date(2000, 1, 3)
            # Create 25 years of daily bars saved as 30y cache
            bars_25y = [
                Bar(start + dt.timedelta(days=i * 7), 100.0 + i * 0.1, 102.0 + i * 0.1, 99.0 + i * 0.1, 101.0 + i * 0.1)
                for i in range(25 * 52)
            ]
            save_csv_bars(cache_dir / "TESTSYM_30y_1d.csv", bars_25y)

            sliced_12y = load_or_fetch_yahoo_bars("TESTSYM", years=12, cache_dir=cache_dir, refresh_cache=False)
            self.assertGreater(len(sliced_12y), 500)
            self.assertLess(len(sliced_12y), len(bars_25y))
            self.assertEqual(sliced_12y[-1].date, bars_25y[-1].date)

    def test_positions_ledger_add_summarize_and_close(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pos_file = Path(tmp) / "positions.json"
            self.assertEqual(load_positions(pos_file), [])

            p_tf = add_position(
                pos_file, sleeve="timeflies", symbol="XSP", category="TimeFlies_Income",
                instrument="option_5leg", direction="neutral", qty=1, buying_power_usd=623.0, risk_usd=112.0,
            )
            p_j1 = add_position(
                pos_file, sleeve="jdb", symbol="IWM", category="US_Indices",
                instrument="cme_micro_future", direction="short", qty=1, buying_power_usd=900.0, risk_usd=467.0,
            )
            p_j2 = add_position(
                pos_file, sleeve="jdb", symbol="SPY", category="US_Indices",
                instrument="option_spread", direction="short", qty=1, buying_power_usd=500.0, risk_usd=500.0,
            )

            all_pos = load_positions(pos_file)
            self.assertEqual(len(all_pos), 3)
            summ = summarize_open_positions(
                all_pos, tf_sleeve_usd=3_000.0, tf_target_bp_usd=1_000.0,
                jdb_max_open_risk_usd=1_700.0, jdb_max_per_category=2,
            )
            self.assertEqual(summ["open_count"], 3)
            self.assertEqual(summ["tf_used_bp_usd"], 623.0)
            self.assertEqual(summ["jdb_used_risk_usd"], 967.0)
            self.assertEqual(summ["jdb_remaining_risk_usd"], 733.0)
            self.assertEqual(summ["jdb_capacity_status"], "OK")
            self.assertEqual(summ["jdb_saturated_categories"], ["US_Indices"])
            self.assertIn("IWM", summ["jdb_open_symbols"])

            closed = close_position(pos_file, p_tf.id, realized_pnl_usd=62.5)
            self.assertEqual(closed.status, "closed")
            summ2 = summarize_open_positions(
                load_positions(pos_file), tf_sleeve_usd=3_000.0, tf_target_bp_usd=1_000.0,
                jdb_max_open_risk_usd=1_700.0, jdb_max_per_category=2,
            )
            self.assertEqual(summ2["open_count"], 2)
            self.assertEqual(summ2["closed_count"], 1)
            self.assertEqual(summ2["realized_pnl_usd"], 62.5)
            self.assertEqual(p_j1.symbol, "IWM")
            self.assertEqual(p_j2.symbol, "SPY")

    def test_barbell_integrates_open_positions_and_profiles_load(self) -> None:
        name, prof = run_cli.load_profile("small_20k")
        self.assertEqual(name, "small_20k")
        self.assertEqual(prof["strategy_mode"], "jdb_only")
        self.assertEqual(prof["account"], 20000.0)
        self.assertEqual(prof["timeflies_capital"], 0.0)
        self.assertEqual(prof["timeflies_bp"], 0.0)
        self.assertTrue(prof["enable_mean_reversion"])

        # Opt-in small-account Barbell profile remains available on small_20k_rut
        n_rut, p_rut = run_cli.load_profile("small_20k_rut")
        self.assertEqual(n_rut, "small_20k_rut")
        self.assertEqual(p_rut["strategy_mode"], "barbell")
        self.assertEqual(p_rut["timeflies_bp"], 1700.0)

        # Larger profiles are strictly JDB-only (no Barbell) and default to jdb_original
        n_orig, p_orig = run_cli.load_profile("jdb_original_100k")
        self.assertEqual(n_orig, "jdb_original_100k")
        self.assertEqual(p_orig["strategy_mode"], "jdb_only")
        self.assertEqual(p_orig["jdb_instrument"], "jdb_original")
        self.assertEqual(p_orig["timeflies_capital"], 0.0)
        # Calling `run.py barbell` on a large JDB-only profile is blocked by the small-account guardrail
        self.assertEqual(run_cli.main(["barbell", "--profile", "jdb_original_100k"]), 2)

        jdb_w = generate_synthetic_multi_ticker_bars()
        cat_map = {k: "Synthetic" for k in jdb_w}
        tb, tiv = generate_synthetic_rut_daily_bars(320)
        tf_map = {"^RUT": (tb, tiv, SYMBOL_PROFILES["^RUT"])}

        with tempfile.TemporaryDirectory() as tmp:
            pos_file = Path(tmp) / "positions.json"
            add_position(
                pos_file, sleeve="jdb", symbol="LEADER_A", category="Synthetic",
                instrument="option_spread", direction="short", qty=1, buying_power_usd=500.0, risk_usd=500.0,
            )
            bcfg = BarbellConfig(total_account=20_000.0, timeflies_capital=3_000.0, jdb_short_regime_ticker="LEADER_A")
            rep = run_barbell_advisor(
                jdb_w, {}, cat_map, tf_map, bcfg, include_backtest=False, positions=load_positions(pos_file)
            )
            self.assertEqual(rep["active_positions"]["open_count"], 1)
            self.assertEqual(rep["active_positions"]["jdb_remaining_risk_usd"], 1200.0)
            md = render_markdown_report(rep)
            self.assertIn("1B. Live Open Positions & Remaining Capacity", md)
            self.assertIn("LEADER_A", md)


if __name__ == "__main__":
    unittest.main()
