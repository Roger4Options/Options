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
from collections.abc import Sequence
from pathlib import Path

from options_lab.broker.types import (
    BrokerPositionDict,
    BrokerSnapshotDict,
    BrokerTradeDict,
    ReconcileDiffDict,
    ReconcileItemDict,
)
from options_lab.core.data import _safe_cache_stem, load_csv_bars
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


def _bp_and_risk_for_broker_pos(bp: BrokerPositionDict) -> tuple[float, float]:
    """Compute Buying Power & Risk strictly in USD (never mixing base-currency PLN into USD fields)."""
    val_usd = abs(float(bp["position_value_usd"] or 0.0))
    cost_usd = abs(float(bp["cost_basis_usd"] or 0.0))
    if bp["inferred_sleeve"] == "haa":
        amt = round(val_usd if val_usd > 0 else cost_usd, 2)
        return amt, round(amt * 0.15, 2)
    if bp["asset_class"] in ("OPT", "FOP"):
        amt = round(cost_usd if cost_usd > 0 else val_usd, 2)
        return amt, amt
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
    safe = _safe_cache_stem(symbol.upper())
    candidates = [cache_dir / f"{safe}_30y_1d.csv"]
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
    if bp["asset_class"] in ("OPT", "FOP"):
        spot = _lookup_underlying_entry_spot(bp["symbol"], entry_date, cache_dir)
        if spot is not None and spot > 0:
            return spot
        # Avoid preserving a previously mis-stored tiny option premium if we know it was a combo/spread
        if existing_entry_price is not None and existing_entry_price > 0 and bp["cost_basis_price"] > 0:
            if abs(existing_entry_price - round(bp["cost_basis_price"], 2)) < 0.05:
                return None
        return existing_entry_price
    return round(bp["cost_basis_price"], 2) if bp["cost_basis_price"] > 0 else existing_entry_price


def preview_flex_reconciliation(
    snapshot: BrokerSnapshotDict,
    existing_positions: Sequence[Position],
    *,
    cache_dir: Path | None = None,
) -> ReconcileDiffDict:
    """Compute a non-destructive preview diff between an IBKR Flex snapshot and local positions."""
    open_by_ref: dict[str, Position] = {}
    all_refs: set[str] = set()
    manual_open_keys: set[tuple[str, str, int]] = set()
    manual_open_opt_syms: set[tuple[str, str]] = set()
    preserved_count = 0

    for p in existing_positions:
        if p.broker_ref:
            all_refs.add(p.broker_ref)
            if p.status == "open" and p.source == "ibkr_flex":
                open_by_ref[p.broker_ref] = p
        if p.source != "ibkr_flex":
            preserved_count += 1
            if p.status == "open":
                manual_open_keys.add((p.symbol.upper(), p.direction, int(p.qty)))
                if p.instrument.startswith("option"):
                    manual_open_opt_syms.add((p.symbol.upper(), p.instrument))

    new_open: list[ReconcileItemDict] = []
    updated_open: list[ReconcileItemDict] = []
    closed_open: list[ReconcileItemDict] = []
    new_closed: list[ReconcileItemDict] = []
    warnings = list(snapshot.get("warnings") or [])

    seen_broker_open_refs: set[str] = set()
    for bp in snapshot.get("positions") or []:
        ref = bp["broker_ref"]
        seen_broker_open_refs.add(ref)
        bp_usd, _risk_usd = _bp_and_risk_for_broker_pos(bp)
        target_open_date = bp["open_date"] or snapshot["as_of"]
        target_unrl = round(bp["unrealized_pnl_usd"], 2) if bp["has_unrealized_pnl"] else None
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
                mark_val = abs(float(bp["position_value_usd"] or 0.0))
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
        else:
            matched_manual = (bp["symbol"].upper(), bp["direction"], int(bp["qty"])) in manual_open_keys or (
                bp["asset_class"] in ("OPT", "FOP")
                and (bp["symbol"].upper(), bp["instrument"]) in manual_open_opt_syms
            )
            if matched_manual:
                warnings.append(
                    f"Matched existing manual open position for {bp['symbol']} ({bp['direction']} x{bp['qty']}) — kept manual record untouched."
                )
                continue
            mark_val = abs(float(bp["position_value_usd"] or 0.0))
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

    for tr in snapshot.get("closed_trades") or []:
        tref = tr["broker_ref"]
        if tref in all_refs:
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
) -> tuple[float, str, BrokerTradeDict | None]:
    for tr in trades:
        if tr["broker_ref"] in used_trade_refs:
            continue
        if tr["symbol"].upper() == pos.symbol.upper():
            used_trade_refs.add(tr["broker_ref"])
            return round(tr["realized_pnl_usd"] + tr["commission_usd"], 2), tr["trade_date"], tr
    return 0.0, dt.date.today().isoformat(), None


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

        # 1. Update existing synced open positions
        for upd in diff["updated_open_positions"]:
            cur = open_ibkr_by_ref.get(upd["broker_ref"])
            bp = bp_by_ref.get(upd["broker_ref"])
            if cur is None or bp is None:
                continue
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

        # 3. Close previously synced IBKR positions no longer open at broker (manual/IKE untouched!)
        used_trade_refs: set[str] = set()
        for cls_item in diff["closed_open_positions"]:
            cur = open_ibkr_by_ref.get(cls_item["broker_ref"])
            if cur is None or cur.source != "ibkr_flex":
                continue
            pnl_val, ex_date, matched_tr = _find_matching_closed_trade(cur, closed_trades, used_trade_refs)
            cur.status = "closed"
            cur.exit_date = ex_date
            cur.realized_pnl_usd = pnl_val
            if matched_tr is not None:
                cur.commission_usd = round(matched_tr["commission_usd"], 2)
                cur.fx_rate_to_base = matched_tr["fx_rate_to_base"]
                cur.base_currency = snapshot["base_currency"]
                cur.realized_pnl_base = round(matched_tr["realized_pnl_base"] + matched_tr["commission_base"], 2)

        # 4. Append remaining closed IBKR trades idempotently for Journal / PIT-38 Tax CSV
        tr_by_ref = {t["broker_ref"]: t for t in closed_trades}
        for c_item in diff["new_closed_trades"]:
            tref = c_item["broker_ref"]
            if tref in existing_refs or tref in used_trade_refs:
                continue
            tr = tr_by_ref.get(tref)
            if tr is None:
                continue
            net_pnl_usd = round(tr["realized_pnl_usd"] + tr["commission_usd"], 2)
            net_pnl_base = round(tr["realized_pnl_base"] + tr["commission_base"], 2)
            notional_usd = round(abs(tr["proceeds_usd"]), 2)
            pid = _next_unique_id(existing_ids, tr["inferred_sleeve"], tr["trade_date"], tr["symbol"], "IBKRC")
            positions.append(
                Position(
                    id=pid,
                    sleeve=tr["inferred_sleeve"],
                    status="closed",
                    symbol=tr["symbol"].upper(),
                    category=f"IBKR_{tr['asset_class']}",
                    instrument=tr["instrument"],
                    direction="short" if tr["buy_sell"] == "BUY" else "long",
                    qty=tr["qty"],
                    entry_date=tr["trade_date"],
                    exit_date=tr["trade_date"],
                    buying_power_usd=notional_usd,
                    risk_usd=round(max(notional_usd * 0.10, abs(net_pnl_usd)), 2),
                    realized_pnl_usd=net_pnl_usd,
                    notes=(
                        f"IBKR Flex ({snapshot['masked_account_id']}): {tr['description']} "
                        f"| Realized ${tr['realized_pnl_usd']:+.2f}, Comm ${tr['commission_usd']:+.2f} USD, FX {tr['fx_rate_to_base']}"
                    )[:240],
                    source="ibkr_flex",
                    broker_ref=tref,
                    commission_usd=round(tr["commission_usd"], 2),
                    fx_rate_to_base=tr["fx_rate_to_base"],
                    base_currency=snapshot["base_currency"],
                    realized_pnl_base=net_pnl_base,
                )
            )
            existing_refs.add(tref)

        save_positions(positions_path, positions)

    diff["applied"] = True
    return diff
