"""
Performance Journal, Directional Exposure & EU Tax CSV Exporter.

Live signal payoff simulation and open-position MTM valuation live in `valuation.py`
and are re-exported here for 100% backward compatibility.
"""

from __future__ import annotations

import csv
import io
from typing import Any

from options_lab.app.market_feed import LiveQuote
from options_lab.app.valuation import (
    _compute_open_dte as _compute_open_dte,
)
from options_lab.app.valuation import (
    _days_since as _days_since,
)
from options_lab.app.valuation import (
    _estimate_open_max_potential as _estimate_open_max_potential,
)
from options_lab.app.valuation import (
    _estimate_open_unrealized as _estimate_open_unrealized,
)
from options_lab.app.valuation import (
    _evaluate_quick_tp_50 as _evaluate_quick_tp_50,
)
from options_lab.app.valuation import (
    compute_signal_max_return as compute_signal_max_return,
)
from options_lab.app.valuation import (
    compute_signal_simulated_pnl as compute_signal_simulated_pnl,
)
from options_lab.core.types import (
    CategoryExposureDict,
    ClosedTradeRowDict,
    CorrelationCapCheckDict,
    DirectionalExposureDict,
    EquityCurvePointDict,
    NetDirection,
    OpenPositionMarkDict,
    Pit38YearSummaryDict,
    PortfolioAnalyticsDict,
    SleeveAnalyticsDict,
)
from options_lab.portfolio.positions import Position


def compute_portfolio_analytics(
    positions: list[Position],
    live_quotes: dict[str, LiveQuote],
    initial_capital: float = 20_000.0,
) -> PortfolioAnalyticsDict:
    """Compute open unrealized marks + closed-trade journal metrics & realized equity curve."""
    open_pos = [p for p in positions if p.status == "open"]
    closed_pos = sorted(
        [p for p in positions if p.status == "closed"],
        key=lambda p: (p.exit_date or p.entry_date, p.id),
    )

    open_marks: dict[str, OpenPositionMarkDict] = {}
    total_unrealized = 0.0
    total_open_risk = 0.0
    total_open_bp = 0.0
    has_any_unrealized = False
    has_estimated_marks = False
    by_sleeve: dict[str, SleeveAnalyticsDict] = {
        slv_id: {
            "trades": 0,
            "wins": 0,
            "pnl": 0.0,
            "open_count": 0,
            "open_risk_usd": 0.0,
            "open_bp_usd": 0.0,
            "unrealized_pnl_usd": 0.0,
        }
        for slv_id in ("haa", "jdb", "timeflies", "mean_reversion", "jade_lizard", "vix_curl")
    }
    for p in open_pos:
        unrl = _estimate_open_unrealized(p, live_quotes.get(p.symbol.upper()))
        mpot = _estimate_open_max_potential(p)
        dte_info = _compute_open_dte(p)
        qtp = _evaluate_quick_tp_50(p, unrl["unrealized_pnl_usd"], unrl["unrealized_bp_pct"])
        mk: OpenPositionMarkDict = {
            "live_price": unrl["live_price"],
            "unrealized_pnl_usd": unrl["unrealized_pnl_usd"],
            "unrealized_r": unrl["unrealized_r"],
            "unrealized_bp_pct": unrl["unrealized_bp_pct"],
            "underlying_move_pct": unrl["underlying_move_pct"],
            "is_estimate": unrl["is_estimate"],
            "mark_note": unrl["mark_note"],
            "max_profit_usd": mpot["max_profit_usd"],
            "max_rr": mpot["max_rr"],
            "max_return_bp_pct": mpot["max_return_bp_pct"],
            "max_potential_note": mpot["max_potential_note"],
            "dte": dte_info["dte"],
            "days_to_exit": dte_info["days_to_exit"],
            "dte_label": dte_info["dte_label"],
            "quick_tp_50": qtp,
        }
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
    curve: list[EquityCurvePointDict] = [{"date": "Start", "id": "INIT", "symbol": "INIT", "pnl": 0.0, "equity": round(equity, 2)}]
    closed_rows: list[ClosedTradeRowDict] = []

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
                "source": p.source,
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
        "tax_summary": compute_pit38_summary(positions),
    }


def compute_pit38_summary(
    positions: list[Position],
    fallback_usd_pln: float = 4.0,
) -> dict[str, Pit38YearSummaryDict]:
    """Compute informational annual Polish PIT-38 / 19% Belka tax summary separating taxable vs IKE (0%)."""
    closed = [p for p in positions if p.status == "closed"]
    buckets: dict[str, dict[str, float | int]] = {}

    def _ensure(yr: str) -> dict[str, float | int]:
        return buckets.setdefault(
            yr,
            {
                "taxable_trades": 0,
                "taxable_pnl_usd": 0.0,
                "taxable_pnl_pln": 0.0,
                "commissions_usd": 0.0,
                "commissions_pln": 0.0,
                "ike_taxfree_trades": 0,
                "ike_taxfree_pnl_usd": 0.0,
                "ike_taxfree_pnl_pln": 0.0,
            },
        )

    _ensure("ALL")
    for p in closed:
        dstr = str(p.exit_date or p.entry_date or "")
        yr = dstr[:4] if len(dstr) >= 4 and dstr[:4].isdigit() else "ALL"
        pnl_usd = float(p.realized_pnl_usd or 0.0)
        fx = float(p.fx_rate_to_base or 0.0)
        if fx <= 1.01 or str(p.base_currency or "").upper() != "PLN":
            fx = fallback_usd_pln
        if p.realized_pnl_base is not None and str(p.base_currency or "").upper() == "PLN":
            pnl_pln = float(p.realized_pnl_base)
        else:
            pnl_pln = pnl_usd * fx
        comm_usd = abs(float(p.commission_usd or 0.0))
        comm_pln = comm_usd * fx
        is_ike = str(p.source or "").lower() == "ike_external"
        for key in ("ALL",) if yr == "ALL" else ("ALL", yr):
            b = _ensure(key)
            if is_ike:
                b["ike_taxfree_trades"] = int(b["ike_taxfree_trades"]) + 1
                b["ike_taxfree_pnl_usd"] = float(b["ike_taxfree_pnl_usd"]) + pnl_usd
                b["ike_taxfree_pnl_pln"] = float(b["ike_taxfree_pnl_pln"]) + pnl_pln
            else:
                b["taxable_trades"] = int(b["taxable_trades"]) + 1
                b["taxable_pnl_usd"] = float(b["taxable_pnl_usd"]) + pnl_usd
                b["taxable_pnl_pln"] = float(b["taxable_pnl_pln"]) + pnl_pln
                b["commissions_usd"] = float(b["commissions_usd"]) + comm_usd
                b["commissions_pln"] = float(b["commissions_pln"]) + comm_pln

    out: dict[str, Pit38YearSummaryDict] = {}
    for yr in sorted(buckets.keys(), key=lambda k: (0 if k != "ALL" else 1, k), reverse=True):
        b = buckets[yr]
        tax_pln = round(float(b["taxable_pnl_pln"]), 2)
        out[yr] = {
            "year": yr,
            "taxable_trades": int(b["taxable_trades"]),
            "taxable_pnl_usd": round(float(b["taxable_pnl_usd"]), 2),
            "taxable_pnl_pln": tax_pln,
            "commissions_usd": round(float(b["commissions_usd"]), 2),
            "commissions_pln": round(float(b["commissions_pln"]), 2),
            "est_belka_tax_pln": round(max(0.0, tax_pln) * 0.19, 2),
            "ike_taxfree_trades": int(b["ike_taxfree_trades"]),
            "ike_taxfree_pnl_usd": round(float(b["ike_taxfree_pnl_usd"]), 2),
            "ike_taxfree_pnl_pln": round(float(b["ike_taxfree_pnl_pln"]), 2),
        }
    return out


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
) -> DirectionalExposureDict:
    """Compute Net Long vs. Net Short risk ($) and correlated cross-sector equity beta exposure."""
    open_dir = [p for p in positions if p.status == "open" and p.sleeve in ("jdb", "mean_reversion", "vix_curl")]
    cap_base = max(float(jdb_capital), 1.0)
    cap_usd = round(cap_base * directional_cap_pct, 2)

    long_risk = 0.0
    short_risk = 0.0
    eq_long_risk = 0.0
    eq_short_risk = 0.0
    uncorr_risk = 0.0
    by_cat: dict[str, CategoryExposureDict] = {}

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
    net_dir: NetDirection = "LONG" if net_risk > 1e-6 else ("SHORT" if net_risk < -1e-6 else "FLAT")

    eq_net = round(eq_long_risk - eq_short_risk, 2)
    eq_dom_side: NetDirection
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
    exposure: DirectionalExposureDict | dict[str, Any],
    category: str,
    direction: str,
    candidate_risk_usd: float,
) -> CorrelationCapCheckDict:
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


def export_positions_csv(
    positions: list[Position],
    *,
    year: str | None = None,
    taxable_only: bool = False,
) -> str:
    """Export trade ledger as UTF-8 CSV for Excel / EU PIT-38 tax reporting (optional year & taxable filter)."""
    yr_clean = str(year or "").strip()
    filtered: list[Position] = []
    for p in positions:
        if taxable_only and (p.status != "closed" or str(p.source or "").lower() == "ike_external"):
            continue
        if yr_clean and yr_clean.upper() != "ALL":
            ref_d = str(p.exit_date or p.entry_date or "")
            if not ref_d.startswith(yr_clean):
                continue
        filtered.append(p)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "ID", "Sleeve", "Status", "Symbol", "Category", "Instrument", "Direction", "Qty",
            "EntryDate", "ExitDate", "EntryPrice", "StopPrice", "K1Price", "TargetPrice",
            "BuyingPowerUSD", "RiskUSD", "RealizedPnLUSD", "RMultiple", "Notes",
            "Source", "BrokerRef", "CommissionUSD", "FxRateToBase", "BaseCurrency",
            "RealizedPnLBase", "BrokerUnrealizedPnLUSD",
        ]
    )
    for p in filtered:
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
                _csv_safe_text(p.source),
                _csv_safe_text(p.broker_ref),
                p.commission_usd if p.commission_usd is not None else "",
                p.fx_rate_to_base if p.fx_rate_to_base is not None else "",
                _csv_safe_text(p.base_currency or ""),
                p.realized_pnl_base if p.realized_pnl_base is not None else "",
                p.broker_unrealized_pnl_usd if p.broker_unrealized_pnl_usd is not None else "",
            ]
        )
    return buf.getvalue()
