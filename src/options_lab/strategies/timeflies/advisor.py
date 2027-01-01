"""
Simon Black ("Plenitude Trading") — TimeFlies Live Weekly Options Advisor.

Evaluates European-friendly index and ETF candidates (^GSPC/SPX, ^RUT, XSP, SPY, QQQ, IWM)
for the upcoming weekly TimeFlies cycle:
  1. Volatility & VRP Regime Dashboard (Real ^VIX/^RVX/^VXN vs. 20d Realized Vol, 5d trend,
     and validated Max-IV safety gate).
  2. Multi-Underlying Ranking (0-100) accounting for VRP, fee-to-target efficiency (auto-flagging
     small-lot fee traps like IWM), EU cash-settled European-style suitability, and account sizing.
  3. Ready-to-Trade 5-Leg Tickets snapped to REAL upcoming Friday weekly expirations, broken
     into 2 clean IBKR-ready combo limit orders:
       - Combo A: Downside Put Diagonal (-1 Front Put / +1 Back Put)
       - Combo B: Upside Call Broken Wing Butterfly (+1 Lower / -2 Body / +1 Upper, Front Exp)
  4. Full 2-DTE Payoff Curve Stress Table (-4% to +4% spot moves with realistic IV response)
     so you can inspect the "Perfect Curve" tent right in the Markdown action plan.

Usage:
  python run.py timeflies --account 20000 --refresh-cache
  options-lab timeflies --account 20000 --md-out reports/timeflies_live_action_plan.md
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from options_lab.core.calendar import (
    next_weekly_fridays as _core_next_weekly_fridays,
)
from options_lab.core.calendar import (
    previous_us_trading_day as _previous_us_trading_day,
)
from options_lab.core.data import Bar
from options_lab.core.indicators import compute_ema, compute_realized_vol
from options_lab.core.pricing import bs_price_and_greeks, round_to_step
from options_lab.strategies.timeflies.backtest import (
    SYMBOL_PROFILES,
    OptionContractLeg,
    TimeFliesBacktester,
    TimeFliesConfig,
    _value_legs,
    compute_iv_cooldown_state,
    generate_synthetic_rut_daily_bars,
    load_symbol_and_vol_series,
    surface_iv,
)

DEFAULT_CANDIDATES = ["^GSPC", "^RUT", "XSP", "SPY", "QQQ", "IWM"]

DEFAULT_MAX_IV_BY_SYMBOL: dict[str, float] = {
    "^GSPC": 25.0,
    "XSP": 25.0,
    "SPY": 25.0,
    "^RUT": 30.0,
    "IWM": 30.0,
    "QQQ": 30.0,
}


@dataclasses.dataclass
class TimeFliesAdvisorConfig:
    account_size: float = 20_000.0
    max_utilization_pct: float = 0.30           # Max fraction of account reserved as cash sleeve for TimeFlies
    target_buying_power_usd: float | None = None  # If set (e.g. $1,000), size position BP <= target inside cash sleeve
    min_front_dte: int = 6                      # Minimum calendar days to front Friday expiry
    profit_target_pct: float = 0.10             # +10% of deployed buying power (or lot capital if no target BP)
    stop_loss_pct: float = 0.18                 # -18% hard stop of deployed buying power
    exit_dte: int = 2                           # Hard gamma exit (Wednesday close before Friday expiry)
    years_backtest: int = 12                    # 12y validated context
    require_positive_vrp: bool = True           # Hard guard: VRP (IV - 20d RVol) < 0 -> STAND_DOWN_NEG_VRP (do not enter)
    iv_cooldown_hysteresis_pts: float = 2.0     # Stand down > max_iv until IV cools <= max_iv - 2 pts


def compute_position_bpr_per_lot(
    net_debit_per_lot_usd: float,
    put_diag_width_pts: float,
    bwb_broken_excess_pts: float,
) -> float:
    """
    Conservative structural Buying Power Requirement (BPR) per 1-lot for Put Diagonal + Call BWB:
      Downside max loss = Net Debit + (K_ps - K_pl) * 100
      Upside max loss   = Net Debit + (w_out - w_in) * 100
      BPR               = max(Net Debit, Downside BPR, Upside BPR)
    """
    debit = max(0.0, net_debit_per_lot_usd)
    down_bpr = debit + max(0.0, put_diag_width_pts) * 100.0
    up_bpr = debit + max(0.0, bwb_broken_excess_pts) * 100.0
    return max(debit, down_bpr, up_bpr)


# _previous_us_trading_day imported from options_lab.core.calendar


def next_weekly_fridays(as_of: dt.date, min_front_dte: int = 6) -> tuple[dt.date, dt.date]:
    """Return upcoming OCC-adjusted (front_expiry, back_expiry) via canonical core.calendar."""
    front_exp, back_exp, _ = _core_next_weekly_fridays(as_of, min_front_dte=min_front_dte)
    return front_exp, back_exp


def _size_timeflies_lots(
    bpr_per_lot_usd: float,
    lot_cap: float,
    acfg: TimeFliesAdvisorConfig,
) -> tuple[int, bool, float, float, float, float, float]:
    """Compute (display_lots, fits_guardrail, deployed_bp, alloc_usd, cash_buffer, sizing_basis, tp_per_lot)."""
    max_sleeve_usd = acfg.account_size * acfg.max_utilization_pct
    if acfg.target_buying_power_usd is not None:
        target_bp = min(acfg.target_buying_power_usd, max_sleeve_usd)
        if bpr_per_lot_usd <= target_bp * 1.25 and lot_cap <= max_sleeve_usd:
            rec_lots = max(1, int(target_bp // bpr_per_lot_usd)) if bpr_per_lot_usd <= target_bp else 1
            rec_lots = min(rec_lots, max(1, int(max_sleeve_usd // max(lot_cap, bpr_per_lot_usd))))
            fits = True
        else:
            rec_lots = 0
            fits = False
        display_lots = max(1, rec_lots)
        deployed_bp = display_lots * bpr_per_lot_usd
        alloc_usd = max_sleeve_usd if fits else max(lot_cap, deployed_bp)
        return (
            display_lots,
            fits,
            deployed_bp,
            alloc_usd,
            max(0.0, alloc_usd - deployed_bp),
            deployed_bp,
            bpr_per_lot_usd * acfg.profit_target_pct,
        )

    rec_lots = int(max_sleeve_usd // lot_cap)
    fits = rec_lots >= 1
    display_lots = max(1, rec_lots)
    deployed_bp = display_lots * bpr_per_lot_usd
    alloc_usd = display_lots * lot_cap
    return (
        display_lots,
        fits,
        deployed_bp,
        alloc_usd,
        max(0.0, alloc_usd - deployed_bp),
        alloc_usd,
        lot_cap * acfg.profit_target_pct,
    )


def _build_timeflies_2dte_curve(
    legs: list[OptionContractLeg],
    eval_date: dt.date,
    spot: float,
    atm_iv_30d: float,
    cfg: TimeFliesConfig,
    total_debit_lot_usd: float,
    rt_cost_lot: float,
    roc_denom: float,
) -> tuple[list[dict[str, object]], float | None, float | None]:
    """Compute the -4%..+4% 2-DTE payoff curve and approximate downside/upside breakevens."""
    curve_rows: list[dict[str, object]] = []
    for move_pct in (-4.0, -3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.0):
        m = move_pct / 100.0
        s_test = spot * (1.0 + m)
        iv_shock = atm_iv_30d * (1.0 - 2.5 * m) if m < 0 else max(0.08, atm_iv_30d * (1.0 - 1.0 * m))
        val_lot, _ = _value_legs(legs, eval_date, s_test, iv_shock, cfg)
        pnl_lot = val_lot - total_debit_lot_usd - rt_cost_lot
        curve_rows.append(
            {
                "move_pct": move_pct,
                "spot_at_2dte": round(s_test, 2),
                "assumed_iv_pct": round(iv_shock * 100.0, 1),
                "est_pnl_per_lot_usd": round(pnl_lot, 0),
                "est_roc_pct": round((pnl_lot / roc_denom) * 100.0, 1) if roc_denom > 0 else 0.0,
            }
        )

    down_be: float | None = None
    up_be: float | None = None
    for pct_step in [i * 0.0025 for i in range(1, 45)]:
        s_dn = spot * (1.0 - pct_step)
        v_dn, _ = _value_legs(legs, eval_date, s_dn, atm_iv_30d * (1.0 + 2.5 * pct_step), cfg)
        if down_be is None and (v_dn - total_debit_lot_usd - rt_cost_lot) < 0:
            down_be = round(s_dn, 2)
        s_up = spot * (1.0 + pct_step)
        v_up, _ = _value_legs(legs, eval_date, s_up, max(0.08, atm_iv_30d * (1.0 - 1.0 * pct_step)), cfg)
        if up_be is None and (v_up - total_debit_lot_usd - rt_cost_lot) < 0:
            up_be = round(s_up, 2)
        if down_be is not None and up_be is not None:
            break
    return curve_rows, down_be, up_be


def build_live_friday_ticket(
    symbol: str,
    as_of: dt.date,
    spot: float,
    atm_iv_30d: float,
    profile: Mapping[str, Any],
    acfg: TimeFliesAdvisorConfig,
) -> dict[str, Any]:
    """Build an EU/IBKR-ready 5-leg TimeFlies ticket snapped to real upcoming Friday expirations."""
    front_exp, back_exp = next_weekly_fridays(as_of, acfg.min_front_dte)
    front_dte = (front_exp - as_of).days
    back_dte = (back_exp - as_of).days

    cfg = TimeFliesConfig(
        initial_capital=acfg.account_size,
        allocated_capital_per_lot=profile["allocated_capital_per_lot"],
        front_dte=front_dte,
        back_dte=back_dte,
        exit_dte=acfg.exit_dte,
        profit_target_pct=acfg.profit_target_pct,
        stop_loss_pct=acfg.stop_loss_pct,
        strike_step=profile["strike_step"],
        combo_slip_per_side_usd=profile["combo_slip_per_side_usd"],
        commission_per_contract=profile["commission_per_contract"],
    )

    step = cfg.strike_step
    k_ps = round_to_step(spot * (1.0 - cfg.put_short_otm_pct), step)
    diag_w = max(step, round_to_step(spot * cfg.put_diag_width_pct, step))
    k_c1 = round_to_step(spot * (1.0 + cfg.call_lower_otm_pct), step)
    w_in = max(step, round_to_step(spot * cfg.bwb_inner_width_pct, step))
    w_out = max(step * 2.0, round_to_step(w_in * cfg.bwb_outer_mult, step))

    if acfg.target_buying_power_usd is not None:
        max_excess_pts = max(step, round_to_step((acfg.target_buying_power_usd * 0.55) / 100.0, step))
        diag_w = min(diag_w, max_excess_pts)
        if (w_out - w_in) > max_excess_pts:
            w_in = max(step, min(w_in, max_excess_pts * 2.0))
            w_out = round_to_step(w_in + max_excess_pts, step)

    k_pl = max(step, round_to_step(k_ps - diag_w, step))
    k_c2 = round_to_step(k_c1 + w_in, step)
    k_c3 = round_to_step(k_c2 + w_out, step)

    specs: list[tuple[str, Literal["call", "put"], float, dt.date, int]] = [
        ("PutDiag_Short", "put", k_ps, front_exp, -1),
        ("PutDiag_Long", "put", k_pl, back_exp, +1),
        ("CallBWB_Lower", "call", k_c1, front_exp, +1),
        ("CallBWB_Body", "call", k_c2, front_exp, -2),
        ("CallBWB_Upper", "call", k_c3, front_exp, +1),
    ]

    legs: list[OptionContractLeg] = []
    tot_d = tot_g = tot_th = tot_v = 0.0
    for label, opt_type, k, exp_d, qty in specs:
        t_yr = max(1, (exp_d - as_of).days) / 365.0
        iv = surface_iv(spot, k, t_yr, atm_iv_30d, cfg)
        px, d, g, th, vg = bs_price_and_greeks(spot, k, t_yr, cfg.risk_free_rate, iv, opt_type)
        legs.append(OptionContractLeg(label, opt_type, k, exp_d, qty, entry_price=px))
        tot_d += qty * d * 100.0
        tot_g += qty * g * 100.0
        tot_th += qty * th * 100.0
        tot_v += qty * vg * 100.0

    put_diag_debit_sh = legs[1].entry_price - legs[0].entry_price
    call_bwb_debit_sh = legs[2].entry_price - 2.0 * legs[3].entry_price + legs[4].entry_price
    total_debit_lot_usd = (put_diag_debit_sh + call_bwb_debit_sh) * 100.0
    bpr_per_lot_usd = compute_position_bpr_per_lot(total_debit_lot_usd, k_ps - k_pl, w_out - w_in)
    lot_cap = profile["allocated_capital_per_lot"]
    display_lots, fits_guardrail, deployed_bp_usd, alloc_usd, cash_buffer_usd, sizing_basis_usd, tp_per_lot = _size_timeflies_lots(
        bpr_per_lot_usd, lot_cap, acfg
    )
    util_pct = (alloc_usd / acfg.account_size) * 100.0 if acfg.account_size > 0 else 0.0

    rt_cost_lot = 12 * profile["commission_per_contract"] + 2.0 * profile["combo_slip_per_side_usd"]
    cost_drag_pct = (rt_cost_lot / tp_per_lot * 100.0) if tp_per_lot > 0 else 100.0
    eval_date = _previous_us_trading_day(front_exp - dt.timedelta(days=acfg.exit_dte))
    roc_denom = bpr_per_lot_usd if acfg.target_buying_power_usd is not None else lot_cap
    curve_rows, down_be, up_be = _build_timeflies_2dte_curve(
        legs, eval_date, spot, atm_iv_30d, cfg, total_debit_lot_usd, rt_cost_lot, roc_denom
    )

    return {
        "symbol": symbol,
        "display_name": profile["display"],
        "is_eu_cash_settled_index": symbol in ("^RUT", "^GSPC", "XSP"),
        "as_of": as_of.isoformat(),
        "front_expiry": front_exp.isoformat(),
        "back_expiry": back_exp.isoformat(),
        "front_dte": front_dte,
        "back_dte": back_dte,
        "hard_exit_date": eval_date.isoformat(),
        "spot": round(spot, 2),
        "atm_iv_pct": round(atm_iv_30d * 100.0, 2),
        "lot_capital_usd": lot_cap,
        "bpr_per_lot_usd": round(bpr_per_lot_usd, 2),
        "deployed_buying_power_usd": round(deployed_bp_usd, 2),
        "cash_buffer_usd": round(cash_buffer_usd, 2),
        "fits_30pct_guardrail": fits_guardrail,
        "recommended_lots": display_lots,
        "allocated_capital_usd": round(alloc_usd, 2),
        "account_utilization_pct": round(util_pct, 1),
        "profit_target_usd": round(sizing_basis_usd * acfg.profit_target_pct, 2),
        "stop_loss_usd": round(-sizing_basis_usd * acfg.stop_loss_pct, 2),
        "max_combo_slip_budget_per_side_usd": profile["combo_slip_per_side_usd"],
        "roundtrip_cost_drag_pct_of_target": round(cost_drag_pct, 1),
        "net_debit_per_lot_usd": round(total_debit_lot_usd, 2),
        "combo_a_put_diagonal": {
            "legs": f"-1x {front_exp.isoformat()} {k_ps:g}P / +1x {back_exp.isoformat()} {k_pl:g}P",
            "est_mid_per_share": round(put_diag_debit_sh, 2),
            "est_usd_per_lot": round(put_diag_debit_sh * 100.0, 2),
            "side": "DEBIT" if put_diag_debit_sh >= 0 else "CREDIT",
        },
        "combo_b_call_bwb": {
            "legs": f"+1x {k_c1:g}C / -2x {k_c2:g}C / +1x {k_c3:g}C ({front_exp.isoformat()})",
            "est_mid_per_share": round(abs(call_bwb_debit_sh), 2),
            "est_usd_per_lot": round(call_bwb_debit_sh * 100.0, 2),
            "side": "DEBIT" if call_bwb_debit_sh >= 0 else "CREDIT",
        },
        "initial_greeks_per_lot": {
            "delta": round(tot_d, 2),
            "gamma": round(tot_g, 3),
            "theta_per_day_usd": round(tot_th, 2),
            "vega_per_1pct_iv_usd": round(tot_v, 2),
        },
        "est_2dte_breakevens": {
            "downside": down_be,
            "downside_pct": round(((down_be / spot) - 1.0) * 100.0, 1) if down_be else None,
            "upside": up_be,
            "upside_pct": round(((up_be / spot) - 1.0) * 100.0, 1) if up_be else None,
        },
        "downside_adjustment_trigger": f"Spot < {k_ps:g} with >=4 DTE remaining -> add +1 Back / -1 Front {k_pl:g}P calendar",
        "legs": [
            {
                "label": leg.label,
                "qty_total": leg.qty * display_lots,
                "type": leg.option_type.upper(),
                "strike": leg.strike,
                "expiry": leg.expiry_date.isoformat(),
                "est_mid": round(leg.entry_price, 2),
            }
            for leg in legs
        ],
        "payoff_curve_2dte": curve_rows,
    }


def evaluate_candidate(
    symbol: str,
    bars: list[Bar],
    iv_map: dict[dt.date, float],
    profile: Mapping[str, Any],
    acfg: TimeFliesAdvisorConfig,
    include_backtest: bool = True,
) -> dict[str, Any]:
    """Score one underlying for this week's TimeFlies trade and build its live ticket."""
    closes = [b.close for b in bars]
    rvols = compute_realized_vol(closes, bars_per_year=252.0, window=20)
    ema20 = compute_ema(closes, 20)
    last_b = bars[-1]
    spot = last_b.close
    atm_iv = iv_map[last_b.date]
    iv_pct = atm_iv * 100.0
    rvol_pct = rvols[-1] * 100.0
    vrp_pts = iv_pct - rvol_pct
    ret_5d_pct = ((spot / closes[-6]) - 1.0) * 100.0 if len(closes) >= 6 else 0.0
    below_ema20 = bool(ema20[-1] is not None and spot < ema20[-1])

    max_iv = DEFAULT_MAX_IV_BY_SYMBOL.get(symbol, 28.0)
    ticket = build_live_friday_ticket(symbol, last_b.date, spot, atm_iv, profile, acfg)

    # Optional 12y validated fixed-1-lot backtest context (with Max-IV gate)
    bt_ctx: dict[str, Any] | None = None
    if include_backtest and len(bars) >= 60:
        bt_cfg = TimeFliesConfig(
            initial_capital=acfg.account_size,
            allocated_capital_per_lot=profile["allocated_capital_per_lot"],
            fixed_lots=1,
            max_vix=max_iv,
            strike_step=profile["strike_step"],
            combo_slip_per_side_usd=profile["combo_slip_per_side_usd"],
            commission_per_contract=profile["commission_per_contract"],
        )
        res = TimeFliesBacktester(bars, iv_map, bt_cfg, symbol).run()
        bt_ctx = {
            "total_return_pct": res["total_return_pct"],
            "cagr_pct": res["cagr_pct"],
            "max_drawdown_pct": res["max_drawdown_pct"],
            "win_rate_pct": res["win_rate_pct"],
            "profit_factor": res["profit_factor"],
            "avg_roc_pct": res["avg_roc_pct"],
            "trades": res["trades"],
        }

    # Composite Suitability Score (0-100)
    score = 50
    reasons: list[str] = []

    # 1. EU Cash-Settled Index Bonus (no PRIIPs / no early assignment)
    if ticket["is_eu_cash_settled_index"]:
        score += 15
        reasons.append("EU cash-settled index (no assignment/PRIIPs)")
    else:
        score -= 5
        reasons.append("US ETF (American-style assignment risk)")

    # 2. Cost-Drag Efficiency (crucial for 6-contract weekly strategy)
    drag = ticket["roundtrip_cost_drag_pct_of_target"]
    drag_bpr = ((12 * profile["commission_per_contract"] + 2.0 * profile["combo_slip_per_side_usd"]) / max(1.0, ticket["bpr_per_lot_usd"])) * 100.0
    if drag_bpr <= 5.5 and drag <= 55.0:
        score += 15
        reasons.append(f"Efficient cost drag ({drag_bpr:.1f}% of BPR / {drag:.0f}% of TP)")
    elif drag_bpr <= 8.0:
        score += 4
        reasons.append(f"Moderate cost drag ({drag_bpr:.1f}% of BPR / {drag:.0f}% of TP)")
    else:
        score -= 30
        reasons.append(f"HIGH FEE DRAG ({drag_bpr:.1f}% of BPR — avoid)")

    # 3. Volatility Regime & VRP (IV - Realized Vol) with 2-pt Cooldown Hysteresis
    iv_hyst_pts = float(getattr(acfg, "iv_cooldown_hysteresis_pts", 2.0))
    iv_cooldown_active = compute_iv_cooldown_state(bars, iv_map, max_iv, iv_hyst_pts)
    resume_floor = max(0.0, max_iv - max(0.0, iv_hyst_pts))
    iv_ok = (iv_pct <= max_iv) and (not iv_cooldown_active)
    if iv_pct > max_iv:
        score -= 25
        reasons.append(f"IV {iv_pct:.1f}% > Max-IV cap {max_iv:.0f}%")
    elif iv_cooldown_active:
        score -= 20
        reasons.append(
            f"IV Cooldown Hysteresis: {iv_pct:.1f}% still > {resume_floor:.0f}% resume floor after >{max_iv:.0f}% spike"
        )
    elif 15.0 <= iv_pct <= max_iv:
        score += 10
        reasons.append(f"Healthy IV {iv_pct:.1f}% (<= {max_iv:.0f}%)")

    vrp_ok = (vrp_pts >= 0.0) if acfg.require_positive_vrp else True
    if vrp_pts >= 3.0:
        score += 10
        reasons.append(f"Strong positive VRP ({vrp_pts:+.1f} pts)")
    elif vrp_pts >= 0.0:
        score += 5
        reasons.append(f"Positive VRP ({vrp_pts:+.1f} pts)")
    else:
        score -= 25
        reasons.append(f"HARD GUARD: Negative VRP ({vrp_pts:+.1f} pts < 0; realized vol > IV — DO NOT ENTER)")

    # 4. Short-Term 5-Day Shock Penalty (avoid entering mid-3%+ crash or squeeze)
    if abs(ret_5d_pct) >= 3.5:
        score -= 10
        reasons.append(f"Elevated 5d move ({ret_5d_pct:+.1f}% — widen upside/check curve)")

    # 5. Historical Backtest Quality & Account Fit
    if bt_ctx is not None:
        if bt_ctx["profit_factor"] >= 1.45:
            score += 10
        elif bt_ctx["profit_factor"] < 1.0:
            score -= 20
            reasons.append(f"Negative historical PF ({bt_ctx['profit_factor']})")
    if not ticket["fits_30pct_guardrail"]:
        score -= 15
        reasons.append(f"1 lot (${ticket['lot_capital_usd']:,.0f}) exceeds 30% of ${acfg.account_size:,.0f} account")

    score = max(1, min(100, score))

    # Action Verdict (VRP < 0 is a hard no-entry guard!)
    if drag_bpr > 8.5 or (bt_ctx is not None and bt_ctx["profit_factor"] < 1.0):
        verdict = "SKIP_FEE_DRAG"
    elif not iv_ok:
        verdict = "STAND_DOWN_HIGH_IV"
    elif not vrp_ok:
        verdict = "STAND_DOWN_NEG_VRP"
    elif not ticket["fits_30pct_guardrail"]:
        verdict = "TOO_LARGE_FOR_ACCOUNT"
    elif score >= 75:
        verdict = "ENTER_PRIMARY"
    elif score >= 58:
        verdict = "ENTER_ALTERNATIVE"
    else:
        verdict = "CAUTION_WATCH"

    return {
        "symbol": symbol,
        "display_name": profile["display"],
        "score": score,
        "verdict": verdict,
        "as_of": last_b.date.isoformat(),
        "spot": round(spot, 2),
        "atm_iv_pct": round(iv_pct, 2),
        "max_iv_cap_pct": max_iv,
        "iv_cooldown_active": iv_cooldown_active,
        "iv_resume_floor_pct": round(resume_floor, 1),
        "realized_vol_20d_pct": round(rvol_pct, 2),
        "vrp_pts": round(vrp_pts, 2),
        "ret_5d_pct": round(ret_5d_pct, 2),
        "below_ema20": below_ema20,
        "reasons": reasons,
        "backtest_12y_1lot": bt_ctx,
        "ticket": ticket,
    }


def run_timeflies_advisor(
    data_map: Mapping[str, tuple[list[Bar], dict[dt.date, float], Mapping[str, Any]]],
    acfg: TimeFliesAdvisorConfig | None = None,
    include_backtest: bool = True,
) -> dict[str, Any]:
    acfg = acfg or TimeFliesAdvisorConfig()
    evaluated = [
        evaluate_candidate(sym, bars, ivs, prof, acfg, include_backtest=include_backtest)
        for sym, (bars, ivs, prof) in data_map.items()
        if bars
    ]
    evaluated.sort(key=lambda x: (-x["score"], x["symbol"]))
    primary = [c for c in evaluated if c["verdict"] in ("ENTER_PRIMARY", "ENTER_ALTERNATIVE")]
    as_of = evaluated[0]["as_of"] if evaluated else None
    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "as_of": as_of,
        "config": dataclasses.asdict(acfg),
        "recommended_pick": primary[0]["symbol"] if primary else None,
        "candidates": evaluated,
    }


def render_markdown_report(report: Mapping[str, Any]) -> str:
    cfg = report["config"]
    rec = report["recommended_pick"] or "NONE (Stand Down)"
    cands = report["candidates"]
    lines: list[str] = [
        f"# Simon Black TimeFlies — Weekly Live Action Plan (`{report['as_of']}`)",
        "",
        f"*Generated: `{report['generated_at']}` | Account: `${cfg['account_size']:,.0f}` | Max TimeFlies Allocation: `{cfg['max_utilization_pct']*100:.0f}%` (`${cfg['account_size']*cfg['max_utilization_pct']:,.0f}`) | Profit Target: `+{cfg['profit_target_pct']*100:.0f}%` | Hard Stop: `-{cfg['stop_loss_pct']*100:.0f}%` | Hard Exit: `{cfg['exit_dte']} DTE`*",
        "",
        f"> **This Week's Top Recommended Underlying:** **`{rec}`**",
        "",
        "## 1. Volatility, VRP & Underlying Ranking Dashboard",
        "",
        "| Score | Verdict | Symbol | Spot | ATM IV (Cap) | 20d RVol | VRP (IV-RV) | 5d Move | Cost Drag (% TP) | Lots / Alloc (% Acct) | 12y Validated 1-Lot (PF / WR / DD) |",
        "| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]

    for c in cands:
        t = c["ticket"]
        bt = c["backtest_12y_1lot"]
        bt_str = f"PF `{bt['profit_factor']}` / WR `{bt['win_rate_pct']:.0f}%` / DD `{bt['max_drawdown_pct']:.1f}%`" if bt else "—"
        lines.append(
            f"| **{c['score']}** | `{c['verdict']}` | **`{c['symbol']}`** | `{c['spot']}` | `{c['atm_iv_pct']:.1f}%` (`<={c['max_iv_cap_pct']:.0f}%`) | "
            f"`{c['realized_vol_20d_pct']:.1f}%` | `{c['vrp_pts']:+.1f}` | `{c['ret_5d_pct']:+.1f}%` | "
            f"`{t['roundtrip_cost_drag_pct_of_target']:.1f}%` | `{t['recommended_lots']}x` / `${t['allocated_capital_usd']:,.0f}` (`{t['account_utilization_pct']:.0f}%`) | {bt_str} |"
        )

    lines.append("")
    for c in cands:
        lines.append(f"- **`{c['symbol']}` (`{c['verdict']}`):** {'; '.join(c['reasons'])}.")

    # Detailed Trade Tickets for Top Actionable Picks (up to top 2 non-skip candidates)
    actionable = [c for c in cands if c["verdict"] in ("ENTER_PRIMARY", "ENTER_ALTERNATIVE", "CAUTION_WATCH")][:2]
    lines.extend(["", "## 2. Ready-to-Trade 5-Leg IBKR / OptionStrat Tickets", ""])
    if not actionable:
        lines.append("_No underlying passes volatility and fee-efficiency gates this week — stand down and preserve cash._")
    else:
        for idx, c in enumerate(actionable, 1):
            t = c["ticket"]
            g = t["initial_greeks_per_lot"]
            be = t["est_2dte_breakevens"]
            ca = t["combo_a_put_diagonal"]
            cb = t["combo_b_call_bwb"]
            lines.extend([
                f"### Ticket #{idx}: **`{c['symbol']}`** — {c['display_name']} (`{c['verdict']}`, Score `{c['score']}`)",
                "",
                f"- **Expirations:** Front **`{t['front_expiry']}`** (`{t['front_dte']} DTE`) | Back **`{t['back_expiry']}`** (`{t['back_dte']} DTE`) | **Hard Gamma Exit:** **`{t['hard_exit_date']}`** (`{cfg['exit_dte']} DTE` Wednesday close)",
                f"- **Sizing & Guardrails:** **`{t['recommended_lots']}x` lot(s)** | Allocated Capital: `${t['allocated_capital_usd']:,.0f}` (`{t['account_utilization_pct']:.1f}%` of account) | **Profit Target:** `+${t['profit_target_usd']:,.0f}` (`+10%`) | **Hard Stop:** `-${abs(t['stop_loss_usd']):,.0f}` (`-18%`)",
                f"- **Combo Execution Budget:** Enter via **2 combo limit orders near mid** (max slippage `<= ${t['max_combo_slip_budget_per_side_usd']:.0f}`/side; never leg in with market orders!):",
                f"  - **Combo A (Put Diagonal):** `{ca['legs']}` — Est Mid `~${ca['est_mid_per_share']}` **{ca['side']}** (`${ca['est_usd_per_lot']:+,.0f}`/lot)",
                f"  - **Combo B (Call BWB):** `{cb['legs']}` — Est Mid `~${cb['est_mid_per_share']}` **{cb['side']}** (`${cb['est_usd_per_lot']:+,.0f}`/lot)",
                f"  - **Combined Net Entry:** `~${t['net_debit_per_lot_usd']:+,.0f}`/lot | **Initial Greeks/Lot:** `Delta {g['delta']:+.2f}`, `Gamma {g['gamma']:+.3f}`, `Theta +${g['theta_per_day_usd']:.2f}/day`, `Vega +${g['vega_per_1pct_iv_usd']:.2f}/1%IV`",
                f"- **Est 2-DTE Breakevens:** Downside **`{be['downside']}`** (`{be['downside_pct']}%`) to Upside **`{be['upside']}`** (`+{be['upside_pct']}%`)",
                f"- **Downside Defense Trigger:** {t['downside_adjustment_trigger']}",
                "",
                "**All 5 Legs (Total Quantity):**",
                "",
                "| Qty | Expiry | Strike | Type | Role | Est Mid |",
                "| :---: | :---: | :---: | :---: | :--- | :---: |",
            ])
            for leg in t["legs"]:
                lines.append(
                    f"| `{leg['qty_total']:+d}x` | `{leg['expiry']}` | `{leg['strike']:g}` | `{leg['type']}` | `{leg['label']}` | `${leg['est_mid']}` |"
                )

            lines.extend([
                "",
                f"**Estimated 'Perfect Curve' P&L Tent at `{t['hard_exit_date']}` (`2 DTE`, per 1-Lot net of combo costs):**",
                "",
                "| Spot Move | Spot @ 2 DTE | Assumed IV | Est Net PnL / Lot | Est ROC |",
                "| :---: | :---: | :---: | :---: | :---: |",
            ])
            for row in t["payoff_curve_2dte"]:
                lines.append(
                    f"| `{row['move_pct']:+.1f}%` | `{row['spot_at_2dte']}` | `{row['assumed_iv_pct']:.1f}%` | `${row['est_pnl_per_lot_usd']:+,.0f}` | `{row['est_roc_pct']:+.1f}%` |"
                )
            lines.append("")

    lines.extend([
        "## 3. Weekly TimeFlies Pre-Trade Checklist",
        "",
        "- [ ] **1. Volatility Gate:** Confirm live ATM IV is `<= Max-IV cap` and `VRP >= 0` (avoid chasing ultra-crushed IV or panic spikes).",
        "- [ ] **2. Visual Curve Check:** Paste the 5 legs into **OptionStrat** or **IBKR Risk Navigator** to confirm a smooth flat-topped tent centered near spot (adjust `CallBWB` strikes by 1 step if real skew tilts the tent).",
        "- [ ] **3. Combo Limit Orders Only:** Submit Combo A (Put Diagonal) and Combo B (Call BWB) as **limit orders near midpoint** — walk in `$0.05` steps; never market-order legs individually.",
        "- [ ] **4. Set Bracket / Alerts Immediately:** Profit target GTC combo order at `+10%`, stop-loss alert at `-18%`, and calendar alarm for **Wednesday close (`2 DTE`)** hard gamma exit.",
        "- [ ] **5. Account Guardrail:** Keep total TimeFlies allocated capital `<= 30%` of account equity (pair alongside JDB EU vertical option spreads for right-tail crash protection).",
    ])
    return "\n".join(lines) + "\n"


def print_terminal_report(report: Mapping[str, Any]) -> None:
    print(f"\n================ TIMEFLIES WEEKLY ADVISOR ({report['as_of']}) ================")
    print(f"Top Recommended Pick: {report['recommended_pick'] or 'NONE (Stand Down)'}\n")
    for c in report["candidates"]:
        t = c["ticket"]
        bt = c["backtest_12y_1lot"]
        bt_s = f"PF={bt['profit_factor']} WR={bt['win_rate_pct']:.0f}% DD={bt['max_drawdown_pct']:.1f}%" if bt else "no-bt"
        print(
            f"  [Score {c['score']:2d}] {c['symbol']:<6} {c['verdict']:<20} | Spot={c['spot']:<7} "
            f"IV={c['atm_iv_pct']:4.1f}% (cap {c['max_iv_cap_pct']:.0f}%) RVol={c['realized_vol_20d_pct']:4.1f}% "
            f"VRP={c['vrp_pts']:+5.1f} | Drag={t['roundtrip_cost_drag_pct_of_target']:4.1f}% | "
            f"{t['recommended_lots']}x (${t['allocated_capital_usd']:,.0f}, {t['account_utilization_pct']:.0f}%) | {bt_s}"
        )
    top = [c for c in report["candidates"] if c["verdict"] in ("ENTER_PRIMARY", "ENTER_ALTERNATIVE", "CAUTION_WATCH")][:2]
    for c in top:
        t = c["ticket"]
        g = t["initial_greeks_per_lot"]
        be = t["est_2dte_breakevens"]
        print(f"\n--- TICKET: {c['symbol']} ({c['verdict']}, Front={t['front_expiry']} / Back={t['back_expiry']}, Exit={t['hard_exit_date']}) ---")
        print(f"  Combo A (Put Diag): {t['combo_a_put_diagonal']['legs']} | Mid~${t['combo_a_put_diagonal']['est_mid_per_share']} {t['combo_a_put_diagonal']['side']}")
        print(f"  Combo B (Call BWB): {t['combo_b_call_bwb']['legs']} | Mid~${t['combo_b_call_bwb']['est_mid_per_share']} {t['combo_b_call_bwb']['side']}")
        print(f"  Sizing / Targets  : {t['recommended_lots']}x lot (${t['allocated_capital_usd']:,.0f}) | TP=+${t['profit_target_usd']:,.0f} | SL=${t['stop_loss_usd']:,.0f} | Net~${t['net_debit_per_lot_usd']:+,.0f}/lot")
        print(f"  Greeks / BEs      : Delta={g['delta']:+.1f} Theta=+${g['theta_per_day_usd']:.1f}/d Vega=+${g['vega_per_1pct_iv_usd']:.1f} | 2-DTE BEs: {be['downside']} ({be['downside_pct']}%) to {be['upside']} (+{be['upside_pct']}%)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Simon Black TimeFlies Weekly Live Options Advisor")
    parser.add_argument("--demo", action="store_true", help="Run offline synthetic demo")
    parser.add_argument("--symbols", type=str, default=",".join(DEFAULT_CANDIDATES), help="Comma-separated candidate symbols")
    parser.add_argument("--account", type=float, default=20_000.0, help="Account size in USD (default: 20000)")
    parser.add_argument("--max-util", type=float, default=0.30, help="Max fraction of account allocated to TimeFlies (default: 0.30)")
    parser.add_argument("--years", type=int, default=12, help="Years for backtest context (default: 12)")
    parser.add_argument("--cache-dir", type=Path, default=Path("data/cache"))
    parser.add_argument("--refresh-cache", action="store_true")
    parser.add_argument("--skip-backtest", action="store_true")
    parser.add_argument("--md-out", type=Path, help="Optional path to save Markdown Action Plan")
    parser.add_argument("--json-out", type=Path, help="Optional path to save JSON Action Plan")
    args = parser.parse_args(argv)

    acfg = TimeFliesAdvisorConfig(
        account_size=args.account,
        max_utilization_pct=args.max_util,
        years_backtest=args.years,
    )

    data_map: dict[str, tuple[list[Bar], dict[dt.date, float], Mapping[str, Any]]] = {}
    if args.demo:
        bars, ivs = generate_synthetic_rut_daily_bars()
        data_map["^RUT"] = (bars, ivs, SYMBOL_PROFILES["^RUT"])
    else:
        for sym in [s.strip().upper() for s in args.symbols.split(",") if s.strip()]:
            try:
                data_map[sym] = load_symbol_and_vol_series(sym, years=args.years, cache_dir=args.cache_dir, refresh_cache=args.refresh_cache)
            except (OSError, ValueError, KeyError, RuntimeError) as exc:
                print(f"Warning: failed to load {sym}: {exc}", file=sys.stderr)

    if not data_map:
        print("No symbols loaded.", file=sys.stderr)
        return 1

    report = run_timeflies_advisor(data_map, acfg, include_backtest=not args.skip_backtest)
    print_terminal_report(report)

    if args.md_out:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(render_markdown_report(report), encoding="utf-8")
        print(f"\nSaved Markdown Action Plan to {args.md_out}")
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"Saved JSON Action Plan to {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
