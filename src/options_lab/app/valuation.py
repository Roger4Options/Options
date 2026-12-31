"""
Live Signal Payoff Simulation & Open-Position Mark-to-Market Valuation Engine.

Extracted from `journal.py` so live valuation (signal max return, simulated PnL,
live unrealized MTM, max potential R/R, DTE, and Quick 50% TP rule) stays cleanly
decoupled from closed-trade performance analytics and EU tax CSV export.
"""

from __future__ import annotations

import datetime as dt
import math
import re
from typing import Any, Literal

from options_lab.app.market_feed import LiveQuote, to_ny_time
from options_lab.core.instruments import CME_FUTURES_SPECS, is_direct_future_symbol, quote_price_to_usd_multiplier
from options_lab.core.pricing import black_scholes_price as bs_price
from options_lab.core.types import (
    OpenDteDict,
    OpenMaxPotentialDict,
    OpenUnrealizedDict,
    QuickTP50Dict,
    SignalMaxReturnDict,
    SignalRecordDict,
    SignalSimPnlDict,
)
from options_lab.portfolio.positions import Position


def _build_timeflies_max_return(
    pl: dict[str, Any],
    inst: str,
    bp: float,
    risk: float,
    account_usd: float,
) -> SignalMaxReturnDict:
    tp_usd = float(pl.get("profit_target_usd") or round(bp * 0.10, 2))
    max_r = round(tp_usd / risk, 2) if risk > 0 else 0.0
    roi_bp = round((tp_usd / bp) * 100.0, 1) if bp > 0 else 0.0
    roi_acct = round((tp_usd / account_usd) * 100.0, 2) if account_usd > 0 else None
    acct_part = f" / +{roi_acct:.2f}% Acct" if roi_acct is not None else ""
    return {
        "max_return_usd": round(tp_usd, 2),
        "max_r": max_r,
        "trade_rr": max_r,
        "account_1r_usd": round(risk, 2),
        "risk_in_1r": 1.0 if risk > 0 else None,
        "exceeds_1r": False,
        "return_on_bp_pct": roi_bp,
        "return_on_risk_pct": round((tp_usd / risk) * 100.0, 1) if risk > 0 else 0.0,
        "return_on_acct_pct": roi_acct,
        "risk_usd": round(risk, 2),
        "bp_usd": round(bp, 2),
        "instrument": inst,
        "basis": "+10% BP target (2-DTE exit)",
        "label": f"+{roi_bp:.1f}% on BP (+${tp_usd:,.0f} · +{max_r:.2f}R{acct_part})",
    }


def _structural_rr(direction: str, entry_px: float, stop_px: float, target_px: float) -> float:
    if entry_px <= 0 or stop_px <= 0 or target_px <= 0:
        return 0.0
    if direction == "long" and entry_px > stop_px and target_px > entry_px:
        return (target_px - entry_px) / (entry_px - stop_px)
    if direction == "short" and stop_px > entry_px and entry_px > target_px:
        return (entry_px - target_px) / (stop_px - entry_px)
    return 0.0


def _compute_directional_max_profit(
    inst: str,
    symbol: str,
    pl: dict[str, Any],
    entry_px: float,
    target_px: float,
    qty: int,
    risk: float,
    struct_rr: float,
) -> tuple[float, str]:
    stored = pl.get("recommended_max_profit_usd")
    if stored is not None and float(stored) > 0:
        return float(stored), "Exact instrument target payoff"
    if inst in ("cme_emini_future", "cme_micro_future") and symbol in CME_FUTURES_SPECS and entry_px > 0 and target_px > 0:
        spec = CME_FUTURES_SPECS[symbol]
        pts = abs(target_px - entry_px) * float(spec["price_mult"])
        is_emini = inst == "cme_emini_future"
        mult = float(spec["ratio"]) if is_emini else 1.0
        lbl = f"{spec['full']} (E-Mini)" if is_emini else str(spec["micro"])
        return pts * float(spec["micro_pt_val"]) * mult * qty, f"{qty}x {lbl} to target"
    if inst in ("linear_shares", "shares") and entry_px > 0 and target_px > 0:
        return abs(target_px - entry_px) * quote_price_to_usd_multiplier(symbol) * qty, f"{qty} sh to target"
    rr_est = float(pl.get("est_spread_rr") or pl.get("staged_rr") or pl.get("live_rr") or pl.get("expected_rr") or struct_rr or 0.0)
    if rr_est > 0 and risk > 0:
        return risk * rr_est, f"Est. {rr_est:.1f}x R/R on ${risk:,.0f} risk"
    return 0.0, "Target payoff"


def compute_signal_max_return(
    sig: SignalRecordDict | dict[str, Any],
    default_jdb_1r_usd: float = 0.0,
    account_usd: float = 0.0,
) -> SignalMaxReturnDict:
    """
    Compute possible maximum return ($ / R-multiple / % ROI on Buying Power) for an entry signal
    based on its recommended position size, instrument, and structural target.
    """
    sleeve = str(sig.get("sleeve", "jdb")).lower()
    pl = sig.get("payload") or {}
    inst = str(pl.get("recommended_instrument") or ("option_5leg" if sleeve == "timeflies" else "option_spread")).lower()
    qty = max(1, int(pl.get("recommended_qty") or pl.get("recommended_lots") or 1))
    bp = float(pl.get("recommended_bp_usd") or pl.get("deployed_bp_usd") or default_jdb_1r_usd or 0.0)
    risk = float(pl.get("recommended_risk_usd") or pl.get("risk_usd") or pl.get("default_risk_usd") or default_jdb_1r_usd or 0.0)

    if sleeve == "timeflies":
        return _build_timeflies_max_return(pl, inst, bp, risk, account_usd)

    entry_px = float(sig.get("trigger_price") or sig.get("last_price") or 0.0)
    live_px = float(sig.get("last_price") or 0.0)
    stop_px = float(sig.get("stop_price") or 0.0)
    target_px = float(sig.get("target_price") or 0.0)
    sym_u = str(sig.get("symbol", "")).upper()
    struct_rr = _structural_rr(str(sig.get("direction", "short")).lower(), entry_px, stop_px, target_px)
    raw_profit, basis = _compute_directional_max_profit(
        inst, sym_u, pl, entry_px, target_px, qty, risk, struct_rr
    )
    max_profit = round(max(0.0, raw_profit), 2)
    trade_rr = round(max_profit / risk, 1) if risk > 0 else round(struct_rr, 1)
    acct_1r = float(default_jdb_1r_usd or pl.get("default_risk_usd") or 0.0)
    if acct_1r > 0:
        max_r = round(max_profit / acct_1r, 1)
        risk_in_1r: float | None = round(risk / acct_1r, 2) if risk > 0 else None
        exceeds_1r = bool(risk > acct_1r * 1.02)
    else:
        max_r = trade_rr
        risk_in_1r = None
        exceeds_1r = False

    # Live 1x CME futures stop-risk & notional at current live price (catches price drift away from stop)
    live_fut_risk_1x_usd: float | None = None
    live_fut_risk_in_1r: float | None = None
    live_fut_exceeds_1r = False
    live_fut_micro: str | None = None
    live_fut_notional_usd: float | None = None
    if (
        sym_u in CME_FUTURES_SPECS
        and (inst in ("cme_micro_future", "cme_emini_future") or is_direct_future_symbol(sym_u))
        and live_px > 0
        and stop_px > 0
    ):
        spec = CME_FUTURES_SPECS[sym_u]
        is_emini = inst == "cme_emini_future"
        unit_mult = float(spec["ratio"]) if is_emini else 1.0
        pt_val = float(spec["micro_pt_val"]) * unit_mult
        px_mult = float(spec["price_mult"])
        live_fut_risk_1x_usd = round(abs(live_px - stop_px) * px_mult * pt_val, 2)
        live_fut_notional_usd = round(live_px * px_mult * pt_val, 0)
        live_fut_micro = str(spec["full"] if is_emini else spec["micro"])
        if acct_1r > 0:
            live_fut_risk_in_1r = round(live_fut_risk_1x_usd / acct_1r, 2)
            live_fut_exceeds_1r = bool(live_fut_risk_1x_usd > acct_1r * 1.02)

    roi_bp = round((max_profit / bp) * 100.0, 1) if bp > 0 else 0.0
    roi_risk = round((max_profit / risk) * 100.0, 1) if risk > 0 else 0.0
    roi_acct = round((max_profit / account_usd) * 100.0, 1) if account_usd > 0 else None
    acct_part = f" / +{roi_acct:.1f}% Acct" if roi_acct is not None else ""
    rr_part = f" ({trade_rr:.1f}x R/R)" if (acct_1r > 0 and abs(max_r - trade_rr) >= 0.2) else ""
    label = f"+{roi_bp:.1f}% on BP (+${max_profit:,.0f} · +{max_r:.1f}R{rr_part}{acct_part})" if max_profit > 0 else "—"

    out: SignalMaxReturnDict = {
        "max_return_usd": max_profit,
        "max_r": max_r,
        "trade_rr": trade_rr,
        "account_1r_usd": round(acct_1r, 2),
        "risk_in_1r": risk_in_1r,
        "exceeds_1r": exceeds_1r,
        "return_on_bp_pct": roi_bp,
        "return_on_risk_pct": roi_risk,
        "return_on_acct_pct": roi_acct,
        "risk_usd": round(risk, 2),
        "bp_usd": round(bp, 2),
        "instrument": inst,
        "basis": basis,
        "label": label,
    }
    if live_fut_risk_1x_usd is not None:
        out["live_fut_risk_1x_usd"] = live_fut_risk_1x_usd
        out["live_fut_risk_in_1r"] = live_fut_risk_in_1r
        out["live_fut_exceeds_1r"] = live_fut_exceeds_1r
        out["live_fut_micro"] = live_fut_micro
        out["live_fut_notional_usd"] = live_fut_notional_usd
    return out


def compute_signal_simulated_pnl(
    sig: SignalRecordDict | dict[str, Any],
    default_jdb_1r_usd: float = 0.0,
    max_return: SignalMaxReturnDict | dict[str, Any] | None = None,
) -> SignalSimPnlDict:
    """
    Simulate what the position's PnL (%, $, R) would be right now at `last_price`
    if the trader had entered exactly at the strategy's `trigger_price` using the
    recommended 1R instrument & size, plus normalized visual coordinates for the
    inline mini-chart on Entry Signal cards.
    """
    sleeve = str(sig.get("sleeve", "jdb")).lower()
    pl = sig.get("payload") or {}
    mr = max_return or compute_signal_max_return(sig, default_jdb_1r_usd=default_jdb_1r_usd)

    entry_px = float(sig.get("trigger_price") or 0.0)
    live_px = float(sig.get("last_price") or 0.0)
    stop_px = float(sig.get("stop_price") or 0.0)
    k1_px = float(sig.get("k1_price") or 0.0)
    target_px = float(sig.get("target_price") or 0.0)
    direction = str(sig.get("direction", "short")).lower()
    inst = str(mr.get("instrument") or ("option_5leg" if sleeve == "timeflies" else "option_spread"))
    qty = max(1, int(pl.get("recommended_qty") or pl.get("recommended_lots") or 1))
    bp = float(mr.get("bp_usd") or 0.0)
    risk = float(mr.get("risk_usd") or 0.0)

    if entry_px <= 0 or live_px <= 0:
        return {
            "available": False,
            "sim_pnl_usd": None,
            "sim_return_pct": None,
            "sim_r": None,
            "label": "—",
            "note": "Waiting for live price",
        }

    pos_sleeve: Literal["timeflies", "jdb", "mean_reversion"] = (
        "timeflies" if sleeve == "timeflies" else ("mean_reversion" if sleeve in ("mr", "mean_reversion") else "jdb")
    )
    pos_dir: Literal["long", "short", "neutral"] = (
        "short" if direction == "short" else ("neutral" if direction == "neutral" else "long")
    )
    syn_pos = Position(
        id="SIM",
        sleeve=pos_sleeve,
        symbol=str(sig.get("symbol", "")),
        category=str(sig.get("category", "")),
        instrument=inst,
        direction=pos_dir,
        qty=qty,
        buying_power_usd=bp,
        risk_usd=risk,
        entry_date=dt.date.today().isoformat(),
        status="open",
        entry_price=entry_px,
        stop_price=stop_px if stop_px > 0 else None,
        k1_price=k1_px if k1_px > 0 else None,
        target_price=target_px if target_px > 0 else None,
    )
    syn_quote = LiveQuote(
        symbol=syn_pos.symbol,
        price=live_px,
        day_high=live_px,
        day_low=live_px,
        prev_close=entry_px,
        change_pct=round(((live_px / entry_px) - 1.0) * 100.0, 2),
        market_state="REGULAR",
        as_of=dt.datetime.now().isoformat(timespec="seconds"),
    )
    mk = _estimate_open_unrealized(syn_pos, syn_quote)
    sim_pnl = mk.get("unrealized_pnl_usd")
    sim_pct = mk.get("unrealized_bp_pct")
    sim_r = mk.get("unrealized_r")

    if sleeve == "timeflies":
        lo_be = stop_px if stop_px > 0 else entry_px * 0.965
        hi_be = target_px if target_px > 0 else entry_px * 1.035
        span = max(1e-6, hi_be - lo_be)
        pad = span * 0.25
        vmin = lo_be - pad
        vmax = hi_be + pad
        spot_pos = max(0.0, min(100.0, ((live_px - vmin) / (vmax - vmin)) * 100.0))
        lo_pos = ((lo_be - vmin) / (vmax - vmin)) * 100.0
        hi_pos = ((hi_be - vmin) / (vmax - vmin)) * 100.0
        viz = {
            "kind": "timeflies_tent",
            "spot_pos_pct": round(spot_pos, 1),
            "lo_be_pos_pct": round(lo_pos, 1),
            "hi_be_pos_pct": round(hi_pos, 1),
            "inside_tent": lo_be <= live_px <= hi_be,
        }
    else:
        sign = 1.0 if direction == "long" else -1.0
        risk_span = sign * (entry_px - stop_px) if stop_px > 0 else 0.0
        reward_span = sign * (target_px - entry_px) if target_px > 0 else 0.0
        entry_pos = 18.0
        if risk_span > 1e-6 and reward_span > 1e-6:
            delta_live = sign * (live_px - entry_px)
            if delta_live <= 0:
                live_pos = max(0.0, entry_pos + (delta_live / risk_span) * entry_pos)
            else:
                live_pos = min(100.0, entry_pos + (delta_live / reward_span) * (100.0 - entry_pos))
            if k1_px > 0:
                delta_k1 = sign * (k1_px - entry_px)
                k1_pos: float | None = max(entry_pos, min(95.0, entry_pos + (delta_k1 / reward_span) * (100.0 - entry_pos)))
            else:
                k1_pos = None
        else:
            live_pos, k1_pos = entry_pos, None
        viz = {
            "kind": "jdb_payoff_track",
            "stop_pos_pct": 0.0,
            "entry_pos_pct": round(entry_pos, 1),
            "live_pos_pct": round(live_pos, 1),
            "k1_pos_pct": round(k1_pos, 1) if k1_pos is not None else None,
            "target_pos_pct": 100.0,
            "in_profit": (sim_pnl or 0.0) >= 0.0,
        }

    if sim_pnl is not None:
        pct_s = f"{sim_pct:+.1f}% on BP" if sim_pct is not None else ""
        usd_s = f"+${sim_pnl:,.0f}" if sim_pnl >= 0 else f"-${abs(sim_pnl):,.0f}"
        r_s = f" · {sim_r:+.2f}R" if sim_r is not None else ""
        lbl = f"{pct_s} ({usd_s}{r_s})".strip()
    else:
        lbl = "—"

    return {
        "available": sim_pnl is not None,
        "sim_pnl_usd": sim_pnl,
        "sim_return_pct": sim_pct,
        "sim_r": sim_r,
        "is_estimate": bool(mk.get("is_estimate", False)),
        "label": lbl,
        "note": mk.get("mark_note", ""),
        "viz": viz,
    }


def _days_since(date_str: str | None, today: dt.date) -> int:
    if not date_str:
        return 0
    try:
        return max(0, (today - dt.date.fromisoformat(date_str[:10])).days)
    except ValueError:
        return 0


def _pack_unrealized(
    live_px: float,
    upnl: float,
    risk: float,
    bp: float,
    move_pct: float,
    *,
    is_estimate: bool,
    mark_note: str,
) -> OpenUnrealizedDict:
    return {
        "live_price": live_px,
        "unrealized_pnl_usd": upnl,
        "unrealized_r": round(upnl / risk, 2) if risk > 0 else None,
        "unrealized_bp_pct": round((upnl / bp) * 100.0, 1) if bp > 0 else None,
        "underlying_move_pct": move_pct,
        "is_estimate": is_estimate,
        "mark_note": mark_note,
    }


def _mark_linear_shares(pos: Position, px: float, ep: float, sign: float, bp: float, risk: float, move_pct: float) -> OpenUnrealizedDict:
    from options_lab.app.discovery import currency_to_usd_rate, infer_exchange_and_currency

    exch = infer_exchange_and_currency(pos.symbol)
    div = float(exch.get("price_divisor", 1.0))
    ccy = str(exch.get("display_ccy", "USD"))
    fx_usd = currency_to_usd_rate(ccy)
    px_disp = px / div
    same_raw_scale = div > 1.0 and px_disp > 0 and ep > 0 and abs(math.log(ep / px)) < abs(math.log(ep / px_disp))
    ep_disp = (ep / div) if same_raw_scale else ep
    move_pct_disp = round(((px_disp / ep_disp) - 1.0) * 100.0, 2) if ep_disp > 0 else move_pct
    upnl = round(sign * (px_disp - ep_disp) * pos.qty * fx_usd, 2)
    note = "Exact linear mark" if ccy == "USD" else f"Linear mark ({ccy}->USD @ {fx_usd:.3f})"
    return _pack_unrealized(round(px_disp, 2), upnl, risk, bp, move_pct_disp, is_estimate=(ccy != "USD"), mark_note=note)


def _mark_cme_future(pos: Position, inst: str, px: float, ep: float, sign: float, bp: float, risk: float, move_pct: float) -> OpenUnrealizedDict | None:
    spec = CME_FUTURES_SPECS.get(pos.symbol.upper())
    if not spec:
        return None
    is_etf_scale = ep < (px * 2.5) and px < (ep * 2.5)
    mult = spec["price_mult"] if is_etf_scale else 1.0
    pt_val = spec["micro_pt_val"] * (spec["ratio"] if inst == "cme_emini_future" else 1.0)
    sym_lbl = spec["full"] if inst == "cme_emini_future" else spec["micro"]
    upnl = round(sign * (px - ep) * mult * pt_val * pos.qty, 2)
    return _pack_unrealized(px, upnl, risk, bp, move_pct, is_estimate=False, mark_note=f"CME {sym_lbl} mark")


def _mark_timeflies_tent(pos: Position, px: float, ep: float, bp: float, risk: float, move_pct: float, ref_day: dt.date) -> OpenUnrealizedDict:
    days_held = _days_since(pos.entry_date, ref_day)
    theta_frac = min(1.0, max(0.05, days_held / 6.0))
    tp_target = bp * 0.10 if bp > 0 else risk * 0.55
    sl_limit = risk if risk > 0 else bp * 0.18
    lo_be = float(pos.stop_price or (ep * 0.965))
    hi_be = float(pos.target_price or (ep * 1.035))
    mid_be = 0.5 * (lo_be + hi_be)
    half_w = max(0.005 * ep, 0.5 * (hi_be - lo_be))
    dist_ratio = abs(px - mid_be) / half_w
    if dist_ratio <= 1.0:
        est_pnl = tp_target * theta_frac * max(0.0, 1.0 - (dist_ratio ** 2) * 0.85)
    else:
        est_pnl = -min(sl_limit, (dist_ratio - 1.0) * sl_limit * 1.25)
    est_pnl = round(max(-bp if bp > 0 else -sl_limit, min(tp_target, est_pnl)), 2)
    return _pack_unrealized(px, est_pnl, risk, bp, move_pct, is_estimate=True, mark_note=f"Est. tent mark (spot {move_pct:+.2f}%)")


def _parse_spread_strikes_from_notes(notes: str, sign: float) -> tuple[float, float] | None:
    """Extract (k_long, k_short) from spread notes like 'Bear Put Spread 260P/240P' or '160P/120P'."""
    m = re.search(r"(\d+(?:\.\d+)?)\s*[CPcp]\s*/\s*(\d+(?:\.\d+)?)\s*[CPcp]", notes or "")
    if not m:
        return None
    a, b = float(m.group(1)), float(m.group(2))
    if a <= 0 or b <= 0 or abs(a - b) < 1e-6:
        return None
    if sign < 0:  # Bear Put debit spread: long higher strike, short lower strike
        return max(a, b), min(a, b)
    return min(a, b), max(a, b)


def _mark_option_spread_or_cake(pos: Position, inst: str, px: float, ep: float, sign: float, bp: float, risk: float, move_pct: float, ref_day: dt.date) -> OpenUnrealizedDict:
    # Guard against option-premium values accidentally stored in `entry_price` instead of underlying spot
    if inst == "option_spread" and ep > 0 and px > 0 and (ep < px * 0.15 or ep > px * 6.0):
        return {
            "live_price": px,
            "unrealized_pnl_usd": None,
            "unrealized_r": None,
            "unrealized_bp_pct": None,
            "underlying_move_pct": None,
            "is_estimate": False,
            "mark_note": "Entry price is not underlying spot — enable Flex Cost Basis & Unrealized PnL",
        }

    days_held = _days_since(pos.entry_date, ref_day)
    init_dte_days = 180.0
    rem_dte_days = max(7.0, 180.0 - days_held)
    if pos.exit_by_date:
        try:
            exp_d = dt.date.fromisoformat(pos.exit_by_date[:10])
            ent_d = dt.date.fromisoformat(pos.entry_date[:10]) if pos.entry_date else ref_day
            init_dte_days = float(max(14, (exp_d - ent_d).days))
            rem_dte_days = float(max(1, (exp_d - ref_day).days))
        except ValueError:
            pass
    t_entry = init_dte_days / 365.0
    t_now = rem_dte_days / 365.0
    opt_type: Literal["call", "put"] = "call" if sign > 0 else "put"

    parsed_strikes = _parse_spread_strikes_from_notes(pos.notes, sign) if inst == "option_spread" else None
    if parsed_strikes is not None:
        k_long, k_short = parsed_strikes
    else:
        k_long = ep
        k_short = float(pos.target_price) if (pos.target_price and pos.target_price > 0) else (ep * (1.20 if sign > 0 else 0.80))
        if (sign > 0 and k_short <= ep) or (sign < 0 and k_short >= ep):
            k_short = ep * (1.20 if sign > 0 else 0.80)

    v_entry = max(0.01, bs_price(ep, k_long, t_entry, 0.045, 0.30, opt_type) - bs_price(ep, k_short, t_entry, 0.045, 0.30, opt_type))
    v_now = max(0.0, bs_price(px, k_long, t_now, 0.045, 0.30, opt_type) - bs_price(px, k_short, t_now, 0.045, 0.30, opt_type))
    rel_chg = (v_now - v_entry) / v_entry

    if inst == "jdb_original":
        cake_pnl = sign * (px - ep) * quote_price_to_usd_multiplier(pos.symbol) * pos.qty
        cherry_cost = risk * (1.0 / 3.0)
        est_pnl = round(cake_pnl + max(-cherry_cost, cherry_cost * rel_chg), 2)
        note = f"Est. Cake+Cherry (spot {move_pct:+.2f}%)"
    else:
        max_width_rr = max(1.0, (abs(k_short - k_long) / v_entry) - 1.0)
        est_pnl = round(max(-risk, min(risk * max_width_rr, risk * rel_chg)), 2)
        note = f"Est. BS spread (spot {move_pct:+.2f}%)"
    return _pack_unrealized(px, est_pnl, risk, bp, move_pct, is_estimate=True, mark_note=note)


def _estimate_open_unrealized(
    pos: Position,
    quote: LiveQuote | None,
    today: dt.date | None = None,
    *,
    live_tws_pnl_usd: float | None = None,
    live_tws_source: str | None = None,
    live_tws_as_of: str | None = None,
) -> OpenUnrealizedDict:
    """
    Compute live unrealized PnL ($ and R-multiple) for any open position:
      - Live IBKR TWS mark when connected (`live_tws_pnl_usd`, tagged `ibkr_live` / `ibkr_delayed`).
      - Exact broker unrealized mark when synced via IBKR Flex (`broker_unrealized_pnl_usd`).
      - Exact live mark for `linear_shares` and `cme_micro_future`.
      - Conservative Black-Scholes / TimeFlies tent estimate (clearly tagged `is_estimate=True`)
        for `option_spread`, `jdb_original`, and `option_5leg`.
    """
    bp, risk = float(pos.buying_power_usd or 0.0), float(pos.risk_usd or 0.0)
    if live_tws_pnl_usd is not None:
        live_px = float(quote.price) if quote is not None else None
        ep_opt = float(pos.entry_price) if (pos.entry_price is not None and pos.entry_price > 0) else None
        mv_pct = round(((live_px / ep_opt) - 1.0) * 100.0, 2) if (live_px is not None and ep_opt is not None) else None
        upnl = round(float(live_tws_pnl_usd), 2)
        src = live_tws_source or "ibkr_live"
        lbl = "LIVE IBKR TWS mark" if src == "ibkr_live" else "DELAYED IBKR TWS mark"
        if live_tws_as_of:
            lbl = f"{lbl} ({live_tws_as_of})"
        return {
            "live_price": live_px,
            "unrealized_pnl_usd": upnl,
            "unrealized_r": round(upnl / risk, 2) if risk > 0 else None,
            "unrealized_bp_pct": round((upnl / bp) * 100.0, 1) if bp > 0 else None,
            "underlying_move_pct": mv_pct,
            "is_estimate": False,
            "mark_note": lbl,
            "pricing_source": src,
        }

    if pos.broker_unrealized_pnl_usd is not None:
        live_px = float(quote.price) if quote is not None else None
        ep_opt = float(pos.entry_price) if (pos.entry_price is not None and pos.entry_price > 0) else None
        mv_pct = round(((live_px / ep_opt) - 1.0) * 100.0, 2) if (live_px is not None and ep_opt is not None) else None
        upnl = round(float(pos.broker_unrealized_pnl_usd), 2)
        note = f"IBKR Flex mark ({pos.broker_mark_as_of})" if pos.broker_mark_as_of else "IBKR Flex mark"
        return {
            "live_price": live_px,
            "unrealized_pnl_usd": upnl,
            "unrealized_r": round(upnl / risk, 2) if risk > 0 else None,
            "unrealized_bp_pct": round((upnl / bp) * 100.0, 1) if bp > 0 else None,
            "underlying_move_pct": mv_pct,
            "is_estimate": False,
            "mark_note": note,
            "pricing_source": "ibkr_flex",
        }

    if quote is None or pos.entry_price is None or pos.entry_price <= 0:
        return {
            "live_price": quote.price if quote else None,
            "unrealized_pnl_usd": None,
            "unrealized_r": None,
            "unrealized_bp_pct": None,
            "underlying_move_pct": None,
            "is_estimate": False,
            "mark_note": "No live mark",
        }

    ref_day = today or to_ny_time().date()
    px, ep = float(quote.price), float(pos.entry_price)
    move_pct = round(((px / ep) - 1.0) * 100.0, 2)
    sign = 1.0 if pos.direction == "long" else (-1.0 if pos.direction == "short" else 0.0)
    inst = pos.instrument.lower()

    if inst in ("linear_shares", "shares", "stock", "etf_ucits"):
        return _mark_linear_shares(pos, px, ep, sign, bp, risk, move_pct)
    if inst in ("cme_micro_future", "cme_emini_future"):
        fut_res = _mark_cme_future(pos, inst, px, ep, sign, bp, risk, move_pct)
        if fut_res is not None:
            return fut_res
    if inst == "option_5leg" or pos.sleeve == "timeflies":
        return _mark_timeflies_tent(pos, px, ep, bp, risk, move_pct, ref_day)
    if inst in ("option_spread", "jdb_original") and sign != 0.0 and risk > 0:
        return _mark_option_spread_or_cake(pos, inst, px, ep, sign, bp, risk, move_pct, ref_day)

    return {
        "live_price": px,
        "unrealized_pnl_usd": None,
        "unrealized_r": None,
        "unrealized_bp_pct": None,
        "underlying_move_pct": move_pct,
        "is_estimate": False,
        "mark_note": f"Spot {move_pct:+.2f}% (mark in broker)",
    }


def _estimate_open_max_potential(pos: Position) -> OpenMaxPotentialDict:
    """Compute maximum potential profit ($), % ROI on BP, and Max R/R for an open held position."""
    bp = float(pos.buying_power_usd or 0.0)
    risk = float(pos.risk_usd or 0.0)
    qty = max(1, int(pos.qty or 1))
    inst = (pos.instrument or "").lower()
    ep = float(pos.entry_price or 0.0)
    tp = float(pos.target_price or 0.0)
    max_profit: float | None = None
    note = ""

    if inst == "option_5leg" or pos.sleeve == "timeflies":
        if bp > 0:
            max_profit = round(bp * 0.10, 2)
            note = "+10% BP target"
    elif inst == "option_spread":
        m = re.search(r"(\d+(?:\.\d+)?)\s*[CPcp]?\s*/\s*(\d+(?:\.\d+)?)\s*[CPcp]?", pos.notes or "")
        if m:
            k1, k2 = float(m.group(1)), float(m.group(2))
            width = abs(k1 - k2)
            if width > 0:
                debit = risk if risk > 0 else bp
                max_val = width * 100.0 * qty
                max_profit = round(max(0.0, max_val - debit), 2)
                note = f"{width:g}pt spread width"
        if max_profit is None and ep > 0 and tp > 0:
            width = abs(tp - ep)
            debit = risk if risk > 0 else bp
            max_profit = round(max(0.0, width * 100.0 * qty - debit), 2)
            note = "Target width est."
    elif inst in ("cme_micro_future", "cme_emini_future") and ep > 0 and tp > 0:
        spec = CME_FUTURES_SPECS.get(pos.symbol.upper())
        if spec:
            is_etf_scale = ep < (tp * 2.5) and tp < (ep * 2.5)
            mult = spec["price_mult"] if is_etf_scale else 1.0
            pt_val = spec["micro_pt_val"] * (spec["ratio"] if inst == "cme_emini_future" else 1.0)
            max_profit = round(abs(tp - ep) * mult * pt_val * qty, 2)
            note = f"To target {tp:g}"
    elif inst in ("linear_shares", "shares", "stock", "jdb_original") and ep > 0 and tp > 0:
        px_usd_mult = quote_price_to_usd_multiplier(pos.symbol)
        max_profit = round(abs(tp - ep) * px_usd_mult * qty, 2)
        note = f"To target {tp:g}"

    if max_profit is None or max_profit <= 0:
        return {"max_profit_usd": None, "max_rr": None, "max_return_bp_pct": None, "max_potential_note": "Set target or strikes"}

    denom_risk = risk if risk > 0 else bp
    denom_bp = bp if bp > 0 else risk
    max_rr = round(max_profit / denom_risk, 1) if denom_risk > 0 else None
    max_bp_pct = round((max_profit / denom_bp) * 100.0, 1) if denom_bp > 0 else None
    return {
        "max_profit_usd": max_profit,
        "max_rr": max_rr,
        "max_return_bp_pct": max_bp_pct,
        "max_potential_note": note,
    }


def _compute_open_dte(pos: Position, today: dt.date | None = None) -> OpenDteDict:
    """Compute live Days to Expiration (DTE) for open option positions."""
    inst = (pos.instrument or "").lower()
    if inst not in ("option_spread", "option_5leg", "jdb_original") and pos.sleeve != "timeflies":
        return {"dte": None, "days_to_exit": None, "dte_label": None}

    ref_day = today or to_ny_time().date()
    dte: int | None = None
    days_to_exit: int | None = None

    if inst == "option_5leg" or pos.sleeve == "timeflies":
        m_iso = re.search(r"(20\d{2}-\d{2}-\d{2})", pos.notes or "")
        if m_iso:
            try:
                front_exp = dt.date.fromisoformat(m_iso.group(1))
                dte = max(0, (front_exp - ref_day).days)
            except ValueError:
                pass
        if pos.exit_by_date:
            try:
                ex_d = dt.date.fromisoformat(pos.exit_by_date[:10])
                days_to_exit = (ex_d - ref_day).days
                if dte is None:
                    dte = max(0, days_to_exit + 2)
            except ValueError:
                pass
        if dte is None:
            dte = max(0, 8 - _days_since(pos.entry_date, ref_day))
        lbl = f"{dte}d DTE" + (
            f" · Exit {days_to_exit}d"
            if days_to_exit is not None and days_to_exit > 0
            else (" · EXIT NOW" if days_to_exit is not None and days_to_exit <= 0 else "")
        )
        return {"dte": dte, "days_to_exit": days_to_exit, "dte_label": lbl}

    if pos.exit_by_date:
        try:
            dte = max(0, (dt.date.fromisoformat(pos.exit_by_date[:10]) - ref_day).days)
        except ValueError:
            pass
    if dte is None:
        m = re.search(r"~?\s*(\d{1,3})\s*(?:d\b|dte\b)", pos.notes or "", re.IGNORECASE)
        init_dte = int(m.group(1)) if m else (365 if inst == "jdb_original" else 180)
        dte = max(0, init_dte - _days_since(pos.entry_date, ref_day))
    return {"dte": dte, "days_to_exit": None, "dte_label": f"{dte}d DTE"}


def _evaluate_quick_tp_50(
    pos: Position,
    unrealized_pnl_usd: float | None,
    unrealized_bp_pct: float | None,
    today: dt.date | None = None,
) -> QuickTP50Dict:
    """Quick Take-Profit 50% Rule: suggest closing early when >50% DTE remains and >=+50% BP is reached."""
    ref_day = today or to_ny_time().date()
    bp = float(pos.buying_power_usd or 0.0)
    if bp <= 0 or pos.sleeve == "timeflies":
        return {"eligible": False, "triggered": False, "badge": None, "note": ""}

    initial_dte: int | None = None
    remaining_dte: int | None = None
    if pos.exit_by_date:
        try:
            exp_d = dt.date.fromisoformat(pos.exit_by_date[:10])
            ent_d = dt.date.fromisoformat(pos.entry_date[:10]) if pos.entry_date else ref_day
            initial_dte = max(1, (exp_d - ent_d).days)
            remaining_dte = max(0, (exp_d - ref_day).days)
        except ValueError:
            pass
    if initial_dte is None:
        m = re.search(r"~?\s*(\d{1,3})\s*(?:d\b|dte\b)", pos.notes or "", re.IGNORECASE)
        if m:
            initial_dte = max(1, int(m.group(1)))
        elif (pos.instrument or "").lower() in ("option_spread", "jdb_original"):
            initial_dte = 180
        if initial_dte is not None:
            days_held = _days_since(pos.entry_date, ref_day)
            remaining_dte = max(0, initial_dte - days_held)

    if initial_dte is None or remaining_dte is None:
        return {"eligible": False, "triggered": False, "badge": None, "note": ""}

    time_rem_pct = round((remaining_dte / initial_dte) * 100.0, 1)
    more_than_half_left = remaining_dte > (initial_dte / 2.0)
    target_usd = round(bp * 0.50, 2)
    hit_50_bp = (unrealized_bp_pct is not None and unrealized_bp_pct >= 50.0) or (
        unrealized_pnl_usd is not None and unrealized_pnl_usd >= target_usd
    )
    triggered = bool(more_than_half_left and hit_50_bp)

    if triggered:
        note = (
            f"Quick TP hit: +{unrealized_bp_pct:.1f}% on BP (>=50%) with "
            f"{remaining_dte}d/{initial_dte}d ({time_rem_pct:.0f}%) DTE left — suggest closing!"
        )
        badge = "SUGGEST CLOSE · 50% TP"
    else:
        note = f"Quick TP +50% BP (${target_usd:,.0f}) · {remaining_dte}d/{initial_dte}d left"
        badge = None

    return {
        "eligible": True,
        "triggered": triggered,
        "target_usd": target_usd,
        "target_bp_pct": 50.0,
        "initial_dte": initial_dte,
        "remaining_dte": remaining_dte,
        "time_remaining_pct": time_rem_pct,
        "more_than_half_time_left": more_than_half_left,
        "badge": badge,
        "note": note,
    }
