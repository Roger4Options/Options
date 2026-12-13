"""
Two-Clock Signal-to-Entry Engine:
  - Slow Clock (`sync_armed_setups`): runs options_lab Weekly/Monthly + TimeFlies scan for the active
    profile and upserts armed setups into SQLite without resetting FILLED/notified items.
  - Fast Clock (`evaluate_fast_tick`): compares live intraday quotes against armed triggers,
    invalidation stops, TimeFlies Thursday window + IV caps, and open-position SL / K1 hand-off /
    Target / 2-DTE exit levels, emitting deduplicated ENTRY / EXIT alerts.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any, Optional

from options_lab.app.db import SignalDB
from options_lab.app.market_feed import LiveQuote, fetch_live_quotes, is_timeflies_entry_window
from options_lab.app.notifier import AlertNotifier
from options_lab.portfolio.barbell import BarbellConfig, run_barbell_advisor
from options_lab.portfolio.positions import load_positions, summarize_open_positions
from options_lab.strategies.jdb.advisor import AdvisorConfig, run_advisor
from options_lab.strategies.jdb.portfolio import fetch_watchlist_bars, load_watchlist_metadata
from options_lab.strategies.timeflies.advisor import DEFAULT_CANDIDATES
from options_lab.strategies.timeflies.backtest import SYMBOL_PROFILES, load_symbol_and_vol_series


def _format_exec_summary(item: dict[str, Any], inst_mode: str) -> str:
    if inst_mode == "jdb_original":
        return item.get("jdb_original_proposal", {}).get("summary", "—")
    sp = item.get("option_spread", {})
    fp = item.get("futures_proposal", {})
    sp_str = f"{sp['legs_label']} (R/R {sp['est_spread_rr']}x, {sp['sizing_note']})" if sp else "—"
    if inst_mode == "options":
        return sp_str
    if inst_mode == "mes":
        if fp.get("supported") and fp.get("fits_1r"):
            return f"{fp['summary']} | {fp['cake_cherry_note']}"
        if fp.get("supported"):
            return f"{fp['summary']} | Opts fallback: {sp_str}"
        return f"Opts fallback: {sp_str}"
    # both
    if fp.get("supported"):
        return f"Opts: {sp_str} || Fut: {fp['summary']}"
    return f"Opts: {sp_str}"


def _k1_level(entry: float, target: float) -> float:
    if entry <= 0 or target <= 0:
        return 0.0
    return round(entry + (target - entry) / 3.0, 2)


def _load_profile_dict(profile_name: Optional[str], profiles_path: Path) -> tuple[str, dict[str, Any]]:
    data = json.loads(profiles_path.read_text(encoding="utf-8"))
    name = profile_name or data.get("default_profile", "small_20k")
    profiles = data.get("profiles", {})
    if name not in profiles:
        raise ValueError(f"Unknown profile '{name}'. Available: {', '.join(sorted(profiles))}")
    prof = dict(profiles[name])
    max_b = float(data.get("barbell_max_account_usd", 35_000.0))
    prof.setdefault("barbell_max_account_usd", max_b)
    prof.setdefault("strategy_mode", "barbell" if float(prof["account"]) <= max_b else "jdb_only")
    return name, prof


def sync_armed_setups(
    db: SignalDB,
    profile_name: Optional[str],
    profiles_path: Path,
    cache_dir: Path,
    positions_path: Path,
    refresh_cache: bool = False,
) -> dict[str, Any]:
    """Slow Clock: run Weekly/Monthly + TimeFlies scan (without heavy backtest) and populate armed_signals."""
    prof_name, prof = _load_profile_dict(profile_name, profiles_path)
    strategy_mode = prof["strategy_mode"]
    inst_mode = prof["jdb_instrument"]
    account = float(prof["account"])
    tf_cap = float(prof.get("timeflies_capital", 0.0))
    tf_bp = float(prof.get("timeflies_bp", 0.0))
    jdb_risk = float(prof["jdb_risk"])
    wl_path = Path(prof.get("jdb_watchlist", "config/watchlists/jdb_50.json"))

    tickers, cat_map = load_watchlist_metadata(wl_path)
    if "QQQ" not in tickers:
        tickers.append("QQQ")
        cat_map["QQQ"] = "US_Indices"
    jdb_w, _ = fetch_watchlist_bars(tickers, "W", 15, cache_dir, refresh_cache)
    jdb_m, _ = fetch_watchlist_bars(tickers, "M", 30, cache_dir, refresh_cache)

    positions = load_positions(positions_path)
    valid_keys: set[str] = set()
    macro_summary: dict[str, Any] = {}
    cap_summary: dict[str, Any] = {}

    if strategy_mode == "barbell":
        tf_map: dict[str, Any] = {}
        for sym in DEFAULT_CANDIDATES:
            try:
                tb, tiv, tprof = load_symbol_and_vol_series(sym, 12, cache_dir, refresh_cache)
                if len(tb) >= 40:
                    tf_map[sym] = (tb, tiv, tprof)
            except Exception:
                continue
        bcfg = BarbellConfig(
            total_account=account,
            timeflies_capital=tf_cap,
            timeflies_target_bp=tf_bp,
            jdb_risk_pct_of_sleeve=jdb_risk,
            jdb_instrument=inst_mode,
        )
        rep = run_barbell_advisor(jdb_w, jdb_m, cat_map, tf_map, bcfg, include_backtest=False, positions=positions)
        jdb_section = rep["sleeve2_jdb"]
        macro_summary = rep["combined_posture"]
        cap_summary = rep["capital_allocation"]
        cap_summary["strategy_mode"] = "barbell"

        # Add active TimeFlies candidate to armed_signals
        tf_sel = rep["sleeve1_timeflies"].get("selected_candidate")
        if tf_sel:
            t = tf_sel["ticket"]
            vol_sym = SYMBOL_PROFILES.get(tf_sel["symbol"], {}).get("vol_symbol", "^VIX")
            key = f"{prof_name}:timeflies:{tf_sel['symbol']}:W:TIMEFLIES_5LEG"
            valid_keys.add(key)
            db.upsert_armed_signal(
                {
                    "signal_key": key,
                    "profile": prof_name,
                    "sleeve": "timeflies",
                    "symbol": tf_sel["symbol"],
                    "category": "TimeFlies_Income",
                    "timeframe": "W",
                    "setup_type": "TIMEFLIES_5LEG",
                    "direction": "neutral",
                    "tier": "TIMEFLIES",
                    "score": tf_sel["score"],
                    "trigger_price": float(tf_sel["spot"]),
                    "stop_price": float(t["est_2dte_breakevens"]["downside"]),
                    "target_price": float(t["est_2dte_breakevens"]["upside"]),
                    "k1_price": 0.0,
                    "last_price": float(tf_sel["spot"]),
                    "distance_pct": 0.0,
                    "state": "ARMED",
                    "execution_summary": (
                        f"{t['recommended_lots']}x {tf_sel['symbol']} (BP ~${t['deployed_buying_power_usd']:,.0f}, "
                        f"TP +${t['profit_target_usd']:,.0f}, SL -${abs(t['stop_loss_usd']):,.0f}) | "
                        f"Combo A: {t['combo_a_put_diagonal']['legs']} | Combo B: {t['combo_b_call_bwb']['legs']}"
                    ),
                    "wait_note": (
                        f"Thursday 19:30-22:00 CET window with {vol_sym} <= {tf_sel['max_iv_cap_pct']:.0f}% "
                        f"(Front {t['front_expiry']} / Back {t['back_expiry']}, Exit 2 DTE {t['hard_exit_date']})"
                    ),
                    "payload": {
                        "vol_symbol": vol_sym,
                        "max_iv_cap_pct": tf_sel["max_iv_cap_pct"],
                        "atm_iv_pct": tf_sel["atm_iv_pct"],
                        "vrp_pts": tf_sel["vrp_pts"],
                        "recommended_lots": t["recommended_lots"],
                        "deployed_bp_usd": t["deployed_buying_power_usd"],
                        "risk_usd": abs(t["stop_loss_usd"]),
                        "hard_exit_date": t["hard_exit_date"],
                        "front_expiry": t["front_expiry"],
                        "back_expiry": t["back_expiry"],
                    },
                }
            )
    else:
        acfg = AdvisorConfig(
            account_size=account,
            risk_per_trade=jdb_risk,
            instrument_mode=inst_mode,
            eu_options_only=(inst_mode != "jdb_original"),
        )
        jdb_rep = run_advisor(jdb_w, jdb_m, cat_map, acfg, include_backtest=False)
        jdb_section = jdb_rep
        m = jdb_rep["macro_regime"]
        macro_summary = {
            "jdb_macro_verdict": m["regime_verdict"],
            "timeflies_vol_verdict": "DISABLED (Pure JDB Profile > $35k — No Barbell)",
            "breadth_above_ema20_pct": m["pct_above_weekly_ema20"],
            "breadth_above_ma200_pct": m["pct_above_weekly_ma200"],
            "semis_below_ema20": m["semis_below_weekly_ema20"],
        }
        jdb_1r = round(account * jdb_risk, 2)
        cap_summary = {
            "strategy_mode": "jdb_only",
            "total_account_usd": account,
            "account_tier": "PURE JDB (> $35k: No Barbell — 100% allocated to JDB)",
            "jdb_instrument_mode": inst_mode,
            "timeflies_sleeve_usd": 0.0,
            "timeflies_target_bp_usd": 0.0,
            "tf_deployed_bp_usd": 0.0,
            "jdb_sleeve_usd": account,
            "jdb_1r_usd": jdb_1r,
            "jdb_max_open_risk_usd": round(account * 0.10, 2),
        }

    # Upsert JDB Tier 1, Tier 2, and top Possible Setups
    jdb_1r_usd = float(cap_summary.get("jdb_1r_usd", account * jdb_risk))

    for p in jdb_section.get("tier1_actionable_picks", []):
        key = f"{prof_name}:jdb:{p['ticker']}:{p['timeframe']}:T1_{p['component']}"
        valid_keys.add(key)
        trig = float(p["signal_entry"])
        last_c = float(p["last_close"])
        dist = round(((trig / last_c) - 1.0) * 100.0, 2) if last_c > 0 else 0.0
        init_state = "ENTRY_SIGNAL" if (abs(float(p["pct_from_entry"])) <= 3.0 and float(p["live_rr_at_close"]) >= 5.0) else "ARMED"
        db.upsert_armed_signal(
            {
                "signal_key": key,
                "profile": prof_name,
                "sleeve": "jdb",
                "symbol": p["ticker"],
                "category": p["category"],
                "timeframe": p["timeframe"],
                "setup_type": p["component"],
                "direction": p["direction"],
                "tier": "TIER1",
                "score": int(p["score"]),
                "trigger_price": trig,
                "stop_price": float(p["stop"]),
                "target_price": float(p["target"]),
                "k1_price": _k1_level(last_c, float(p["target"])),
                "last_price": last_c,
                "distance_pct": dist,
                "state": init_state,
                "execution_summary": _format_exec_summary(p, inst_mode),
                "wait_note": f"Tier 1 triggered {p['signal_date']} (Live R/R {p['live_rr_at_close']}x, drift {p['pct_from_entry']:+.1f}%)",
                "payload": {
                    "live_rr": p["live_rr_at_close"],
                    "default_risk_usd": jdb_1r_usd,
                    "instrument_mode": inst_mode,
                    "requires_candle_close": False,
                },
            }
        )

    for p in jdb_section.get("tier2_armed_limit_picks", []):
        key = f"{prof_name}:jdb:{p['ticker']}:W:T2_C2_FIB50_SHORT"
        valid_keys.add(key)
        trig = float(p["limit_entry_50"])
        last_c = float(p["last_close"])
        dist = round(((trig / last_c) - 1.0) * 100.0, 2) if last_c > 0 else 0.0
        db.upsert_armed_signal(
            {
                "signal_key": key,
                "profile": prof_name,
                "sleeve": "jdb",
                "symbol": p["ticker"],
                "category": p["category"],
                "timeframe": "W",
                "setup_type": "C2_FIB50_SHORT",
                "direction": "short",
                "tier": "TIER2",
                "score": int(p["score"]),
                "trigger_price": trig,
                "stop_price": float(p["stop_70"]),
                "target_price": float(p["target_ma200"]),
                "k1_price": _k1_level(trig, float(p["target_ma200"])),
                "last_price": last_c,
                "distance_pct": dist,
                "state": "ARMED",
                "execution_summary": _format_exec_summary(p, inst_mode),
                "wait_note": f"Armed C2 ({p['trigger_reason']}): waiting for bounce to {trig} (+{p['bounce_needed_pct']:.1f}%), Exp R/R {p['expected_rr']}x",
                "payload": {
                    "expected_rr": p["expected_rr"],
                    "default_risk_usd": jdb_1r_usd,
                    "instrument_mode": inst_mode,
                    "requires_candle_close": False,
                },
            }
        )

    for p in jdb_section.get("possible_setups_now", [])[:10]:
        key = f"{prof_name}:jdb:{p['ticker']}:{p['timeframe']}:POSS_{p['setup_type']}"
        valid_keys.add(key)
        trig = float(p["trigger_level"])
        last_c = float(p["last_close"])
        dist = round(((trig / last_c) - 1.0) * 100.0, 2) if last_c > 0 else 0.0
        db.upsert_armed_signal(
            {
                "signal_key": key,
                "profile": prof_name,
                "sleeve": "jdb",
                "symbol": p["ticker"],
                "category": p["category"],
                "timeframe": p["timeframe"],
                "setup_type": p["setup_type"],
                "direction": p["direction"],
                "tier": "POSSIBLE",
                "score": 55,
                "trigger_price": trig,
                "stop_price": float(p["stop"]),
                "target_price": float(p["target"]),
                "k1_price": _k1_level(trig, float(p["target"])),
                "last_price": last_c,
                "distance_pct": dist,
                "state": "ARMED",
                "execution_summary": _format_exec_summary(p, inst_mode),
                "wait_note": f"{p['status']}: {p['what_to_wait_for']}",
                "payload": {
                    "status": p["status"],
                    "est_rr": p["est_rr"],
                    "default_risk_usd": jdb_1r_usd,
                    "instrument_mode": inst_mode,
                    "requires_candle_close": p["status"] in ("APPROACHING_C1_LONG", "NEAR_LOWER_BB_LONG", "NEAR_FLAT_UPPER_BB_SHORT"),
                },
            }
        )

    pruned = db.prune_stale_profile_signals(prof_name, valid_keys)
    now_iso = dt.datetime.now().isoformat(timespec="seconds")
    db.set_meta("active_profile", prof_name)
    db.set_meta("last_slow_sync_at", now_iso)
    db.set_meta("macro_summary_json", json.dumps(macro_summary))
    db.set_meta("capital_summary_json", json.dumps(cap_summary))
    db.set_meta("last_error", "")

    return {
        "profile": prof_name,
        "strategy_mode": strategy_mode,
        "synced_count": len(valid_keys),
        "pruned_count": pruned,
        "synced_at": now_iso,
    }


def collect_watch_symbols(db: SignalDB, profile_name: str, positions_path: Path) -> list[str]:
    """Collect the compact set of symbols needed for Fast Clock intraday polling."""
    syms: set[str] = {"QQQ", "^VIX"}
    for s in db.list_signals(profile_name):
        if s["state"] in ("ARMED", "APPROACHING", "ENTRY_SIGNAL"):
            syms.add(s["symbol"])
            vsym = s.get("payload", {}).get("vol_symbol")
            if vsym:
                syms.add(str(vsym))
    for p in load_positions(positions_path):
        if p.status == "open":
            syms.add(p.symbol)
    return sorted(syms)


def evaluate_fast_tick(
    db: SignalDB,
    profile_name: str,
    live_quotes: dict[str, LiveQuote],
    positions_path: Path,
    notifier: Optional[AlertNotifier] = None,
    now_utc: Optional[dt.datetime] = None,
    approach_threshold_pct: float = 1.5,
) -> dict[str, Any]:
    """
    Fast Clock: evaluate every active armed setup & open position against live intraday quotes.
    Emits deduplicated state-transition alerts (never repeats identical state notifications).
    """
    now_t = now_utc or dt.datetime.now(dt.timezone.utc)
    alerts_emitted: list[dict[str, Any]] = []
    updated = 0

    def _emit(severity: str, sig_key: str, sym: str, ev_type: str, title: str, msg: str) -> None:
        ev = db.add_alert(severity, sig_key, sym, ev_type, title, msg)
        alerts_emitted.append(ev)
        if notifier is not None:
            notifier.send(title, msg, severity=severity)

    # 1. Evaluate Armed / Approaching / Entry signals
    for s in db.list_signals(profile_name):
        st = s["state"]
        if st in ("FILLED", "DISMISSED", "INVALIDATED"):
            continue
        sym = s["symbol"]
        q = live_quotes.get(sym)
        if q is None:
            continue

        trig = float(s["trigger_price"])
        stop = float(s["stop_price"])
        px = q.price
        hi = q.day_high
        lo = q.day_low
        notified = str(s["notified_state"])
        payload = s.get("payload", {})
        new_state = st
        dist_pct = round(((trig / px) - 1.0) * 100.0, 2) if (px > 0 and trig > 0) else 0.0

        if s["sleeve"] == "timeflies":
            vol_sym = str(payload.get("vol_symbol", "^VIX")).upper()
            max_iv = float(payload.get("max_iv_cap_pct", 25.0))
            vq = live_quotes.get(vol_sym)
            live_iv = vq.price if vq else float(payload.get("atm_iv_pct", 20.0))
            if live_iv > max_iv:
                new_state = "INVALIDATED"
            elif is_timeflies_entry_window(now_t):
                new_state = "ENTRY_SIGNAL"
            else:
                new_state = "ARMED"
            dist_pct = round(live_iv - max_iv, 2)  # Negative = safe margin below IV cap
        else:
            direction = s["direction"]
            tier = s["tier"]
            status_tag = str(payload.get("status", ""))

            # Invalidation check first
            if direction == "short" and stop > 0 and hi >= stop:
                new_state = "INVALIDATED"
            elif direction == "long" and stop > 0 and lo <= stop:
                new_state = "INVALIDATED"
            elif tier == "TIER2" and s["setup_type"] == "C2_FIB50_SHORT":
                # Waiting for bounce UP to 50% Limit Entry (below 69.44% SL)
                if hi >= trig and px < stop:
                    new_state = "ENTRY_SIGNAL"
                elif 0.0 <= dist_pct <= approach_threshold_pct:
                    new_state = "APPROACHING"
                else:
                    new_state = "ARMED"
            elif tier == "TIER1":
                # Already triggered on Weekly/Monthly close: ENTRY_SIGNAL if still within +/-3% of entry
                if abs(dist_pct) <= 3.0 and (
                    (direction == "long" and px > stop) or (direction == "short" and px < stop)
                ):
                    new_state = "ENTRY_SIGNAL"
                elif abs(dist_pct) <= 5.0:
                    new_state = "APPROACHING"
                else:
                    new_state = "ARMED"
            else:
                # POSSIBLE setups (Lower BB touch, Upper BB rejection, C1 MA breakout)
                if status_tag == "NEAR_LOWER_BB_LONG":
                    if lo <= trig <= px:
                        new_state = "ENTRY_SIGNAL"
                    elif abs(dist_pct) <= approach_threshold_pct:
                        new_state = "APPROACHING"
                    else:
                        new_state = "ARMED"
                elif status_tag == "NEAR_FLAT_UPPER_BB_SHORT":
                    if hi >= trig > px:
                        new_state = "ENTRY_SIGNAL"
                    elif abs(dist_pct) <= approach_threshold_pct:
                        new_state = "APPROACHING"
                    else:
                        new_state = "ARMED"
                elif status_tag == "APPROACHING_C1_LONG":
                    if px >= trig:
                        new_state = "ENTRY_SIGNAL"
                    elif 0.0 <= dist_pct <= approach_threshold_pct:
                        new_state = "APPROACHING"
                    else:
                        new_state = "ARMED"
                elif direction == "short" and hi >= trig and px < stop:
                    new_state = "ENTRY_SIGNAL"
                elif abs(dist_pct) <= approach_threshold_pct:
                    new_state = "APPROACHING"

        # Deduplicated notifications ONLY on new meaningful state transitions
        next_notified = notified
        if new_state == "ENTRY_SIGNAL" and notified != "ENTRY_SIGNAL":
            close_caveat = " [Confirm at W/M candle close]" if payload.get("requires_candle_close") else ""
            _emit(
                "ACTION",
                s["signal_key"],
                sym,
                "ENTRY_SIGNAL",
                f"ENTRY SIGNAL: {sym} ({s['setup_type']} {s['direction'].upper()}){close_caveat}",
                f"Live {px:.2f} (Trigger {trig:.2f}, SL {stop:.2f}, Target {s['target_price']:.2f}) | {s['execution_summary']}",
            )
            next_notified = "ENTRY_SIGNAL"
        elif new_state == "APPROACHING" and notified not in ("APPROACHING", "ENTRY_SIGNAL"):
            _emit(
                "WARN",
                s["signal_key"],
                sym,
                "APPROACHING",
                f"APPROACHING: {sym} within {abs(dist_pct):.2f}% of trigger {trig:.2f}",
                f"Live {px:.2f} -> Trigger {trig:.2f} ({s['setup_type']}) | Prep ticket: {s['execution_summary']}",
            )
            next_notified = "APPROACHING"
        elif new_state == "INVALIDATED" and notified != "INVALIDATED":
            _emit(
                "INFO",
                s["signal_key"],
                sym,
                "INVALIDATED",
                f"INVALIDATED: {sym} ({s['setup_type']})",
                f"Live {px:.2f} (H:{hi:.2f}/L:{lo:.2f}) breached invalidation/cap ({stop:.2f}). Stand down.",
            )
            next_notified = "INVALIDATED"

        db.update_signal_live_state(s["signal_key"], px, hi, lo, dist_pct, new_state, notified_state=next_notified)
        updated += 1

    # 2. Evaluate Open Positions for SL, K1 Hand-Off, Target, and TimeFlies 2-DTE Exits
    today_iso = now_t.date().isoformat()
    for pos in load_positions(positions_path):
        if pos.status != "open":
            continue
        q = live_quotes.get(pos.symbol)

        if pos.sleeve == "timeflies" and pos.exit_by_date and today_iso >= pos.exit_by_date:
            mkey = f"pos_alert:{pos.id}:EXIT_2DTE"
            if not db.get_meta(mkey):
                _emit(
                    "ACTION",
                    pos.id,
                    pos.symbol,
                    "EXIT_2DTE",
                    f"TIMEFLIES 2-DTE HARD EXIT: {pos.symbol} ({pos.id})",
                    f"Exit date {pos.exit_by_date} reached — close all 5 legs before U.S. close to avoid gamma risk.",
                )
                db.set_meta(mkey, today_iso)

        if q is None:
            continue
        if pos.sleeve == "jdb":
            if pos.stop_price is not None:
                hit_sl = (pos.direction == "long" and q.day_low <= pos.stop_price) or (
                    pos.direction == "short" and q.day_high >= pos.stop_price
                )
                if hit_sl:
                    mkey = f"pos_alert:{pos.id}:EXIT_SL"
                    if not db.get_meta(mkey):
                        _emit(
                            "ACTION",
                            pos.id,
                            pos.symbol,
                            "EXIT_SL",
                            f"STOP-LOSS HIT: {pos.symbol} ({pos.id})",
                            f"Live {q.price:.2f} breached hard stop {pos.stop_price:.2f}. Confirm exit immediately.",
                        )
                        db.set_meta(mkey, today_iso)
            if pos.k1_price is not None and pos.k1_price > 0:
                hit_k1 = (pos.direction == "long" and q.day_high >= pos.k1_price) or (
                    pos.direction == "short" and q.day_low <= pos.k1_price
                )
                if hit_k1:
                    mkey = f"pos_alert:{pos.id}:HANDOFF_K1"
                    if not db.get_meta(mkey):
                        _emit(
                            "ACTION",
                            pos.id,
                            pos.symbol,
                            "HANDOFF_K1",
                            f"K1 CAKE HAND-OFF REACHED: {pos.symbol} ({pos.id})",
                            f"Live {q.price:.2f} reached K1 ({pos.k1_price:.2f}) — take Cake profit and let Cherry options run!",
                        )
                        db.set_meta(mkey, today_iso)
            if pos.target_price is not None and pos.target_price > 0:
                hit_t = (pos.direction == "long" and q.day_high >= pos.target_price) or (
                    pos.direction == "short" and q.day_low <= pos.target_price
                )
                if hit_t:
                    mkey = f"pos_alert:{pos.id}:TARGET_HIT"
                    if not db.get_meta(mkey):
                        _emit(
                            "ACTION",
                            pos.id,
                            pos.symbol,
                            "TARGET_HIT",
                            f"PRIMARY TARGET HIT: {pos.symbol} ({pos.id})",
                            f"Live {q.price:.2f} reached target {pos.target_price:.2f} — harvest profits (keep K3 runner if applicable).",
                        )
                        db.set_meta(mkey, today_iso)

    poll_iso = dt.datetime.now().isoformat(timespec="seconds")
    db.set_meta("last_fast_poll_at", poll_iso)
    db.set_meta("last_quotes_count", str(len(live_quotes)))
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
    notifier: Optional[AlertNotifier] = None,
) -> dict[str, Any]:
    """Convenience helper: fetch live intraday quotes for watched symbols and run evaluate_fast_tick."""
    syms = collect_watch_symbols(db, profile_name, positions_path)
    quotes = fetch_live_quotes(syms)
    return evaluate_fast_tick(db, profile_name, quotes, positions_path, notifier=notifier)


def build_dashboard_snapshot(
    db: SignalDB,
    profiles_path: Path,
    positions_path: Path,
) -> dict[str, Any]:
    """Build complete JSON state payload consumed by the local Web UI."""
    meta = db.get_all_meta()
    active_profile = meta.get("active_profile") or "small_20k"
    raw_profiles = json.loads(profiles_path.read_text(encoding="utf-8"))
    profiles_list = [
        {
            "name": k,
            "strategy_mode": v.get("strategy_mode", "barbell" if float(v["account"]) <= 35000 else "jdb_only"),
            "account": v["account"],
            "jdb_instrument": v["jdb_instrument"],
            "description": v.get("description", ""),
        }
        for k, v in raw_profiles.get("profiles", {}).items()
    ]
    cap = json.loads(meta.get("capital_summary_json", "{}"))
    macro = json.loads(meta.get("macro_summary_json", "{}"))
    signals = db.list_signals(active_profile)
    positions = load_positions(positions_path)
    pos_summary = summarize_open_positions(
        positions,
        tf_sleeve_usd=float(cap.get("timeflies_sleeve_usd", 0.0)),
        tf_target_bp_usd=float(cap.get("timeflies_target_bp_usd", 0.0)),
        jdb_max_open_risk_usd=float(cap.get("jdb_max_open_risk_usd", 1700.0)),
        jdb_max_per_category=2,
    )
    alerts = db.list_alerts(limit=40)
    return {
        "active_profile": active_profile,
        "profiles": profiles_list,
        "meta": {
            "last_slow_sync_at": meta.get("last_slow_sync_at", "never"),
            "last_fast_poll_at": meta.get("last_fast_poll_at", "never"),
            "last_quotes_count": int(meta.get("last_quotes_count", "0") or 0),
            "poll_interval_sec": int(meta.get("poll_interval_sec", "300") or 300),
            "watcher_running": meta.get("watcher_running", "false") == "true",
            "last_error": meta.get("last_error", ""),
        },
        "capital": cap,
        "macro": macro,
        "positions_summary": pos_summary,
        "signals": signals,
        "alerts": alerts,
    }
