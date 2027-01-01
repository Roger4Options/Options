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
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from options_lab.core.data import load_or_fetch_yahoo_bars, resample_bars
from options_lab.core.instruments import is_direct_future_symbol, round_market_price
from options_lab.core.pricing import black_scholes_price, round_exchange_strike
from options_lab.strategies.jdb.backtest import compute_bollinger, compute_ema, compute_rsi, compute_sma
from options_lab.strategies.timeflies.advisor import TimeFliesAdvisorConfig, build_live_friday_ticket
from options_lab.strategies.timeflies.backtest import SYMBOL_PROFILES


def build_signal_chart_payload(sig: Mapping[str, Any], cache_dir: Path, max_bars: int = 80) -> dict[str, Any]:
    """Return visualization payload for any armed/active JDB, Mean-Reversion, or TimeFlies signal."""
    sleeve = sig.get("sleeve", "jdb")
    if sleeve == "timeflies":
        return _build_timeflies_chart(sig)
    return _build_jdb_chart(sig, cache_dir, max_bars=max_bars)


def _build_position_mark_meta(pos: Any) -> dict[str, object]:
    bp_u = float(pos.buying_power_usd or 0.0)
    risk_u = float(pos.risk_usd or 0.0)
    raw_unrl = getattr(pos, "broker_unrealized_pnl_usd", None)
    b_unrl = float(raw_unrl) if raw_unrl is not None else None
    return {
        "source": str(getattr(pos, "source", "manual") or "manual"),
        "pricing_source": "ibkr_flex" if b_unrl is not None else "bs_estimate",
        "buying_power_usd": round(bp_u, 2),
        "risk_usd": round(risk_u, 2),
        "broker_unrealized_pnl_usd": round(b_unrl, 2) if b_unrl is not None else None,
        "broker_mark_as_of": getattr(pos, "broker_mark_as_of", None),
        "est_mark_value_usd": round(bp_u + b_unrl, 2) if (b_unrl is not None and bp_u > 0) else None,
        "unrealized_bp_pct": round((b_unrl / bp_u) * 100.0, 1) if (b_unrl is not None and bp_u > 0) else None,
        "unrealized_r": round(b_unrl / risk_u, 2) if (b_unrl is not None and risk_u > 0) else None,
    }


def _enrich_timeflies_chart_payload(pos: Any, entry_px: float, last_px: float, ms_pl: dict[str, object]) -> None:
    from options_lab.app.journal import _estimate_open_unrealized
    from options_lab.app.market_feed import LiveQuote
    from options_lab.core.calendar import to_ny_time

    ref_day = to_ny_time().date()
    syn_q = LiveQuote(
        symbol=pos.symbol,
        price=last_px,
        day_high=last_px,
        day_low=last_px,
        prev_close=entry_px,
        change_pct=round(((last_px / entry_px) - 1.0) * 100.0, 2),
        market_state="REGULAR",
        as_of=ref_day.isoformat(),
    )
    mk = _estimate_open_unrealized(pos, syn_q, today=ref_day)
    ms_pl["est_live_pnl_usd"] = mk.get("unrealized_pnl_usd")
    ms_pl["est_live_bp_pct"] = mk.get("unrealized_bp_pct")
    ms_pl["est_mark_note"] = mk.get("mark_note", "")


def build_position_chart_payload(
    pos: Any,
    cache_dir: Path,
    live_price: float | None = None,
    matched_signal: Mapping[str, Any] | None = None,
    max_bars: int = 80,
) -> dict[str, Any]:
    """Build a strategy-aware chart payload for a live open position (including entry-date marker)."""
    ms = matched_signal or {}
    ms_pl: dict[str, Any] = dict(ms.get("payload") or {})
    sleeve = str(pos.sleeve or "jdb").lower()
    if sleeve == "mean_reversion":
        default_setup, default_tf = "RSI2_IBS_LONG", "D"
    elif sleeve == "timeflies":
        default_setup, default_tf = "TIMEFLIES_5LEG", "W"
    else:
        is_short_sl = bool(pos.direction == "short" and pos.stop_price and pos.entry_price and pos.stop_price > pos.entry_price)
        default_setup = str(ms.get("setup_type") or ("C2_FIB50_SHORT" if is_short_sl else "C1_MA_BREAK_LONG"))
        default_tf = str(ms.get("timeframe") or "W")

    entry_px = float(pos.entry_price or 0.0)
    last_px = float(live_price or entry_px or 0.0)
    ms_pl["deployed_bp_usd"] = float(pos.buying_power_usd or ms_pl.get("deployed_bp_usd") or 1000.0)
    ms_pl["recommended_bp_usd"] = float(pos.buying_power_usd or ms_pl.get("recommended_bp_usd") or 1000.0)
    ms_pl["default_risk_usd"] = float(pos.risk_usd or ms_pl.get("default_risk_usd") or 500.0)
    ms_pl["recommended_lots"] = max(1, int(pos.qty or 1))
    ms_pl["entry_date"] = pos.entry_date
    if pos.exit_by_date:
        ms_pl["hard_exit_date"] = pos.exit_by_date
    if sleeve == "timeflies" and entry_px > 0 and last_px > 0:
        _enrich_timeflies_chart_payload(pos, entry_px, last_px, ms_pl)

    synth_sig: dict[str, object] = {
        "signal_key": f"POS:{pos.id}",
        "sleeve": sleeve,
        "symbol": pos.symbol,
        "timeframe": default_tf,
        "tier": "OPEN_POSITION",
        "setup_type": str(ms.get("setup_type") or default_setup),
        "direction": pos.direction,
        "state": "OPEN",
        "trigger_price": entry_px,
        "stop_price": float(pos.stop_price or 0.0),
        "k1_price": float(pos.k1_price or 0.0),
        "target_price": float(pos.target_price or 0.0),
        "last_price": last_px,
        "distance_pct": round(((last_px / entry_px) - 1.0) * 100.0, 2) if (entry_px > 0 and last_px > 0) else 0.0,
        "execution_summary": pos.notes or f"{pos.instrument} {pos.direction.upper()} x{pos.qty} | BP ${pos.buying_power_usd:,.0f} | Risk ${pos.risk_usd:,.0f}",
        "wait_note": f"Open Position {pos.id} · Entered {pos.entry_date} @ {entry_px:.2f} · {pos.instrument} x{pos.qty}",
        "payload": ms_pl,
    }
    chart = build_signal_chart_payload(synth_sig, cache_dir, max_bars=max_bars)
    chart["is_open_position"] = True
    chart["position_id"] = pos.id
    chart["entry_date"] = pos.entry_date
    chart["spread_suggestions"] = []
    chart["position_mark"] = _build_position_mark_meta(pos)
    return chart


def _compute_c2_fib_overlay(sig: Mapping[str, Any], trig: float, stop: float) -> dict[str, object] | None:
    """Compute exact JDB C2 Fibonacci retracement anchor (0% Low .. 50-61.8% Golden Pocket .. 78% SL .. 100% High)."""
    setup = str(sig.get("setup_type", "")).upper()
    if "FIB50" not in setup and not setup.startswith("C2_"):
        return None
    pl = sig.get("payload", {})
    entry_fib = float(pl.get("entry_fib") or 0.55)
    stop_fib = float(pl.get("stop_fib") or 0.78)
    anchor_h = float(pl.get("swing_high") or 0.0)
    anchor_l = float(pl.get("post_break_low") or 0.0)
    if anchor_h > anchor_l > 0:
        span = anchor_h - anchor_l
    elif stop > trig > 0 and stop_fib > entry_fib:
        # Exact algebraic recovery from configured C2 entry and stop Fibonacci ratios
        span = (stop - trig) / (stop_fib - entry_fib)
        anchor_l = trig - entry_fib * span
        anchor_h = anchor_l + span
    else:
        return None
    if span <= 0 or anchor_l <= 0:
        return None
    entry_pct = round(entry_fib * 100.0, 2)
    stop_pct = round(stop_fib * 100.0, 2)
    entry_ratio = f"{entry_pct:g}%"
    stop_ratio = f"{stop_pct:g}%"
    levels: list[dict[str, object]] = [
        {"ratio": "0.0%", "label": "0% Low", "price": round_market_price(anchor_l), "role": "anchor"},
        {"ratio": "38.2%", "label": "38.2%", "price": round_market_price(anchor_l + 0.382 * span), "role": "minor"},
        {
            "ratio": "50.0%",
            "label": "50.0% Entry" if abs(entry_fib - 0.50) <= 1e-4 else "50.0% Pocket",
            "price": round_market_price(anchor_l + 0.50 * span),
            "role": "entry" if abs(entry_fib - 0.50) <= 1e-4 else "golden",
        },
    ]
    if abs(entry_fib - 0.50) > 1e-4:
        levels.append(
            {
                "ratio": entry_ratio,
                "label": f"{entry_ratio} Entry",
                "price": round_market_price(anchor_l + entry_fib * span),
                "role": "entry",
            }
        )
    levels.extend(
        [
            {"ratio": "61.8%", "label": "61.8% Pocket", "price": round_market_price(anchor_l + 0.618 * span), "role": "golden"},
            {"ratio": stop_ratio, "label": f"{stop_ratio} SL", "price": round_market_price(anchor_l + stop_fib * span), "role": "stop"},
            {"ratio": "100%", "label": "100% High", "price": round_market_price(anchor_h), "role": "anchor"},
        ]
    )
    return {
        "anchor_high": round_market_price(anchor_h),
        "anchor_low": round_market_price(anchor_l),
        "golden_pocket_low": round_market_price(anchor_l + 0.50 * span),
        "golden_pocket_high": round_market_price(anchor_l + 0.618 * span),
        "entry_fib_pct": entry_pct,
        "stop_fib_pct": stop_pct,
        "levels": levels,
    }


def _strategy_overlay_profile(sleeve: str, setup_type: str) -> dict[str, object]:
    """Select only the indicators relevant to this specific strategy & setup so charts stay clean."""
    st = setup_type.upper()
    if sleeve == "mean_reversion":
        return {
            "show_fib": False,
            "show_bb": False,
            "show_ema20": False,
            "show_ema50": False,
            "show_sma200": True,
            "show_sma5": True,
            "oscillator": "rsi2",
        }
    if "FIB50" in st or st.startswith("C2_"):
        return {
            "show_fib": True,
            "show_bb": False,
            "show_ema20": True,
            "show_ema50": True,
            "show_sma200": True,
            "show_sma5": False,
            "oscillator": None,
        }
    if "BB" in st or st.startswith("C3_"):
        return {
            "show_fib": False,
            "show_bb": True,
            "show_ema20": True,
            "show_ema50": False,
            "show_sma200": True,
            "show_sma5": False,
            "oscillator": None,
        }
    if "RSI" in st or st.startswith("C4_"):
        return {
            "show_fib": False,
            "show_bb": False,
            "show_ema20": True,
            "show_ema50": False,
            "show_sma200": True,
            "show_sma5": False,
            "oscillator": "rsi14",
        }
    # Default C1 Dominant MA Breakout/Breakdown
    return {
        "show_fib": False,
        "show_bb": False,
        "show_ema20": True,
        "show_ema50": True,
        "show_sma200": True,
        "show_sma5": False,
        "oscillator": None,
    }


def _build_jdb_chart(sig: Mapping[str, Any], cache_dir: Path, max_bars: int = 80) -> dict[str, Any]:
    sym = sig["symbol"]
    sleeve = str(sig.get("sleeve", "jdb")).lower()
    setup_type = str(sig.get("setup_type", ""))
    tf = sig.get("timeframe", "D" if sleeve == "mean_reversion" else "W")
    if tf not in ("W", "M", "D"):
        tf = "W"
    years = 30 if tf == "M" else 15
    daily = load_or_fetch_yahoo_bars(sym, years=years, cache_dir=cache_dir, refresh_cache=False, max_cache_age_hours=20.0)
    bars = resample_bars(daily, tf)
    closes = [b.close for b in bars]
    ema20 = compute_ema(closes, 20)
    ema50 = compute_ema(closes, 50)
    sma200 = compute_sma(closes, 200)
    sma5 = compute_sma(closes, 5)
    rsi2 = compute_rsi(closes, 2)
    rsi14 = compute_rsi(closes, 14)
    bb_u, _, bb_l = compute_bollinger(closes, 20, 2.0)

    start_i = max(0, len(bars) - max_bars)
    series: list[dict[str, object]] = []
    for i in range(start_i, len(bars)):
        b = bars[i]
        e20 = ema20[i]
        e50 = ema50[i]
        s200 = sma200[i]
        s5 = sma5[i]
        r2 = rsi2[i]
        r14 = rsi14[i]
        bu = bb_u[i]
        bl = bb_l[i]
        series.append(
            {
                "d": b.date.isoformat(),
                "o": round_market_price(b.open),
                "h": round_market_price(b.high),
                "l": round_market_price(b.low),
                "c": round_market_price(b.close),
                "ema20": round_market_price(e20) if e20 is not None else None,
                "ema50": round_market_price(e50) if e50 is not None else None,
                "sma200": round_market_price(s200) if s200 is not None else None,
                "sma5": round_market_price(s5) if s5 is not None else None,
                "rsi2": round(float(r2), 1) if r2 is not None else None,
                "rsi14": round(float(r14), 1) if r14 is not None else None,
                "bbu": round_market_price(bu) if bu is not None else None,
                "bbl": round_market_price(bl) if bl is not None else None,
            }
        )

    live_px = float(sig.get("last_price") or (bars[-1].close if bars else 0.0))
    trig = float(sig.get("trigger_price") or 0.0)
    stop = float(sig.get("stop_price") or 0.0)
    k1 = float(sig.get("k1_price") or 0.0)
    target = float(sig.get("target_price") or 0.0)
    direction = sig.get("direction", "long")
    overlays = _strategy_overlay_profile(sleeve, setup_type)
    fib = _compute_c2_fib_overlay(sig, trig, stop) if overlays["show_fib"] else None

    # Compute live R/R and trigger R/R
    def _rr(px: float) -> float:
        if px <= 0 or stop <= 0 or target <= 0:
            return 0.0
        if direction == "long":
            return round((target - px) / (px - stop), 2) if px > stop and target > px else 0.0
        return round((px - target) / (stop - px), 2) if stop > px and px > target else 0.0

    pl = sig.get("payload", {})
    return {
        "chart_type": "jdb_candles",
        "sleeve": sleeve,
        "signal_key": sig["signal_key"],
        "symbol": sym,
        "timeframe": tf,
        "tier": sig.get("tier", ""),
        "setup_type": setup_type,
        "direction": direction,
        "state": sig.get("state", ""),
        "execution_summary": sig.get("execution_summary", ""),
        "wait_note": sig.get("wait_note", ""),
        "overlays": overlays,
        "fib": fib,
        "mr_metrics": (
            {
                "micro": pl.get("micro"),
                "rsi2": pl.get("rsi2"),
                "ibs": pl.get("ibs"),
                "trend_ma": pl.get("trend_ma"),
                "above_trend": pl.get("above_trend"),
                "sma5": pl.get("sma5"),
                "prev_high": pl.get("prev_high"),
            }
            if sleeve == "mean_reversion"
            else None
        ),
        "levels": {
            "live": round_market_price(live_px),
            "trigger": round_market_price(trig),
            "stop": round_market_price(stop),
            "k1": round_market_price(k1),
            "target": round_market_price(target),
        },
        "metrics": {
            "live_rr": _rr(live_px),
            "trigger_rr": _rr(trig),
            "distance_pct": float(sig.get("distance_pct", 0.0)),
            "stop_dist_pct": round(abs(live_px - stop) / live_px * 100.0, 2) if live_px > 0 and stop > 0 else 0.0,
        },
        "pricing_source": "bs_estimate",
        "spread_suggestions": (
            []
            if (sleeve == "mean_reversion" or is_direct_future_symbol(sym))
            else suggest_narrowed_spreads(
                direction=direction,
                ref_price=trig if (sig.get("tier") == "TIER2" and trig > 0) else live_px,
                target_price=target,
                rvol=0.28,
                risk_usd=float(pl.get("default_risk_usd", 500.0)),
            )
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
) -> list[dict[str, object]]:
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
    out: list[dict[str, object]] = []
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
        opt_t: Literal["call", "put"] = "put" if opt_type == "put" else "call"
        p_l = black_scholes_price(ref_price, k_long, t_years, 0.04, iv_l, opt_t)
        p_s = black_scholes_price(ref_price, k_short, t_years, 0.04, iv_s, opt_t)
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
    import math as _math

    for name, val in (
        ("long_strike", long_strike),
        ("short_strike", short_strike),
        ("long_bid", long_bid),
        ("long_ask", long_ask),
        ("short_bid", short_bid),
        ("short_ask", short_ask),
        ("risk_usd", risk_usd),
    ):
        if not _math.isfinite(float(val)):
            raise ValueError(f"Non-finite numeric value for '{name}': {val}")
    if direction not in ("long", "short"):
        raise ValueError(f"Invalid direction '{direction}': must be 'long' or 'short'.")
    if long_strike <= 0 or short_strike <= 0 or risk_usd < 0:
        raise ValueError("Strikes must be positive and risk_usd must be non-negative.")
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


def _build_timeflies_chart(sig: Mapping[str, Any]) -> dict[str, Any]:
    from options_lab.core.calendar import to_ny_time

    sym = sig["symbol"]
    pl = sig.get("payload", {})
    is_open = bool(sig.get("tier") == "OPEN_POSITION" or sig.get("state") == "OPEN")
    entry_spot = float(sig.get("trigger_price") or sig.get("last_price") or 500.0)
    live_spot = float(sig.get("last_price") or entry_spot)
    anchor_spot = entry_spot if (is_open and entry_spot > 0) else live_spot
    spot = live_spot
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
    today_ny = to_ny_time().date()
    ticket_as_of = today_ny
    if is_open and pl.get("entry_date"):
        try:
            ticket_as_of = dt.date.fromisoformat(str(pl["entry_date"])[:10])
        except ValueError:
            ticket_as_of = today_ny

    ticket = build_live_friday_ticket(sym, ticket_as_of, anchor_spot, atm_iv, profile, acfg)
    lots = max(1, int(pl.get("recommended_lots", ticket["recommended_lots"])))
    deployed_bp = round(float(pl.get("deployed_bp_usd", pl.get("recommended_bp_usd", ticket["deployed_buying_power_usd"]))), 2)
    tp_usd = round(deployed_bp * 0.10, 2)
    sl_usd = round(-deployed_bp * 0.18, 2)

    # Scale payoff curve consistently to the exact stored deployed BP
    raw_curve_bp = max(1.0, float(ticket["deployed_buying_power_usd"]))
    bp_scale = deployed_bp / raw_curve_bp if raw_curve_bp > 0 else 1.0
    points = [
        {
            "move_pct": row["move_pct"],
            "spot": row["spot_at_2dte"],
            "pnl": round(row["est_pnl_per_lot_usd"] * ticket["recommended_lots"] * bp_scale, 2),
            "roc": row["est_roc_pct"],
            "iv": row["assumed_iv_pct"],
        }
        for row in ticket["payoff_curve_2dte"]
    ]

    # Prefer the exact stored Combo A / Combo B legs & breakevens from the signal so modal == Inspector 100%
    exec_sum = str(sig.get("execution_summary", "") or "")
    combo_a = ticket["combo_a_put_diagonal"]["legs"]
    combo_b = ticket["combo_b_call_bwb"]["legs"]
    if "Combo A:" in exec_sum and "Combo B:" in exec_sum:
        try:
            after_a = exec_sum.split("Combo A:", 1)[1]
            part_a, part_b = after_a.split("Combo B:", 1)
            combo_a = part_a.strip().rstrip("|").strip()
            combo_b = part_b.strip()
        except ValueError:
            pass

    be = dict(ticket["est_2dte_breakevens"])
    sig_lo = float(sig.get("stop_price") or 0.0)
    sig_hi = float(sig.get("target_price") or 0.0)
    if sig_lo > 0 and sig_hi > sig_lo and anchor_spot > 0:
        be["downside"] = round(sig_lo, 2)
        be["upside"] = round(sig_hi, 2)
        be["downside_pct"] = round(((sig_lo / anchor_spot) - 1.0) * 100.0, 2)
        be["upside_pct"] = round(((sig_hi / anchor_spot) - 1.0) * 100.0, 2)

    current_move_pct = round(((live_spot / anchor_spot) - 1.0) * 100.0, 2) if anchor_spot > 0 else 0.0
    hard_exit_date = str(pl.get("hard_exit_date", ticket["hard_exit_date"]))
    exit_due_today = bool(is_open and hard_exit_date and today_ny.isoformat() >= hard_exit_date)
    inside_be = bool(
        be.get("downside") is not None
        and be.get("upside") is not None
        and float(be["downside"]) <= live_spot <= float(be["upside"])
    )

    return {
        "chart_type": "timeflies_payoff",
        "pricing_source": "bs_estimate",
        "signal_key": sig["signal_key"],
        "symbol": sym,
        "state": sig.get("state", ""),
        "execution_summary": exec_sum,
        "wait_note": sig.get("wait_note", ""),
        "spot": round(spot, 2),
        "entry_spot": round(anchor_spot, 2),
        "current_move_pct": current_move_pct,
        "inside_breakevens": inside_be,
        "est_live_pnl_usd": pl.get("est_live_pnl_usd"),
        "est_live_bp_pct": pl.get("est_live_bp_pct"),
        "est_mark_note": pl.get("est_mark_note", ""),
        "exit_due_today": exit_due_today,
        "lots": lots,
        "deployed_bp_usd": deployed_bp,
        "tp_usd": tp_usd,
        "sl_usd": sl_usd,
        "breakevens": be,
        "front_expiry": pl.get("front_expiry", ticket["front_expiry"]),
        "back_expiry": pl.get("back_expiry", ticket["back_expiry"]),
        "hard_exit_date": hard_exit_date,
        "combo_a": combo_a,
        "combo_b": combo_b,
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
