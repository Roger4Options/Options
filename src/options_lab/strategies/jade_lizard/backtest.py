"""
Quantitative 12-Year Backtester for the Defined-Risk Jade Lizard Strategy.

Structure (4-leg EU/small-account-safe asymmetric credit structure):
  - Put Credit Spread : -1x ~25-delta OTM Put / +1x ~10-delta protective Long Put
  - Call Credit Spread: -1x ~25-delta OTM Call / +1x further-OTM Long Call (~1.0% of spot wide)
  - Signature Guard   : Total Net Credit >= Call Spread Width => ZERO UPSIDE RISK!
  - Regime Guards     : VRP (ATM IV - 20d RVol) >= 0, ATM IV <= 35%, Close > SMA200
  - Management        : Take Profit at 50% of credit, Stop Loss at 2x credit, or exit at 21 DTE.

Zero third-party dependencies — reuses Options Lab's Black-Scholes Greeks, skewed vol surface,
and cached Yahoo Finance daily OHLC + ^VIX/^RVX series.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import math
import statistics
from typing import Any

from options_lab.core.data import Bar
from options_lab.core.indicators import compute_realized_vol
from options_lab.core.metrics import compute_profit_factor
from options_lab.core.pricing import bs_price_and_greeks, round_to_step
from options_lab.core.types import JadeLizardClosedTradeDict, JadeLizardSummaryDict
from options_lab.strategies.timeflies.backtest import (
    OptionContractLeg,
    TimeFliesConfig,
    _value_legs,
    surface_iv,
)


@dataclasses.dataclass(frozen=True)
class JadeLizardPreset:
    """Named, backtest-validated parameter bundle for Defined-Risk Jade Lizard."""

    name: str
    label: str
    dte: int
    exit_dte: int
    call_width_pct: float
    min_iv_pct: float
    max_iv_cap_pct: float
    require_above_ma200: bool
    summary: str


JADE_LIZARD_PRESETS: dict[str, JadeLizardPreset] = {
    "standard": JadeLizardPreset(
        name="standard",
        label="Standard (42->21 DTE, 1.0% Call)",
        dte=42,
        exit_dte=21,
        call_width_pct=0.010,
        min_iv_pct=0.0,
        max_iv_cap_pct=35.0,
        require_above_ma200=True,
        summary="Conservative 42->21 DTE default: ultra-low 5.8% MTM DD, PF 6.48, +4.2% CAGR on $20k XSP.",
    ),
    "mid_28dte": JadeLizardPreset(
        name="mid_28dte",
        label="Mid-Cycle (28->10 DTE, 0.8% Call)",
        dte=28,
        exit_dte=10,
        call_width_pct=0.008,
        min_iv_pct=0.0,
        max_iv_cap_pct=35.0,
        require_above_ma200=True,
        summary="Balanced 28->10 DTE sweet spot: PF 10.52 (8.74 harsh 2x slip), +6.4% CAGR, 7.8% DD.",
    ),
    "fast_21dte": JadeLizardPreset(
        name="fast_21dte",
        label="Fast-Cycle (21->7 DTE, 0.6% Call)",
        dte=21,
        exit_dte=7,
        call_width_pct=0.006,
        min_iv_pct=0.0,
        max_iv_cap_pct=35.0,
        require_above_ma200=True,
        summary="High-velocity 21->7 DTE $20k compounder: PF 6.49 (5.58 harsh), +12.9% CAGR (+10.7% harsh), 7.9% DD.",
    ),
    "high_iv": JadeLizardPreset(
        name="high_iv",
        label="High-IV Handover (42->21 DTE, IV 18-45%, No MA200)",
        dte=42,
        exit_dte=21,
        call_width_pct=0.012,
        min_iv_pct=18.0,
        max_iv_cap_pct=45.0,
        require_above_ma200=False,
        summary="Vol-spike / bear-bounce overlay active when IV is 18-45% & VRP >= 0 (PF 2.50, +2.8% CAGR, 16.5% DD).",
    ),
}


def get_jade_lizard_preset(name: str) -> JadeLizardPreset:
    """Resolve a Jade Lizard preset by name (case-insensitive)."""
    key = name.strip().lower()
    if key not in JADE_LIZARD_PRESETS:
        valid = ", ".join(JADE_LIZARD_PRESETS.keys())
        raise ValueError(f"Unknown Jade Lizard preset '{name}'. Valid presets: {valid}")
    return JADE_LIZARD_PRESETS[key]


@dataclasses.dataclass
class JadeLizardConfig:
    symbol: str = "XSP"
    initial_capital: float = 20_000.0
    max_bpr_allocation_pct: float = 0.15       # 15% max BPR per tranche ($3,000 on $20k)
    max_concurrent_trades: int = 3             # Up to 3 staggered tranches
    dte: int = 42                              # Target 42-DTE entry
    exit_dte: int = 21                         # Exit mechanically at 21 DTE to avoid gamma risk
    short_put_delta: float = 0.25              # ~25-delta short OTM put
    long_put_delta: float = 0.10               # ~10-delta protective long put (defined risk!)
    short_call_delta: float = 0.25             # ~25-delta short OTM call
    call_width_pct: float = 0.010              # Spot-scaled ~1.0% call spread width
    take_profit_pct_of_credit: float = 0.50    # Harvest at 50% of max credit
    stop_loss_mult_of_credit: float = 2.0      # Cut at 2x credit loss
    require_no_upside_risk: bool = True        # Signature Jade Lizard rule: total credit >= call width
    min_iv: float = 0.0                        # Optional minimum IV floor
    max_iv_cap: float = 0.35                   # Stand down in extreme panic IV > 35%
    require_positive_vrp: bool = True          # Hard guard: ATM IV - 20d RVol >= 0
    require_above_ma200: bool = True           # Bull-regime guard: Close > SMA200
    risk_free_rate: float = 0.045
    commission_per_contract: float = 1.15      # Realistic IBKR index option fee
    slip_per_leg_usd: float = 1.50             # Conservative half-spread slippage per leg per side
    years: int = 12

    @classmethod
    def from_preset(cls, preset_name: str = "standard", **overrides: Any) -> JadeLizardConfig:
        """Build a `JadeLizardConfig` from a named preset with optional field overrides."""
        preset = get_jade_lizard_preset(preset_name)
        kwargs: dict[str, Any] = {
            "dte": preset.dte,
            "exit_dte": preset.exit_dte,
            "call_width_pct": preset.call_width_pct,
            "min_iv": preset.min_iv_pct / 100.0,
            "max_iv_cap": preset.max_iv_cap_pct / 100.0,
            "require_above_ma200": preset.require_above_ma200,
        }
        kwargs.update({k: v for k, v in overrides.items() if v is not None})
        return cls(**kwargs)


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


def strike_for_call_delta(
    spot: float,
    t_years: float,
    rate: float,
    atm_iv: float,
    target_delta: float,
    step: float,
    cfg_surface: TimeFliesConfig,
) -> float:
    """Solve for the exchange-rounded Call strike whose skewed-surface delta best matches target_delta."""
    lo_k = max(step, round_to_step(spot * 0.99, step))
    hi_k = round_to_step(spot * 1.25, step)
    best_k = round_to_step(spot * 1.04, step)
    best_err = 999.0
    k = lo_k
    while k <= hi_k + 1e-9:
        iv = surface_iv(spot=spot, strike=k, t_years=t_years, atm_iv_30d=atm_iv, cfg=cfg_surface)
        _, delta, _, _, _ = bs_price_and_greeks(spot, k, t_years, rate, iv, "call")
        err = abs(delta - target_delta)
        if err < best_err:
            best_err = err
            best_k = k
        k = round(k + step, 4)
    return round_to_step(best_k, step)


def build_jade_lizard_structure(
    as_of: dt.date,
    spot: float,
    atm_iv: float,
    step: float,
    cfg: JadeLizardConfig | None = None,
    *,
    expiry_override: dt.date | None = None,
) -> dict[str, Any]:
    """Construct a 4-leg Defined-Risk Jade Lizard and compute credit, upside risk, BPR, and Greeks."""
    c = cfg or JadeLizardConfig()
    surf_cfg = TimeFliesConfig(risk_free_rate=c.risk_free_rate)
    exp_d = expiry_override or (as_of + dt.timedelta(days=c.dte))
    eff_dte = max(7, (exp_d - as_of).days)
    t_yr = eff_dte / 365.0

    k_sp = strike_for_put_delta(spot, t_yr, c.risk_free_rate, atm_iv, c.short_put_delta, step, surf_cfg)
    k_lp = strike_for_put_delta(spot, t_yr, c.risk_free_rate, atm_iv, c.long_put_delta, step, surf_cfg)
    if k_lp >= k_sp:
        k_lp = max(step, round_to_step(k_sp - step, step))

    call_w = max(step, round_to_step(spot * c.call_width_pct, step))
    k_sc = strike_for_call_delta(spot, t_yr, c.risk_free_rate, atm_iv, c.short_call_delta, step, surf_cfg)
    k_lc = round_to_step(k_sc + call_w, step)

    legs = [
        OptionContractLeg("ShortPut", "put", k_sp, exp_d, -1, 0.0),
        OptionContractLeg("LongPut", "put", k_lp, exp_d, +1, 0.0),
        OptionContractLeg("ShortCall", "call", k_sc, exp_d, -1, 0.0),
        OptionContractLeg("LongCall", "call", k_lc, exp_d, +1, 0.0),
    ]
    entry_val, _ = _value_legs(legs, as_of, spot, atm_iv, surf_cfg)
    net_credit_usd = max(0.0, -entry_val)
    put_width_usd = max(0.0, (k_sp - k_lp) * 100.0)
    call_width_usd = max(0.0, (k_lc - k_sc) * 100.0)
    no_upside_risk = net_credit_usd >= call_width_usd and net_credit_usd > 0.0
    upside_max_risk_usd = round(max(0.0, call_width_usd - net_credit_usd), 2)
    upside_profit_cushion_usd = round(max(0.0, net_credit_usd - call_width_usd), 2)
    downside_bpr_usd = max(100.0, put_width_usd - net_credit_usd)
    bpr_per_lot_usd = round(max(downside_bpr_usd, upside_max_risk_usd), 2)
    downside_be = round(k_sp - (net_credit_usd / 100.0), 2)
    greeks = _compute_net_greeks(legs, as_of, spot, atm_iv, surf_cfg)

    return {
        "strategy": "JADE_LIZARD",
        "expiry": exp_d,
        "dte": eff_dte,
        "exit_dte": c.exit_dte,
        "legs": legs,
        "leg_contracts_per_lot": 4,
        "strikes": {"short_put": k_sp, "long_put": k_lp, "short_call": k_sc, "long_call": k_lc},
        "put_width_pts": round(k_sp - k_lp, 2),
        "call_width_pts": round(k_lc - k_sc, 2),
        "entry_value_usd": round(entry_val, 2),
        "net_credit_usd": round(net_credit_usd, 2),
        "call_width_usd": round(call_width_usd, 2),
        "no_upside_risk": no_upside_risk,
        "upside_max_risk_usd": upside_max_risk_usd,
        "upside_profit_cushion_usd": upside_profit_cushion_usd,
        "bpr_per_lot_usd": bpr_per_lot_usd,
        "downside_breakeven": downside_be,
        "tp_per_lot_usd": round(net_credit_usd * c.take_profit_pct_of_credit, 2),
        "sl_per_lot_usd": round(-net_credit_usd * c.stop_loss_mult_of_credit, 2),
        "greeks": greeks,
        "ticket_str": (
            f"SELL {k_sp:g}P / BUY {k_lp:g}P + SELL {k_sc:g}C / BUY {k_lc:g}C ({exp_d.isoformat()})"
        ),
    }


def _empty_jl_summary(bars: list[Bar], cfg: JadeLizardConfig) -> JadeLizardSummaryDict:
    return {
        "strategy": "JADE_LIZARD",
        "symbol": cfg.symbol,
        "period": f"{bars[0].date.isoformat()} -> {bars[-1].date.isoformat()} (0.0y)" if bars else "n/a",
        "filters": {
            "max_iv_cap_pct": round(cfg.max_iv_cap * 100.0, 1),
            "require_positive_vrp": cfg.require_positive_vrp,
            "require_above_ma200": cfg.require_above_ma200,
            "require_no_upside_risk": cfg.require_no_upside_risk,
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
        "skipped": {"iv_cap": 0, "neg_vrp": 0, "below_ma200": 0, "upside_rule": 0, "bpr_too_large": 0},
    }


def _manage_open_jl_trades(
    open_trades: list[dict[str, Any]],
    bar: Bar,
    iv: float,
    surf_cfg: TimeFliesConfig,
    closed_trades: list[JadeLizardClosedTradeDict],
) -> tuple[list[dict[str, Any]], float, float, float]:
    still_open: list[dict[str, Any]] = []
    real_d = cost_d = unrl_day = 0.0
    for tr in open_trades:
        rem_dte = (tr["expiry"] - bar.date).days
        cur_val, _ = _value_legs(tr["legs"], bar.date, bar.close, iv, surf_cfg)
        gross_lot = cur_val - tr["entry_value_usd"]
        net_pnl = gross_lot * tr["lots"] - tr["rt_cost_usd"]
        reason: str | None = None
        if gross_lot >= tr["tp_per_lot_usd"]:
            reason = "TP_50"
        elif gross_lot <= tr["sl_per_lot_usd"]:
            reason = "SL_2X"
        elif rem_dte <= tr["exit_dte"]:
            reason = f"TIME_{tr['exit_dte']}DTE"

        if reason is not None:
            real_d += net_pnl
            cost_d += tr["rt_cost_usd"]
            bpr_tot = tr["bpr_per_lot_usd"] * tr["lots"]
            closed_trades.append(
                {
                    "entry_date": tr["entry_date"].isoformat(),
                    "exit_date": bar.date.isoformat(),
                    "hold_days": (bar.date - tr["entry_date"]).days,
                    "lots": tr["lots"],
                    "bpr_usd": round(bpr_tot, 2),
                    "pnl_usd": round(net_pnl, 2),
                    "roc_pct": round((net_pnl / bpr_tot) * 100.0, 2) if bpr_tot > 0 else 0.0,
                    "exit_reason": reason,
                }
            )
        else:
            unrl_day += gross_lot * tr["lots"]
            still_open.append(tr)
    return still_open, real_d, cost_d, unrl_day


def _summarize_jl_backtest(
    bars: list[Bar],
    cfg: JadeLizardConfig,
    closed_trades: list[JadeLizardClosedTradeDict],
    equity: float,
    max_dd_pct: float,
    total_costs: float,
    skipped: dict[str, int],
) -> JadeLizardSummaryDict:
    n = len(closed_trades)
    pnls = [float(t["pnl_usd"]) for t in closed_trades]
    wins = [p for p in pnls if p > 0]
    win_rate = round((len(wins) / n) * 100.0, 1) if n else 0.0
    total_ret = round(((equity / cfg.initial_capital) - 1.0) * 100.0, 1)
    years_span = max(0.5, (bars[-1].date - bars[25].date).days / 365.25)
    cagr = round(((max(equity, 1.0) / cfg.initial_capital) ** (1.0 / years_span) - 1.0) * 100.0, 1) if equity > 0 else -100.0
    rocs = [float(t["roc_pct"]) for t in closed_trades]
    sharpe = (
        round((statistics.mean(rocs) / statistics.stdev(rocs)) * math.sqrt(min(n / years_span, 52.0)), 2)
        if len(rocs) >= 5 and statistics.stdev(rocs) > 1e-6
        else 0.0
    )
    exit_counts: dict[str, int] = {}
    for t in closed_trades:
        r = str(t["exit_reason"])
        exit_counts[r] = exit_counts.get(r, 0) + 1

    return {
        "strategy": "JADE_LIZARD",
        "symbol": cfg.symbol,
        "period": f"{bars[25].date.isoformat()} -> {bars[-1].date.isoformat()} ({years_span:.1f}y)",
        "filters": {
            "max_iv_cap_pct": round(cfg.max_iv_cap * 100.0, 1),
            "require_positive_vrp": cfg.require_positive_vrp,
            "require_above_ma200": cfg.require_above_ma200,
            "require_no_upside_risk": cfg.require_no_upside_risk,
        },
        "trades": n,
        "win_rate_pct": win_rate,
        "profit_factor": compute_profit_factor(pnls),
        "total_return_pct": total_ret,
        "cagr_pct": cagr,
        "max_dd_pct": round(max_dd_pct, 1),
        "sharpe": sharpe,
        "avg_hold_days": round(statistics.mean([t["hold_days"] for t in closed_trades]), 1) if n else 0.0,
        "avg_pnl_usd": round(statistics.mean(pnls), 1) if n else 0.0,
        "final_equity_usd": round(equity, 2),
        "total_costs_usd": round(total_costs, 2),
        "exit_breakdown": exit_counts,
        "skipped": skipped,
    }


def run_jade_lizard_backtest(
    bars: list[Bar],
    vol_map: dict[dt.date, float],
    profile: dict[str, Any],
    cfg: JadeLizardConfig,
) -> JadeLizardSummaryDict:
    """Run a strictly causal daily mark-to-market backtest of the Defined-Risk Jade Lizard."""
    if cfg.initial_capital <= 0:
        raise ValueError("initial_capital must be > 0.")
    if len(bars) <= 25:
        return _empty_jl_summary(bars, cfg)

    closes = [b.close for b in bars]
    rvol_20 = compute_realized_vol(closes, 252.0, window=20)
    surf_cfg = TimeFliesConfig(risk_free_rate=cfg.risk_free_rate)
    step = float(profile.get("strike_step", 1.0))

    sma200: list[float | None] = [None] * len(bars)
    run_sum = 0.0
    for i, c in enumerate(closes):
        run_sum += c
        if i >= 200:
            run_sum -= closes[i - 200]
        if i >= 199:
            sma200[i] = run_sum / 200.0

    equity = peak = cfg.initial_capital
    max_dd_pct = total_costs = 0.0
    open_trades: list[dict[str, Any]] = []
    closed_trades: list[JadeLizardClosedTradeDict] = []
    skipped = {"iv_cap": 0, "neg_vrp": 0, "below_ma200": 0, "upside_rule": 0, "bpr_too_large": 0}

    for i in range(25, len(bars)):
        b = bars[i]
        iv = max(0.08, min(1.20, vol_map.get(b.date, rvol_20[i] * 1.15)))

        open_trades, real_d, cost_d, unrl_day = _manage_open_jl_trades(open_trades, b, iv, surf_cfg, closed_trades)
        equity += real_d
        total_costs += cost_d
        mtm_eq = equity + unrl_day
        peak = max(peak, mtm_eq)
        max_dd_pct = max(max_dd_pct, ((peak - mtm_eq) / peak * 100.0) if peak > 0 else 0.0)

        is_week_end = (i + 1 < len(bars) and bars[i + 1].date.weekday() < b.date.weekday()) or (b.date.weekday() == 4)
        if not is_week_end or len(open_trades) >= cfg.max_concurrent_trades:
            continue
        if iv < cfg.min_iv or iv > cfg.max_iv_cap:
            skipped["iv_cap"] += 1
            continue
        if cfg.require_positive_vrp and (iv - rvol_20[i]) < 0.0:
            skipped["neg_vrp"] += 1
            continue
        s200_i = sma200[i]
        if cfg.require_above_ma200 and s200_i is not None and b.close < float(s200_i):
            skipped["below_ma200"] += 1
            continue

        st = build_jade_lizard_structure(b.date, b.close, iv, step, cfg)
        if st["net_credit_usd"] <= 0 or (cfg.require_no_upside_risk and not st["no_upside_risk"]):
            skipped["upside_rule"] += 1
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

    # Mark & force-close any still-open trades at end of series
    if open_trades and bars:
        last_b = bars[-1]
        last_iv = max(0.08, vol_map.get(last_b.date, 0.18))
        for tr in open_trades:
            cur_val, _ = _value_legs(tr["legs"], last_b.date, last_b.close, last_iv, surf_cfg)
            net_pnl = (cur_val - tr["entry_value_usd"]) * tr["lots"] - tr["rt_cost_usd"]
            equity += net_pnl
            total_costs += tr["rt_cost_usd"]
            peak = max(peak, equity)
            max_dd_pct = max(max_dd_pct, ((peak - equity) / peak * 100.0) if peak > 0 else 0.0)
            bpr_tot = tr["bpr_per_lot_usd"] * tr["lots"]
            closed_trades.append(
                {
                    "entry_date": tr["entry_date"].isoformat(),
                    "exit_date": last_b.date.isoformat(),
                    "hold_days": (last_b.date - tr["entry_date"]).days,
                    "lots": tr["lots"],
                    "bpr_usd": round(bpr_tot, 2),
                    "pnl_usd": round(net_pnl, 2),
                    "roc_pct": round((net_pnl / bpr_tot) * 100.0, 2) if bpr_tot > 0 else 0.0,
                    "exit_reason": "EOD_FORCE_CLOSE",
                }
            )
        open_trades.clear()

    return _summarize_jl_backtest(bars, cfg, closed_trades, equity, max_dd_pct, total_costs, skipped)
