"""
Pure, Hardened IBKR Flex Query XML Statement Parser (Zero Network I/O, Pure Python 3.12 Stdlib).

Security controls:
  - Hardened XML PullParser rejecting DOCTYPE/ENTITY/DTD declarations, >5 MB payloads,
    nesting depth > 24, or >100k nodes.
  - Immediate account ID masking (`U1234567` -> `U***567`) on ingest.
  - Zero-secret schema diagnostics (attribute names & levelOfDetail tags only).
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import math
import re
import xml.etree.ElementTree as ET

from options_lab.broker.protocol import mask_account_id
from options_lab.broker.types import (
    BrokerCashBalanceDict,
    BrokerNavPointDict,
    BrokerNavSummaryDict,
    BrokerPositionDict,
    BrokerSnapshotDict,
    BrokerTradeDict,
)
from options_lab.core.types import Direction, SleeveName

MAX_FLEX_XML_BYTES = 5 * 1024 * 1024  # 5 MB hard cap
MAX_XML_DEPTH = 24
MAX_XML_ELEMENTS = 100_000
_DANGEROUS_XML_RE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY|ELEMENT|ATTLIST)\b", re.IGNORECASE)

_HAA_UCITS_HINTS = frozenset(
    {
        "SPXS", "SPYL", "XNAS", "SXRV", "ZPRR", "EXUS", "IS3N", "EIMI",
        "IUSP", "TRET", "CMOD", "SGLD", "EGLN", "SXRM", "CBU7", "DTLA",
        "IB01", "XEON", "CSH2", "ITPS",
    }
)
_MICRO_FUT_PREFIXES = ("MES", "MNQ", "M2K", "MYM", "MGC")
_EMINI_FUT_PREFIXES = ("ES", "NQ", "RTY", "YM", "GC")
_OCC_OPT_RE = re.compile(r"\d{6}([CP])(\d{8})$")
_DESC_OPT_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s+([CP])\b")


def _parse_safe_xml(xml_text: str) -> ET.Element:
    """Parse XML with strict size, DTD/XXE, nesting-depth, and element-count defenses."""
    if not xml_text or not xml_text.strip():
        raise ValueError("Empty IBKR Flex XML payload.")
    if len(xml_text.encode("utf-8", errors="ignore")) > MAX_FLEX_XML_BYTES:
        raise ValueError(f"IBKR Flex XML exceeds {MAX_FLEX_XML_BYTES} byte limit.")
    if _DANGEROUS_XML_RE.search(xml_text):
        raise ValueError("Rejected XML containing forbidden DOCTYPE/ENTITY/DTD declarations.")

    parser = ET.XMLPullParser(events=("start", "end"))
    try:
        parser.feed(xml_text)
        depth = 0
        elem_count = 0
        root: ET.Element | None = None
        for ev in parser.read_events():
            if len(ev) < 2:
                continue
            event, elem = ev[0], ev[1]
            if event == "start":
                depth += 1
                elem_count += 1
                if depth > MAX_XML_DEPTH:
                    raise ValueError(f"IBKR Flex XML exceeds max nesting depth ({MAX_XML_DEPTH}).")
                if elem_count > MAX_XML_ELEMENTS:
                    raise ValueError(f"IBKR Flex XML exceeds max element count ({MAX_XML_ELEMENTS}).")
                if root is None and isinstance(elem, ET.Element):
                    root = elem
            elif event == "end":
                depth = max(0, depth - 1)
        parser.close()
    except ET.ParseError as exc:
        raise ValueError(f"Malformed IBKR Flex XML: {exc}") from None

    if root is None:
        raise ValueError("IBKR Flex XML has no root element.")
    return root


def _fnum(val: str | None, default: float = 0.0) -> float:
    if val is None:
        return default
    s = str(val).strip().replace(",", "")
    if not s:
        return default
    try:
        f = float(s)
    except ValueError:
        return default
    return f if math.isfinite(f) else default


def _norm_ibkr_date(raw: str | None) -> str:
    s = re.sub(r"[^0-9]", "", str(raw or "").strip())
    if len(s) >= 8:
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"
    return ""


def _infer_sleeve_and_instrument(
    symbol: str,
    asset_class: str,
    currency: str,
    exchange: str = "",
) -> tuple[SleeveName, str]:
    sym = symbol.upper().split()[0] if symbol else ""
    ac = asset_class.upper()
    exch = exchange.upper()
    if ac in ("OPT", "FOP"):
        if sym in ("XSP", "SPX", "RUT"):
            return "timeflies", "option_spread"
        return "jdb", "option_spread"
    if ac == "FUT":
        if any(sym.startswith(p) for p in _MICRO_FUT_PREFIXES):
            return "jdb", "cme_micro_future"
        if any(sym.startswith(p) for p in _EMINI_FUT_PREFIXES):
            return "jdb", "cme_emini_future"
        return "jdb", "cme_micro_future"
    if sym in _HAA_UCITS_HINTS or (currency.upper() in ("EUR", "GBP") and exch in ("IBIS", "IBIS2", "AEB", "LSE", "LSEETF", "BVME")):
        return "haa", "etf_ucits"
    return "jdb", "linear_shares"


def _check_statement_pending_error(root: ET.Element) -> tuple[bool, str]:
    if root.tag == "FlexStatementResponse":
        status = (root.findtext("Status") or "").strip().lower()
        code = (root.findtext("ErrorCode") or "").strip()
        msg = (root.findtext("ErrorMessage") or "").strip()
        if status == "fail":
            if code in ("1019", "1009", "1018"):
                return True, f"IBKR Flex statement pending ({code}): {msg}"
            raise RuntimeError(f"IBKR Flex GetStatement error ({code}): {msg}")
    return False, ""


def _parse_flex_cash_balances(stmt: ET.Element) -> list[BrokerCashBalanceDict]:
    cash_balances: list[BrokerCashBalanceDict] = []
    for cr in stmt.findall(".//CashReportCurrency"):
        ccy = str(cr.attrib.get("currency", "")).strip().upper()
        if not ccy or ccy == "BASE_SUMMARY":
            continue
        ending_cash = round(_fnum(cr.attrib.get("endingCash")), 2)
        ending_settled = round(_fnum(cr.attrib.get("endingSettledCash"), ending_cash), 2)
        fx = _fnum(cr.attrib.get("fxRateToBase"), 1.0)
        if fx <= 0:
            fx = 1.0
        cash_balances.append(
            {
                "currency": ccy,
                "ending_cash": ending_cash,
                "ending_settled_cash": ending_settled,
                "fx_rate_to_base": round(fx, 6),
                "value_in_base": round(ending_cash * fx, 2),
            }
        )
    return cash_balances


def _extract_option_strike_and_pc(
    raw_strike: str | None,
    raw_pc: str | None,
    raw_symbol: str,
    description: str,
) -> tuple[float | None, str]:
    """Extract option strike & put/call from Flex attrs, with OCC symbol & description fallback."""
    strike = round(_fnum(raw_strike), 4) if (raw_strike and _fnum(raw_strike) > 0) else None
    pc = str(raw_pc or "").strip().upper()
    if pc not in ("P", "C") or strike is None:
        occ = _OCC_OPT_RE.search(raw_symbol.replace(" ", "").upper())
        if occ:
            if pc not in ("P", "C"):
                pc = occ.group(1)
            if strike is None:
                strike = round(int(occ.group(2)) / 1000.0, 4)
    if pc not in ("P", "C") or strike is None:
        dm = _DESC_OPT_RE.search(description.upper())
        if dm:
            if strike is None:
                strike = round(_fnum(dm.group(1)), 4)
            if pc not in ("P", "C"):
                pc = dm.group(2)
    return strike, pc


def _detect_usd_to_base_fx(
    stmt: ET.Element,
    base_currency: str,
    fallback_usd_pln: float = 4.0,
) -> tuple[float, bool]:
    """Find real USD -> base_currency FX rate from Flex XML nodes; returns (rate, used_fallback)."""
    if base_currency == "USD":
        return 1.0, False
    for tag in (".//OpenPosition", ".//CashReportCurrency", ".//Trade"):
        nodes = stmt.findall(tag)
        scan = reversed(nodes) if tag == ".//Trade" else nodes
        for node in scan:
            if str(node.attrib.get("currency", "")).strip().upper() == "USD":
                fx = _fnum(node.attrib.get("fxRateToBase"))
                if fx > 0.0 and abs(fx - 1.0) > 1e-4:
                    return fx, False
    if base_currency == "PLN":
        return max(1.0, float(fallback_usd_pln)), True
    if base_currency == "EUR":
        return 0.92, True
    return 1.0, True


def _to_usd(amount_ccy: float, ccy: str, fx_to_base: float, base_currency: str, usd_to_base: float) -> float:
    """Convert an amount in `ccy` strictly into USD (never multiplying USD by USD->PLN FX!)."""
    c = ccy.upper()
    if c == "USD":
        return round(amount_ccy, 2)
    if c == base_currency.upper():
        return round(amount_ccy / max(usd_to_base, 1e-6), 2)
    if fx_to_base > 0 and abs(fx_to_base - 1.0) > 1e-4:
        return round((amount_ccy * fx_to_base) / max(usd_to_base, 1e-6), 2)
    if c == "EUR":
        return round(amount_ccy * 1.08, 2)
    if c == "PLN":
        return round(amount_ccy / max(usd_to_base if base_currency == "PLN" else 4.0, 1e-6), 2)
    return round(amount_ccy, 2)


def _option_leg_direction(raw_qty: float, put_call: str) -> Direction:
    pc = put_call.upper()
    if pc == "P":
        return "short" if raw_qty > 0 else "long"  # Long Put is bearish ("short"); Short Put is bullish ("long")
    return "long" if raw_qty > 0 else "short"


def _classify_option_combo(
    sym: str,
    expiry: str,
    leg_pairs: list[tuple[float, BrokerPositionDict]],
) -> tuple[Direction, str, SleeveName, str, float | None]:
    """Classify a multi-leg option group into vertical spread / 4-leg / 5-leg combo and optional max width USD."""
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
    sleeve = "timeflies" if sym in ("XSP", "SPX", "RUT", "IWM") else "jdb"
    return "neutral", inst, sleeve, f"{len(legs)}-Leg Option Combo ({expiry})", None


def _select_trade_nodes(stmt: ET.Element) -> list[ET.Element]:
    """Select trade rows without double-counting EXECUTION + ORDER; keep ORDER rows if no EXECUTION rows exist."""
    exec_rows: list[ET.Element] = []
    order_rows: list[ET.Element] = []
    other_rows: list[ET.Element] = []
    for tr in stmt.findall(".//Trade"):
        lod = str(tr.attrib.get("levelOfDetail", "")).strip().upper()
        if lod == "EXECUTION":
            exec_rows.append(tr)
        elif lod == "ORDER":
            order_rows.append(tr)
        elif lod not in ("SYMBOL_SUMMARY", "ASSET_SUMMARY"):
            other_rows.append(tr)
    if exec_rows:
        return exec_rows + other_rows
    return order_rows + other_rows


def _index_opening_trades(
    stmt: ET.Element,
    base_currency: str,
    usd_to_base: float,
) -> tuple[
    dict[str, list[tuple[str, float, float, bool]]],
    dict[tuple[str, str, float | None, str], list[tuple[str, float, float, bool]]],
]:
    """Index non-closing <Trade> fills by conid & contract key -> list of (date, signed_qty, signed_cost_usd, has_cost)."""
    by_conid: dict[str, list[tuple[str, float, float, bool]]] = {}
    by_key: dict[tuple[str, str, float | None, str], list[tuple[str, float, float, bool]]] = {}

    for tr in _select_trade_nodes(stmt):
        oc = str(tr.attrib.get("openCloseIndicator", "")).strip().upper()
        if oc == "C":
            continue
        tdate = _norm_ibkr_date(tr.attrib.get("tradeDate") or tr.attrib.get("dateTime"))
        ccy = str(tr.attrib.get("currency", base_currency)).strip().upper()
        fx = _fnum(tr.attrib.get("fxRateToBase"), 1.0) or 1.0
        proceeds = _fnum(tr.attrib.get("proceeds"))
        comm = _fnum(tr.attrib.get("ibCommission"))
        trade_px = _fnum(tr.attrib.get("tradePrice"))
        qty_raw = _fnum(tr.attrib.get("quantity"))
        mult = _fnum(tr.attrib.get("multiplier"), 1.0) or 1.0
        bs = str(tr.attrib.get("buySell", "")).strip().upper()

        if abs(qty_raw) < 1e-9:
            signed_qty = -1.0 if bs == "SELL" else 1.0
        elif bs == "SELL" and qty_raw > 0:
            signed_qty = -qty_raw
        elif bs == "BUY" and qty_raw < 0:
            signed_qty = abs(qty_raw)
        else:
            signed_qty = qty_raw

        has_cost = False
        cost_usd = 0.0
        if abs(proceeds) > 1e-6 or abs(comm) > 1e-6:
            cost_usd = _to_usd(-(proceeds + comm), ccy, fx, base_currency, usd_to_base)
            has_cost = True
        elif abs(trade_px) > 1e-6 and abs(signed_qty) > 1e-9:
            cost_usd = _to_usd(signed_qty * trade_px * mult, ccy, fx, base_currency, usd_to_base)
            has_cost = True

        rec = (tdate, signed_qty, round(cost_usd, 2), has_cost)
        con_id = str(tr.attrib.get("conid", "")).strip()
        if con_id:
            by_conid.setdefault(con_id, []).append(rec)
        sym_raw = str(tr.attrib.get("underlyingSymbol") or tr.attrib.get("symbol") or "").strip().upper()
        raw_sym = str(tr.attrib.get("symbol") or sym_raw).strip()
        expiry = _norm_ibkr_date(tr.attrib.get("expiry"))
        if not expiry:
            occ_exp = re.search(r"(\d{2})(\d{2})(\d{2})[CP]\d{8}$", raw_sym.replace(" ", "").upper())
            if occ_exp:
                expiry = f"20{occ_exp.group(1)}-{occ_exp.group(2)}-{occ_exp.group(3)}"
        desc = str(tr.attrib.get("description") or raw_sym).strip()
        strike, pc = _extract_option_strike_and_pc(tr.attrib.get("strike"), tr.attrib.get("putCall"), raw_sym, desc)
        if sym_raw:
            by_key.setdefault((sym_raw, expiry, strike, pc), []).append(rec)

    return by_conid, by_key


def _match_open_leg_from_trades(
    fills: list[tuple[str, float, float, bool]] | None,
    raw_qty: float,
) -> tuple[str, float, bool] | None:
    """Match an open leg's current signed `raw_qty` against the most recent same-side opening fills."""
    if not fills or abs(raw_qty) < 1e-9:
        return None
    want_sign = 1.0 if raw_qty > 0 else -1.0
    same_side = [f for f in fills if (f[1] * want_sign) > 0]
    if not same_side:
        return None
    same_side.sort(key=lambda f: f[0] or "", reverse=True)
    need = abs(raw_qty)
    matched_cost = 0.0
    has_cost = False
    dates: list[str] = []
    for tdate, sqty, cost_usd, f_has_cost in same_side:
        if need <= 1e-9:
            break
        q_abs = max(1e-9, abs(sqty))
        take = min(need, q_abs)
        frac = take / q_abs
        if f_has_cost:
            matched_cost += cost_usd * frac
            has_cost = True
        if tdate:
            dates.append(tdate)
        need -= take
    open_date = min(dates) if dates else ""
    return (open_date, round(matched_cost, 2), has_cost)


def _select_open_position_nodes(stmt: ET.Element) -> tuple[list[ET.Element], dict[str, tuple[str, float, bool]]]:
    """Avoid double-counting SUMMARY + LOT rows; harvest lot openDateTime & costBasisMoney by conid."""
    all_ops = stmt.findall(".//OpenPosition")
    lot_meta: dict[str, tuple[str, float, bool]] = {}
    summary_ops: list[ET.Element] = []
    lot_ops: list[ET.Element] = []
    other_ops: list[ET.Element] = []
    for op in all_ops:
        lod = str(op.attrib.get("levelOfDetail", "")).strip().upper()
        con_id = str(op.attrib.get("conid", "")).strip()
        od = _norm_ibkr_date(op.attrib.get("openDateTime"))
        cm = _fnum(op.attrib.get("costBasisMoney"))
        has_cm = abs(cm) > 1e-6
        if lod == "LOT":
            lot_ops.append(op)
            if con_id:
                prev_d, prev_c, prev_has = lot_meta.get(con_id, ("", 0.0, False))
                best_d = min(d for d in (prev_d, od) if d) if (prev_d or od) else ""
                lot_meta[con_id] = (best_d, round(prev_c + cm, 2), prev_has or has_cm)
        elif lod == "SUMMARY":
            summary_ops.append(op)
        else:
            other_ops.append(op)
    if summary_ops:
        return summary_ops + other_ops, lot_meta
    return lot_ops + other_ops, lot_meta


def _group_option_legs(raw_pairs: list[tuple[float, BrokerPositionDict]]) -> list[BrokerPositionDict]:
    """Group multi-leg option positions on the same (underlying, expiry) into vertical spreads / combos."""
    grouped: list[BrokerPositionDict] = []
    opt_groups: dict[tuple[str, str], list[tuple[float, BrokerPositionDict]]] = {}
    for rq, bp in raw_pairs:
        if bp["asset_class"] in ("OPT", "FOP") and bp["expiry"]:
            opt_groups.setdefault((bp["symbol"], bp["expiry"]), []).append((rq, bp))
        else:
            grouped.append(bp)

    for (sym, expiry), leg_pairs in opt_groups.items():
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

        direction, inst, sleeve, lbl, width_usd = _classify_option_combo(sym, expiry, leg_pairs)
        first = legs[0]
        # Credit spreads carry negative raw_net_cost_usd/net_val_usd; risk/BP = width - credit when width known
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


@dataclasses.dataclass(frozen=True)
class _OpenPosFxCtx:
    raw_qty: float
    mult: float
    ccy: str
    fx: float
    base_currency: str
    usd_to_base: float
    pos_val_usd: float


def _resolve_open_pos_cost_and_pnl(
    op: ET.Element,
    ctx: _OpenPosFxCtx,
    lot_info: tuple[str, float, bool] | None,
    tr_info: tuple[str, float, bool] | None,
) -> tuple[float, float, bool, float, float, bool]:
    """Resolve (cost_money, cost_usd, has_cost, unrl_usd, unrl_base, has_unrl) with zero-FIFO & fake-$0 guards."""
    raw_cost_attr = op.attrib.get("costBasisMoney")
    has_cost_attr = raw_cost_attr is not None and str(raw_cost_attr).strip() != ""
    cost_money = round(_fnum(raw_cost_attr), 2)
    cost_usd = _to_usd(cost_money, ctx.ccy, ctx.fx, ctx.base_currency, ctx.usd_to_base)
    has_cost = has_cost_attr and abs(cost_money) > 1e-6
    if not has_cost and lot_info and lot_info[2]:
        cost_money = lot_info[1]
        cost_usd = _to_usd(cost_money, ctx.ccy, ctx.fx, ctx.base_currency, ctx.usd_to_base)
        has_cost = True
    if not has_cost:
        unit_cost = _fnum(op.attrib.get("costBasisPrice")) or _fnum(op.attrib.get("openPrice"))
        if unit_cost > 0:
            cost_money = round(ctx.raw_qty * unit_cost * ctx.mult, 2)
            cost_usd = _to_usd(cost_money, ctx.ccy, ctx.fx, ctx.base_currency, ctx.usd_to_base)
            has_cost = True
        elif tr_info and tr_info[2]:
            cost_usd = tr_info[1]
            cost_money = cost_usd
            has_cost = True

    raw_unrl_attr = op.attrib.get("fifoPnlUnrealized")
    has_unrl_attr = raw_unrl_attr is not None and str(raw_unrl_attr).strip() != ""
    unrl = round(_fnum(raw_unrl_attr), 2)
    unrl_usd = _to_usd(unrl, ctx.ccy, ctx.fx, ctx.base_currency, ctx.usd_to_base)
    unrl_base = round(unrl * ctx.fx, 2)
    # Never treat a placeholder fifoPnlUnrealized="0" as an Exact $0 mark when Cost Basis is missing!
    has_unrl = has_unrl_attr and (abs(unrl_usd) > 1e-6 or has_cost)
    if has_cost and abs(ctx.pos_val_usd) > 1e-6 and (
        not has_unrl or (abs(unrl_usd) < 1e-6 and abs(ctx.pos_val_usd - cost_usd) >= 0.01)
    ):
        unrl_usd = round(ctx.pos_val_usd - cost_usd, 2)
        unrl_base = round(unrl_usd * ctx.usd_to_base, 2)
        has_unrl = True
    return cost_money, cost_usd, has_cost, unrl_usd, unrl_base, has_unrl


def _parse_flex_open_positions(
    stmt: ET.Element,
    base_currency: str,
    usd_to_base: float,
) -> list[BrokerPositionDict]:
    open_by_conid, open_by_key = _index_opening_trades(stmt, base_currency, usd_to_base)
    op_nodes, lot_meta = _select_open_position_nodes(stmt)
    raw_pairs: list[tuple[float, BrokerPositionDict]] = []
    for op in op_nodes:
        raw_qty = _fnum(op.attrib.get("position"))
        if abs(raw_qty) < 1e-9:
            continue
        sym_raw = str(op.attrib.get("underlyingSymbol") or op.attrib.get("symbol") or "").strip().upper()
        if not sym_raw:
            continue
        ac = str(op.attrib.get("assetCategory", "STK")).strip().upper()
        ccy = str(op.attrib.get("currency", base_currency)).strip().upper()
        exch = str(op.attrib.get("listingExchange", "")).strip().upper()
        con_id = str(op.attrib.get("conid", "")).strip()
        expiry = _norm_ibkr_date(op.attrib.get("expiry"))
        raw_contract_sym = str(op.attrib.get("symbol") or sym_raw).strip()
        desc = str(op.attrib.get("description") or raw_contract_sym).strip()[:120]
        strike, put_call = _extract_option_strike_and_pc(
            op.attrib.get("strike"),
            op.attrib.get("putCall"),
            raw_contract_sym,
            desc,
        )
        mult = _fnum(op.attrib.get("multiplier"), 1.0) or 1.0
        fx = _fnum(op.attrib.get("fxRateToBase"), 1.0) or 1.0
        denom = max(1.0, abs(raw_qty) * mult)
        mark_px = round(_fnum(op.attrib.get("markPrice")), 4)
        pos_val = round(_fnum(op.attrib.get("positionValue")), 2)
        if abs(pos_val) < 1e-6 and mark_px > 0:
            pos_val = round(raw_qty * mark_px * mult, 2)
        if mark_px <= 0 and abs(pos_val) > 0:
            mark_px = round(abs(pos_val) / denom, 4)
        pos_val_usd = _to_usd(pos_val, ccy, fx, base_currency, usd_to_base)

        lot_info = lot_meta.get(con_id)
        tr_info = _match_open_leg_from_trades(
            open_by_conid.get(con_id) or open_by_key.get((sym_raw, expiry, strike, put_call)),
            raw_qty,
        )
        open_date = (
            _norm_ibkr_date(op.attrib.get("openDateTime"))
            or (lot_info[0] if lot_info else "")
            or (tr_info[0] if tr_info else "")
        )
        cost_money, cost_usd, has_cost, unrl_usd, unrl_base, has_unrl = _resolve_open_pos_cost_and_pnl(
            op,
            _OpenPosFxCtx(
                raw_qty=raw_qty,
                mult=mult,
                ccy=ccy,
                fx=fx,
                base_currency=base_currency,
                usd_to_base=usd_to_base,
                pos_val_usd=pos_val_usd,
            ),
            lot_info=lot_info,
            tr_info=tr_info,
        )
        cost_px = round(_fnum(op.attrib.get("costBasisPrice")) or _fnum(op.attrib.get("openPrice")), 4)
        if cost_px <= 0 and abs(cost_usd) > 0:
            cost_px = round(abs(cost_usd) / denom, 4)
        if cost_px <= 0 and mark_px > 0:
            cost_px = mark_px

        direction: Direction = (
            _option_leg_direction(raw_qty, put_call) if ac in ("OPT", "FOP") else ("long" if raw_qty > 0 else "short")
        )
        sleeve, inst = _infer_sleeve_and_instrument(sym_raw, ac, ccy, exch)
        broker_ref = f"IBKR-CON:{con_id}" if con_id else f"IBKR-POS:{sym_raw}:{ac}:{expiry}:{strike or ''}:{put_call}"
        raw_pairs.append(
            (
                raw_qty,
                {
                    "broker_ref": broker_ref,
                    "symbol": sym_raw,
                    "asset_class": ac,
                    "description": desc,
                    "currency": ccy,
                    "qty": max(1, int(round(abs(raw_qty)))),
                    "direction": direction,
                    "mark_price": mark_px,
                    "cost_basis_price": cost_px,
                    "cost_basis_money": cost_money,
                    "position_value": pos_val,
                    "position_value_base": round(pos_val * fx, 2),
                    "position_value_usd": pos_val_usd,
                    "cost_basis_usd": cost_usd,
                    "unrealized_pnl_base": unrl_base,
                    "unrealized_pnl_usd": unrl_usd,
                    "fx_rate_to_base": round(fx, 6),
                    "expiry": expiry,
                    "open_date": open_date,
                    "has_cost_basis": has_cost,
                    "has_unrealized_pnl": has_unrl,
                    "strike": strike,
                    "put_call": put_call,
                    "multiplier": mult,
                    "inferred_sleeve": sleeve,
                    "instrument": inst,
                },
            )
        )
    return _group_option_legs(raw_pairs)


def _parse_flex_closed_trades(
    stmt: ET.Element,
    base_currency: str,
    as_of: str,
    usd_to_base: float,
) -> tuple[list[BrokerTradeDict], int]:
    closed_trades: list[BrokerTradeDict] = []
    skipped_empty = 0
    for tr in _select_trade_nodes(stmt):
        oc = str(tr.attrib.get("openCloseIndicator", "")).strip().upper()
        realized = _fnum(tr.attrib.get("fifoPnlRealized"))
        if oc != "C" and abs(realized) < 1e-6:
            continue
        sym_raw = str(tr.attrib.get("underlyingSymbol") or tr.attrib.get("symbol") or "").strip().upper()
        if not sym_raw:
            continue
        trade_px = round(_fnum(tr.attrib.get("tradePrice")), 4)
        proceeds = round(_fnum(tr.attrib.get("proceeds")), 2)
        comm_raw = _fnum(tr.attrib.get("ibCommission"))
        if abs(realized) < 1e-6 and abs(comm_raw) < 1e-6 and abs(proceeds) < 1e-6:
            skipped_empty += 1
            continue
        ac = str(tr.attrib.get("assetCategory", "STK")).strip().upper()
        ccy = str(tr.attrib.get("currency", base_currency)).strip().upper()
        exch = str(tr.attrib.get("listingExchange", "")).strip().upper()
        tid = str(tr.attrib.get("tradeID") or tr.attrib.get("ibExecID") or "").strip()
        tdate = _norm_ibkr_date(tr.attrib.get("tradeDate") or tr.attrib.get("dateTime")) or as_of
        fx = _fnum(tr.attrib.get("fxRateToBase"), 1.0) or 1.0
        comm_base = round(comm_raw * fx, 2)
        realized_base = round(realized * fx, 2)
        sleeve, inst = _infer_sleeve_and_instrument(sym_raw, ac, ccy, exch)
        broker_ref = f"IBKR-TRD:{tid}" if tid else f"IBKR-TRD:{tdate}:{sym_raw}:{realized_base}"
        closed_trades.append(
            {
                "broker_ref": broker_ref,
                "trade_id": tid,
                "symbol": sym_raw,
                "asset_class": ac,
                "description": str(tr.attrib.get("description") or sym_raw).strip()[:120],
                "currency": ccy,
                "trade_date": tdate,
                "buy_sell": str(tr.attrib.get("buySell", "")).strip().upper(),
                "open_close": oc or "C",
                "qty": max(1, int(round(abs(_fnum(tr.attrib.get("quantity"), 1.0))))),
                "trade_price": trade_px,
                "proceeds": proceeds,
                "proceeds_usd": _to_usd(proceeds, ccy, fx, base_currency, usd_to_base),
                "commission_base": comm_base,
                "commission_usd": _to_usd(comm_raw, ccy, fx, base_currency, usd_to_base),
                "realized_pnl_base": realized_base,
                "realized_pnl_usd": _to_usd(realized, ccy, fx, base_currency, usd_to_base),
                "fx_rate_to_base": round(fx, 6),
                "inferred_sleeve": sleeve,
                "instrument": inst,
            }
        )
    return closed_trades, skipped_empty


def _summarize_flex_open_schema(stmt: ET.Element) -> str:
    """Return a strictly zero-secret schema summary (attribute presence & levelOfDetail only) for diagnostics."""
    ops = stmt.findall(".//OpenPosition")
    if not ops:
        return ""
    lods = sorted({str(op.attrib.get("levelOfDetail", "") or "NONE").upper() for op in ops})
    has_od = any(bool(str(op.attrib.get("openDateTime", "")).strip()) for op in ops)
    has_cbm = any(abs(_fnum(op.attrib.get("costBasisMoney"))) > 1e-6 for op in ops)
    has_cbp = any(abs(_fnum(op.attrib.get("costBasisPrice"))) > 1e-6 for op in ops)
    has_opx = any(abs(_fnum(op.attrib.get("openPrice"))) > 1e-6 for op in ops)
    has_fifo = any(abs(_fnum(op.attrib.get("fifoPnlUnrealized"))) > 1e-6 for op in ops)
    trs = stmt.findall(".//Trade")
    tr_lods = sorted({str(t.attrib.get("levelOfDetail", "") or "NONE").upper() for t in trs})
    tr_ocs = sorted({str(t.attrib.get("openCloseIndicator", "") or "EMPTY").upper() for t in trs})
    return (
        f"Flex XML schema check: OpenPosition(lod={','.join(lods)}, openDateTime={has_od}, "
        f"costBasisMoney={has_cbm}, costBasisPrice={has_cbp}, openPrice={has_opx}, nonZeroFifoPnl={has_fifo}); "
        f"Trade(count={len(trs)}, lod={','.join(tr_lods) or 'NONE'}, openClose={','.join(tr_ocs) or 'NONE'})"
    )


def _parse_flex_cash_deposits(
    stmt: ET.Element,
    *,
    base_currency: str,
    usd_to_base: float,
) -> dict[str, tuple[float, float]]:
    """Parse per-day net Deposits/Withdrawals from `<CashTransaction>` rows -> `{date: (base, usd)}`."""
    tx_nodes = stmt.findall(".//CashTransaction")
    detail_nodes = [n for n in tx_nodes if str(n.attrib.get("levelOfDetail", "")).upper() != "SUMMARY"]
    use_nodes = detail_nodes or tx_nodes
    by_date: dict[str, tuple[float, float]] = {}
    for tx in use_nodes:
        t_type = str(tx.attrib.get("type") or "").strip().lower()
        if "deposit" not in t_type and "withdrawal" not in t_type:
            continue
        d = _norm_ibkr_date(tx.attrib.get("reportDate") or tx.attrib.get("settleDate") or tx.attrib.get("dateTime"))
        if not d:
            continue
        amt = _fnum(tx.attrib.get("amount"))
        if abs(amt) < 1e-6:
            continue
        ccy = str(tx.attrib.get("currency") or base_currency).strip().upper()
        fx = _fnum(tx.attrib.get("fxRateToBase"), 1.0) or 1.0
        amt_base = amt if ccy == base_currency.upper() else (amt * fx if abs(fx - 1.0) > 1e-4 else amt * usd_to_base)
        amt_usd = _to_usd(amt, ccy, fx, base_currency, usd_to_base)
        pb, pu = by_date.get(d, (0.0, 0.0))
        by_date[d] = (round(pb + amt_base, 2), round(pu + amt_usd, 2))
    return by_date


def _parse_flex_nav_history(
    stmt: ET.Element,
    *,
    base_currency: str,
    usd_to_base: float,
    as_of: str,
    latest_nlv_base: float,
    latest_nlv_usd: float,
) -> tuple[list[BrokerNavPointDict], BrokerNavSummaryDict | None]:
    """Extract chronological daily real account NLV history + Deposits vs. Value Change breakdown."""
    by_date: dict[str, BrokerNavPointDict] = {}
    fx = max(usd_to_base, 1e-6)
    deposits_by_date = _parse_flex_cash_deposits(stmt, base_currency=base_currency, usd_to_base=fx)

    def _to_usd_base(val_base: float, ccy: str) -> float:
        return round(val_base / fx, 2) if ccy.upper() != "USD" else round(val_base, 2)

    def _add(date_s: str, total_base: float, ccy: str) -> None:
        d = _norm_ibkr_date(date_s)
        if not d or total_base <= 0.0:
            return
        c_u = (ccy or base_currency).strip().upper()
        pt: BrokerNavPointDict = {
            "date": d,
            "nlv_base": round(total_base, 2),
            "nlv_usd": _to_usd_base(total_base, c_u),
            "base_currency": c_u,
        }
        if d in deposits_by_date:
            pt["net_deposit_base"], pt["net_deposit_usd"] = deposits_by_date[d]
        by_date[d] = pt

    for eq in stmt.findall(".//EquitySummaryByReportDateInBase"):
        _add(eq.attrib.get("reportDate") or "", _fnum(eq.attrib.get("total")), str(eq.attrib.get("currency") or base_currency))

    nav_node = stmt.find(".//ChangeInNAV")
    if len(by_date) < 2 and nav_node is not None:
        ccy = str(nav_node.attrib.get("currency") or base_currency)
        _add(nav_node.attrib.get("fromDate") or stmt.attrib.get("fromDate") or "", _fnum(nav_node.attrib.get("startingValue")), ccy)
        _add(nav_node.attrib.get("toDate") or stmt.attrib.get("toDate") or as_of, _fnum(nav_node.attrib.get("endingValue")), ccy)

    if latest_nlv_base > 0.0 and latest_nlv_usd > 0.0 and as_of:
        pt_last: BrokerNavPointDict = {
            "date": as_of,
            "nlv_base": round(latest_nlv_base, 2),
            "nlv_usd": round(latest_nlv_usd, 2),
            "base_currency": base_currency,
        }
        if as_of in deposits_by_date:
            pt_last["net_deposit_base"], pt_last["net_deposit_usd"] = deposits_by_date[as_of]
        by_date[as_of] = pt_last

    history = [by_date[k] for k in sorted(by_date.keys())]
    if not history and nav_node is None:
        return history, None

    # Build authoritative Deposits vs. Value Change breakdown from ChangeInNAV and/or CashTransactions
    from_d = history[0]["date"] if history else (_norm_ibkr_date(stmt.attrib.get("fromDate")) or as_of)
    to_d = history[-1]["date"] if history else as_of
    start_base = history[0]["nlv_base"] if history else 0.0
    end_base = history[-1]["nlv_base"] if history else latest_nlv_base
    has_dep_data = False
    net_dep_base = 0.0
    mtm_base: float | None = None
    fx_trans_base: float | None = None

    nav_dep_base: float | None = None
    if nav_node is not None:
        sv = _fnum(nav_node.attrib.get("startingValue"))
        ev = _fnum(nav_node.attrib.get("endingValue"))
        if sv > 0.0:
            start_base = round(sv, 2)
        if ev > 0.0:
            end_base = round(ev, 2)
        if "depositsWithdrawals" in nav_node.attrib:
            nav_dep_base = round(_fnum(nav_node.attrib.get("depositsWithdrawals")) + _fnum(nav_node.attrib.get("assetTransfers")), 2)
        if "mtm" in nav_node.attrib:
            mtm_base = round(_fnum(nav_node.attrib.get("mtm")), 2)
        if "fxTranslation" in nav_node.attrib:
            fx_trans_base = round(_fnum(nav_node.attrib.get("fxTranslation")), 2)

    cash_dep_base = round(sum(v[0] for v in deposits_by_date.values()), 2)
    cash_dep_usd = round(sum(v[1] for v in deposits_by_date.values()), 2)
    net_dep_usd: float
    if nav_dep_base is not None and abs(nav_dep_base) > 1e-6:
        net_dep_base = nav_dep_base
        net_dep_usd = _to_usd_base(net_dep_base, base_currency)
        has_dep_data = True
    elif deposits_by_date and abs(cash_dep_base) > 1e-6:
        net_dep_base = cash_dep_base
        net_dep_usd = cash_dep_usd
        has_dep_data = True
    elif nav_dep_base is not None:
        net_dep_base = 0.0
        net_dep_usd = 0.0
        has_dep_data = True
    else:
        net_dep_usd = 0.0

    val_chg_base = round((end_base - start_base) - net_dep_base, 2) if has_dep_data else 0.0
    avg_cap_base = start_base + 0.5 * net_dep_base
    val_chg_pct = round((val_chg_base / avg_cap_base) * 100.0, 1) if (has_dep_data and avg_cap_base > 1e-6) else None
    summary: BrokerNavSummaryDict = {
        "from_date": from_d,
        "to_date": to_d,
        "base_currency": base_currency,
        "starting_base": round(start_base, 2),
        "starting_usd": _to_usd_base(start_base, base_currency),
        "ending_base": round(end_base, 2),
        "ending_usd": _to_usd_base(end_base, base_currency),
        "net_deposits_base": net_dep_base,
        "net_deposits_usd": net_dep_usd,
        "value_change_base": val_chg_base,
        "value_change_usd": _to_usd_base(val_chg_base, base_currency),
        "value_change_pct": val_chg_pct,
        "has_deposit_data": has_dep_data,
        "has_daily_deposits": bool(deposits_by_date),
    }
    if mtm_base is not None:
        summary["mtm_base"] = mtm_base
    if fx_trans_base is not None:
        summary["fx_translation_base"] = fx_trans_base
    return history, summary


def parse_flex_statement_xml(xml_text: str, *, fallback_usd_pln: float = 4.0) -> BrokerSnapshotDict:
    """Parse an IBKR FlexQueryResponse XML document into a masked, strictly typed snapshot."""
    root = _parse_safe_xml(xml_text)
    pending, pmsg = _check_statement_pending_error(root)
    if pending:
        raise RuntimeError(pmsg)

    stmt = root.find(".//FlexStatement")
    if stmt is None:
        raise ValueError("IBKR Flex XML does not contain a <FlexStatement> element.")

    masked_acct = mask_account_id(stmt.attrib.get("accountId", ""))
    as_of = _norm_ibkr_date(stmt.attrib.get("toDate") or stmt.attrib.get("whenGenerated")) or dt.date.today().isoformat()
    warnings: list[str] = []
    base_currency = "USD"
    acct_node = stmt.find(".//AccountInformation")
    if acct_node is not None and acct_node.attrib.get("currency"):
        base_currency = str(acct_node.attrib["currency"]).strip().upper()
    net_liq = 0.0
    eq_nodes = stmt.findall(".//EquitySummaryByReportDateInBase")
    if eq_nodes:
        last_eq = eq_nodes[-1]
        net_liq = round(_fnum(last_eq.attrib.get("total")), 2)
        if last_eq.attrib.get("currency"):
            base_currency = str(last_eq.attrib["currency"]).strip().upper()
    if net_liq <= 0.0:
        nav_node = stmt.find(".//ChangeInNAV")
        if nav_node is not None:
            net_liq = round(_fnum(nav_node.attrib.get("endingValue")), 2)
            if nav_node.attrib.get("currency"):
                base_currency = str(nav_node.attrib["currency"]).strip().upper()

    usd_to_base, used_fx_fallback = _detect_usd_to_base_fx(stmt, base_currency, fallback_usd_pln=fallback_usd_pln)
    if used_fx_fallback and base_currency != "USD":
        warnings.append(
            f"IBKR Flex XML omitted FX Rate to Base for {base_currency} — used fallback {usd_to_base:.2f} {base_currency}/USD. Tick 'FX Rate to Base' in Cash Report & Open Positions for exact FX."
        )

    cash_balances = _parse_flex_cash_balances(stmt)
    positions = _parse_flex_open_positions(stmt, base_currency, usd_to_base)
    need_diag = False
    if positions and any(not p["open_date"] for p in positions):
        need_diag = True
        warnings.append(
            "Some open positions lacked an entry date in Flex XML — enable 'Lots' (or 'Summary' + 'Lots') with 'Open Date/Time' in IBKR Flex Open Positions, or include opening Trades in Period."
        )
    if positions and any((not p["has_cost_basis"]) or (not p["has_unrealized_pnl"]) for p in positions):
        need_diag = True
        warnings.append(
            "Some open positions lacked Cost Basis or Unrealized PnL in Flex XML — check 'Cost Basis Money' & 'Fifo Pnl Unrealized' in IBKR Flex Open Positions (remember to click Save)."
        )
    if need_diag:
        diag = _summarize_flex_open_schema(stmt)
        if diag:
            warnings.append(diag)
    closed_trades, skipped_empty = _parse_flex_closed_trades(stmt, base_currency, as_of, usd_to_base)
    if skipped_empty > 0:
        warnings.append(
            f"Skipped {skipped_empty} zero-value/expired Trade row(s) with $0 PnL/commission/proceeds (enable 'Fifo Pnl Realized', 'IB Commission' & 'Proceeds' in Flex Trades section)."
        )

    if net_liq <= 0.0 and (cash_balances or positions):
        net_liq = round(sum(c["value_in_base"] for c in cash_balances) + sum(p["position_value_base"] for p in positions), 2)
    net_liq_usd = round(net_liq / max(usd_to_base, 1e-6), 2) if base_currency != "USD" else round(net_liq, 2)
    nav_history, nav_summary = _parse_flex_nav_history(
        stmt,
        base_currency=base_currency,
        usd_to_base=usd_to_base,
        as_of=as_of,
        latest_nlv_base=net_liq,
        latest_nlv_usd=net_liq_usd,
    )

    out_snap: BrokerSnapshotDict = {
        "adapter": "ibkr_flex",
        "connected": True,
        "read_only": True,
        "masked_account_id": masked_acct,
        "base_currency": base_currency,
        "as_of": as_of,
        "fetched_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "net_liquidation_base": net_liq,
        "net_liquidation_usd": net_liq_usd,
        "usd_to_base_fx": round(usd_to_base, 4),
        "cash_balances": cash_balances,
        "positions": positions,
        "closed_trades": closed_trades,
        "warnings": warnings,
        "nav_history": nav_history,
    }
    if nav_summary is not None:
        out_snap["nav_summary"] = nav_summary
    return out_snap
