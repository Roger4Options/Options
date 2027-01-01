"""EU-friendly execution instruments: Defined-Risk Vertical Option Spreads & CME Micro/E-Mini Futures."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from options_lab.core.pricing import black_scholes_price, round_exchange_strike
from options_lab.core.types import (
    CmeFuturesSpecDict,
    FuturesProposalDict,
    JdbOriginalProposalDict,
    OptionSpreadProposalDict,
)

# CME Micro & Full E-Mini Futures Mapping (100% EU-tradable LONG & SHORT, zero PRIIPs/short-borrow block)
# D9: Hardcoded initial margins are estimates as of CME_MARGIN_SPEC_AS_OF; always verify live broker margin in IBKR.
InstrumentMode = Literal["auto", "options", "mes", "emini", "both", "jdb_original"]
VALID_INSTRUMENT_MODES: frozenset[str] = frozenset({"auto", "options", "mes", "emini", "both", "jdb_original"})

CME_MARGIN_SPEC_AS_OF = "2026-12-15"

# Reference USD value per 1 Yahoo raw quote unit (LSE `.L` is quoted in GBp pence -> GBP/100 * 1.27 USD)
_SUFFIX_USD_PER_QUOTE_UNIT: dict[str, float] = {
    ".L": 1.27 / 100.0,
    ".DE": 1.08,
    ".PA": 1.08,
    ".AS": 1.08,
    ".MI": 1.08,
    ".MC": 1.08,
    ".SW": 1.13,
    ".CO": 0.145,
    ".ST": 0.095,
    ".OL": 0.092,
    ".TO": 0.72,
    ".HK": 0.128,
    ".T": 0.0066,
}


def is_direct_future_symbol(symbol: str) -> bool:
    """Return True for direct Yahoo continuous futures contracts (e.g. `CL=F`, `GC=F`, `6E=F`)."""
    return str(symbol or "").strip().upper().endswith("=F")


def round_market_price(val: float) -> float:
    """Round market price while preserving FX / micro-priced futures precision."""
    a = abs(float(val))
    if a == 0.0:
        return 0.0
    if a < 0.1:
        return round(float(val), 5)
    if a < 5.0:
        return round(float(val), 4)
    return round(float(val), 2)


def format_market_price(val: float, *, compact: bool = False) -> str:
    """Format market/futures price cleanly across FX (1.0603), Energy (80.39), and Index (7,365)."""
    a = abs(float(val))
    if a < 0.1:
        return f"{val:.5f}"
    if a < 5.0:
        return f"{val:.4f}"
    if a < 100.0:
        return f"{val:.2f}"
    if compact and a >= 1000.0:
        return f"{val:,.0f}"
    return f"{val:,.2f}"


def quote_price_to_usd_multiplier(symbol: str) -> float:
    """Return USD value per 1 raw Yahoo Finance quote unit (handles LSE `.L` GBp pence and FX)."""
    s = str(symbol or "").strip().upper()
    for suffix, mult in _SUFFIX_USD_PER_QUOTE_UNIT.items():
        if s.endswith(suffix):
            return mult
    return 1.0


CME_FUTURES_SPECS: dict[str, CmeFuturesSpecDict] = {
    # ETF-to-CME Micro/E-Mini proxies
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
    # Direct CME Continuous Futures (=F) — Indices, Metals, Energy, FX, Rates, Agri, Crypto
    "ES=F": {
        "micro": "MES", "full": "ES", "ratio": 10,
        "price_mult": 1.0, "micro_pt_val": 5.0, "micro_margin": 1500.0,
        "name": "Micro E-mini S&P 500",
    },
    "NQ=F": {
        "micro": "MNQ", "full": "NQ", "ratio": 10,
        "price_mult": 1.0, "micro_pt_val": 2.0, "micro_margin": 2100.0,
        "name": "Micro E-mini Nasdaq-100",
    },
    "RTY=F": {
        "micro": "M2K", "full": "RTY", "ratio": 10,
        "price_mult": 1.0, "micro_pt_val": 5.0, "micro_margin": 900.0,
        "name": "Micro E-mini Russell 2000",
    },
    "YM=F": {
        "micro": "MYM", "full": "YM", "ratio": 10,
        "price_mult": 1.0, "micro_pt_val": 0.5, "micro_margin": 1100.0,
        "name": "Micro E-mini Dow",
    },
    "GC=F": {
        "micro": "MGC", "full": "GC", "ratio": 10,
        "price_mult": 1.0, "micro_pt_val": 10.0, "micro_margin": 1600.0,
        "name": "Micro Gold (10 oz)",
    },
    "SI=F": {
        "micro": "SIL", "full": "SI", "ratio": 5,
        "price_mult": 1.0, "micro_pt_val": 1000.0, "micro_margin": 3600.0,
        "name": "Micro Silver (1,000 oz)",
    },
    "HG=F": {
        "micro": "MHG", "full": "HG", "ratio": 10,
        "price_mult": 1.0, "micro_pt_val": 2500.0, "micro_margin": 900.0,
        "name": "Micro Copper (2,500 lbs)",
    },
    "CL=F": {
        "micro": "MCL", "full": "CL", "ratio": 10,
        "price_mult": 1.0, "micro_pt_val": 100.0, "micro_margin": 850.0,
        "name": "Micro WTI Crude Oil (100 bbl)",
    },
    "NG=F": {
        "micro": "MNG", "full": "NG", "ratio": 10,
        "price_mult": 1.0, "micro_pt_val": 1000.0, "micro_margin": 550.0,
        "name": "Micro Henry Hub Natural Gas",
    },
    "6E=F": {
        "micro": "M6E", "full": "6E", "ratio": 10,
        "price_mult": 1.0, "micro_pt_val": 12500.0, "micro_margin": 350.0,
        "name": "Micro EUR/USD FX",
    },
    "6B=F": {
        "micro": "M6B", "full": "6B", "ratio": 10,
        "price_mult": 1.0, "micro_pt_val": 6250.0, "micro_margin": 300.0,
        "name": "Micro GBP/USD FX",
    },
    "ZN=F": {
        "micro": "ZN", "full": "ZN", "ratio": 1,
        "price_mult": 1.0, "micro_pt_val": 1000.0, "micro_margin": 2200.0,
        "name": "10-Year US Treasury Note",
    },
    "ZB=F": {
        "micro": "ZB", "full": "ZB", "ratio": 1,
        "price_mult": 1.0, "micro_pt_val": 1000.0, "micro_margin": 3800.0,
        "name": "30-Year US Treasury Bond",
    },
    "ZC=F": {
        "micro": "XC", "full": "ZC", "ratio": 5,
        "price_mult": 1.0, "micro_pt_val": 10.0, "micro_margin": 300.0,
        "name": "Mini-Sized Corn (1,000 bu)",
    },
    "ZW=F": {
        "micro": "XW", "full": "ZW", "ratio": 5,
        "price_mult": 1.0, "micro_pt_val": 10.0, "micro_margin": 400.0,
        "name": "Mini-Sized Chicago Wheat (1,000 bu)",
    },
    "ZS=F": {
        "micro": "XK", "full": "ZS", "ratio": 5,
        "price_mult": 1.0, "micro_pt_val": 10.0, "micro_margin": 600.0,
        "name": "Mini-Sized Soybeans (1,000 bu)",
    },
    "BTC=F": {
        "micro": "MBT", "full": "BTC", "ratio": 50,
        "price_mult": 1.0, "micro_pt_val": 0.1, "micro_margin": 2000.0,
        "name": "Micro Bitcoin (0.1 BTC)",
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
) -> FuturesProposalDict:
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

    direct_fut = is_direct_future_symbol(ticker)
    if micros == 0:
        full_cts = 0
        rem_micros = 0
        if max_by_risk == 0:
            fallback_hint = "wait for tighter stop or scale 1R" if direct_fut else "use EU Option Spread instead"
            size_label = f"0x {spec['micro']} (1x stop risk ${risk_per_micro:,.0f} > 1R=${risk_usd:,.0f} -> {fallback_hint})"
        else:
            fallback_hint = "exceeds futures margin cap" if direct_fut else "use EU Option Spread"
            size_label = f"0x {spec['micro']} (margin ${margin_1:,.0f} > {max_margin_pct*100:.0f}% sleeve cap -> {fallback_hint})"
        actual_risk = 0.0
        actual_margin = 0.0
        cake_cherry_note = (
            f"1x {spec['micro']} exceeds 1R (${risk_usd:,.0f}); wait for tighter pullback or scale up."
            if direct_fut
            else "Insufficient 1R for 1 micro; use defined-risk vertical option spread."
        )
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
        if direct_fut:
            cake_cherry_note = f"Direct CME {size_str} ({spec['name']}, 23h Globex liquidity, zero theta drag)"
        elif micros >= 2 and cherry_usd >= 150.0:
            cake_cherry_note = f"Cake+Cherry option: {cake_micros}x {spec['micro']} + ${cherry_usd:,.0f} in OTM option spread/ladder"
        else:
            cake_cherry_note = f"Pure linear {size_str} (100% risk in futures; add options once 1R allows >=2 micros)"

    ratio = spec["ratio"]
    full_pt_val = pt_val * ratio
    full_margin = margin_1 * ratio
    risk_per_full = risk_per_micro * ratio
    reward_per_full = reward_per_micro * ratio
    fits_full_emini = full_cts >= 1
    primary_future_instrument = "cme_emini_future" if fits_full_emini else "cme_micro_future"
    action = "BUY" if direction == "long" else "SELL"
    e_s = format_market_price(fut_entry, compact=True)
    sl_s = format_market_price(fut_stop, compact=True)
    t_s = format_market_price(fut_target, compact=True)
    if fits_full_emini:
        emini_risk = full_cts * risk_per_full
        emini_margin = full_cts * full_margin
        emini_summary = (
            f"{action} {full_cts}x {spec['full']} (risk ${emini_risk:,.0f}, margin ${emini_margin:,.0f}) · "
            f"E~{e_s} SL~{sl_s} T~{t_s} ({rr:.1f}x)"
        )
    else:
        emini_risk = 0.0
        emini_margin = 0.0
        alt_hint = f"use {spec['micro']}" if direct_fut else f"use {spec['micro']} or EU Option Spread"
        emini_summary = (
            f"0x {spec['full']} (1x full stop risk ${risk_per_full:,.0f} > 1R=${risk_usd:,.0f} -> {alt_hint})"
        )

    return {
        "supported": True,
        "micro_symbol": spec["micro"],
        "full_symbol": spec["full"],
        "ratio": ratio,
        "contract_name": spec["name"],
        "action": action,
        "fut_entry": round_market_price(fut_entry),
        "fut_stop": round_market_price(fut_stop),
        "fut_target": round_market_price(fut_target),
        "stop_pts": round_market_price(stop_pts),
        "risk_per_micro_usd": round(risk_per_micro, 0),
        "reward_per_micro_usd": round(reward_per_micro, 0),
        "risk_per_full_usd": round(risk_per_full, 0),
        "reward_per_full_usd": round(reward_per_full, 0),
        "notional_per_micro_usd": round(notional_1, 0),
        "margin_per_micro_usd": margin_1,
        "margin_per_full_usd": full_margin,
        "full_pt_val": full_pt_val,
        "micro_contracts": micros,
        "full_contracts": full_cts,
        "rem_micros": rem_micros,
        "fits_full_emini": fits_full_emini,
        "emini_risk_usd": round(emini_risk, 0),
        "emini_margin_usd": round(emini_margin, 0),
        "emini_summary": emini_summary,
        "primary_future_instrument": primary_future_instrument,
        "rr": round(rr, 2),
        "actual_risk_usd": round(actual_risk, 0),
        "actual_margin_usd": round(actual_margin, 0),
        "fits_1r": micros >= 1,
        "summary": f"{action} {size_label} · E~{e_s} SL~{sl_s} T~{t_s} ({rr:.1f}x)",
        "cake_cherry_note": cake_cherry_note,
    }


def build_vertical_spread_proposal(
    direction: Literal["long", "short"],
    ref_price: float,
    target_price: float,
    rvol: float,
    risk_usd: float,
    acfg: Any,
    symbol: str = "",
) -> OptionSpreadProposalDict:
    """
    Build an EU-trader-friendly Defined-Risk Vertical Debit Spread (no stock shorting required):
      - SHORT setup -> Bear Put Debit Spread (Buy higher-strike Put / Sell lower-strike Put)
      - LONG setup  -> Bull Call Debit Spread (Buy lower-strike Call / Sell higher-strike Call)
    """
    if ref_price <= 0 or target_price <= 0 or risk_usd <= 0:
        return {}
    px_usd_mult = quote_price_to_usd_multiplier(symbol)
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
    cost_per_contract = est_debit * 100.0 * px_usd_mult
    max_profit_per_contract = max_profit_per_sh * 100.0 * px_usd_mult
    contracts = int(risk_usd // cost_per_contract) if cost_per_contract > 0 else 0
    exact_contracts = risk_usd / cost_per_contract if cost_per_contract > 0 else 0.0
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
        "max_profit_per_contract_usd": round(max_profit_per_contract, 0),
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
    symbol: str = "",
) -> JdbOriginalProposalDict:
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

    # M4 fix: convert raw quote currency (e.g. LSE `.L` GBp pence or EUR) into USD before share sizing
    px_usd_mult = quote_price_to_usd_multiplier(symbol)
    entry_usd = entry_price * px_usd_mult
    stop_dist_usd = stop_dist * px_usd_mult

    cake_risk_usd = risk_usd * (2.0 / 3.0)
    cherry_risk_usd = risk_usd * (1.0 / 3.0)

    # Linear Cake shares (respecting 50% max notional cap in USD)
    max_notional = account_size * 0.50
    raw_cake_shares = cake_risk_usd / stop_dist_usd
    cake_shares = int(min(raw_cake_shares, max_notional / entry_usd))
    cake_notional = cake_shares * entry_usd
    actual_cake_risk = cake_shares * stop_dist_usd
    notional_capped = (raw_cake_shares * entry_usd) > max_notional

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
    for k, ivm in zip((k1, k2, k3), iv_mults, strict=False):
        theo = black_scholes_price(entry_price, k, t_years, rfr, iv_base * ivm, opt_type)
        est_asks.append(max(0.05, theo * (1.0 + slip)))

    p1, p2, p3 = est_asks
    ladder_cost_1set_usd = (p1 + p2 + p3) * 100.0 * px_usd_mult
    ladder_sets = int(cherry_risk_usd // ladder_cost_1set_usd) if ladder_cost_1set_usd > 0 else 0
    ladder_affordable = ladder_sets >= 1
    actual_cherry_cost = (ladder_sets * ladder_cost_1set_usd) if ladder_affordable else 0.0

    # M3 fix: only compute Cake+Cherry staged payoff when >= 1 full 3-strike ladder set is actually affordable!
    # Never fabricate fractional ladder R/R or clamp 0 unaffordable sets up to 1.
    cake_profit_at_k1 = abs(k1 - entry_price) * px_usd_mult * cake_shares
    min_rr_gate = float(getattr(acfg, "min_rr", 5.0))
    linear_rr = target_dist / stop_dist if stop_dist > 0 else 0.0
    full_linear_shares = int(min(risk_usd / stop_dist_usd, max_notional / entry_usd))
    full_linear_notional = full_linear_shares * entry_usd
    full_linear_risk = full_linear_shares * stop_dist_usd

    if ladder_affordable:
        k1_payoff_at_k2 = abs(k2 - k1) * 100.0 * px_usd_mult * ladder_sets
        k2_payoff_at_k3 = abs(k3 - k2) * 100.0 * px_usd_mult * ladder_sets
        k3_tail_payoff = (0.20 * target_dist) * 100.0 * px_usd_mult * ladder_sets
        total_deployed_risk = max(1.0, actual_cake_risk + actual_cherry_cost)
        net_cherry_k3 = k1_payoff_at_k2 + k2_payoff_at_k3 - actual_cherry_cost
        net_cake_cherry_k3 = cake_profit_at_k1 + net_cherry_k3
        staged_rr = net_cake_cherry_k3 / total_deployed_risk
        tail_rr = (net_cake_cherry_k3 + k3_tail_payoff) / total_deployed_risk
        passes_5x_staged = staged_rr >= min_rr_gate
    else:
        total_deployed_risk = max(1.0, actual_cake_risk)
        staged_rr = 0.0
        tail_rr = 0.0
        passes_5x_staged = False

    recommended_vehicle = "cake_cherry" if passes_5x_staged else ("linear_only" if linear_rr >= min_rr_gate else "skip_below_5x")

    action = "BUY" if direction == "long" else "SHORT"
    ladder_str = f"{k1:g}{leg_tag}/{k2:g}{leg_tag}/{k3:g}{leg_tag}"
    cherry_note = (
        f"{ladder_sets}x sets ({ladder_sets}x each strike, cost ${ladder_sets * ladder_cost_1set_usd:,.0f})"
        if ladder_affordable
        else f"0x affordable (1x min set costs ${ladder_cost_1set_usd:,.0f} > 1/3R=${cherry_risk_usd:,.0f})"
    )
    cap_tag = " [50% cap]" if notional_capped else ""
    if passes_5x_staged:
        verdict_badge = "PASS >=5x"
        summary_str = (
            f"[PASS >=5x] Cake: {action} {cake_shares:,} sh (${cake_notional:,.0f}, risk ${actual_cake_risk:,.0f}, exit @ {k1:g}) · "
            f"Cherry: {ladder_str} {cherry_note} · Staged R/R {staged_rr:.1f}x (Tail {tail_rr:.1f}x)"
        )
    elif not ladder_affordable and linear_rr >= min_rr_gate:
        verdict_badge = "LADDER UNAFFORDABLE (0 sets) -> USE LINEAR ONLY"
        summary_str = (
            f"[LADDER UNAFFORDABLE (1x=${ladder_cost_1set_usd:,.0f} > 1/3R=${cherry_risk_usd:,.0f}) -> USE 100% LINEAR] "
            f"{action} {full_linear_shares:,} sh (${full_linear_notional:,.0f}, risk ${full_linear_risk:,.0f}, "
            f"Linear R/R {linear_rr:.1f}x to {target_price:g})"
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


def _score_futures_candidates(fp: dict[str, Any], default_1r_usd: float) -> list[dict[str, Any]]:
    """Build scored CME E-Mini and Micro futures candidate vehicles."""
    out: list[dict[str, Any]] = []
    if not fp.get("supported"):
        return out
    if fp.get("fits_full_emini"):
        full_cts = int(fp.get("full_contracts", 1))
        risk_u = float(fp.get("emini_risk_usd") or fp.get("actual_risk_usd") or default_1r_usd)
        bp_u = float(fp.get("emini_margin_usd") or fp.get("actual_margin_usd") or 1.0)
        rr = float(fp.get("rr", 0.0) or 0.0)
        max_prof = round(risk_u * rr, 2)
        roi_bp = round((max_prof / bp_u) * 100.0, 1) if bp_u > 0 else 0.0
        score = (100.0 if rr >= 5.0 else 65.0) + min(rr, 15.0) * 3.0 + min(roi_bp, 600.0) * 0.05 + 18.0
        out.append(
            {
                "instrument": "cme_emini_future",
                "label": f"CME E-Mini {fp['full_symbol']} ({full_cts}x)",
                "qty": full_cts,
                "bp_usd": round(bp_u, 2),
                "risk_usd": round(risk_u, 2),
                "max_profit_usd": max_prof,
                "rr": round(rr, 2),
                "roi_on_bp_pct": roi_bp,
                "fits_1r": True,
                "score": round(score, 2),
                "summary": fp["emini_summary"],
                "reason": f"Full E-Mini {fp['full_symbol']} saves 10x micro fees · {rr:.1f}x linear R/R · +{roi_bp:.0f}% on margin",
            }
        )
    if fp.get("fits_1r"):
        micros = int(fp.get("micro_contracts", 1))
        risk_u = float(fp.get("actual_risk_usd") or default_1r_usd)
        bp_u = float(fp.get("actual_margin_usd") or 1.0)
        rr = float(fp.get("rr", 0.0) or 0.0)
        max_prof = round(risk_u * rr, 2)
        roi_bp = round((max_prof / bp_u) * 100.0, 1) if bp_u > 0 else 0.0
        score = (100.0 if rr >= 5.0 else 65.0) + min(rr, 15.0) * 3.0 + min(roi_bp, 600.0) * 0.05 + 12.0
        out.append(
            {
                "instrument": "cme_micro_future",
                "label": f"CME Micro {fp['micro_symbol']} ({micros}x)",
                "qty": micros,
                "bp_usd": round(bp_u, 2),
                "risk_usd": round(risk_u, 2),
                "max_profit_usd": max_prof,
                "rr": round(rr, 2),
                "roi_on_bp_pct": roi_bp,
                "fits_1r": True,
                "score": round(score, 2),
                "summary": fp["summary"],
                "reason": f"Zero theta/skew drag · {rr:.1f}x linear R/R · +{roi_bp:.0f}% on margin",
            }
        )
    return out


def _score_spread_candidate(sp: dict[str, Any], default_1r_usd: float) -> dict[str, Any] | None:
    """Build a scored EU defined-risk vertical option spread candidate."""
    if not sp:
        return None
    qty = max(1, int(sp.get("contracts_for_1R", 0) or 1))
    fits_sp = bool(sp.get("contracts_for_1R", 0) >= 1)
    risk_u = float(sp.get("total_max_risk_usd", default_1r_usd))
    rr = float(sp.get("est_spread_rr", 0.0) or 0.0)
    max_prof_1 = float(sp.get("max_profit_per_contract_usd") or 0.0)
    max_prof = round(max_prof_1 * qty if max_prof_1 > 0 else (risk_u * rr), 2)
    roi_bp = round((max_prof / risk_u) * 100.0, 1) if risk_u > 0 else 0.0
    score = (
        (92.0 if (fits_sp and rr >= 4.0) else (72.0 if fits_sp else 40.0))
        + min(rr, 15.0) * 2.8
        + min(roi_bp, 600.0) * 0.04
        + (8.0 if fits_sp else 0.0)
    )
    spread_label = str(sp.get("strategy") or sp.get("spread_name") or "Option Spread")
    return {
        "instrument": "option_spread",
        "label": f"EU {spread_label} ({qty}x)",
        "qty": qty,
        "bp_usd": round(risk_u, 2),
        "risk_usd": round(risk_u, 2),
        "max_profit_usd": max_prof,
        "rr": round(rr, 2),
        "roi_on_bp_pct": roi_bp,
        "fits_1r": fits_sp,
        "score": round(score, 2),
        "summary": f"{sp.get('legs_label', '—')} (R/R {rr}x, {sp.get('sizing_note', '')})",
        "reason": f"Defined-risk EU spread · {rr:.1f}x R/R · +{roi_bp:.0f}% on debit (no gap risk)",
    }


def _score_jdb_original_candidate(orig: dict[str, Any], default_1r_usd: float) -> dict[str, Any] | None:
    """Build a scored Original JDB (Cake+Cherry) or 100% Linear Shares candidate."""
    if not orig:
        return None
    if orig.get("passes_5x_staged"):
        risk_u = round(float(orig.get("cake_risk_usd", 0.0)) + float(orig.get("actual_cherry_cost_usd", 0.0)), 2)
        bp_u = round(float(orig.get("cake_notional_usd", 0.0)) + float(orig.get("actual_cherry_cost_usd", 0.0)), 2)
        rr = float(orig.get("staged_rr_at_target", 0.0) or 0.0)
        max_prof = round(risk_u * rr, 2)
        roi_bp = round((max_prof / bp_u) * 100.0, 1) if bp_u > 0 else 0.0
        score = 96.0 + min(rr, 15.0) * 3.0 + min(roi_bp, 600.0) * 0.04
        return {
            "instrument": "jdb_original",
            "label": f"JDB Original Cake+Cherry ({orig.get('cake_shares', 1)} sh)",
            "qty": max(1, int(orig.get("cake_shares", 1))),
            "bp_usd": bp_u,
            "risk_usd": risk_u,
            "max_profit_usd": max_prof,
            "rr": round(rr, 2),
            "roi_on_bp_pct": roi_bp,
            "fits_1r": True,
            "score": round(score, 2),
            "summary": orig.get("summary", "—"),
            "reason": f"Staged {rr:.1f}x R/R + uncapped K1/K2/K3 tail convexity ({orig.get('tail_rr_plus20pct', rr)}x tail)",
        }
    if orig.get("recommended_vehicle") == "linear_only":
        risk_u = float(orig.get("full_linear_risk_usd", default_1r_usd))
        bp_u = float(orig.get("full_linear_notional_usd", default_1r_usd))
        rr = float(orig.get("linear_rr", 0.0) or 0.0)
        max_prof = round(risk_u * rr, 2)
        roi_bp = round((max_prof / bp_u) * 100.0, 1) if bp_u > 0 else 0.0
        score = 82.0 + min(rr, 15.0) * 2.5 + min(roi_bp, 600.0) * 0.03
        return {
            "instrument": "linear_shares",
            "label": f"100% Linear Shares ({orig.get('full_linear_shares', 1)} sh)",
            "qty": max(1, int(orig.get("full_linear_shares", 1))),
            "bp_usd": round(bp_u, 2),
            "risk_usd": round(risk_u, 2),
            "max_profit_usd": max_prof,
            "rr": round(rr, 2),
            "roi_on_bp_pct": roi_bp,
            "fits_1r": True,
            "score": round(score, 2),
            "summary": orig.get("summary", "—"),
            "reason": f"Pure linear {rr:.1f}x R/R (option ladder overpriced)",
        }
    return None


def select_most_efficient_instrument(item: Mapping[str, Any], default_1r_usd: float) -> dict[str, Any]:
    """
    Evaluate all available JDB execution instruments for a setup
    (CME Full E-Mini, CME Micro, EU Vertical Option Spread, Original JDB Cake+Cherry, Linear Shares)
    and recommend the single most capital- & R/R-efficient vehicle.
    """
    candidates = _score_futures_candidates(item.get("futures_proposal") or {}, default_1r_usd)
    sp_cand = _score_spread_candidate(item.get("option_spread") or {}, default_1r_usd)
    if sp_cand is not None:
        candidates.append(sp_cand)
    orig_cand = _score_jdb_original_candidate(item.get("jdb_original_proposal") or {}, default_1r_usd)
    if orig_cand is not None:
        candidates.append(orig_cand)

    if not candidates:
        fp = item.get("futures_proposal") or {}
        if fp.get("supported"):
            risk_1 = float(fp.get("risk_per_micro_usd") or default_1r_usd)
            bp_1 = float(fp.get("margin_per_micro_usd") or default_1r_usd)
            rew_1 = float(fp.get("reward_per_micro_usd") or 0.0)
            rr_1 = float(fp.get("rr") or 0.0)
            roi_1 = round((rew_1 / bp_1) * 100.0, 1) if bp_1 > 0 else 0.0
            return {
                "best_instrument": "cme_micro_future",
                "best_label": f"CME {fp['micro_symbol']} (0x · >1R)",
                "qty": 0,
                "bp_usd": round(bp_1, 2),
                "risk_usd": round(risk_1, 2),
                "max_profit_usd": round(rew_1, 2),
                "rr": round(rr_1, 2),
                "roi_on_bp_pct": roi_1,
                "reason": f"1x {fp['micro_symbol']} stop (${risk_1:,.0f}) > 1R (${default_1r_usd:,.0f}) — wait for tighter stop or scale 1R",
                "summary": str(fp.get("summary") or "—"),
                "alternatives": [],
            }
        return {
            "best_instrument": "option_spread",
            "best_label": "EU Option Spread",
            "qty": 1,
            "bp_usd": round(default_1r_usd, 2),
            "risk_usd": round(default_1r_usd, 2),
            "max_profit_usd": 0.0,
            "rr": 0.0,
            "roi_on_bp_pct": 0.0,
            "reason": "Default defined-risk spread",
            "summary": "—",
            "alternatives": [],
        }

    candidates.sort(key=lambda c: (-c["score"], -c["rr"], -c["roi_on_bp_pct"]))
    best = candidates[0]
    return {
        "best_instrument": best["instrument"],
        "best_label": best["label"],
        "qty": best["qty"],
        "bp_usd": best["bp_usd"],
        "risk_usd": best["risk_usd"],
        "max_profit_usd": best["max_profit_usd"],
        "rr": best["rr"],
        "roi_on_bp_pct": best["roi_on_bp_pct"],
        "reason": best["reason"],
        "summary": best["summary"],
        "alternatives": [
            {
                "instrument": c["instrument"],
                "label": c["label"],
                "rr": c["rr"],
                "roi_on_bp_pct": c["roi_on_bp_pct"],
                "bp_usd": c["bp_usd"],
                "risk_usd": c["risk_usd"],
            }
            for c in candidates
        ],
    }


def format_execution_cell(
    item: dict[str, Any], mode: Literal["auto", "options", "mes", "emini", "both", "jdb_original"]
) -> tuple[str, str]:
    """Return (instrument_col, sizing_col) formatted cleanly for auto, options, mes, emini, both, or jdb_original."""
    if mode == "auto":
        best = select_most_efficient_instrument(item, default_1r_usd=float(item.get("option_spread", {}).get("total_max_risk_usd", 500.0) or 500.0))
        return f"**BEST: `{best['best_label']}`**", f"{best['summary']} · *{best['reason']}*"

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
    if fp.get("supported") and not sp:
        sym_tag = fp["full_symbol"] if fp.get("fits_full_emini") else fp["micro_symbol"]
        if fp.get("fits_1r"):
            return f"**CME `{sym_tag}`** (`{fp['action']}`)", f"{fp['summary']} · *{fp['cake_cherry_note']}*"
        return f"CME `{fp['micro_symbol']}` *(0x · >1R)*", fp["summary"]
    sp_legs = sp.get("legs_label", "—")
    sp_meta = f"**`{sp['est_spread_rr']}x`** (debit `~${sp['est_debit']}`, {sp['sizing_note']})" if sp else "—"

    if mode == "options":
        return f"`{sp_legs}`", sp_meta

    if mode == "emini":
        if fp.get("supported"):
            if fp.get("fits_full_emini"):
                return f"**CME `{fp['full_symbol']}`** (`{fp['action']}`)", fp["emini_summary"]
            if fp.get("fits_1r"):
                return f"`{fp['full_symbol']}` *(>1R -> `{fp['micro_symbol']}`)*", f"{fp['emini_summary']} · Micro: {fp['summary']}"
            return f"`{fp['full_symbol']}` *(>1R -> Opts)*", f"{fp['emini_summary']} · Fallback: `{sp_legs}` ({sp_meta})"
        return f"Opts fallback: `{sp_legs}`", f"No CME E-Mini -> {sp_meta}"

    if mode == "mes":
        if fp.get("supported"):
            if fp.get("fits_1r"):
                sym_tag = fp["full_symbol"] if fp.get("fits_full_emini") else fp["micro_symbol"]
                return f"**CME `{sym_tag}`** (`{fp['action']}`)", f"{fp['summary']} · *{fp['cake_cherry_note']}*"
            return f"`{fp['micro_symbol']}` *(>1R -> Opts)*", f"{fp['summary']} · Fallback: `{sp_legs}` ({sp_meta})"
        return f"Opts fallback: `{sp_legs}`", f"No CME Micro -> {sp_meta}"

    # mode == "both"
    if fp.get("supported"):
        sym_tag = f"{fp['full_symbol']}/{fp['micro_symbol']}"
        fut_str = f"**`{sym_tag}`:** {fp['summary']}"
        return f"`{sp_legs}` / CME `{sym_tag}`", f"Opts: {sp_meta} <br> Fut: {fut_str}"
    return f"`{sp_legs}` *(Opts only)*", sp_meta
