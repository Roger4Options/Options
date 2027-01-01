"""
Single Source of Truth for Trade Lifecycle Derivation (`positions.json` -> Signals).

Derives whether an armed signal is `OPEN`, `CYCLE_DONE` (already placed & closed for this
setup/weekly cycle), or `ACTIVE` directly from `data/positions.json` at read time rather than
relying on duplicated, drift-prone `FILLED` state persisted across SQLite and JSON stores.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping, Sequence
from typing import Literal

from options_lab.core.types import SignalRecordDict
from options_lab.portfolio.positions import Position
from options_lab.strategies.classifier import canonical_underlying_symbol

SignalLifecycle = Literal["ACTIVE", "OPEN", "CYCLE_DONE"]
_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


def closed_timeflies_matches_cycle(pos: Position, sig: Mapping[str, object]) -> bool:
    """Return True when a closed TimeFlies position already traded this signal's weekly expiry cycle."""
    if pos.status != "closed" or pos.sleeve != "timeflies":
        return False
    raw_pl = sig.get("payload")
    payload = raw_pl if isinstance(raw_pl, Mapping) else {}
    hard_exit = str(payload.get("hard_exit_date") or "")[:10]
    if hard_exit and str(pos.exit_by_date or "")[:10] == hard_exit:
        return True
    front_raw = str(payload.get("front_expiry") or "")[:10]
    if not front_raw:
        parts = str(sig.get("signal_key") or "").split(":")
        front_raw = parts[3][:10] if len(parts) >= 4 else ""
    try:
        front_exp = dt.date.fromisoformat(front_raw)
        entry_d = dt.date.fromisoformat(str(pos.entry_date or "")[:10])
    except ValueError:
        return False
    return (front_exp - dt.timedelta(days=8)) <= entry_d <= front_exp


def _signal_anchor_date(sig: Mapping[str, object]) -> dt.date | None:
    """Extract the setup/creation date of a directional signal for matching closed trades."""
    m = _ISO_DATE_RE.search(str(sig.get("signal_key") or ""))
    if m:
        try:
            return dt.date.fromisoformat(m.group(1))
        except ValueError:
            pass
    created = str(sig.get("created_at") or "")[:10]
    try:
        return dt.date.fromisoformat(created)
    except ValueError:
        return None


def derive_signal_lifecycle(
    sig: Mapping[str, object],
    positions: Sequence[Position],
) -> SignalLifecycle:
    """Derive authoritative trade lifecycle (`ACTIVE` / `OPEN` / `CYCLE_DONE`) from `positions.json`."""
    slv = str(sig.get("sleeve") or "").strip().lower()
    if slv == "timeflies":
        if any(p.status == "open" and p.sleeve == "timeflies" for p in positions):
            return "OPEN"
        if any(closed_timeflies_matches_cycle(p, sig) for p in positions):
            return "CYCLE_DONE"
        return "ACTIVE"

    sig_sym = canonical_underlying_symbol(str(sig.get("symbol") or ""))
    sig_dir = str(sig.get("direction") or "").strip().lower()
    if not sig_sym:
        return "ACTIVE"

    for p in positions:
        if p.status != "open" or p.sleeve != slv:
            continue
        if canonical_underlying_symbol(p.symbol) == sig_sym and (not sig_dir or p.direction == sig_dir):
            return "OPEN"

    anchor = _signal_anchor_date(sig)
    if anchor is not None:
        for p in positions:
            if p.status != "closed" or p.sleeve != slv:
                continue
            if canonical_underlying_symbol(p.symbol) != sig_sym:
                continue
            if sig_dir and p.direction != sig_dir:
                continue
            try:
                p_entry = dt.date.fromisoformat(str(p.entry_date or "")[:10])
            except ValueError:
                continue
            if p_entry >= anchor:
                return "CYCLE_DONE"
    return "ACTIVE"


def project_signals_with_positions(
    signals: Sequence[SignalRecordDict],
    positions: Sequence[Position],
) -> list[SignalRecordDict]:
    """Read-time projection aligning signal states with `positions.json` without mutating SQLite.

    - Closed TimeFlies cycle (`CYCLE_DONE`) -> projected `state = "FILLED"` (hidden from active queue;
      Strategy Board shows `CYCLE DONE` rather than `OPEN TRADE`).
    - Open or completed directional trade (`OPEN` / `CYCLE_DONE`) -> projected `state = "FILLED"`
      so trades synced directly from IBKR never double-prompt in Needs Attention Today.
    - Explicit SQLite `FILLED` / `DISMISSED` / `INVALIDATED` states are preserved when no
      contradictory open/closed state overrides them.
    """
    projected: list[SignalRecordDict] = []
    for sig in signals:
        out: SignalRecordDict = sig.copy()
        st = str(out.get("state") or "")
        if st not in ("DISMISSED", "INVALIDATED"):
            lc = derive_signal_lifecycle(out, positions)
            slv = str(out.get("sleeve") or "").lower()
            if slv == "timeflies":
                if lc == "CYCLE_DONE":
                    out["state"] = "FILLED"
            elif lc in ("OPEN", "CYCLE_DONE"):
                out["state"] = "FILLED"
        projected.append(out)
    return projected
