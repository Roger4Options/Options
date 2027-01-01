"""
Non-destructive IBKR Flex -> Options Lab Portfolio & Cash Reconciliation Engine.

Safety invariants:
  - Pure `preview_flex_reconciliation` makes ZERO disk modifications.
  - `apply_flex_reconciliation` acquires the atomic positions file lock and NEVER
    modifies or deletes `source == "manual"` or `source == "ike_external"` records.
  - Strictly idempotent: every synced open position (`IBKR-CON:...`) and closed trade
    (`IBKR-TRD:...`) is deduplicated by `broker_ref`.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Sequence
from pathlib import Path

from options_lab.broker.combo_grouper import canonical_broker_symbol
from options_lab.broker.types import (
    BrokerPositionDict,
    BrokerSnapshotDict,
    BrokerTradeDict,
    ReconcileDiffDict,
    ReconcileItemDict,
)
from options_lab.core.data import _safe_cache_stem, load_csv_bars
from options_lab.core.instruments import CME_FUTURES_SPECS
from options_lab.portfolio.positions import (
    _SLEEVE_PREFIX,
    Position,
    _positions_file_lock,
    load_positions,
    save_positions,
)


def _estimate_ibkr_usd_total(snapshot: BrokerSnapshotDict) -> float:
    nlv_usd = float(snapshot.get("net_liquidation_usd") or 0.0)
    if nlv_usd > 0.0:
        return round(nlv_usd, 2)
    base = str(snapshot.get("base_currency") or "USD").upper()
    nlv = float(snapshot.get("net_liquidation_base") or 0.0)
    if base == "USD":
        return round(nlv, 2)
    fx = float(snapshot.get("usd_to_base_fx") or 1.0)
    if fx > 0.0 and abs(fx - 1.0) > 1e-4:
        return round(nlv / fx, 2)
    return round(nlv, 2)


def _estimate_futures_margin_usd(symbol: str, instrument: str, qty: int) -> float | None:
    """Estimate initial margin in USD for a CME Micro/Full future from CME_FUTURES_SPECS."""
    sym_u = str(symbol or "").strip().upper()
    is_full = str(instrument or "").lower() == "cme_emini_future"
    for spec in CME_FUTURES_SPECS.values():
        micro = str(spec["micro"]).upper()
        full = str(spec["full"]).upper()
        if sym_u == micro or sym_u.startswith(micro):
            m1 = float(spec["micro_margin"])
            return round(m1 * max(1, qty), 2)
        if sym_u == full or sym_u.startswith(full):
            mult = float(spec["ratio"]) if is_full else 1.0
            m1 = float(spec["micro_margin"]) * mult
            return round(m1 * max(1, qty), 2)
    return None


def _bp_and_risk_for_broker_pos(bp: BrokerPositionDict) -> tuple[float, float]:
    """Compute Buying Power & Risk strictly in USD (never mixing base-currency PLN into USD fields)."""
    val_usd = abs(float(bp["position_value_usd"] or 0.0))
    cost_usd = abs(float(bp["cost_basis_usd"] or 0.0))
    if bp["inferred_sleeve"] == "haa":
        amt = round(val_usd if val_usd > 0 else cost_usd, 2)
        return amt, round(amt * 0.15, 2)
    if bp["asset_class"] in ("OPT", "FOP"):
        amt = round(cost_usd if cost_usd > 0 else val_usd, 2)
        if bp["instrument"] == "option_5leg" or bp["inferred_sleeve"] == "timeflies":
            return amt, round(amt * 0.18, 2)
        return amt, amt
    if bp["asset_class"] == "FUT":
        est_margin = _estimate_futures_margin_usd(bp["symbol"], bp["instrument"], bp["qty"])
        if est_margin is not None and est_margin > 0:
            return est_margin, round(est_margin * 0.50, 2)
    amt = round(val_usd if val_usd > 0 else cost_usd, 2)
    return amt, round(amt * 0.10, 2)


def _next_unique_id(existing_ids: set[str], sleeve: str, date_str: str, symbol: str, tag: str = "") -> str:
    prefix = _SLEEVE_PREFIX.get(sleeve, "JDB")
    core = f"{prefix}-{date_str}-{symbol.upper()}" + (f"-{tag}" if tag else "")
    pid = core
    n = 2
    while pid in existing_ids:
        pid = f"{core}-{n}"
        n += 1
    existing_ids.add(pid)
    return pid


def _lookup_underlying_entry_spot(symbol: str, entry_date: str, cache_dir: Path | None) -> float | None:
    """Look up underlying spot close on/before `entry_date` from local Yahoo CSV cache (zero network)."""
    if cache_dir is None or not entry_date or not cache_dir.exists():
        return None
    try:
        target = dt.date.fromisoformat(entry_date[:10])
    except ValueError:
        return None
    sym_u = symbol.upper()
    lookup_syms = [sym_u]
    if sym_u == "RUT":
        lookup_syms.append("^RUT")
    elif sym_u == "SPX":
        lookup_syms.append("^GSPC")
    candidates: list[Path] = []
    for lsym in lookup_syms:
        safe = _safe_cache_stem(lsym)
        candidates.append(cache_dir / f"{safe}_30y_1d.csv")
        candidates.extend(sorted(cache_dir.glob(f"{safe}_*y_1d.csv")))
    seen: set[Path] = set()
    for path in candidates:
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        try:
            bars = load_csv_bars(path)
        except (OSError, ValueError, KeyError):
            continue
        if not bars:
            continue
        chosen = None
        for b in bars:
            if b.date <= target:
                chosen = b
            else:
                break
        if chosen is not None and (target - chosen.date).days <= 14:
            return round(float(chosen.close), 2)
    return None


def _resolve_entry_price(
    bp: BrokerPositionDict,
    entry_date: str,
    cache_dir: Path | None,
    existing_entry_price: float | None = None,
) -> float | None:
    """Resolve `Position.entry_price`: underlying spot for options (never contract premium!), cost price for STK/FUT."""
    cbp = float(bp.get("cost_basis_price") or 0.0)
    if bp["asset_class"] in ("OPT", "FOP"):
        spot = _lookup_underlying_entry_spot(bp["symbol"], entry_date, cache_dir)
        if spot is not None and spot > 0:
            return spot
        # Avoid preserving a previously mis-stored tiny option premium if we know it was a combo/spread
        if existing_entry_price is not None and existing_entry_price > 0 and cbp > 0:
            if abs(existing_entry_price - round(cbp, 2)) < 0.05:
                return None
        return existing_entry_price
    return round(cbp, 2) if cbp > 0 else existing_entry_price


def _find_matching_manual_open(
    bp: BrokerPositionDict,
    manual_open: Sequence[Position],
    claimed_ids: set[str],
) -> Position | None:
    """Match an IBKR open position against an unlinked `source == 'manual'` open position (never IKE)."""
    b_sym = canonical_broker_symbol(bp["symbol"])
    for p in manual_open:
        if p.id in claimed_ids:
            continue
        if canonical_broker_symbol(p.symbol) != b_sym:
            continue
        exact_match = p.direction == bp["direction"] and int(p.qty) == int(bp["qty"])
        opt_match = (
            bp["asset_class"] in ("OPT", "FOP")
            and p.instrument.startswith("option")
            and (p.instrument == bp["instrument"] or bp["inferred_sleeve"] == p.sleeve)
        )
        if exact_match or opt_match:
            return p
    return None


_NUMERIC_TID_RE = re.compile(r"\b\d{6,}\b")


def _extract_trade_ids(ref: str) -> set[str]:
    return set(_NUMERIC_TID_RE.findall(str(ref or "")))


def _closed_trade_bp_and_risk(tr: BrokerTradeDict) -> tuple[float, float]:
    """Compute realistic Buying Power & Risk for a closed IBKR trade (never setting risk == abs(pnl)!)."""
    if tr["asset_class"] == "FUT":
        est_m = _estimate_futures_margin_usd(tr["symbol"], tr["instrument"], tr["qty"])
        return (est_m, 0.0) if (est_m is not None and est_m > 0) else (0.0, 0.0)
    if tr["instrument"] in ("option_5leg", "option_combo", "option_4leg") or tr["inferred_sleeve"] == "timeflies":
        # Multi-leg / TimeFlies structural BPR depends on wing widths & calendar margin, not raw net debit alone
        return 0.0, 0.0
    entry_cost = float(tr.get("entry_cost_usd") or 0.0)
    if entry_cost <= 1.0:
        return 0.0, 0.0
    amt = round(entry_cost, 2)
    if tr["asset_class"] in ("OPT", "FOP"):
        # Physics guard: a genuine defined-risk debit spread/option cannot lose more than entry debit + fees
        net_pnl = float(tr["realized_pnl_usd"]) + float(tr["commission_usd"])
        if net_pnl < -(amt + abs(float(tr["commission_usd"])) + 5.0):
            return 0.0, 0.0
        return amt, amt
    # Stocks / ETFs: entry cost is real deployed capital; Flex does not record discretionary stop-loss risk
    return amt, 0.0


def _closed_row_needs_repair(pos: Position, tr: BrokerTradeDict) -> bool:
    """Detect previously synced closed rows with bogus `risk == abs(pnl)` or false `Jade Lizard 4-Leg` tag."""
    if pos.source != "ibkr_flex" or pos.status != "closed":
        return False
    if "4-Leg Combo Close" in (pos.notes or "") and (
        (pos.sleeve == "jade_lizard" and tr["inferred_sleeve"] != "jade_lizard")
        or (pos.instrument == "option_4leg" and tr["instrument"] != "option_4leg")
    ):
        return True
    pnl_abs = abs(float(pos.realized_pnl_usd or 0.0))
    if pnl_abs > 1.0 and abs(float(pos.risk_usd or 0.0) - pnl_abs) < 0.05:
        bp_c, risk_c = _closed_trade_bp_and_risk(tr)
        if abs(float(pos.risk_usd or 0.0) - risk_c) >= 0.05 or abs(float(pos.buying_power_usd or 0.0) - bp_c) >= 0.05:
            return True
    return False


def _repair_closed_position_fields(pos: Position, tr: BrokerTradeDict) -> None:
    """Heal bogus `risk == abs(pnl)` and false `option_4leg`/`jade_lizard` tags on synced closed rows in-place."""
    bp_c, risk_c = _closed_trade_bp_and_risk(tr)
    pos.buying_power_usd = bp_c
    pos.risk_usd = risk_c
    if tr.get("entry_date"):
        pos.entry_date = str(tr["entry_date"])
    if "4-Leg Combo Close" in (pos.notes or ""):
        if pos.sleeve == "jade_lizard" and tr["inferred_sleeve"] != "jade_lizard":
            pos.sleeve = tr["inferred_sleeve"]
        if pos.instrument == "option_4leg" and tr["instrument"] != "option_4leg":
            pos.instrument = tr["instrument"]
        pos.notes = (pos.notes or "").replace("4-Leg Combo Close", "4-Leg Option Combo Close")


def _find_upgradeable_closed_position(
    tr: BrokerTradeDict,
    existing_closed: Sequence[Position],
    claimed_ids: set[str],
) -> Position | None:
    """Match an incoming IBKR closed trade to an existing manual or round-trip closed row to upgrade in-place."""
    tsym = canonical_broker_symbol(tr["symbol"])
    tdate = tr["trade_date"][:10]
    in_tids = _extract_trade_ids(tr["broker_ref"])
    for p in existing_closed:
        if p.id in claimed_ids:
            continue
        if canonical_broker_symbol(p.symbol) != tsym:
            continue
        if (p.exit_date or p.entry_date or "")[:10] != tdate:
            continue
        if p.source == "manual" and not p.broker_ref:
            return p
        if p.source == "ibkr_flex" and p.broker_ref and p.broker_ref != tr["broker_ref"]:
            if p.broker_ref.startswith("IBKR-TRD-RT:"):
                return p
            if in_tids and (in_tids & _extract_trade_ids(p.broker_ref)):
                return p
    return None


def _preview_closed_and_manual_diffs(
    open_by_ref: dict[str, Position],
    manual_open: Sequence[Position],
    existing_closed: Sequence[Position],
    closed_trades: Sequence[BrokerTradeDict],
    *,
    all_refs: set[str],
    seen_broker_open_refs: set[str],
    seen_broker_open_syms: set[str],
    claimed_manual_open_ids: set[str],
) -> tuple[list[ReconcileItemDict], list[ReconcileItemDict], list[str]]:
    """Compute preview close items, new closed trades, and dedup warnings."""
    closed_open: list[ReconcileItemDict] = []
    new_closed: list[ReconcileItemDict] = []
    extra_warnings: list[str] = []

    for ref, cur in open_by_ref.items():
        if ref not in seen_broker_open_refs:
            closed_open.append(
                {
                    "action": "close_open",
                    "symbol": cur.symbol,
                    "sleeve": cur.sleeve,
                    "instrument": cur.instrument,
                    "qty": cur.qty,
                    "broker_ref": ref,
                    "detail": f"No longer open in IBKR Flex ({cur.id}) — mark closed",
                }
            )

    consumed_closed_refs: set[str] = set()
    for mpos in manual_open:
        if mpos.id in claimed_manual_open_ids:
            continue
        msym = canonical_broker_symbol(mpos.symbol)
        if msym in seen_broker_open_syms:
            continue
        hit_tr = next(
            (
                tr
                for tr in closed_trades
                if tr["broker_ref"] not in all_refs
                and tr["broker_ref"] not in consumed_closed_refs
                and canonical_broker_symbol(tr["symbol"]) == msym
                and (not mpos.entry_date or tr["trade_date"] >= mpos.entry_date[:10])
            ),
            None,
        )
        if hit_tr is not None:
            consumed_closed_refs.add(hit_tr["broker_ref"])
            net_p = round(hit_tr["realized_pnl_usd"] + hit_tr["commission_usd"], 2)
            closed_open.append(
                {
                    "action": "close_open",
                    "symbol": mpos.symbol,
                    "sleeve": mpos.sleeve,
                    "instrument": mpos.instrument,
                    "qty": mpos.qty,
                    "broker_ref": hit_tr["broker_ref"],
                    "detail": f"Closed in IBKR Flex on {hit_tr['trade_date']} ({mpos.id}) | Net ${net_p:+.2f} USD",
                    "pnl_usd": net_p,
                }
            )

    claimed_closed_ids: set[str] = set()
    closed_by_ref = {p.broker_ref: p for p in existing_closed if p.source == "ibkr_flex" and p.broker_ref}
    for tr in closed_trades:
        tref = tr["broker_ref"]
        if tref in consumed_closed_refs:
            continue
        if tref in all_refs:
            same_pos = closed_by_ref.get(tref)
            if same_pos is not None and _closed_row_needs_repair(same_pos, tr):
                net_pnl_usd = round(tr["realized_pnl_usd"] + tr["commission_usd"], 2)
                new_closed.append(
                    {
                        "action": "add_closed",
                        "symbol": tr["symbol"],
                        "sleeve": tr["inferred_sleeve"] if same_pos.sleeve == "jade_lizard" else same_pos.sleeve,
                        "instrument": tr["instrument"] if same_pos.instrument == "option_4leg" else same_pos.instrument,
                        "qty": same_pos.qty,
                        "broker_ref": tref,
                        "detail": f"Repair {same_pos.id} ({tr['trade_date']}) — fix risk/BP & strategy tag",
                        "pnl_usd": net_pnl_usd,
                    }
                )
            continue
        dup_closed = _find_upgradeable_closed_position(tr, existing_closed, claimed_closed_ids)
        if dup_closed is not None:
            claimed_closed_ids.add(dup_closed.id)
            net_pnl_usd = round(tr["realized_pnl_usd"] + tr["commission_usd"], 2)
            new_closed.append(
                {
                    "action": "add_closed",
                    "symbol": tr["symbol"],
                    "sleeve": dup_closed.sleeve,
                    "instrument": dup_closed.instrument,
                    "qty": dup_closed.qty,
                    "broker_ref": tref,
                    "detail": f"Link & enrich {dup_closed.id} ({tr['trade_date']}) | Realized ${tr['realized_pnl_usd']:+.2f}, Comm ${tr['commission_usd']:+.2f} USD",
                    "pnl_usd": net_pnl_usd,
                }
            )
            extra_warnings.append(
                f"Matched already-closed trade {dup_closed.id} ({tr['trade_date']}) — will upgrade with official IBKR Flex FIFO & FX without duplicating."
            )
            continue
        net_pnl_usd = round(tr["realized_pnl_usd"] + tr["commission_usd"], 2)
        new_closed.append(
            {
                "action": "add_closed",
                "symbol": tr["symbol"],
                "sleeve": tr["inferred_sleeve"],
                "instrument": tr["instrument"],
                "qty": tr["qty"],
                "broker_ref": tref,
                "detail": f"Closed {tr['trade_date']} ({tr['description']}) | Realized ${tr['realized_pnl_usd']:+.2f}, Comm ${tr['commission_usd']:+.2f} USD",
                "pnl_usd": net_pnl_usd,
            }
        )
    return closed_open, new_closed, extra_warnings


def preview_flex_reconciliation(
    snapshot: BrokerSnapshotDict,
    existing_positions: Sequence[Position],
    *,
    cache_dir: Path | None = None,
) -> ReconcileDiffDict:
    """Compute a non-destructive preview diff between an IBKR Flex snapshot and local positions."""
    open_by_ref: dict[str, Position] = {}
    all_refs: set[str] = set()
    manual_open: list[Position] = []
    existing_closed: list[Position] = []
    preserved_count = 0

    for p in existing_positions:
        if p.broker_ref:
            all_refs.add(p.broker_ref)
            if p.status == "open" and p.source == "ibkr_flex":
                open_by_ref[p.broker_ref] = p
        if p.status == "closed" and p.source in ("manual", "ibkr_flex"):
            existing_closed.append(p)
        if p.source != "ibkr_flex":
            preserved_count += 1
            if p.source == "manual" and p.status == "open":
                manual_open.append(p)

    new_open: list[ReconcileItemDict] = []
    updated_open: list[ReconcileItemDict] = []
    warnings = list(snapshot.get("warnings") or [])
    seen_broker_open_refs: set[str] = set()
    seen_broker_open_syms: set[str] = set()
    claimed_manual_open_ids: set[str] = set()

    for bp in snapshot.get("positions") or []:
        ref = bp["broker_ref"]
        seen_broker_open_refs.add(ref)
        seen_broker_open_syms.add(canonical_broker_symbol(bp["symbol"]))
        bp_usd, _risk_usd = _bp_and_risk_for_broker_pos(bp)
        target_open_date = bp["open_date"] or snapshot["as_of"]
        target_unrl = round(bp["unrealized_pnl_usd"], 2) if bp["has_unrealized_pnl"] else None
        mark_val = abs(float(bp["position_value_usd"] or 0.0))
        if ref in open_by_ref:
            cur = open_by_ref[ref]
            eff_date = bp["open_date"] or cur.entry_date
            target_ep = _resolve_entry_price(bp, eff_date, cache_dir, existing_entry_price=cur.entry_price)
            ep_changed = (target_ep != cur.entry_price) and (
                target_ep is None or cur.entry_price is None or abs(target_ep - cur.entry_price) >= 0.05
            )
            unrl_changed = (target_unrl != cur.broker_unrealized_pnl_usd) and (
                target_unrl is None
                or cur.broker_unrealized_pnl_usd is None
                or abs(target_unrl - cur.broker_unrealized_pnl_usd) >= 0.50
            )
            date_changed = bool(bp["open_date"] and bp["open_date"] != cur.entry_date)
            if cur.qty != bp["qty"] or abs(cur.buying_power_usd - bp_usd) >= 1.0 or ep_changed or unrl_changed or date_changed:
                unrl_txt = f" · Mark ${mark_val:,.2f} · Unrl ${target_unrl:+.2f}" if target_unrl is not None else ""
                updated_open.append(
                    {
                        "action": "update_open",
                        "symbol": bp["symbol"],
                        "sleeve": bp["inferred_sleeve"],
                        "instrument": bp["instrument"],
                        "qty": bp["qty"],
                        "broker_ref": ref,
                        "detail": f"Update {eff_date} · qty {cur.qty}->{bp['qty']}, Cost ${cur.buying_power_usd:,.2f}->${bp_usd:,.2f}{unrl_txt}",
                    }
                )
            continue

        matched_m = _find_matching_manual_open(bp, manual_open, claimed_manual_open_ids)
        if matched_m is not None:
            claimed_manual_open_ids.add(matched_m.id)
            unrl_txt = f" · Mark ${mark_val:,.2f} · Unrl ${target_unrl:+.2f}" if target_unrl is not None else ""
            warnings.append(
                f"Matched existing manual open position for {bp['symbol']} ({bp['direction']} x{bp['qty']}) — will link to IBKR Flex (preserving Stop/K1/Target & notes)."
            )
            updated_open.append(
                {
                    "action": "update_open",
                    "symbol": bp["symbol"],
                    "sleeve": matched_m.sleeve,
                    "instrument": bp["instrument"],
                    "qty": bp["qty"],
                    "broker_ref": ref,
                    "detail": f"Link {matched_m.id} -> IBKR Flex ({target_open_date}) · Cost ${bp_usd:,.2f}{unrl_txt}",
                }
            )
            continue

        unrl_txt = f" -> Mark ${mark_val:,.2f} · Unrl ${target_unrl:+.2f}" if target_unrl is not None else ""
        new_open.append(
            {
                "action": "add_open",
                "symbol": bp["symbol"],
                "sleeve": bp["inferred_sleeve"],
                "instrument": bp["instrument"],
                "qty": bp["qty"],
                "broker_ref": ref,
                "detail": f"{bp['description']} ({target_open_date}) | {bp['direction'].upper()} x{bp['qty']} · Cost ${bp_usd:,.2f}{unrl_txt}",
            }
        )

    closed_open, new_closed, extra_warnings = _preview_closed_and_manual_diffs(
        open_by_ref,
        manual_open,
        existing_closed,
        list(snapshot.get("closed_trades") or []),
        all_refs=all_refs,
        seen_broker_open_refs=seen_broker_open_refs,
        seen_broker_open_syms=seen_broker_open_syms,
        claimed_manual_open_ids=claimed_manual_open_ids,
    )
    warnings.extend(extra_warnings)

    return {
        "masked_account_id": snapshot["masked_account_id"],
        "as_of": snapshot["as_of"],
        "base_currency": snapshot["base_currency"],
        "net_liquidation_base": snapshot["net_liquidation_base"],
        "ibkr_usd_total_est": _estimate_ibkr_usd_total(snapshot),
        "usd_to_base_fx": snapshot["usd_to_base_fx"],
        "cash_balances": list(snapshot.get("cash_balances") or []),
        "new_open_positions": new_open,
        "updated_open_positions": updated_open,
        "closed_open_positions": closed_open,
        "new_closed_trades": new_closed,
        "preserved_manual_or_ike_count": preserved_count,
        "warnings": warnings,
        "applied": False,
    }


def _find_matching_closed_trade(
    pos: Position,
    trades: Sequence[BrokerTradeDict],
    used_trade_refs: set[str],
) -> tuple[float, str, float | None, float | None, float | None]:
    """Match and sum all unused closing trades for `pos` on the same canonical symbol."""
    psym = canonical_broker_symbol(pos.symbol)
    matched = [
        tr
        for tr in trades
        if tr["broker_ref"] not in used_trade_refs
        and canonical_broker_symbol(tr["symbol"]) == psym
        and (not pos.entry_date or tr["trade_date"] >= pos.entry_date[:10])
    ]
    if not matched:
        matched = [
            tr
            for tr in trades
            if tr["broker_ref"] not in used_trade_refs and canonical_broker_symbol(tr["symbol"]) == psym
        ]
    if not matched:
        return 0.0, dt.date.today().isoformat(), None, None, None
    for tr in matched:
        used_trade_refs.add(tr["broker_ref"])
    net_usd = round(sum(tr["realized_pnl_usd"] + tr["commission_usd"] for tr in matched), 2)
    comm_usd = round(sum(tr["commission_usd"] for tr in matched), 2)
    net_base = round(sum(tr["realized_pnl_base"] + tr["commission_base"] for tr in matched), 2)
    ex_date = max(tr["trade_date"] for tr in matched)
    fx_rate = matched[-1]["fx_rate_to_base"]
    return net_usd, ex_date, comm_usd, fx_rate, net_base


def _find_matching_manual_snapshot(
    positions: Sequence[Position],
    *,
    symbol: str,
    direction: str,
    open_date: str,
) -> Position | None:
    """Read-only lookup for a recent manual fill carrying a model expectation snapshot."""
    sym_u = symbol.upper()
    try:
        target = dt.date.fromisoformat(open_date[:10])
    except ValueError:
        target = None
    best: Position | None = None
    best_days = 999
    for p in positions:
        if p.source != "manual" or p.symbol.upper() != sym_u or p.direction != direction:
            continue
        if p.model_entry_cost_usd is None and not p.rule_flags:
            continue
        days = 0
        if target is not None and p.entry_date:
            try:
                days = abs((target - dt.date.fromisoformat(p.entry_date[:10])).days)
            except ValueError:
                days = 999
        if days <= 5 and days < best_days:
            best = p
            best_days = days
    return best


def _refresh_open_mark_dates(
    open_ibkr_by_ref: dict[str, Position],
    bp_by_ref: dict[str, BrokerPositionDict],
    as_of: str,
) -> None:
    """Keep `broker_mark_as_of` current for unchanged synced open positions."""
    for ref, cur in open_ibkr_by_ref.items():
        bp = bp_by_ref.get(ref)
        if bp is not None and bp["has_unrealized_pnl"]:
            cur.broker_mark_as_of = as_of


def _apply_open_updates_and_links(
    diff: ReconcileDiffDict,
    snapshot: BrokerSnapshotDict,
    positions: list[Position],
    open_ibkr_by_ref: dict[str, Position],
    bp_by_ref: dict[str, BrokerPositionDict],
    existing_refs: set[str],
    *,
    cache_dir: Path | None,
) -> tuple[list[Position], set[str]]:
    """Update synced open positions and link/promote matched manual fills into IBKR Flex."""
    manual_open_list = [p for p in positions if p.status == "open" and p.source == "manual"]
    claimed_manual_ids: set[str] = set()
    for upd in diff["updated_open_positions"]:
        bp = bp_by_ref.get(upd["broker_ref"])
        if bp is None:
            continue
        cur = open_ibkr_by_ref.get(upd["broker_ref"])
        if cur is None:
            cur = _find_matching_manual_open(bp, manual_open_list, claimed_manual_ids)
            if cur is None:
                continue
            claimed_manual_ids.add(cur.id)
            cur.source = "ibkr_flex"
            cur.broker_ref = bp["broker_ref"]
            existing_refs.add(bp["broker_ref"])
            open_ibkr_by_ref[bp["broker_ref"]] = cur
            if bp["expiry"] and not cur.exit_by_date:
                cur.exit_by_date = bp["expiry"]
        bp_usd, risk_usd = _bp_and_risk_for_broker_pos(bp)
        cur.qty = bp["qty"]
        cur.buying_power_usd = bp_usd
        cur.risk_usd = risk_usd
        if bp["open_date"]:
            cur.entry_date = bp["open_date"]
        cur.entry_price = _resolve_entry_price(bp, cur.entry_date, cache_dir, existing_entry_price=cur.entry_price)
        cur.broker_unrealized_pnl_usd = round(bp["unrealized_pnl_usd"], 2) if bp["has_unrealized_pnl"] else None
        cur.broker_mark_as_of = snapshot["as_of"] if bp["has_unrealized_pnl"] else None
        cur.fx_rate_to_base = bp["fx_rate_to_base"]
        cur.base_currency = snapshot["base_currency"]
    _refresh_open_mark_dates(open_ibkr_by_ref, bp_by_ref, snapshot["as_of"])
    return manual_open_list, claimed_manual_ids


def _apply_close_and_enrich_trades(
    diff: ReconcileDiffDict,
    snapshot: BrokerSnapshotDict,
    positions: list[Position],
    open_ibkr_by_ref: dict[str, Position],
    manual_open_list: Sequence[Position],
    claimed_manual_ids: set[str],
    closed_trades: Sequence[BrokerTradeDict],
    existing_ids: set[str],
    existing_refs: set[str],
) -> None:
    """Auto-close IBKR & matched manual open positions, enrich manual closes, and append new closes."""
    used_trade_refs: set[str] = set()
    tr_by_ref = {t["broker_ref"]: t for t in closed_trades}
    for cls_item in diff["closed_open_positions"]:
        cur = open_ibkr_by_ref.get(cls_item["broker_ref"])
        if cur is not None and cur.source == "ibkr_flex":
            pnl_val, ex_date, comm_u, fx_r, net_base = _find_matching_closed_trade(cur, closed_trades, used_trade_refs)
            cur.status = "closed"
            cur.exit_date = ex_date
            cur.realized_pnl_usd = pnl_val
            if comm_u is not None:
                cur.commission_usd = comm_u
                cur.fx_rate_to_base = fx_r
                cur.base_currency = snapshot["base_currency"]
                cur.realized_pnl_base = net_base
            continue
        hit_tr = tr_by_ref.get(cls_item["broker_ref"])
        if hit_tr is not None and hit_tr["broker_ref"] not in used_trade_refs:
            msym = canonical_broker_symbol(cls_item["symbol"])
            mcur = next(
                (
                    p
                    for p in manual_open_list
                    if p.status == "open"
                    and p.id not in claimed_manual_ids
                    and canonical_broker_symbol(p.symbol) == msym
                ),
                None,
            )
            if mcur is not None:
                used_trade_refs.add(hit_tr["broker_ref"])
                existing_refs.add(hit_tr["broker_ref"])
                mcur.source = "ibkr_flex"
                mcur.broker_ref = hit_tr["broker_ref"]
                mcur.status = "closed"
                mcur.exit_date = hit_tr["trade_date"]
                mcur.realized_pnl_usd = round(hit_tr["realized_pnl_usd"] + hit_tr["commission_usd"], 2)
                mcur.commission_usd = round(hit_tr["commission_usd"], 2)
                mcur.fx_rate_to_base = hit_tr["fx_rate_to_base"]
                mcur.base_currency = snapshot["base_currency"]
                mcur.realized_pnl_base = round(hit_tr["realized_pnl_base"] + hit_tr["commission_base"], 2)

    existing_closed_list = [p for p in positions if p.status == "closed" and p.source in ("manual", "ibkr_flex")]
    closed_by_ref = {p.broker_ref: p for p in existing_closed_list if p.broker_ref}
    claimed_upgraded_ids: set[str] = set()
    for tr_row in closed_trades:
        tref = tr_row["broker_ref"]
        same_ref_pos = closed_by_ref.get(tref)
        if same_ref_pos is not None and _closed_row_needs_repair(same_ref_pos, tr_row):
            _repair_closed_position_fields(same_ref_pos, tr_row)
            continue
        if tref in existing_refs or tref in used_trade_refs:
            continue
        m_cls = _find_upgradeable_closed_position(tr_row, existing_closed_list, claimed_upgraded_ids)
        if m_cls is not None:
            claimed_upgraded_ids.add(m_cls.id)
            used_trade_refs.add(tref)
            existing_refs.add(tref)
            m_cls.source = "ibkr_flex"
            m_cls.broker_ref = tref
            m_cls.realized_pnl_usd = round(tr_row["realized_pnl_usd"] + tr_row["commission_usd"], 2)
            m_cls.commission_usd = round(tr_row["commission_usd"], 2)
            m_cls.fx_rate_to_base = tr_row["fx_rate_to_base"]
            m_cls.base_currency = snapshot["base_currency"]
            m_cls.realized_pnl_base = round(tr_row["realized_pnl_base"] + tr_row["commission_base"], 2)
            if _closed_row_needs_repair(m_cls, tr_row):
                _repair_closed_position_fields(m_cls, tr_row)

    for c_item in diff["new_closed_trades"]:
        tref = c_item["broker_ref"]
        if tref in existing_refs or tref in used_trade_refs:
            continue
        tr_add = tr_by_ref.get(tref)
        if tr_add is None:
            continue
        net_pnl_usd = round(tr_add["realized_pnl_usd"] + tr_add["commission_usd"], 2)
        net_pnl_base = round(tr_add["realized_pnl_base"] + tr_add["commission_base"], 2)
        bp_c, risk_c = _closed_trade_bp_and_risk(tr_add)
        pid = _next_unique_id(existing_ids, tr_add["inferred_sleeve"], tr_add["trade_date"], tr_add["symbol"], "IBKRC")
        positions.append(
            Position(
                id=pid,
                sleeve=tr_add["inferred_sleeve"],
                status="closed",
                symbol=tr_add["symbol"].upper(),
                category=f"IBKR_{tr_add['asset_class']}",
                instrument=tr_add["instrument"],
                direction="short" if tr_add["buy_sell"] == "BUY" else "long",
                qty=tr_add["qty"],
                entry_date=str(tr_add.get("entry_date") or tr_add["trade_date"]),
                exit_date=tr_add["trade_date"],
                buying_power_usd=bp_c,
                risk_usd=risk_c,
                realized_pnl_usd=net_pnl_usd,
                notes=(
                    f"IBKR Flex ({snapshot['masked_account_id']}): {tr_add['description']} "
                    f"| Realized ${tr_add['realized_pnl_usd']:+.2f}, Comm ${tr_add['commission_usd']:+.2f} USD, FX {tr_add['fx_rate_to_base']}"
                )[:240],
                source="ibkr_flex",
                broker_ref=tref,
                commission_usd=round(tr_add["commission_usd"], 2),
                fx_rate_to_base=tr_add["fx_rate_to_base"],
                base_currency=snapshot["base_currency"],
                realized_pnl_base=net_pnl_base,
            )
        )
        existing_refs.add(tref)


def apply_flex_reconciliation(
    positions_path: Path,
    snapshot: BrokerSnapshotDict,
    *,
    cache_dir: Path | None = None,
) -> ReconcileDiffDict:
    """Atomically apply non-destructive IBKR Flex reconciliation to `positions.json`."""
    with _positions_file_lock(positions_path):
        positions = load_positions(positions_path)
        diff = preview_flex_reconciliation(snapshot, positions, cache_dir=cache_dir)

        existing_ids = {p.id for p in positions}
        existing_refs = {p.broker_ref for p in positions if p.broker_ref}
        open_ibkr_by_ref = {
            p.broker_ref: p for p in positions if p.status == "open" and p.source == "ibkr_flex" and p.broker_ref
        }
        bp_by_ref = {bp["broker_ref"]: bp for bp in (snapshot.get("positions") or [])}
        closed_trades = list(snapshot.get("closed_trades") or [])

        manual_open_list, claimed_manual_ids = _apply_open_updates_and_links(
            diff, snapshot, positions, open_ibkr_by_ref, bp_by_ref, existing_refs, cache_dir=cache_dir
        )

        # 2. Add new IBKR open positions
        for add_item in diff["new_open_positions"]:
            bp = bp_by_ref.get(add_item["broker_ref"])
            if bp is None or bp["broker_ref"] in existing_refs:
                continue
            bp_usd, risk_usd = _bp_and_risk_for_broker_pos(bp)
            open_date = bp["open_date"] or snapshot["as_of"]
            pid = _next_unique_id(existing_ids, bp["inferred_sleeve"], open_date, bp["symbol"], "IBKR")
            entry_px = _resolve_entry_price(bp, open_date, cache_dir)
            manual_snap = _find_matching_manual_snapshot(
                positions, symbol=bp["symbol"], direction=bp["direction"], open_date=open_date
            )
            positions.append(
                Position(
                    id=pid,
                    sleeve=manual_snap.sleeve if manual_snap is not None else bp["inferred_sleeve"],
                    status="open",
                    symbol=bp["symbol"].upper(),
                    category=f"IBKR_{bp['asset_class']}",
                    instrument=bp["instrument"],
                    direction=bp["direction"],
                    qty=bp["qty"],
                    entry_date=open_date,
                    buying_power_usd=bp_usd,
                    risk_usd=risk_usd,
                    notes=f"IBKR Flex ({snapshot['masked_account_id']}): {bp['description']}"[:240],
                    entry_price=entry_px,
                    stop_price=manual_snap.stop_price if manual_snap is not None else None,
                    k1_price=manual_snap.k1_price if manual_snap is not None else None,
                    target_price=manual_snap.target_price if manual_snap is not None else None,
                    exit_by_date=bp["expiry"] or (manual_snap.exit_by_date if manual_snap is not None else None),
                    source="ibkr_flex",
                    broker_ref=bp["broker_ref"],
                    broker_unrealized_pnl_usd=round(bp["unrealized_pnl_usd"], 2) if bp["has_unrealized_pnl"] else None,
                    broker_mark_as_of=snapshot["as_of"] if bp["has_unrealized_pnl"] else None,
                    fx_rate_to_base=bp["fx_rate_to_base"],
                    base_currency=snapshot["base_currency"],
                    model_entry_cost_usd=manual_snap.model_entry_cost_usd if manual_snap is not None else None,
                    model_target_r=manual_snap.model_target_r if manual_snap is not None else None,
                    model_entry_iv_pct=manual_snap.model_entry_iv_pct if manual_snap is not None else None,
                    model_entry_vrp_pts=manual_snap.model_entry_vrp_pts if manual_snap is not None else None,
                    model_commission_est_usd=manual_snap.model_commission_est_usd if manual_snap is not None else None,
                    rule_flags=list(manual_snap.rule_flags) if manual_snap is not None else [],
                )
            )
            existing_refs.add(bp["broker_ref"])

        _apply_close_and_enrich_trades(
            diff, snapshot, positions, open_ibkr_by_ref, manual_open_list, claimed_manual_ids,
            closed_trades, existing_ids, existing_refs,
        )
        save_positions(positions_path, positions)

    diff["applied"] = True
    return diff
