"""Golden regression snapshot tests locking exact backtest metrics across all 7 strategies (13 variants)."""

from __future__ import annotations

import datetime as dt
import math
import sys
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from options_lab.core.data import Bar  # noqa: E402
from options_lab.strategies import get_strategy  # noqa: E402
from options_lab.strategies.ddo.backtest import DDOBacktestConfig  # noqa: E402
from options_lab.strategies.haa.backtest import HAAConfig, generate_synthetic_haa_bars  # noqa: E402
from options_lab.strategies.jade_lizard.backtest import JadeLizardConfig  # noqa: E402
from options_lab.strategies.jdb.backtest import StrategyConfig, generate_jdb_synthetic_weekly_bars  # noqa: E402
from options_lab.strategies.mean_reversion.backtest import RSI2IBSConfig  # noqa: E402
from options_lab.strategies.timeflies.backtest import TimeFliesConfig, generate_synthetic_rut_daily_bars  # noqa: E402
from options_lab.strategies.vix_curl.backtest import VixCurlConfig  # noqa: E402


def _make_deterministic_spy_vix_bars() -> tuple[list[Bar], list[Bar]]:
    spy: list[Bar] = []
    vix: list[Bar] = []
    d = dt.date(2020, 1, 2)
    px = 320.0
    for i in range(600):
        while d.weekday() >= 5:
            d += dt.timedelta(days=1)
        if i in (250, 251, 252, 420, 421, 422):
            px *= 0.965
            v = 30.0 + (i % 3) * 2.5
        elif i in (253, 254, 423, 424):
            px *= 1.028
            v = 26.0
        elif i % 37 in (0, 1):
            px *= 0.982
            v = 19.5
        else:
            px *= 1.0022
            v = 15.5 + math.sin(i / 11.0) * 1.8
        hi = px * (1.012 if i % 37 in (0, 1) else 1.006)
        lo = px * (0.996 if i % 37 in (0, 1) else 0.994)
        spy.append(Bar(d, round(px * 0.999, 2), round(hi, 2), round(lo, 2), round(px, 2)))
        vix.append(Bar(d, round(v, 2), round(v + 1.0, 2), round(v - 0.8, 2), round(v, 2)))
        d += dt.timedelta(days=1)
    return spy, vix


GOLDEN_BACKTEST_SNAPSHOTS: dict[str, dict[str, Any]] = {
    "jdb_linear": {
        "strategy_id": "jdb",
        "trades": 2,
        "win_rate_pct": 100.0,
        "profit_factor": 99.9,
        "total_return_pct": 7.97,
        "cagr_pct": 1.06,
        "max_drawdown_pct": 2.42,
        "final_equity": 107971.58,
    },
    "jdb_cake_cherry": {
        "strategy_id": "jdb",
        "trades": 2,
        "win_rate_pct": 100.0,
        "profit_factor": 99.9,
        "total_return_pct": 25.62,
        "cagr_pct": 3.17,
        "max_drawdown_pct": 5.56,
        "final_equity": 125616.41,
    },
    "timeflies": {
        "strategy_id": "timeflies",
        "trades": 75,
        "win_rate_pct": 74.7,
        "profit_factor": 4.75,
        "total_return_pct": 74.86,
        "cagr_pct": 44.07,
        "max_drawdown_pct": 1.93,
        "final_equity": 34971.47,
    },
    "mean_reversion": {
        "strategy_id": "mean_reversion",
        "trades": 2,
        "win_rate_pct": 100.0,
        "profit_factor": 99.9,
        "total_return_pct": 1.3,
        "cagr_pct": 0.9,
        "max_drawdown_pct": 0.0,
        "final_equity": 20260.0,
    },
    "vix_curl_b1": {
        "strategy_id": "vix_curl",
        "trades": 5,
        "win_rate_pct": 100.0,
        "profit_factor": 99.9,
        "total_return_pct": 10.6,
        "cagr_pct": 4.5,
        "max_drawdown_pct": 5.1,
        "final_equity": 22120.0,
    },
    "vix_curl_b2": {
        "strategy_id": "vix_curl",
        "trades": 4,
        "win_rate_pct": 75.0,
        "profit_factor": 15.83,
        "total_return_pct": 11.6,
        "cagr_pct": 5.0,
        "max_drawdown_pct": 3.4,
        "final_equity": 22320.0,
    },
    "ddo_cps": {
        "strategy_id": "ddo",
        "trades": 73,
        "win_rate_pct": 95.9,
        "profit_factor": 4.02,
        "total_return_pct": 83.5,
        "cagr_pct": 52.7,
        "max_drawdown_pct": 17.2,
        "final_equity": 36701.12,
    },
    "ddo_bwbf": {
        "strategy_id": "ddo",
        "trades": 73,
        "win_rate_pct": 97.3,
        "profit_factor": 16.08,
        "total_return_pct": 101.0,
        "cagr_pct": 62.7,
        "max_drawdown_pct": 5.1,
        "final_equity": 40193.94,
    },
    "ddo_1122": {
        "strategy_id": "ddo",
        "trades": 44,
        "win_rate_pct": 95.5,
        "profit_factor": 6.98,
        "total_return_pct": 51.9,
        "cagr_pct": 33.8,
        "max_drawdown_pct": 7.2,
        "final_equity": 151875.15,
    },
    "jade_lizard": {
        "strategy_id": "jade_lizard",
        "trades": 58,
        "win_rate_pct": 94.8,
        "profit_factor": 2.32,
        "total_return_pct": 73.4,
        "cagr_pct": 46.8,
        "max_drawdown_pct": 31.8,
        "final_equity": 173372.98,
    },
    "haa_balanced": {
        "strategy_id": "haa",
        "trades": 7,
        "win_rate_pct": 78.3,
        "profit_factor": 1.89,
        "total_return_pct": 6.9,
        "cagr_pct": 3.5,
        "max_drawdown_pct": 7.2,
        "final_equity": 21372.17,
    },
    "haa_growth": {
        "strategy_id": "haa",
        "trades": 6,
        "win_rate_pct": 82.6,
        "profit_factor": 3.76,
        "total_return_pct": 21.7,
        "cagr_pct": 10.8,
        "max_drawdown_pct": 7.2,
        "final_equity": 24335.37,
    },
    "haa_baa_g12": {
        "strategy_id": "haa",
        "trades": 8,
        "win_rate_pct": 78.3,
        "profit_factor": 4.19,
        "total_return_pct": 19.9,
        "cagr_pct": 9.9,
        "max_drawdown_pct": 5.1,
        "final_equity": 23975.2,
    },
}


class TestBacktestGoldenSnapshots(unittest.TestCase):
    def test_all_thirteen_strategy_backtests_match_exact_golden_snapshots(self) -> None:
        jdb_bars = generate_jdb_synthetic_weekly_bars()
        tf_bars, tf_iv = generate_synthetic_rut_daily_bars(400)
        spy_bars, vix_bars = _make_deterministic_spy_vix_bars()
        haa_map = generate_synthetic_haa_bars(36)

        actuals = {
            "jdb_linear": get_strategy("jdb").run_backtest(
                jdb_bars, symbol="SYN_JDB", timeframe="W", config=StrategyConfig(use_cake_cherry=False)
            ),
            "jdb_cake_cherry": get_strategy("jdb").run_backtest(
                jdb_bars, symbol="SYN_JDB", timeframe="W", config=StrategyConfig(use_cake_cherry=True)
            ),
            "timeflies": get_strategy("timeflies").run_backtest(
                tf_bars, symbol="SYN_RUT", iv_map=tf_iv, config=TimeFliesConfig(fixed_lots=1, max_vix=28.0)
            ),
            "mean_reversion": get_strategy("mean_reversion").run_backtest(
                spy_bars, symbol="SPY", timeframe="D", config=RSI2IBSConfig()
            ),
            "vix_curl_b1": get_strategy("vix_curl").run_backtest(
                spy_bars, symbol="SPY", vix_bars=vix_bars, variant="b1", config=VixCurlConfig()
            ),
            "vix_curl_b2": get_strategy("vix_curl").run_backtest(
                spy_bars, symbol="SPY", vix_bars=vix_bars, variant="b2", config=VixCurlConfig()
            ),
            "ddo_cps": get_strategy("ddo").run_backtest(
                tf_bars,
                vol_map=tf_iv,
                profile={"strike_step": 5.0},
                config=DDOBacktestConfig(strategy="DDO_CPS", symbol="SYN_RUT"),
            ),
            "ddo_bwbf": get_strategy("ddo").run_backtest(
                tf_bars,
                vol_map=tf_iv,
                profile={"strike_step": 5.0},
                config=DDOBacktestConfig(strategy="DDO_BWBF", symbol="SYN_RUT"),
            ),
            "ddo_1122": get_strategy("ddo").run_backtest(
                tf_bars,
                vol_map=tf_iv,
                profile={"strike_step": 5.0},
                config=DDOBacktestConfig(strategy="DDO_1122", symbol="SYN_RUT", initial_capital=100_000.0),
            ),
            "jade_lizard": get_strategy("jade_lizard").run_backtest(
                tf_bars,
                vol_map=tf_iv,
                profile={"strike_step": 5.0},
                config=JadeLizardConfig(symbol="SYN_RUT", initial_capital=100_000.0, max_bpr_allocation_pct=0.25),
            ),
            "haa_balanced": get_strategy("haa").run_backtest(
                haa_map["SPY"], bars_map=haa_map, config=HAAConfig.from_preset("balanced")
            ),
            "haa_growth": get_strategy("haa").run_backtest(
                haa_map["SPY"], bars_map=haa_map, config=HAAConfig.from_preset("growth")
            ),
            "haa_baa_g12": get_strategy("haa").run_backtest(
                haa_map["SPY"], bars_map=haa_map, config=HAAConfig.from_preset("baa_g12")
            ),
        }

        keys = (
            "strategy_id",
            "trades",
            "win_rate_pct",
            "profit_factor",
            "total_return_pct",
            "cagr_pct",
            "max_drawdown_pct",
            "final_equity",
        )
        for name, expected in GOLDEN_BACKTEST_SNAPSHOTS.items():
            with self.subTest(snapshot=name):
                got = {k: actuals[name][k] for k in keys}
                self.assertEqual(got, expected)


if __name__ == "__main__":
    unittest.main()
