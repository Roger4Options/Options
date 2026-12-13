"""EU-friendly execution instruments: Defined-Risk Vertical Option Spreads & CME Micro/E-Mini Futures."""

from __future__ import annotations

from typing import Any, Literal

from options_lab.core.pricing import black_scholes_price, round_exchange_strike


# CME Micro & Full E-Mini Futures Mapping (100% EU-tradable LONG & SHORT, zero PRIIPs/short-borrow block)
CME_FUTURES_SPECS: dict[str, dict[str, Any]] = {
    "SPY": {
        "micro": "MES", "full": "ES", "ratio": 10,
        "price_mult": 10.0, "micro_pt_val": 5.0, "micro_margin": 1500.0,
        "name": "Micro E-mini S&P 500",
    },
    "QQQ": {
        "micro": "MNQ", "full": "NQ", "ratio": 10,
        "price_mult": 41.0, "micro_pt_val": 2.0, "micro_margin": 2100.0,
        "name": "Micro E-mini Nasdaq-100",
    },
    "IWM": {
        "micro": "M2K", "full": "RTY", "ratio": 10,
        "price_mult": 10.0, "micro_pt_val": 5.0, "micro_margin": 900.0,
        "name": "Micro E-mini Russell 2000",
    },
    "DIA": {
        "micro": "MYM", "full": "YM", "ratio": 10,
        "price_mult": 100.0, "micro_pt_val": 0.5, "micro_margin": 1100.0,
        "name": "Micro E-mini Dow",
    },
    "GLD": {
        "micro": "MGC", "full": "GC", "ratio": 10,
        "price_mult": 10.8, "micro_pt_val": 10.0, "micro_margin": 1200.0,
        "name": "Micro Gold",
    },
}


def build_futures_proposal(
    ticker: str,
    direction: Literal["long", "short"],
    entry_price: float,
    stop_price: float,
    target_price: float,
    account_size: float,
    risk_usd: float,
    acfg: Any,
) -> dict[str, Any]:
    """
    Build a comprehensive CME Micro / Full E-Mini Futures proposal (MES/ES, MNQ/NQ, M2K/RTY, MYM, MGC)
    adapting automatically to small accounts ($10k-$35k) and larger accounts ($50k-$500k+):
      - Flags when 1 micro contract stop risk exceeds 1R (small-account protection -> use EU Option Spread!)
      - Respects margin cap (<= futures_max_margin_pct of sleeve)
      - Auto-scales >=10 micro contracts into Full E-Mini (ES/NQ/RTY) + Micro remainder
      - Shows JDB's 2/3 Futures (Cake) + 1/3 Options (Cherry) split when >=2 micros fit
    """
    spec = CME_FUTURES_SPECS.get(ticker.upper())
    if spec is None:
        return {
            "supported": False,
            "contract": None,
            "summary": "No direct CME Micro future -> use EU Vertical Option Spread (or hedge broad beta via MES)",
        }

    mult = spec["price_mult"]
    pt_val = spec["micro_pt_val"]
    margin_1 = spec["micro_margin"]
    fut_entry = entry_price * mult
    fut_stop = stop_price * mult
    fut_target = target_price * mult
    stop_pts = abs(fut_entry - fut_stop)
    target_pts = abs(fut_target - fut_entry)
    if stop_pts <= 0:
        return {"supported": False, "contract": spec["micro"], "summary": "Invalid stop distance"}

    risk_per_micro = stop_pts * pt_val
    reward_per_micro = target_pts * pt_val
    rr = reward_per_micro / risk_per_micro if risk_per_micro > 0 else 0.0

    max_margin_pct = getattr(acfg, "futures_max_margin_pct", 0.30)
    max_by_risk = int(risk_usd // risk_per_micro)
    max_by_margin = int((account_size * max_margin_pct) // margin_1)
    micros = min(max_by_risk, max_by_margin)
    notional_1 = fut_entry * pt_val

    if micros == 0:
        if max_by_risk == 0:
            size_label = f"0x {spec['micro']} (1x stop risk ${risk_per_micro:,.0f} > 1R=${risk_usd:,.0f} -> use EU Option Spread instead)"
        else:
            size_label = f"0x {spec['micro']} (margin ${margin_1:,.0f} > {max_margin_pct*100:.0f}% sleeve cap -> use EU Option Spread)"
        actual_risk = 0.0
        actual_margin = 0.0
        cake_cherry_note = "Insufficient 1R for 1 micro; use defined-risk vertical option spread."
    else:
        ratio = spec["ratio"]
        full_cts = micros // ratio
        rem_micros = micros % ratio
        if full_cts >= 1:
            size_str = f"{full_cts}x {spec['full']}" + (f" + {rem_micros}x {spec['micro']}" if rem_micros else "")
        else:
            size_str = f"{micros}x {spec['micro']}"
        actual_risk = micros * risk_per_micro
        actual_margin = micros * margin_1
        margin_pct = (actual_margin / account_size * 100.0) if account_size > 0 else 0.0
        size_label = f"{size_str} (risk ${actual_risk:,.0f}, margin ${actual_margin:,.0f} = {margin_pct:.1f}% sleeve)"

        cake_micros = max(1, int((risk_usd * (2.0 / 3.0)) // risk_per_micro))
        cake_micros = min(cake_micros, max_by_margin)
        cherry_usd = max(0.0, risk_usd - cake_micros * risk_per_micro)
        if micros >= 2 and cherry_usd >= 150.0:
            cake_cherry_note = f"Cake+Cherry option: {cake_micros}x {spec['micro']} + ${cherry_usd:,.0f} in OTM option spread/ladder"
        else:
            cake_cherry_note = f"Pure linear {size_str} (100% risk in futures; add options once 1R allows >=2 micros)"

    action = "BUY" if direction == "long" else "SELL"
    return {
        "supported": True,
        "micro_symbol": spec["micro"],
        "full_symbol": spec["full"],
        "contract_name": spec["name"],
        "action": action,
        "fut_entry": round(fut_entry, 1),
        "fut_stop": round(fut_stop, 1),
        "fut_target": round(fut_target, 1),
        "stop_pts": round(stop_pts, 1),
        "risk_per_micro_usd": round(risk_per_micro, 0),
        "reward_per_micro_usd": round(reward_per_micro, 0),
        "notional_per_micro_usd": round(notional_1, 0),
        "margin_per_micro_usd": margin_1,
        "micro_contracts": micros,
        "rr": round(rr, 2),
        "actual_risk_usd": round(actual_risk, 0),
        "actual_margin_usd": round(actual_margin, 0),
        "fits_1r": micros >= 1,
        "summary": f"{action} {size_label} · E~{fut_entry:,.0f} SL~{fut_stop:,.0f} T~{fut_target:,.0f} ({rr:.1f}x)",
        "cake_cherry_note": cake_cherry_note,
    }


def build_vertical_spread_proposal(
    direction: Literal["long", "short"],
    ref_price: float,
    target_price: float,
    rvol: float,
    risk_usd: float,
    acfg: Any,
) -> dict[str, Any]:
    """
    Build an EU-trader-friendly Defined-Risk Vertical Debit Spread (no stock shorting required):
      - SHORT setup -> Bear Put Debit Spread (Buy higher-strike Put / Sell lower-strike Put)
      - LONG setup  -> Bull Call Debit Spread (Buy lower-strike Call / Sell higher-strike Call)
    """
    if ref_price <= 0 or target_price <= 0 or risk_usd <= 0:
        return {}
    t_years = getattr(acfg, "spread_maturity_years", 0.5)
    dte = int(round(t_years * 365))
    iv_base = max(0.15, min(1.20, rvol))
    slip = getattr(acfg, "spread_half_spread_pct", 0.05)
    rfr = getattr(acfg, "risk_free_rate", 0.04)

    if direction == "short":
        spread_name = "Bear Put Spread"
        opt_type: Literal["call", "put"] = "put"
        k_long = round_exchange_strike(ref_price * 0.97)
        raw_short = ref_price - 0.75 * max(0.0, ref_price - target_price)
        k_short = round_exchange_strike(max(target_price, raw_short))
        if k_short >= k_long:
            k_short = round_exchange_strike(max(ref_price * 0.5, k_long * 0.85))
        width = round(k_long - k_short, 2)
        if width <= 0:
            return {}
        iv_long = iv_base * 1.05
        iv_short = iv_base * 1.20
    else:
        spread_name = "Bull Call Spread"
        opt_type = "call"
        k_long = round_exchange_strike(ref_price * 1.03)
        raw_short = ref_price + 0.75 * max(0.0, target_price - ref_price)
        k_short = round_exchange_strike(min(target_price, raw_short))
        if k_short <= k_long:
            k_short = round_exchange_strike(k_long * 1.15)
        width = round(k_short - k_long, 2)
        if width <= 0:
            return {}
        iv_long = iv_base
        iv_short = iv_base * 0.95

    theo_long = black_scholes_price(ref_price, k_long, t_years, rfr, iv_long, opt_type)
    theo_short = black_scholes_price(ref_price, k_short, t_years, rfr, iv_short, opt_type)
    est_debit = max(0.05, theo_long * (1.0 + slip) - theo_short * (1.0 - slip))
    est_debit = min(est_debit, width * 0.90)
    max_profit_per_sh = max(0.0, width - est_debit)
    spread_rr = max_profit_per_sh / est_debit if est_debit > 0 else 0.0
    cost_per_contract = est_debit * 100.0
    contracts = int(risk_usd // cost_per_contract)
    exact_contracts = risk_usd / cost_per_contract
    breakeven = (k_long - est_debit) if direction == "short" else (k_long + est_debit)
    leg_tag = "P" if direction == "short" else "C"

    return {
        "strategy": spread_name,
        "dte": dte,
        "long_strike": k_long,
        "short_strike": k_short,
        "legs_label": f"Buy {k_long:g}{leg_tag} / Sell {k_short:g}{leg_tag} (~{dte}d)",
        "width": width,
        "est_debit": round(est_debit, 2),
        "cost_per_contract_usd": round(cost_per_contract, 0),
        "max_profit_per_contract_usd": round(max_profit_per_sh * 100.0, 0),
        "est_spread_rr": round(spread_rr, 2),
        "breakeven": round(breakeven, 2),
        "contracts_for_1R": contracts,
        "exact_contracts_for_1R": round(exact_contracts, 2),
        "total_max_risk_usd": round(contracts * cost_per_contract, 0) if contracts > 0 else round(cost_per_contract, 0),
        "sizing_note": (
            f"{contracts}x contracts (max loss ${contracts * cost_per_contract:,.0f})"
            if contracts >= 1
            else f"1x min contract costs ${cost_per_contract:,.0f} (>1R=${risk_usd:,.0f}; narrow width or use 1x)"
        ),
    }


def build_jdb_original_proposal(
    direction: Literal["long", "short"],
    entry_price: float,
    stop_price: float,
    target_price: float,
    rvol: float,
    account_size: float,
    risk_usd: float,
    acfg: Any,
) -> dict[str, Any]:
    """
    Build the authentic original @JDB_trading Cake + Cherry execution proposal:
      - 2/3 Risk -> Linear "Cake" (direct long/short underlying shares, capped at 50% notional,
                    hard stop at stop_price, closed at K1 to hand off to the option ladder).
      - 1/3 Risk -> 3-Strike OTM Option Ladder "Cherry" (K1 at 1/3 move, K2 at 2/3 move, K3 at Target;
                    1:1:1 equal contracts, ~12M maturity, NO stop-loss; staged hand-off K1->K2->K3 runner).
    """
    stop_dist = abs(entry_price - stop_price)
    target_dist = abs(target_price - entry_price)
    if entry_price <= 0 or target_price <= 0 or stop_dist <= 0 or target_dist <= 0 or risk_usd <= 0:
        return {}

    cake_risk_usd = risk_usd * (2.0 / 3.0)
    cherry_risk_usd = risk_usd * (1.0 / 3.0)

    # Linear Cake shares (respecting 50% max notional cap)
    max_notional = account_size * 0.50
    raw_cake_shares = cake_risk_usd / stop_dist
    cake_shares = int(min(raw_cake_shares, max_notional / entry_price))
    cake_notional = cake_shares * entry_price
    actual_cake_risk = cake_shares * stop_dist
    notional_capped = (raw_cake_shares * entry_price) > max_notional

    # 3-Strike OTM Option Ladder (K1 = 1/3 way, K2 = 2/3 way, K3 = Target)
    sign = 1.0 if direction == "long" else -1.0
    k1 = round_exchange_strike(entry_price + sign * (1.0 / 3.0) * target_dist)
    k2 = round_exchange_strike(entry_price + sign * (2.0 / 3.0) * target_dist)
    k3 = round_exchange_strike(target_price)
    # Ensure strict strike ordering
    if direction == "long":
        if k2 <= k1:
            k2 = round_exchange_strike(k1 * 1.05)
        if k3 <= k2:
            k3 = round_exchange_strike(k2 * 1.05)
    else:
        if k2 >= k1:
            k2 = round_exchange_strike(k1 * 0.95)
        if k3 >= k2:
            k3 = round_exchange_strike(k2 * 0.95)

    # Original JDB uses longer-dated 6M-12M options (default 365d for higher-timeframe swings)
    t_years = getattr(acfg, "original_option_maturity_years", 1.0)
    dte = int(round(t_years * 365))
    iv_base = max(0.15, min(1.20, rvol))
    slip = getattr(acfg, "spread_half_spread_pct", 0.05)
    rfr = getattr(acfg, "risk_free_rate", 0.04)
    opt_type: Literal["call", "put"] = "call" if direction == "long" else "put"
    leg_tag = "C" if direction == "long" else "P"

    # Realistic strike skew across K1/K2/K3 (deeper OTM puts carry steeper skew)
    iv_mults = (1.00, 0.97, 0.95) if direction == "long" else (1.05, 1.12, 1.20)
    est_asks: list[float] = []
    for k, ivm in zip((k1, k2, k3), iv_mults):
        theo = black_scholes_price(entry_price, k, t_years, rfr, iv_base * ivm, opt_type)
        est_asks.append(max(0.05, theo * (1.0 + slip)))

    p1, p2, p3 = est_asks
    ladder_cost_1set_usd = (p1 + p2 + p3) * 100.0
    ladder_sets = int(cherry_risk_usd // ladder_cost_1set_usd) if ladder_cost_1set_usd > 0 else 0
    actual_cherry_cost = ladder_sets * ladder_cost_1set_usd if ladder_sets >= 1 else ladder_cost_1set_usd

    # Staged hand-off intrinsic payoff at Target (K3) + 20% tail extension for free K3 runner
    cake_profit_at_k1 = abs(k1 - entry_price) * cake_shares
    eff_sets = max(1, ladder_sets)
    k1_payoff_at_k2 = abs(k2 - k1) * 100.0 * eff_sets
    k2_payoff_at_k3 = abs(k3 - k2) * 100.0 * eff_sets
    k3_tail_payoff = (0.20 * target_dist) * 100.0 * eff_sets
    total_deployed_risk = max(1.0, actual_cake_risk + (ladder_sets * ladder_cost_1set_usd if ladder_sets >= 1 else cherry_risk_usd))
    net_cherry_k3 = (k1_payoff_at_k2 + k2_payoff_at_k3 - eff_sets * ladder_cost_1set_usd) if ladder_sets >= 1 else (
        (k1_payoff_at_k2 + k2_payoff_at_k3) * (cherry_risk_usd / ladder_cost_1set_usd) - cherry_risk_usd
    )
    net_cake_cherry_k3 = cake_profit_at_k1 + net_cherry_k3
    staged_rr = net_cake_cherry_k3 / total_deployed_risk
    tail_bonus = (k3_tail_payoff if ladder_sets >= 1 else k3_tail_payoff * (cherry_risk_usd / ladder_cost_1set_usd))
    tail_rr = (net_cake_cherry_k3 + tail_bonus) / total_deployed_risk

    # Bug #3 fix: enforce JDB's >= 5.0x R/R gate on Cake+Cherry; if ladder drags R/R < 5.0x,
    # explicitly recommend 100% Linear Shares (full 1R to Target) and flag the ladder as FAIL!
    min_rr_gate = float(getattr(acfg, "min_rr", 5.0))
    linear_rr = target_dist / stop_dist if stop_dist > 0 else 0.0
    full_linear_shares = int(min(risk_usd / stop_dist, max_notional / entry_price))
    full_linear_notional = full_linear_shares * entry_price
    full_linear_risk = full_linear_shares * stop_dist
    passes_5x_staged = staged_rr >= min_rr_gate
    recommended_vehicle = "cake_cherry" if passes_5x_staged else ("linear_only" if linear_rr >= min_rr_gate else "skip_below_5x")

    action = "BUY" if direction == "long" else "SHORT"
    ladder_str = f"{k1:g}{leg_tag}/{k2:g}{leg_tag}/{k3:g}{leg_tag}"
    cherry_note = (
        f"{ladder_sets}x sets ({ladder_sets}x each strike, cost ${ladder_sets * ladder_cost_1set_usd:,.0f})"
        if ladder_sets >= 1
        else f"1x min set costs ${ladder_cost_1set_usd:,.0f} (>1/3R=${cherry_risk_usd:,.0f}; use K1/K2 only or larger account)"
    )
    cap_tag = " [50% cap]" if notional_capped else ""
    if passes_5x_staged:
        verdict_badge = "PASS >=5x"
        summary_str = (
            f"[PASS >=5x] Cake: {action} {cake_shares:,} sh (${cake_notional:,.0f}, risk ${actual_cake_risk:,.0f}, exit @ {k1:g}) · "
            f"Cherry: {ladder_str} {cherry_note} · Staged R/R {staged_rr:.1f}x (Tail {tail_rr:.1f}x)"
        )
    elif linear_rr >= min_rr_gate:
        verdict_badge = f"LADDER FAIL ({staged_rr:.1f}x < 5x) -> USE LINEAR ONLY"
        summary_str = (
            f"[LADDER FAIL {staged_rr:.1f}x < 5x -> USE 100% LINEAR] {action} {full_linear_shares:,} sh "
            f"(${full_linear_notional:,.0f}, risk ${full_linear_risk:,.0f}, Linear R/R {linear_rr:.1f}x to {target_price:g}) · "
            f"Skip overpriced ladder {ladder_str}"
        )
    else:
        verdict_badge = f"FAIL ({staged_rr:.1f}x < 5x)"
        summary_str = (
            f"[FAIL <5x] Linear {linear_rr:.1f}x / Staged {staged_rr:.1f}x (below 5x gate) · "
            f"Ref: {action} {cake_shares:,} sh + {ladder_str}"
        )

    return {
        "strategy": "JDB Original Cake (2/3 Shares) + Cherry (1/3 3-Strike OTM Ladder)",
        "action": action,
        "dte": dte,
        "cake_shares": cake_shares,
        "cake_notional_usd": round(cake_notional, 0),
        "cake_risk_usd": round(actual_cake_risk, 0),
        "cake_notional_capped": notional_capped,
        "full_linear_shares": full_linear_shares,
        "full_linear_notional_usd": round(full_linear_notional, 0),
        "full_linear_risk_usd": round(full_linear_risk, 0),
        "linear_rr": round(linear_rr, 2),
        "passes_5x_staged": passes_5x_staged,
        "recommended_vehicle": recommended_vehicle,
        "verdict_badge": verdict_badge,
        "strikes": {"K1": k1, "K2": k2, "K3": k3},
        "est_asks": {"K1": round(p1, 2), "K2": round(p2, 2), "K3": round(p3, 2)},
        "ladder_label": f"{ladder_str} (~{dte}d)",
        "ladder_cost_1set_usd": round(ladder_cost_1set_usd, 0),
        "ladder_sets_for_cherry": ladder_sets,
        "cherry_budget_usd": round(cherry_risk_usd, 0),
        "actual_cherry_cost_usd": round(actual_cherry_cost, 0),
        "staged_rr_at_target": round(staged_rr, 2),
        "tail_rr_plus20pct": round(tail_rr, 2),
        "cake_label": f"{action} {cake_shares:,} sh{cap_tag}",
        "cherry_sizing_note": cherry_note,
        "summary": summary_str,
    }


def format_execution_cell(
    item: dict[str, Any], mode: Literal["options", "mes", "both", "jdb_original"]
) -> tuple[str, str]:
    """Return (instrument_col, sizing_col) formatted cleanly for options, mes, both, or jdb_original."""
    if mode == "jdb_original":
        orig = item.get("jdb_original_proposal", {})
        if not orig:
            return "—", "—"
        if orig.get("passes_5x_staged"):
            inst = f"**{orig['cake_label']}** + `{orig['ladder_label']}`"
            sizing = (
                f"**`PASS {orig['staged_rr_at_target']}x`** (Tail `{orig['tail_rr_plus20pct']}x`) · "
                f"Cake risk `${orig['cake_risk_usd']:,.0f}` (handoff `{orig['strikes']['K1']:g}`) · "
                f"Cherry: {orig['cherry_sizing_note']}"
            )
            return inst, sizing
        if orig.get("recommended_vehicle") == "linear_only":
            inst = f"**`{orig['action']} {orig['full_linear_shares']:,} sh`** *(100% Linear; skip ladder)*"
            sizing = (
                f"**`Linear {orig['linear_rr']}x`** (risk `${orig['full_linear_risk_usd']:,.0f}`) · "
                f"Ladder `{orig['ladder_label']}` **FAILS 5x (`{orig['staged_rr_at_target']}x`)**"
            )
            return inst, sizing
        inst = f"~~{orig['cake_label']}~~ *(FAIL <5x)*"
        sizing = f"**`FAIL {orig['staged_rr_at_target']}x`** (Linear `{orig['linear_rr']}x` < 5x gate)"
        return inst, sizing

    sp = item.get("option_spread", {})
    fp = item.get("futures_proposal", {})
    sp_legs = sp.get("legs_label", "—")
    sp_meta = f"**`{sp['est_spread_rr']}x`** (debit `~${sp['est_debit']}`, {sp['sizing_note']})" if sp else "—"

    if mode == "options":
        return f"`{sp_legs}`", sp_meta

    if mode == "mes":
        if fp.get("supported"):
            if fp.get("fits_1r"):
                return f"**CME `{fp['micro_symbol']}`** (`{fp['action']}`)", f"{fp['summary']} · *{fp['cake_cherry_note']}*"
            return f"`{fp['micro_symbol']}` *(>1R -> Opts)*", f"{fp['summary']} · Fallback: `{sp_legs}` ({sp_meta})"
        return f"Opts fallback: `{sp_legs}`", f"No CME Micro -> {sp_meta}"

    # mode == "both"
    if fp.get("supported"):
        fut_str = f"**`{fp['micro_symbol']}`:** {fp['summary']}"
        return f"`{sp_legs}` / CME `{fp['micro_symbol']}`", f"Opts: {sp_meta} <br> Fut: {fut_str}"
    return f"`{sp_legs}` *(Opts only)*", sp_meta
