"""
Performance Journal, Live Unrealized PnL Engine & EU Tax CSV Exporter.

Computes real-time mark-to-market PnL on open linear/futures positions, closed-trade
win rate / Profit Factor / Avg R / Max Drawdown, TimeFlies vs. JDB attribution,
cumulative realized equity curve, and clean CSV export for tax reporting.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import re
from typing import Any, Literal

from options_lab.app.market_feed import LiveQuote
from options_lab.core.instruments import CME_FUTURES_SPECS
from options_lab.core.pricing import black_scholes_price as bs_price
from options_lab.portfolio.positions import Position


def compute_signal_max_return(
    sig: dict[str, Any],
    default_jdb_1r_usd: float = 0.0,
    account_usd: float = 0.0,
) -> dict[str, Any]:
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

    # 1. TimeFlies 5-leg weekly income: +10% BP profit target (hard exit at TP or 2 DTE)
    if sleeve == "timeflies":
        tp_usd = float(pl.get("profit_target_usd") or round(bp * 0.10, 2))
        max_r = round(tp_usd / risk, 2) if risk > 0 else 0.0
        roi_bp = round((tp_usd / bp) * 100.0, 1) if bp > 0 else 0.0
        roi_acct = round((tp_usd / account_usd) * 100.0, 2) if account_usd > 0 else None
        acct_part = f" / +{roi_acct:.2f}% Acct" if roi_acct is not None else ""
        return {
            "max_return_usd": round(tp_usd, 2),
            "max_r": max_r,
            "return_on_bp_pct": roi_bp,
            "return_on_risk_pct": round((tp_usd / risk) * 100.0, 1) if risk > 0 else 0.0,
            "return_on_acct_pct": roi_acct,
            "risk_usd": round(risk, 2),
            "bp_usd": round(bp, 2),
            "instrument": inst,
            "basis": "+10% BP target (2-DTE exit)",
            "label": f"+{roi_bp:.1f}% on BP (+${tp_usd:,.0f} · +{max_r:.2f}R{acct_part})",
        }

    # 2. JDB Directional (Tier 1 / Tier 2 / Possible)
    direction = str(sig.get("direction", "short")).lower()
    entry_px = float(sig.get("trigger_price") or sig.get("last_price") or 0.0)
    stop_px = float(sig.get("stop_price") or 0.0)
    target_px = float(sig.get("target_price") or 0.0)
    symbol = str(sig.get("symbol", "")).upper()

    # Exact linear R/R from entry -> target vs entry -> stop
    struct_rr = 0.0
    if entry_px > 0 and stop_px > 0 and target_px > 0:
        if direction == "long" and entry_px > stop_px and target_px > entry_px:
            struct_rr = (target_px - entry_px) / (entry_px - stop_px)
        elif direction == "short" and stop_px > entry_px and entry_px > target_px:
            struct_rr = (entry_px - target_px) / (stop_px - entry_px)

    stored_max_profit = pl.get("recommended_max_profit_usd")
    max_profit: float = 0.0
    basis = "Target payoff"

    if stored_max_profit is not None and float(stored_max_profit) > 0:
        max_profit = float(stored_max_profit)
        basis = "Exact instrument target payoff"
    elif inst == "cme_emini_future" and symbol in CME_FUTURES_SPECS and entry_px > 0 and target_px > 0:
        spec = CME_FUTURES_SPECS[symbol]
        pts = abs(target_px - entry_px) * float(spec["price_mult"])
        max_profit = pts * float(spec["micro_pt_val"]) * float(spec["ratio"]) * qty
        basis = f"{qty}x {spec['full']} (E-Mini) to target"
    elif inst == "cme_micro_future" and symbol in CME_FUTURES_SPECS and entry_px > 0 and target_px > 0:
        spec = CME_FUTURES_SPECS[symbol]
        pts = abs(target_px - entry_px) * float(spec["price_mult"])
        max_profit = pts * float(spec["micro_pt_val"]) * qty
        basis = f"{qty}x {spec['micro']} to target"
    elif inst in ("linear_shares", "shares") and entry_px > 0 and target_px > 0:
        max_profit = abs(target_px - entry_px) * qty
        basis = f"{qty} sh to target"
    else:
        rr_est = float(pl.get("est_spread_rr") or pl.get("staged_rr") or pl.get("live_rr") or pl.get("expected_rr") or struct_rr or 0.0)
        if rr_est > 0 and risk > 0:
            max_profit = risk * rr_est
            basis = f"Est. {rr_est:.1f}x R/R on ${risk:,.0f} risk"

    max_profit = round(max(0.0, max_profit), 2)
    max_r = round(max_profit / risk, 1) if risk > 0 else round(struct_rr, 1)
    roi_bp = round((max_profit / bp) * 100.0, 1) if bp > 0 else 0.0
    roi_risk = round((max_profit / risk) * 100.0, 1) if risk > 0 else 0.0
    roi_acct = round((max_profit / account_usd) * 100.0, 1) if account_usd > 0 else None
    acct_part = f" / +{roi_acct:.1f}% Acct" if roi_acct is not None else ""
    label = f"+{roi_bp:.1f}% on BP (+${max_profit:,.0f} · +{max_r:.1f}R{acct_part})" if max_profit > 0 else "—"

    return {
        "max_return_usd": max_profit,
        "max_r": max_r,
        "return_on_bp_pct": roi_bp,
        "return_on_risk_pct": roi_risk,
        "return_on_acct_pct": roi_acct,
        "risk_usd": round(risk, 2),
        "bp_usd": round(bp, 2),
        "instrument": inst,
        "basis": basis,
        "label": label,
    }


def compute_signal_simulated_pnl(
    sig: dict[str, Any],
    default_jdb_1r_usd: float = 0.0,
    max_return: dict[str, Any] | None = None,
) -> dict[str, Any]:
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

    # Normalized 0..100 visual coordinates for the inline card mini-chart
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
        # Piecewise visual track: 0%..18% = Risk zone (SL -> Entry), 18%..100% = Reward zone (Entry -> Target)
        # Prevents high-R/R (1:10+) setups from squishing the SL -> Entry zone into an unreadable sliver.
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
                k1_pos = max(entry_pos, min(95.0, entry_pos + (delta_k1 / reward_span) * (100.0 - entry_pos)))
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


def _estimate_open_unrealized(
    pos: Position,
    quote: LiveQuote | None,
    today: dt.date | None = None,
) -> dict[str, Any]:
    """
    Compute live unrealized PnL ($ and R-multiple) for any open position:
      - Exact live mark for `linear_shares` and `cme_micro_future`.
      - Conservative Black-Scholes / TimeFlies tent estimate (clearly tagged `is_estimate=True`)
        for `option_spread`, `jdb_original`, and `option_5leg`.
    """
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

    ref_day = today or dt.date.today()
    px = float(quote.price)
    ep = float(pos.entry_price)
    move_pct = round(((px / ep) - 1.0) * 100.0, 2)
    sign = 1.0 if pos.direction == "long" else (-1.0 if pos.direction == "short" else 0.0)
    bp = float(pos.buying_power_usd or 0.0)
    risk = float(pos.risk_usd or 0.0)
    inst = pos.instrument.lower()

    if inst in ("linear_shares", "shares", "stock"):
        from options_lab.app.discovery import currency_to_usd_rate, infer_exchange_and_currency

        exch = infer_exchange_and_currency(pos.symbol)
        div = float(exch.get("price_divisor", 1.0))
        ccy = str(exch.get("display_ccy", "USD"))
        fx_usd = currency_to_usd_rate(ccy)
        # Convert LSE pence (GBp) -> GBP cleanly; detect if user logged entry_price in GBP while Yahoo quote is GBp
        px_disp = px / div
        ep_disp = ep / div if (div > 1.0 and ep > px_disp * 15.0) else ep
        move_pct_disp = round(((px_disp / ep_disp) - 1.0) * 100.0, 2) if ep_disp > 0 else move_pct
        upnl_local = sign * (px_disp - ep_disp) * pos.qty
        upnl = round(upnl_local * fx_usd, 2)
        ur = round(upnl / risk, 2) if risk > 0 else None
        ubp = round((upnl / bp) * 100.0, 1) if bp > 0 else None
        note = "Exact linear mark" if ccy == "USD" else f"Linear mark ({ccy}->{ 'USD' } @ {fx_usd:.3f})"
        return {
            "live_price": round(px_disp, 2), "unrealized_pnl_usd": upnl, "unrealized_r": ur,
            "unrealized_bp_pct": ubp, "underlying_move_pct": move_pct_disp,
            "is_estimate": ccy != "USD", "mark_note": note,
        }

    if inst in ("cme_micro_future", "cme_emini_future"):
        spec = CME_FUTURES_SPECS.get(pos.symbol.upper())
        if spec:
            is_etf_scale = ep < (px * 2.5) and px < (ep * 2.5)
            mult = spec["price_mult"] if is_etf_scale else 1.0
            pts_diff = sign * (px - ep) * mult
            pt_val = spec["micro_pt_val"] * (spec["ratio"] if inst == "cme_emini_future" else 1.0)
            sym_lbl = spec["full"] if inst == "cme_emini_future" else spec["micro"]
            upnl = round(pts_diff * pt_val * pos.qty, 2)
            ur = round(upnl / risk, 2) if risk > 0 else None
            ubp = round((upnl / bp) * 100.0, 1) if bp > 0 else None
            return {
                "live_price": px, "unrealized_pnl_usd": upnl, "unrealized_r": ur,
                "unrealized_bp_pct": ubp, "underlying_move_pct": move_pct,
                "is_estimate": False, "mark_note": f"CME {sym_lbl} mark",
            }

    # TimeFlies 5-leg weekly tent estimate (based on elapsed theta days & spot vs 2-DTE breakevens)
    if inst == "option_5leg" or pos.sleeve == "timeflies":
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
            # Inside the 2-DTE tent: theta accrual decays smoothly toward +10% TP, tapered near edges
            edge_damp = max(0.0, 1.0 - (dist_ratio ** 2) * 0.85)
            est_pnl = tp_target * theta_frac * edge_damp
        else:
            # Outside 2-DTE breakevens: directional loss capped at SL/BP
            est_pnl = -min(sl_limit, (dist_ratio - 1.0) * sl_limit * 1.25)
        est_pnl = round(max(-bp if bp > 0 else -sl_limit, min(tp_target, est_pnl)), 2)
        ur = round(est_pnl / risk, 2) if risk > 0 else None
        ubp = round((est_pnl / bp) * 100.0, 1) if bp > 0 else None
        return {
            "live_price": px, "unrealized_pnl_usd": est_pnl, "unrealized_r": ur,
            "unrealized_bp_pct": ubp, "underlying_move_pct": move_pct,
            "is_estimate": True, "mark_note": f"Est. tent mark (spot {move_pct:+.2f}%)",
        }

    # JDB Vertical Debit Spread / Original Cake+Cherry Black-Scholes mark-to-market estimate
    if inst in ("option_spread", "jdb_original") and sign != 0.0 and risk > 0:
        days_held = _days_since(pos.entry_date, ref_day)
        t_entry = 180.0 / 365.0
        t_now = max(7.0 / 365.0, (180.0 - days_held) / 365.0)
        sigma = 0.30
        r_rate = 0.045
        opt_type: Literal["call", "put"] = "call" if sign > 0 else "put"
        k_long = ep
        k_short = float(pos.target_price) if (pos.target_price and pos.target_price > 0) else (ep * (1.20 if sign > 0 else 0.80))
        if (sign > 0 and k_short <= k_long) or (sign < 0 and k_short >= k_long):
            k_short = ep * (1.20 if sign > 0 else 0.80)

        v_entry = max(0.01, bs_price(ep, k_long, t_entry, r_rate, sigma, opt_type) - bs_price(ep, k_short, t_entry, r_rate, sigma, opt_type))
        v_now = max(0.0, bs_price(px, k_long, t_now, r_rate, sigma, opt_type) - bs_price(px, k_short, t_now, r_rate, sigma, opt_type))
        rel_chg = (v_now - v_entry) / v_entry

        if inst == "jdb_original":
            # 2/3 linear cake shares + 1/3 cherry option convexity
            cake_pnl = sign * (px - ep) * pos.qty
            cherry_cost = risk * (1.0 / 3.0)
            cherry_pnl = max(-cherry_cost, cherry_cost * rel_chg)
            est_pnl = round(cake_pnl + cherry_pnl, 2)
            note = f"Est. Cake+Cherry (spot {move_pct:+.2f}%)"
        else:
            # Spread debit paid ~= risk_usd; scale BS relative change to logged debit
            max_width_rr = max(1.0, (abs(k_short - k_long) / v_entry) - 1.0)
            est_pnl = round(max(-risk, min(risk * max_width_rr, risk * rel_chg)), 2)
            note = f"Est. BS spread (spot {move_pct:+.2f}%)"

        ur = round(est_pnl / risk, 2) if risk > 0 else None
        ubp = round((est_pnl / bp) * 100.0, 1) if bp > 0 else None
        return {
            "live_price": px, "unrealized_pnl_usd": est_pnl, "unrealized_r": ur,
            "unrealized_bp_pct": ubp, "underlying_move_pct": move_pct,
            "is_estimate": True, "mark_note": note,
        }

    return {
        "live_price": px,
        "unrealized_pnl_usd": None,
        "unrealized_r": None,
        "unrealized_bp_pct": None,
        "underlying_move_pct": move_pct,
        "is_estimate": False,
        "mark_note": f"Spot {move_pct:+.2f}% (mark in broker)",
    }


def _estimate_open_max_potential(pos: Position) -> dict[str, Any]:
    """
    Compute maximum potential profit ($), % ROI on BP, and Max R/R for an open held position:
      - Vertical option spreads: parses strike width from notes (e.g. `600P/540P`, `240P/260P`, `80C/100C`)
        when present, else falls back to `abs(target_price - entry_price)`.
      - CME Micro / E-Mini Futures & Linear Shares: exact payoff from `entry_price -> target_price`.
      - TimeFlies 5-leg: `+10%` BP profit target vs `-18%` SL risk.
    """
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
        # Parse explicit strike pair from notes like `600P/540P`, `240P/260P`, `160/120`, `85C/105C`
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
        max_profit = round(abs(tp - ep) * qty, 2)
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


def _compute_open_dte(pos: Position, today: dt.date | None = None) -> dict[str, Any]:
    """Compute live Days to Expiration (DTE) for open option positions (spreads, 5-leg TimeFlies, JDB Original)."""
    inst = (pos.instrument or "").lower()
    if inst not in ("option_spread", "option_5leg", "jdb_original") and pos.sleeve != "timeflies":
        return {"dte": None, "days_to_exit": None, "dte_label": None}

    ref_day = today or dt.date.today()
    dte: int | None = None
    days_to_exit: int | None = None

    if inst == "option_5leg" or pos.sleeve == "timeflies":
        # Check explicit ISO front expiry in notes (e.g. `2026-12-24 251P`)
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
        lbl = f"{dte}d DTE" + (f" · Exit {days_to_exit}d" if days_to_exit is not None and days_to_exit > 0 else (" · EXIT NOW" if days_to_exit is not None and days_to_exit <= 0 else ""))
        return {"dte": dte, "days_to_exit": days_to_exit, "dte_label": lbl}

    # JDB option_spread / jdb_original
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
) -> dict[str, Any]:
    """
    Quick Take-Profit 50% Rule for held positions:
    When remaining time to expiration is > 50% of initial DTE AND unrealized profit reaches
    >= +50% of Buying Power (BP), suggest closing the position early to lock in fast gains.
    """
    ref_day = today or dt.date.today()
    bp = float(pos.buying_power_usd or 0.0)
    if bp <= 0 or pos.sleeve == "timeflies":
        return {"eligible": False, "triggered": False, "badge": None, "note": ""}

    # Determine initial_dte & remaining_dte from exit_by_date or `~185d` / `123 DTE` in notes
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


def compute_portfolio_analytics(
    positions: list[Position],
    live_quotes: dict[str, LiveQuote],
    initial_capital: float = 20_000.0,
) -> dict[str, Any]:
    """Compute open unrealized marks + closed-trade journal metrics & realized equity curve."""
    open_pos = [p for p in positions if p.status == "open"]
    closed_pos = sorted(
        [p for p in positions if p.status == "closed"],
        key=lambda p: (p.exit_date or p.entry_date, p.id),
    )

    open_marks: dict[str, dict[str, Any]] = {}
    total_unrealized = 0.0
    total_open_risk = 0.0
    total_open_bp = 0.0
    has_any_unrealized = False
    has_estimated_marks = False
    by_sleeve: dict[str, dict[str, Any]] = {
        "timeflies": {"trades": 0, "wins": 0, "pnl": 0.0, "open_count": 0, "open_risk_usd": 0.0, "open_bp_usd": 0.0, "unrealized_pnl_usd": 0.0},
        "jdb": {"trades": 0, "wins": 0, "pnl": 0.0, "open_count": 0, "open_risk_usd": 0.0, "open_bp_usd": 0.0, "unrealized_pnl_usd": 0.0},
        "mean_reversion": {"trades": 0, "wins": 0, "pnl": 0.0, "open_count": 0, "open_risk_usd": 0.0, "open_bp_usd": 0.0, "unrealized_pnl_usd": 0.0},
    }
    for p in open_pos:
        mk = _estimate_open_unrealized(p, live_quotes.get(p.symbol.upper()))
        mk.update(_estimate_open_max_potential(p))
        mk.update(_compute_open_dte(p))
        mk["quick_tp_50"] = _evaluate_quick_tp_50(p, mk.get("unrealized_pnl_usd"), mk.get("unrealized_bp_pct"))
        open_marks[p.id] = mk
        r_u = float(p.risk_usd or 0.0)
        bp_u = float(p.buying_power_usd or p.risk_usd or 0.0)
        total_open_risk += r_u
        total_open_bp += bp_u
        slv_o = by_sleeve.setdefault(
            p.sleeve,
            {"trades": 0, "wins": 0, "pnl": 0.0, "open_count": 0, "open_risk_usd": 0.0, "open_bp_usd": 0.0, "unrealized_pnl_usd": 0.0},
        )
        slv_o["open_count"] += 1
        slv_o["open_risk_usd"] = round(slv_o["open_risk_usd"] + r_u, 2)
        slv_o["open_bp_usd"] = round(slv_o["open_bp_usd"] + bp_u, 2)
        if mk["unrealized_pnl_usd"] is not None:
            total_unrealized += mk["unrealized_pnl_usd"]
            slv_o["unrealized_pnl_usd"] = round(slv_o["unrealized_pnl_usd"] + mk["unrealized_pnl_usd"], 2)
            has_any_unrealized = True
            if mk.get("is_estimate"):
                has_estimated_marks = True

    # Closed-trade statistics & equity curve (D3: breakeven == 0 is NOT counted as a loss!)
    wins: list[float] = []
    losses: list[float] = []
    breakevens = 0
    r_vals: list[float] = []
    equity = initial_capital
    peak = equity
    max_dd_usd = 0.0
    curve: list[dict[str, Any]] = [{"date": "Start", "id": "INIT", "symbol": "INIT", "pnl": 0.0, "equity": round(equity, 2)}]
    closed_rows: list[dict[str, Any]] = []

    for p in closed_pos:
        pnl = float(p.realized_pnl_usd or 0.0)
        r_mult = round(pnl / p.risk_usd, 2) if p.risk_usd > 0 else 0.0
        r_vals.append(r_mult)
        if pnl > 0:
            wins.append(pnl)
        elif pnl < 0:
            losses.append(pnl)
        else:
            breakevens += 1

        slv = by_sleeve.setdefault(
            p.sleeve,
            {"trades": 0, "wins": 0, "pnl": 0.0, "open_count": 0, "open_risk_usd": 0.0, "open_bp_usd": 0.0, "unrealized_pnl_usd": 0.0},
        )
        slv["trades"] += 1
        if pnl > 0:
            slv["wins"] += 1
        slv["pnl"] = round(slv["pnl"] + pnl, 2)

        equity += pnl
        peak = max(peak, equity)
        max_dd_usd = max(max_dd_usd, peak - equity)
        curve.append(
            {
                "date": p.exit_date or p.entry_date,
                "id": p.id,
                "symbol": p.symbol,
                "pnl": round(pnl, 2),
                "equity": round(equity, 2),
            }
        )
        closed_rows.append(
            {
                "id": p.id,
                "sleeve": p.sleeve,
                "symbol": p.symbol,
                "category": p.category,
                "instrument": p.instrument,
                "direction": p.direction,
                "qty": p.qty,
                "entry_date": p.entry_date,
                "exit_date": p.exit_date or "",
                "risk_usd": p.risk_usd,
                "buying_power_usd": p.buying_power_usd,
                "realized_pnl_usd": round(pnl, 2),
                "return_pct": round((pnl / (p.buying_power_usd if p.buying_power_usd > 0 else p.risk_usd)) * 100.0, 1)
                if (p.buying_power_usd > 0 or p.risk_usd > 0)
                else 0.0,
                "r_multiple": r_mult,
                "notes": p.notes,
            }
        )

    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    pf = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (99.9 if gross_profit > 0 else 0.0)
    win_rate = round((len(wins) / len(closed_pos)) * 100.0, 1) if closed_pos else 0.0
    avg_r = round(sum(r_vals) / len(r_vals), 2) if r_vals else 0.0
    total_realized = round(sum(wins) + sum(losses), 2)

    total_unrl_r = round(total_unrealized / total_open_risk, 2) if (has_any_unrealized and total_open_risk > 0) else None
    total_unrl_pct = round((total_unrealized / total_open_bp) * 100.0, 2) if (has_any_unrealized and total_open_bp > 0) else None
    total_realized_pct = round((total_realized / initial_capital) * 100.0, 2) if initial_capital > 0 else 0.0

    return {
        "open_marks": open_marks,
        "total_unrealized_pnl_usd": round(total_unrealized, 2) if has_any_unrealized else None,
        "total_unrealized_pct": total_unrl_pct,
        "total_unrealized_r": total_unrl_r,
        "has_estimated_marks": has_estimated_marks,
        "closed_count": len(closed_pos),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": win_rate,
        "total_realized_pnl_usd": total_realized,
        "total_realized_return_pct": total_realized_pct,
        "profit_factor": pf,
        "avg_r": avg_r,
        "max_drawdown_usd": round(max_dd_usd, 2),
        "by_sleeve": by_sleeve,
        "equity_curve": curve,
        "closed_trades": list(reversed(closed_rows)),
    }


EQUITY_BETA_CATEGORIES: frozenset[str] = frozenset(
    {
        "US_Indices",
        "EU_Global_Indices",
        "HighBeta_Momentum",
        "MegaCap_Growth",
        "Quality_Multiple_Risk",
        "Sectors_Macro",
        "Semiconductors_AI",
    }
)
DEFAULT_DIRECTIONAL_CAP_PCT = 0.06  # 6.0% max same-direction correlated equity risk


NON_EQUITY_CATEGORIES: frozenset[str] = frozenset(
    {
        "Bonds_Commodities_FX",
        "TimeFlies_Income",
        "Bonds",
        "Commodities",
        "FX",
        "Metals",
        "Rates",
    }
)


def _is_equity_beta_category(category: str) -> bool:
    c = (category or "").strip()
    if not c or c in NON_EQUITY_CATEGORIES:
        return False
    low = c.lower()
    if any(k in low for k in ("bond", "treasury", "rate", "commodit", "metal", "gold", "fx", "currency", "timeflies")):
        return False
    return True


def compute_directional_exposure(
    positions: list[Position],
    jdb_capital: float,
    directional_cap_pct: float = DEFAULT_DIRECTIONAL_CAP_PCT,
) -> dict[str, Any]:
    """Compute Net Long vs. Net Short risk ($) and correlated cross-sector equity beta exposure."""
    open_dir = [p for p in positions if p.status == "open" and p.sleeve in ("jdb", "mean_reversion")]
    cap_base = max(float(jdb_capital), 1.0)
    cap_usd = round(cap_base * directional_cap_pct, 2)

    long_risk = 0.0
    short_risk = 0.0
    eq_long_risk = 0.0
    eq_short_risk = 0.0
    uncorr_risk = 0.0
    by_cat: dict[str, dict[str, Any]] = {}

    for p in open_dir:
        r = max(float(p.risk_usd or 0.0), 0.0)
        d = (p.direction or "").lower()
        cat = p.category or "Other"
        is_eq = False if p.symbol.upper() in ("GLD", "SLV", "TLT", "IEF", "UUP") else _is_equity_beta_category(cat)
        c_row = by_cat.setdefault(
            cat,
            {"long_risk_usd": 0.0, "short_risk_usd": 0.0, "net_risk_usd": 0.0, "count": 0, "is_equity_beta": is_eq},
        )
        c_row["count"] += 1
        if d == "long":
            long_risk += r
            c_row["long_risk_usd"] = round(c_row["long_risk_usd"] + r, 2)
            if is_eq:
                eq_long_risk += r
            else:
                uncorr_risk += r
        elif d == "short":
            short_risk += r
            c_row["short_risk_usd"] = round(c_row["short_risk_usd"] + r, 2)
            if is_eq:
                eq_short_risk += r
            else:
                uncorr_risk += r
        c_row["net_risk_usd"] = round(c_row["long_risk_usd"] - c_row["short_risk_usd"], 2)

    net_risk = round(long_risk - short_risk, 2)
    gross_risk = round(long_risk + short_risk, 2)
    net_dir = "LONG" if net_risk > 1e-6 else ("SHORT" if net_risk < -1e-6 else "FLAT")

    eq_net = round(eq_long_risk - eq_short_risk, 2)
    if eq_long_risk >= eq_short_risk and eq_long_risk > 0:
        eq_dom_side = "LONG"
        eq_dom_risk = eq_long_risk
    elif eq_short_risk > 0:
        eq_dom_side = "SHORT"
        eq_dom_risk = eq_short_risk
    else:
        eq_dom_side = "FLAT"
        eq_dom_risk = 0.0

    eq_dom_pct = round((eq_dom_risk / cap_base) * 100.0, 2)
    cap_pct_display = round(directional_cap_pct * 100.0, 1)
    cap_breached = eq_dom_risk > (cap_usd + 1e-6)
    near_cap = (not cap_breached) and (eq_dom_risk >= cap_usd * 0.80) and (eq_dom_risk > 0)

    warning_msg = None
    if cap_breached:
        warning_msg = (
            f"Correlated Equity {eq_dom_side} risk ${eq_dom_risk:,.0f} ({eq_dom_pct:.1f}% of JDB sleeve) "
            f"exceeds {cap_pct_display:.1f}% directional cap (${cap_usd:,.0f}) — avoid stacking more correlated equity {eq_dom_side.lower()}s."
        )
    elif near_cap:
        warning_msg = (
            f"Correlated Equity {eq_dom_side} risk ${eq_dom_risk:,.0f} ({eq_dom_pct:.1f}%) "
            f"is approaching {cap_pct_display:.1f}% directional cap (${cap_usd:,.0f})."
        )

    return {
        "jdb_capital": round(cap_base, 2),
        "long_risk_usd": round(long_risk, 2),
        "short_risk_usd": round(short_risk, 2),
        "net_risk_usd": net_risk,
        "gross_risk_usd": gross_risk,
        "net_direction": net_dir,
        "equity_long_risk_usd": round(eq_long_risk, 2),
        "equity_short_risk_usd": round(eq_short_risk, 2),
        "equity_net_risk_usd": eq_net,
        "equity_dominant_side": eq_dom_side,
        "equity_dominant_risk_usd": round(eq_dom_risk, 2),
        "equity_dominant_pct": eq_dom_pct,
        "uncorrelated_risk_usd": round(uncorr_risk, 2),
        "cap_pct": cap_pct_display,
        "cap_usd": cap_usd,
        "cap_breached": cap_breached,
        "near_cap": near_cap,
        "warning_message": warning_msg,
        "by_category": by_cat,
    }


def check_candidate_correlation_cap(
    exposure: dict[str, Any],
    category: str,
    direction: str,
    candidate_risk_usd: float,
) -> dict[str, Any]:
    """Check whether adding a candidate JDB trade would breach the correlated equity directional cap."""
    d = (direction or "").lower()
    # S8 fix: use `_is_equity_beta_category` consistently with `compute_directional_exposure`
    if not _is_equity_beta_category(category) or d not in ("long", "short") or candidate_risk_usd <= 0:
        return {"would_breach": False, "badge": None, "warning": None}

    cur_side = float(exposure["equity_long_risk_usd"] if d == "long" else exposure["equity_short_risk_usd"])
    proj_risk = round(cur_side + float(candidate_risk_usd), 2)
    cap_usd = float(exposure["cap_usd"])
    cap_base = max(float(exposure["jdb_capital"]), 1.0)
    proj_pct = round((proj_risk / cap_base) * 100.0, 1)
    cap_pct = float(exposure["cap_pct"])

    if proj_risk > (cap_usd + 1e-6):
        return {
            "would_breach": True,
            "projected_risk_usd": proj_risk,
            "projected_pct": proj_pct,
            "cap_pct": cap_pct,
            "badge": f"Corr Cap ({proj_pct:.1f}%>{cap_pct:.0f}%)",
            "warning": (
                f"Adding this {d.upper()} ({category}) pushes correlated equity {d.upper()} risk to "
                f"${proj_risk:,.0f} ({proj_pct:.1f}% > {cap_pct:.1f}% cap)."
            ),
        }
    return {"would_breach": False, "projected_risk_usd": proj_risk, "projected_pct": proj_pct, "cap_pct": cap_pct, "badge": None, "warning": None}


def _csv_safe_text(val: Any) -> str:
    """Neutralize spreadsheet formula injection (Excel/LibreOffice) on exported text cells."""
    s = str(val if val is not None else "")
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def export_positions_csv(positions: list[Position]) -> str:
    """Export full trade ledger (open + closed) as UTF-8 CSV for Excel / EU tax reporting."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "ID", "Sleeve", "Status", "Symbol", "Category", "Instrument", "Direction", "Qty",
            "EntryDate", "ExitDate", "EntryPrice", "StopPrice", "K1Price", "TargetPrice",
            "BuyingPowerUSD", "RiskUSD", "RealizedPnLUSD", "RMultiple", "Notes",
        ]
    )
    for p in positions:
        r_mult = (
            round(float(p.realized_pnl_usd) / p.risk_usd, 2)
            if (p.realized_pnl_usd is not None and p.risk_usd > 0)
            else ""
        )
        writer.writerow(
            [
                _csv_safe_text(p.id),
                _csv_safe_text(p.sleeve),
                _csv_safe_text(p.status),
                _csv_safe_text(p.symbol),
                _csv_safe_text(p.category),
                _csv_safe_text(p.instrument),
                _csv_safe_text(p.direction),
                p.qty,
                _csv_safe_text(p.entry_date),
                _csv_safe_text(p.exit_date or ""),
                p.entry_price if p.entry_price is not None else "",
                p.stop_price if p.stop_price is not None else "",
                p.k1_price if p.k1_price is not None else "",
                p.target_price if p.target_price is not None else "",
                p.buying_power_usd, p.risk_usd,
                p.realized_pnl_usd if p.realized_pnl_usd is not None else "",
                r_mult,
                _csv_safe_text(p.notes),
            ]
        )
    return buf.getvalue()
