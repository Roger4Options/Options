"""
Performance Journal, Directional Exposure & EU Tax CSV Exporter.

Live signal payoff simulation and open-position MTM valuation live in `valuation.py`
and are re-exported here for 100% backward compatibility.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import math
from collections.abc import Mapping, Sequence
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
    ClosedTradeRowDict,
    EquityCurvePointDict,
    OpenPositionMarkDict,
    Pit38YearSummaryDict,
    PortfolioAnalyticsDict,
    SleeveAnalyticsDict,
)
from options_lab.portfolio.exposure import (
    DEFAULT_DIRECTIONAL_CAP_PCT as DEFAULT_DIRECTIONAL_CAP_PCT,
)
from options_lab.portfolio.exposure import (
    EMPIRICAL_CORR_MIN_DAYS as EMPIRICAL_CORR_MIN_DAYS,
)
from options_lab.portfolio.exposure import (
    EMPIRICAL_CORR_WINDOW as EMPIRICAL_CORR_WINDOW,
)
from options_lab.portfolio.exposure import (
    EQUITY_BENCHMARK_CORR_THRESHOLD as EQUITY_BENCHMARK_CORR_THRESHOLD,
)
from options_lab.portfolio.exposure import (
    EQUITY_BETA_CATEGORIES as EQUITY_BETA_CATEGORIES,
)
from options_lab.portfolio.exposure import (
    NON_EQUITY_CATEGORIES as NON_EQUITY_CATEGORIES,
)
from options_lab.portfolio.exposure import (
    NON_EQUITY_SYMBOLS as NON_EQUITY_SYMBOLS,
)
from options_lab.portfolio.exposure import (
    PAIRWISE_CORR_THRESHOLD as PAIRWISE_CORR_THRESHOLD,
)
from options_lab.portfolio.exposure import (
    _compute_pair_corr_beta as _compute_pair_corr_beta,
)
from options_lab.portfolio.exposure import (
    _is_equity_beta_category as _is_equity_beta_category,
)
from options_lab.portfolio.exposure import (
    _load_recent_closes as _load_recent_closes,
)
from options_lab.portfolio.exposure import (
    check_candidate_correlation_cap as check_candidate_correlation_cap,
)
from options_lab.portfolio.exposure import (
    compute_directional_exposure as compute_directional_exposure,
)
from options_lab.portfolio.positions import Position


def _resolve_fresh_tws_mark(
    pos: Position,
    live_tws_marks: Mapping[str, object] | None,
    now_utc: dt.datetime,
) -> tuple[float | None, str | None, str | None]:
    """Return `(pnl_usd, pricing_source, as_of)` if a fresh (<18h) TWS mark exists and is not older than Flex."""
    if not live_tws_marks:
        return None, None, None
    raw = live_tws_marks.get(pos.id)
    if not isinstance(raw, Mapping):
        return None, None, None
    raw_pnl = raw.get("unrealized_pnl_usd")
    if not isinstance(raw_pnl, int | float) or isinstance(raw_pnl, bool) or not math.isfinite(float(raw_pnl)):
        return None, None, None
    as_of = str(raw.get("as_of") or "").strip()
    if as_of:
        try:
            ts = dt.datetime.fromisoformat(as_of.replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=dt.UTC)
            if (now_utc - ts).total_seconds() > 18 * 3600:
                return None, None, None
        except ValueError:
            pass
        if pos.broker_mark_as_of and as_of[:10] < str(pos.broker_mark_as_of)[:10]:
            return None, None, None
    src = str(raw.get("pricing_source") or "ibkr_delayed")
    return float(raw_pnl), src, as_of or None


def _compute_ytd_nav_summary(
    nav_pts: Sequence[tuple[str, float, float, str, float, float]],
    *,
    has_deposit_data: bool,
    period_net_dep_usd: float,
    period_net_dep_base: float,
) -> dict[str, object] | None:
    """Compute calendar Year-To-Date (prior year-end close -> latest date) deposits & value change."""
    if len(nav_pts) < 2:
        return None
    cur_yr = nav_pts[-1][0][:4]
    if not (len(cur_yr) == 4 and cur_yr.isdigit()):
        return None
    jan1 = f"{cur_yr}-01-01"
    prior_pts = [p for p in nav_pts if p[0] < jan1]
    yr_pts = [p for p in nav_pts if p[0] >= jan1]
    if not yr_pts:
        return None
    start_pt = prior_pts[-1] if prior_pts else yr_pts[0]
    end_pt = yr_pts[-1]
    dep_rows = yr_pts if prior_pts else yr_pts[1:]
    has_daily = any(abs(p[4]) > 1e-6 or abs(p[5]) > 1e-6 for p in nav_pts)
    if has_daily:
        ytd_dep_u = round(sum(p[4] for p in dep_rows), 2)
        ytd_dep_b = round(sum(p[5] for p in dep_rows), 2)
        ytd_has_dep = True
    elif not prior_pts and has_deposit_data:
        ytd_dep_u = round(period_net_dep_usd, 2)
        ytd_dep_b = round(period_net_dep_base, 2)
        ytd_has_dep = True
    else:
        ytd_dep_u, ytd_dep_b, ytd_has_dep = 0.0, 0.0, False

    vc_u = round((end_pt[1] - start_pt[1]) - ytd_dep_u, 2) if ytd_has_dep else round(end_pt[1] - start_pt[1], 2)
    vc_b = round((end_pt[2] - start_pt[2]) - ytd_dep_b, 2) if ytd_has_dep else round(end_pt[2] - start_pt[2], 2)
    avg_b = start_pt[2] + (0.5 * ytd_dep_b if ytd_has_dep else 0.0)
    vc_pct = round((vc_b / avg_b) * 100.0, 1) if (ytd_has_dep and avg_b > 1e-6) else None
    return {
        "year": cur_yr,
        "from_date": start_pt[0],
        "to_date": end_pt[0],
        "base_currency": end_pt[3],
        "starting_base": start_pt[2],
        "starting_usd": start_pt[1],
        "ending_base": end_pt[2],
        "ending_usd": end_pt[1],
        "net_deposits_base": ytd_dep_b,
        "net_deposits_usd": ytd_dep_u,
        "value_change_base": vc_b,
        "value_change_usd": vc_u,
        "value_change_pct": vc_pct,
        "has_deposit_data": ytd_has_dep,
    }


def _parse_broker_nav_points(
    broker_nav_history: Sequence[Mapping[str, object]] | None,
) -> list[tuple[str, float, float, str, float, float]]:
    nav_pts: list[tuple[str, float, float, str, float, float]] = []
    for row in broker_nav_history or ():
        if not isinstance(row, Mapping):
            continue
        d = str(row.get("date") or "").strip()[:10]
        raw_usd = row.get("nlv_usd")
        if not d or not isinstance(raw_usd, int | float) or isinstance(raw_usd, bool) or float(raw_usd) <= 0.0:
            continue
        n_usd = round(float(raw_usd), 2)
        raw_base = row.get("nlv_base")
        raw_dep_u = row.get("net_deposit_usd")
        raw_dep_b = row.get("net_deposit_base")
        n_base = round(float(raw_base), 2) if isinstance(raw_base, int | float) and not isinstance(raw_base, bool) else n_usd
        dep_usd = round(float(raw_dep_u), 2) if isinstance(raw_dep_u, int | float) and not isinstance(raw_dep_u, bool) else 0.0
        dep_base = round(float(raw_dep_b), 2) if isinstance(raw_dep_b, int | float) and not isinstance(raw_dep_b, bool) else dep_usd
        ccy = str(row.get("base_currency") or "USD").upper()
        nav_pts.append((d, n_usd, n_base, ccy, dep_usd, dep_base))
    return nav_pts


def _build_real_equity_curve(
    closed_pos: Sequence[Position],
    broker_nav_history: Sequence[Mapping[str, object]] | None,
    broker_nav_summary: Mapping[str, object] | None = None,
) -> tuple[list[EquityCurvePointDict], str, float, dict[str, object] | None]:
    """Build real equity curve: IBKR daily NLV history (>=2 pts) or cumulative realized P&L from $0."""
    nav_pts = _parse_broker_nav_points(broker_nav_history)

    if len(nav_pts) >= 2:
        nav_pts.sort(key=lambda x: x[0])
        has_daily_deps = any(abs(x[4]) > 1e-6 or abs(x[5]) > 1e-6 for x in nav_pts)
        curve: list[EquityCurvePointDict] = []
        peak = nav_pts[0][1]
        max_dd = 0.0
        prev_usd: float | None = None
        cum_basis_usd = nav_pts[0][1]
        for idx, (d, n_usd, n_base, ccy, dep_usd, _dep_base) in enumerate(nav_pts):
            if idx > 0:
                cum_basis_usd = round(cum_basis_usd + dep_usd, 2)
            delta = round(n_usd - prev_usd, 2) if prev_usd is not None else 0.0
            prev_usd = n_usd
            peak = max(peak, n_usd)
            max_dd = max(max_dd, peak - n_usd)
            pt: EquityCurvePointDict = {
                "date": d,
                "id": f"NAV-{d}",
                "symbol": "IBKR NLV",
                "pnl": delta,
                "equity": n_usd,
                "equity_base": n_base,
                "base_currency": ccy,
            }
            if has_daily_deps:
                pt["deposited_usd"] = cum_basis_usd
                if abs(dep_usd) > 1e-6:
                    pt["deposit_usd"] = dep_usd
            curve.append(pt)
        summary: dict[str, object]
        if isinstance(broker_nav_summary, Mapping) and broker_nav_summary:
            summary = dict(broker_nav_summary)
        else:
            summary = {
                "from_date": nav_pts[0][0],
                "to_date": nav_pts[-1][0],
                "base_currency": nav_pts[-1][3],
                "starting_base": nav_pts[0][2],
                "starting_usd": nav_pts[0][1],
                "ending_base": nav_pts[-1][2],
                "ending_usd": nav_pts[-1][1],
                "net_deposits_base": 0.0,
                "net_deposits_usd": 0.0,
                "value_change_base": 0.0,
                "value_change_usd": 0.0,
                "value_change_pct": None,
                "has_deposit_data": False,
                "has_daily_deposits": has_daily_deps,
            }
        # Reconcile when ChangeInNAV reported 0 deposits while daily CashTransactions carry real deposits
        raw_sum_dep = summary.get("net_deposits_usd")
        sum_dep_usd = float(raw_sum_dep) if isinstance(raw_sum_dep, int | float) and not isinstance(raw_sum_dep, bool) else 0.0
        if has_daily_deps and abs(sum_dep_usd) < 1e-6:
            tot_dep_usd = round(sum(x[4] for x in nav_pts), 2)
            tot_dep_base = round(sum(x[5] for x in nav_pts), 2)
            st_u, en_u = nav_pts[0][1], nav_pts[-1][1]
            st_b, en_b = nav_pts[0][2], nav_pts[-1][2]
            vc_u = round((en_u - st_u) - tot_dep_usd, 2)
            vc_b = round((en_b - st_b) - tot_dep_base, 2)
            avg_b = st_b + 0.5 * tot_dep_base
            summary.update(
                {
                    "starting_base": st_b,
                    "starting_usd": st_u,
                    "ending_base": en_b,
                    "ending_usd": en_u,
                    "net_deposits_base": tot_dep_base,
                    "net_deposits_usd": tot_dep_usd,
                    "value_change_base": vc_b,
                    "value_change_usd": vc_u,
                    "value_change_pct": round((vc_b / avg_b) * 100.0, 1) if avg_b > 1e-6 else None,
                    "has_deposit_data": True,
                    "has_daily_deposits": True,
                }
            )
        raw_du = summary.get("net_deposits_usd")
        raw_db = summary.get("net_deposits_base")
        ytd_sum = _compute_ytd_nav_summary(
            nav_pts,
            has_deposit_data=bool(summary.get("has_deposit_data")),
            period_net_dep_usd=float(raw_du) if isinstance(raw_du, int | float) and not isinstance(raw_du, bool) else 0.0,
            period_net_dep_base=float(raw_db) if isinstance(raw_db, int | float) and not isinstance(raw_db, bool) else 0.0,
        )
        if ytd_sum is not None:
            summary["ytd"] = ytd_sum
        return curve, "ibkr_nav", round(max_dd, 2), summary

    # Zero-fake-capital cumulative realized P&L curve (starts at real $0, never template profile size)
    cum = 0.0
    peak_r = 0.0
    max_dd_r = 0.0
    r_curve: list[EquityCurvePointDict] = [
        {"date": "Start", "id": "INIT", "symbol": "REALIZED", "pnl": 0.0, "equity": 0.0}
    ]
    for p in closed_pos:
        pnl = float(p.realized_pnl_usd or 0.0)
        cum = round(cum + pnl, 2)
        peak_r = max(peak_r, cum)
        max_dd_r = max(max_dd_r, peak_r - cum)
        r_curve.append(
            {
                "date": p.exit_date or p.entry_date,
                "id": p.id,
                "symbol": p.symbol,
                "pnl": round(pnl, 2),
                "equity": cum,
            }
        )
    return r_curve, "realized_pnl", round(max_dd_r, 2), None


def compute_portfolio_analytics(
    positions: list[Position],
    live_quotes: dict[str, LiveQuote],
    initial_capital: float = 20_000.0,
    live_tws_marks: Mapping[str, object] | None = None,
    broker_nav_history: Sequence[Mapping[str, object]] | None = None,
    broker_nav_summary: Mapping[str, object] | None = None,
) -> PortfolioAnalyticsDict:
    """Compute open unrealized marks + closed-trade journal metrics & realized equity curve."""
    now_utc = dt.datetime.now(dt.UTC)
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
        tws_pnl, tws_src, tws_asof = _resolve_fresh_tws_mark(p, live_tws_marks, now_utc)
        unrl = _estimate_open_unrealized(
            p,
            live_quotes.get(p.symbol.upper()),
            live_tws_pnl_usd=tws_pnl,
            live_tws_source=tws_src,
            live_tws_as_of=tws_asof,
        )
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
        if unrl.get("pricing_source"):
            mk["pricing_source"] = str(unrl["pricing_source"])
        eff_asof = tws_asof or p.broker_mark_as_of
        if eff_asof:
            mk["mark_as_of"] = str(eff_asof)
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

    # Closed-trade statistics & real equity curve (D3: breakeven == 0 is NOT counted as a loss!)
    wins: list[float] = []
    losses: list[float] = []
    breakevens = 0
    r_vals: list[float] = []
    curve, curve_source, max_dd_usd, curve_summary = _build_real_equity_curve(
        closed_pos, broker_nav_history, broker_nav_summary=broker_nav_summary
    )
    closed_rows: list[ClosedTradeRowDict] = []

    for p in closed_pos:
        pnl = float(p.realized_pnl_usd or 0.0)
        r_mult = round(pnl / p.risk_usd, 2) if p.risk_usd > 0 else 0.0
        if p.risk_usd > 0:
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

    res_jrn: PortfolioAnalyticsDict = {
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
        "equity_curve_source": curve_source,
        "closed_trades": list(reversed(closed_rows)),
        "tax_summary": compute_pit38_summary(positions),
    }
    if curve_summary is not None:
        res_jrn["equity_curve_summary"] = curve_summary
    return res_jrn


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
