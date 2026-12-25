"""Canonical quantitative backtest performance & risk metrics reused across all strategies."""

from __future__ import annotations

import datetime as dt
import math
import statistics

from options_lab.core.types import TradeStatsSummaryDict


def compute_max_drawdown_pct(equity_values: list[float]) -> float:
    """Compute peak-to-trough maximum drawdown percentage from a sequence of MTM equity values."""
    if not equity_values:
        return 0.0
    peak = equity_values[0]
    mdd = 0.0
    for eq in equity_values:
        if eq > peak:
            peak = eq
        if peak > 0:
            dd = ((peak - eq) / peak) * 100.0
            if dd > mdd:
                mdd = dd
    return round(mdd, 2)


def compute_profit_factor(pnls: list[float], *, cap_when_no_losses: float | None = 99.9) -> float | None:
    """
    Compute profit factor (gross wins / abs(gross losses)) using strict loss definition (pnl < 0).
    Returns `None` or `cap_when_no_losses` when gross wins > 0 and there are zero losing trades,
    avoiding invalid RFC 8259 JSON `Infinity`.
    """
    gross_w = sum(p for p in pnls if p > 0)
    gross_l = abs(sum(p for p in pnls if p < 0))
    if gross_l > 0:
        return round(gross_w / gross_l, 2)
    if gross_w > 0:
        return cap_when_no_losses
    return 0.0


def compute_equity_sharpe(equity_values: list[float], periods_per_year: float = 252.0) -> float:
    """Compute annualized Sharpe ratio from periodic MTM equity curve returns."""
    if len(equity_values) < 10:
        return 0.0
    rets: list[float] = []
    for i in range(1, len(equity_values)):
        prev = equity_values[i - 1]
        if prev > 0:
            rets.append((equity_values[i] - prev) / prev)
    if len(rets) < 5:
        return 0.0
    sd = statistics.stdev(rets)
    if sd <= 1e-12:
        return 0.0
    return round((statistics.mean(rets) / sd) * math.sqrt(periods_per_year), 2)


def summarize_trade_stats(
    pnls: list[float],
    start_equity: float,
    end_equity: float,
    max_dd_pct: float,
    start_date: dt.date,
    end_date: dt.date,
) -> TradeStatsSummaryDict:
    """Compute standardized win rate, breakeven count, profit factor, total return, and CAGR."""
    n = len(pnls)
    wins = sum(1 for p in pnls if p > 0)
    losses = sum(1 for p in pnls if p < 0)
    breakevens = n - wins - losses
    years = max(0.5, (end_date - start_date).days / 365.25)
    cagr = (
        round((((max(end_equity, 1.0) / start_equity) ** (1.0 / years)) - 1.0) * 100.0, 2)
        if start_equity > 0 and end_equity > 0
        else -100.0
    )
    tot_ret = round(((end_equity / start_equity) - 1.0) * 100.0, 2) if start_equity > 0 else 0.0
    return {
        "trades": n,
        "wins": wins,
        "losses": losses,
        "breakevens": breakevens,
        "win_rate_pct": round((wins / n) * 100.0, 1) if n else 0.0,
        "profit_factor": compute_profit_factor(pnls),
        "total_return_pct": tot_ret,
        "cagr_pct": cagr,
        "max_drawdown_pct": round(max_dd_pct, 2),
    }
