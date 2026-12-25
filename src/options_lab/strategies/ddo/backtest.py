"""
Quantitative 12-Year Backtester for the Top 3 Data Driven Options (datadrivenoptions.com) Strategies:
  1. DDO_CPS  : 42-DTE 20/13 Delta Credit Put Spread (Bull Put Spread)
  2. DDO_BWBF : 21-DTE Broken Wing Put Butterfly (+1 ~30D / -2 ~20D / +1 broken lower wing)
  3. DDO_1122 : 45-DTE Defined-Risk 1-1-2-2 Put Ratio (+1/-1 debit trap + -2/+2 hedged credit spread)

Zero third-party dependencies — reuses Options Lab's Black-Scholes Greeks, skewed vol surface,
and cached Yahoo Finance daily OHLC + VIX/RVX series.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import math
import statistics
from typing import Any, Literal

from options_lab.core.data import Bar
from options_lab.core.indicators import compute_realized_vol
from options_lab.core.pricing import bs_price_and_greeks, round_to_step
from options_lab.strategies.timeflies.backtest import (
    OptionContractLeg,
    TimeFliesConfig,
    _value_legs,
    surface_iv,
)

StrategyId = Literal["DDO_CPS", "DDO_BWBF", "DDO_1122"]


@dataclasses.dataclass
class DDOBacktestConfig:
    strategy: StrategyId = "DDO_CPS"
    symbol: str = "^GSPC"
    initial_capital: float = 20_000.0
    max_bpr_allocation_pct: float = 0.25        # Max % of account allocated per concurrent trade sleeve
    max_concurrent_trades: int = 3              # Staggered weekly tranches
    max_iv_cap: float = 0.30                    # Stand down if ATM IV > cap
    require_positive_vrp: bool = True           # Hard guard: IV - 20d RVol >= 0
    require_above_ma200: bool = False           # Optional macro bull-trend filter (Close > SMA200)
    risk_free_rate: float = 0.045
    commission_per_contract: float = 1.15       # Realistic IBKR index/ETF option fee
    slip_per_leg_usd: float = 1.50              # Conservative half-spread slippage per leg per side
    years: int = 12


def _compute_net_greeks(
    legs: list[OptionContractLeg],
    as_of: dt.date,
    spot: float,
    atm_iv: float,
    surf_cfg: TimeFliesConfig,
) -> dict[str, float]:
    """Compute true net position Greeks (delta, gamma, theta/day, vega/1% IV) in USD per lot."""
    net_d = net_g = net_t = net_v = 0.0
    for leg in legs:
        rem_days = max(1, (leg.expiry_date - as_of).days)
        t_yr = rem_days / 365.0
        iv = surface_iv(spot=spot, strike=leg.strike, t_years=t_yr, atm_iv_30d=atm_iv, cfg=surf_cfg)
        _, d, g, th, vg = bs_price_and_greeks(spot, leg.strike, t_yr, surf_cfg.risk_free_rate, iv, leg.option_type)
        mult = leg.qty * 100.0
        net_d += d * mult
        net_g += g * mult
        net_t += th * mult
        net_v += vg * mult
    return {
        "delta": round(net_d, 2),
        "gamma": round(net_g, 4),
        "theta_per_day_usd": round(net_t, 2),
        "vega_per_1pct_iv_usd": round(net_v, 2),
    }


def strike_for_put_delta(
    spot: float,
    t_years: float,
    rate: float,
    atm_iv: float,
    target_abs_delta: float,
    step: float,
    cfg_surface: TimeFliesConfig,
) -> float:
    """Solve for the exchange-rounded Put strike whose skewed-surface |delta| best matches target_abs_delta."""
    # Search grid from 0.65*spot to 1.02*spot in strike steps
    lo_k = max(step, round_to_step(spot * 0.65, step))
    hi_k = round_to_step(spot * 1.02, step)
    best_k = round_to_step(spot * 0.95, step)
    best_err = 999.0
    k = lo_k
    while k <= hi_k + 1e-9:
        iv = surface_iv(spot=spot, strike=k, t_years=t_years, atm_iv_30d=atm_iv, cfg=cfg_surface)
        _, delta, _, _, _ = bs_price_and_greeks(spot, k, t_years, rate, iv, "put")
        err = abs(abs(delta) - target_abs_delta)
        if err < best_err:
            best_err = err
            best_k = k
        k = round(k + step, 4)
    return round_to_step(best_k, step)


def build_ddo_structure(
    strategy: StrategyId,
    as_of: dt.date,
    spot: float,
    atm_iv: float,
    step: float,
    rate: float = 0.045,
) -> dict[str, Any]:
    """
    Construct the exact option legs, structural BPR per lot, initial net credit/debit,
    and management thresholds for one of the Top 3 DataDrivenOptions strategies.
    """
    surf_cfg = TimeFliesConfig(risk_free_rate=rate)

    if strategy == "DDO_CPS":
        dte = 42
        exit_dte = 21
        exp = as_of + dt.timedelta(days=dte)
        t_y = dte / 365.0
        k_short = strike_for_put_delta(spot, t_y, rate, atm_iv, 0.20, step, surf_cfg)
        k_long = strike_for_put_delta(spot, t_y, rate, atm_iv, 0.13, step, surf_cfg)
        if k_long >= k_short:
            k_long = round_to_step(k_short - step, step)
        width = round(k_short - k_long, 4)
        legs = [
            OptionContractLeg("ShortPut20D", "put", k_short, exp, -1, 0.0),
            OptionContractLeg("LongPut13D", "put", k_long, exp, +1, 0.0),
        ]
        val_usd, leg_prices = _value_legs(legs, as_of, spot, atm_iv, surf_cfg)
        greeks = _compute_net_greeks(legs, as_of, spot, atm_iv, surf_cfg)
        net_credit = max(0.0, -val_usd)
        bpr = max(100.0, width * 100.0 - net_credit)
        tp_usd = round(net_credit * 0.50, 2)
        sl_usd = -round(net_credit * 2.00, 2)
        label = f"SELL {k_short:g}P / BUY {k_long:g}P ({exp.isoformat()})"
        return {
            "strategy": strategy,
            "name": "42-DTE 20/13Δ Credit Put Spread",
            "dte": dte,
            "exit_dte": exit_dte,
            "expiry": exp,
            "legs": legs,
            "leg_prices": [round(p, 2) for p in leg_prices],
            "leg_contracts_per_lot": 2,
            "entry_value_usd": round(val_usd, 2),
            "net_credit_usd": round(net_credit, 2),
            "bpr_per_lot_usd": round(bpr, 2),
            "tp_per_lot_usd": tp_usd,
            "sl_per_lot_usd": sl_usd,
            "greeks": greeks,
            "label": label,
            "strikes": {"short_put": k_short, "long_put": k_long, "width": width},
        }

    if strategy == "DDO_BWBF":
        dte = 21
        exit_dte = 7
        exp = as_of + dt.timedelta(days=dte)
        t_y = dte / 365.0
        k_upper = strike_for_put_delta(spot, t_y, rate, atm_iv, 0.30, step, surf_cfg)
        k_body = strike_for_put_delta(spot, t_y, rate, atm_iv, 0.20, step, surf_cfg)
        if k_body >= k_upper:
            k_body = round_to_step(k_upper - step, step)
        w_in = round(k_upper - k_body, 4)
        w_out = round(2.0 * w_in, 4)  # Classic 2:1 broken lower wing
        k_lower = round_to_step(k_body - w_out, step)
        w_out = round(k_body - k_lower, 4)
        legs = [
            OptionContractLeg("UpperPut30D", "put", k_upper, exp, +1, 0.0),
            OptionContractLeg("BodyPut20D", "put", k_body, exp, -2, 0.0),
            OptionContractLeg("LowerPutBroken", "put", k_lower, exp, +1, 0.0),
        ]
        val_usd, leg_prices = _value_legs(legs, as_of, spot, atm_iv, surf_cfg)
        greeks = _compute_net_greeks(legs, as_of, spot, atm_iv, surf_cfg)
        net_credit = -val_usd  # Positive = credit, negative = debit
        broken_excess = max(0.0, w_out - w_in)
        bpr = max(100.0, broken_excess * 100.0 - net_credit)
        tp_usd = round(bpr * 0.10, 2)
        sl_usd = -round(bpr * 0.20, 2)
        label = f"+1 {k_upper:g}P / -2 {k_body:g}P / +1 {k_lower:g}P ({exp.isoformat()})"
        return {
            "strategy": strategy,
            "name": "21-DTE Broken Wing Put Butterfly",
            "dte": dte,
            "exit_dte": exit_dte,
            "expiry": exp,
            "legs": legs,
            "leg_prices": [round(p, 2) for p in leg_prices],
            "leg_contracts_per_lot": 4,
            "entry_value_usd": round(val_usd, 2),
            "net_credit_usd": round(net_credit, 2),
            "bpr_per_lot_usd": round(bpr, 2),
            "tp_per_lot_usd": tp_usd,
            "sl_per_lot_usd": sl_usd,
            "greeks": greeks,
            "label": label,
            "strikes": {"upper_put": k_upper, "body_put": k_body, "lower_put": k_lower, "w_in": w_in, "w_out": w_out},
        }

    # DDO_1122: 45-DTE Defined-Risk 1-1-2-2 Put Ratio (+1 ~30D / -1 ~25D debit trap + -2 ~15D / +2 ~5D hedged credit)
    dte = 45
    exit_dte = 14
    exp = as_of + dt.timedelta(days=dte)
    t_y = dte / 365.0
    k_long1 = strike_for_put_delta(spot, t_y, rate, atm_iv, 0.30, step, surf_cfg)
    k_short1 = strike_for_put_delta(spot, t_y, rate, atm_iv, 0.25, step, surf_cfg)
    if k_short1 >= k_long1:
        k_short1 = round_to_step(k_long1 - step, step)
    k_short2 = strike_for_put_delta(spot, t_y, rate, atm_iv, 0.15, step, surf_cfg)
    if k_short2 >= k_short1:
        k_short2 = round_to_step(k_short1 - step, step)
    k_long2 = strike_for_put_delta(spot, t_y, rate, atm_iv, 0.05, step, surf_cfg)
    if k_long2 >= k_short2:
        k_long2 = round_to_step(k_short2 - 2.0 * step, step)

    w_trap = round(k_long1 - k_short1, 4)
    w_hedge = round(k_short2 - k_long2, 4)
    legs = [
        OptionContractLeg("TrapLong30D", "put", k_long1, exp, +1, 0.0),
        OptionContractLeg("TrapShort25D", "put", k_short1, exp, -1, 0.0),
        OptionContractLeg("HedgeShort15D", "put", k_short2, exp, -2, 0.0),
        OptionContractLeg("HedgeLong5D", "put", k_long2, exp, +2, 0.0),
    ]
    val_usd, leg_prices = _value_legs(legs, as_of, spot, atm_iv, surf_cfg)
    greeks = _compute_net_greeks(legs, as_of, spot, atm_iv, surf_cfg)
    net_credit = -val_usd
    # Worst-case crash below k_long2: trap pays +w_trap*100, 2x hedge spread loses -2*w_hedge*100
    bpr = max(100.0, (2.0 * w_hedge - w_trap) * 100.0 - net_credit)
    tp_usd = round(bpr * 0.10, 2)
    sl_usd = -round(bpr * 0.20, 2)
    label = f"+1 {k_long1:g}P / -1 {k_short1:g}P / -2 {k_short2:g}P / +2 {k_long2:g}P ({exp.isoformat()})"
    return {
        "strategy": strategy,
        "name": "45-DTE Defined-Risk 1-1-2-2 Put Ratio",
        "dte": dte,
        "exit_dte": exit_dte,
        "expiry": exp,
        "legs": legs,
        "leg_prices": [round(p, 2) for p in leg_prices],
        "leg_contracts_per_lot": 6,
        "entry_value_usd": round(val_usd, 2),
        "net_credit_usd": round(net_credit, 2),
        "bpr_per_lot_usd": round(bpr, 2),
        "tp_per_lot_usd": tp_usd,
        "sl_per_lot_usd": sl_usd,
        "greeks": greeks,
        "label": label,
        "strikes": {
            "trap_long": k_long1, "trap_short": k_short1,
            "hedge_short2": k_short2, "hedge_long2": k_long2,
            "w_trap": w_trap, "w_hedge": w_hedge,
        },
    }


def _empty_ddo_summary(bars: list[Bar], cfg: DDOBacktestConfig) -> dict[str, Any]:
    return {
        "strategy": cfg.strategy,
        "symbol": cfg.symbol,
        "period": f"{bars[0].date.isoformat()} -> {bars[-1].date.isoformat()} (0.0y)" if bars else "n/a",
        "filters": {
            "max_iv_cap_pct": round(cfg.max_iv_cap * 100.0, 1),
            "require_positive_vrp": cfg.require_positive_vrp,
            "require_above_ma200": cfg.require_above_ma200,
        },
        "trades": 0,
        "win_rate_pct": 0.0,
        "profit_factor": 0.0,
        "total_return_pct": 0.0,
        "cagr_pct": 0.0,
        "max_dd_pct": 0.0,
        "sharpe": 0.0,
        "avg_hold_days": 0.0,
        "avg_pnl_usd": 0.0,
        "final_equity_usd": round(cfg.initial_capital, 2),
        "total_costs_usd": 0.0,
        "exit_breakdown": {},
        "skipped": {"iv_cap": 0, "neg_vrp": 0, "below_ma200": 0, "bpr_too_large": 0},
    }


def _manage_open_ddo_trades(
    open_trades: list[dict[str, Any]],
    bar: Bar,
    iv: float,
    surf_cfg: TimeFliesConfig,
    closed_trades: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], float, float, float]:
    """Mark and manage all open DDO tranches on `bar`; return (still_open, realized_delta, costs_delta, unrealized)."""
    still_open: list[dict[str, Any]] = []
    realized_delta = 0.0
    costs_delta = 0.0
    unrealized_day = 0.0
    for tr in open_trades:
        rem_dte = (tr["expiry"] - bar.date).days
        cur_val, _ = _value_legs(tr["legs"], bar.date, bar.close, iv, surf_cfg)
        gross_pnl_lot = cur_val - tr["entry_value_usd"]
        net_pnl = gross_pnl_lot * tr["lots"] - tr["rt_cost_usd"]

        exit_reason: str | None = None
        if gross_pnl_lot >= tr["tp_per_lot_usd"]:
            exit_reason = "TP"
        elif gross_pnl_lot <= tr["sl_per_lot_usd"]:
            exit_reason = "SL"
        elif rem_dte <= tr["exit_dte"]:
            exit_reason = f"TIME_{tr['exit_dte']}DTE"

        if exit_reason is not None:
            realized_delta += net_pnl
            costs_delta += tr["rt_cost_usd"]
            bpr_tot = tr["bpr_per_lot_usd"] * tr["lots"]
            closed_trades.append(
                {
                    "entry_date": tr["entry_date"].isoformat(),
                    "exit_date": bar.date.isoformat(),
                    "hold_days": (bar.date - tr["entry_date"]).days,
                    "lots": tr["lots"],
                    "bpr_usd": round(bpr_tot, 2),
                    "pnl_usd": round(net_pnl, 2),
                    "roc_pct": round((net_pnl / bpr_tot) * 100.0, 2),
                    "exit_reason": exit_reason,
                }
            )
        else:
            unrealized_day += gross_pnl_lot * tr["lots"]
            still_open.append(tr)
    return still_open, realized_delta, costs_delta, unrealized_day


def _force_close_ddo_trades(
    open_trades: list[dict[str, Any]],
    last_b: Bar,
    last_iv: float,
    surf_cfg: TimeFliesConfig,
    equity: float,
    peak: float,
    max_dd_pct: float,
    total_costs: float,
    closed_trades: list[dict[str, Any]],
) -> tuple[float, float, float, float]:
    """Force-close remaining open trades at end of series so unrealized PnL is booked."""
    for tr in open_trades:
        cur_val, _ = _value_legs(tr["legs"], last_b.date, last_b.close, last_iv, surf_cfg)
        net_pnl = (cur_val - tr["entry_value_usd"]) * tr["lots"] - tr["rt_cost_usd"]
        equity += net_pnl
        total_costs += tr["rt_cost_usd"]
        peak = max(peak, equity)
        max_dd_pct = max(max_dd_pct, ((peak - equity) / peak) * 100.0 if peak > 0 else 0.0)
        bpr_tot = tr["bpr_per_lot_usd"] * tr["lots"]
        closed_trades.append(
            {
                "entry_date": tr["entry_date"].isoformat(),
                "exit_date": last_b.date.isoformat(),
                "hold_days": (last_b.date - tr["entry_date"]).days,
                "exit_reason": "EOD_FORCE_CLOSE",
                "lots": tr["lots"],
                "bpr_usd": round(bpr_tot, 2),
                "pnl_usd": round(net_pnl, 2),
                "roc_pct": round((net_pnl / bpr_tot) * 100.0, 2) if bpr_tot > 0 else 0.0,
            }
        )
    open_trades.clear()
    return equity, peak, max_dd_pct, total_costs


def _summarize_ddo_backtest(
    bars: list[Bar],
    cfg: DDOBacktestConfig,
    closed_trades: list[dict[str, Any]],
    equity: float,
    max_dd_pct: float,
    total_costs: float,
    skipped: dict[str, int],
) -> dict[str, Any]:
    n = len(closed_trades)
    wins = [t["pnl_usd"] for t in closed_trades if t["pnl_usd"] > 0]
    losses = [t["pnl_usd"] for t in closed_trades if t["pnl_usd"] < 0]
    gross_w = sum(wins)
    gross_l = abs(sum(losses))
    pf = round(gross_w / gross_l, 2) if gross_l > 0 else (99.9 if gross_w > 0 else 0.0)
    win_rate = round((len(wins) / n) * 100.0, 1) if n else 0.0
    total_ret_pct = round(((equity / cfg.initial_capital) - 1.0) * 100.0, 1)
    years_span = max(0.5, (bars[-1].date - bars[25].date).days / 365.25)
    cagr = round(((max(equity, 1.0) / cfg.initial_capital) ** (1.0 / years_span) - 1.0) * 100.0, 1) if equity > 0 else -100.0
    rocs = [t["roc_pct"] for t in closed_trades]
    sharpe = (
        round((statistics.mean(rocs) / statistics.stdev(rocs)) * math.sqrt(min(n / years_span, 52.0)), 2)
        if len(rocs) >= 5 and statistics.stdev(rocs) > 1e-6
        else 0.0
    )
    avg_hold = round(statistics.mean([t["hold_days"] for t in closed_trades]), 1) if n else 0.0
    avg_pnl = round(statistics.mean([t["pnl_usd"] for t in closed_trades]), 1) if n else 0.0
    exit_counts: dict[str, int] = {}
    for t in closed_trades:
        exit_counts[t["exit_reason"]] = exit_counts.get(t["exit_reason"], 0) + 1

    return {
        "strategy": cfg.strategy,
        "symbol": cfg.symbol,
        "period": f"{bars[25].date.isoformat()} -> {bars[-1].date.isoformat()} ({years_span:.1f}y)",
        "filters": {
            "max_iv_cap_pct": round(cfg.max_iv_cap * 100.0, 1),
            "require_positive_vrp": cfg.require_positive_vrp,
            "require_above_ma200": cfg.require_above_ma200,
        },
        "trades": n,
        "win_rate_pct": win_rate,
        "profit_factor": pf,
        "total_return_pct": total_ret_pct,
        "cagr_pct": cagr,
        "max_dd_pct": round(max_dd_pct, 1),
        "sharpe": sharpe,
        "avg_hold_days": avg_hold,
        "avg_pnl_usd": avg_pnl,
        "final_equity_usd": round(equity, 2),
        "total_costs_usd": round(total_costs, 2),
        "exit_breakdown": exit_counts,
        "skipped": skipped,
    }


def run_ddo_backtest(
    bars: list[Bar],
    vol_map: dict[dt.date, float],
    profile: dict[str, Any],
    cfg: DDOBacktestConfig,
) -> dict[str, Any]:
    """Run a strictly causal daily mark-to-market backtest for one DDO strategy over historical bars."""
    if cfg.initial_capital <= 0:
        raise ValueError("initial_capital must be > 0.")
    if len(bars) <= 25:
        return _empty_ddo_summary(bars, cfg)

    closes = [b.close for b in bars]
    rvol_20 = compute_realized_vol(closes, 252.0, window=20)
    surf_cfg = TimeFliesConfig(risk_free_rate=cfg.risk_free_rate)
    step = float(profile["strike_step"])

    sma200: list[float | None] = [None] * len(bars)
    run_sum = 0.0
    for i, c in enumerate(closes):
        run_sum += c
        if i >= 200:
            run_sum -= closes[i - 200]
        if i >= 199:
            sma200[i] = run_sum / 200.0

    equity = cfg.initial_capital
    peak = equity
    max_dd_pct = 0.0
    open_trades: list[dict[str, Any]] = []
    closed_trades: list[dict[str, Any]] = []
    skipped = {"iv_cap": 0, "neg_vrp": 0, "below_ma200": 0, "bpr_too_large": 0}
    total_costs = 0.0

    for i in range(25, len(bars)):
        b = bars[i]
        iv = max(0.08, min(1.20, vol_map.get(b.date, rvol_20[i] * 1.15)))

        open_trades, real_d, cost_d, unrl_day = _manage_open_ddo_trades(open_trades, b, iv, surf_cfg, closed_trades)
        equity += real_d
        total_costs += cost_d
        mtm_eq = equity + unrl_day
        peak = max(peak, mtm_eq)
        max_dd_pct = max(max_dd_pct, ((peak - mtm_eq) / peak * 100.0) if peak > 0 else 0.0)

        is_week_end = (i + 1 < len(bars) and bars[i + 1].date.weekday() < b.date.weekday()) or (b.date.weekday() == 4)
        if not is_week_end or len(open_trades) >= cfg.max_concurrent_trades:
            continue
        if iv > cfg.max_iv_cap:
            skipped["iv_cap"] += 1
            continue
        if cfg.require_positive_vrp and (iv - rvol_20[i]) < 0.0:
            skipped["neg_vrp"] += 1
            continue
        s200_i = sma200[i]
        if cfg.require_above_ma200 and s200_i is not None and b.close < float(s200_i):
            skipped["below_ma200"] += 1
            continue

        st = build_ddo_structure(cfg.strategy, b.date, b.close, iv, step, cfg.risk_free_rate)
        if cfg.strategy == "DDO_CPS" and st["net_credit_usd"] <= 0:
            continue
        lots = int((equity * cfg.max_bpr_allocation_pct) // st["bpr_per_lot_usd"])
        if lots < 1:
            skipped["bpr_too_large"] += 1
            continue

        rt_cost = lots * st["leg_contracts_per_lot"] * 2.0 * (cfg.commission_per_contract + cfg.slip_per_leg_usd)
        open_trades.append(
            {
                "entry_date": b.date,
                "expiry": st["expiry"],
                "exit_dte": st["exit_dte"],
                "legs": st["legs"],
                "lots": lots,
                "entry_value_usd": st["entry_value_usd"],
                "bpr_per_lot_usd": st["bpr_per_lot_usd"],
                "tp_per_lot_usd": st["tp_per_lot_usd"],
                "sl_per_lot_usd": st["sl_per_lot_usd"],
                "rt_cost_usd": rt_cost,
            }
        )

    if open_trades and bars:
        last_b = bars[-1]
        last_iv = max(0.08, vol_map.get(last_b.date, 0.18))
        equity, peak, max_dd_pct, total_costs = _force_close_ddo_trades(
            open_trades, last_b, last_iv, surf_cfg, equity, peak, max_dd_pct, total_costs, closed_trades
        )

    return _summarize_ddo_backtest(bars, cfg, closed_trades, equity, max_dd_pct, total_costs, skipped)
