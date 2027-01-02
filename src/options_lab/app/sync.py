"""
Slow Clock Sync Engine (`sync_armed_setups`):
Runs Weekly/Monthly JDB + TimeFlies + Connors RSI(2)+IBS scans for the active profile,
auto-refreshing stale cache (> 20h), dropping incomplete mid-week bars, enforcing
Monthly > Weekly Dominant MA priority, and upserting cycle-scoped armed signals into SQLite.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from options_lab.app.db import SignalDB
from options_lab.app.discovery import load_custom_tickers
from options_lab.app.events import get_cached_earnings_date
from options_lab.app.strategy_board import build_strategy_board
from options_lab.core.data import Bar, load_or_fetch_yahoo_bars
from options_lab.core.instruments import round_market_price, select_most_efficient_instrument
from options_lab.core.profiles import extract_broker_nlv_usd, load_profile
from options_lab.portfolio.barbell import BarbellConfig, run_barbell_advisor
from options_lab.portfolio.positions import load_positions
from options_lab.strategies.jdb.advisor import AdvisorConfig, run_advisor
from options_lab.strategies.jdb.portfolio import fetch_watchlist_bars, load_watchlist_metadata
from options_lab.strategies.mean_reversion.advisor import run_rsi2_ibs_scanner
from options_lab.strategies.mean_reversion.backtest import DEFAULT_MR_SYMBOLS, RSI2IBSConfig
from options_lab.strategies.timeflies.advisor import DEFAULT_CANDIDATES
from options_lab.strategies.timeflies.backtest import SYMBOL_PROFILES, load_symbol_and_vol_series

logger = logging.getLogger(__name__)


def _format_exec_summary(item: Mapping[str, Any], inst_mode: str, default_1r_usd: float = 500.0) -> str:
    if inst_mode == "auto":
        best = select_most_efficient_instrument(item, default_1r_usd=default_1r_usd)
        return f"BEST: {best['best_label']} — {best['summary']} | {best['reason']}"
    sp = item.get("option_spread", {})
    fp = item.get("futures_proposal", {})
    if fp.get("supported") and not sp:
        if inst_mode == "emini" and fp.get("fits_full_emini"):
            return str(fp["emini_summary"])
        return str(fp["summary"])
    if inst_mode == "jdb_original":
        return item.get("jdb_original_proposal", {}).get("summary", "—")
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
    if fp.get("supported"):
        return f"Opts: {sp_str} || Fut: {fp['summary']}"
    return f"Opts: {sp_str}"


def _emini_fill_defaults(fp: Mapping[str, Any], default_1r_usd: float, best_meta: dict[str, object]) -> dict[str, object]:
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


def _jdb_orig_fill_defaults(orig: Mapping[str, Any], best_meta: dict[str, object]) -> dict[str, object]:
    if orig.get("passes_5x_staged") and int(orig.get("ladder_sets_for_cherry", 0)) >= 1:
        tot_risk = round(float(orig.get("cake_risk_usd", 0.0)) + float(orig.get("actual_cherry_cost_usd", 0.0)), 2)
        staged_rr = float(orig.get("staged_rr_at_target", 0.0) or 0.0)
        return {
            "recommended_instrument": "jdb_original",
            "recommended_qty": max(0, int(orig.get("cake_shares", 0))),
            "recommended_bp_usd": round(
                float(orig.get("cake_notional_usd", 0.0)) + float(orig.get("actual_cherry_cost_usd", 0.0)), 2
            ),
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


def _extract_fill_defaults(item: Mapping[str, Any], inst_mode: str, default_1r_usd: float) -> dict[str, object]:
    """Compute exact pre-fill instrument, qty, buying power, risk, and auto-efficiency suggestion."""
    sp = item.get("option_spread", {})
    fp = item.get("futures_proposal", {})
    orig = item.get("jdb_original_proposal", {})
    best = select_most_efficient_instrument(item, default_1r_usd=default_1r_usd)
    best_meta: dict[str, object] = {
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

    if fp.get("supported") and not sp:
        if fp.get("fits_full_emini") and int(fp.get("rem_micros", 0)) == 0:
            return _emini_fill_defaults(fp, default_1r_usd, best_meta)
        fits = bool(fp.get("fits_1r"))
        qty_m = max(0, int(fp.get("micro_contracts", 0))) if fits else 0
        fut_risk = round(float(fp.get("actual_risk_usd") if fits else (fp.get("risk_per_micro_usd") or default_1r_usd)), 2)
        fut_bp = round(float(fp.get("actual_margin_usd") if fits else (fp.get("margin_per_micro_usd") or 1000.0)), 2)
        fut_rr = float(fp.get("rr", 0.0) or 0.0)
        return {
            "recommended_instrument": "cme_micro_future",
            "recommended_qty": qty_m,
            "recommended_bp_usd": fut_bp,
            "recommended_risk_usd": fut_risk,
            "recommended_max_profit_usd": round(fut_risk * fut_rr, 2) if fut_rr > 0 else 0.0,
            **best_meta,
        }

    if inst_mode == "jdb_original" and orig:
        return _jdb_orig_fill_defaults(orig, best_meta)

    if inst_mode == "emini" and fp.get("supported") and fp.get("fits_full_emini"):
        return _emini_fill_defaults(fp, default_1r_usd, best_meta)

    if inst_mode in ("mes", "emini", "both") and fp.get("supported") and fp.get("fits_1r"):
        if fp.get("fits_full_emini") and int(fp.get("rem_micros", 0)) == 0:
            return _emini_fill_defaults(fp, default_1r_usd, best_meta)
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
    return round_market_price(entry + (target - entry) / 3.0)


def _key_price_tag(price: float) -> str:
    return f"{price:.4f}" if abs(price) < 5.0 else f"{price:.2f}"


_STRATEGY_MODE_MAP: dict[str, str] = {
    "both": "barbell",
    "barbell": "barbell",
    "jdb": "jdb_only",
    "jdb_only": "jdb_only",
    "timeflies": "timeflies_only",
    "timeflies_only": "timeflies_only",
    "mean_reversion": "mean_reversion_only",
    "mean_reversion_only": "mean_reversion_only",
    "mr": "mean_reversion_only",
}


def _normalize_strategy_mode(raw_mode: str) -> str:
    return _STRATEGY_MODE_MAP.get(str(raw_mode or "barbell").lower(), "barbell")


def _resolve_directional_risk_budget(cap: Mapping[str, Any]) -> float:
    """Resolve effective directional (JDB + MR shared) max open risk budget across all 4 strategy modes."""
    eff = float(cap.get("jdb_max_open_risk_usd", 0.0) or 0.0)
    if eff <= 0.0:
        eff = float(cap.get("mr_max_open_risk_usd", 0.0) or 0.0)
    if eff <= 0.0 and (cap.get("strategy_mode") == "mean_reversion_only" or cap.get("enable_mean_reversion")):
        eff = round(float(cap.get("total_account_usd", 20_000.0) or 20_000.0) * 0.10, 2)
    elif eff <= 0.0 and not cap:
        eff = 1_700.0
    return eff


def _upsert_timeflies_signal(
    db: SignalDB,
    prof_name: str,
    cand: Mapping[str, Any],
    valid_keys: set[str],
    *,
    include_verdict_tag: bool = False,
) -> None:
    """Upsert a single TimeFlies 5-leg candidate with cycle-scoped key (shared by timeflies_only & barbell)."""
    t = cand["ticket"]
    vol_sym = SYMBOL_PROFILES.get(cand["symbol"], {}).get("vol_symbol", "^VIX")
    key = f"{prof_name}:timeflies:{cand['symbol']}:{t['front_expiry']}:TIMEFLIES_5LEG"
    valid_keys.add(key)
    verdict_part = f" [{cand['verdict']}]" if include_verdict_tag else ""
    tz_part = "" if include_verdict_tag else " (19:30-22:00 CET)"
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
                f"{t['recommended_lots']}x {cand['symbol']}{verdict_part} (BP ~${t['deployed_buying_power_usd']:,.0f}, "
                f"TP +${t['profit_target_usd']:,.0f}, SL -${abs(t['stop_loss_usd']):,.0f}) | "
                f"Combo A: {t['combo_a_put_diagonal']['legs']} | Combo B: {t['combo_b_call_bwb']['legs']}"
            ),
            "wait_note": (
                f"Thursday 13:30-16:00 ET{tz_part} with {vol_sym} <= {cand['max_iv_cap_pct']:.0f}% & VRP >= 0 "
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


def _sync_jdb_signals(
    db: SignalDB,
    prof_name: str,
    jdb_section: Mapping[str, Any],
    inst_mode: str,
    jdb_1r_usd: float,
    valid_keys: set[str],
) -> None:
    """Deduplicate M > W Dominant MA priority and upsert JDB Tier 1, Tier 2, and Possible setups."""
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
            continue
        p_copy = dict(p)
        p_copy["_dual_tf_note"] = ""
        t1_by_sym_dir[sd_key] = p_copy
        t1_deduped.append(p_copy)

    for p in t1_deduped:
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
        key = f"{prof_name}:jdb:{p['ticker']}:W:{_key_price_tag(trig)}:T2_C2_FIB50_SHORT"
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
                "wait_note": (
                    f"Armed C2 ({p['trigger_reason']}): waiting for bounce to {trig} "
                    f"(+{p['bounce_needed_pct']:.1f}%), Exp R/R {p['expected_rr']}x"
                ),
                "payload": {
                    "expected_rr": p["expected_rr"],
                    "min_rr": 5.0,
                    "default_risk_usd": jdb_1r_usd,
                    "instrument_mode": inst_mode,
                    "requires_candle_close": False,
                    **{k: p[k] for k in ("swing_high", "post_break_low", "entry_fib", "stop_fib") if p.get(k) is not None},
                    **fill_def,
                },
            }
        )

    seen_poss_sd: set[tuple[str, str]] = set(t1_by_sym_dir.keys())
    sorted_possible = sorted(
        jdb_section.get("possible_setups_now", []),
        key=lambda x: (0 if x.get("timeframe") == "M" else 1, abs(float(x.get("distance_pct", 0.0)))),
    )
    for p in sorted_possible[:20]:
        sd = (p["ticker"].upper(), p["direction"])
        if sd in seen_poss_sd:
            continue
        seen_poss_sd.add(sd)
        trig = float(p["trigger_level"])
        key = f"{prof_name}:jdb:{p['ticker']}:{p['timeframe']}:{_key_price_tag(trig)}:POSS_{p['setup_type']}"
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
                    "requires_candle_close": p["status"]
                    in ("APPROACHING_C1_LONG", "NEAR_LOWER_BB_LONG", "NEAR_FLAT_UPPER_BB_SHORT"),
                    **{k: p[k] for k in ("swing_high", "post_break_low", "entry_fib", "stop_fib") if p.get(k) is not None},
                    **fill_def,
                },
            }
        )


@dataclasses.dataclass(frozen=True)
class _MrSyncContext:
    prof_name: str
    account: float
    jdb_risk: float
    cache_dir: Path
    refresh_cache: bool
    max_cache_age_hours: float | None


def _sync_mr_sleeve(
    db: SignalDB,
    ctx: _MrSyncContext,
    positions: list[Any],
    valid_keys: set[str],
    cap_summary: dict[str, Any],
    macro_summary: dict[str, Any],
) -> None:
    """Sleeve 3: Connors RSI(2) + IBS Daily Mean-Reversion Overlay (CME Micros)."""
    prof_name, account, jdb_risk = ctx.prof_name, ctx.account, ctx.jdb_risk
    cache_dir, refresh_cache, max_cache_age_hours = ctx.cache_dir, ctx.refresh_cache, ctx.max_cache_age_hours
    cap_summary["enable_mean_reversion"] = True
    cap_summary.setdefault(
        "mr_max_open_risk_usd",
        float(cap_summary.get("jdb_max_open_risk_usd") or round(account * 0.10, 2)),
    )
    mr_bars_map: dict[str, list[Bar]] = {}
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
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            logger.warning("Mean-reversion bar load failed for %s: %s", msym, exc)
            continue
    if not mr_bars_map:
        return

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


def _load_timeflies_series(
    cache_dir: Path, refresh_cache: bool, max_cache_age_hours: float | None
) -> dict[str, tuple[list[Bar], dict[dt.date, float], Mapping[str, Any]]]:
    tf_map: dict[str, tuple[list[Bar], dict[dt.date, float], Mapping[str, Any]]] = {}
    for sym in DEFAULT_CANDIDATES:
        try:
            tb, tiv, tprof = load_symbol_and_vol_series(
                sym, 12, cache_dir, refresh_cache, max_cache_age_hours=max_cache_age_hours
            )
            if len(tb) >= 40:
                tf_map[sym] = (tb, tiv, tprof)
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            logger.warning("TimeFlies series load failed for %s: %s", sym, exc)
            continue
    return tf_map


def _build_mr_only_summaries(account: float, jdb_risk: float) -> tuple[dict[str, Any], dict[str, Any]]:
    macro = {
        "jdb_macro_verdict": "DISABLED (Connors RSI(2)+IBS Only)",
        "timeflies_vol_verdict": "DISABLED (Connors RSI(2)+IBS Only)",
        "breadth_above_ema20_pct": "—",
        "breadth_above_ma200_pct": "—",
        "semis_below_ema20": "—",
    }
    cap = {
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
    return macro, cap


@dataclasses.dataclass(frozen=True)
class _SyncModeCtx:
    prof_name: str
    prof: Mapping[str, Any]
    strategy_mode: str
    account: float
    tf_cap: float
    tf_bp: float
    jdb_risk: float
    enable_mr: bool
    wl_path: Path
    positions_path: Path
    cache_dir: Path
    refresh_cache: bool
    max_cache_age_hours: float | None


def _sync_mode_timeflies_only(
    db: SignalDB,
    ctx: _SyncModeCtx,
    valid_keys: set[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    from options_lab.strategies.timeflies.advisor import TimeFliesAdvisorConfig, run_timeflies_advisor

    prof_name = ctx.prof_name
    account = ctx.account
    tf_cap = ctx.tf_cap
    tf_bp = ctx.tf_bp
    jdb_risk = ctx.jdb_risk
    enable_mr = ctx.enable_mr
    tf_map = _load_timeflies_series(ctx.cache_dir, ctx.refresh_cache, ctx.max_cache_age_hours)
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
    macro = {
        "jdb_macro_verdict": "DISABLED (TimeFlies-Only Mode)",
        "timeflies_vol_verdict": (
            f"ACTIVE on `{tf_sel['symbol']}` ({tf_sel['verdict']}, IV `{tf_sel['atm_iv_pct']:.1f}%`, "
            f"VRP `{tf_sel['vrp_pts']:+.1f}`, BP `~${tf_deployed:,.0f}` inside `${tf_cap:,.0f}` cash)"
            if tf_sel
            else "No TimeFlies candidates available"
        ),
        "breadth_above_ema20_pct": "—",
        "breadth_above_ma200_pct": "—",
        "semis_below_ema20": "—",
    }
    cap = {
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
        if not cand["ticket"]["fits_30pct_guardrail"] and cand is not tf_sel:
            continue
        _upsert_timeflies_signal(db, prof_name, cand, valid_keys, include_verdict_tag=True)
    return macro, cap


def _sync_mode_jdb_or_barbell(
    db: SignalDB,
    ctx: _SyncModeCtx,
    positions: list[Any],
    valid_keys: set[str],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    prof_name = ctx.prof_name
    prof = ctx.prof
    strategy_mode = ctx.strategy_mode
    wl_path = ctx.wl_path
    positions_path = ctx.positions_path
    cache_dir = ctx.cache_dir
    refresh_cache = ctx.refresh_cache
    max_cache_age_hours = ctx.max_cache_age_hours
    account = float(prof["account"])
    tf_cap = float(prof.get("timeflies_capital", 0.0))
    tf_bp = float(prof.get("timeflies_bp", 0.0))
    jdb_risk = float(prof.get("jdb_risk", 0.02))
    inst_mode = prof.get("jdb_instrument", "both")

    tickers, cat_map = load_watchlist_metadata(wl_path)
    if prof.get("include_futures_watchlist", True) and wl_path.name != "cme_futures.json":
        fut_wl = wl_path.parent / "cme_futures.json"
        if fut_wl.is_file():
            fut_syms, fut_cats = load_watchlist_metadata(fut_wl)
            existing_upper = {t.upper() for t in tickers}
            for fsym in fut_syms:
                fsu = fsym.upper()
                if fsu in existing_upper:
                    continue
                tickers.append(fsu)
                cat_map[fsu] = fut_cats.get(fsym, "Futures_Macro")
                existing_upper.add(fsu)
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
        tf_map = _load_timeflies_series(cache_dir, refresh_cache, max_cache_age_hours)
        bcfg = BarbellConfig(
            total_account=account,
            timeflies_capital=tf_cap,
            timeflies_target_bp=tf_bp,
            jdb_risk_pct_of_sleeve=jdb_risk,
            jdb_instrument=inst_mode,
            allow_large_barbell=bool(prof.get("allow_large_barbell", False)),
        )
        rep = run_barbell_advisor(jdb_w, jdb_m, cat_map, tf_map, bcfg, include_backtest=False, positions=positions)
        cap_summary = rep["capital_allocation"]
        cap_summary["strategy_mode"] = "barbell"
        tf_sel = rep["sleeve1_timeflies"].get("selected_candidate")
        if tf_sel:
            _upsert_timeflies_signal(db, prof_name, tf_sel, valid_keys, include_verdict_tag=False)
        return rep["combined_posture"], cap_summary, rep["sleeve2_jdb"]

    acfg = AdvisorConfig(
        account_size=account,
        risk_per_trade=jdb_risk,
        instrument_mode=inst_mode,
        eu_options_only=(inst_mode != "jdb_original"),
    )
    jdb_rep = run_advisor(jdb_w, jdb_m, cat_map, acfg, include_backtest=False)
    m = jdb_rep["macro_regime"]
    is_large_acct = account > 35_000.0
    macro_summary = {
        "jdb_macro_verdict": m["regime_verdict"],
        "timeflies_vol_verdict": (
            "DISABLED (Pure JDB Profile > $35k — No Barbell)"
            if is_large_acct
            else "DISABLED (JDB Only + HAA Collateral — TimeFlies Off)"
        ),
        "breadth_above_ema20_pct": m["pct_above_weekly_ema20"],
        "breadth_above_ma200_pct": m["pct_above_weekly_ma200"],
        "semis_below_ema20": m["semis_below_weekly_ema20"],
    }
    cap_summary = {
        "strategy_mode": "jdb_only",
        "total_account_usd": account,
        "account_tier": (
            "PURE JDB (> $35k: No Barbell — 100% allocated to JDB)"
            if is_large_acct
            else "JDB ONLY (100% JDB + HAA Collateral — TimeFlies Off)"
        ),
        "jdb_instrument_mode": inst_mode,
        "timeflies_sleeve_usd": 0.0,
        "timeflies_target_bp_usd": 0.0,
        "tf_deployed_bp_usd": 0.0,
        "jdb_sleeve_usd": account,
        "jdb_1r_usd": round(account * jdb_risk, 2),
        "jdb_max_open_risk_usd": round(account * 0.10, 2),
    }
    return macro_summary, cap_summary, jdb_rep


def sync_armed_setups(
    db: SignalDB,
    profile_name: str | None,
    profiles_path: Path,
    cache_dir: Path,
    positions_path: Path,
    refresh_cache: bool = False,
    max_cache_age_hours: float | None = 20.0,
    profile_override: Mapping[str, Any] | None = None,
) -> dict[str, object]:
    """Slow Clock: run Weekly/Monthly + TimeFlies + optional MR scan and populate armed_signals."""
    prof_name = (
        str(profile_override.get("name") or profile_name or "custom")
        if profile_override is not None
        else load_profile(profile_name, profiles_path)[0]
    )
    prof = dict(profile_override) if profile_override is not None else load_profile(profile_name, profiles_path)[1]
    strategy_mode = _normalize_strategy_mode(str(prof.get("strategy_mode", "barbell")))
    enable_mr = bool(prof.get("enable_mean_reversion", strategy_mode == "mean_reversion_only"))
    inst_mode = prof.get("jdb_instrument", "both")
    live_nlv = extract_broker_nlv_usd(db.get_all_meta()) if profile_override is None else 0.0
    profile_account = float(prof["account"])
    account = live_nlv if live_nlv > 0.0 else profile_account
    prof["account"] = account
    tf_cap = float(prof.get("timeflies_capital", account if strategy_mode == "timeflies_only" else 0.0))
    tf_bp = float(prof.get("timeflies_bp", min(1000.0, tf_cap) if strategy_mode == "timeflies_only" else 0.0))
    jdb_risk = float(prof.get("jdb_risk", 0.02))
    raw_wl = Path(prof.get("jdb_watchlist", "config/watchlists/jdb_50.json"))
    wl_path = raw_wl if raw_wl.is_absolute() else (profiles_path.resolve().parent.parent / raw_wl)

    positions = load_positions(positions_path)
    prev_profile = db.get_meta("active_profile") or ""
    valid_keys: set[str] = set()
    jdb_section: Mapping[str, Any] = {}

    sync_ctx = _SyncModeCtx(
        prof_name=prof_name,
        prof=prof,
        strategy_mode=strategy_mode,
        account=account,
        tf_cap=tf_cap,
        tf_bp=tf_bp,
        jdb_risk=jdb_risk,
        enable_mr=enable_mr,
        wl_path=wl_path,
        positions_path=positions_path,
        cache_dir=cache_dir,
        refresh_cache=refresh_cache,
        max_cache_age_hours=max_cache_age_hours,
    )
    if strategy_mode == "mean_reversion_only":
        macro_summary, cap_summary = _build_mr_only_summaries(account, jdb_risk)
    elif strategy_mode == "timeflies_only":
        macro_summary, cap_summary = _sync_mode_timeflies_only(db, sync_ctx, valid_keys)
    else:
        macro_summary, cap_summary, jdb_section = _sync_mode_jdb_or_barbell(db, sync_ctx, positions, valid_keys)
    cap_summary["enable_mean_reversion"] = enable_mr
    cap_summary["jdb_risk_pct"] = jdb_risk
    cap_summary["is_custom_override"] = profile_override is not None
    cap_summary["profile_account_usd"] = round(profile_account, 2)
    cap_summary["account_source"] = "ibkr_nlv" if live_nlv > 0.0 else "profile"

    jdb_1r_usd = float(cap_summary.get("jdb_1r_usd", account * jdb_risk))
    with db.transaction():
        _sync_jdb_signals(db, prof_name, jdb_section, inst_mode, jdb_1r_usd, valid_keys)
        if enable_mr:
            mr_ctx = _MrSyncContext(
                prof_name=prof_name,
                account=account,
                jdb_risk=jdb_risk,
                cache_dir=cache_dir,
                refresh_cache=refresh_cache,
                max_cache_age_hours=max_cache_age_hours,
            )
            _sync_mr_sleeve(db, mr_ctx, positions, valid_keys, cap_summary, macro_summary)
        pruned = db.prune_stale_profile_signals(prof_name, valid_keys)
        now_iso = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        db.set_meta("active_profile", prof_name)
        db.set_meta("last_slow_sync_at", now_iso)
        db.set_meta("macro_summary_json", json.dumps(macro_summary, allow_nan=False))
        db.set_meta("capital_summary_json", json.dumps(cap_summary, allow_nan=False))
        db.set_meta("last_error", "")
        db.prune_old_alerts(keep_latest=500)

    if strategy_mode not in ("timeflies_only", "mean_reversion_only"):
        for sig in db.list_signals(prof_name):
            if sig["sleeve"] == "jdb":
                get_cached_earnings_date(db, sig["symbol"], allow_network=True)

    # Assess all 6 strategies (HAA + JDB + TimeFlies + MR + Jade Lizard + VIX Curl) in one pass
    raw_bs = db.get_meta("strategy_board_settings_json") or "{}"
    try:
        board_settings = json.loads(raw_bs)
        if not isinstance(board_settings, dict):
            board_settings = {}
    except (ValueError, TypeError):
        board_settings = {}
    if profile_override is None:
        bs_dirty = False
        if prev_profile and prev_profile != prof_name:
            board_settings["haa_ibkr_usd"] = account
            board_settings["jl_symbol"] = "^GSPC" if account >= 100_000.0 else "XSP"
            bs_dirty = True
        elif account < 35_000.0 and str(board_settings.get("jl_symbol", "")).upper() == "^GSPC":
            board_settings["jl_symbol"] = "XSP"
            bs_dirty = True
        if bs_dirty:
            db.set_meta("strategy_board_settings_json", json.dumps(board_settings, allow_nan=False))
    board = build_strategy_board(
        db.list_signals(prof_name),
        macro_summary,
        cache_dir,
        account,
        board_settings,
        refresh_cache=refresh_cache,
        max_cache_age_hours=max_cache_age_hours,
        capital=cap_summary,
    )
    db.set_meta("strategy_board_json", json.dumps(board, allow_nan=False))

    return {
        "profile": prof_name,
        "strategy_mode": strategy_mode,
        "synced_count": len(valid_keys),
        "pruned_count": pruned,
        "synced_at": now_iso,
    }
