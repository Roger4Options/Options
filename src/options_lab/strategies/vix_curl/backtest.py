"""
VIX Panic Spike Mean-Reversion (`VIX Curl`) Backtest Engine.

Complements TimeFlies by turning ON during high-IV panic windows (`^VIX >= 25` or `>= 28`)
when TimeFlies is forced to stand down, waiting for the first curl-down off a 5-day VIX peak:
  - B1 (Primary): `XSP` 10-pt wide 30-DTE ~25-delta Bull Put Credit Spread
    (50% credit TP, 2x credit SL, 10 DTE time exit, <= 20% buying-power cap).
  - B2 (Futures): `1x MES` Relief Bounce
    (-2.5 * ATR(14) stop, exit when VIX drops -20% from entry or 15 trading days).
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import math
import statistics
from typing import Any

from options_lab.core.data import Bar
from options_lab.core.indicators import compute_atr
from options_lab.core.instruments import CME_FUTURES_SPECS
from options_lab.core.pricing import black_scholes_price as bs_price
from options_lab.core.pricing import bs_price_and_greeks


@dataclasses.dataclass
class VixCurlConfig:
    account_size: float = 20_000.0
    vix_spike_threshold: float = 25.0       # Primary: 25.0 (strict variant: 28.0)
    peak_lookback_days: int = 5             # 5-day rolling VIX peak
    b1_curl_drop_pct: float = 0.05          # VIX closes >= 5% below 5-day peak
    b2_curl_drop_pct: float = 0.06          # VIX closes >= 6% below 5-day peak
    b1_dte: int = 30
    b1_exit_dte: int = 10
    b1_spread_width: float = 10.0           # 10-pt XSP bull put spread ($1,000 max width)
    b1_max_bpr_pct: float = 0.20            # <= 20% of account in BPR ($4,000 on $20k)
    b1_tp_pct: float = 0.50                 # Close at 50% of initial credit
    b1_sl_mult: float = 2.0                 # Stop at 2.0x initial credit loss
    b2_stop_atr_mult: float = 2.5           # Hard stop = entry - 2.5 * ATR(14)
    b2_vix_crush_exit_pct: float = 0.20     # Exit MES when VIX falls >= 20% from entry
    b2_max_hold_days: int = 15
    prolonged_bear_high_window: int = 126   # 6-month trailing high lookback (trading sessions)
    prolonged_bear_days_threshold: int = 63 # >= 63 sessions off 126d high => prolonged grinding bear
    b1_prolonged_bear_bpr_mult: float = 0.50  # Cut B1 XSP spread BPR in half during prolonged bear
    b2_skip_prolonged_bear: bool = True     # Skip B2 MES dip bounce during prolonged bear
    risk_free_rate: float = 0.04


def compute_days_since_rolling_high(bars: list[Bar], window: int = 126) -> list[int]:
    """Strictly causal count of trading sessions since close equaled/exceeded trailing `window`-session high."""
    out: list[int] = []
    last_hi_idx = 0
    w = max(1, int(window))
    for i, b in enumerate(bars):
        lo = max(0, i - w + 1)
        mx = max(bars[j].close for j in range(lo, i + 1))
        if b.close >= mx - 1e-12:
            last_hi_idx = i
        out.append(i - last_hi_idx)
    return out


def _align_spy_and_vix(spy_bars: list[Bar], vix_bars: list[Bar]) -> tuple[list[Bar], list[float]]:
    vix_map = {b.date: b.close for b in vix_bars}
    aligned_spy: list[Bar] = []
    aligned_vix: list[float] = []
    for b in spy_bars:
        if b.date in vix_map and vix_map[b.date] > 0:
            aligned_spy.append(b)
            aligned_vix.append(vix_map[b.date])
    return aligned_spy, aligned_vix


def _solve_put_strike_by_delta(
    spot: float,
    t_years: float,
    r: float,
    iv: float,
    target_abs_delta: float = 0.25,
    step: float = 1.0,
) -> float:
    """Find OTM put strike closest to target_abs_delta via monotonic BS delta bisection."""
    lo = max(step, spot * 0.50)
    hi = spot * 1.02
    for _ in range(28):
        mid = 0.5 * (lo + hi)
        _, delta, _, _, _ = bs_price_and_greeks(spot, mid, max(t_years, 1e-4), r, max(iv, 1e-3), "put")
        if abs(delta) < target_abs_delta:
            lo = mid
        else:
            hi = mid
    return round((0.5 * (lo + hi)) / step) * step


def run_vix_curl_b1_backtest(
    spy_bars: list[Bar],
    vix_bars: list[Bar],
    cfg: VixCurlConfig,
    vix_threshold: float | None = None,
) -> dict[str, Any]:
    """Strictly causal 15y backtest of Strategy B1: VIX Curl -> XSP 10-pt 30-DTE 25d Bull Put Spread."""
    thr = cfg.vix_spike_threshold if vix_threshold is None else vix_threshold
    bars, vixes = _align_spy_and_vix(spy_bars, vix_bars)
    if len(bars) < 30:
        return {
            "variant": f"B1 (VIX>={thr:.0f})",
            "trades": 0,
            "win_rate_pct": 0.0,
            "profit_factor": 0.0,
            "cagr_pct": 0.0,
            "total_return_pct": 0.0,
            "max_dd_pct": 0.0,
            "sharpe": 0.0,
            "avg_hold_days": 0.0,
            "total_costs_usd": 0.0,
            "final_equity_usd": round(cfg.account_size, 2),
        }

    eq = cfg.account_size
    pk = eq
    mdd = 0.0
    costs = 0.0
    trades: list[dict[str, Any]] = []
    pos: dict[str, Any] | None = None

    exit_trading_days = max(1, round(cfg.b1_exit_dte * 252.0 / 365.0))
    entry_trading_days = max(exit_trading_days + 1, round(cfg.b1_dte * 252.0 / 365.0))
    days_off_hi = compute_days_since_rolling_high(bars, cfg.prolonged_bear_high_window)

    for i in range(cfg.peak_lookback_days, len(bars)):
        b = bars[i]
        vix = vixes[i]
        iv = max(0.08, vix / 100.0)

        if pos is not None:
            dte_left = max(0, (pos["exp_idx"] - i))
            t_yr = max(1e-4, dte_left / 252.0)
            # Mark bull put spread with modest put skew (+0.02 vol on short put, +0.03 on long put)
            sp_px = bs_price(b.close, pos["k_short"], t_yr, cfg.risk_free_rate, iv + 0.02, "put")
            lp_px = bs_price(b.close, pos["k_long"], t_yr, cfg.risk_free_rate, iv + 0.03, "put")
            spread_val = max(0.0, sp_px - lp_px)
            hit_tp = spread_val <= pos["credit"] * (1.0 - cfg.b1_tp_pct)
            hit_sl = (spread_val - pos["credit"]) >= pos["credit"] * cfg.b1_sl_mult
            hit_dte = dte_left <= exit_trading_days
            if hit_tp or hit_sl or hit_dte:
                fee = 2.60 * pos["qty"]
                exit_slip = 10.0 * pos["qty"]
                entry_slip = 10.0 * pos["qty"]
                pnl = (pos["credit"] - spread_val) * 100.0 * pos["qty"] - fee - exit_slip
                # Cap loss at defined spread max loss
                max_loss = (cfg.b1_spread_width - pos["credit"]) * 100.0 * pos["qty"] + fee
                pnl = max(pnl, -max_loss)
                eq += pnl
                pk = max(pk, eq)
                mdd = max(mdd, (pk - eq) / pk * 100.0)
                costs += fee + entry_slip + exit_slip
                trades.append({"pnl": pnl, "hold": i - pos["idx"]})
                pos = None
            else:
                mtm_pnl = (pos["credit"] - spread_val) * 100.0 * pos["qty"]
                max_loss_mtm = (cfg.b1_spread_width - pos["credit"]) * 100.0 * pos["qty"]
                mtm_eq = eq + max(mtm_pnl, -max_loss_mtm)
                pk = max(pk, mtm_eq)
                mdd = max(mdd, (pk - mtm_eq) / pk * 100.0)

        if pos is None:
            vix_peak = max(vixes[i - cfg.peak_lookback_days : i])
            if vix_peak >= thr and vix <= vix_peak * (1.0 - cfg.b1_curl_drop_pct):
                t_entry = entry_trading_days / 252.0
                k_short = _solve_put_strike_by_delta(b.close, t_entry, cfg.risk_free_rate, iv + 0.02, 0.25, step=1.0)
                k_long = k_short - cfg.b1_spread_width
                sp_px = bs_price(b.close, k_short, t_entry, cfg.risk_free_rate, iv + 0.02, "put")
                lp_px = bs_price(b.close, k_long, t_entry, cfg.risk_free_rate, iv + 0.03, "put")
                credit = max(0.0, sp_px - lp_px - 0.10)  # net of $0.10 entry spread slippage
                if credit >= 0.80:
                    bpr_1 = max(100.0, (cfg.b1_spread_width - credit) * 100.0)
                    is_prolonged = cfg.prolonged_bear_days_threshold > 0 and days_off_hi[i] >= cfg.prolonged_bear_days_threshold
                    eff_bpr_pct = cfg.b1_max_bpr_pct * (cfg.b1_prolonged_bear_bpr_mult if is_prolonged else 1.0)
                    qty = max(1, int((eq * eff_bpr_pct) // bpr_1))
                    if bpr_1 * qty <= eq * (eff_bpr_pct * 1.15):
                        pos = {
                            "idx": i,
                            "exp_idx": i + entry_trading_days,
                            "k_short": k_short,
                            "k_long": k_long,
                            "credit": credit,
                            "qty": qty,
                        }

    # Mark and force-close any open position at end of series so unrealized PnL is not dropped
    if pos is not None:
        last_i = len(bars) - 1
        last_b = bars[last_i]
        last_iv = max(0.08, vixes[last_i] / 100.0)
        dte_left = max(0, pos["exp_idx"] - last_i)
        t_yr = max(1e-4, dte_left / 252.0)
        sp_px = bs_price(last_b.close, pos["k_short"], t_yr, cfg.risk_free_rate, last_iv + 0.02, "put")
        lp_px = bs_price(last_b.close, pos["k_long"], t_yr, cfg.risk_free_rate, last_iv + 0.03, "put")
        spread_val = max(0.0, sp_px - lp_px)
        fee = 2.60 * pos["qty"]
        exit_slip = 10.0 * pos["qty"]
        pnl = (pos["credit"] - spread_val) * 100.0 * pos["qty"] - fee - exit_slip
        max_loss = (cfg.b1_spread_width - pos["credit"]) * 100.0 * pos["qty"] + fee
        pnl = max(pnl, -max_loss)
        eq += pnl
        pk = max(pk, eq)
        mdd = max(mdd, (pk - eq) / pk * 100.0)
        costs += fee + 10.0 * pos["qty"] + exit_slip
        trades.append({"pnl": pnl, "hold": last_i - pos["idx"]})

    return _summarize_bt(
        _VixCurlSummaryInput(
            variant=f"B1: VIX>={thr:.0f} Curl -> XSP 10pt Put Spread",
            vehicle="XSP 10pt Bull Put Spread",
            vix_threshold=thr,
            trades=trades,
            eq=eq,
            start_eq=cfg.account_size,
            mdd=mdd,
            costs=costs,
            start_date=bars[cfg.peak_lookback_days].date,
            end_date=bars[-1].date,
        )
    )


def run_vix_curl_b2_backtest(
    spy_bars: list[Bar],
    vix_bars: list[Bar],
    cfg: VixCurlConfig,
    vix_threshold: float | None = None,
) -> dict[str, Any]:
    """Strictly causal 15y backtest of Strategy B2: VIX Curl -> 1x MES Relief Bounce."""
    thr = cfg.vix_spike_threshold if vix_threshold is None else vix_threshold
    bars, vixes = _align_spy_and_vix(spy_bars, vix_bars)
    if len(bars) < 30:
        return {
            "variant": f"B2 (VIX>={thr:.0f})",
            "trades": 0,
            "win_rate_pct": 0.0,
            "profit_factor": 0.0,
            "cagr_pct": 0.0,
            "total_return_pct": 0.0,
            "max_dd_pct": 0.0,
            "sharpe": 0.0,
            "avg_hold_days": 0.0,
            "total_costs_usd": 0.0,
            "final_equity_usd": round(cfg.account_size, 2),
        }

    spec = CME_FUTURES_SPECS["SPY"]
    pt_val = float(spec["micro_pt_val"]) * float(spec["price_mult"])
    rt_cost_1 = 2.50 + 0.02 * pt_val
    atr14 = compute_atr(bars, 14)
    days_off_hi = compute_days_since_rolling_high(bars, cfg.prolonged_bear_high_window)

    eq = cfg.account_size
    pk = eq
    mdd = 0.0
    costs = 0.0
    trades: list[dict[str, Any]] = []
    pos: dict[str, Any] | None = None

    for i in range(max(15, cfg.peak_lookback_days), len(bars)):
        b = bars[i]
        vix = vixes[i]
        atr = atr14[i]
        if atr is None:
            continue

        if pos is not None:
            hold = i - pos["idx"]
            hit_sl = b.low <= pos["stop"]
            hit_vix = vix <= pos["entry_vix"] * (1.0 - cfg.b2_vix_crush_exit_pct)
            hit_time = hold >= cfg.b2_max_hold_days
            if hit_sl or hit_vix or hit_time:
                # S14 fix: realistic gap-down fill — if open gaps below stop, fill at open!
                ex_px = min(pos["stop"], b.open) if hit_sl else b.close
                c = rt_cost_1 * pos["qty"]
                pnl = (ex_px - pos["entry"]) * pt_val * pos["qty"] - c
                eq += pnl
                pk = max(pk, eq)
                mdd = max(mdd, (pk - eq) / pk * 100.0)
                costs += c
                trades.append({"pnl": pnl, "hold": hold})
                pos = None
            else:
                mtm_eq = eq + (b.close - pos["entry"]) * pt_val * pos["qty"]
                pk = max(pk, mtm_eq)
                mdd = max(mdd, (pk - mtm_eq) / pk * 100.0)

        if pos is None:
            is_prolonged = (
                cfg.b2_skip_prolonged_bear
                and cfg.prolonged_bear_days_threshold > 0
                and days_off_hi[i] >= cfg.prolonged_bear_days_threshold
            )
            vix_peak = max(vixes[i - cfg.peak_lookback_days : i])
            if not is_prolonged and vix_peak >= thr and vix <= vix_peak * (1.0 - cfg.b2_curl_drop_pct):
                stop_px = b.close - cfg.b2_stop_atr_mult * atr
                pos = {"idx": i, "entry": b.close, "stop": stop_px, "entry_vix": vix, "qty": 1}

    if pos is not None:
        last_i = len(bars) - 1
        c = rt_cost_1 * pos["qty"]
        pnl = (bars[last_i].close - pos["entry"]) * pt_val * pos["qty"] - c
        eq += pnl
        pk = max(pk, eq)
        mdd = max(mdd, (pk - eq) / pk * 100.0)
        costs += c
        trades.append({"pnl": pnl, "hold": last_i - pos["idx"]})

    return _summarize_bt(
        _VixCurlSummaryInput(
            variant=f"B2: VIX>={thr:.0f} Curl -> 1x MES Relief Bounce",
            vehicle="1x MES Micro Future",
            vix_threshold=thr,
            trades=trades,
            eq=eq,
            start_eq=cfg.account_size,
            mdd=mdd,
            costs=costs,
            start_date=bars[15].date,
            end_date=bars[-1].date,
        )
    )


@dataclasses.dataclass(frozen=True)
class _VixCurlSummaryInput:
    variant: str
    vehicle: str
    vix_threshold: float
    trades: list[dict[str, Any]]
    eq: float
    start_eq: float
    mdd: float
    costs: float
    start_date: dt.date
    end_date: dt.date


def _summarize_bt(inp: _VixCurlSummaryInput) -> dict[str, Any]:
    variant = inp.variant
    vehicle = inp.vehicle
    vix_threshold = inp.vix_threshold
    trades = inp.trades
    eq = inp.eq
    start_eq = inp.start_eq
    mdd = inp.mdd
    costs = inp.costs
    start_date = inp.start_date
    end_date = inp.end_date
    n = len(trades)
    wins = [t["pnl"] for t in trades if t["pnl"] > 0]
    losses = [t["pnl"] for t in trades if t["pnl"] < 0]
    pf = round(sum(wins) / abs(sum(losses)), 2) if losses else (99.9 if wins else 0.0)
    wr = round((len(wins) / n) * 100.0, 1) if n else 0.0
    yrs = max(0.5, (end_date - start_date).days / 365.25)
    cagr = round(((max(eq, 1.0) / start_eq) ** (1.0 / yrs) - 1.0) * 100.0, 1)
    tot_ret = round(((eq / start_eq) - 1.0) * 100.0, 1)
    rets = [t["pnl"] / start_eq for t in trades]
    sharpe = (
        round((statistics.mean(rets) / statistics.stdev(rets)) * math.sqrt(n / yrs), 2)
        if len(rets) >= 5 and statistics.stdev(rets) > 1e-9
        else 0.0
    )
    avg_hold = round(statistics.mean([t["hold"] for t in trades]), 1) if n else 0.0
    return {
        "variant": variant,
        "vehicle": vehicle,
        "vix_threshold": vix_threshold,
        "trades": n,
        "win_rate_pct": wr,
        "profit_factor": pf,
        "cagr_pct": cagr,
        "total_return_pct": tot_ret,
        "max_dd_pct": round(mdd, 1),
        "sharpe": sharpe,
        "avg_hold_days": avg_hold,
        "total_costs_usd": round(costs, 0),
    }
