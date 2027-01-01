"""
Multi-Strategy Live IBKR Option Chain Engine & Spread Auditor Auto-Fill.

Supports all 4 option sleeves in Options Lab:
  1. JDB Vertical Debit Spreads (2-leg Call/Put debit spread + Broker Spread Auditor auto-fill)
  2. TimeFlies 5-Leg (Combo A Put Diagonal + Combo B Call BWB)
  3. Jade Lizard 4-Leg (Defined-Risk Put Spread + Call Spread + live `Mid Credit >= Call Width` check)
  4. VIX Panic Curl B1 (30-DTE XSP Put Credit Spread)

When TWS / IB Gateway Paper is connected, returns real IBKR Bid/Ask/Mid/IV/Greeks/OI (`ibkr_live` /
`ibkr_delayed`) and flags any leg with `half-spread > 5%` or `open_interest < 100`.
When offline or `ib_async` is not installed, seamlessly falls back to Black-Scholes (`bs_estimate`).
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from options_lab.app.visualizer import evaluate_custom_broker_spread
from options_lab.broker.ibkr_tws import (
    IBKRTWSAdapter,
    format_iso_expiry,
    normalize_ibkr_expiry,
)
from options_lab.broker.types import (
    LiveChainQuoteResultDict,
    LiveNetGreeksDict,
    LiveOptionQuoteDict,
    OptionLegRequestDict,
    PricingSource,
    TWSAccountMode,
)
from options_lab.core.calendar import previous_us_trading_day
from options_lab.core.pricing import bs_price_and_greeks


def default_jdb_expiry(today: dt.date | None = None, target_dte: int = 180) -> str:
    """Return the OCC-adjusted 3rd-Friday monthly option expiry closest to `today + target_dte`."""
    ref = today or dt.date.today()
    target = ref + dt.timedelta(days=max(30, int(target_dte)))

    def _third_friday(year: int, month: int) -> dt.date:
        first = dt.date(year, month, 1)
        offset = (4 - first.weekday()) % 7
        return previous_us_trading_day(first + dt.timedelta(days=offset + 14))

    candidates: list[dt.date] = []
    for delta_m in (-1, 0, 1):
        m0 = target.month - 1 + delta_m
        yr = target.year + (m0 // 12)
        mo = (m0 % 12) + 1
        candidates.append(_third_friday(yr, mo))
    best = min(candidates, key=lambda d: abs((d - target).days))
    return best.isoformat()


def build_jdb_spread_legs(
    symbol: str,
    direction: str,
    long_strike: float,
    short_strike: float,
    *,
    expiry: str | None = None,
    qty: int = 1,
    today: dt.date | None = None,
) -> list[OptionLegRequestDict]:
    """Build 2 option legs for a JDB vertical debit spread."""
    d_norm = str(direction or "short").strip().lower()
    if d_norm not in ("long", "short"):
        raise ValueError(f"Invalid spread direction '{direction}': expected 'long' or 'short'.")
    k_long, k_short = float(long_strike), float(short_strike)
    if k_long <= 0 or k_short <= 0 or abs(k_long - k_short) < 1e-6:
        raise ValueError("Long and short strikes must be positive and distinct.")
    right: Literal["C", "P"] = "P" if d_norm == "short" else "C"
    exp = format_iso_expiry(expiry) if expiry else default_jdb_expiry(today=today)
    q = max(1, int(qty))
    sym = str(symbol).strip().upper()
    return [
        {
            "symbol": sym,
            "expiry": exp,
            "strike": k_long,
            "right": right,
            "action": "BUY",
            "qty": q,
            "label": f"Long {k_long:g}{right}",
        },
        {
            "symbol": sym,
            "expiry": exp,
            "strike": k_short,
            "right": right,
            "action": "SELL",
            "qty": q,
            "label": f"Short {k_short:g}{right}",
        },
    ]


def build_jade_lizard_legs(
    symbol: str,
    expiry: str,
    k_long_put: float,
    k_short_put: float,
    k_short_call: float,
    k_long_call: float,
    *,
    lots: int = 1,
) -> list[OptionLegRequestDict]:
    """Build the 4 option legs for a Defined-Risk Jade Lizard."""
    exp = format_iso_expiry(expiry)
    q = max(1, int(lots))
    sym = str(symbol).strip().upper()
    return [
        {"symbol": sym, "expiry": exp, "strike": float(k_long_put), "right": "P", "action": "BUY", "qty": q, "label": f"Long Put +{k_long_put:g}P"},
        {"symbol": sym, "expiry": exp, "strike": float(k_short_put), "right": "P", "action": "SELL", "qty": q, "label": f"Short Put -{k_short_put:g}P"},
        {"symbol": sym, "expiry": exp, "strike": float(k_short_call), "right": "C", "action": "SELL", "qty": q, "label": f"Short Call -{k_short_call:g}C"},
        {"symbol": sym, "expiry": exp, "strike": float(k_long_call), "right": "C", "action": "BUY", "qty": q, "label": f"Long Call +{k_long_call:g}C"},
    ]


def build_vix_curl_b1_legs(
    symbol: str,
    expiry: str,
    k_short_put: float,
    k_long_put: float,
    *,
    qty: int = 1,
) -> list[OptionLegRequestDict]:
    """Build the 2 legs for VIX Panic Curl B1 (30-DTE Put Credit Spread)."""
    exp = format_iso_expiry(expiry)
    q = max(1, int(qty))
    sym = str(symbol).strip().upper()
    return [
        {"symbol": sym, "expiry": exp, "strike": float(k_short_put), "right": "P", "action": "SELL", "qty": q, "label": f"Short Put -{k_short_put:g}P"},
        {"symbol": sym, "expiry": exp, "strike": float(k_long_put), "right": "P", "action": "BUY", "qty": q, "label": f"Long Put +{k_long_put:g}P"},
    ]


def parse_timeflies_combo_legs(
    symbol: str,
    front_expiry: str,
    back_expiry: str,
    combo_a_text: str,
    combo_b_text: str,
    *,
    lots: int = 1,
) -> list[OptionLegRequestDict]:
    """Parse TimeFlies Combo A (Put Diagonal) + Combo B (Call BWB) strings into 5 IBKR legs."""
    sym = str(symbol).strip().upper()
    f_exp = format_iso_expiry(front_expiry)
    b_exp = format_iso_expiry(back_expiry)
    q_lot = max(1, int(lots))
    legs: list[OptionLegRequestDict] = []

    # Combo A: e.g. "-1x 2026-12-31 600P / +1x 2027-01-08 595P"
    for m in re.finditer(r"([+-])\s*(\d+)x\s+(20\d{2}-\d{2}-\d{2})\s+(\d+(?:\.\d+)?)\s*([CP])", combo_a_text or "", re.IGNORECASE):
        sign, raw_q, exp_s, k_s, r_s = m.groups()
        action: Literal["BUY", "SELL"] = "BUY" if sign == "+" else "SELL"
        right: Literal["C", "P"] = "C" if r_s.upper() == "C" else "P"
        legs.append(
            {
                "symbol": sym,
                "expiry": format_iso_expiry(exp_s),
                "strike": float(k_s),
                "right": right,
                "action": action,
                "qty": int(raw_q) * q_lot,
                "label": f"Combo A {sign}{raw_q}x {float(k_s):g}{right}",
            }
        )

    # Combo B: e.g. "+1x 605C / -2x 610C / +1x 617C (2026-12-31)"
    b_exp_match = re.search(r"\((20\d{2}-\d{2}-\d{2})\)", combo_b_text or "")
    b_use_exp = format_iso_expiry(b_exp_match.group(1)) if b_exp_match else f_exp
    for m in re.finditer(r"([+-])\s*(\d+)x\s+(\d+(?:\.\d+)?)\s*([CP])", combo_b_text or "", re.IGNORECASE):
        sign, raw_q, k_s, r_s = m.groups()
        action_b: Literal["BUY", "SELL"] = "BUY" if sign == "+" else "SELL"
        right_b: Literal["C", "P"] = "C" if r_s.upper() == "C" else "P"
        legs.append(
            {
                "symbol": sym,
                "expiry": b_use_exp,
                "strike": float(k_s),
                "right": right_b,
                "action": action_b,
                "qty": int(raw_q) * q_lot,
                "label": f"Combo B {sign}{raw_q}x {float(k_s):g}{right_b}",
            }
        )

    if len(legs) < 2:
        raise ValueError(
            f"Could not parse TimeFlies legs from Combo A='{combo_a_text}' / Combo B='{combo_b_text}' "
            f"(front={f_exp}, back={b_exp})."
        )
    return legs


def estimate_legs_black_scholes(
    legs: Sequence[OptionLegRequestDict],
    *,
    spot: float,
    iv_pct: float = 22.0,
    rate: float = 0.045,
    today: dt.date | None = None,
) -> list[LiveOptionQuoteDict]:
    """Compute transparent Black-Scholes fallback quotes & Greeks (`pricing_source='bs_estimate'`)."""
    ref = today or dt.date.today()
    vol = max(0.08, min(1.50, float(iv_pct) / 100.0))
    out: list[LiveOptionQuoteDict] = []
    for lg in legs:
        exp_iso = format_iso_expiry(lg["expiry"])
        exp_d = dt.date.fromisoformat(exp_iso)
        t_yr = max(1, (exp_d - ref).days) / 365.0
        opt_t: Literal["call", "put"] = "call" if lg["right"] == "C" else "put"
        px, d, g, th, vg = bs_price_and_greeks(spot, float(lg["strike"]), t_yr, rate, vol, opt_t)
        mid = round(max(0.05, px), 2)
        half_w = max(0.01, round(mid * 0.02, 2))
        bid = round(max(0.01, mid - half_w), 2)
        ask = round(mid + half_w, 2)
        hs_pct = round(((ask - bid) / (2.0 * mid)) * 100.0, 2) if mid > 0 else 0.0
        out.append(
            {
                "symbol": str(lg["symbol"]).upper(),
                "con_id": 0,
                "expiry": exp_iso,
                "strike": float(lg["strike"]),
                "right": lg["right"],
                "action": lg["action"],
                "qty": max(1, int(lg["qty"])),
                "label": str(lg.get("label") or f"{lg['action']} {lg['qty']}x {lg['strike']:g}{lg['right']}"),
                "bid": bid,
                "ask": ask,
                "mid": mid,
                "last": mid,
                "iv_pct": round(vol * 100.0, 2),
                "delta": round(d, 4),
                "gamma": round(g, 5),
                "theta": round(th, 4),
                "vega": round(vg, 4),
                "open_interest": None,
                "volume": None,
                "half_spread_pct": hs_pct,
                "liquidity_ok": True,
                "oi_ok": True,
                "pricing_source": "bs_estimate",
                "warnings": [],
            }
        )
    return out


def _compute_net_greeks(legs: Sequence[LiveOptionQuoteDict]) -> LiveNetGreeksDict:
    d_sum = g_sum = th_sum = v_sum = 0.0
    has_d = has_g = has_th = has_v = False
    for lg in legs:
        sign = 1.0 if lg["action"] == "BUY" else -1.0
        mult = sign * float(lg["qty"]) * 100.0
        if lg["delta"] is not None:
            d_sum += mult * lg["delta"]
            has_d = True
        if lg["gamma"] is not None:
            g_sum += mult * lg["gamma"]
            has_g = True
        if lg["theta"] is not None:
            th_sum += mult * lg["theta"]
            has_th = True
        if lg["vega"] is not None:
            v_sum += mult * lg["vega"]
            has_v = True
    return {
        "delta": round(d_sum, 2) if has_d else None,
        "gamma": round(g_sum, 3) if has_g else None,
        "theta": round(th_sum, 2) if has_th else None,
        "vega": round(v_sum, 2) if has_v else None,
    }


def _compute_net_prices(
    legs: Sequence[LiveOptionQuoteDict],
    price_kind: Literal["debit", "credit"],
) -> tuple[float, float]:
    """Return `(net_mid_points, net_worst_points)` for 1x package (signed by `price_kind`)."""
    net_mid = 0.0
    net_worst = 0.0
    for lg in legs:
        q = max(1, int(lg["qty"]))
        mid = float(lg["mid"] or 0.0)
        bid = float(lg["bid"] if lg["bid"] is not None else mid)
        ask = float(lg["ask"] if lg["ask"] is not None else mid)
        if price_kind == "debit":
            if lg["action"] == "BUY":
                net_mid += q * mid
                net_worst += q * ask
            else:
                net_mid -= q * mid
                net_worst -= q * bid
        else:
            if lg["action"] == "SELL":
                net_mid += q * mid
                net_worst += q * bid
            else:
                net_mid -= q * mid
                net_worst -= q * ask
    return round(net_mid, 4), round(net_worst, 4)


def _build_jade_lizard_checks(
    legs: Sequence[LiveOptionQuoteDict],
    net_mid: float,
    net_worst: float,
    liquidity_ok: bool,
    oi_ok: bool,
    meta: Mapping[str, Any],
) -> tuple[dict[str, object], list[str]]:
    calls = sorted([x for x in legs if x["right"] == "C"], key=lambda x: x["strike"])
    puts = sorted([x for x in legs if x["right"] == "P"], key=lambda x: x["strike"])
    lots = max(1, int(meta.get("lots") or legs[0]["qty"]))
    call_width = round(calls[-1]["strike"] - calls[0]["strike"], 2) if len(calls) == 2 else 0.0
    put_width = round(puts[-1]["strike"] - puts[0]["strike"], 2) if len(puts) == 2 else 0.0
    credit_per_lot = round(net_mid / lots, 4)
    worst_per_lot = round(net_worst / lots, 4)
    no_upside_risk = call_width > 0 and credit_per_lot >= call_width
    total_credit_usd = round(net_mid * 100.0, 2)
    bpr_usd = round(max(0.0, put_width * 100.0 * lots - total_credit_usd), 2)
    verdict = (
        "PASS_ZERO_UPSIDE_RISK"
        if (no_upside_risk and liquidity_ok and oi_ok)
        else ("WARN_LIQUIDITY" if no_upside_risk else "FAIL_UPSIDE_RISK")
    )
    warns: list[str] = []
    if not no_upside_risk and call_width > 0:
        warns.append(
            f"Jade Lizard upside risk check FAILED: live Mid Credit ({credit_per_lot:.2f}) < Call Width ({call_width:.2f})"
        )
    return (
        {
            "call_width_pts": call_width,
            "put_width_pts": put_width,
            "mid_credit_per_lot": credit_per_lot,
            "worst_credit_per_lot": worst_per_lot,
            "total_credit_usd": total_credit_usd,
            "est_bpr_usd": bpr_usd,
            "no_upside_risk": no_upside_risk,
            "verdict": verdict,
        },
        warns,
    )


def _build_strategy_checks(
    strategy: str,
    legs: Sequence[LiveOptionQuoteDict],
    net_mid: float,
    net_worst: float,
    liquidity_ok: bool,
    oi_ok: bool,
    strategy_meta: Mapping[str, Any] | None = None,
) -> tuple[dict[str, object], list[str]]:
    meta = strategy_meta or {}
    checks: dict[str, object] = {}
    extra_warnings: list[str] = []

    if strategy == "jdb_spread" and len(legs) == 2:
        long_leg = next((x for x in legs if x["action"] == "BUY"), legs[0])
        short_leg = next((x for x in legs if x["action"] == "SELL"), legs[1])
        direction = str(meta.get("direction") or ("short" if long_leg["right"] == "P" else "long"))
        risk_usd = float(meta.get("risk_usd") or 500.0)
        if (
            long_leg["bid"] is not None
            and long_leg["ask"] is not None
            and short_leg["bid"] is not None
            and short_leg["ask"] is not None
            and long_leg["ask"] > 0
        ):
            try:
                checks["spread_audit"] = evaluate_custom_broker_spread(
                    direction=direction,
                    long_strike=long_leg["strike"],
                    short_strike=short_leg["strike"],
                    long_bid=long_leg["bid"],
                    long_ask=long_leg["ask"],
                    short_bid=short_leg["bid"],
                    short_ask=short_leg["ask"],
                    risk_usd=risk_usd,
                )
            except ValueError as exc:
                checks["spread_audit_error"] = str(exc)
                extra_warnings.append(str(exc))

    elif strategy == "jade_lizard" and len(legs) == 4:
        jl_checks, jl_warns = _build_jade_lizard_checks(legs, net_mid, net_worst, liquidity_ok, oi_ok, meta)
        checks.update(jl_checks)
        extra_warnings.extend(jl_warns)

    elif strategy == "timeflies":
        combo_a_legs = [x for x in legs if x["label"].startswith("Combo A")]
        combo_b_legs = [x for x in legs if x["label"].startswith("Combo B")]
        a_mid, _ = _compute_net_prices(combo_a_legs, "debit") if combo_a_legs else (0.0, 0.0)
        b_mid, _ = _compute_net_prices(combo_b_legs, "debit") if combo_b_legs else (0.0, 0.0)
        checks.update(
            {
                "combo_a_mid_pts": round(a_mid, 2),
                "combo_b_mid_pts": round(b_mid, 2),
                "net_debit_usd": round(net_mid * 100.0, 2),
                "net_worst_usd": round(net_worst * 100.0, 2),
                "verdict": "PASS_LIQUID" if (liquidity_ok and oi_ok) else "WARN_LIQUIDITY",
            }
        )

    elif strategy == "vix_curl_b1" and len(legs) == 2:
        puts = sorted(legs, key=lambda x: x["strike"])
        qty = max(1, int(legs[0]["qty"]))
        put_width = round(puts[1]["strike"] - puts[0]["strike"], 2)
        credit_usd = round(max(0.0, net_mid * 100.0), 2)
        bpr_usd = round(max(0.0, put_width * 100.0 * qty - credit_usd), 2)
        roc_pct = round((credit_usd / bpr_usd) * 100.0, 1) if bpr_usd > 0 else 0.0
        checks.update(
            {
                "put_width_pts": put_width,
                "credit_usd": credit_usd,
                "bpr_usd": bpr_usd,
                "roc_pct": roc_pct,
                "verdict": "PASS_LIQUID" if (liquidity_ok and oi_ok and credit_usd > 0) else "WARN_LIQUIDITY",
            }
        )

    return checks, extra_warnings


def quote_option_chain(
    adapter: IBKRTWSAdapter,
    *,
    symbol: str,
    strategy: str,
    legs: Sequence[OptionLegRequestDict],
    price_kind: Literal["debit", "credit"] = "debit",
    fallback_spot: float | None = None,
    fallback_iv_pct: float = 22.0,
    strategy_meta: Mapping[str, Any] | None = None,
    today: dt.date | None = None,
) -> LiveChainQuoteResultDict:
    """
    Fetch live IBKR option quotes/Greeks for `legs` via `adapter`, with transparent
    Black-Scholes (`bs_estimate`) fallback whenever TWS Paper is offline or `ib_async` is missing.
    """
    for lg in legs:
        normalize_ibkr_expiry(lg["expiry"])

    warnings: list[str] = []
    connected = False
    account_mode: TWSAccountMode = "OFFLINE"
    pricing_source: PricingSource = "bs_estimate"
    und_spot: float | None = round(float(fallback_spot), 2) if (fallback_spot is not None and fallback_spot > 0) else None
    quoted_legs: list[LiveOptionQuoteDict] = []

    if adapter.is_installed():
        try:
            live_spot, quoted_legs, live_warns = adapter.fetch_option_quotes(symbol, legs)
            connected = True
            account_mode = adapter.account_mode
            pricing_source = quoted_legs[0]["pricing_source"] if quoted_legs else "ibkr_live"
            if live_spot is not None and live_spot > 0:
                und_spot = live_spot
            warnings.extend(live_warns)
        except RuntimeError as exc:
            warnings.append(f"IBKR TWS offline — showing Black-Scholes estimate ({exc})")
    else:
        warnings.append(
            "Optional 'ib_async' not installed — showing Black-Scholes estimate. "
            "Install with `poetry install --with ibkr` (or `pip install ib_async`) for live TWS Paper quotes."
        )

    if not quoted_legs:
        if und_spot is None or und_spot <= 0:
            raise ValueError(
                f"IBKR TWS is offline and no fallback underlying spot was supplied for '{symbol}'."
            )
        quoted_legs = estimate_legs_black_scholes(
            legs,
            spot=und_spot,
            iv_pct=fallback_iv_pct,
            today=today,
        )
    elif not any(lg["mid"] is not None and lg["mid"] > 0.0 for lg in quoted_legs) and und_spot is not None and und_spot > 0:
        eff_legs: list[OptionLegRequestDict] = [
            {**req_lg, "expiry": q_lg["expiry"]}
            for req_lg, q_lg in zip(legs, quoted_legs, strict=False)
        ]
        quoted_legs = estimate_legs_black_scholes(
            eff_legs,
            spot=und_spot,
            iv_pct=fallback_iv_pct,
            today=today,
        )
        pricing_source = "bs_estimate"
        warnings.append("Showing Black-Scholes estimate until IBKR Paper quotes resume.")

    net_mid, net_worst = _compute_net_prices(quoted_legs, price_kind)
    net_greeks = _compute_net_greeks(quoted_legs)
    hs_vals = [float(x["half_spread_pct"]) for x in quoted_legs if x["half_spread_pct"] is not None]
    oi_vals = [int(x["open_interest"]) for x in quoted_legs if x["open_interest"] is not None]
    max_hs = round(max(hs_vals), 2) if hs_vals else 0.0
    min_oi = min(oi_vals) if oi_vals else None
    liq_ok = all(x["liquidity_ok"] for x in quoted_legs)
    oi_ok = all(x["oi_ok"] for x in quoted_legs)

    checks, extra_warns = _build_strategy_checks(
        strategy,
        quoted_legs,
        net_mid,
        net_worst,
        liq_ok,
        oi_ok,
        strategy_meta=strategy_meta,
    )
    warnings.extend(extra_warns)

    return {
        "connected": connected,
        "read_only": True,
        "account_mode": account_mode,
        "pricing_source": pricing_source,
        "symbol": str(symbol).strip().upper(),
        "strategy": strategy,
        "underlying_spot": und_spot,
        "as_of": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "legs": quoted_legs,
        "net_mid": net_mid,
        "net_worst": net_worst,
        "price_kind": price_kind,
        "net_greeks": net_greeks,
        "max_half_spread_pct": max_hs,
        "min_open_interest": min_oi,
        "liquidity_ok": liq_ok,
        "oi_ok": oi_ok,
        "strategy_checks": checks,
        "warnings": warnings,
    }
