"""
Two-Clock Signal-to-Entry Engine:
  - Slow Clock (`sync_armed_setups`): runs options_lab Weekly/Monthly + TimeFlies scan for the active
    profile (auto-refreshing cache > 20h old, dropping incomplete mid-week bars, deduplicating M+W
    dual-timeframe signals, and using cycle-scoped keys so old FILLED rows never block new cycles).
  - Fast Clock (`evaluate_fast_tick`): compares live intraday quotes against armed triggers, enforces
    JDB's live >= 5.0x R/R gate, blocks entries violating open-position / sector / risk caps, and
    monitors open positions for SL / K1 hand-off / Target / TimeFlies 2-DTE exits.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from pathlib import Path
from typing import Any

from options_lab.app.db import SignalDB
from options_lab.app.discovery import load_custom_tickers
from options_lab.app.events import (
    evaluate_signal_event_risk,
    get_cached_earnings_date,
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
from options_lab.app.market_feed import LiveQuote, count_us_trading_days, fetch_live_quotes, is_timeflies_entry_window
from options_lab.app.notifier import AlertNotifier
from options_lab.core.data import get_stale_fallbacks, load_or_fetch_yahoo_bars
from options_lab.core.instruments import select_most_efficient_instrument
from options_lab.core.profiles import list_profiles, load_profile
from options_lab.portfolio.barbell import BarbellConfig, run_barbell_advisor
from options_lab.portfolio.positions import load_positions, summarize_open_positions
from options_lab.strategies.jdb.advisor import AdvisorConfig, run_advisor
from options_lab.strategies.jdb.portfolio import fetch_watchlist_bars, load_watchlist_metadata
from options_lab.strategies.mean_reversion.advisor import run_rsi2_ibs_scanner
from options_lab.strategies.mean_reversion.backtest import DEFAULT_MR_SYMBOLS, RSI2IBSConfig
from options_lab.strategies.timeflies.advisor import DEFAULT_CANDIDATES
from options_lab.strategies.timeflies.backtest import SYMBOL_PROFILES, load_symbol_and_vol_series

logger = logging.getLogger(__name__)


def _format_exec_summary(item: dict[str, Any], inst_mode: str, default_1r_usd: float = 500.0) -> str:
    if inst_mode == "auto":
        best = select_most_efficient_instrument(item, default_1r_usd=default_1r_usd)
        return f"BEST: {best['best_label']} — {best['summary']} | {best['reason']}"
    if inst_mode == "jdb_original":
        return item.get("jdb_original_proposal", {}).get("summary", "—")
    sp = item.get("option_spread", {})
    fp = item.get("futures_proposal", {})
    sp_str = f"{sp['legs_label']} (R/R {sp['est_spread_rr']}x, {sp['sizing_note']})" if sp else "—"
    if inst_mode == "options":
        return sp_str
    if inst_mode == "emini":
        if fp.get("supported") and fp.get("fits_full_emini"):
            return fp["emini_summary"]
        if fp.get("supported") and fp.get("fits_1r"):
            return f"{fp['emini_summary']} | Micro: {fp['summary']}"
        if fp.get("supported"):
            return f"{fp['emini_summary']} | Opts fallback: {sp_str}"
        return f"Opts fallback: {sp_str}"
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


def _extract_fill_defaults(item: dict[str, Any], inst_mode: str, default_1r_usd: float) -> dict[str, Any]:
    """Compute exact pre-fill instrument, qty, buying power, risk, and auto-efficiency suggestion."""
    sp = item.get("option_spread", {})
    fp = item.get("futures_proposal", {})
    orig = item.get("jdb_original_proposal", {})
    best = select_most_efficient_instrument(item, default_1r_usd=default_1r_usd)
    best_meta = {
        "best_instrument": best["best_instrument"],
        "best_label": best["best_label"],
        "best_reason": best["reason"],
        "instrument_alternatives": best["alternatives"],
    }

    if inst_mode == "auto":
        return {
            "recommended_instrument": best["best_instrument"],
            "recommended_qty": max(0, int(best["qty"])),
            "recommended_bp_usd": round(float(best["bp_usd"]), 2),
            "recommended_risk_usd": round(float(best["risk_usd"]), 2),
            "recommended_max_profit_usd": round(float(best["max_profit_usd"]), 2),
            **best_meta,
        }

    if inst_mode == "jdb_original" and orig:
        if orig.get("passes_5x_staged") and int(orig.get("ladder_sets_for_cherry", 0)) >= 1:
            tot_risk = round(float(orig.get("cake_risk_usd", 0.0)) + float(orig.get("actual_cherry_cost_usd", 0.0)), 2)
            staged_rr = float(orig.get("staged_rr_at_target", 0.0) or 0.0)
            return {
                "recommended_instrument": "jdb_original",
                "recommended_qty": max(0, int(orig.get("cake_shares", 0))),
                "recommended_bp_usd": round(float(orig.get("cake_notional_usd", 0.0)) + float(orig.get("actual_cherry_cost_usd", 0.0)), 2),
                "recommended_risk_usd": tot_risk,
                "staged_rr": staged_rr,
                "recommended_max_profit_usd": round(tot_risk * staged_rr, 2) if staged_rr > 0 else 0.0,
                **best_meta,
            }
        lin_shares = max(0, int(orig.get("full_linear_shares", 0)))
        lin_risk = round(float(orig.get("full_linear_risk_usd", 0.0)), 2) if lin_shares > 0 else 0.0
        lin_rr = float(orig.get("linear_rr", 0.0) or 0.0)
        return {
            "recommended_instrument": "linear_shares",
            "recommended_qty": lin_shares,
            "recommended_bp_usd": round(float(orig.get("full_linear_notional_usd", 0.0)), 2) if lin_shares > 0 else 0.0,
            "recommended_risk_usd": lin_risk,
            "recommended_max_profit_usd": round(lin_risk * lin_rr, 2) if lin_rr > 0 and lin_risk > 0 else 0.0,
            **best_meta,
        }

    if inst_mode == "emini" and fp.get("supported") and fp.get("fits_full_emini"):
        e_risk = round(float(fp.get("emini_risk_usd", default_1r_usd)), 2)
        e_rr = float(fp.get("rr", 0.0) or 0.0)
        return {
            "recommended_instrument": "cme_emini_future",
            "recommended_qty": max(1, int(fp.get("full_contracts", 1))),
            "recommended_bp_usd": round(float(fp.get("emini_margin_usd", 10000.0)), 2),
            "recommended_risk_usd": e_risk,
            "recommended_max_profit_usd": round(e_risk * e_rr, 2) if e_rr > 0 else 0.0,
            **best_meta,
        }

    if inst_mode in ("mes", "emini", "both") and fp.get("supported") and fp.get("fits_1r"):
        if fp.get("fits_full_emini") and int(fp.get("rem_micros", 0)) == 0:
            e_risk = round(float(fp.get("emini_risk_usd", default_1r_usd)), 2)
            e_rr = float(fp.get("rr", 0.0) or 0.0)
            return {
                "recommended_instrument": "cme_emini_future",
                "recommended_qty": max(1, int(fp.get("full_contracts", 1))),
                "recommended_bp_usd": round(float(fp.get("emini_margin_usd", 10000.0)), 2),
                "recommended_risk_usd": e_risk,
                "recommended_max_profit_usd": round(e_risk * e_rr, 2) if e_rr > 0 else 0.0,
                **best_meta,
            }
        fut_risk = round(float(fp.get("actual_risk_usd", default_1r_usd)), 2)
        fut_rr = float(fp.get("rr", 0.0) or 0.0)
        return {
            "recommended_instrument": "cme_micro_future",
            "recommended_qty": max(1, int(fp.get("micro_contracts", 1))),
            "recommended_bp_usd": round(float(fp.get("actual_margin_usd", 1000.0)), 2),
            "recommended_risk_usd": fut_risk,
            "recommended_max_profit_usd": round(fut_risk * fut_rr, 2) if fut_rr > 0 else 0.0,
            **best_meta,
        }

    if sp:
        qty = max(1, int(sp.get("contracts_for_1R", 0) or 1))
        total_debit = float(sp.get("total_max_risk_usd", default_1r_usd))
        sp_rr = float(sp.get("est_spread_rr", 0.0) or 0.0)
        max_prof = float(sp.get("total_max_profit_usd") or (total_debit * sp_rr if sp_rr > 0 else 0.0))
        return {
            "recommended_instrument": "option_spread",
            "recommended_qty": qty,
            "recommended_bp_usd": round(total_debit, 2),
            "recommended_risk_usd": round(total_debit, 2),
            "est_spread_rr": sp_rr,
            "recommended_max_profit_usd": round(max_prof, 2),
            **best_meta,
        }

    return {
        "recommended_instrument": "option_spread",
        "recommended_qty": 1,
        "recommended_bp_usd": round(default_1r_usd, 2),
        "recommended_risk_usd": round(default_1r_usd, 2),
        **best_meta,
    }


def _k1_level(entry: float, target: float) -> float:
    if entry <= 0 or target <= 0:
        return 0.0
    return round(entry + (target - entry) / 3.0, 2)


def _live_rr(direction: str, px: float, stop: float, target: float) -> float:
    if px <= 0 or stop <= 0 or target <= 0:
        return 0.0
    if direction == "long":
        return (target - px) / (px - stop) if px > stop and target > px else 0.0
    return (px - target) / (stop - px) if stop > px and px > target else 0.0


def sync_armed_setups(
    db: SignalDB,
    profile_name: str | None,
    profiles_path: Path,
    cache_dir: Path,
    positions_path: Path,
    refresh_cache: bool = False,
    max_cache_age_hours: float | None = 20.0,
    profile_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Slow Clock: run Weekly/Monthly + TimeFlies scan and populate armed_signals."""
    prof_name = str(profile_override.get("name") or profile_name or "custom") if profile_override is not None else load_profile(profile_name, profiles_path)[0]
    prof = dict(profile_override) if profile_override is not None else load_profile(profile_name, profiles_path)[1]
    raw_mode = str(prof.get("strategy_mode", "barbell")).lower()
    strategy_mode = {
        "both": "barbell",
        "barbell": "barbell",
        "jdb": "jdb_only",
        "jdb_only": "jdb_only",
        "timeflies": "timeflies_only",
        "timeflies_only": "timeflies_only",
        "mean_reversion": "mean_reversion_only",
        "mean_reversion_only": "mean_reversion_only",
        "mr": "mean_reversion_only",
    }.get(raw_mode, "barbell")
    enable_mr = bool(prof.get("enable_mean_reversion", strategy_mode == "mean_reversion_only"))
    inst_mode = prof.get("jdb_instrument", "both")
    account = float(prof["account"])
    tf_cap = float(prof.get("timeflies_capital", account if strategy_mode == "timeflies_only" else 0.0))
    tf_bp = float(prof.get("timeflies_bp", min(1000.0, tf_cap) if strategy_mode == "timeflies_only" else 0.0))
    jdb_risk = float(prof.get("jdb_risk", 0.02))
    raw_wl = Path(prof.get("jdb_watchlist", "config/watchlists/jdb_50.json"))
    repo_root = profiles_path.resolve().parent.parent
    wl_path = raw_wl if raw_wl.is_absolute() else (repo_root / raw_wl)

    positions = load_positions(positions_path)
    valid_keys: set[str] = set()
    macro_summary: dict[str, Any] = {}
    cap_summary: dict[str, Any] = {}
    jdb_section: dict[str, Any] = {}

    if strategy_mode == "mean_reversion_only":
        macro_summary = {
            "jdb_macro_verdict": "DISABLED (Connors RSI(2)+IBS Only)",
            "timeflies_vol_verdict": "DISABLED (Connors RSI(2)+IBS Only)",
            "breadth_above_ema20_pct": "—",
            "breadth_above_ma200_pct": "—",
            "semis_below_ema20": "—",
        }
        cap_summary = {
            "strategy_mode": "mean_reversion_only",
            "total_account_usd": account,
            "account_tier": "CONNORS RSI(2)+IBS ONLY (CME Micros)",
            "jdb_instrument_mode": "mes",
            "timeflies_sleeve_usd": 0.0,
            "timeflies_target_bp_usd": 0.0,
            "tf_deployed_bp_usd": 0.0,
            "jdb_sleeve_usd": 0.0,
            "jdb_1r_usd": round(account * jdb_risk, 2),
            "jdb_max_open_risk_usd": round(account * 0.10, 2),
            "mr_max_open_risk_usd": round(account * 0.10, 2),
            "enable_mean_reversion": True,
        }
    elif strategy_mode == "timeflies_only":
        from options_lab.strategies.timeflies.advisor import TimeFliesAdvisorConfig, run_timeflies_advisor

        tf_map: dict[str, Any] = {}
        for sym in DEFAULT_CANDIDATES:
            try:
                tb, tiv, tprof = load_symbol_and_vol_series(
                    sym, 12, cache_dir, refresh_cache, max_cache_age_hours=max_cache_age_hours
                )
                if len(tb) >= 40:
                    tf_map[sym] = (tb, tiv, tprof)
            except Exception:
                continue
        tf_acfg = TimeFliesAdvisorConfig(
            account_size=tf_cap,
            max_utilization_pct=1.0,
            target_buying_power_usd=tf_bp,
        )
        tf_rep = run_timeflies_advisor(tf_map, tf_acfg, include_backtest=False)
        tf_fitting = [c for c in tf_rep["candidates"] if c["ticket"]["fits_30pct_guardrail"]]
        tf_sel = next(
            (c for c in tf_fitting if c["verdict"] in ("ENTER_PRIMARY", "ENTER_ALTERNATIVE")),
            tf_fitting[0] if tf_fitting else (tf_rep["candidates"][0] if tf_rep["candidates"] else None),
        )
        tf_deployed = tf_sel["ticket"]["deployed_buying_power_usd"] if tf_sel else 0.0
        macro_summary = {
            "jdb_macro_verdict": "DISABLED (TimeFlies-Only Mode)",
            "timeflies_vol_verdict": (
                f"ACTIVE on `{tf_sel['symbol']}` ({tf_sel['verdict']}, IV `{tf_sel['atm_iv_pct']:.1f}%`, VRP `{tf_sel['vrp_pts']:+.1f}`, BP `~${tf_deployed:,.0f}` inside `${tf_cap:,.0f}` cash)"
                if tf_sel
                else "No TimeFlies candidates available"
            ),
            "breadth_above_ema20_pct": "—",
            "breadth_above_ma200_pct": "—",
            "semis_below_ema20": "—",
        }
        cap_summary = {
            "strategy_mode": "timeflies_only",
            "total_account_usd": tf_cap,
            "account_tier": "TIMEFLIES ONLY (Weekly Theta Income)",
            "jdb_instrument_mode": "none",
            "timeflies_sleeve_usd": tf_cap,
            "timeflies_target_bp_usd": tf_bp,
            "tf_deployed_bp_usd": tf_deployed,
            "jdb_sleeve_usd": 0.0,
            "jdb_1r_usd": round(account * jdb_risk, 2) if enable_mr else 0.0,
            "jdb_max_open_risk_usd": round(account * 0.10, 2) if enable_mr else 0.0,
            "mr_max_open_risk_usd": round(account * 0.10, 2) if enable_mr else 0.0,
            "enable_mean_reversion": enable_mr,
        }
        for cand in tf_rep["candidates"]:
            t = cand["ticket"]
            if not t["fits_30pct_guardrail"] and cand is not tf_sel:
                continue
            vol_sym = SYMBOL_PROFILES.get(cand["symbol"], {}).get("vol_symbol", "^VIX")
            key = f"{prof_name}:timeflies:{cand['symbol']}:{t['front_expiry']}:TIMEFLIES_5LEG"
            valid_keys.add(key)
            db.upsert_armed_signal(
                {
                    "signal_key": key,
                    "profile": prof_name,
                    "sleeve": "timeflies",
                    "symbol": cand["symbol"],
                    "category": "TimeFlies_Income",
                    "timeframe": "W",
                    "setup_type": "TIMEFLIES_5LEG",
                    "direction": "neutral",
                    "tier": "TIMEFLIES",
                    "score": cand["score"],
                    "trigger_price": float(cand["spot"]),
                    "stop_price": float(t["est_2dte_breakevens"]["downside"]),
                    "target_price": float(t["est_2dte_breakevens"]["upside"]),
                    "k1_price": 0.0,
                    "last_price": float(cand["spot"]),
                    "distance_pct": round(float(cand["atm_iv_pct"]) - float(cand["max_iv_cap_pct"]), 2),
                    "state": "ARMED",
                    "execution_summary": (
                        f"{t['recommended_lots']}x {cand['symbol']} [{cand['verdict']}] (BP ~${t['deployed_buying_power_usd']:,.0f}, "
                        f"TP +${t['profit_target_usd']:,.0f}, SL -${abs(t['stop_loss_usd']):,.0f}) | "
                        f"Combo A: {t['combo_a_put_diagonal']['legs']} | Combo B: {t['combo_b_call_bwb']['legs']}"
                    ),
                    "wait_note": (
                        f"Thursday 13:30-16:00 ET with {vol_sym} <= {cand['max_iv_cap_pct']:.0f}% & VRP >= 0 "
                        f"(VRP {cand['vrp_pts']:+.1f} | Front {t['front_expiry']} / Back {t['back_expiry']}, Exit {t['hard_exit_date']})"
                    ),
                    "payload": {
                        "vol_symbol": vol_sym,
                        "max_iv_cap_pct": cand["max_iv_cap_pct"],
                        "atm_iv_pct": cand["atm_iv_pct"],
                        "rvol_20d_pct": cand["realized_vol_20d_pct"],
                        "vrp_pts": cand["vrp_pts"],
                        "verdict": cand["verdict"],
                        "recommended_instrument": "option_5leg",
                        "recommended_qty": t["recommended_lots"],
                        "recommended_bp_usd": t["deployed_buying_power_usd"],
                        "recommended_risk_usd": abs(t["stop_loss_usd"]),
                        "profit_target_usd": t["profit_target_usd"],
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
        tickers, cat_map = load_watchlist_metadata(wl_path)
        for c_item in load_custom_tickers(positions_path.parent / "custom_tickers.json"):
            csym = c_item["symbol"]
            if csym not in cat_map:
                tickers.append(csym)
                cat_map[csym] = c_item["category"]
        if "QQQ" not in tickers:
            tickers.append("QQQ")
            cat_map["QQQ"] = "US_Indices"
        jdb_w, _ = fetch_watchlist_bars(
            tickers, "W", 15, cache_dir, refresh_cache, max_cache_age_hours=max_cache_age_hours, drop_incomplete=True
        )
        jdb_m, _ = fetch_watchlist_bars(
            tickers, "M", 30, cache_dir, refresh_cache, max_cache_age_hours=max_cache_age_hours, drop_incomplete=True
        )

    if strategy_mode == "barbell":
        tf_map = {}
        for sym in DEFAULT_CANDIDATES:
            try:
                tb, tiv, tprof = load_symbol_and_vol_series(
                    sym, 12, cache_dir, refresh_cache, max_cache_age_hours=max_cache_age_hours
                )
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
            allow_large_barbell=bool(prof.get("allow_large_barbell", False)),
        )
        rep = run_barbell_advisor(jdb_w, jdb_m, cat_map, tf_map, bcfg, include_backtest=False, positions=positions)
        jdb_section = rep["sleeve2_jdb"]
        macro_summary = rep["combined_posture"]
        cap_summary = rep["capital_allocation"]
        cap_summary["strategy_mode"] = "barbell"

        # Bug #1 fix: include front_expiry in TimeFlies key so next week's cycle is a fresh key!
        tf_sel = rep["sleeve1_timeflies"].get("selected_candidate")
        if tf_sel:
            t = tf_sel["ticket"]
            vol_sym = SYMBOL_PROFILES.get(tf_sel["symbol"], {}).get("vol_symbol", "^VIX")
            key = f"{prof_name}:timeflies:{tf_sel['symbol']}:{t['front_expiry']}:TIMEFLIES_5LEG"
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
                    "distance_pct": round(float(tf_sel["atm_iv_pct"]) - float(tf_sel["max_iv_cap_pct"]), 2),
                    "state": "ARMED",
                    "execution_summary": (
                        f"{t['recommended_lots']}x {tf_sel['symbol']} (BP ~${t['deployed_buying_power_usd']:,.0f}, "
                        f"TP +${t['profit_target_usd']:,.0f}, SL -${abs(t['stop_loss_usd']):,.0f}) | "
                        f"Combo A: {t['combo_a_put_diagonal']['legs']} | Combo B: {t['combo_b_call_bwb']['legs']}"
                    ),
                    "wait_note": (
                        f"Thursday 13:30-16:00 ET (19:30-22:00 CET) with {vol_sym} <= {tf_sel['max_iv_cap_pct']:.0f}% & VRP >= 0 "
                        f"(VRP {tf_sel['vrp_pts']:+.1f} | Front {t['front_expiry']} / Back {t['back_expiry']}, Exit {t['hard_exit_date']})"
                    ),
                    "payload": {
                        "vol_symbol": vol_sym,
                        "max_iv_cap_pct": tf_sel["max_iv_cap_pct"],
                        "atm_iv_pct": tf_sel["atm_iv_pct"],
                        "rvol_20d_pct": tf_sel["realized_vol_20d_pct"],
                        "vrp_pts": tf_sel["vrp_pts"],
                        "verdict": tf_sel["verdict"],
                        "recommended_instrument": "option_5leg",
                        "recommended_qty": t["recommended_lots"],
                        "recommended_bp_usd": t["deployed_buying_power_usd"],
                        "recommended_risk_usd": abs(t["stop_loss_usd"]),
                        "profit_target_usd": t["profit_target_usd"],
                        "recommended_lots": t["recommended_lots"],
                        "deployed_bp_usd": t["deployed_buying_power_usd"],
                        "risk_usd": abs(t["stop_loss_usd"]),
                        "hard_exit_date": t["hard_exit_date"],
                        "front_expiry": t["front_expiry"],
                        "back_expiry": t["back_expiry"],
                    },
                }
            )
    elif strategy_mode == "jdb_only":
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

    jdb_1r_usd = float(cap_summary.get("jdb_1r_usd", account * jdb_risk))

    # Monthly (M) Dominant MA priority:
    # 1) In Tier 1, M strictly outranks W for the same (ticker, direction).
    # 2) If a ticker has an active Monthly (M) Possible Dominant MA setup in the same direction
    #    as a Weekly (W) Tier 1/Tier 2 setup, Monthly (M) governs so W does not jump ahead of M.
    m_possible_sd: set[tuple[str, str]] = {
        (p["ticker"].upper(), p["direction"])
        for p in jdb_section.get("possible_setups_now", [])
        if p.get("timeframe") == "M"
    }

    t1_deduped: list[dict[str, Any]] = []
    t1_by_sym_dir: dict[tuple[str, str], dict[str, Any]] = {}
    for p in sorted(
        jdb_section.get("tier1_actionable_picks", []),
        key=lambda x: (0 if x["timeframe"] == "M" else 1, -int(x["score"])),
    ):
        sd_key = (p["ticker"].upper(), p["direction"])
        if sd_key in t1_by_sym_dir:
            t1_by_sym_dir[sd_key]["_dual_tf_note"] = (
                f" [Monthly Dominant MA priority + {p['timeframe']} confluence — size ONCE]"
                if t1_by_sym_dir[sd_key]["timeframe"] == "M"
                else f" [Dual-TF {t1_by_sym_dir[sd_key]['timeframe']}+{p['timeframe']} confluence — size ONCE]"
            )
            continue
        if p["timeframe"] == "W" and sd_key in m_possible_sd:
            # Monthly Dominant MA setup is active for this (ticker, direction): defer to M
            continue
        p_copy = dict(p)
        p_copy["_dual_tf_note"] = ""
        t1_by_sym_dir[sd_key] = p_copy
        t1_deduped.append(p_copy)

    for p in t1_deduped:
        # Bug #1 fix: include signal_date in Tier 1 key so future signals are distinct
        key = f"{prof_name}:jdb:{p['ticker']}:{p['timeframe']}:{p['signal_date']}:T1_{p['component']}"
        valid_keys.add(key)
        trig = float(p["signal_entry"])
        last_c = float(p["last_close"])
        dist = round(((trig / last_c) - 1.0) * 100.0, 2) if last_c > 0 else 0.0
        fill_def = _extract_fill_defaults(p, inst_mode, jdb_1r_usd)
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
                "state": "ARMED",
                "execution_summary": _format_exec_summary(p, inst_mode, jdb_1r_usd),
                "wait_note": (
                    f"Tier 1 triggered {p['signal_date']} (Live R/R {p['live_rr_at_close']}x, "
                    f"drift {p['pct_from_entry']:+.1f}%){p['_dual_tf_note']}"
                ),
                "payload": {
                    "live_rr": p["live_rr_at_close"],
                    "min_rr": 5.0,
                    "default_risk_usd": jdb_1r_usd,
                    "instrument_mode": inst_mode,
                    "requires_candle_close": False,
                    **fill_def,
                },
            }
        )

    for p in jdb_section.get("tier2_armed_limit_picks", []):
        if (p["ticker"].upper(), "short") in m_possible_sd or (p["ticker"].upper(), "short") in t1_by_sym_dir:
            continue
        trig = float(p["limit_entry_50"])
        # Bug #1 fix: include rounded trigger_price in Tier 2 key so re-anchored Fib cycles get fresh keys
        key = f"{prof_name}:jdb:{p['ticker']}:W:{trig:.2f}:T2_C2_FIB50_SHORT"
        valid_keys.add(key)
        last_c = float(p["last_close"])
        dist = round(((trig / last_c) - 1.0) * 100.0, 2) if last_c > 0 else 0.0
        fill_def = _extract_fill_defaults(p, inst_mode, jdb_1r_usd)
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
                "execution_summary": _format_exec_summary(p, inst_mode, jdb_1r_usd),
                "wait_note": f"Armed C2 ({p['trigger_reason']}): waiting for bounce to {trig} (+{p['bounce_needed_pct']:.1f}%), Exp R/R {p['expected_rr']}x",
                "payload": {
                    "expected_rr": p["expected_rr"],
                    "min_rr": 5.0,
                    "default_risk_usd": jdb_1r_usd,
                    "instrument_mode": inst_mode,
                    "requires_candle_close": False,
                    **fill_def,
                },
            }
        )

    seen_poss_sd: set[tuple[str, str]] = set(t1_by_sym_dir.keys())
    sorted_possible = sorted(
        jdb_section.get("possible_setups_now", []),
        key=lambda x: (0 if x.get("timeframe") == "M" else 1, abs(float(x.get("distance_pct", 0.0)))),
    )
    for p in sorted_possible[:12]:
        sd = (p["ticker"].upper(), p["direction"])
        if sd in seen_poss_sd:
            continue
        seen_poss_sd.add(sd)
        trig = float(p["trigger_level"])
        key = f"{prof_name}:jdb:{p['ticker']}:{p['timeframe']}:{trig:.2f}:POSS_{p['setup_type']}"
        valid_keys.add(key)
        last_c = float(p["last_close"])
        dist = round(((trig / last_c) - 1.0) * 100.0, 2) if last_c > 0 else 0.0
        fill_def = _extract_fill_defaults(p, inst_mode, jdb_1r_usd)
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
                "execution_summary": _format_exec_summary(p, inst_mode, jdb_1r_usd),
                "wait_note": f"{p['status']}: {p['what_to_wait_for']}",
                "payload": {
                    "status": p["status"],
                    "est_rr": p["est_rr"],
                    "min_rr": 3.0,
                    "default_risk_usd": jdb_1r_usd,
                    "instrument_mode": inst_mode,
                    "requires_candle_close": p["status"] in ("APPROACHING_C1_LONG", "NEAR_LOWER_BB_LONG", "NEAR_FLAT_UPPER_BB_SHORT"),
                    **fill_def,
                },
            }
        )

    # Sleeve 3: Connors RSI(2) + IBS Daily Mean-Reversion Overlay (CME Micros)
    if enable_mr:
        cap_summary["enable_mean_reversion"] = True
        cap_summary.setdefault(
            "mr_max_open_risk_usd",
            float(cap_summary.get("jdb_max_open_risk_usd") or round(account * 0.10, 2)),
        )
        mr_bars_map: dict[str, Any] = {}
        for msym in DEFAULT_MR_SYMBOLS:
            try:
                mb = load_or_fetch_yahoo_bars(
                    msym,
                    years=15,
                    cache_dir=cache_dir,
                    refresh_cache=refresh_cache,
                    max_cache_age_hours=max_cache_age_hours,
                )
                if len(mb) >= 210:
                    mr_bars_map[msym] = mb
            except Exception:
                continue
        if mr_bars_map:
            mr_cfg = RSI2IBSConfig(account_size=account, risk_pct_per_trade=min(0.03, max(0.01, jdb_risk)))
            mr_rep = run_rsi2_ibs_scanner(mr_bars_map, mr_cfg, include_backtest=False)
            open_mr_syms = {p.symbol.upper() for p in positions if p.status == "open" and p.sleeve == "mean_reversion"}
            mr_entries = 0
            mr_bear = 0
            for r in mr_rep["daily_scan"]:
                msym = str(r["symbol"]).upper()
                st_raw = str(r["status"])
                if st_raw in ("ENTER_LONG", "ENTER_LONG_USE_SPREAD"):
                    init_state = "BLOCKED_HELD" if msym in open_mr_syms else "ENTRY_SIGNAL"
                    mr_entries += 1
                elif st_raw == "APPROACHING":
                    init_state = "APPROACHING"
                elif st_raw == "STAND_DOWN_BEAR":
                    init_state = "INVALIDATED"
                    mr_bear += 1
                else:
                    init_state = "ARMED"
                key = f"{prof_name}:MR:{msym}:D:RSI2_IBS:{r['as_of']}"
                valid_keys.add(key)
                close_px = float(r["close"])
                stop_px = float(r["stop_price"])
                tgt_px = round(max(float(r["prev_high"]), float(r["sma5"] or close_px)), 2)
                if tgt_px <= close_px:
                    tgt_px = round(close_px + 1.5 * float(r["atr14"]), 2)
                db.upsert_armed_signal(
                    {
                        "signal_key": key,
                        "profile": prof_name,
                        "sleeve": "mean_reversion",
                        "symbol": msym,
                        "category": "CME_Micro_MR",
                        "timeframe": "D",
                        "setup_type": "RSI2_IBS_LONG",
                        "direction": "long",
                        "tier": "MR_DAILY",
                        "score": 92 if init_state == "ENTRY_SIGNAL" else (70 if init_state == "APPROACHING" else 40),
                        "trigger_price": close_px,
                        "stop_price": stop_px,
                        "target_price": tgt_px,
                        "k1_price": tgt_px,
                        "last_price": close_px,
                        "distance_pct": 0.0,
                        "state": init_state,
                        "execution_summary": r["action_note"],
                        "wait_note": r["action_note"],
                        "payload": {
                            "micro": r["micro"],
                            "rsi2": r["rsi2"],
                            "ibs": r["ibs"],
                            "trend_ma": r["trend_ma"],
                            "above_trend": r["above_trend"],
                            "sma5": r["sma5"],
                            "prev_high": r["prev_high"],
                            "atr14": r["atr14"],
                            "mr_status": st_raw,
                            "recommended_instrument": "cme_micro_future" if st_raw != "ENTER_LONG_USE_SPREAD" else "option_spread",
                            "recommended_qty": max(1, int(r["recommended_qty"])),
                            "recommended_bp_usd": float(r["margin_usd"]),
                            "recommended_risk_usd": float(r["risk_usd"]),
                            "default_risk_usd": float(r["risk_usd"]),
                        },
                    }
                )
            macro_summary["mr_verdict"] = (
                f"{mr_entries} ENTRY · {mr_bear}/{len(mr_rep['daily_scan'])} STAND DOWN (< SMA200)"
                if mr_rep["daily_scan"]
                else "No MR data"
            )

    with db.transaction():
        pruned = db.prune_stale_profile_signals(prof_name, valid_keys)
        now_iso = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        db.set_meta("active_profile", prof_name)
        db.set_meta("last_slow_sync_at", now_iso)
        db.set_meta("macro_summary_json", json.dumps(macro_summary))
        db.set_meta("capital_summary_json", json.dumps(cap_summary))
        db.set_meta("last_error", "")
        db.prune_old_alerts(keep_latest=500)
    # Best-effort cache refresh of upcoming single-stock earnings dates for armed JDB stocks (24h TTL)
    if strategy_mode not in ("timeflies_only", "mean_reversion_only"):
        for sig in db.list_signals(prof_name):
            if sig["sleeve"] == "jdb":
                get_cached_earnings_date(db, sig["symbol"], allow_network=True)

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
        if s["state"] not in ("FILLED", "DISMISSED", "INVALIDATED"):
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
    notifier: AlertNotifier | None = None,
    now_utc: dt.datetime | None = None,
    approach_threshold_pct: float = 1.5,
    market_closed_tag: bool = False,
) -> dict[str, Any]:
    """
    Fast Clock: evaluate every active armed setup & open position against live intraday quotes.
    Enforces:
      - JDB live >= 5.0x R/R gate on Tier 1 entries (#2)
      - Open-position, sector-cap, and remaining-risk blocking BEFORE emitting ENTRY_SIGNAL (#6)
      - Deduplicated state-transition alerts + open-position SL/K1/Target/2-DTE exit monitoring
    """
    now_t = now_utc or dt.datetime.now(dt.UTC)
    alerts_emitted: list[dict[str, Any]] = []
    updated = 0

    # Bug #6 + N1 fix: compute current open-position capacity BEFORE evaluating entry signals
    meta = db.get_all_meta()
    cap = json.loads(meta.get("capital_summary_json", "{}") or "{}")
    positions = load_positions(positions_path)
    eff_dir_max_risk = float(cap.get("jdb_max_open_risk_usd", 0.0) or 0.0)
    if eff_dir_max_risk <= 0.0:
        eff_dir_max_risk = float(cap.get("mr_max_open_risk_usd", 0.0) or 0.0)
    if eff_dir_max_risk <= 0.0 and (
        cap.get("strategy_mode") == "mean_reversion_only" or cap.get("enable_mean_reversion")
    ):
        eff_dir_max_risk = round(float(cap.get("total_account_usd", 20_000.0) or 20_000.0) * 0.10, 2)
    elif eff_dir_max_risk <= 0.0 and not cap:
        eff_dir_max_risk = 1_700.0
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

    closed_suffix = " (Market Closed — Last Session)" if market_closed_tag else ""

    def _emit(severity: str, sig_key: str, sym: str, ev_type: str, title: str, msg: str) -> bool:
        """
        Separate DB recording from external push delivery (N4 + M5):
          - Insert into `alert_events` at most ONCE per (sig_key, ev_type) so repeated closed-market
            or failed-Telegram polls never spam duplicate DB rows.
          - Return True ONLY if external delivery succeeded (or no external push needed during open hours),
            so `notified_state` still retries push once the market opens or Telegram recovers.
        """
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

    # 1. Evaluate Armed / Approaching / Entry / Blocked signals
    for s in db.list_signals(profile_name):
        st = s["state"]
        notified = str(s["notified_state"])
        if st in ("FILLED", "DISMISSED"):
            continue
        # M5 fix: if invalidated while market was closed or notifier failed, retry delivering the INVALIDATED push!
        if st == "INVALIDATED" and notified == "INVALIDATED":
            continue
        sym = s["symbol"]
        q = live_quotes.get(sym)
        if q is None:
            continue

        trig = float(s["trigger_price"])
        stop = float(s["stop_price"])
        target = float(s["target_price"])
        px = q.price
        hi = q.day_high
        lo = q.day_low
        payload = s.get("payload", {})
        new_state = st
        dist_pct = round(((trig / px) - 1.0) * 100.0, 2) if (px > 0 and trig > 0) else 0.0

        if st == "INVALIDATED":
            new_state = "INVALIDATED"
        elif s["sleeve"] == "timeflies":
            vol_sym = str(payload.get("vol_symbol", "^VIX")).upper()
            max_iv = float(payload.get("max_iv_cap_pct", 25.0))
            vq = live_quotes.get(vol_sym)
            live_iv = vq.price if vq else float(payload.get("atm_iv_pct", 20.0))
            rvol_20d = payload.get("rvol_20d_pct")
            live_vrp = (live_iv - float(rvol_20d)) if rvol_20d is not None else float(payload.get("vrp_pts", 0.0))
            if live_iv > max_iv:
                new_state = "BLOCKED_IV_CAP"
            elif live_vrp < 0.0:
                new_state = "BLOCKED_NEG_VRP"
            elif is_timeflies_entry_window(now_t):
                new_state = "BLOCKED_OPEN" if tf_open_cnt >= 1 else "ENTRY_SIGNAL"
            else:
                new_state = "ARMED"
            dist_pct = round(live_vrp, 2)
        elif s["sleeve"] == "mean_reversion":
            mr_open_syms = {p.symbol.upper() for p in positions if p.status == "open" and p.sleeve == "mean_reversion"}
            mr_status = str(payload.get("mr_status", ""))
            if not payload.get("above_trend", True) or mr_status == "STAND_DOWN_BEAR":
                new_state = "INVALIDATED"
            elif stop > 0 and lo <= stop:
                new_state = "INVALIDATED"
            elif mr_status in ("ENTER_LONG", "ENTER_LONG_USE_SPREAD"):
                req_mr = float(payload.get("recommended_risk_usd", payload.get("risk_usd", 0.0)))
                rec_mr_qty = payload.get("recommended_qty")
                if sym.upper() in mr_open_syms:
                    new_state = "BLOCKED_HELD"
                elif rec_mr_qty is not None and int(rec_mr_qty) <= 0:
                    new_state = "BLOCKED_RISK"
                elif req_mr > 0 and (rem_jdb_risk - pending_jdb_risk) < req_mr - 1e-6:
                    new_state = "BLOCKED_RISK"
                else:
                    new_state = "ENTRY_SIGNAL"
                    pending_jdb_risk += max(0.0, req_mr)
            elif mr_status == "APPROACHING":
                new_state = "APPROACHING"
            else:
                new_state = "ARMED"
        else:
            direction = s["direction"]
            tier = s["tier"]
            status_tag = str(payload.get("status", ""))
            min_rr = float(payload.get("min_rr", 5.0))
            cur_rr = _live_rr(direction, px, stop, target)

            if direction == "short" and stop > 0 and hi >= stop:
                new_state = "INVALIDATED"
            elif direction == "long" and stop > 0 and lo <= stop:
                new_state = "INVALIDATED"
            elif tier == "TIER2" and s["setup_type"] == "C2_FIB50_SHORT":
                if hi >= trig and px < stop and cur_rr >= min_rr:
                    new_state = "ENTRY_SIGNAL"
                elif 0.0 <= dist_pct <= approach_threshold_pct and cur_rr >= max(3.5, min_rr * 0.75):
                    new_state = "APPROACHING"
                else:
                    new_state = "ARMED"
            elif tier == "TIER1":
                favorable_price = (direction == "short" and px >= trig and px < stop) or (
                    direction == "long" and px <= trig and px > stop
                )
                if (favorable_price or abs(dist_pct) <= 3.0) and cur_rr >= min_rr:
                    new_state = "ENTRY_SIGNAL"
                elif abs(dist_pct) <= 5.0 and cur_rr >= max(3.5, min_rr * 0.75):
                    new_state = "APPROACHING"
                else:
                    new_state = "ARMED"
            else:
                if status_tag == "NEAR_LOWER_BB_LONG":
                    if lo <= trig <= px and cur_rr >= min_rr:
                        new_state = "ENTRY_SIGNAL"
                    elif abs(dist_pct) <= approach_threshold_pct:
                        new_state = "APPROACHING"
                    else:
                        new_state = "ARMED"
                elif status_tag == "NEAR_FLAT_UPPER_BB_SHORT":
                    if hi >= trig > px and cur_rr >= min_rr:
                        new_state = "ENTRY_SIGNAL"
                    elif abs(dist_pct) <= approach_threshold_pct:
                        new_state = "APPROACHING"
                    else:
                        new_state = "ARMED"
                elif status_tag == "APPROACHING_C1_LONG":
                    if px >= trig and cur_rr >= min_rr:
                        new_state = "ENTRY_SIGNAL"
                    elif 0.0 <= dist_pct <= approach_threshold_pct and cur_rr >= max(3.5, min_rr * 0.75):
                        new_state = "APPROACHING"
                    else:
                        new_state = "ARMED"
                elif direction == "short" and hi >= trig and px < stop and cur_rr >= min_rr:
                    new_state = "ENTRY_SIGNAL"
                elif abs(dist_pct) <= approach_threshold_pct:
                    new_state = "APPROACHING"
                else:
                    new_state = "ARMED"

            if sym in open_jdb_syms and new_state != "INVALIDATED":
                new_state = "BLOCKED_HELD"
            elif new_state == "ENTRY_SIGNAL":
                req_risk = float(payload.get("recommended_risk_usd", payload.get("default_risk_usd", 0.0)))
                rec_qty = payload.get("recommended_qty")
                if rec_qty is not None and int(rec_qty) <= 0:
                    # N6 fix: never fire ENTRY_SIGNAL when 1R cannot afford even 1 share/contract
                    new_state = "BLOCKED_RISK"
                elif s["category"] in sat_cats:
                    new_state = "BLOCKED_SECTOR"
                elif req_risk > 0 and (rem_jdb_risk - pending_jdb_risk) < req_risk - 1e-6:
                    new_state = "BLOCKED_RISK"
                elif req_risk > 0:
                    pending_jdb_risk += req_risk

        next_notified = notified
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
            if _emit(
                "ACTION",
                s["signal_key"],
                sym,
                "ENTRY_SIGNAL",
                f"ENTRY SIGNAL: {sym} ({title_setup}){close_caveat}",
                f"Live {px:.2f} (Trigger {trig:.2f}, SL {stop:.2f}, Target {target:.2f}) | {s['execution_summary']}{earn_caveat}",
            ):
                next_notified = "ENTRY_SIGNAL"
        elif new_state == "APPROACHING" and notified not in ("APPROACHING", "ENTRY_SIGNAL"):
            if _emit(
                "WARN",
                s["signal_key"],
                sym,
                "APPROACHING",
                f"APPROACHING: {sym} within {abs(dist_pct):.2f}% of trigger {trig:.2f}",
                f"Live {px:.2f} -> Trigger {trig:.2f} ({s['setup_type']}) | Prep ticket: {s['execution_summary']}",
            ):
                next_notified = "APPROACHING"
        elif new_state == "INVALIDATED" and notified != "INVALIDATED":
            if _emit(
                "INFO",
                s["signal_key"],
                sym,
                "INVALIDATED",
                f"INVALIDATED: {sym} ({s['setup_type']})",
                f"Live {px:.2f} (H:{hi:.2f}/L:{lo:.2f}) breached invalidation/cap ({stop:.2f}). Stand down.",
            ):
                next_notified = "INVALIDATED"

        db.update_signal_live_state(s["signal_key"], px, hi, lo, dist_pct, new_state, notified_state=next_notified)
        updated += 1

    # 2. Evaluate Open Positions for SL, K1 Hand-Off, Target, and TimeFlies 2-DTE Exits
    today_iso = now_t.date().isoformat()
    for pos in positions:
        if pos.status != "open":
            continue
        q = live_quotes.get(pos.symbol)

        if pos.sleeve == "timeflies" and pos.exit_by_date and today_iso >= pos.exit_by_date:
            mkey = f"pos_alert:{pos.id}:EXIT_2DTE"
            if not db.get_meta(mkey):
                if _emit(
                    "ACTION",
                    pos.id,
                    pos.symbol,
                    "EXIT_2DTE",
                    f"TIMEFLIES 2-DTE HARD EXIT: {pos.symbol} ({pos.id})",
                    f"Exit date {pos.exit_by_date} reached — close all 5 legs before U.S. close to avoid gamma risk.",
                ):
                    db.set_meta(mkey, today_iso)

        if q is None:
            continue
        if pos.sleeve == "mean_reversion":
            if pos.stop_price is not None and q.day_low <= pos.stop_price:
                mkey = f"pos_alert:{pos.id}:EXIT_SL"
                if not db.get_meta(mkey):
                    if _emit(
                        "ACTION",
                        pos.id,
                        pos.symbol,
                        "EXIT_SL",
                        f"MR STOP-LOSS HIT: {pos.symbol} ({pos.id})",
                        f"Live {q.price:.2f} breached -3×ATR hard stop {pos.stop_price:.2f}. Exit CME Micro immediately.",
                    ):
                        db.set_meta(mkey, today_iso)
            if pos.target_price is not None and pos.target_price > 0 and q.day_high >= pos.target_price:
                mkey = f"pos_alert:{pos.id}:TARGET_HIT"
                if not db.get_meta(mkey):
                    if _emit(
                        "ACTION",
                        pos.id,
                        pos.symbol,
                        "TARGET_HIT",
                        f"MR MEAN-REVERSION EXIT REACHED: {pos.symbol} ({pos.id})",
                        f"Live {q.price:.2f} reached Prev High / SMA5 exit ({pos.target_price:.2f}) — close at market close.",
                    ):
                        db.set_meta(mkey, today_iso)
            try:
                ed = dt.date.fromisoformat(pos.entry_date[:10])
                tdays = count_us_trading_days(ed, now_t.date())
            except ValueError:
                tdays = 0
            if tdays >= 7:
                mkey = f"pos_alert:{pos.id}:EXIT_TIME"
                if not db.get_meta(mkey):
                    if _emit(
                        "ACTION",
                        pos.id,
                        pos.symbol,
                        "EXIT_TIME",
                        f"MR 7-DAY TIME EXIT: {pos.symbol} ({pos.id})",
                        f"Held {tdays} NYSE trading days (>= 7d max hold) — close position at today's close.",
                    ):
                        db.set_meta(mkey, today_iso)
            continue
        if pos.sleeve == "jdb":
            if pos.stop_price is not None:
                hit_sl = (pos.direction == "long" and q.day_low <= pos.stop_price) or (
                    pos.direction == "short" and q.day_high >= pos.stop_price
                )
                if hit_sl:
                    mkey = f"pos_alert:{pos.id}:EXIT_SL"
                    if not db.get_meta(mkey):
                        if _emit(
                            "ACTION",
                            pos.id,
                            pos.symbol,
                            "EXIT_SL",
                            f"STOP-LOSS HIT: {pos.symbol} ({pos.id})",
                            f"Live {q.price:.2f} breached hard stop {pos.stop_price:.2f}. Confirm exit immediately.",
                        ):
                            db.set_meta(mkey, today_iso)
            if pos.k1_price is not None and pos.k1_price > 0:
                hit_k1 = (pos.direction == "long" and q.day_high >= pos.k1_price) or (
                    pos.direction == "short" and q.day_low <= pos.k1_price
                )
                if hit_k1:
                    mkey = f"pos_alert:{pos.id}:HANDOFF_K1"
                    if not db.get_meta(mkey):
                        if _emit(
                            "ACTION",
                            pos.id,
                            pos.symbol,
                            "HANDOFF_K1",
                            f"K1 CAKE HAND-OFF REACHED: {pos.symbol} ({pos.id})",
                            f"Live {q.price:.2f} reached K1 ({pos.k1_price:.2f}) — take Cake profit and let Cherry options run!",
                        ):
                            db.set_meta(mkey, today_iso)
            if pos.target_price is not None and pos.target_price > 0:
                hit_t = (pos.direction == "long" and q.day_high >= pos.target_price) or (
                    pos.direction == "short" and q.day_low <= pos.target_price
                )
                if hit_t:
                    mkey = f"pos_alert:{pos.id}:TARGET_HIT"
                    if not db.get_meta(mkey):
                        if _emit(
                            "ACTION",
                            pos.id,
                            pos.symbol,
                            "TARGET_HIT",
                            f"PRIMARY TARGET HIT: {pos.symbol} ({pos.id})",
                            f"Live {q.price:.2f} reached target {pos.target_price:.2f} — harvest profits (keep K3 runner if applicable).",
                        ):
                            db.set_meta(mkey, today_iso)
            mk_live = _estimate_open_unrealized(pos, q, today=now_t.date())
            qtp = _evaluate_quick_tp_50(
                pos, mk_live.get("unrealized_pnl_usd"), mk_live.get("unrealized_bp_pct"), today=now_t.date()
            )
            if qtp.get("triggered"):
                mkey = f"pos_alert:{pos.id}:QUICK_TP_50"
                if not db.get_meta(mkey):
                    est_tag = " [Est. @ 30% IV — verify live broker quote]" if mk_live.get("is_estimate") else ""
                    if _emit(
                        "ACTION",
                        pos.id,
                        pos.symbol,
                        "QUICK_TP_50",
                        f"SUGGEST CLOSE — QUICK 50% TP: {pos.symbol} ({pos.id})",
                        f"{qtp['note']}{est_tag}",
                    ):
                        db.set_meta(mkey, today_iso)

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
                }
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
) -> dict[str, Any]:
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
) -> dict[str, Any]:
    """Build complete JSON state payload consumed by the local Web UI."""
    meta = db.get_all_meta()
    active_profile = meta.get("active_profile") or "small_20k"
    profiles_list = list_profiles(profiles_path)
    cap = json.loads(meta.get("capital_summary_json", "{}") or "{}")
    if active_profile and not any(p["name"] == active_profile for p in profiles_list):
        profiles_list.insert(
            0,
            {
                "name": active_profile,
                "is_default": False,
                "strategy_mode": cap.get("strategy_mode", "jdb_only"),
                "account": float(cap.get("total_account_usd", 0.0)),
                "jdb_instrument": str(cap.get("jdb_instrument_mode", "both")),
                "description": "Custom ad-hoc CLI setup",
            },
        )
    macro = json.loads(meta.get("macro_summary_json", "{}") or "{}")
    signals = db.list_signals(active_profile)

    # #1: Attach Earnings & Macro Event Blackout warnings to every signal (reads cached earnings, zero network block)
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

    positions = load_positions(positions_path)
    eff_snap_max_risk = float(cap.get("jdb_max_open_risk_usd", 0.0) or 0.0)
    if eff_snap_max_risk <= 0.0:
        eff_snap_max_risk = float(cap.get("mr_max_open_risk_usd", 0.0) or 0.0)
    if eff_snap_max_risk <= 0.0 and (
        cap.get("strategy_mode") == "mean_reversion_only" or cap.get("enable_mean_reversion")
    ):
        eff_snap_max_risk = round(float(cap.get("total_account_usd", 20_000.0) or 20_000.0) * 0.10, 2)
    elif eff_snap_max_risk <= 0.0 and not cap:
        eff_snap_max_risk = 1_700.0
    pos_summary = summarize_open_positions(
        positions,
        tf_sleeve_usd=float(cap.get("timeflies_sleeve_usd", 0.0)),
        tf_target_bp_usd=float(cap.get("timeflies_target_bp_usd", 0.0)),
        jdb_max_open_risk_usd=eff_snap_max_risk,
        jdb_max_per_category=2,
    )

    # #3: Live unrealized PnL & Performance Journal analytics
    raw_q = json.loads(meta.get("last_live_quotes_json", "{}") or "{}")
    live_quotes = {k: LiveQuote(**v) for k, v in raw_q.items() if isinstance(v, dict) and "price" in v}
    journal = compute_portfolio_analytics(
        positions, live_quotes, initial_capital=float(cap.get("total_account_usd", 20_000.0) or 20_000.0)
    )

    # #4: Portfolio Net Beta & Cross-Sector Correlation Check
    jdb_cap_usd = float(cap.get("jdb_sleeve_usd", cap.get("total_account_usd", 20_000.0)) or 20_000.0)
    directional_exposure = compute_directional_exposure(positions, jdb_capital=jdb_cap_usd)
    jdb_1r = float(cap.get("jdb_1r_usd", 0.0) or 0.0)
    acct_usd = float(cap.get("total_account_usd", 0.0) or 0.0)
    for s in signals:
        s["max_return"] = compute_signal_max_return(s, default_jdb_1r_usd=jdb_1r, account_usd=acct_usd)
        s["simulated_pnl"] = compute_signal_simulated_pnl(s, default_jdb_1r_usd=jdb_1r, max_return=s["max_return"])
        if s["sleeve"] == "jdb":
            s["correlation_risk"] = check_candidate_correlation_cap(
                directional_exposure, s["category"], s["direction"], candidate_risk_usd=jdb_1r
            )
        else:
            s["correlation_risk"] = {"would_breach": False, "badge": None, "warning": None}

    raw_alerts = db.list_alerts(limit=80)
    # Scope alerts to active profile + global portfolio/digest/JDB-X alerts (prevents old $1M test alerts leaking into $20k)
    global_prefixes = ("DIGEST:", "JDB_X:", "POS:", "EXIT:", "JDB-", "TF-", "MR-")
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
    }
