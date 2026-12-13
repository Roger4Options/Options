"""
Chart Data Builder for Entry Visualization (Level 1 Web UI).

Produces compact JSON payloads for zero-dependency interactive SVG charts:
  - JDB Setups (W / M): last 80 OHLC candlesticks + EMA20 / EMA50 / SMA200 / Bollinger Bands
    + Entry Trigger, Hard Stop, K1 Handoff, Target, Live Price, and shaded Risk/Reward zones.
  - TimeFlies Setups: 2-DTE "Perfect Curve" Payoff Tent (-4% to +4% spot), Profit Target (+10% BP),
    Hard Stop (-18% BP), Downside/Upside Breakevens, 5-leg strikes, and VRP Guardrail gauge.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from options_lab.core.data import load_or_fetch_yahoo_bars, resample_bars
from options_lab.core.pricing import black_scholes_price, round_exchange_strike
from options_lab.strategies.jdb.backtest import compute_bollinger, compute_ema, compute_sma
from options_lab.strategies.timeflies.advisor import TimeFliesAdvisorConfig, build_live_friday_ticket
from options_lab.strategies.timeflies.backtest import SYMBOL_PROFILES


def build_signal_chart_payload(sig: dict[str, Any], cache_dir: Path, max_bars: int = 80) -> dict[str, Any]:
    """Return visualization payload for any armed/active JDB or TimeFlies signal."""
    sleeve = sig.get("sleeve", "jdb")
    if sleeve == "timeflies":
        return _build_timeflies_chart(sig)
    return _build_jdb_chart(sig, cache_dir, max_bars=max_bars)


def _build_jdb_chart(sig: dict[str, Any], cache_dir: Path, max_bars: int = 80) -> dict[str, Any]:
    sym = sig["symbol"]
    tf = sig.get("timeframe", "W")
    if tf not in ("W", "M", "D"):
        tf = "W"
    years = 30 if tf == "M" else 15
    daily = load_or_fetch_yahoo_bars(sym, years=years, cache_dir=cache_dir, refresh_cache=False)
    bars = resample_bars(daily, tf)
    closes = [b.close for b in bars]
    ema20 = compute_ema(closes, 20)
    ema50 = compute_ema(closes, 50)
    sma200 = compute_sma(closes, 200)
    bb_u, _, bb_l = compute_bollinger(closes, 20, 2.0)

    start_i = max(0, len(bars) - max_bars)
    series: list[dict[str, Any]] = []
    for i in range(start_i, len(bars)):
        b = bars[i]
        series.append(
            {
                "d": b.date.isoformat(),
                "o": round(b.open, 2),
                "h": round(b.high, 2),
                "l": round(b.low, 2),
                "c": round(b.close, 2),
                "ema20": round(ema20[i], 2) if ema20[i] is not None else None,
                "ema50": round(ema50[i], 2) if ema50[i] is not None else None,
                "sma200": round(sma200[i], 2) if sma200[i] is not None else None,
                "bbu": round(bb_u[i], 2) if bb_u[i] is not None else None,
                "bbl": round(bb_l[i], 2) if bb_l[i] is not None else None,
            }
        )

    live_px = float(sig.get("last_price") or (bars[-1].close if bars else 0.0))
    trig = float(sig.get("trigger_price") or 0.0)
    stop = float(sig.get("stop_price") or 0.0)
    k1 = float(sig.get("k1_price") or 0.0)
    target = float(sig.get("target_price") or 0.0)
    direction = sig.get("direction", "long")

    # Compute live R/R and trigger R/R
    def _rr(px: float) -> float:
        if px <= 0 or stop <= 0 or target <= 0:
            return 0.0
        if direction == "long":
            return round((target - px) / (px - stop), 2) if px > stop and target > px else 0.0
        return round((px - target) / (stop - px), 2) if stop > px and px > target else 0.0

    return {
        "chart_type": "jdb_candles",
        "signal_key": sig["signal_key"],
        "symbol": sym,
        "timeframe": tf,
        "tier": sig.get("tier", ""),
        "setup_type": sig.get("setup_type", ""),
        "direction": direction,
        "state": sig.get("state", ""),
        "execution_summary": sig.get("execution_summary", ""),
        "wait_note": sig.get("wait_note", ""),
        "levels": {
            "live": round(live_px, 2),
            "trigger": round(trig, 2),
            "stop": round(stop, 2),
            "k1": round(k1, 2),
            "target": round(target, 2),
        },
        "metrics": {
            "live_rr": _rr(live_px),
            "trigger_rr": _rr(trig),
            "distance_pct": float(sig.get("distance_pct", 0.0)),
            "stop_dist_pct": round(abs(live_px - stop) / live_px * 100.0, 2) if live_px > 0 and stop > 0 else 0.0,
        },
        "spread_suggestions": suggest_narrowed_spreads(
            direction=direction,
            ref_price=trig if (sig.get("tier") == "TIER2" and trig > 0) else live_px,
            target_price=target,
            rvol=0.28,
            risk_usd=float(sig.get("payload", {}).get("default_risk_usd", 500.0)),
        ),
        "bars": series,
    }


def suggest_narrowed_spreads(
    direction: str,
    ref_price: float,
    target_price: float,
    rvol: float,
    risk_usd: float,
    dte: int = 180,
) -> list[dict[str, Any]]:
    """
    Generate 3 vertical spread width tiers (Full JDB, Medium, Tight 1R-Fit) so traders on
    high-priced tickers (SPY/QQQ/AMD/TSM) immediately see a narrowed spread that fits <= 1R.
    """
    if ref_price <= 0 or target_price <= 0 or risk_usd <= 0:
        return []
    t_years = max(30, dte) / 365.0
    iv_base = max(0.15, min(1.0, rvol))
    opt_type = "put" if direction == "short" else "call"
    leg_tag = "P" if direction == "short" else "C"
    k_long = round_exchange_strike(ref_price * (0.97 if direction == "short" else 1.03))
    full_move = abs(target_price - ref_price)

    tiers = [
        ("Full JDB (~75% target)", 0.75),
        ("Medium (~40% target)", 0.40),
        ("Tight 1R-Fit (~20% target)", 0.20),
    ]
    out: list[dict[str, Any]] = []
    seen_pairs: set[tuple[float, float]] = set()
    for label, frac in tiers:
        if direction == "short":
            k_short = round_exchange_strike(max(target_price, ref_price - frac * full_move))
            if k_short >= k_long:
                k_short = round_exchange_strike(k_long * (1.0 - max(0.03, frac * 0.15)))
            width = round(k_long - k_short, 2)
            iv_l, iv_s = iv_base * 1.05, iv_base * 1.18
        else:
            k_short = round_exchange_strike(min(target_price, ref_price + frac * full_move))
            if k_short <= k_long:
                k_short = round_exchange_strike(k_long * (1.0 + max(0.03, frac * 0.15)))
            width = round(k_short - k_long, 2)
            iv_l, iv_s = iv_base, iv_base * 0.95
        if width <= 0 or (k_long, k_short) in seen_pairs:
            continue
        seen_pairs.add((k_long, k_short))
        p_l = black_scholes_price(ref_price, k_long, t_years, 0.04, iv_l, opt_type)
        p_s = black_scholes_price(ref_price, k_short, t_years, 0.04, iv_s, opt_type)
        debit = min(width * 0.90, max(0.05, p_l * 1.05 - p_s * 0.95))
        cost_1 = debit * 100.0
        cts = int(risk_usd // cost_1)
        rr = (width - debit) / debit if debit > 0 else 0.0
        out.append(
            {
                "tier_label": label,
                "legs": f"Buy {k_long:g}{leg_tag} / Sell {k_short:g}{leg_tag}",
                "long_strike": k_long,
                "short_strike": k_short,
                "width": width,
                "est_debit": round(debit, 2),
                "cost_1x_usd": round(cost_1, 0),
                "est_rr": round(rr, 2),
                "contracts_1r": cts,
                "fits_1r": cts >= 1,
            }
        )
    return out


def evaluate_custom_broker_spread(
    direction: str,
    long_strike: float,
    short_strike: float,
    long_bid: float,
    long_ask: float,
    short_bid: float,
    short_ask: float,
    risk_usd: float,
) -> dict[str, Any]:
    """Audit live broker Bid/Ask quotes for a custom vertical debit spread against <5% half-spread & R/R."""
    width = (long_strike - short_strike) if direction == "short" else (short_strike - long_strike)
    if width <= 0:
        raise ValueError("Invalid strike order for direction (for short: long_strike > short_strike; for long: short_strike > long_strike).")
    if long_ask <= 0 or short_bid < 0 or long_bid < 0 or short_ask < 0:
        raise ValueError("Option quotes must be non-negative and long_ask > 0.")

    long_mid = 0.5 * (long_bid + long_ask)
    short_mid = 0.5 * (short_bid + short_ask)
    long_hs_pct = ((long_ask - long_bid) / (2.0 * long_mid) * 100.0) if long_mid > 0 else 0.0
    short_hs_pct = ((short_ask - short_bid) / (2.0 * short_mid) * 100.0) if short_mid > 0 else 0.0
    max_hs_pct = max(long_hs_pct, short_hs_pct)

    mid_debit = max(0.01, long_mid - short_mid)
    worst_debit = max(0.01, long_ask - short_bid)
    if mid_debit >= width:
        raise ValueError(f"Mid debit (${mid_debit:.2f}) >= spread width (${width:.2f}); no positive payoff.")

    max_profit_mid = max(0.0, width - mid_debit)
    max_profit_worst = max(0.0, width - worst_debit)
    rr_mid = max_profit_mid / mid_debit
    rr_worst = max_profit_worst / worst_debit if worst_debit < width else 0.0
    breakeven_mid = (long_strike - mid_debit) if direction == "short" else (long_strike + mid_debit)

    cost_1x_mid = mid_debit * 100.0
    contracts_1r = int(risk_usd // cost_1x_mid) if risk_usd > 0 else 0
    liquidity_ok = max_hs_pct <= 5.0
    fits_1r = contracts_1r >= 1

    if liquidity_ok and rr_mid >= 5.0 and fits_1r:
        verdict = "PASS_5X"
    elif liquidity_ok and rr_mid >= 3.0 and fits_1r:
        verdict = "PASS_SPREAD_3X"
    elif not liquidity_ok:
        verdict = "FAIL_WIDE_SPREAD"
    elif not fits_1r:
        verdict = "FAIL_EXCEEDS_1R"
    else:
        verdict = "FAIL_LOW_RR"

    return {
        "direction": direction,
        "width": round(width, 2),
        "long_half_spread_pct": round(long_hs_pct, 2),
        "short_half_spread_pct": round(short_hs_pct, 2),
        "max_half_spread_pct": round(max_hs_pct, 2),
        "liquidity_ok": liquidity_ok,
        "mid_debit": round(mid_debit, 2),
        "worst_debit": round(worst_debit, 2),
        "cost_1x_mid_usd": round(cost_1x_mid, 0),
        "max_profit_1x_mid_usd": round(max_profit_mid * 100.0, 0),
        "rr_mid": round(rr_mid, 2),
        "rr_worst": round(rr_worst, 2),
        "breakeven_mid": round(breakeven_mid, 2),
        "contracts_1r": contracts_1r,
        "total_risk_usd": round(contracts_1r * cost_1x_mid, 0) if fits_1r else round(cost_1x_mid, 0),
        "fits_1r": fits_1r,
        "verdict": verdict,
    }


def _build_timeflies_chart(sig: dict[str, Any]) -> dict[str, Any]:
    sym = sig["symbol"]
    pl = sig.get("payload", {})
    spot = float(sig.get("last_price") or sig.get("trigger_price") or 500.0)
    atm_iv = float(pl.get("atm_iv_pct", 20.0)) / 100.0
    max_iv = float(pl.get("max_iv_cap_pct", 25.0))
    rvol_20d = float(pl.get("rvol_20d_pct", atm_iv * 100.0))
    vrp_pts = round(atm_iv * 100.0 - rvol_20d, 2)
    bp_target = float(pl.get("deployed_bp_usd", pl.get("recommended_bp_usd", 1000.0)))
    profile = SYMBOL_PROFILES.get(
        sym,
        {
            "display": sym,
            "yahoo_symbol": sym,
            "price_scale": 1.0,
            "vol_symbol": "^VIX",
            "vol_fallback_mult": 1.0,
            "strike_step": 1.0,
            "allocated_capital_per_lot": max(600.0, bp_target),
            "combo_slip_per_side_usd": 4.0,
            "commission_per_contract": 0.85,
        },
    )
    acfg = TimeFliesAdvisorConfig(
        account_size=max(3000.0, bp_target * 3.0),
        max_utilization_pct=1.0,
        target_buying_power_usd=max(500.0, bp_target),
    )
    ticket = build_live_friday_ticket(sym, dt.date.today(), spot, atm_iv, profile, acfg)
    lots = max(1, int(pl.get("recommended_lots", ticket["recommended_lots"])))
    points = [
        {
            "move_pct": row["move_pct"],
            "spot": row["spot_at_2dte"],
            "pnl": round(row["est_pnl_per_lot_usd"] * lots, 2),
            "roc": row["est_roc_pct"],
            "iv": row["assumed_iv_pct"],
        }
        for row in ticket["payoff_curve_2dte"]
    ]
    return {
        "chart_type": "timeflies_payoff",
        "signal_key": sig["signal_key"],
        "symbol": sym,
        "state": sig.get("state", ""),
        "execution_summary": sig.get("execution_summary", ""),
        "wait_note": sig.get("wait_note", ""),
        "spot": round(spot, 2),
        "lots": lots,
        "deployed_bp_usd": round(float(pl.get("deployed_bp_usd", ticket["deployed_buying_power_usd"])), 2),
        "tp_usd": round(ticket["profit_target_usd"], 2),
        "sl_usd": round(ticket["stop_loss_usd"], 2),
        "breakevens": ticket["est_2dte_breakevens"],
        "front_expiry": pl.get("front_expiry", ticket["front_expiry"]),
        "back_expiry": pl.get("back_expiry", ticket["back_expiry"]),
        "hard_exit_date": pl.get("hard_exit_date", ticket["hard_exit_date"]),
        "combo_a": ticket["combo_a_put_diagonal"]["legs"],
        "combo_b": ticket["combo_b_call_bwb"]["legs"],
        "greeks": ticket["initial_greeks_per_lot"],
        "vol_metrics": {
            "vol_symbol": pl.get("vol_symbol", profile["vol_symbol"]),
            "atm_iv_pct": round(atm_iv * 100.0, 2),
            "max_iv_cap_pct": max_iv,
            "rvol_20d_pct": round(rvol_20d, 2),
            "vrp_pts": vrp_pts,
            "vrp_pass": vrp_pts >= 0.0,
        },
        "points": points,
    }
