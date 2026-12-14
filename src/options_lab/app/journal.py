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
from typing import Any

from options_lab.app.market_feed import LiveQuote
from options_lab.core.instruments import CME_FUTURES_SPECS
from options_lab.core.pricing import black_scholes_price as bs_price
from options_lab.portfolio.positions import Position


def compute_signal_max_return(sig: dict[str, Any], default_jdb_1r_usd: float = 0.0) -> dict[str, Any]:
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
        return {
            "max_return_usd": round(tp_usd, 2),
            "max_r": max_r,
            "return_on_bp_pct": roi_bp,
            "risk_usd": round(risk, 2),
            "bp_usd": round(bp, 2),
            "instrument": inst,
            "basis": "+10% BP target (2-DTE exit)",
            "label": f"+${tp_usd:,.0f} (+{roi_bp:.1f}% BP / +{max_r:.2f}R)",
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
    label = f"+${max_profit:,.0f} (+{max_r:.1f}R · +{roi_bp:.0f}% BP)" if max_profit > 0 else "—"

    return {
        "max_return_usd": max_profit,
        "max_r": max_r,
        "return_on_bp_pct": roi_bp,
        "risk_usd": round(risk, 2),
        "bp_usd": round(bp, 2),
        "instrument": inst,
        "basis": basis,
        "label": label,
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
        upnl = round(sign * (px - ep) * pos.qty, 2)
        ur = round(upnl / risk, 2) if risk > 0 else None
        ubp = round((upnl / bp) * 100.0, 1) if bp > 0 else None
        return {
            "live_price": px, "unrealized_pnl_usd": upnl, "unrealized_r": ur,
            "unrealized_bp_pct": ubp, "underlying_move_pct": move_pct,
            "is_estimate": False, "mark_note": "Exact linear mark",
        }

    if inst == "cme_micro_future":
        spec = CME_FUTURES_SPECS.get(pos.symbol.upper())
        if spec:
            is_etf_scale = ep < (px * 2.5) and px < (ep * 2.5)
            mult = spec["price_mult"] if is_etf_scale else 1.0
            pts_diff = sign * (px - ep) * mult
            upnl = round(pts_diff * spec["micro_pt_val"] * pos.qty, 2)
            ur = round(upnl / risk, 2) if risk > 0 else None
            ubp = round((upnl / bp) * 100.0, 1) if bp > 0 else None
            return {
                "live_price": px, "unrealized_pnl_usd": upnl, "unrealized_r": ur,
                "unrealized_bp_pct": ubp, "underlying_move_pct": move_pct,
                "is_estimate": False, "mark_note": f"CME {spec['micro']} mark",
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
        opt_type = "call" if sign > 0 else "put"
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
    has_any_unrealized = False
    has_estimated_marks = False
    for p in open_pos:
        mk = _estimate_open_unrealized(p, live_quotes.get(p.symbol.upper()))
        open_marks[p.id] = mk
        total_open_risk += float(p.risk_usd or 0.0)
        if mk["unrealized_pnl_usd"] is not None:
            total_unrealized += mk["unrealized_pnl_usd"]
            has_any_unrealized = True
            if mk.get("is_estimate"):
                has_estimated_marks = True

    # Closed-trade statistics & equity curve
    wins: list[float] = []
    losses: list[float] = []
    r_vals: list[float] = []
    by_sleeve: dict[str, dict[str, Any]] = {
        "timeflies": {"trades": 0, "wins": 0, "pnl": 0.0},
        "jdb": {"trades": 0, "wins": 0, "pnl": 0.0},
    }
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
        else:
            losses.append(pnl)

        slv = by_sleeve.setdefault(p.sleeve, {"trades": 0, "wins": 0, "pnl": 0.0})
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
                "realized_pnl_usd": round(pnl, 2),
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

    return {
        "open_marks": open_marks,
        "total_unrealized_pnl_usd": round(total_unrealized, 2) if has_any_unrealized else None,
        "total_unrealized_r": total_unrl_r,
        "has_estimated_marks": has_estimated_marks,
        "closed_count": len(closed_pos),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": win_rate,
        "total_realized_pnl_usd": total_realized,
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


def compute_directional_exposure(
    positions: list[Position],
    jdb_capital: float,
    directional_cap_pct: float = DEFAULT_DIRECTIONAL_CAP_PCT,
) -> dict[str, Any]:
    """Compute Net Long vs. Net Short risk ($) and correlated cross-sector equity beta exposure."""
    open_jdb = [p for p in positions if p.status == "open" and p.sleeve == "jdb"]
    cap_base = max(float(jdb_capital), 1.0)
    cap_usd = round(cap_base * directional_cap_pct, 2)

    long_risk = 0.0
    short_risk = 0.0
    eq_long_risk = 0.0
    eq_short_risk = 0.0
    uncorr_risk = 0.0
    by_cat: dict[str, dict[str, Any]] = {}

    for p in open_jdb:
        r = max(float(p.risk_usd or 0.0), 0.0)
        d = (p.direction or "").lower()
        cat = p.category or "Other"
        is_eq = cat in EQUITY_BETA_CATEGORIES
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
    if category not in EQUITY_BETA_CATEGORIES or d not in ("long", "short") or candidate_risk_usd <= 0:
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
                p.id, p.sleeve, p.status, p.symbol, p.category, p.instrument, p.direction, p.qty,
                p.entry_date, p.exit_date or "", p.entry_price if p.entry_price is not None else "",
                p.stop_price if p.stop_price is not None else "",
                p.k1_price if p.k1_price is not None else "",
                p.target_price if p.target_price is not None else "",
                p.buying_power_usd, p.risk_usd,
                p.realized_pnl_usd if p.realized_pnl_usd is not None else "",
                r_mult, p.notes,
            ]
        )
    return buf.getvalue()
