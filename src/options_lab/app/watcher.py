"""
Fast Clock Intraday Watcher & Dashboard Snapshot Builder:
Evaluates armed setups and open positions against live 5-minute quotes, enforces
JDB's >= 5.0x live R/R gate and risk/sector/open-position caps, dispatches
deduplicated alerts, and builds the complete Web UI state snapshot.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from options_lab.app.db import SignalDB
from options_lab.app.events import (
    evaluate_signal_event_risk,
    get_cached_earnings_status,
    get_upcoming_macro_events,
)
from options_lab.app.journal import (
    _estimate_open_unrealized,
    _evaluate_quick_tp_50,
    check_candidate_correlation_cap,
    compute_directional_exposure,
    compute_portfolio_analytics,
    compute_signal_max_return,
    compute_signal_simulated_pnl,
)
from options_lab.app.market_feed import (
    LiveQuote,
    count_us_trading_days,
    fetch_live_quotes,
    is_timeflies_entry_window,
    to_ny_time,
)
from options_lab.app.notifier import AlertNotifier
from options_lab.app.strategy_board import hydrate_board_with_live_signals
from options_lab.app.sync import _resolve_directional_risk_budget
from options_lab.core.data import get_stale_fallbacks
from options_lab.core.instruments import CME_FUTURES_SPECS
from options_lab.core.profiles import extract_broker_nlv_usd, list_profiles, resolve_effective_capital
from options_lab.core.types import AlertEventDict, DashboardSnapshotDict, FastTickResultDict, SignalRecordDict
from options_lab.portfolio.calibration import compute_model_calibration, compute_portfolio_stress
from options_lab.portfolio.lifecycle import (
    closed_timeflies_matches_cycle,
    project_signals_with_positions,
)
from options_lab.portfolio.positions import Position, load_positions, summarize_open_positions

logger = logging.getLogger(__name__)
_EmitFn = Callable[[str, str, str, str, str, str], bool]
_LIVE_QUOTE_FIELDS = frozenset({"symbol", "price", "day_high", "day_low", "prev_close", "change_pct", "market_state", "as_of"})


def _safe_json_dict(raw: str | None, label: str = "meta") -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError) as exc:
        logger.warning("Ignoring corrupt JSON in %s: %s", label, exc)
        return {}


def _live_rr(direction: str, px: float, stop: float, target: float) -> float:
    if px <= 0 or stop <= 0 or target <= 0:
        return 0.0
    if direction == "long":
        return (target - px) / (px - stop) if px > stop and target > px else 0.0
    return (px - target) / (stop - px) if stop > px and px > target else 0.0


def collect_watch_symbols(db: SignalDB, profile_name: str, positions_path: Path) -> list[str]:
    """Collect the compact set of symbols needed for Fast Clock intraday polling."""
    syms: set[str] = {"QQQ", "^VIX"}
    for s in db.list_signals(profile_name):
        if s["state"] not in ("FILLED", "DISMISSED", "INVALIDATED"):
            syms.add(s["symbol"])
            vsym = s.get("payload", {}).get("vol_symbol")
            if vsym:
                syms.add(str(vsym))
    for p in load_positions(positions_path):
        if p.status == "open":
            syms.add(p.symbol)
    return sorted(syms)


def _evaluate_timeflies_signal(
    payload: dict[str, Any],
    live_quotes: dict[str, LiveQuote],
    now_t: dt.datetime,
    tf_open_cnt: int,
) -> tuple[str, float]:
    vol_sym = str(payload.get("vol_symbol", "^VIX")).upper()
    max_iv = float(payload.get("max_iv_cap_pct", 25.0))
    vq = live_quotes.get(vol_sym)
    live_iv = vq.price if vq else float(payload.get("atm_iv_pct", 20.0))
    rvol_20d = payload.get("rvol_20d_pct")
    live_vrp = (live_iv - float(rvol_20d)) if rvol_20d is not None else float(payload.get("vrp_pts", 0.0))
    if live_iv > max_iv:
        state = "BLOCKED_IV_CAP"
    elif live_vrp < 0.0:
        state = "BLOCKED_NEG_VRP"
    elif is_timeflies_entry_window(now_t):
        state = "BLOCKED_OPEN" if tf_open_cnt >= 1 else "ENTRY_SIGNAL"
    else:
        state = "ARMED"
    return state, round(live_vrp, 2)


def _evaluate_mr_signal(
    sym: str,
    payload: dict[str, Any],
    lo: float,
    stop: float,
    mr_open_syms: set[str],
    rem_jdb_risk: float,
    pending_jdb_risk: float,
) -> tuple[str, float]:
    mr_status = str(payload.get("mr_status", ""))
    if not payload.get("above_trend", True) or mr_status == "STAND_DOWN_BEAR":
        return "INVALIDATED", pending_jdb_risk
    if stop > 0 and lo <= stop:
        return "INVALIDATED", pending_jdb_risk
    if mr_status in ("ENTER_LONG", "ENTER_LONG_USE_SPREAD"):
        req_mr = float(payload.get("recommended_risk_usd", payload.get("risk_usd", 0.0)))
        rec_mr_qty = payload.get("recommended_qty")
        if sym.upper() in mr_open_syms:
            return "BLOCKED_HELD", pending_jdb_risk
        if rec_mr_qty is not None and int(rec_mr_qty) <= 0:
            return "BLOCKED_RISK", pending_jdb_risk
        if req_mr > 0 and (rem_jdb_risk - pending_jdb_risk) < req_mr - 1e-6:
            return "BLOCKED_RISK", pending_jdb_risk
        return "ENTRY_SIGNAL", pending_jdb_risk + max(0.0, req_mr)
    if mr_status == "APPROACHING":
        return "APPROACHING", pending_jdb_risk
    return "ARMED", pending_jdb_risk


@dataclasses.dataclass(frozen=True)
class _SignalTickQuote:
    px: float
    hi: float
    lo: float
    trig: float
    stop: float
    target: float
    dist_pct: float


@dataclasses.dataclass(frozen=True)
class _JdbTickContext:
    approach_threshold_pct: float
    open_jdb_syms: frozenset[str]
    sat_cats: frozenset[str]
    rem_jdb_risk: float
    acct_1r_usd: float = 0.0


ENTRY_HYSTERESIS_EXIT_PCT = 1.0


def _is_jdb_stop_invalidated(direction: str, hi: float, lo: float, stop: float) -> bool:
    if stop <= 0:
        return False
    return (direction == "short" and hi >= stop) or (direction == "long" and lo <= stop)


def _should_hold_entry_hysteresis(
    prev_state: str,
    tier: str,
    direction: str,
    tq: _SignalTickQuote,
    cur_rr: float,
    min_rr: float,
) -> bool:
    """Schmitt-trigger deadband: hold ENTRY_SIGNAL across <=1% pullback noise while stop & R/R remain valid."""
    if prev_state != "ENTRY_SIGNAL" or cur_rr < min_rr:
        return False
    if tq.stop > 0 and ((direction == "short" and tq.px >= tq.stop) or (direction == "long" and tq.px <= tq.stop)):
        return False
    max_drift = (3.0 + ENTRY_HYSTERESIS_EXIT_PCT) if tier == "TIER1" else ENTRY_HYSTERESIS_EXIT_PCT
    return abs(tq.dist_pct) <= max_drift


def _classify_jdb_tier_state(
    s: SignalRecordDict,
    status_tag: str,
    tq: _SignalTickQuote,
    cur_rr: float,
    min_rr: float,
    approach_thr: float,
) -> str:
    direction = s["direction"]
    tier = s["tier"]
    appr_rr = max(3.5, min_rr * 0.75)

    if tier == "TIER2" and s["setup_type"] == "C2_FIB50_SHORT":
        if tq.hi >= tq.trig and tq.px < tq.stop and cur_rr >= min_rr:
            return "ENTRY_SIGNAL"
        raw_state = "APPROACHING" if (0.0 <= tq.dist_pct <= approach_thr and cur_rr >= appr_rr) else "ARMED"
    elif tier == "TIER1":
        fav = (direction == "short" and tq.trig <= tq.px < tq.stop) or (direction == "long" and tq.stop < tq.px <= tq.trig)
        if (fav or abs(tq.dist_pct) <= 3.0) and cur_rr >= min_rr:
            return "ENTRY_SIGNAL"
        raw_state = "APPROACHING" if (abs(tq.dist_pct) <= 5.0 and cur_rr >= appr_rr) else "ARMED"
    elif status_tag == "NEAR_LOWER_BB_LONG":
        if tq.lo <= tq.trig <= tq.px and cur_rr >= min_rr:
            return "ENTRY_SIGNAL"
        raw_state = "APPROACHING" if abs(tq.dist_pct) <= approach_thr else "ARMED"
    elif status_tag == "NEAR_FLAT_UPPER_BB_SHORT":
        if tq.hi >= tq.trig > tq.px and cur_rr >= min_rr:
            return "ENTRY_SIGNAL"
        raw_state = "APPROACHING" if abs(tq.dist_pct) <= approach_thr else "ARMED"
    elif status_tag == "APPROACHING_C1_LONG":
        if tq.px >= tq.trig and cur_rr >= min_rr:
            return "ENTRY_SIGNAL"
        raw_state = "APPROACHING" if (0.0 <= tq.dist_pct <= approach_thr and cur_rr >= appr_rr) else "ARMED"
    elif direction == "short" and tq.hi >= tq.trig and tq.px < tq.stop and cur_rr >= min_rr:
        return "ENTRY_SIGNAL"
    else:
        raw_state = "APPROACHING" if abs(tq.dist_pct) <= approach_thr else "ARMED"

    if _should_hold_entry_hysteresis(str(s.get("state", "")), tier, direction, tq, cur_rr, min_rr):
        return "ENTRY_SIGNAL"
    return raw_state


def _apply_jdb_risk_guards(
    s: SignalRecordDict,
    payload: dict[str, Any],
    tq: _SignalTickQuote,
    new_state: str,
    ctx: _JdbTickContext,
    pending_jdb_risk: float,
) -> tuple[str, float]:
    if s["symbol"] in ctx.open_jdb_syms and new_state != "INVALIDATED":
        return "BLOCKED_HELD", pending_jdb_risk
    if new_state != "ENTRY_SIGNAL":
        return new_state, pending_jdb_risk
    req_risk = float(payload.get("recommended_risk_usd", payload.get("default_risk_usd", 0.0)))
    rec_qty = payload.get("recommended_qty")
    if rec_qty is not None and int(rec_qty) <= 0:
        return "BLOCKED_RISK", pending_jdb_risk
    inst = str(payload.get("recommended_instrument") or "").lower()
    sym_u = str(s["symbol"]).upper()
    if inst in ("cme_micro_future", "cme_emini_future") and sym_u in CME_FUTURES_SPECS and tq.px > 0 and tq.stop > 0:
        spec = CME_FUTURES_SPECS[sym_u]
        pt_val = float(spec["micro_pt_val"]) * (float(spec["ratio"]) if inst == "cme_emini_future" else 1.0)
        live_1x_risk = abs(tq.px - tq.stop) * float(spec["price_mult"]) * pt_val
        acct_1r = ctx.acct_1r_usd if ctx.acct_1r_usd > 0 else float(payload.get("default_risk_usd") or 0.0)
        if acct_1r > 0 and live_1x_risk > acct_1r * 1.05:
            return "BLOCKED_RISK", pending_jdb_risk
        req_risk = max(req_risk, live_1x_risk * max(1, int(rec_qty or 1)))
    if s["category"] in ctx.sat_cats:
        return "BLOCKED_SECTOR", pending_jdb_risk
    if req_risk > 0 and (ctx.rem_jdb_risk - pending_jdb_risk) < req_risk - 1e-6:
        return "BLOCKED_RISK", pending_jdb_risk
    return new_state, (pending_jdb_risk + req_risk if req_risk > 0 else pending_jdb_risk)


def _evaluate_jdb_signal(
    s: SignalRecordDict,
    payload: dict[str, Any],
    tq: _SignalTickQuote,
    ctx: _JdbTickContext,
    pending_jdb_risk: float,
) -> tuple[str, float]:
    if _is_jdb_stop_invalidated(s["direction"], tq.hi, tq.lo, tq.stop):
        new_state = "INVALIDATED"
    else:
        min_rr = float(payload.get("min_rr", 5.0))
        cur_rr = _live_rr(s["direction"], tq.px, tq.stop, tq.target)
        new_state = _classify_jdb_tier_state(
            s, str(payload.get("status", "")), tq, cur_rr, min_rr, ctx.approach_threshold_pct
        )
    return _apply_jdb_risk_guards(s, payload, tq, new_state, ctx, pending_jdb_risk)


def _dispatch_signal_transition_alert(
    db: SignalDB,
    s: SignalRecordDict,
    new_state: str,
    notified: str,
    tq: _SignalTickQuote,
    payload: dict[str, Any],
    emit_fn: _EmitFn,
) -> str:
    sym = s["symbol"]
    px, hi, lo, trig, stop, target, dist_pct = tq.px, tq.hi, tq.lo, tq.trig, tq.stop, tq.target, tq.dist_pct
    if new_state == "ENTRY_SIGNAL" and notified != "ENTRY_SIGNAL":
        close_caveat = " [Confirm at W/M candle close]" if payload.get("requires_candle_close") else ""
        earn_caveat = ""
        if s["sleeve"] == "jdb":
            est = get_cached_earnings_status(db, sym, allow_network=False)
            if est.get("status") == "unknown":
                earn_caveat = " | ⚠ EARNINGS UNVERIFIED (check manually before entry)"
            elif est.get("status") == "known_event" and est.get("date"):
                earn_caveat = f" | Earnings: {est['date']}"
        setup_lbl = str(s["setup_type"])
        dir_u = str(s["direction"]).upper()
        title_setup = setup_lbl if setup_lbl.upper().endswith(dir_u) else f"{setup_lbl} {dir_u}"
        if emit_fn(
            "ACTION",
            s["signal_key"],
            sym,
            "ENTRY_SIGNAL",
            f"ENTRY SIGNAL: {sym} ({title_setup}){close_caveat}",
            f"Live {px:.2f} (Trigger {trig:.2f}, SL {stop:.2f}, Target {target:.2f}) | {s['execution_summary']}{earn_caveat}",
        ):
            return "ENTRY_SIGNAL"
    elif new_state == "APPROACHING" and notified not in ("APPROACHING", "ENTRY_SIGNAL"):
        if emit_fn(
            "WARN",
            s["signal_key"],
            sym,
            "APPROACHING",
            f"APPROACHING: {sym} within {abs(dist_pct):.2f}% of trigger {trig:.2f}",
            f"Live {px:.2f} -> Trigger {trig:.2f} ({s['setup_type']}) | Prep ticket: {s['execution_summary']}",
        ):
            return "APPROACHING"
    elif new_state == "INVALIDATED" and notified != "INVALIDATED":
        if emit_fn(
            "INFO",
            s["signal_key"],
            sym,
            "INVALIDATED",
            f"INVALIDATED: {sym} ({s['setup_type']})",
            f"Live {px:.2f} (H:{hi:.2f}/L:{lo:.2f}) breached invalidation/cap ({stop:.2f}). Stand down.",
        ):
            return "INVALIDATED"
    return notified


def _emit_pos_alert_once(
    db: SignalDB,
    pos: Any,
    event: str,
    title: str,
    body: str,
    today_iso: str,
    emit_fn: _EmitFn,
) -> None:
    mkey = f"pos_alert:{pos.id}:{event}"
    if not db.get_meta(mkey) and emit_fn("ACTION", pos.id, pos.symbol, event, title, body):
        db.set_meta(mkey, today_iso)


def _check_mr_open_position(
    db: SignalDB,
    pos: Any,
    q: LiveQuote,
    today_et: dt.date,
    today_iso: str,
    emit_fn: _EmitFn,
) -> None:
    if pos.stop_price is not None and q.day_low <= pos.stop_price:
        _emit_pos_alert_once(
            db, pos, "EXIT_SL", f"MR STOP-LOSS HIT: {pos.symbol} ({pos.id})",
            f"Live {q.price:.2f} breached -3×ATR hard stop {pos.stop_price:.2f}. Exit CME Micro immediately.",
            today_iso, emit_fn,
        )
    if pos.target_price is not None and pos.target_price > 0 and q.day_high >= pos.target_price:
        _emit_pos_alert_once(
            db, pos, "TARGET_HIT", f"MR MEAN-REVERSION EXIT REACHED: {pos.symbol} ({pos.id})",
            f"Live {q.price:.2f} reached Prev High / SMA5 exit ({pos.target_price:.2f}) — close at market close.",
            today_iso, emit_fn,
        )
    try:
        tdays = count_us_trading_days(dt.date.fromisoformat(pos.entry_date[:10]), today_et)
    except ValueError:
        tdays = 0
    if tdays >= 7:
        _emit_pos_alert_once(
            db, pos, "EXIT_TIME", f"MR 7-DAY TIME EXIT: {pos.symbol} ({pos.id})",
            f"Held {tdays} NYSE trading days (>= 7d max hold) — close position at today's close.",
            today_iso, emit_fn,
        )


def _check_jdb_open_position(
    db: SignalDB,
    pos: Any,
    q: LiveQuote,
    today_et: dt.date,
    today_iso: str,
    emit_fn: _EmitFn,
) -> None:
    is_long = pos.direction == "long"
    if pos.stop_price is not None and ((is_long and q.day_low <= pos.stop_price) or (not is_long and q.day_high >= pos.stop_price)):
        inst_l = str(getattr(pos, "instrument", "") or "").lower()
        sl_msg = (
            f"Live {q.price:.2f} breached stop {pos.stop_price:.2f}. "
            "EU Debit Spread: max loss is capped at debit paid — confirm on weekly close before selling an intra-week wick."
            if inst_l == "option_spread"
            else f"Live {q.price:.2f} breached hard stop {pos.stop_price:.2f}. Confirm exit immediately."
        )
        _emit_pos_alert_once(
            db, pos, "EXIT_SL", f"STOP-LOSS HIT: {pos.symbol} ({pos.id})",
            sl_msg,
            today_iso, emit_fn,
        )
    if pos.k1_price is not None and pos.k1_price > 0 and ((is_long and q.day_high >= pos.k1_price) or (not is_long and q.day_low <= pos.k1_price)):
        _emit_pos_alert_once(
            db, pos, "HANDOFF_K1", f"K1 CAKE HAND-OFF REACHED: {pos.symbol} ({pos.id})",
            f"Live {q.price:.2f} reached K1 ({pos.k1_price:.2f}) — take Cake profit and let Cherry options run!",
            today_iso, emit_fn,
        )
    if pos.target_price is not None and pos.target_price > 0 and ((is_long and q.day_high >= pos.target_price) or (not is_long and q.day_low <= pos.target_price)):
        _emit_pos_alert_once(
            db, pos, "TARGET_HIT", f"PRIMARY TARGET HIT: {pos.symbol} ({pos.id})",
            f"Live {q.price:.2f} reached target {pos.target_price:.2f} — harvest profits (keep K3 runner if applicable).",
            today_iso, emit_fn,
        )
    mk_live = _estimate_open_unrealized(pos, q, today=today_et)
    qtp = _evaluate_quick_tp_50(pos, mk_live.get("unrealized_pnl_usd"), mk_live.get("unrealized_bp_pct"), today=today_et)
    if qtp.get("triggered"):
        est_tag = " [Est. @ 30% IV — verify live broker quote]" if mk_live.get("is_estimate") else ""
        _emit_pos_alert_once(
            db, pos, "QUICK_TP_50", f"SUGGEST CLOSE — QUICK 50% TP: {pos.symbol} ({pos.id})",
            f"{qtp['note']}{est_tag}", today_iso, emit_fn,
        )


def reconcile_filled_signals_with_positions(
    db: SignalDB,
    profile_name: str,
    positions: Sequence[Position],
    *,
    voided_symbol: str | None = None,
    voided_sleeve: str | None = None,
) -> int:
    """Sync explicit void resets and closed TimeFlies cycles against `positions.json`."""
    tf_open = any(p.status == "open" and p.sleeve == "timeflies" for p in positions)
    v_sym = (voided_symbol or "").strip().upper()
    v_slv = (voided_sleeve or "").strip().lower()
    changed = 0
    for s in db.list_signals(profile_name):
        st = str(s.get("state") or "")
        slv = str(s.get("sleeve") or "").lower()
        sym = str(s.get("symbol") or "").upper()
        if st == "FILLED":
            if v_sym and sym == v_sym and (not v_slv or slv == v_slv):
                db.set_signal_status(s["signal_key"], "ARMED")
                changed += 1
        elif slv == "timeflies" and not tf_open and st not in ("DISMISSED",):
            if any(closed_timeflies_matches_cycle(p, s) for p in positions):
                db.set_signal_status(s["signal_key"], "FILLED")
                changed += 1
    return changed


def _evaluate_open_positions(
    db: SignalDB,
    positions: list[Any],
    live_quotes: dict[str, LiveQuote],
    now_t: dt.datetime,
    emit_fn: _EmitFn,
) -> None:
    """Monitor open positions across TimeFlies, Mean-Reversion, and JDB sleeves for exits (US Eastern date)."""
    today_et = to_ny_time(now_t).date()
    today_iso = today_et.isoformat()
    for pos in positions:
        if pos.status != "open":
            continue
        if pos.sleeve == "timeflies" and pos.exit_by_date and today_iso >= pos.exit_by_date:
            _emit_pos_alert_once(
                db, pos, "EXIT_2DTE", f"TIMEFLIES 2-DTE HARD EXIT: {pos.symbol} ({pos.id})",
                f"Exit date {pos.exit_by_date} reached — close all 5 legs before U.S. close to avoid gamma risk.",
                today_iso, emit_fn,
            )
        q = live_quotes.get(pos.symbol)
        if q is None:
            continue
        if pos.sleeve == "mean_reversion":
            _check_mr_open_position(db, pos, q, today_et, today_iso, emit_fn)
        elif pos.sleeve == "jdb":
            _check_jdb_open_position(db, pos, q, today_et, today_iso, emit_fn)


def evaluate_fast_tick(
    db: SignalDB,
    profile_name: str,
    live_quotes: dict[str, LiveQuote],
    positions_path: Path,
    notifier: AlertNotifier | None = None,
    now_utc: dt.datetime | None = None,
    approach_threshold_pct: float = 1.5,
    market_closed_tag: bool = False,
) -> FastTickResultDict:
    """
    Fast Clock: evaluate every active armed setup & open position against live intraday quotes.
    Enforces:
      - JDB live >= 5.0x R/R gate on Tier 1 entries
      - Open-position, sector-cap, and remaining-risk blocking BEFORE emitting ENTRY_SIGNAL
      - Deduplicated state-transition alerts + open-position SL/K1/Target/2-DTE exit monitoring
    """
    now_t = now_utc or dt.datetime.now(dt.UTC)
    alerts_emitted: list[AlertEventDict] = []
    updated = 0

    meta = db.get_all_meta()
    raw_cap = _safe_json_dict(meta.get("capital_summary_json"), "capital_summary_json")
    cap = resolve_effective_capital(raw_cap, extract_broker_nlv_usd(meta))
    positions = load_positions(positions_path)
    eff_dir_max_risk = _resolve_directional_risk_budget(cap)
    live_1r_usd = float(cap.get("jdb_1r_usd") or 0.0)
    pos_summary = summarize_open_positions(
        positions,
        tf_sleeve_usd=float(cap.get("timeflies_sleeve_usd", 3_000.0)),
        tf_target_bp_usd=float(cap.get("timeflies_target_bp_usd", 1_000.0)),
        jdb_max_open_risk_usd=eff_dir_max_risk,
        jdb_max_per_category=2,
    )
    open_jdb_syms = set(pos_summary["jdb_open_symbols"])
    sat_cats = set(pos_summary["jdb_saturated_categories"])
    rem_jdb_risk = float(pos_summary["jdb_remaining_risk_usd"])
    pending_jdb_risk = 0.0
    tf_open_cnt = int(pos_summary["tf_open_count"])
    mr_open_syms = {p.symbol.upper() for p in positions if p.status == "open" and p.sleeve == "mean_reversion"}

    closed_suffix = " (Market Closed — Last Session)" if market_closed_tag else ""

    def _emit(severity: str, sig_key: str, sym: str, ev_type: str, title: str, msg: str) -> bool:
        log_key = f"alert_logged:{sig_key}:{ev_type}"
        if not db.get_meta(log_key):
            ev = db.add_alert(severity, sig_key, sym, ev_type, title + closed_suffix, msg)
            db.set_meta(log_key, now_t.isoformat(timespec="seconds"))
            alerts_emitted.append(ev)
        if market_closed_tag:
            return False
        if notifier is not None:
            deliveries = notifier.send(title, msg, severity=severity)
            ext_channels = {k: v for k, v in deliveries.items() if k in ("telegram", "discord")}
            if ext_channels and not any(ext_channels.values()):
                return False
        return True

    with db.transaction():
        reconcile_filled_signals_with_positions(db, profile_name, positions)
        for s in db.list_signals(profile_name):
            st = s["state"]
            notified = str(s["notified_state"])
            if st in ("FILLED", "DISMISSED") or (st == "INVALIDATED" and notified == "INVALIDATED"):
                continue
            sym = s["symbol"]
            q = live_quotes.get(sym)
            if q is None:
                continue

            trig = float(s["trigger_price"])
            stop = float(s["stop_price"])
            target = float(s["target_price"])
            px, hi, lo = q.price, q.day_high, q.day_low
            payload = s.get("payload", {})
            dist_pct = round(((trig / px) - 1.0) * 100.0, 2) if (px > 0 and trig > 0) else 0.0

            tq = _SignalTickQuote(px=px, hi=hi, lo=lo, trig=trig, stop=stop, target=target, dist_pct=dist_pct)
            jdb_ctx = _JdbTickContext(
                approach_threshold_pct=approach_threshold_pct,
                open_jdb_syms=frozenset(open_jdb_syms),
                sat_cats=frozenset(sat_cats),
                rem_jdb_risk=rem_jdb_risk,
                acct_1r_usd=live_1r_usd,
            )
            if st == "INVALIDATED":
                new_state = "INVALIDATED"
            elif s["sleeve"] == "timeflies":
                new_state, dist_pct = _evaluate_timeflies_signal(payload, live_quotes, now_t, tf_open_cnt)
                tq = dataclasses.replace(tq, dist_pct=dist_pct)
            elif s["sleeve"] == "mean_reversion":
                new_state, pending_jdb_risk = _evaluate_mr_signal(
                    sym, payload, lo, stop, mr_open_syms, rem_jdb_risk, pending_jdb_risk
                )
            else:
                new_state, pending_jdb_risk = _evaluate_jdb_signal(s, payload, tq, jdb_ctx, pending_jdb_risk)

            next_notified = _dispatch_signal_transition_alert(db, s, new_state, notified, tq, payload, _emit)
            db.update_signal_live_state(s["signal_key"], px, hi, lo, dist_pct, new_state, notified_state=next_notified)
            updated += 1

        _evaluate_open_positions(db, positions, live_quotes, now_t, _emit)

        poll_iso = dt.datetime.now().isoformat(timespec="seconds")
        db.set_meta("last_fast_poll_at", poll_iso)
        db.set_meta("last_quotes_count", str(len(live_quotes)))
        if live_quotes:
            db.set_meta(
                "last_live_quotes_json",
                json.dumps(
                    {
                        k: {
                            "symbol": v.symbol, "price": v.price, "day_high": v.day_high,
                            "day_low": v.day_low, "prev_close": v.prev_close,
                            "change_pct": v.change_pct, "market_state": v.market_state, "as_of": v.as_of,
                        }
                        for k, v in live_quotes.items()
                    },
                    allow_nan=False,
                ),
            )
    return {
        "polled_at": poll_iso,
        "quotes_fetched": len(live_quotes),
        "signals_updated": updated,
        "alerts_emitted": alerts_emitted,
    }


def poll_live_and_evaluate(
    db: SignalDB,
    profile_name: str,
    positions_path: Path,
    notifier: AlertNotifier | None = None,
    market_closed_tag: bool = False,
) -> FastTickResultDict:
    """Convenience helper: fetch live intraday quotes for watched symbols and run evaluate_fast_tick."""
    syms = collect_watch_symbols(db, profile_name, positions_path)
    quotes = fetch_live_quotes(syms)
    return evaluate_fast_tick(
        db, profile_name, quotes, positions_path, notifier=notifier, market_closed_tag=market_closed_tag
    )


def build_dashboard_snapshot(
    db: SignalDB,
    profiles_path: Path,
    positions_path: Path,
    macro_events_path: Path | None = None,
    cache_dir: Path | None = None,
) -> DashboardSnapshotDict:
    """Build complete JSON state payload consumed by the local Web UI."""
    meta = db.get_all_meta()
    active_profile = meta.get("active_profile") or "small_20k"
    profiles_list = list_profiles(profiles_path)
    raw_cap = _safe_json_dict(meta.get("capital_summary_json"), "capital_summary_json")
    broker_nlv_usd = extract_broker_nlv_usd(meta)
    cap = resolve_effective_capital(raw_cap, broker_nlv_usd)
    if active_profile and not any(p["name"] == active_profile for p in profiles_list):
        profiles_list.insert(
            0,
            {
                "name": active_profile,
                "is_default": False,
                "strategy_mode": cap.get("strategy_mode", "jdb_only"),
                "account": float(cap.get("total_account_usd", 0.0)),
                "jdb_risk": float(cap.get("jdb_risk_pct", 0.02)),
                "jdb_instrument": str(cap.get("jdb_instrument_mode", "both")),
                "description": "Custom ad-hoc CLI setup",
            },
        )
    macro = _safe_json_dict(meta.get("macro_summary_json"), "macro_summary_json")
    positions = load_positions(positions_path)
    signals = project_signals_with_positions(db.list_signals(active_profile), positions)

    macro_path = macro_events_path or (profiles_path.parent / "macro_events.json")
    upcoming_macro = get_upcoming_macro_events(window_days=8, macro_path=macro_path)
    for s in signals:
        if s["sleeve"] == "jdb":
            est = get_cached_earnings_status(db, s["symbol"], allow_network=False)
            s["event_risk"] = evaluate_signal_event_risk(
                s["symbol"],
                s["sleeve"],
                earnings_date=est.get("date"),
                earnings_status=est.get("status"),
                upcoming_macro=upcoming_macro,
            )
        else:
            s["event_risk"] = evaluate_signal_event_risk(
                s["symbol"], s["sleeve"], earnings_date=None, upcoming_macro=upcoming_macro
            )

    eff_snap_max_risk = _resolve_directional_risk_budget(cap)
    pos_summary = summarize_open_positions(
        positions,
        tf_sleeve_usd=float(cap.get("timeflies_sleeve_usd", 0.0)),
        tf_target_bp_usd=float(cap.get("timeflies_target_bp_usd", 0.0)),
        jdb_max_open_risk_usd=eff_snap_max_risk,
        jdb_max_per_category=2,
    )

    raw_q = _safe_json_dict(meta.get("last_live_quotes_json"), "last_live_quotes_json")
    live_quotes: dict[str, LiveQuote] = {}
    for k, v in raw_q.items():
        if isinstance(v, dict) and _LIVE_QUOTE_FIELDS.issubset(v.keys()):
            try:
                live_quotes[k] = LiveQuote(**{fk: v[fk] for fk in _LIVE_QUOTE_FIELDS})
            except (TypeError, ValueError):
                continue
    tws_marks = _safe_json_dict(meta.get("tws_open_marks_json"), "tws_open_marks_json")
    raw_nav_hist = meta.get("broker_nav_history_json") or "[]"
    try:
        parsed_nav = json.loads(raw_nav_hist)
        broker_nav_history = parsed_nav if isinstance(parsed_nav, list) else []
    except (ValueError, TypeError):
        broker_nav_history = []
    broker_nav_summary = _safe_json_dict(meta.get("broker_nav_summary_json"), "broker_nav_summary_json")
    real_acct_usd = float(cap.get("total_account_usd") or broker_nlv_usd or 20_000.0)
    journal = compute_portfolio_analytics(
        positions,
        live_quotes,
        initial_capital=real_acct_usd,
        live_tws_marks=tws_marks or None,
        broker_nav_history=broker_nav_history or None,
        broker_nav_summary=broker_nav_summary or None,
    )

    eff_cache_dir = cache_dir if cache_dir is not None else (positions_path.parent / "cache")
    jdb_cap_usd = float(cap.get("jdb_sleeve_usd") or real_acct_usd)
    directional_exposure = compute_directional_exposure(
        positions, jdb_capital=jdb_cap_usd, cache_dir=eff_cache_dir
    )
    jdb_1r = float(cap.get("jdb_1r_usd") or 0.0)
    acct_usd = float(cap.get("total_account_usd") or 0.0)
    for s in signals:
        s["max_return"] = compute_signal_max_return(s, default_jdb_1r_usd=jdb_1r, account_usd=acct_usd)
        s["simulated_pnl"] = compute_signal_simulated_pnl(s, default_jdb_1r_usd=jdb_1r, max_return=s["max_return"])
        if s["sleeve"] == "jdb":
            s["correlation_risk"] = check_candidate_correlation_cap(
                directional_exposure,
                s["category"],
                s["direction"],
                candidate_risk_usd=jdb_1r,
                symbol=s["symbol"],
                cache_dir=eff_cache_dir,
            )
        else:
            s["correlation_risk"] = {"would_breach": False, "badge": None, "warning": None}

    stress_scenarios = compute_portfolio_stress(
        positions,
        journal.get("open_marks", {}),
        directional_exposure,
        account_usd=real_acct_usd,
    )
    model_calibration = compute_model_calibration(
        positions,
        quote_calibration_path=positions_path.parent / "quote_calibration.jsonl",
    )

    raw_alerts = db.list_alerts(limit=80)
    global_prefixes = ("DIGEST:", "JDB_X:", "POS:", "EXIT:", "JDB-", "TF-", "MR-", "JL-", "VIX-", "HAA-")
    alerts = [
        a
        for a in raw_alerts
        if (
            not a.get("signal_key")
            or str(a["signal_key"]).startswith(f"{active_profile}:")
            or str(a["signal_key"]).startswith(global_prefixes)
            or ":" not in str(a["signal_key"])
        )
    ][:40]
    raw_board = _safe_json_dict(meta.get("strategy_board_json"), "strategy_board_json")
    raw_bcfg = _safe_json_dict(meta.get("strategy_board_settings_json"), "strategy_board_settings_json")
    strategy_board = hydrate_board_with_live_signals(
        raw_board or None,
        signals,
        macro,
        raw_bcfg or None,
        real_acct_usd,
        capital=cap,
        tf_open_count=int(pos_summary["tf_open_count"]),
    )
    return {
        "active_profile": active_profile,
        "profiles": profiles_list,
        "meta": {
            "last_slow_sync_at": meta.get("last_slow_sync_at", "never"),
            "last_fast_poll_at": meta.get("last_fast_poll_at", "never"),
            "last_quotes_count": int(meta.get("last_quotes_count", "0") or 0),
            "poll_interval_sec": int(meta.get("poll_interval_sec", "300") or 300),
            "watcher_running": meta.get("watcher_running", "false") == "true",
            "last_digest_sent_at": meta.get("last_digest_sent_at", "never"),
            "last_digest_type": meta.get("last_digest_type", ""),
            "last_error": meta.get("last_error", ""),
        },
        "capital": cap,
        "macro": macro,
        "upcoming_macro_events": upcoming_macro,
        "positions_summary": pos_summary,
        "directional_exposure": directional_exposure,
        "journal": journal,
        "signals": signals,
        "alerts": alerts,
        "stale_cache_warnings": get_stale_fallbacks(),
        "strategy_board": strategy_board,
        "stress_scenarios": stress_scenarios,
        "model_calibration": model_calibration,
    }
