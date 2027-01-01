"""
Multi-Leg Option Combo & Cross-Expiry TimeFlies Grouper for IBKR Flex Statements.

Handles:
  1. Cross-expiry 5-leg TimeFlies structures on index underlyings (`RUT`, `XSP`, `SPX`, `IWM`),
     where Combo A's Long Put expires 1-14 days after the Front Expiry (Short Put + Call BWB).
  2. Same-expiry multi-leg combos (2-leg Vertical Spreads, 4-leg Jade Lizards, 5-leg combos).
  3. Multi-leg closed option combos on the same `(symbol, trade_date)` so closing a spread or
     5-leg TimeFlies produces ONE clean closed trade with exact summed PnL & commissions.
"""

from __future__ import annotations

import datetime as dt

from options_lab.broker.types import BrokerPositionDict, BrokerTradeDict
from options_lab.core.types import Direction, SleeveName

_TIMEFLIES_INDEX_SYMS = frozenset({"RUT", "XSP", "SPX", "IWM"})


def canonical_broker_symbol(symbol: str) -> str:
    """Normalize Yahoo vs. IBKR index symbols (`^RUT` == `RUT`, `^GSPC` == `SPX`)."""
    s = str(symbol or "").strip().upper()
    if s.startswith("^"):
        s = s[1:]
    if s == "GSPC":
        return "SPX"
    return s


def _classify_same_expiry_combo(
    sym: str,
    expiry: str,
    leg_pairs: list[tuple[float, BrokerPositionDict]],
) -> tuple[Direction, str, SleeveName, str, float | None]:
    """Classify a same-expiry multi-leg option group into vertical spread / 4-leg / 5-leg combo."""
    legs = [bp for _, bp in leg_pairs]
    puts = [(rq, bp) for rq, bp in leg_pairs if bp["put_call"] == "P"]
    calls = [(rq, bp) for rq, bp in leg_pairs if bp["put_call"] == "C"]
    qty = min(bp["qty"] for bp in legs)
    mult = legs[0]["multiplier"]

    if len(legs) == 2 and (len(puts) == 2 or len(calls) == 2):
        pc = "P" if len(puts) == 2 else "C"
        long_legs = [bp for rq, bp in leg_pairs if rq > 0]
        short_legs = [bp for rq, bp in leg_pairs if rq < 0]
        k_long = long_legs[0]["strike"] if long_legs and long_legs[0]["strike"] else 0.0
        k_short = short_legs[0]["strike"] if short_legs and short_legs[0]["strike"] else 0.0
        width_usd = round(abs(k_long - k_short) * mult * qty, 2) if (k_long > 0 and k_short > 0) else None
        if pc == "P":
            is_bear_put = k_long >= k_short
            direction: Direction = "short" if is_bear_put else "long"
            lbl = f"Bear Put Spread {k_long:g}P/{k_short:g}P" if is_bear_put else f"Bull Put Spread {k_short:g}P/{k_long:g}P"
        else:
            is_bull_call = k_long <= k_short
            direction = "long" if is_bull_call else "short"
            lbl = f"Bull Call Spread {k_long:g}C/{k_short:g}C" if is_bull_call else f"Bear Call Spread {k_short:g}C/{k_long:g}C"
        sleeve: SleeveName = "vix_curl" if (sym in ("XSP", "SPX") and pc == "P" and direction == "long") else "jdb"
        return direction, "option_spread", sleeve, lbl, width_usd
    if len(legs) == 4 and len(puts) == 2 and len(calls) == 2:
        sleeve = "jade_lizard" if sym in ("XSP", "SPX") else "jdb"
        return "neutral", "option_4leg", sleeve, f"4-Leg Combo ({expiry})", None
    inst = "option_5leg" if len(legs) >= 5 else "option_spread"
    sleeve = "timeflies" if sym in _TIMEFLIES_INDEX_SYMS else "jdb"
    return "neutral", inst, sleeve, f"{len(legs)}-Leg Option Combo ({expiry})", None


def _compute_timeflies_bp_and_label(
    sym: str,
    front_exp: str,
    back_exp: str,
    leg_pairs: list[tuple[float, BrokerPositionDict]],
    raw_net_cost_usd: float,
) -> tuple[float, str]:
    """Compute structural Buying Power & descriptive label for a cross-expiry 5-leg TimeFlies."""
    legs = [bp for _, bp in leg_pairs]
    qty = min(bp["qty"] for bp in legs)
    mult = legs[0]["multiplier"]

    short_puts = [bp for rq, bp in leg_pairs if bp["put_call"] == "P" and rq < 0 and bp["strike"]]
    long_puts = [bp for rq, bp in leg_pairs if bp["put_call"] == "P" and rq > 0 and bp["strike"]]
    calls = [(rq, bp) for rq, bp in leg_pairs if bp["put_call"] == "C" and bp["strike"]]
    calls.sort(key=lambda x: float(x[1]["strike"] or 0.0))

    put_excess = 0.0
    put_lbl = "Put Diag"
    if short_puts and long_puts:
        ks = float(short_puts[0]["strike"] or 0.0)
        kl = float(long_puts[0]["strike"] or 0.0)
        put_excess = max(0.0, ks - kl) * mult * qty
        put_lbl = f"Put Diag -{ks:g}P/+{kl:g}P"

    call_excess = 0.0
    call_lbl = "Call BWB"
    if len(calls) == 3:
        k_lo = float(calls[0][1]["strike"] or 0.0)
        k_mid = float(calls[1][1]["strike"] or 0.0)
        k_hi = float(calls[2][1]["strike"] or 0.0)
        call_excess = max(0.0, (k_hi - k_mid) - (k_mid - k_lo)) * mult * qty
        call_lbl = f"Call BWB +{k_lo:g}C/-2x{k_mid:g}C/+{k_hi:g}C"
    elif len(calls) == 2:
        k_lo = float(calls[0][1]["strike"] or 0.0)
        k_hi = float(calls[1][1]["strike"] or 0.0)
        call_lbl = f"Calls {k_lo:g}C/{k_hi:g}C"

    struct_bp = put_excess + call_excess + raw_net_cost_usd
    eff_bp = round(max(abs(raw_net_cost_usd), struct_bp), 2)
    desc = f"{sym} TimeFlies 5-Leg (Front {front_exp} / Back {back_exp}) | {put_lbl} | {call_lbl}"[:120]
    return eff_bp, desc


def _try_extract_cross_expiry_timeflies(
    sym: str,
    by_exp: dict[str, list[tuple[float, BrokerPositionDict]]],
) -> tuple[BrokerPositionDict, set[str]] | None:
    """Detect and build a unified 5-leg TimeFlies across (front_exp, back_exp) separated by 1-14 days."""
    if sym not in _TIMEFLIES_INDEX_SYMS or len(by_exp) < 2:
        return None
    exps = sorted(by_exp.keys())
    for i, front_exp in enumerate(exps):
        front_legs = by_exp[front_exp]
        f_short_puts = [p for p in front_legs if p[1]["put_call"] == "P" and p[0] < 0]
        f_calls = [p for p in front_legs if p[1]["put_call"] == "C"]
        if not f_short_puts or len(f_calls) < 2:
            continue
        try:
            d_front = dt.date.fromisoformat(front_exp)
        except ValueError:
            continue
        for back_exp in exps[i + 1 :]:
            try:
                d_back = dt.date.fromisoformat(back_exp)
            except ValueError:
                continue
            gap = (d_back - d_front).days
            if not (1 <= gap <= 14):
                continue
            back_legs = by_exp[back_exp]
            b_long_puts = [p for p in back_legs if p[1]["put_call"] == "P" and p[0] > 0]
            if not b_long_puts or len(b_long_puts) != len(back_legs):
                continue
            all_pairs = front_legs + back_legs
            legs = [bp for _, bp in all_pairs]
            net_val_usd = round(sum(lg["position_value_usd"] for lg in legs), 2)
            raw_net_cost_usd = round(sum(lg["cost_basis_usd"] for lg in legs), 2)
            has_cost = all(lg["has_cost_basis"] for lg in legs)
            has_unrl = all(lg["has_unrealized_pnl"] for lg in legs)
            net_unrl_usd = round(sum(lg["unrealized_pnl_usd"] for lg in legs), 2)
            if has_cost and abs(net_val_usd) > 1e-6 and (
                not has_unrl or (abs(net_unrl_usd) < 1e-6 and abs(net_val_usd - raw_net_cost_usd) >= 0.01)
            ):
                net_unrl_usd = round(net_val_usd - raw_net_cost_usd, 2)
                has_unrl = True
            net_val_base = round(sum(lg["position_value_base"] for lg in legs), 2)
            net_unrl_base = round(sum(lg["unrealized_pnl_base"] for lg in legs), 2)
            qty = min(lg["qty"] for lg in legs)
            con_ids = sorted(lg["broker_ref"].replace("IBKR-CON:", "") for lg in legs)
            combo_ref = f"IBKR-COMBO:{sym}:{front_exp}+{back_exp}:{'+'.join(con_ids)}"
            open_dates = sorted(lg["open_date"] for lg in legs if lg["open_date"])
            eff_bp, desc = _compute_timeflies_bp_and_label(sym, front_exp, back_exp, all_pairs, raw_net_cost_usd)
            first = legs[0]
            denom = max(1.0, qty * first["multiplier"])
            cost_px = round(abs(raw_net_cost_usd) / denom, 4) if abs(raw_net_cost_usd) > 0 else round(abs(net_val_usd) / denom, 4)
            combo: BrokerPositionDict = {
                "broker_ref": combo_ref,
                "symbol": sym,
                "asset_class": first["asset_class"],
                "description": desc,
                "currency": first["currency"],
                "qty": qty,
                "direction": "neutral",
                "mark_price": round(abs(net_val_usd) / denom, 4),
                "cost_basis_price": cost_px,
                "cost_basis_money": eff_bp,
                "position_value": net_val_usd,
                "position_value_base": net_val_base,
                "position_value_usd": net_val_usd,
                "cost_basis_usd": eff_bp,
                "unrealized_pnl_base": net_unrl_base,
                "unrealized_pnl_usd": net_unrl_usd,
                "fx_rate_to_base": first["fx_rate_to_base"],
                "expiry": front_exp,
                "open_date": open_dates[0] if open_dates else "",
                "has_cost_basis": has_cost,
                "has_unrealized_pnl": has_unrl,
                "strike": None,
                "put_call": "COMBO",
                "multiplier": first["multiplier"],
                "inferred_sleeve": "timeflies",
                "instrument": "option_5leg",
            }
            return combo, {front_exp, back_exp}
    return None


def group_open_option_legs(raw_pairs: list[tuple[float, BrokerPositionDict]]) -> list[BrokerPositionDict]:
    """Group open option legs into cross-expiry TimeFlies 5-leg combos or same-expiry spreads/combos."""
    grouped: list[BrokerPositionDict] = []
    by_sym_exp: dict[str, dict[str, list[tuple[float, BrokerPositionDict]]]] = {}
    for rq, bp in raw_pairs:
        if bp["asset_class"] in ("OPT", "FOP") and bp["expiry"]:
            by_sym_exp.setdefault(bp["symbol"], {}).setdefault(bp["expiry"], []).append((rq, bp))
        else:
            grouped.append(bp)

    for sym, exp_map in by_sym_exp.items():
        consumed_exps: set[str] = set()
        tf_hit = _try_extract_cross_expiry_timeflies(sym, exp_map)
        if tf_hit is not None:
            combo, consumed_exps = tf_hit
            grouped.append(combo)

        for expiry, leg_pairs in exp_map.items():
            if expiry in consumed_exps:
                continue
            if len(leg_pairs) == 1:
                grouped.append(leg_pairs[0][1])
                continue
            legs = [bp for _, bp in leg_pairs]
            net_val_usd = round(sum(lg["position_value_usd"] for lg in legs), 2)
            raw_net_cost_usd = round(sum(lg["cost_basis_usd"] for lg in legs), 2)
            has_cost = all(lg["has_cost_basis"] for lg in legs)
            has_unrl = all(lg["has_unrealized_pnl"] for lg in legs)
            net_unrl_usd = round(sum(lg["unrealized_pnl_usd"] for lg in legs), 2)
            if has_cost and abs(net_val_usd) > 1e-6 and (
                not has_unrl or (abs(net_unrl_usd) < 1e-6 and abs(net_val_usd - raw_net_cost_usd) >= 0.01)
            ):
                net_unrl_usd = round(net_val_usd - raw_net_cost_usd, 2)
                has_unrl = True
            net_val_base = round(sum(lg["position_value_base"] for lg in legs), 2)
            net_unrl_base = round(sum(lg["unrealized_pnl_base"] for lg in legs), 2)
            qty = min(lg["qty"] for lg in legs)
            con_ids = sorted(lg["broker_ref"].replace("IBKR-CON:", "") for lg in legs)
            combo_ref = f"IBKR-COMBO:{sym}:{expiry}:{'+'.join(con_ids)}"
            open_dates = sorted(lg["open_date"] for lg in legs if lg["open_date"])
            combo_open_date = open_dates[0] if open_dates else ""

            direction, inst, sleeve, lbl, width_usd = _classify_same_expiry_combo(sym, expiry, leg_pairs)
            first = legs[0]
            effective_cost_usd = raw_net_cost_usd
            if width_usd is not None and (raw_net_cost_usd < 0 or (raw_net_cost_usd == 0 and net_val_usd < 0)):
                credit_usd = abs(raw_net_cost_usd if raw_net_cost_usd < 0 else net_val_usd)
                effective_cost_usd = round(max(0.0, width_usd - credit_usd), 2)
            elif width_usd is not None and effective_cost_usd > width_usd:
                effective_cost_usd = width_usd

            denom = max(1.0, qty * first["multiplier"])
            cost_px = round(abs(raw_net_cost_usd) / denom, 4) if abs(raw_net_cost_usd) > 0 else round(abs(net_val_usd) / denom, 4)
            grouped.append(
                {
                    "broker_ref": combo_ref,
                    "symbol": sym,
                    "asset_class": first["asset_class"],
                    "description": f"{sym} {expiry} {lbl}"[:120],
                    "currency": first["currency"],
                    "qty": qty,
                    "direction": direction,
                    "mark_price": round(abs(net_val_usd) / denom, 4),
                    "cost_basis_price": cost_px,
                    "cost_basis_money": effective_cost_usd,
                    "position_value": net_val_usd,
                    "position_value_base": net_val_base,
                    "position_value_usd": net_val_usd,
                    "cost_basis_usd": effective_cost_usd,
                    "unrealized_pnl_base": net_unrl_base,
                    "unrealized_pnl_usd": net_unrl_usd,
                    "fx_rate_to_base": first["fx_rate_to_base"],
                    "expiry": expiry,
                    "open_date": combo_open_date,
                    "has_cost_basis": has_cost,
                    "has_unrealized_pnl": has_unrl,
                    "strike": None,
                    "put_call": "COMBO",
                    "multiplier": first["multiplier"],
                    "inferred_sleeve": sleeve,
                    "instrument": inst,
                }
            )
    return grouped


def reconstruct_flat_roundtrip_trades(
    raw_fills: list[tuple[str, float, BrokerTradeDict]],
    open_conids: set[str],
    covered_conids: set[str],
) -> list[BrokerTradeDict]:
    """Recover closed trades when Flex `<Trade>` omits `openCloseIndicator` & `fifoPnlRealized`.

    For any non-open `conid` not already covered by official `C`/`fifoPnlRealized` rows whose
    buy + sell fills net to zero (`sum(signed_qty) == 0`), `sum(proceeds)` equals exact gross
    realized PnL and `sum(ibCommission)` equals exact total commission.
    """
    by_conid: dict[str, list[tuple[float, BrokerTradeDict]]] = {}
    for con_id, sqty, tr in raw_fills:
        if not con_id or con_id in open_conids or con_id in covered_conids:
            continue
        by_conid.setdefault(con_id, []).append((sqty, tr))

    recovered: list[BrokerTradeDict] = []
    for con_id, rows in by_conid.items():
        if len(rows) < 2:
            continue
        net_qty = sum(sq for sq, _ in rows)
        if abs(net_qty) > 1e-6:
            continue
        has_buy = any(sq > 0 for sq, _ in rows)
        has_sell = any(sq < 0 for sq, _ in rows)
        if not (has_buy and has_sell):
            continue
        trs = [tr for _, tr in rows]
        ordered = sorted(
            rows,
            key=lambda x: (
                x[1]["trade_date"],
                int(x[1]["trade_id"]) if x[1]["trade_id"].isdigit() else 0,
                x[1]["trade_id"],
            ),
        )
        first_sign = 1.0 if ordered[0][0] > 0 else -1.0
        entry_cost_usd = round(-sum(t["proceeds_usd"] for sq, t in ordered if (sq * first_sign) > 0), 2)
        entry_date = min(t["trade_date"] for t in trs)
        gross_usd = round(sum(t["proceeds_usd"] for t in trs), 2)
        comm_usd = round(sum(t["commission_usd"] for t in trs), 2)
        if abs(gross_usd) < 1e-6 and abs(comm_usd) < 1e-6:
            continue
        fx = next((t["fx_rate_to_base"] for t in reversed(trs) if abs(t["fx_rate_to_base"] - 1.0) > 1e-4), trs[-1]["fx_rate_to_base"])
        gross_base = round(sum(t["proceeds"] * t["fx_rate_to_base"] for t in trs), 2)
        comm_base = round(sum(t["commission_base"] for t in trs), 2)
        exit_date = max(t["trade_date"] for t in trs)
        tids = sorted(t["trade_id"] or f"{con_id}:{t['trade_date']}" for t in trs)
        qty_closed = max(1, int(round(sum(sq for sq, _ in rows if sq > 0))))
        first = trs[0]
        recovered.append(
            {
                "broker_ref": f"IBKR-TRD-RT:{con_id}:{exit_date}:{'+'.join(tids)}"[:120],
                "trade_id": "+".join(tids)[:80],
                "symbol": first["symbol"],
                "asset_class": first["asset_class"],
                "description": first["description"],
                "currency": first["currency"],
                "trade_date": exit_date,
                "entry_date": entry_date,
                "entry_cost_usd": entry_cost_usd,
                "buy_sell": "ROUNDTRIP",
                "open_close": "C",
                "qty": qty_closed,
                "trade_price": first["trade_price"],
                "proceeds": round(sum(t["proceeds"] for t in trs), 2),
                "proceeds_usd": gross_usd,
                "commission_base": comm_base,
                "commission_usd": comm_usd,
                "realized_pnl_base": gross_base,
                "realized_pnl_usd": gross_usd,
                "fx_rate_to_base": fx,
                "inferred_sleeve": first["inferred_sleeve"],
                "instrument": first["instrument"],
            }
        )
    return recovered


def group_closed_option_trades(raw_trades: list[BrokerTradeDict]) -> list[BrokerTradeDict]:
    """Merge multi-leg closing option fills on the same `(symbol, trade_date)` into one combo trade."""
    out: list[BrokerTradeDict] = []
    opt_by_day: dict[tuple[str, str], list[BrokerTradeDict]] = {}
    for tr in raw_trades:
        if tr["asset_class"] in ("OPT", "FOP"):
            opt_by_day.setdefault((tr["symbol"], tr["trade_date"]), []).append(tr)
        else:
            out.append(tr)

    for (sym, tdate), legs in opt_by_day.items():
        if len(legs) == 1:
            out.append(legs[0])
            continue
        first = legs[0]
        tids = sorted(lg["trade_id"] or lg["broker_ref"] for lg in legs)
        combo_ref = f"IBKR-TRD-COMBO:{sym}:{tdate}:{'+'.join(tids)}"
        n_legs = len(legs)
        if n_legs >= 5:
            inst = "option_5leg"
            sleeve: SleeveName = "timeflies" if sym in _TIMEFLIES_INDEX_SYMS else first["inferred_sleeve"]
            lbl = f"{sym} TimeFlies 5-Leg Close ({n_legs} legs)"
        elif n_legs >= 3:
            inst = "option_combo"
            sleeve = "timeflies" if sym in _TIMEFLIES_INDEX_SYMS else first["inferred_sleeve"]
            lbl = f"{sym} {n_legs}-Leg Option Combo Close ({n_legs} legs)"
        else:
            inst = "option_spread"
            sleeve = first["inferred_sleeve"]
            lbl = f"{sym} Option Spread Close ({n_legs} legs)"
        has_entry_cost = all("entry_cost_usd" in lg for lg in legs)
        combo_entry_cost = round(sum(float(lg.get("entry_cost_usd") or 0.0) for lg in legs), 2) if has_entry_cost else 0.0
        combo_entry_date = min(str(lg.get("entry_date") or lg["trade_date"]) for lg in legs)
        merged: BrokerTradeDict = {
            "broker_ref": combo_ref,
            "trade_id": "+".join(tids)[:80],
            "symbol": sym,
            "asset_class": first["asset_class"],
            "description": lbl[:120],
            "currency": first["currency"],
            "trade_date": tdate,
            "entry_date": combo_entry_date,
            "buy_sell": "COMBO",
            "open_close": "C",
            "qty": min(lg["qty"] for lg in legs),
            "trade_price": round(sum(lg["trade_price"] for lg in legs), 4),
            "proceeds": round(sum(lg["proceeds"] for lg in legs), 2),
            "proceeds_usd": round(sum(lg["proceeds_usd"] for lg in legs), 2),
            "commission_base": round(sum(lg["commission_base"] for lg in legs), 2),
            "commission_usd": round(sum(lg["commission_usd"] for lg in legs), 2),
            "realized_pnl_base": round(sum(lg["realized_pnl_base"] for lg in legs), 2),
            "realized_pnl_usd": round(sum(lg["realized_pnl_usd"] for lg in legs), 2),
            "fx_rate_to_base": first["fx_rate_to_base"],
            "inferred_sleeve": sleeve,
            "instrument": inst,
        }
        if has_entry_cost:
            merged["entry_cost_usd"] = combo_entry_cost
        out.append(merged)
    return out
