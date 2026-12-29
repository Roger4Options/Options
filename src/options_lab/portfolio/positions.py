"""Live open-position ledger & portfolio risk capacity tracker (data/positions.json)."""

from __future__ import annotations

import collections
import dataclasses
import datetime as dt
import json
import logging
import math
from pathlib import Path
from typing import Literal

from options_lab.core.storage import atomic_write_json
from options_lab.core.storage import file_lock as _positions_file_lock
from options_lab.core.types import CapacityStatus, OpenPositionsSummaryDict, SleeveName

logger = logging.getLogger(__name__)


_SLEEVE_PREFIX: dict[str, str] = {
    "timeflies": "TF",
    "jdb": "JDB",
    "mean_reversion": "MR",
    "jade_lizard": "JL",
    "vix_curl": "VIX",
    "haa": "HAA",
}


def _normalize_sleeve(sleeve: str) -> SleeveName:
    s = str(sleeve or "").strip().lower()
    aliases = {"mr": "mean_reversion", "jl": "jade_lizard", "vix": "vix_curl"}
    s = aliases.get(s, s)
    if s in _SLEEVE_PREFIX:
        return s  # type: ignore[return-value]
    raise ValueError(f"Invalid sleeve '{sleeve}'.")


def _require_finite(val: float, name: str) -> float:
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"{name} must be a finite number, got {val!r}")
    return f


@dataclasses.dataclass
class Position:
    id: str
    sleeve: SleeveName
    status: Literal["open", "closed"]
    symbol: str
    category: str
    instrument: str               # e.g. "option_5leg", "option_spread", "cme_micro_future"
    direction: Literal["long", "short", "neutral"]
    qty: int
    entry_date: str
    buying_power_usd: float
    risk_usd: float
    notes: str = ""
    entry_price: float | None = None
    stop_price: float | None = None
    k1_price: float | None = None
    target_price: float | None = None
    exit_by_date: str | None = None
    exit_date: str | None = None
    realized_pnl_usd: float | None = None
    source: str = "manual"        # "manual" | "ibkr_flex" | "ike_external"
    broker_ref: str = ""          # Optional broker conId / tradeID for idempotent sync
    broker_unrealized_pnl_usd: float | None = None
    broker_mark_as_of: str | None = None
    commission_usd: float | None = None
    fx_rate_to_base: float | None = None
    base_currency: str | None = None
    realized_pnl_base: float | None = None
    model_entry_cost_usd: float | None = None
    model_target_r: float | None = None
    model_entry_iv_pct: float | None = None
    model_entry_vrp_pts: float | None = None
    model_commission_est_usd: float | None = None
    rule_flags: list[str] = dataclasses.field(default_factory=list)


def load_positions(path: Path | None) -> list[Position]:
    """Load positions from JSON; recovers gracefully (logging a warning) if corrupt or missing."""
    if path is None or not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Failed to parse positions file %s (%s); returning empty ledger.", path, exc)
        return []
    items = raw.get("positions", raw) if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        logger.warning("Unexpected positions schema in %s; returning empty ledger.", path)
        return []
    out: list[Position] = []
    for row in items:
        if not isinstance(row, dict) or "id" not in row or "symbol" not in row:
            continue
        try:
            sleeve_norm = _normalize_sleeve(str(row.get("sleeve", "jdb")))
            out.append(
                Position(
                    id=str(row["id"]),
                    sleeve=sleeve_norm,
                    status=row.get("status", "open"),
                    symbol=str(row["symbol"]).upper(),
                    category=str(row.get("category", "Uncategorized")),
                    instrument=str(row.get("instrument", "option_spread")),
                    direction=row.get("direction", "neutral"),
                    qty=int(row.get("qty", 1)),
                    entry_date=str(row.get("entry_date", dt.date.today().isoformat())),
                    buying_power_usd=float(row.get("buying_power_usd", 0.0)),
                    risk_usd=float(row.get("risk_usd", 0.0)),
                    notes=str(row.get("notes", "")),
                    entry_price=float(row["entry_price"]) if row.get("entry_price") is not None else None,
                    stop_price=float(row["stop_price"]) if row.get("stop_price") is not None else None,
                    k1_price=float(row["k1_price"]) if row.get("k1_price") is not None else None,
                    target_price=float(row["target_price"]) if row.get("target_price") is not None else None,
                    exit_by_date=row.get("exit_by_date"),
                    exit_date=row.get("exit_date"),
                    realized_pnl_usd=float(row["realized_pnl_usd"]) if row.get("realized_pnl_usd") is not None else None,
                    source=str(row.get("source") or "manual"),
                    broker_ref=str(row.get("broker_ref") or ""),
                    broker_unrealized_pnl_usd=(
                        float(row["broker_unrealized_pnl_usd"])
                        if row.get("broker_unrealized_pnl_usd") is not None
                        else None
                    ),
                    broker_mark_as_of=str(row["broker_mark_as_of"]) if row.get("broker_mark_as_of") else None,
                    commission_usd=(
                        float(row["commission_usd"]) if row.get("commission_usd") is not None else None
                    ),
                    fx_rate_to_base=(
                        float(row["fx_rate_to_base"]) if row.get("fx_rate_to_base") is not None else None
                    ),
                    base_currency=str(row["base_currency"]) if row.get("base_currency") else None,
                    realized_pnl_base=(
                        float(row["realized_pnl_base"]) if row.get("realized_pnl_base") is not None else None
                    ),
                    model_entry_cost_usd=(
                        float(row["model_entry_cost_usd"]) if row.get("model_entry_cost_usd") is not None else None
                    ),
                    model_target_r=(
                        float(row["model_target_r"]) if row.get("model_target_r") is not None else None
                    ),
                    model_entry_iv_pct=(
                        float(row["model_entry_iv_pct"]) if row.get("model_entry_iv_pct") is not None else None
                    ),
                    model_entry_vrp_pts=(
                        float(row["model_entry_vrp_pts"]) if row.get("model_entry_vrp_pts") is not None else None
                    ),
                    model_commission_est_usd=(
                        float(row["model_commission_est_usd"])
                        if row.get("model_commission_est_usd") is not None
                        else None
                    ),
                    rule_flags=[
                        str(f).strip().upper()
                        for f in (row.get("rule_flags") or [])
                        if isinstance(f, str) and f.strip()
                    ]
                    if isinstance(row.get("rule_flags"), list)
                    else [],
                )
            )
        except (ValueError, TypeError, KeyError) as exc:
            logger.warning("Skipping malformed position row in %s: %s", path, exc)
    return out


def save_positions(path: Path, positions: list[Position]) -> None:
    payload = {
        "updated_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "positions": [dataclasses.asdict(p) for p in positions],
    }
    atomic_write_json(path, payload, prefix=".positions_")


@dataclasses.dataclass(frozen=True)
class PositionSpec:
    """Immutable specification for recording a new live position via `add_position_spec`."""

    sleeve: SleeveName
    symbol: str
    category: str
    instrument: str
    direction: Literal["long", "short", "neutral"]
    qty: int
    buying_power_usd: float
    risk_usd: float
    notes: str = ""
    entry_date: str | None = None
    entry_price: float | None = None
    stop_price: float | None = None
    k1_price: float | None = None
    target_price: float | None = None
    exit_by_date: str | None = None
    model_entry_cost_usd: float | None = None
    model_target_r: float | None = None
    model_entry_iv_pct: float | None = None
    model_entry_vrp_pts: float | None = None
    model_commission_est_usd: float | None = None
    rule_flags: tuple[str, ...] = ()


def add_position_spec(path: Path, spec: PositionSpec) -> Position:
    """Validate and atomically append a new open position described by a frozen `PositionSpec`."""
    norm_sleeve = _normalize_sleeve(spec.sleeve)
    if spec.direction not in ("long", "short", "neutral"):
        raise ValueError(f"Invalid direction '{spec.direction}'.")
    sym_clean = str(spec.symbol or "").strip().upper()
    if not sym_clean:
        raise ValueError("Position symbol cannot be empty.")
    if int(spec.qty) <= 0:
        raise ValueError(f"Position qty must be > 0, got {spec.qty}.")
    bp_f = _require_finite(spec.buying_power_usd, "buying_power_usd")
    risk_f = _require_finite(spec.risk_usd, "risk_usd")
    if bp_f < 0 or risk_f < 0:
        raise ValueError("Position buying_power_usd and risk_usd must be non-negative.")
    ep_f = _require_finite(spec.entry_price, "entry_price") if spec.entry_price is not None else None
    sp_f = _require_finite(spec.stop_price, "stop_price") if spec.stop_price is not None else None
    k1_f = _require_finite(spec.k1_price, "k1_price") if spec.k1_price is not None else None
    tp_f = _require_finite(spec.target_price, "target_price") if spec.target_price is not None else None
    mc_f = _require_finite(spec.model_entry_cost_usd, "model_entry_cost_usd") if spec.model_entry_cost_usd is not None else None
    mr_f = _require_finite(spec.model_target_r, "model_target_r") if spec.model_target_r is not None else None
    miv_f = _require_finite(spec.model_entry_iv_pct, "model_entry_iv_pct") if spec.model_entry_iv_pct is not None else None
    mvrp_f = _require_finite(spec.model_entry_vrp_pts, "model_entry_vrp_pts") if spec.model_entry_vrp_pts is not None else None
    mcomm_f = (
        _require_finite(spec.model_commission_est_usd, "model_commission_est_usd")
        if spec.model_commission_est_usd is not None
        else None
    )
    clean_flags = sorted({str(f).strip().upper() for f in spec.rule_flags if str(f).strip()})
    with _positions_file_lock(path):
        positions = load_positions(path)
        edate = spec.entry_date or dt.date.today().isoformat()
        prefix = _SLEEVE_PREFIX.get(norm_sleeve, "JDB")
        existing_ids = {p.id for p in positions}
        base_id = f"{prefix}-{edate}-{sym_clean}"
        pid = base_id
        suffix = 2
        while pid in existing_ids:
            pid = f"{base_id}-{suffix}"
            suffix += 1
        pos = Position(
            id=pid,
            sleeve=norm_sleeve,
            status="open",
            symbol=sym_clean,
            category=spec.category,
            instrument=spec.instrument,
            direction=spec.direction,
            qty=spec.qty,
            entry_date=edate,
            buying_power_usd=round(bp_f, 2),
            risk_usd=round(risk_f, 2),
            notes=spec.notes,
            entry_price=round(ep_f, 2) if ep_f is not None else None,
            stop_price=round(sp_f, 2) if sp_f is not None else None,
            k1_price=round(k1_f, 2) if k1_f is not None else None,
            target_price=round(tp_f, 2) if tp_f is not None else None,
            exit_by_date=spec.exit_by_date,
            model_entry_cost_usd=round(mc_f, 2) if mc_f is not None else None,
            model_target_r=round(mr_f, 2) if mr_f is not None else None,
            model_entry_iv_pct=round(miv_f, 2) if miv_f is not None else None,
            model_entry_vrp_pts=round(mvrp_f, 2) if mvrp_f is not None else None,
            model_commission_est_usd=round(mcomm_f, 2) if mcomm_f is not None else None,
            rule_flags=clean_flags,
        )
        positions.append(pos)
        save_positions(path, positions)
        return pos


def add_position(
    path: Path,
    sleeve: SleeveName,
    symbol: str,
    category: str,
    instrument: str,
    direction: Literal["long", "short", "neutral"],
    qty: int,
    buying_power_usd: float,
    risk_usd: float,
    notes: str = "",
    entry_date: str | None = None,
    entry_price: float | None = None,
    stop_price: float | None = None,
    k1_price: float | None = None,
    target_price: float | None = None,
    exit_by_date: str | None = None,
    model_entry_cost_usd: float | None = None,
    model_target_r: float | None = None,
    model_entry_iv_pct: float | None = None,
    model_entry_vrp_pts: float | None = None,
    model_commission_est_usd: float | None = None,
    rule_flags: tuple[str, ...] | list[str] | None = None,
) -> Position:
    """Backward-compatible wrapper around `add_position_spec`."""
    return add_position_spec(
        path,
        PositionSpec(
            sleeve=sleeve,
            symbol=symbol,
            category=category,
            instrument=instrument,
            direction=direction,
            qty=qty,
            buying_power_usd=buying_power_usd,
            risk_usd=risk_usd,
            notes=notes,
            entry_date=entry_date,
            entry_price=entry_price,
            stop_price=stop_price,
            k1_price=k1_price,
            target_price=target_price,
            exit_by_date=exit_by_date,
            model_entry_cost_usd=model_entry_cost_usd,
            model_target_r=model_target_r,
            model_entry_iv_pct=model_entry_iv_pct,
            model_entry_vrp_pts=model_entry_vrp_pts,
            model_commission_est_usd=model_commission_est_usd,
            rule_flags=tuple(rule_flags or ()),
        ),
    )


def close_position(
    path: Path,
    position_id: str,
    realized_pnl_usd: float,
    exit_date: str | None = None,
) -> Position:
    pnl_f = _require_finite(realized_pnl_usd, "realized_pnl_usd")
    with _positions_file_lock(path):
        positions = load_positions(path)
        for p in positions:
            if p.id == position_id:
                # M12 fix: refuse to overwrite an already-closed position!
                if p.status == "closed":
                    raise ValueError(
                        f"Position '{position_id}' is already closed "
                        f"(exit_date={p.exit_date}, realized_pnl=${p.realized_pnl_usd})."
                    )
                p.status = "closed"
                p.exit_date = exit_date or dt.date.today().isoformat()
                p.realized_pnl_usd = round(pnl_f, 2)
                save_positions(path, positions)
                return p
        raise KeyError(f"Position id not found: {position_id}")


def update_position(
    path: Path,
    position_id: str,
    *,
    sleeve: str | None = None,
    stop_price: float | None = None,
    k1_price: float | None = None,
    target_price: float | None = None,
    notes: str | None = None,
) -> Position:
    """Update Sleeve, Stop/K1/Target (pass 0 to clear), or Notes on an open position."""
    norm_sleeve = _normalize_sleeve(sleeve) if sleeve is not None else None
    sp_f = _require_finite(stop_price, "stop_price") if stop_price is not None else None
    k1_f = _require_finite(k1_price, "k1_price") if k1_price is not None else None
    tp_f = _require_finite(target_price, "target_price") if target_price is not None else None
    if (sp_f is not None and sp_f < 0) or (k1_f is not None and k1_f < 0) or (tp_f is not None and tp_f < 0):
        raise ValueError("Stop, K1, and Target prices must be non-negative.")
    with _positions_file_lock(path):
        positions = load_positions(path)
        for p in positions:
            if p.id == position_id:
                if p.status != "open":
                    raise ValueError(f"Position '{position_id}' is closed and cannot be edited.")
                if norm_sleeve is not None:
                    p.sleeve = norm_sleeve
                if sp_f is not None:
                    p.stop_price = round(sp_f, 2) if sp_f > 0 else None
                if k1_f is not None:
                    p.k1_price = round(k1_f, 2) if k1_f > 0 else None
                if tp_f is not None:
                    p.target_price = round(tp_f, 2) if tp_f > 0 else None
                if notes is not None:
                    p.notes = str(notes).strip()[:240]
                save_positions(path, positions)
                return p
        raise KeyError(f"Position id not found: {position_id}")


def delete_position(path: Path, position_id: str) -> Position:
    """Remove a mistyped open position without polluting closed-trade journal or tax CSV."""
    with _positions_file_lock(path):
        positions = load_positions(path)
        for idx, p in enumerate(positions):
            if p.id == position_id:
                if p.status == "closed":
                    raise ValueError(
                        f"Position '{position_id}' is already closed and cannot be voided from journal history."
                    )
                removed = positions.pop(idx)
                save_positions(path, positions)
                return removed
        raise KeyError(f"Position id not found: {position_id}")


def summarize_open_positions(
    positions: list[Position],
    tf_sleeve_usd: float,
    tf_target_bp_usd: float,
    jdb_max_open_risk_usd: float,
    jdb_max_per_category: int = 2,
) -> OpenPositionsSummaryDict:
    """Compute live risk/buying-power usage and sector saturation from currently open trades."""
    open_pos = [p for p in positions if p.status == "open"]
    closed_pos = [p for p in positions if p.status == "closed"]

    tf_open = [p for p in open_pos if p.sleeve == "timeflies"]
    jdb_open = [p for p in open_pos if p.sleeve == "jdb"]
    mr_open = [p for p in open_pos if p.sleeve == "mean_reversion"]

    tf_used_bp = sum(p.buying_power_usd for p in tf_open)
    tf_used_risk = sum(p.risk_usd for p in tf_open)
    jdb_used_bp = sum(p.buying_power_usd for p in jdb_open)
    jdb_used_risk = sum(p.risk_usd for p in jdb_open)
    mr_used_bp = sum(p.buying_power_usd for p in mr_open)
    mr_used_risk = sum(p.risk_usd for p in mr_open)

    # S7 fix: include open mean-reversion directional risk in combined open risk budget!
    combined_dir_risk = jdb_used_risk + mr_used_risk
    jdb_rem_risk = max(0.0, jdb_max_open_risk_usd - combined_dir_risk)
    tf_rem_bp = max(0.0, tf_target_bp_usd - tf_used_bp)

    jdb_cap_status: CapacityStatus
    if combined_dir_risk > jdb_max_open_risk_usd + 1e-6:
        jdb_cap_status = "OVER_CAP"
    elif combined_dir_risk >= jdb_max_open_risk_usd * 0.90 and jdb_max_open_risk_usd > 0:
        jdb_cap_status = "NEAR_OR_AT_CAP"
    else:
        jdb_cap_status = "OK"

    cat_counts: dict[str, int] = collections.Counter(p.category for p in jdb_open)
    saturated_cats = sorted(c for c, n in cat_counts.items() if jdb_max_per_category > 0 and n >= jdb_max_per_category)
    open_jdb_symbols = sorted({p.symbol for p in jdb_open})
    open_mr_symbols = sorted({p.symbol for p in mr_open})
    realized_pnl_total = sum((p.realized_pnl_usd or 0.0) for p in closed_pos)

    return {
        "open_count": len(open_pos),
        "closed_count": len(closed_pos),
        "realized_pnl_usd": round(realized_pnl_total, 2),
        "tf_open_count": len(tf_open),
        "tf_used_bp_usd": round(tf_used_bp, 2),
        "tf_remaining_bp_usd": round(tf_rem_bp, 2),
        "tf_remaining_cash_usd": round(max(0.0, tf_sleeve_usd - tf_used_bp), 2),
        "tf_used_risk_usd": round(tf_used_risk, 2),
        "jdb_open_count": len(jdb_open),
        "jdb_used_bp_usd": round(jdb_used_bp, 2),
        "jdb_used_risk_usd": round(jdb_used_risk, 2),
        "jdb_remaining_risk_usd": round(jdb_rem_risk, 2),
        "jdb_capacity_status": jdb_cap_status,
        "jdb_open_symbols": open_jdb_symbols,
        "jdb_category_counts": dict(cat_counts),
        "jdb_saturated_categories": saturated_cats,
        "mr_open_count": len(mr_open),
        "mr_used_bp_usd": round(mr_used_bp, 2),
        "mr_used_risk_usd": round(mr_used_risk, 2),
        "mr_open_symbols": open_mr_symbols,
        "open_positions": [dataclasses.asdict(p) for p in open_pos],
    }
