"""
Performance Journal, Live Unrealized PnL Engine & EU Tax CSV Exporter.

Computes real-time mark-to-market PnL on open linear/futures positions, closed-trade
win rate / Profit Factor / Avg R / Max Drawdown, TimeFlies vs. JDB attribution,
cumulative realized equity curve, and clean CSV export for tax reporting.
"""

from __future__ import annotations

import csv
import io
from typing import Any

from options_lab.app.market_feed import LiveQuote
from options_lab.core.instruments import CME_FUTURES_SPECS
from options_lab.portfolio.positions import Position


def _estimate_open_unrealized(pos: Position, quote: LiveQuote | None) -> dict[str, Any]:
    """Compute live unrealized PnL ($) and R-multiple for linear/futures, or underlying move % for options."""
    if quote is None or pos.entry_price is None or pos.entry_price <= 0:
        return {"live_price": quote.price if quote else None, "unrealized_pnl_usd": None, "unrealized_r": None, "underlying_move_pct": None, "mark_note": "No live mark"}

    px = quote.price
    ep = pos.entry_price
    move_pct = round(((px / ep) - 1.0) * 100.0, 2)
    sign = 1.0 if pos.direction == "long" else (-1.0 if pos.direction == "short" else 0.0)

    inst = pos.instrument.lower()
    if inst in ("linear_shares", "shares", "stock"):
        upnl = round(sign * (px - ep) * pos.qty, 2)
        ur = round(upnl / pos.risk_usd, 2) if pos.risk_usd > 0 else None
        return {"live_price": px, "unrealized_pnl_usd": upnl, "unrealized_r": ur, "underlying_move_pct": move_pct, "mark_note": "Exact linear mark"}

    if inst == "cme_micro_future":
        spec = CME_FUTURES_SPECS.get(pos.symbol.upper())
        if spec:
            # Handle whether entry_price was logged in ETF price (~280) or futures index points (~2800)
            is_etf_scale = ep < (px * 2.5) and px < (ep * 2.5)
            mult = spec["price_mult"] if is_etf_scale else 1.0
            pts_diff = sign * (px - ep) * mult
            upnl = round(pts_diff * spec["micro_pt_val"] * pos.qty, 2)
            ur = round(upnl / pos.risk_usd, 2) if pos.risk_usd > 0 else None
            return {"live_price": px, "unrealized_pnl_usd": upnl, "unrealized_r": ur, "underlying_move_pct": move_pct, "mark_note": f"CME {spec['micro']} mark"}

    # Options (vertical spreads / 5-leg TimeFlies): Level 1 has underlying spot, not live option chains
    return {
        "live_price": px,
        "unrealized_pnl_usd": None,
        "unrealized_r": None,
        "underlying_move_pct": move_pct,
        "mark_note": f"Spot {move_pct:+.2f}% (option mark in broker)",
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
    has_any_unrealized = False
    for p in open_pos:
        mk = _estimate_open_unrealized(p, live_quotes.get(p.symbol.upper()))
        open_marks[p.id] = mk
        if mk["unrealized_pnl_usd"] is not None:
            total_unrealized += mk["unrealized_pnl_usd"]
            has_any_unrealized = True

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

    return {
        "open_marks": open_marks,
        "total_unrealized_pnl_usd": round(total_unrealized, 2) if has_any_unrealized else None,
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
