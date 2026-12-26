"""Contract tests for the uniform StrategyAdapter Protocol, registry, and strict TypedDict payload schemas."""

from __future__ import annotations

import dataclasses
import datetime as dt
import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from options_lab.app.db import SignalDB  # noqa: E402
from options_lab.app.journal import (  # noqa: E402
    compute_directional_exposure,
    compute_portfolio_analytics,
)
from options_lab.app.market_feed import LiveQuote  # noqa: E402
from options_lab.app.valuation import (  # noqa: E402
    compute_signal_max_return,
    compute_signal_simulated_pnl,
)
from options_lab.app.watcher import build_dashboard_snapshot  # noqa: E402
from options_lab.core.data import Bar  # noqa: E402
from options_lab.core.types import (  # noqa: E402
    CanonicalBacktestSummaryDict,
    DashboardSnapshotDict,
    DirectionalExposureDict,
    OpenPositionsSummaryDict,
    PortfolioAnalyticsDict,
    SignalMaxReturnDict,
    SignalSimPnlDict,
)
from options_lab.portfolio.positions import add_position, load_positions, summarize_open_positions  # noqa: E402
from options_lab.strategies import (  # noqa: E402
    STRATEGY_REGISTRY,
    StrategyAdapter,
    get_strategy,
    list_strategies,
)


def _synthetic_daily_bars(n: int = 260, start_px: float = 450.0) -> list[Bar]:
    bars: list[Bar] = []
    d = dt.date(2025, 1, 2)
    px = start_px
    for i in range(n):
        while d.weekday() >= 5:
            d += dt.timedelta(days=1)
        drift = 0.0012 if i % 9 != 0 else -0.015
        px = max(50.0, px * (1.0 + drift))
        bars.append(Bar(d, px * 0.996, px * 1.008, px * 0.991, px))
        d += dt.timedelta(days=1)
    return bars


class TestStrategyProtocolAndTypes(unittest.TestCase):
    def test_all_seven_strategies_satisfy_protocol_and_frozen_metadata(self) -> None:
        self.assertEqual(
            set(STRATEGY_REGISTRY.keys()),
            {"jdb", "timeflies", "mean_reversion", "vix_curl", "ddo", "jade_lizard", "haa"},
        )
        for sid, adapter in STRATEGY_REGISTRY.items():
            self.assertIsInstance(adapter, StrategyAdapter)
            self.assertEqual(adapter.meta.id, sid)
            self.assertTrue(dataclasses.is_dataclass(adapter.meta))
            with self.assertRaises(dataclasses.FrozenInstanceError):
                adapter.meta.name = "mutated"  # type: ignore[misc]

        desk_ids = {s.meta.id for s in list_strategies(desk_only=True)}
        self.assertEqual(desk_ids, {"jdb", "timeflies", "mean_reversion"})
        self.assertEqual(get_strategy("JDB").meta.id, "jdb")
        with self.assertRaises(KeyError):
            get_strategy("nonexistent_strategy")

    def test_uniform_backtest_contract_across_all_seven_strategies(self) -> None:
        from options_lab.strategies.haa.backtest import generate_synthetic_haa_bars

        daily = _synthetic_daily_bars(280, start_px=500.0)
        vix_bars = [Bar(b.date, 18.0, 20.0, 17.0, 18.5 + (i % 5)) for i, b in enumerate(daily)]
        iv_map = {b.date: 0.20 for b in daily}
        haa_map = generate_synthetic_haa_bars(36)
        required_keys = CanonicalBacktestSummaryDict.__required_keys__

        calls = [
            ("jdb", daily, {"symbol": "SPY", "timeframe": "W"}),
            ("timeflies", daily, {"symbol": "IWM", "iv_map": iv_map}),
            ("mean_reversion", daily, {"symbol": "SPY", "timeframe": "D"}),
            ("vix_curl", daily, {"symbol": "SPY", "vix_bars": vix_bars}),
            ("ddo", daily, {"symbol": "XSP", "vol_map": iv_map, "profile": {"strike_step": 5.0}}),
            ("jade_lizard", daily, {"symbol": "XSP", "vol_map": iv_map, "profile": {"strike_step": 1.0}}),
            ("haa", haa_map["SPY"], {"bars_map": haa_map}),
        ]
        for sid, bars, kwargs in calls:
            with self.subTest(strategy=sid):
                summary = get_strategy(sid).run_backtest(bars, **kwargs)
                self.assertTrue(required_keys.issubset(summary.keys()))
                self.assertEqual(summary["strategy_id"], sid)
                self.assertIsInstance(summary["trades"], int)
                self.assertTrue(math.isfinite(summary["cagr_pct"]))
                self.assertTrue(math.isfinite(summary["max_drawdown_pct"]))
                self.assertIsInstance(summary["raw"], dict)

        # Uniform advisor contract smoke check across strategies
        jdb_adv = get_strategy("jdb").run_advisor(daily, symbol="SPY")
        self.assertIn("macro_regime", jdb_adv)
        mr_adv = get_strategy("mean_reversion").run_advisor(daily, symbol="SPY")
        self.assertEqual(mr_adv["symbol"], "SPY")
        vc_adv = get_strategy("vix_curl").run_advisor(daily, vix_bars=vix_bars)
        self.assertIn("b1", vc_adv)
        self.assertIn("status", vc_adv["b1"])
        ddo_adv = get_strategy("ddo").run_advisor(daily, vol_map=iv_map, profile={"strike_step": 5.0})
        self.assertIn("proposals", ddo_adv)
        jl_adv = get_strategy("jade_lizard").run_advisor(daily, vol_map=iv_map, profile={"strike_step": 1.0})
        self.assertIn("proposal", jl_adv)
        haa_adv = get_strategy("haa").run_advisor(haa_map["SPY"], bars_map=haa_map)
        self.assertIn("allocations", haa_adv)

    def test_strict_typeddict_payload_contracts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            db = SignalDB(p / "s.db")
            pos_path = p / "positions.json"
            add_position(
                pos_path,
                sleeve="jdb",
                symbol="SPY",
                category="US_Indices",
                instrument="option_spread",
                direction="long",
                qty=1,
                buying_power_usd=500.0,
                risk_usd=500.0,
                entry_price=500.0,
                stop_price=480.0,
                target_price=560.0,
                entry_date="2026-12-01",
            )
            positions = load_positions(pos_path)
            quotes = {"SPY": LiveQuote("SPY", 515.0, 518.0, 510.0, 512.0, 0.59, "REGULAR", "2026-12-25T12:00:00")}

            pos_sum = summarize_open_positions(positions, 3000.0, 1500.0, 1700.0)
            self.assertTrue(OpenPositionsSummaryDict.__required_keys__.issubset(pos_sum.keys()))

            exp = compute_directional_exposure(positions, jdb_capital=17_000.0)
            self.assertTrue(DirectionalExposureDict.__required_keys__.issubset(exp.keys()))

            journal = compute_portfolio_analytics(positions, quotes, initial_capital=20_000.0)
            self.assertTrue(PortfolioAnalyticsDict.__required_keys__.issubset(journal.keys()))

            snap = build_dashboard_snapshot(db, ROOT / "config" / "profiles.json", pos_path)
            self.assertTrue(DashboardSnapshotDict.__required_keys__.issubset(snap.keys()))

            sig = {
                "sleeve": "jdb",
                "symbol": "SPY",
                "direction": "long",
                "trigger_price": 500.0,
                "last_price": 510.0,
                "stop_price": 480.0,
                "target_price": 600.0,
                "payload": {"recommended_instrument": "option_spread", "recommended_risk_usd": 500.0, "recommended_bp_usd": 500.0},
            }
            mr = compute_signal_max_return(sig, default_jdb_1r_usd=500.0, account_usd=20_000.0)
            self.assertTrue(SignalMaxReturnDict.__required_keys__.issubset(mr.keys()))
            sim = compute_signal_simulated_pnl(sig, default_jdb_1r_usd=500.0, max_return=mr)
            self.assertTrue(SignalSimPnlDict.__required_keys__.issubset(sim.keys()))


if __name__ == "__main__":
    unittest.main()
