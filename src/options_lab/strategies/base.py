"""
Uniform Strategy Interface (`typing.Protocol`) and Registry across all 7 Options Lab strategies.

Provides a structural contract (`StrategyAdapter`) with zero inheritance bloat so JDB,
TimeFlies, Connors RSI(2)+IBS, VIX Panic Curl, DataDrivenOptions, Defined-Risk Jade Lizard,
and Hybrid Asset Allocation (HAA/BAA) can be discovered, backtested, and evaluated through
one canonical, statically typed interface.
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal, Protocol, runtime_checkable

from options_lab.core.data import Bar
from options_lab.core.types import CanonicalBacktestSummaryDict, StrategyId, StrategyMetadata


@runtime_checkable
class StrategyAdapter(Protocol):
    """Structural interface satisfied by every registered Options Lab strategy."""

    meta: StrategyMetadata

    def run_backtest(self, bars: list[Bar], **kwargs: Any) -> CanonicalBacktestSummaryDict:
        """Execute a strictly causal historical backtest and return the canonical summary schema."""
        ...

    def run_advisor(self, bars: list[Bar], **kwargs: Any) -> dict[str, Any]:
        """Evaluate the latest market state and return live actionable tickets/report payload."""
        ...


class JDBStrategyAdapter:
    """Adapter bridging JDB Asymmetric Trend & Bubble Reversal (`JDBBacktester` / `run_live_advisor`)."""

    meta: StrategyMetadata = StrategyMetadata(
        id="jdb",
        name="JDB Asymmetric Trend & Bubble Reversal",
        sleeve="jdb",
        cadence="weekly_monthly",
        directionality="directional",
        primary_instruments=("option_spread", "cme_micro_future", "cme_emini_future", "jdb_original", "linear_shares"),
        desk_integrated=True,
        description="Weekly/Monthly C1 MA breakouts, C2 50% Fib bubble shorts, and C3 Bollinger pullbacks with >=5R targets.",
    )

    def run_backtest(self, bars: list[Bar], **kwargs: Any) -> CanonicalBacktestSummaryDict:
        from options_lab.strategies.jdb.backtest import JDBBacktester, StrategyConfig

        cfg: StrategyConfig = kwargs.get("config") or StrategyConfig()
        raw_tf = str(kwargs.get("timeframe", "W")).upper()
        timeframe: Literal["D", "W", "M", "Q"]
        if raw_tf == "D":
            timeframe = "D"
        elif raw_tf == "M":
            timeframe = "M"
        elif raw_tf == "Q":
            timeframe = "Q"
        else:
            timeframe = "W"
        symbol: str = str(kwargs.get("symbol", "UNKNOWN"))
        raw = JDBBacktester(bars, timeframe=timeframe, cfg=cfg, ticker=symbol).run()
        return {
            "strategy_id": "jdb",
            "symbol": symbol,
            "trades": int(raw.get("trades_executed", 0)),
            "win_rate_pct": float(raw.get("win_rate_pct", 0.0)),
            "profit_factor": raw.get("profit_factor"),
            "total_return_pct": float(raw.get("total_return_pct", 0.0)),
            "cagr_pct": float(raw.get("cagr_pct", 0.0)),
            "max_drawdown_pct": float(raw.get("max_drawdown_pct", 0.0)),
            "initial_capital": float(raw.get("initial_capital", cfg.initial_capital)),
            "final_equity": float(raw.get("final_equity", cfg.initial_capital)),
            "raw": raw,
        }

    def run_advisor(self, bars: list[Bar], **kwargs: Any) -> dict[str, Any]:
        from options_lab.strategies.jdb.advisor import AdvisorConfig, run_advisor

        symbol: str = str(kwargs.get("symbol", "SPY"))
        category: str = str(kwargs.get("category", "US_Indices"))
        weekly_map: dict[str, list[Bar]] = kwargs.get("weekly_map") or {symbol: bars}
        monthly_map: dict[str, list[Bar]] = kwargs.get("monthly_map") or {}
        cat_map: dict[str, str] = kwargs.get("category_map") or {sym: category for sym in weekly_map}
        acfg: AdvisorConfig = kwargs.get("advisor_config") or AdvisorConfig()
        include_bt: bool = bool(kwargs.get("include_backtest", False))
        return run_advisor(weekly_map, monthly_map, cat_map, acfg, include_backtest=include_bt)


class TimeFliesStrategyAdapter:
    """Adapter bridging Simon Black TimeFlies 5-Leg Weekly Income (`TimeFliesBacktester` / `run_timeflies_advisor`)."""

    meta: StrategyMetadata = StrategyMetadata(
        id="timeflies",
        name="TimeFlies Weekly 5-Leg Income",
        sleeve="timeflies",
        cadence="weekly_thursday",
        directionality="neutral_income",
        primary_instruments=("option_5leg",),
        desk_integrated=True,
        description="Thursday 8-DTE Put Diagonal + Call BWB harvesting positive VRP with +10% BP target and 2-DTE exit.",
    )

    def run_backtest(self, bars: list[Bar], **kwargs: Any) -> CanonicalBacktestSummaryDict:
        from options_lab.strategies.timeflies.backtest import TimeFliesBacktester, TimeFliesConfig

        cfg: TimeFliesConfig = kwargs.get("config") or TimeFliesConfig()
        iv_map: dict[dt.date, float] = kwargs.get("iv_map") or {}
        symbol: str = str(kwargs.get("symbol", "IWM"))
        raw = TimeFliesBacktester(bars, iv_map, cfg, symbol).run()
        return {
            "strategy_id": "timeflies",
            "symbol": symbol,
            "trades": int(raw.get("trades", 0)),
            "win_rate_pct": float(raw.get("win_rate_pct", 0.0)),
            "profit_factor": raw.get("profit_factor"),
            "total_return_pct": float(raw.get("total_return_pct", 0.0)),
            "cagr_pct": float(raw.get("cagr_pct", 0.0)),
            "max_drawdown_pct": float(raw.get("max_drawdown_pct", 0.0)),
            "initial_capital": float(raw.get("initial_capital", cfg.initial_capital)),
            "final_equity": float(raw.get("final_equity", cfg.initial_capital)),
            "raw": raw,
        }

    def run_advisor(self, bars: list[Bar], **kwargs: Any) -> dict[str, Any]:
        from options_lab.strategies.timeflies.advisor import (
            SYMBOL_PROFILES,
            TimeFliesAdvisorConfig,
            run_timeflies_advisor,
        )

        symbol: str = str(kwargs.get("symbol", "IWM"))
        iv_map: dict[dt.date, float] = kwargs.get("iv_map") or {}
        profile = kwargs.get("profile") or SYMBOL_PROFILES.get(symbol, SYMBOL_PROFILES["IWM"])
        data_map = kwargs.get("data_map") or {symbol: (bars, iv_map, profile)}
        acfg: TimeFliesAdvisorConfig = kwargs.get("advisor_config") or TimeFliesAdvisorConfig()
        include_bt: bool = bool(kwargs.get("include_backtest", False))
        return run_timeflies_advisor(data_map, acfg, include_backtest=include_bt)


class MeanReversionStrategyAdapter:
    """Adapter bridging Connors RSI(2)+IBS Mean-Reversion (`run_rsi2_ibs_backtest` / `evaluate_ticker_snapshot`)."""

    meta: StrategyMetadata = StrategyMetadata(
        id="mean_reversion",
        name="Connors RSI(2)+IBS Mean Reversion",
        sleeve="mean_reversion",
        cadence="daily_eod",
        directionality="long_mean_reversion",
        primary_instruments=("cme_micro_future", "option_spread"),
        desk_integrated=True,
        description="Bull-trend sharp pullback washouts (RSI(2)<10 & IBS<0.25 above SMA200) on 1-leg CME Micro Futures.",
    )

    def run_backtest(self, bars: list[Bar], **kwargs: Any) -> CanonicalBacktestSummaryDict:
        from options_lab.strategies.mean_reversion.backtest import RSI2IBSConfig, run_rsi2_ibs_backtest

        cfg: RSI2IBSConfig = kwargs.get("config") or RSI2IBSConfig()
        symbol: str = str(kwargs.get("symbol", "SPY"))
        timeframe: str = str(kwargs.get("timeframe", "D"))
        raw = run_rsi2_ibs_backtest(symbol, bars, cfg, timeframe=timeframe)
        tot_ret = float(raw.get("total_return_pct", 0.0))
        final_eq = round(cfg.account_size * (1.0 + tot_ret / 100.0), 2)
        return {
            "strategy_id": "mean_reversion",
            "symbol": symbol,
            "trades": int(raw.get("trades", 0)),
            "win_rate_pct": float(raw.get("win_rate_pct", 0.0)),
            "profit_factor": raw.get("profit_factor"),
            "total_return_pct": tot_ret,
            "cagr_pct": float(raw.get("cagr_pct", 0.0)),
            "max_drawdown_pct": float(raw.get("max_dd_pct", 0.0)),
            "initial_capital": float(cfg.account_size),
            "final_equity": final_eq,
            "raw": raw,
        }

    def run_advisor(self, bars: list[Bar], **kwargs: Any) -> dict[str, Any]:
        from options_lab.strategies.mean_reversion.advisor import evaluate_ticker_snapshot
        from options_lab.strategies.mean_reversion.backtest import RSI2IBSConfig

        cfg: RSI2IBSConfig = kwargs.get("config") or RSI2IBSConfig()
        symbol: str = str(kwargs.get("symbol", "SPY"))
        timeframe: str = str(kwargs.get("timeframe", "D"))
        return evaluate_ticker_snapshot(symbol, bars, cfg, timeframe=timeframe)


class VixCurlStrategyAdapter:
    """Adapter bridging VIX Panic Curl B1/B2 (`run_vix_curl_b1_backtest` / `evaluate_vix_curl_snapshot`)."""

    meta: StrategyMetadata = StrategyMetadata(
        id="vix_curl",
        name="VIX Panic Spike Curl",
        sleeve="vix_curl",
        cadence="daily_event",
        directionality="vol_harvest",
        primary_instruments=("option_spread", "cme_micro_future"),
        desk_integrated=False,
        description="Post-panic volatility crush (VIX>=25 curl down >=5% off 5d peak) via 30-DTE XSP Bull Put Spread or MES.",
    )

    def run_backtest(self, bars: list[Bar], **kwargs: Any) -> CanonicalBacktestSummaryDict:
        from options_lab.strategies.vix_curl.backtest import (
            VixCurlConfig,
            run_vix_curl_b1_backtest,
            run_vix_curl_b2_backtest,
        )

        cfg: VixCurlConfig = kwargs.get("config") or VixCurlConfig()
        vix_bars: list[Bar] = kwargs.get("vix_bars") or []
        variant: str = str(kwargs.get("variant", "b1")).lower()
        symbol: str = str(kwargs.get("symbol", "SPY"))
        raw = (
            run_vix_curl_b2_backtest(bars, vix_bars, cfg)
            if variant == "b2"
            else run_vix_curl_b1_backtest(bars, vix_bars, cfg)
        )
        raw_fe = raw.get("final_equity_usd")
        if raw_fe is None:
            raw_fe = raw.get("final_equity")
        final_eq = (
            float(raw_fe)
            if raw_fe is not None
            else round(cfg.account_size * (1.0 + float(raw.get("total_return_pct", 0.0)) / 100.0), 2)
        )
        return {
            "strategy_id": "vix_curl",
            "symbol": symbol,
            "trades": int(raw.get("trades", 0)),
            "win_rate_pct": float(raw.get("win_rate_pct", 0.0)),
            "profit_factor": raw.get("profit_factor"),
            "total_return_pct": float(raw.get("total_return_pct", 0.0)),
            "cagr_pct": float(raw.get("cagr_pct", 0.0)),
            "max_drawdown_pct": float(raw.get("max_dd_pct", 0.0)),
            "initial_capital": float(cfg.account_size),
            "final_equity": final_eq,
            "raw": raw,
        }

    def run_advisor(self, bars: list[Bar], **kwargs: Any) -> dict[str, Any]:
        from options_lab.strategies.vix_curl.advisor import evaluate_vix_curl_snapshot
        from options_lab.strategies.vix_curl.backtest import VixCurlConfig

        cfg: VixCurlConfig = kwargs.get("config") or VixCurlConfig()
        vix_bars: list[Bar] = kwargs.get("vix_bars") or []
        return evaluate_vix_curl_snapshot(bars, vix_bars, cfg)


class DDOStrategyAdapter:
    """Adapter bridging DataDrivenOptions (`run_ddo_backtest` / `run_ddo_weekly_advisor`)."""

    meta: StrategyMetadata = StrategyMetadata(
        id="ddo",
        name="DataDrivenOptions Weekly Income (CPS / BWBF / 1-1-2-2)",
        sleeve="ddo",
        cadence="weekly_friday",
        directionality="vol_harvest",
        primary_instruments=("option_spread",),
        desk_integrated=False,
        description="Staggered 42-DTE Credit Put Spreads, 21-DTE Broken-Wing Butterflies, and 45-DTE 1-1-2-2 Put Ratios.",
    )

    def run_backtest(self, bars: list[Bar], **kwargs: Any) -> CanonicalBacktestSummaryDict:
        from options_lab.strategies.ddo.backtest import DDOBacktestConfig, run_ddo_backtest

        cfg: DDOBacktestConfig = kwargs.get("config") or DDOBacktestConfig()
        vol_map: dict[dt.date, float] = kwargs.get("vol_map") or {}
        profile: dict[str, Any] = kwargs.get("profile") or {"strike_step": 5.0}
        raw = run_ddo_backtest(bars, vol_map, profile, cfg)
        return {
            "strategy_id": "ddo",
            "symbol": str(raw.get("symbol", cfg.symbol)),
            "trades": int(raw.get("trades", 0)),
            "win_rate_pct": float(raw.get("win_rate_pct", 0.0)),
            "profit_factor": raw.get("profit_factor"),
            "total_return_pct": float(raw.get("total_return_pct", 0.0)),
            "cagr_pct": float(raw.get("cagr_pct", 0.0)),
            "max_drawdown_pct": float(raw.get("max_dd_pct", 0.0)),
            "initial_capital": float(cfg.initial_capital),
            "final_equity": float(raw.get("final_equity_usd", cfg.initial_capital)),
            "raw": raw,
        }

    def run_advisor(self, bars: list[Bar], **kwargs: Any) -> dict[str, Any]:
        from options_lab.strategies.ddo.advisor import DDOAdvisorConfig, run_ddo_weekly_advisor

        acfg: DDOAdvisorConfig = kwargs.get("advisor_config") or DDOAdvisorConfig()
        vol_map: dict[dt.date, float] = kwargs.get("vol_map") or {}
        profile: dict[str, Any] = kwargs.get("profile") or {"strike_step": 5.0}
        include_bt: bool = bool(kwargs.get("include_backtest", False))
        return run_ddo_weekly_advisor(bars, vol_map, profile, acfg, include_backtest=include_bt)


class JadeLizardStrategyAdapter:
    """Adapter bridging Defined-Risk Jade Lizard (`run_jade_lizard_backtest` / `run_jade_lizard_advisor`)."""

    meta: StrategyMetadata = StrategyMetadata(
        id="jade_lizard",
        name="Defined-Risk Jade Lizard (Zero-Upside-Risk)",
        sleeve="jade_lizard",
        cadence="weekly_friday",
        directionality="vol_harvest",
        primary_instruments=("option_spread",),
        desk_integrated=False,
        description=(
            "42-DTE Short Put Spread + Short Call Spread where Net Credit >= Call Width "
            "eliminates upside risk (XSP/SPX, standalone CLI)."
        ),
    )

    def run_backtest(self, bars: list[Bar], **kwargs: Any) -> CanonicalBacktestSummaryDict:
        from options_lab.strategies.jade_lizard.backtest import JadeLizardConfig, run_jade_lizard_backtest

        cfg: JadeLizardConfig = kwargs.get("config") or JadeLizardConfig()
        vol_map: dict[dt.date, float] = kwargs.get("vol_map") or {}
        default_step = 1.0 if cfg.symbol.upper() == "XSP" else 5.0
        profile: dict[str, Any] = kwargs.get("profile") or {"strike_step": default_step}
        raw = run_jade_lizard_backtest(bars, vol_map, profile, cfg)
        return {
            "strategy_id": "jade_lizard",
            "symbol": str(raw.get("symbol", cfg.symbol)),
            "trades": int(raw.get("trades", 0)),
            "win_rate_pct": float(raw.get("win_rate_pct", 0.0)),
            "profit_factor": raw.get("profit_factor"),
            "total_return_pct": float(raw.get("total_return_pct", 0.0)),
            "cagr_pct": float(raw.get("cagr_pct", 0.0)),
            "max_drawdown_pct": float(raw.get("max_dd_pct", 0.0)),
            "initial_capital": float(cfg.initial_capital),
            "final_equity": float(raw.get("final_equity_usd", cfg.initial_capital)),
            "raw": raw,
        }

    def run_advisor(self, bars: list[Bar], **kwargs: Any) -> dict[str, Any]:
        from options_lab.strategies.jade_lizard.advisor import JadeLizardAdvisorConfig, run_jade_lizard_advisor

        acfg: JadeLizardAdvisorConfig = kwargs.get("advisor_config") or JadeLizardAdvisorConfig()
        vol_map: dict[dt.date, float] = kwargs.get("vol_map") or {}
        default_step = 1.0 if acfg.symbol.upper() == "XSP" else 5.0
        profile: dict[str, Any] = kwargs.get("profile") or {"strike_step": default_step}
        include_bt: bool = bool(kwargs.get("include_backtest", False))
        return run_jade_lizard_advisor(bars, vol_map, profile, acfg, include_backtest=include_bt)


class HAAStrategyAdapter:
    """Adapter bridging Hybrid Asset Allocation (`run_haa_backtest` / `run_haa_advisor`)."""

    meta: StrategyMetadata = StrategyMetadata(
        id="haa",
        name="Hybrid Asset Allocation (HAA / BAA-G12)",
        sleeve="haa",
        cadence="monthly_eom",
        directionality="tactical_allocation",
        primary_instruments=("ucits_etf", "us_etf"),
        desk_integrated=False,
        description=(
            "Monthly TIP-canary Tactical Asset Allocation (EU UCITS base-collateral engine "
            "with ultra-low drawdown and recurring deposit rebalance sizing; standalone CLI)."
        ),
    )

    def run_backtest(self, bars: list[Bar], **kwargs: Any) -> CanonicalBacktestSummaryDict:
        from options_lab.strategies.haa.backtest import HAAConfig, run_haa_backtest

        cfg: HAAConfig = kwargs.get("config") or HAAConfig()
        bars_map: dict[str, list[Bar]] = kwargs.get("bars_map") or {s: bars for s in cfg.required_symbols}
        raw = run_haa_backtest(bars_map, cfg)
        return {
            "strategy_id": "haa",
            "symbol": f"HAA_{cfg.preset.upper()}",
            "trades": int(raw.get("rebalances", 0)),
            "win_rate_pct": float(raw.get("win_rate_pct", 0.0)),
            "profit_factor": raw.get("profit_factor"),
            "total_return_pct": float(raw.get("total_return_pct", 0.0)),
            "cagr_pct": float(raw.get("cagr_pct", 0.0)),
            "max_drawdown_pct": float(raw.get("max_dd_pct", 0.0)),
            "initial_capital": float(cfg.initial_capital),
            "final_equity": float(raw.get("final_equity_usd", cfg.initial_capital)),
            "raw": raw,
        }

    def run_advisor(self, bars: list[Bar], **kwargs: Any) -> dict[str, Any]:
        from options_lab.strategies.haa.advisor import HAAAdvisorConfig, run_haa_advisor
        from options_lab.strategies.haa.backtest import get_haa_preset

        acfg: HAAAdvisorConfig = kwargs.get("advisor_config") or HAAAdvisorConfig()
        preset_obj = get_haa_preset(acfg.preset)
        bars_map: dict[str, list[Bar]] = kwargs.get("bars_map") or {s: bars for s in preset_obj.required_symbols}
        include_bt: bool = bool(kwargs.get("include_backtest", False))
        return run_haa_advisor(bars_map, acfg, include_backtest=include_bt)


STRATEGY_REGISTRY: dict[StrategyId, StrategyAdapter] = {
    "jdb": JDBStrategyAdapter(),
    "timeflies": TimeFliesStrategyAdapter(),
    "mean_reversion": MeanReversionStrategyAdapter(),
    "vix_curl": VixCurlStrategyAdapter(),
    "ddo": DDOStrategyAdapter(),
    "jade_lizard": JadeLizardStrategyAdapter(),
    "haa": HAAStrategyAdapter(),
}


def get_strategy(strategy_id: str) -> StrategyAdapter:
    """Look up a registered strategy adapter by canonical id (case-insensitive)."""
    key = strategy_id.strip().lower()
    for sid, adapter in STRATEGY_REGISTRY.items():
        if sid == key:
            return adapter
    valid = ", ".join(sorted(STRATEGY_REGISTRY))
    raise KeyError(f"Unknown strategy '{strategy_id}'. Valid strategies: {valid}")


def list_strategies(*, desk_only: bool = False) -> list[StrategyAdapter]:
    """Return all registered strategies (optionally filtered to those integrated into the live desk)."""
    items = list(STRATEGY_REGISTRY.values())
    return [s for s in items if s.meta.desk_integrated] if desk_only else items
