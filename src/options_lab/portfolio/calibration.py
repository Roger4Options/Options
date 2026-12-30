"""Portfolio Stress Scenarios (SPY ±5%/±10%) & Phase B Model-vs-Live Calibration Analytics."""

from __future__ import annotations

import datetime as dt
import math
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Literal

from options_lab.broker.quote_calibration import summarize_quote_calibration
from options_lab.core.calibration_types import (
    DisciplineSplitDict,
    ModelCalibrationDict,
    SleeveCalibrationDict,
    StressScenarioDict,
)
from options_lab.core.pricing import black_scholes_price as bs_price
from options_lab.core.types import DirectionalExposureDict, OpenPositionMarkDict
from options_lab.portfolio.positions import Position

_SPREAD_STRIKE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*([CP])\s*/\s*(\d+(?:\.\d+)?)\s*([CP])", re.IGNORECASE)

SAFE_HARBOR_CASH_ETFS: frozenset[str] = frozenset({"IB01", "XEON", "BIL", "SHV", "SGOV", "CSH2"})
NON_EQUITY_HEDGE_SYMS: frozenset[str] = frozenset({"GLD", "SLV", "TLT", "IEF", "UUP", "SGLD", "EGLN", "SXRM", "CBU7"})

_STRESS_GRID: tuple[tuple[str, str, float, float], ...] = (
    ("crash_10", "SPY -10% / VIX +12", -0.10, 12.0),
    ("pullback_5", "SPY -5% / VIX +5", -0.05, 5.0),
    ("rally_5", "SPY +5% / VIX -3", 0.05, -3.0),
    ("squeeze_10", "SPY +10% / VIX -5", 0.10, -5.0),
)

# Verified historical backtest baselines from docs/ per sleeve (win_rate_pct, profit_factor, label)
SLEEVE_MODEL_BASELINES: dict[str, tuple[float, float, str]] = {
    "haa": (65.0, 2.0, "HAA Collateral"),
    "jdb": (40.0, 1.8, "JDB Convexity"),
    "timeflies": (71.0, 1.57, "TimeFlies Income"),
    "mean_reversion": (66.0, 1.95, "Connors RSI(2)+IBS"),
    "jade_lizard": (80.0, 1.65, "Jade Lizard"),
    "vix_curl": (85.0, 1.54, "VIX Panic Curl"),
}


def _wilson_90_ci(wins: int, total: int) -> tuple[float, float]:
    """90% Wilson score confidence interval (z = 1.645) for binomial win rate in percent."""
    if total <= 0:
        return 0.0, 100.0
    z = 1.645
    p = wins / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return round(max(0.0, center - half) * 100.0, 1), round(min(1.0, center + half) * 100.0, 1)


def _parse_spread_spec(
    pos: Position,
    spot: float,
) -> tuple[float, float, Literal["call", "put"], bool]:
    """Return `(k_long, k_short, opt_type, is_credit)` from position notes or realistic fallback strikes."""
    direction = (pos.direction or "short").strip().lower()
    low_notes = (pos.notes or "").lower()
    m = _SPREAD_STRIKE_RE.search(pos.notes or "")
    if m and m.group(2).upper() == m.group(4).upper():
        k1, k2 = float(m.group(1)), float(m.group(3))
        if k1 > 0 and k2 > 0 and abs(k1 - k2) > 1e-6:
            opt_t: Literal["call", "put"] = "call" if m.group(2).upper() == "C" else "put"
            lo, hi = min(k1, k2), max(k1, k2)
            is_credit = (
                "credit" in low_notes
                or "bull put" in low_notes
                or "bear call" in low_notes
                or (direction == "long" and opt_t == "put")
                or (direction == "short" and opt_t == "call")
            )
            if opt_t == "put":
                return (lo, hi, opt_t, True) if is_credit else (hi, lo, opt_t, False)
            return (hi, lo, opt_t, True) if is_credit else (lo, hi, opt_t, False)

    # Fallback when manual spread notes omit explicit strikes
    if direction == "long":
        return spot * 1.02, spot * 1.20, "call", False
    return spot * 0.96, spot * 0.80, "put", False


def _calibrate_spread_iv(
    spot: float,
    k_long: float,
    k_short: float,
    t_yr: float,
    opt_t: Literal["call", "put"],
    is_credit: bool,
    target_val_sh: float | None,
    fallback_iv: float,
) -> float:
    """Calibrate baseline IV to match current spread market value (12-step bisection, monotonic for OTM spreads)."""
    if target_val_sh is None or target_val_sh <= 0.02:
        return fallback_iv

    def _val(sig: float) -> float:
        p_long = bs_price(spot, k_long, t_yr, 0.045, sig, opt_t)
        p_short = bs_price(spot, k_short, t_yr, 0.045, sig, opt_t)
        return max(0.0, (p_short - p_long) if is_credit else (p_long - p_short))

    lo, hi = 0.08, 1.40
    v_lo, v_hi = _val(lo), _val(hi)
    if target_val_sh <= min(v_lo, v_hi) or target_val_sh >= max(v_lo, v_hi):
        return fallback_iv
    increasing = v_hi >= v_lo
    for _ in range(12):
        mid = 0.5 * (lo + hi)
        v_mid = _val(mid)
        if (v_mid < target_val_sh) == increasing:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _estimate_option_spread_shock_pnl(
    pos: Position,
    mark: OpenPositionMarkDict | None,
    eff_beta: float,
    spy_shock: float,
    vix_shock_pts: float,
) -> float:
    """Reprice a vertical option spread instantaneously with Black-Scholes at actual strikes & remaining DTE."""
    bp = max(float(pos.buying_power_usd or 0.0), 0.0)
    risk = max(float(pos.risk_usd or bp), 0.0)
    raw_unrl = mark.get("unrealized_pnl_usd") if mark else None
    cur_unrl = float(raw_unrl) if raw_unrl is not None else 0.0
    qty = max(1, int(pos.qty or 1))

    live_px = mark.get("live_price") if mark else None
    spot = float(live_px) if (live_px is not None and float(live_px) > 0) else float(pos.entry_price or 0.0)
    if spot <= 0:
        spot = 100.0

    raw_dte = mark.get("dte") if mark else None
    dte_days = int(raw_dte) if (raw_dte is not None and int(raw_dte) > 0) else 0
    if dte_days <= 0 and pos.exit_by_date:
        try:
            dte_days = max(1, (dt.date.fromisoformat(pos.exit_by_date[:10]) - dt.date.today()).days)
        except ValueError:
            dte_days = 0
    t_yr = max(1, dte_days or 120) / 365.0

    k_long, k_short, opt_t, is_credit = _parse_spread_spec(pos, spot)
    width_usd = abs(k_long - k_short) * 100.0 * qty
    if is_credit:
        entry_credit_usd = max(0.0, width_usd - bp)
        cur_close_usd = max(0.0, entry_credit_usd - cur_unrl)
        target_sh: float | None = cur_close_usd / (100.0 * qty) if raw_unrl is not None else None
    else:
        cur_val_usd = max(0.0, bp + cur_unrl)
        target_sh = cur_val_usd / (100.0 * qty) if raw_unrl is not None else None

    if pos.model_entry_iv_pct is not None and pos.model_entry_iv_pct > 5.0:
        base_fallback_iv = min(1.40, max(0.10, float(pos.model_entry_iv_pct) / 100.0))
    else:
        base_fallback_iv = min(0.65, max(0.20, 0.22 * max(0.8, abs(eff_beta))))

    iv0 = _calibrate_spread_iv(spot, k_long, k_short, t_yr, opt_t, is_credit, target_sh, base_fallback_iv)
    iv_beta = min(1.50, max(0.35, 0.55 + 0.35 * abs(eff_beta)))
    iv1 = min(1.80, max(0.08, iv0 + (vix_shock_pts / 100.0) * iv_beta))
    s1 = max(0.01, spot * (1.0 + eff_beta * spy_shock))

    p0_l = bs_price(spot, k_long, t_yr, 0.045, iv0, opt_t)
    p0_s = bs_price(spot, k_short, t_yr, 0.045, iv0, opt_t)
    p1_l = bs_price(s1, k_long, t_yr, 0.045, iv1, opt_t)
    p1_s = bs_price(s1, k_short, t_yr, 0.045, iv1, opt_t)

    if is_credit:
        v0 = max(0.0, p0_s - p0_l) * 100.0 * qty
        v1 = max(0.0, p1_s - p1_l) * 100.0 * qty
        dpnl = v0 - v1
        rem_loss_floor = -max(0.0, risk + cur_unrl)
        rem_upside = max(0.0, max(0.0, width_usd - bp) - cur_unrl)
    else:
        v0 = max(0.0, p0_l - p0_s) * 100.0 * qty
        v1 = max(0.0, p1_l - p1_s) * 100.0 * qty
        dpnl = v1 - v0
        rem_loss_floor = -max(0.0, risk + cur_unrl)
        raw_mp = mark.get("max_profit_usd") if mark else None
        max_prof = float(raw_mp) if raw_mp is not None else max(0.0, width_usd - bp)
        rem_upside = max(0.0, max_prof - cur_unrl)

    return max(rem_loss_floor, min(rem_upside, dpnl))


def _estimate_position_shock_pnl(
    pos: Position,
    mark: OpenPositionMarkDict | None,
    eff_beta: float,
    spy_shock: float,
    vix_shock_pts: float,
) -> float:
    """Estimate realistic non-linear PnL change ($) from current mark for a SPY/VIX shock."""
    sym_move = eff_beta * spy_shock
    bp = max(float(pos.buying_power_usd or 0.0), 0.0)
    risk = max(float(pos.risk_usd or 0.0), 0.0)
    raw_unrl = mark.get("unrealized_pnl_usd") if mark else None
    cur_unrl = float(raw_unrl) if raw_unrl is not None else 0.0
    inst = (pos.instrument or "").lower()
    sign = 1.0 if pos.direction == "long" else (-1.0 if pos.direction == "short" else 0.0)

    # 1. Cash-like / linear ETFs and stocks (HAA collateral or linear equity)
    if inst in ("etf_ucits", "stock_linear") or pos.sleeve == "haa":
        if pos.symbol.upper() in SAFE_HARBOR_CASH_ETFS:
            return 0.0
        return bp * (sign or 1.0) * sym_move

    # 2. TimeFlies 5-leg neutral income tent (+10% TP / -18% SL defined risk)
    if inst == "option_5leg" or pos.sleeve == "timeflies":
        abs_m = abs(sym_move)
        if abs_m <= 0.035:
            # Inside profit tent with positive vega cushion
            est = bp * 0.03 + bp * 0.004 * vix_shock_pts
            return max(-risk, min(bp * 0.10 - cur_unrl, est))
        # Outside breakeven wings -> approaches -18% stop, capped at defined risk
        frac = min(1.0, (abs_m - 0.035) / 0.045)
        return max(-(risk + max(0.0, cur_unrl)), -risk * (0.45 + 0.55 * frac))

    # 3. Defined-risk Jade Lizard (zero upside risk; defined downside put spread)
    if inst == "option_4leg" or pos.sleeve == "jade_lizard":
        if sym_move >= 0:
            return min(bp * 0.20, bp * 0.05)
        frac = min(1.0, abs(sym_move) / 0.08)
        return max(-(risk + max(0.0, cur_unrl)), -risk * frac)

    # 4. Defined-risk directional option spreads (JDB / VIX Curl B1): real BS instant repricing
    if inst == "option_spread":
        return _estimate_option_spread_shock_pnl(pos, mark, eff_beta, spy_shock, vix_shock_pts)

    # 5. CME Micro / E-Mini futures (stop-capped downside, linear upside)
    fav = sym_move * (sign or 1.0)
    est_fut = risk * (fav / 0.03)
    return max(-risk, est_fut)


def compute_portfolio_stress(
    positions: Sequence[Position],
    open_marks: Mapping[str, OpenPositionMarkDict],
    exposure: DirectionalExposureDict,
    *,
    account_usd: float,
) -> list[StressScenarioDict]:
    """Compute 4-scenario SPY/VIX stress PnL preview across all open positions."""
    open_pos = [p for p in positions if p.status == "open"]
    if not open_pos:
        return []
    beta_by_sym: dict[str, float] = {}
    for pc in exposure.get("position_correlations") or []:
        b = pc.get("beta_spy")
        if b is not None:
            beta_by_sym[str(pc["symbol"]).upper()] = float(b)

    acct = max(float(account_usd or 0.0), 1.0)
    results: list[StressScenarioDict] = []
    for sid, label, spy_shock, vix_shock in _STRESS_GRID:
        total_pnl = 0.0
        contribs: list[tuple[float, str]] = []
        for p in open_pos:
            sym_u = p.symbol.upper()
            if sym_u in SAFE_HARBOR_CASH_ETFS:
                eff_beta = 0.0
            elif sym_u in beta_by_sym:
                eff_beta = beta_by_sym[sym_u]
            elif sym_u in NON_EQUITY_HEDGE_SYMS:
                eff_beta = 0.0
            else:
                eff_beta = 1.0
            pnl_p = _estimate_position_shock_pnl(p, open_marks.get(p.id), eff_beta, spy_shock, vix_shock)
            total_pnl += pnl_p
            if abs(pnl_p) >= 1.0:
                contribs.append((abs(pnl_p), sym_u))
        contribs.sort(reverse=True)
        top_syms = []
        for _, sym in contribs:
            if sym not in top_syms:
                top_syms.append(sym)
            if len(top_syms) >= 2:
                break
        results.append(
            {
                "id": sid,
                "label": label,
                "spy_shock_pct": round(spy_shock * 100.0, 1),
                "vix_shock_pts": vix_shock,
                "pnl_usd": round(total_pnl, 2),
                "pnl_pct_acct": round((total_pnl / acct) * 100.0, 1),
                "dominant_driver": ", ".join(top_syms) if top_syms else "—",
            }
        )
    return results


def _profit_factor(pnls: Sequence[float]) -> float | None:
    gw = sum(x for x in pnls if x > 0)
    gl = abs(sum(x for x in pnls if x < 0))
    if gl > 0:
        return round(gw / gl, 2)
    return 99.0 if gw > 0 else None


def _evaluate_sleeve_calibration(
    slv_id: str,
    model_wr: float,
    model_pf: float,
    label: str,
    rows: Sequence[Position],
) -> tuple[SleeveCalibrationDict, list[str]]:
    """Compute live-vs-model calibration row and advisories for one strategy sleeve."""
    n = len(rows)
    pnls = [float(p.realized_pnl_usd or 0.0) for p in rows]
    wins = sum(1 for x in pnls if x > 0)
    decided = wins + sum(1 for x in pnls if x < 0)
    live_wr = round((wins / decided) * 100.0, 1) if decided > 0 else None
    live_pf = _profit_factor(pnls) if n > 0 else None
    rs = [float(p.realized_pnl_usd or 0.0) / p.risk_usd for p in rows if p.risk_usd > 0]
    live_avg_r = round(sum(rs) / len(rs), 2) if rs else None

    slips = [
        float(p.buying_power_usd) - float(p.model_entry_cost_usd)
        for p in rows
        if p.model_entry_cost_usd is not None and p.model_entry_cost_usd > 0
    ]
    avg_slip = round(sum(slips) / len(slips), 2) if slips else None
    fees = [abs(float(p.commission_usd)) for p in rows if p.commission_usd is not None]
    avg_fee = round(sum(fees) / len(fees), 2) if fees else None
    m_fees = [float(p.model_commission_est_usd) for p in rows if p.model_commission_est_usd is not None]
    avg_mfee = round(sum(m_fees) / len(m_fees), 2) if m_fees else None

    status: Literal["COLLECTING", "EARLY_SIGNAL", "CALIBRATED"]
    drift: Literal["COLLECTING", "ON_TRACK", "DRIFT_WATCH"]
    w_lo: float | None = None
    w_hi: float | None = None
    notes: list[str] = []
    if n < 10:
        status, drift = "COLLECTING", "COLLECTING"
    else:
        status = "CALIBRATED" if n >= 25 else "EARLY_SIGNAL"
        w_lo, w_hi = _wilson_90_ci(wins, max(decided, 1))
        if w_hi < model_wr and (live_pf is None or live_pf < 1.0):
            drift = "DRIFT_WATCH"
            notes.append(
                f"{label}: Live win rate {live_wr}% (90% CI {w_lo}%–{w_hi}%, PF {live_pf}) sits below model baseline "
                f"({model_wr}% / PF {model_pf}) across {n} trades — audit fills or pause sizing."
            )
        else:
            drift = "ON_TRACK"

    if avg_fee is not None and avg_mfee is not None and avg_fee > avg_mfee * 1.4 and len(fees) >= 5:
        notes.append(
            f"{label}: Realized IBKR commissions (${avg_fee:.2f}/trade) exceed modeled ${avg_mfee:.2f} by >40%."
        )

    return (
        {
            "sleeve": slv_id,
            "label": label,
            "closed_trades": n,
            "status": status,
            "live_win_rate_pct": live_wr,
            "model_win_rate_pct": model_wr,
            "wilson_low_pct": w_lo,
            "wilson_high_pct": w_hi,
            "live_pf": live_pf,
            "model_pf": model_pf,
            "live_avg_r": live_avg_r,
            "avg_slippage_usd": avg_slip,
            "avg_fee_usd": avg_fee,
            "model_fee_usd": avg_mfee,
            "drift_flag": drift,
        },
        notes,
    )


def compute_model_calibration(
    positions: Sequence[Position],
    *,
    quote_calibration_path: Path | None = None,
) -> ModelCalibrationDict:
    """Compute Phase B Live-vs-Model scorecard, Wilson 90% CI drift flags, and discipline attribution."""
    closed = [p for p in positions if p.status == "closed"]
    q_summary = summarize_quote_calibration(quote_calibration_path)

    def _bucket_stats(rows: Sequence[Position]) -> tuple[int, float | None, float | None, float]:
        n = len(rows)
        if n == 0:
            return 0, None, None, 0.0
        pnls = [float(p.realized_pnl_usd or 0.0) for p in rows]
        wins = sum(1 for x in pnls if x > 0)
        decided = wins + sum(1 for x in pnls if x < 0)
        wr = round((wins / decided) * 100.0, 1) if decided > 0 else None
        rs = [float(p.realized_pnl_usd or 0.0) / p.risk_usd for p in rows if p.risk_usd > 0]
        avg_r = round(sum(rs) / len(rs), 2) if rs else None
        return n, wr, avg_r, round(sum(pnls), 2)

    ip_n, ip_wr, ip_r, ip_pnl = _bucket_stats([p for p in closed if not p.rule_flags])
    ov_n, ov_wr, ov_r, ov_pnl = _bucket_stats([p for p in closed if p.rule_flags])
    discipline: DisciplineSplitDict = {
        "in_policy_trades": ip_n,
        "in_policy_wr_pct": ip_wr,
        "in_policy_avg_r": ip_r,
        "in_policy_pnl_usd": ip_pnl,
        "override_trades": ov_n,
        "override_wr_pct": ov_wr,
        "override_avg_r": ov_r,
        "override_pnl_usd": ov_pnl,
    }

    sleeves_out: list[SleeveCalibrationDict] = []
    advisories: list[str] = []
    for slv_id, (model_wr, model_pf, label) in SLEEVE_MODEL_BASELINES.items():
        slv_row, slv_notes = _evaluate_sleeve_calibration(
            slv_id, model_wr, model_pf, label, [p for p in closed if p.sleeve == slv_id]
        )
        sleeves_out.append(slv_row)
        advisories.extend(slv_notes)

    if ov_n >= 3 and ov_pnl < 0 and (ip_n == 0 or ip_pnl > ov_pnl):
        advisories.append(
            f"Rule overrides ({ov_n} trades, ${ov_pnl:+,.0f}) are dragging performance vs. in-policy trades "
            f"({ip_n} trades, ${ip_pnl:+,.0f}) — respect active guardrails."
        )

    for qs in q_summary["by_strategy"]:
        if qs["samples"] >= 5 and qs["avg_half_spread_pct"] > 4.0:
            advisories.append(
                f"Live IBKR {qs['strategy']} quotes averaged {qs['avg_half_spread_pct']}% half-spread across "
                f"{qs['samples']} checks — tighten limit orders or prefer deeper expiries."
            )

    return {
        "total_closed_trades": len(closed),
        "sleeves": sleeves_out,
        "discipline": discipline,
        "quote_calibration": q_summary,
        "advisories": advisories,
    }
