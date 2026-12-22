"""Live open-position ledger & portfolio risk capacity tracker (data/positions.json)."""

from __future__ import annotations

import collections
import dataclasses
import datetime as dt
import json
from pathlib import Path
from typing import Any, Literal, Optional

from options_lab.core.storage import atomic_write_json, file_lock as _positions_file_lock


@dataclasses.dataclass
class Position:
    id: str
    sleeve: Literal["timeflies", "jdb", "mean_reversion"]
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
    entry_price: Optional[float] = None
    stop_price: Optional[float] = None
    k1_price: Optional[float] = None
    target_price: Optional[float] = None
    exit_by_date: Optional[str] = None
    exit_date: Optional[str] = None
    realized_pnl_usd: Optional[float] = None


def load_positions(path: Optional[Path]) -> list[Position]:
    """Load positions from JSON; returns an empty list if file does not exist yet."""
    if path is None or not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("positions", raw) if isinstance(raw, dict) else raw
    out: list[Position] = []
    for row in items:
        out.append(
            Position(
                id=str(row["id"]),
                sleeve=row["sleeve"],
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
            )
        )
    return out


def save_positions(path: Path, positions: list[Position]) -> None:
    payload = {
        "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "positions": [dataclasses.asdict(p) for p in positions],
    }
    atomic_write_json(path, payload, prefix=".positions_")


def add_position(
    path: Path,
    sleeve: Literal["timeflies", "jdb", "mean_reversion"],
    symbol: str,
    category: str,
    instrument: str,
    direction: Literal["long", "short", "neutral"],
    qty: int,
    buying_power_usd: float,
    risk_usd: float,
    notes: str = "",
    entry_date: Optional[str] = None,
    entry_price: Optional[float] = None,
    stop_price: Optional[float] = None,
    k1_price: Optional[float] = None,
    target_price: Optional[float] = None,
    exit_by_date: Optional[str] = None,
) -> Position:
    if sleeve not in ("timeflies", "jdb", "mean_reversion", "mr"):
        raise ValueError(f"Invalid sleeve '{sleeve}'.")
    if direction not in ("long", "short", "neutral"):
        raise ValueError(f"Invalid direction '{direction}'.")
    sym_clean = str(symbol or "").strip().upper()
    if not sym_clean:
        raise ValueError("Position symbol cannot be empty.")
    if int(qty) <= 0:
        raise ValueError(f"Position qty must be > 0, got {qty}.")
    if float(buying_power_usd) < 0 or float(risk_usd) < 0:
        raise ValueError("Position buying_power_usd and risk_usd must be non-negative.")
    with _positions_file_lock(path):
        positions = load_positions(path)
        edate = entry_date or dt.date.today().isoformat()
        prefix = "TF" if sleeve == "timeflies" else ("MR" if sleeve == "mean_reversion" else "JDB")
        sym_u = symbol.upper()
        existing_ids = {p.id for p in positions}
        base_id = f"{prefix}-{edate}-{sym_u}"
        pid = base_id
        suffix = 2
        while pid in existing_ids:
            pid = f"{base_id}-{suffix}"
            suffix += 1
        pos = Position(
            id=pid,
            sleeve=sleeve,
            status="open",
            symbol=sym_u,
            category=category,
            instrument=instrument,
            direction=direction,
            qty=qty,
            entry_date=edate,
            buying_power_usd=round(buying_power_usd, 2),
            risk_usd=round(risk_usd, 2),
            notes=notes,
            entry_price=round(entry_price, 2) if entry_price is not None else None,
            stop_price=round(stop_price, 2) if stop_price is not None else None,
            k1_price=round(k1_price, 2) if k1_price is not None else None,
            target_price=round(target_price, 2) if target_price is not None else None,
            exit_by_date=exit_by_date,
        )
        positions.append(pos)
        save_positions(path, positions)
        return pos


def close_position(
    path: Path,
    position_id: str,
    realized_pnl_usd: float,
    exit_date: Optional[str] = None,
) -> Position:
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
                p.realized_pnl_usd = round(realized_pnl_usd, 2)
                save_positions(path, positions)
                return p
        raise KeyError(f"Position id not found: {position_id}")


def summarize_open_positions(
    positions: list[Position],
    tf_sleeve_usd: float,
    tf_target_bp_usd: float,
    jdb_max_open_risk_usd: float,
    jdb_max_per_category: int = 2,
) -> dict[str, Any]:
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
