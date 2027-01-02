"""Position lifecycle service (fill, close, void, edit, manual log) extracted from SignalAppController."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from options_lab.app.discovery import validate_symbol
from options_lab.app.journal import compute_directional_exposure
from options_lab.app.watcher import reconcile_filled_signals_with_positions
from options_lab.core.profiles import extract_broker_nlv_usd, resolve_effective_capital
from options_lab.core.types import (
    ClosePositionResultDict,
    Direction,
    DismissSignalResultDict,
    MarkFilledResultDict,
    SleeveName,
)
from options_lab.portfolio.model_snapshot import (
    extract_manual_model_snapshot,
    extract_signal_model_snapshot,
)
from options_lab.portfolio.positions import (
    add_position,
    close_position,
    delete_position,
    load_positions,
    update_position,
)

if TYPE_CHECKING:
    from options_lab.app.web import SignalAppController

VALID_POSITION_INSTRUMENTS: frozenset[str] = frozenset({
    "option_spread",
    "option_combo",
    "option_4leg",
    "option_5leg",
    "cme_micro_future",
    "cme_emini_future",
    "jdb_original",
    "linear_shares",
    "linear_short",
    "etf_ucits",
})

_SLEEVE_ALIASES: dict[str, SleeveName] = {
    "timeflies": "timeflies",
    "tf": "timeflies",
    "jdb": "jdb",
    "mean_reversion": "mean_reversion",
    "mr": "mean_reversion",
    "jade_lizard": "jade_lizard",
    "jl": "jade_lizard",
    "vix_curl": "vix_curl",
    "vix": "vix_curl",
    "haa": "haa",
}


def finite_float(val: Any, name: str, min_val: float | None = None, max_val: float | None = None) -> float:
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"Invalid non-finite numeric value for '{name}'")
    if min_val is not None and f < min_val:
        raise ValueError(f"'{name}' must be >= {min_val}")
    if max_val is not None and f > max_val:
        raise ValueError(f"'{name}' must be <= {max_val}")
    return f


def _optional_positive_level(body: Mapping[str, Any], key: str, fallback: Any) -> float | None:
    raw = body.get(key) if body.get(key) is not None else fallback
    if raw is None or float(raw) <= 0:
        return None
    return finite_float(raw, key, min_val=0.0)


def _resolve_fill_bp_and_risk(
    body: Mapping[str, Any],
    payload: Mapping[str, Any],
    sleeve: str,
) -> tuple[float, float, str]:
    combo_a = finite_float(body.get("combo_a_bp_usd") or 0.0, "combo_a_bp_usd", min_val=0.0)
    combo_b = finite_float(body.get("combo_b_bp_usd") or 0.0, "combo_b_bp_usd", min_val=0.0)
    if combo_a > 0 or combo_b > 0:
        bp = round(combo_a + combo_b, 2)
        combo_note = f" | Combo A BP: ${combo_a:,.0f} + Combo B BP: ${combo_b:,.0f}"
    else:
        default_bp = (
            payload.get("recommended_bp_usd")
            or payload.get("deployed_bp_usd")
            or payload.get("default_risk_usd")
            or 500.0
        )
        bp = finite_float(body.get("buying_power_usd", default_bp), "buying_power_usd", min_val=0.0)
        combo_note = ""
    if sleeve == "timeflies" and (combo_a > 0 or combo_b > 0):
        default_risk: Any = round(bp * 0.18, 2)
    else:
        default_risk = (
            payload.get("recommended_risk_usd")
            or payload.get("risk_usd")
            or payload.get("default_risk_usd")
            or 500.0
        )
    risk = finite_float(body.get("risk_usd", default_risk), "risk_usd", min_val=0.0)
    return bp, risk, combo_note


class PortfolioService:
    """Handles live portfolio mutations (signal fills, closes, voids, edits, manual logging)."""

    def __init__(self, ctrl: SignalAppController) -> None:
        self._ctrl = ctrl

    def mark_filled(self, signal_key: str, body: Mapping[str, Any]) -> MarkFilledResultDict:
        c = self._ctrl
        with c._op_lock:
            sig = c.db.get_signal(signal_key)
            if sig is None:
                raise KeyError(f"Signal not found: {signal_key}")
            if str(sig.get("state") or "").upper() == "FILLED":
                raise ValueError(f"Signal '{signal_key}' is already marked FILLED.")
            payload = sig.get("payload", {})
            qty = int(body.get("qty", payload.get("recommended_qty", payload.get("recommended_lots", 1))))
            if qty < 1 or qty > 100_000:
                raise ValueError("qty must be between 1 and 100000")
            bp, risk, combo_note = _resolve_fill_bp_and_risk(body, payload, str(sig["sleeve"]))
            default_inst = payload.get("recommended_instrument", "option_5leg" if sig["sleeve"] == "timeflies" else "option_spread")
            inst = str(body.get("instrument", default_inst)).strip().lower()
            if inst not in VALID_POSITION_INSTRUMENTS:
                raise ValueError(f"Unsupported instrument '{inst}'. Allowed: {sorted(VALID_POSITION_INSTRUMENTS)}")
            notes = str(body.get("notes", sig.get("execution_summary", "")))
            if combo_note and "Combo A BP:" not in notes:
                notes = f"{notes}{combo_note}"
            raw_entry = body.get("entry_price") if body.get("entry_price") is not None else (sig["last_price"] or sig["trigger_price"])
            entry_px = finite_float(raw_entry, "entry_price", min_val=0.0)
            stop_px = _optional_positive_level(body, "stop_price", sig["stop_price"])
            k1_px = _optional_positive_level(body, "k1_price", sig["k1_price"])
            target_px = _optional_positive_level(body, "target_price", sig["target_price"])
            exit_by = payload.get("hard_exit_date") if sig["sleeve"] == "timeflies" else None

            raw_slv = str(sig["sleeve"]).strip().lower()
            pos_sleeve: SleeveName = _SLEEVE_ALIASES.get(raw_slv, "jdb")
            raw_dir = str(sig["direction"]).strip().lower()
            pos_dir: Direction = "short" if raw_dir == "short" else ("neutral" if raw_dir == "neutral" else "long")
            cur_positions = load_positions(c.positions_path)
            raw_cap_meta = json.loads(c.db.get_meta("capital_summary_json") or "{}")
            eff_cap = resolve_effective_capital(raw_cap_meta, extract_broker_nlv_usd(c.db.get_all_meta()))
            jdb_cap = float(eff_cap.get("jdb_sleeve_usd") or eff_cap.get("total_account_usd") or 20_000.0)
            exp_snap = compute_directional_exposure(cur_positions, jdb_capital=jdb_cap, cache_dir=c.cache_dir)
            m_snap = extract_signal_model_snapshot(
                sig,
                body,
                instrument=inst,
                qty=qty,
                bp_usd=bp,
                risk_usd=risk,
                exposure=exp_snap,
                cache_dir=c.cache_dir,
            )
            pos = add_position(
                c.positions_path,
                sleeve=pos_sleeve,
                symbol=sig["symbol"],
                category=sig["category"],
                instrument=inst,
                direction=pos_dir,
                qty=qty,
                buying_power_usd=bp,
                risk_usd=risk,
                notes=notes[:240],
                entry_price=entry_px,
                stop_price=stop_px,
                k1_price=k1_px,
                target_price=target_px,
                exit_by_date=exit_by,
                **m_snap,
            )
            c.db.set_signal_status(signal_key, "FILLED")
            c.db.add_alert(
                "INFO",
                signal_key,
                sig["symbol"],
                "FILLED",
                f"FILLED: {sig['symbol']} logged as {pos.id}",
                f"Recorded {qty}x {inst} (BP=${bp:,.0f}, Risk=${risk:,.0f}) in {c.positions_path.name}",
            )
            return {"position_id": pos.id, "signal_key": signal_key, "status": "FILLED"}

    def dismiss_signal(self, signal_key: str) -> DismissSignalResultDict:
        with self._ctrl._op_lock:
            ok = self._ctrl.db.set_signal_status(signal_key, "DISMISSED")
            if not ok:
                raise KeyError(f"Signal not found: {signal_key}")
            return {"signal_key": signal_key, "status": "DISMISSED"}

    def close_open_position(self, pos_id: str, realized_pnl: float) -> ClosePositionResultDict:
        pnl_val = finite_float(realized_pnl, "realized_pnl")
        c = self._ctrl
        with c._op_lock:
            closed = close_position(c.positions_path, pos_id, realized_pnl_usd=pnl_val)
            reconcile_filled_signals_with_positions(c.db, c.active_profile, load_positions(c.positions_path))
            c.db.add_alert(
                "INFO",
                pos_id,
                closed.symbol,
                "CLOSED",
                f"CLOSED: {closed.symbol} ({pos_id}) PnL ${pnl_val:+,.2f}",
                f"Closed on {closed.exit_date} with realized net PnL ${pnl_val:+,.2f}.",
            )
            return {"position_id": pos_id, "realized_pnl_usd": closed.realized_pnl_usd}

    def delete_open_position(self, pos_id: str) -> dict[str, str]:
        """Void a mistyped open position so it does not pollute closed journal or tax CSV."""
        c = self._ctrl
        with c._op_lock:
            removed = delete_position(c.positions_path, pos_id)
            reconcile_filled_signals_with_positions(
                c.db,
                c.active_profile,
                load_positions(c.positions_path),
                voided_symbol=removed.symbol,
                voided_sleeve=removed.sleeve,
            )
            c.db.add_alert(
                "INFO",
                pos_id,
                removed.symbol,
                "VOIDED",
                f"VOIDED: {removed.symbol} ({pos_id}) removed",
                "Open position was voided/deleted without recording realized PnL.",
            )
            return {"position_id": pos_id, "symbol": removed.symbol, "status": "deleted"}

    def edit_open_position(self, body: Mapping[str, Any]) -> dict[str, object]:
        """Edit Sleeve, Stop/K1/Target, or Notes on an open position (preserved across IBKR Flex syncs)."""
        pos_id = str(body.get("id") or "").strip()
        if not pos_id:
            raise ValueError("Missing position 'id'.")
        sleeve = str(body["sleeve"]).strip().lower() if body.get("sleeve") is not None else None

        def _opt_px(key: str) -> float | None:
            if key not in body:
                return None
            raw = body.get(key)
            if raw is None or str(raw).strip() == "":
                return 0.0
            return finite_float(raw, key, min_val=0.0)

        notes = str(body["notes"]) if "notes" in body and body.get("notes") is not None else None
        with self._ctrl._op_lock:
            pos = update_position(
                self._ctrl.positions_path,
                pos_id,
                sleeve=sleeve,
                stop_price=_opt_px("stop_price"),
                k1_price=_opt_px("k1_price"),
                target_price=_opt_px("target_price"),
                notes=notes,
            )
            return {
                "position_id": pos.id,
                "sleeve": pos.sleeve,
                "stop_price": pos.stop_price,
                "k1_price": pos.k1_price,
                "target_price": pos.target_price,
                "notes": pos.notes,
            }

    def log_manual_position(self, body: Mapping[str, Any]) -> MarkFilledResultDict:
        """Log a filled position directly from Jade Lizard, VIX Curl, or HAA drawers into Portfolio."""
        c = self._ctrl
        with c._op_lock:
            sym = validate_symbol(str(body.get("symbol", "")))
            raw_slv = str(body.get("sleeve", "jade_lizard")).strip().lower()
            if raw_slv not in _SLEEVE_ALIASES:
                raise ValueError(f"Unsupported sleeve '{raw_slv}'. Allowed: {sorted(set(_SLEEVE_ALIASES.values()))}")
            pos_sleeve: SleeveName = _SLEEVE_ALIASES[raw_slv]
            inst = str(body.get("instrument", "option_4leg")).strip().lower()
            if inst not in VALID_POSITION_INSTRUMENTS:
                raise ValueError(f"Unsupported instrument '{inst}'. Allowed: {sorted(VALID_POSITION_INSTRUMENTS)}")
            raw_dir = str(body.get("direction", "neutral")).strip().lower()
            pos_dir: Direction = "short" if raw_dir == "short" else ("long" if raw_dir == "long" else "neutral")
            qty = int(body.get("qty", 1))
            if qty < 1 or qty > 100_000:
                raise ValueError("qty must be between 1 and 100000")
            bp = finite_float(body.get("buying_power_usd", 0.0), "buying_power_usd", min_val=0.0)
            risk = finite_float(body.get("risk_usd", 0.0), "risk_usd", min_val=0.0)
            raw_entry = body.get("entry_price")
            entry_px = finite_float(raw_entry, "entry_price", min_val=0.0) if (raw_entry is not None and raw_entry != "") else None
            stop_px = _optional_positive_level(body, "stop_price", None)
            exit_by = str(body.get("exit_by_date") or "").strip()[:10] or None
            category = str(body.get("category", "Strategy_Board")).strip()[:48] or "Strategy_Board"
            notes = str(body.get("notes", "")).strip()[:240]
            m_snap = extract_manual_model_snapshot(
                body, sleeve=pos_sleeve, instrument=inst, qty=qty, bp_usd=bp, risk_usd=risk
            )
            pos = add_position(
                c.positions_path,
                sleeve=pos_sleeve,
                symbol=sym,
                category=category,
                instrument=inst,
                direction=pos_dir,
                qty=qty,
                buying_power_usd=bp,
                risk_usd=risk,
                notes=notes,
                entry_price=entry_px,
                stop_price=stop_px,
                exit_by_date=exit_by,
                **m_snap,
            )
            c.db.add_alert(
                "INFO",
                f"POS:{pos.id}",
                sym,
                "FILLED",
                f"FILLED: {sym} ({category}) logged as {pos.id}",
                f"Recorded {qty}x {inst} (BP=${bp:,.0f}, Risk=${risk:,.0f}) in {c.positions_path.name}",
            )
            return {"position_id": pos.id, "signal_key": f"MANUAL:{pos.id}", "status": "FILLED"}
