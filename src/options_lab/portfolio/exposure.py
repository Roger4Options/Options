"""
Empirical Directional Beta & Correlated Equity Exposure Analytics.

Measures Net Long vs. Net Short risk ($) and correlated cross-sector equity beta exposure using
252-day rolling daily return correlation against SPY and same-direction open peers (with static
category fallback when local CSV history is unavailable).
"""

from __future__ import annotations

import csv
import math
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from options_lab.core.data import _safe_cache_stem
from options_lab.core.types import (
    CategoryExposureDict,
    CorrelationCapCheckDict,
    DirectionalExposureDict,
    NetDirection,
    PositionCorrelationDict,
)
from options_lab.portfolio.positions import Position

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
EMPIRICAL_CORR_WINDOW = 252  # 1 trading year of daily returns
EMPIRICAL_CORR_MIN_DAYS = 60  # Minimum overlapping daily returns required for empirical stats
EQUITY_BENCHMARK_CORR_THRESHOLD = 0.35  # 252d Pearson r vs SPY to count as equity-beta correlated
PAIRWISE_CORR_THRESHOLD = 0.45  # 252d pairwise r between two open same-direction positions
NON_EQUITY_SYMBOLS: frozenset[str] = frozenset({"GLD", "SLV", "TLT", "IEF", "UUP"})
_CLOSES_CACHE: dict[tuple[str, int], dict[str, float]] = {}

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
    if any(
        k in low
        for k in ("bond", "treasury", "rate", "commodit", "metal", "gold", "fx", "currency", "timeflies", "energy", "agri", "crypto")
    ):
        return False
    return True


def _load_recent_closes(cache_dir: Path | None, symbol: str, max_days: int = 320) -> dict[str, float] | None:
    """Load recent daily close prices from local Yahoo CSV cache (mtime-cached, zero network)."""
    if cache_dir is None or not symbol or not cache_dir.is_dir():
        return None
    try:
        safe = _safe_cache_stem(symbol.upper())
    except ValueError:
        return None
    candidates = [cache_dir / f"{safe}_30y_1d.csv"]
    candidates.extend(sorted(cache_dir.glob(f"{safe}_*y_1d.csv")))
    seen: set[Path] = set()
    for path in candidates:
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        try:
            mtime_ns = path.stat().st_mtime_ns
        except OSError:
            continue
        cache_key = (str(path), mtime_ns)
        cached = _CLOSES_CACHE.get(cache_key)
        if cached is not None:
            return cached
        rows: list[tuple[str, float]] = []
        try:
            with path.open("r", encoding="utf-8", newline="") as fh:
                reader = csv.DictReader(fh)
                for row in reader:
                    d = (row.get("date") or row.get("Date") or "").strip()
                    c_raw = row.get("close") or row.get("Close") or ""
                    if not d or not c_raw:
                        continue
                    try:
                        val = float(c_raw)
                    except ValueError:
                        continue
                    if val > 0:
                        rows.append((d[:10], val))
        except OSError:
            continue
        if len(rows) < EMPIRICAL_CORR_MIN_DAYS + 1:
            continue
        tail = dict(rows[-max_days:])
        if len(_CLOSES_CACHE) >= 512:
            _CLOSES_CACHE.clear()
        _CLOSES_CACHE[cache_key] = tail
        return tail
    return None


def _compute_pair_corr_beta(
    closes_a: dict[str, float] | None,
    closes_b: dict[str, float] | None,
    window: int = EMPIRICAL_CORR_WINDOW,
) -> tuple[float | None, float | None]:
    """Compute rolling Pearson correlation and beta of `a` relative to `b` on overlapping daily returns."""
    if not closes_a or not closes_b:
        return None, None
    common = sorted(closes_a.keys() & closes_b.keys())[-(window + 1) :]
    if len(common) < EMPIRICAL_CORR_MIN_DAYS + 1:
        return None, None
    ra: list[float] = []
    rb: list[float] = []
    for i in range(1, len(common)):
        d_prev, d_cur = common[i - 1], common[i]
        a0, a1 = closes_a[d_prev], closes_a[d_cur]
        b0, b1 = closes_b[d_prev], closes_b[d_cur]
        if a0 > 0 and b0 > 0:
            ra.append(a1 / a0 - 1.0)
            rb.append(b1 / b0 - 1.0)
    n = len(ra)
    if n < EMPIRICAL_CORR_MIN_DAYS:
        return None, None
    ma = sum(ra) / n
    mb = sum(rb) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb, strict=True))
    va = sum((x - ma) ** 2 for x in ra)
    vb = sum((y - mb) ** 2 for y in rb)
    if va <= 1e-18 or vb <= 1e-18:
        return None, None
    corr = max(-1.0, min(1.0, cov / math.sqrt(va * vb)))
    beta = cov / vb
    return round(corr, 2), round(beta, 2)


def _classify_position_correlation(
    pos: Position,
    open_dir: list[Position],
    spy_closes: dict[str, float] | None,
    pos_closes: dict[str, dict[str, float] | None],
) -> tuple[bool, PositionCorrelationDict, float, bool]:
    """Classify a single open directional position empirically vs. SPY and same-direction peers."""
    r = max(float(pos.risk_usd or 0.0), 0.0)
    d = (pos.direction or "").lower()
    sym_u = pos.symbol.upper()
    is_cat_eq = False if sym_u in NON_EQUITY_SYMBOLS else _is_equity_beta_category(pos.category or "Other")

    corr_spy: float | None = None
    beta_spy: float | None = None
    max_peer_corr: float | None = None
    max_peer_sym: str | None = None

    if is_cat_eq and spy_closes is not None:
        closes_p = pos_closes.get(sym_u)
        corr_spy, beta_spy = _compute_pair_corr_beta(closes_p, spy_closes)
        if closes_p is not None and d in ("long", "short"):
            for other in open_dir:
                other_u = other.symbol.upper()
                if other_u == sym_u or (other.direction or "").lower() != d:
                    continue
                peer_r, _ = _compute_pair_corr_beta(closes_p, pos_closes.get(other_u))
                if peer_r is not None and (max_peer_corr is None or peer_r > max_peer_corr):
                    max_peer_corr = peer_r
                    max_peer_sym = other_u

    used_emp = False
    if not is_cat_eq:
        is_eq, method = False, "non_equity"
    elif corr_spy is not None:
        used_emp = True
        method = "empirical_252d"
        is_eq = (corr_spy >= EQUITY_BENCHMARK_CORR_THRESHOLD) or (
            max_peer_corr is not None and max_peer_corr >= PAIRWISE_CORR_THRESHOLD
        )
    else:
        is_eq, method = True, "category_fallback"

    eff_beta = beta_spy if beta_spy is not None else (1.0 if is_eq else 0.0)
    rec: PositionCorrelationDict = {
        "symbol": sym_u,
        "direction": d.upper(),
        "risk_usd": round(r, 2),
        "corr_spy": corr_spy,
        "beta_spy": beta_spy,
        "max_peer_corr": max_peer_corr,
        "max_peer_symbol": max_peer_sym,
        "is_correlated": is_eq,
        "method": method,
    }
    return is_eq, rec, eff_beta, used_emp


def compute_directional_exposure(
    positions: list[Position],
    jdb_capital: float,
    directional_cap_pct: float = DEFAULT_DIRECTIONAL_CAP_PCT,
    *,
    cache_dir: Path | None = None,
) -> DirectionalExposureDict:
    """Compute Net Long vs. Net Short risk ($) and correlated cross-sector equity beta exposure."""
    open_dir = [p for p in positions if p.status == "open" and p.sleeve in ("jdb", "mean_reversion", "vix_curl")]
    cap_base = max(float(jdb_capital), 1.0)
    cap_usd = round(cap_base * directional_cap_pct, 2)

    spy_closes = _load_recent_closes(cache_dir, "SPY") if cache_dir is not None else None
    pos_closes: dict[str, dict[str, float] | None] = {}
    if spy_closes is not None:
        for p in open_dir:
            sym_u = p.symbol.upper()
            if sym_u not in pos_closes:
                pos_closes[sym_u] = _load_recent_closes(cache_dir, sym_u)

    long_risk = 0.0
    short_risk = 0.0
    beta_weighted_net = 0.0
    eq_long_risk = 0.0
    eq_short_risk = 0.0
    uncorr_risk = 0.0
    by_cat: dict[str, CategoryExposureDict] = {}
    pos_corrs: list[PositionCorrelationDict] = []
    used_empirical = False

    for p in open_dir:
        r = max(float(p.risk_usd or 0.0), 0.0)
        d = (p.direction or "").lower()
        cat = p.category or "Other"
        is_eq, corr_rec, eff_beta, emp_flag = _classify_position_correlation(p, open_dir, spy_closes, pos_closes)
        used_empirical = used_empirical or emp_flag
        pos_corrs.append(corr_rec)

        c_row = by_cat.setdefault(
            cat,
            {"long_risk_usd": 0.0, "short_risk_usd": 0.0, "net_risk_usd": 0.0, "count": 0, "is_equity_beta": is_eq},
        )
        if is_eq:
            c_row["is_equity_beta"] = True
        c_row["count"] += 1
        if d == "long":
            long_risk += r
            beta_weighted_net += r * eff_beta
            c_row["long_risk_usd"] = round(c_row["long_risk_usd"] + r, 2)
            if is_eq:
                eq_long_risk += r
            else:
                uncorr_risk += r
        elif d == "short":
            short_risk += r
            beta_weighted_net -= r * eff_beta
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
        "correlation_method": "empirical_252d" if used_empirical else "category_fallback",
        "position_correlations": pos_corrs,
        "beta_weighted_net_risk_usd": round(beta_weighted_net, 2),
        "beta_weighted_direction": (
            "LONG" if beta_weighted_net > 1e-6 else ("SHORT" if beta_weighted_net < -1e-6 else "FLAT")
        ),
    }


def check_candidate_correlation_cap(
    exposure: DirectionalExposureDict | Mapping[str, Any],
    category: str,
    direction: str,
    candidate_risk_usd: float,
    *,
    symbol: str | None = None,
    cache_dir: Path | None = None,
) -> CorrelationCapCheckDict:
    """Check whether adding a candidate JDB trade would breach the correlated equity directional cap."""
    d = (direction or "").lower()
    sym_u = (symbol or "").upper().strip()
    if (
        not _is_equity_beta_category(category)
        or (sym_u and sym_u in NON_EQUITY_SYMBOLS)
        or d not in ("long", "short")
        or candidate_risk_usd <= 0
    ):
        return {"would_breach": False, "badge": None, "warning": None}

    corr_spy: float | None = None
    beta_spy: float | None = None
    if sym_u and cache_dir is not None:
        spy_closes = _load_recent_closes(cache_dir, "SPY")
        cand_closes = _load_recent_closes(cache_dir, sym_u) if spy_closes is not None else None
        if spy_closes is not None and cand_closes is not None:
            corr_spy, beta_spy = _compute_pair_corr_beta(cand_closes, spy_closes)
            if corr_spy is not None and corr_spy < EQUITY_BENCHMARK_CORR_THRESHOLD:
                max_peer_r: float | None = None
                for pc in exposure.get("position_correlations") or []:
                    if str(pc.get("direction", "")).lower() != d:
                        continue
                    peer_sym = str(pc.get("symbol", "")).upper()
                    if not peer_sym or peer_sym == sym_u:
                        continue
                    peer_closes = _load_recent_closes(cache_dir, peer_sym)
                    peer_r, _ = _compute_pair_corr_beta(cand_closes, peer_closes)
                    if peer_r is not None and (max_peer_r is None or peer_r > max_peer_r):
                        max_peer_r = peer_r
                if max_peer_r is None or max_peer_r < PAIRWISE_CORR_THRESHOLD:
                    return {
                        "would_breach": False,
                        "badge": None,
                        "warning": None,
                        "corr_spy": corr_spy,
                        "beta_spy": beta_spy,
                    }

    cur_side = float(exposure["equity_long_risk_usd"] if d == "long" else exposure["equity_short_risk_usd"])
    proj_risk = round(cur_side + float(candidate_risk_usd), 2)
    cap_usd = float(exposure["cap_usd"])
    cap_base = max(float(exposure["jdb_capital"]), 1.0)
    proj_pct = round((proj_risk / cap_base) * 100.0, 1)
    cap_pct = float(exposure["cap_pct"])

    if proj_risk > (cap_usd + 1e-6):
        corr_tag = f", 252d SPY r={corr_spy:+.2f}" if corr_spy is not None else ""
        label = f"{sym_u}{corr_tag}" if sym_u else category
        res: CorrelationCapCheckDict = {
            "would_breach": True,
            "projected_risk_usd": proj_risk,
            "projected_pct": proj_pct,
            "cap_pct": cap_pct,
            "badge": f"Corr Cap ({proj_pct:.1f}%>{cap_pct:.0f}%)",
            "warning": (
                f"Adding this {d.upper()} ({label}) pushes correlated equity {d.upper()} risk to "
                f"${proj_risk:,.0f} ({proj_pct:.1f}% > {cap_pct:.1f}% cap)."
            ),
        }
        if corr_spy is not None:
            res["corr_spy"] = corr_spy
            res["beta_spy"] = beta_spy
        return res
    ok_res: CorrelationCapCheckDict = {
        "would_breach": False,
        "projected_risk_usd": proj_risk,
        "projected_pct": proj_pct,
        "cap_pct": cap_pct,
        "badge": None,
        "warning": None,
    }
    if corr_spy is not None:
        ok_res["corr_spy"] = corr_spy
        ok_res["beta_spy"] = beta_spy
    return ok_res
