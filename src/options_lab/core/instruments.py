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


def format_execution_cell(item: dict[str, Any], mode: Literal["options", "mes", "both"]) -> tuple[str, str]:
    """Return (instrument_col, sizing_col) formatted cleanly for options, mes, or both."""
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
