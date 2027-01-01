"""
Unified 6-Strategy Assessment Board & Today's Playbook Engine.

Evaluates ALL 6 Options Lab strategies in a single pass so launching `python run.py app`
gives one calm, complete executive overview:
  1. HAA Collateral (`balanced` default, dual USD IBKR + PLN IKE sizing & EU UCITS twins)
  2. JDB Convexity (Weekly/Monthly live signals from SignalDB)
  3. TimeFlies (Weekly Thu theta income & VRP/IV guard from SignalDB)
  4. Connors RSI(2)+IBS (Daily bull-dip overlay from SignalDB)
  5. Defined-Risk Jade Lizard (`fast_21dte` default + `mid_28dte` side-by-side comparison)
  6. VIX Panic Curl (High-vol crisis handover when ^VIX >= 25)

Zero third-party dependencies — pure Python 3.12 stdlib reusing cached Yahoo OHLC bars.
"""

from __future__ import annotations

import calendar
import datetime as dt
import logging
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast

from options_lab.core.calendar import is_us_market_holiday
from options_lab.core.data import load_or_fetch_yahoo_bars
from options_lab.core.types import (
    PlaybookStepDict,
    StrategyBoardDict,
    StrategyBoardSettingsDict,
    StrategyCardDict,
)
from options_lab.strategies.haa.advisor import (
    HAAAdvisorConfig,
    load_haa_universe_bars,
    run_haa_advisor,
)
from options_lab.strategies.haa.backtest import HAA_PRESETS, HAAConfig
from options_lab.strategies.jade_lizard.advisor import (
    JadeLizardAdvisorConfig,
    run_jade_lizard_advisor,
)
from options_lab.strategies.jade_lizard.backtest import JADE_LIZARD_PRESETS
from options_lab.strategies.timeflies.backtest import SYMBOL_PROFILES, load_symbol_and_vol_series
from options_lab.strategies.vix_curl.advisor import evaluate_vix_curl_snapshot
from options_lab.strategies.vix_curl.backtest import VixCurlConfig

logger = logging.getLogger(__name__)

DEFAULT_BOARD_SETTINGS: StrategyBoardSettingsDict = {
    "haa_preset": "balanced",
    "haa_ibkr_usd": 20_000.0,
    "haa_ibkr_deposit_usd": 1_000.0,
    "haa_ike_pln": 100_000.0,
    "haa_ike_deposit_pln": 0.0,
    "usd_pln_rate": 4.0,
    "jl_preset": "fast_21dte",
    "jl_symbol": "XSP",
}

MIN_TIMEFLIES_ACCOUNT_USD = 3_000.0
MIN_JADE_LIZARD_XSP_USD = 3_500.0
MIN_JADE_LIZARD_SPX_USD = 35_000.0
MIN_VIX_CURL_ACCOUNT_USD = 5_000.0
LARGE_ACCOUNT_SPX_THRESHOLD_USD = 100_000.0
BARBELL_MAX_ACCOUNT_USD = 35_000.0


def _safe_nonneg(val: Any, default: float, *, max_val: float = 100_000_000.0) -> float:
    try:
        f = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(f) or f < 0.0 or f > max_val:
        return default
    return round(f, 2)


def normalize_board_settings(
    raw: Mapping[str, Any] | None = None,
    *,
    fallback_account_usd: float | None = None,
) -> StrategyBoardSettingsDict:
    """Validate and normalize persisted board settings with safe defaults."""
    src = raw or {}
    haa_preset = str(src.get("haa_preset", DEFAULT_BOARD_SETTINGS["haa_preset"])).strip().lower()
    if haa_preset not in HAA_PRESETS:
        haa_preset = "balanced"

    jl_preset = str(src.get("jl_preset", DEFAULT_BOARD_SETTINGS["jl_preset"])).strip().lower()
    if jl_preset not in JADE_LIZARD_PRESETS:
        jl_preset = "fast_21dte"

    default_jl_sym = (
        "^GSPC"
        if (fallback_account_usd is not None and fallback_account_usd >= LARGE_ACCOUNT_SPX_THRESHOLD_USD)
        else DEFAULT_BOARD_SETTINGS["jl_symbol"]
    )
    jl_symbol = str(src.get("jl_symbol") or default_jl_sym).strip().upper()
    if jl_symbol not in ("XSP", "^GSPC"):
        jl_symbol = default_jl_sym

    default_ibkr = (
        float(fallback_account_usd)
        if (fallback_account_usd is not None and fallback_account_usd > 0)
        else DEFAULT_BOARD_SETTINGS["haa_ibkr_usd"]
    )
    rate = _safe_nonneg(src.get("usd_pln_rate"), DEFAULT_BOARD_SETTINGS["usd_pln_rate"], max_val=20.0)
    if rate < 1.0:
        rate = DEFAULT_BOARD_SETTINGS["usd_pln_rate"]

    return {
        "haa_preset": haa_preset,
        "haa_ibkr_usd": _safe_nonneg(src.get("haa_ibkr_usd"), default_ibkr),
        "haa_ibkr_deposit_usd": _safe_nonneg(src.get("haa_ibkr_deposit_usd"), DEFAULT_BOARD_SETTINGS["haa_ibkr_deposit_usd"]),
        "haa_ike_pln": _safe_nonneg(src.get("haa_ike_pln"), DEFAULT_BOARD_SETTINGS["haa_ike_pln"]),
        "haa_ike_deposit_pln": _safe_nonneg(src.get("haa_ike_deposit_pln"), DEFAULT_BOARD_SETTINGS["haa_ike_deposit_pln"]),
        "usd_pln_rate": rate,
        "jl_preset": jl_preset,
        "jl_symbol": jl_symbol,
    }


def _trading_days_in_month(year: int, month: int) -> list[dt.date]:
    _, last_day = calendar.monthrange(year, month)
    out: list[dt.date] = []
    for day in range(1, last_day + 1):
        d = dt.date(year, month, day)
        if d.weekday() < 5 and not is_us_market_holiday(d):
            out.append(d)
    return out


def compute_haa_rebalance_window(today: dt.date) -> tuple[bool, int, str]:
    """Return (is_rebalance_window, trading_days_to_month_end, label)."""
    tdays = _trading_days_in_month(today.year, today.month)
    if not tdays:
        return False, 15, "Mid-month"
    last_td = tdays[-1]
    prev_td = tdays[-2] if len(tdays) >= 2 else last_td
    first_td = tdays[0]
    remaining = sum(1 for d in tdays if d > today)
    if today in (prev_td, last_td, first_td) or today > last_td:
        return True, 0, "Rebalance window OPEN (month-end)"
    return False, remaining, f"Next rebalance in {remaining} trading day{'s' if remaining != 1 else ''}"


def _eval_haa_card(
    cache_dir: Path,
    settings: StrategyBoardSettingsDict,
    today: dt.date,
    *,
    refresh_cache: bool = False,
    max_cache_age_hours: float | None = 20.0,
) -> StrategyCardDict:
    is_win, days_left, win_lbl = compute_haa_rebalance_window(today)
    preset = settings["haa_preset"]
    try:
        req_syms = HAAConfig.from_preset(preset).required_symbols
        bars_map = load_haa_universe_bars(
            req_syms,
            years=5,
            cache_dir=cache_dir,
            refresh_cache=refresh_cache,
        )
        acfg = HAAAdvisorConfig(
            preset=preset,
            account_size=max(1.0, settings["haa_ibkr_usd"]),
            monthly_deposit_usd=settings["haa_ibkr_deposit_usd"],
            currency="USD",
        )
        rep = run_haa_advisor(bars_map, acfg, include_backtest=False)
        regime = str(rep["regime"])
        is_def = bool(rep["is_defensive"])
        ibkr_total_usd = round(settings["haa_ibkr_usd"] + settings["haa_ibkr_deposit_usd"], 2)
        ibkr_haa_usd = round(ibkr_total_usd * acfg.collateral_pct, 2)
        ibkr_cash_usd = round(ibkr_total_usd - ibkr_haa_usd, 2)
        ibkr_loan_usd = round(ibkr_cash_usd + ibkr_haa_usd * acfg.ibkr_margin_loan_pct, 2)
        ike_total_pln = round(settings["haa_ike_pln"] + settings["haa_ike_deposit_pln"], 2)
        fx = settings["usd_pln_rate"]

        rows: list[dict[str, Any]] = []
        for a in rep["allocations"]:
            w_frac = float(a["weight_pct"]) / 100.0
            rows.append(
                {
                    "signal_symbol": a["signal_symbol"],
                    "eu_ucits": a["eu_ucits"],
                    "eu_name": a["eu_name"],
                    "weight_pct": a["weight_pct"],
                    "momentum_pct": a["momentum_pct"],
                    "ibkr_target_usd": round(ibkr_haa_usd * w_frac, 0),
                    "ibkr_deposit_usd": round(settings["haa_ibkr_deposit_usd"] * acfg.collateral_pct * w_frac, 0),
                    "ike_target_pln": round(ike_total_pln * w_frac, 0),
                    "ike_deposit_pln": round(settings["haa_ike_deposit_pln"] * w_frac, 0),
                }
            )

        tip_val = rep["canary_scores_pct"].get("TIP")
        canary_txt = (
            f"TIP {tip_val:+.1f}%"
            if tip_val is not None
            else " · ".join(f"{k} {v:+.1f}%" for k, v in rep["canary_scores_pct"].items())
        )
        top_syms = ", ".join(r["eu_ucits"].split(" / ")[0] for r in rows[:4])
        badge = f"{'REBALANCE · ' if is_win else ''}{regime}"
        tone = "amber" if is_win else ("amber" if is_def else "green")
        return {
            "id": "haa",
            "name": "HAA Collateral",
            "cadence": "Monthly · Base (USD + PLN)",
            "status": "REBALANCE_DUE" if is_win else regime,
            "tone": tone,
            "badge": badge,
            "headline": f"{canary_txt} → {top_syms}",
            "subline": f"{win_lbl} · IBKR ${ibkr_haa_usd:,.0f} / IKE {ike_total_pln:,.0f} PLN",
            "action_needed": is_win,
            "detail_kind": "haa",
            "details": {
                "preset": rep["preset"],
                "preset_label": rep["preset_label"],
                "as_of": rep["as_of"],
                "as_of_month": rep["as_of_month"],
                "regime": regime,
                "is_defensive": is_def,
                "is_rebalance_window": is_win,
                "days_to_rebalance": days_left,
                "rebalance_label": win_lbl,
                "canary_scores_pct": rep["canary_scores_pct"],
                "offensive_scores_pct": rep.get("offensive_scores_pct") or {},
                "defensive_scores_pct": rep.get("defensive_scores_pct") or {},
                "selected_symbols": [r["signal_symbol"] for r in rows],
                "ibkr_total_usd": ibkr_total_usd,
                "ibkr_haa_usd": ibkr_haa_usd,
                "ibkr_cash_usd": ibkr_cash_usd,
                "ibkr_margin_power_usd": ibkr_loan_usd,
                "ike_total_pln": ike_total_pln,
                "ike_equiv_usd": round(ike_total_pln / fx, 0) if fx > 0 else 0.0,
                "usd_pln_rate": fx,
                "allocations": rows,
            },
        }
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        logger.warning("HAA board evaluation failed: %s", exc)
        return {
            "id": "haa",
            "name": "HAA Collateral",
            "cadence": "Monthly · Base (USD + PLN)",
            "status": "UNAVAILABLE",
            "tone": "muted",
            "badge": "SYNC NEEDED",
            "headline": "Click Sync to load HAA ETF bars",
            "subline": str(exc)[:110],
            "action_needed": False,
            "detail_kind": "haa",
            "details": {"error": str(exc)[:200], "preset": preset},
        }


def _eval_jade_lizard_card(
    cache_dir: Path,
    settings: StrategyBoardSettingsDict,
    account_usd: float,
    *,
    refresh_cache: bool = False,
    max_cache_age_hours: float | None = 20.0,
) -> StrategyCardDict:
    sym = settings["jl_symbol"]
    preset = settings["jl_preset"]
    alt_preset = "mid_28dte" if preset == "fast_21dte" else "fast_21dte"
    min_req = MIN_JADE_LIZARD_SPX_USD if sym == "^GSPC" else MIN_JADE_LIZARD_XSP_USD
    if account_usd < min_req:
        sym_lbl = "SPX" if sym == "^GSPC" else sym
        hint = (
            "Switch Jade Lizard Underlying to XSP in Settings, or fund >= $35,000 for SPX."
            if sym == "^GSPC"
            else "Requires >= $3,500 for 1 XSP lot; focus on HAA Collateral (UCITS ETFs) until funded."
        )
        return {
            "id": "jade_lizard",
            "name": "Jade Lizard",
            "cadence": "21→7 DTE · Credit",
            "status": "UNDERFUNDED",
            "tone": "muted",
            "badge": f"MIN ${min_req / 1000:.1f}K" if min_req % 1000 else f"MIN ${int(min_req // 1000)}K",
            "headline": f"Account (${account_usd:,.0f}) below ${min_req:,.0f} minimum for 1 {sym_lbl} lot",
            "subline": hint,
            "action_needed": False,
            "detail_kind": "jade_lizard",
            "details": {
                "symbol": sym,
                "preset": preset,
                "verdict": "UNDERFUNDED",
                "min_account_usd": min_req,
                "account_usd": account_usd,
                "reasons": [hint],
            },
        }
    try:
        profile = SYMBOL_PROFILES.get(sym, SYMBOL_PROFILES["XSP"])
        bars, vol_map, _loaded_prof = load_symbol_and_vol_series(
            sym,
            years=3,
            cache_dir=cache_dir,
            refresh_cache=refresh_cache,
            max_cache_age_hours=max_cache_age_hours,
        )
        primary_cfg = JadeLizardAdvisorConfig.from_preset(preset, symbol=sym, account_size=account_usd)
        primary = run_jade_lizard_advisor(bars, vol_map, profile, primary_cfg, include_backtest=False)
        alt_cfg = JadeLizardAdvisorConfig.from_preset(alt_preset, symbol=sym, account_size=account_usd)
        alt = run_jade_lizard_advisor(bars, vol_map, profile, alt_cfg, include_backtest=False)

        def _pack_jl_ticket(rep: Mapping[str, Any]) -> dict[str, Any]:
            p = rep["proposal"]
            strikes = p.get("strikes") or {}
            return {
                "lots": p.get("display_lots", 1),
                "expiry": p.get("expiry", ""),
                "dte": p.get("dte", 0),
                "exit_date": p.get("hard_exit_date", ""),
                "k_short_put": strikes.get("short_put", 0),
                "k_long_put": strikes.get("long_put", 0),
                "k_short_call": strikes.get("short_call", 0),
                "k_long_call": strikes.get("long_call", 0),
                "total_credit_usd": p.get("net_credit_usd", 0.0),
                "call_width_usd": p.get("call_width_usd", 0.0),
                "total_bpr_usd": p.get("bpr_total_usd", 0.0),
                "total_tp_usd": p.get("tp_total_usd", 0.0),
                "total_sl_usd": p.get("sl_total_usd", 0.0),
                "downside_breakeven": p.get("downside_breakeven", 0.0),
                "upside_profit_cushion_usd": p.get("upside_profit_cushion_usd", 0.0),
                "upside_max_risk_usd": p.get("upside_max_risk_usd", 0.0),
                "no_upside_risk": bool(p.get("no_upside_risk", False)),
                "fee_drag_pct": p.get("fee_drag_pct", 0.0),
                "ticket_str": p.get("ticket_str", ""),
            }

        prop = primary["proposal"]
        alt_prop = alt["proposal"]
        verdict = str(prop["verdict"])
        is_enter = verdict == "ENTER_JADE_LIZARD"
        reg = primary["regime"]
        tk = _pack_jl_ticket(primary)
        alt_tk = _pack_jl_ticket(alt)
        badge = "ENTER" if is_enter else ("NEG VRP" if "VRP" in verdict else "WAIT")
        tone = "green" if is_enter else ("red" if "VRP" in verdict or "MA200" in verdict else "muted")
        headline = (
            f"{sym} {tk['expiry']} ({tk['dte']}d) · Credit ${tk['total_credit_usd']:,.0f} · Zero Upside Risk ✓"
            if is_enter
            else str(prop["reason"])[:115]
        )
        subline = (
            f"Preset: {preset} | IV {reg['atm_iv_pct']:.1f}% · VRP {reg['vrp_pts']:+.1f} · "
            f"{alt_preset}: {'ENTER' if alt_prop['verdict'] == 'ENTER_JADE_LIZARD' else 'WAIT'}"
        )
        if account_usd >= LARGE_ACCOUNT_SPX_THRESHOLD_USD and sym == "XSP":
            subline = f"Tip: >= $100k account — switch to SPX (^GSPC) in Settings | {subline}"
        return {
            "id": "jade_lizard",
            "name": "Jade Lizard",
            "cadence": f"{primary_cfg.dte}→{primary_cfg.exit_dte} DTE · Credit",
            "status": verdict,
            "tone": tone,
            "badge": badge,
            "headline": headline,
            "subline": subline,
            "action_needed": is_enter,
            "detail_kind": "jade_lizard",
            "details": {
                "symbol": sym,
                "preset": preset,
                "preset_label": primary["preset_label"],
                "as_of": primary["as_of"],
                "verdict": verdict,
                "reasons": [str(prop["reason"])],
                "regime": reg,
                "ticket": tk,
                "comparison": {
                    "preset": alt_preset,
                    "preset_label": alt["preset_label"],
                    "verdict": str(alt_prop["verdict"]),
                    "reasons": [str(alt_prop["reason"])],
                    "ticket": alt_tk,
                },
                "available_presets": [
                    {"id": k, "label": v.label, "summary": v.summary}
                    for k, v in JADE_LIZARD_PRESETS.items()
                ],
            },
        }
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        logger.warning("Jade Lizard board evaluation failed: %s", exc)
        return {
            "id": "jade_lizard",
            "name": "Jade Lizard",
            "cadence": "21→7 DTE · Credit",
            "status": "UNAVAILABLE",
            "tone": "muted",
            "badge": "SYNC NEEDED",
            "headline": "Click Sync to evaluate Jade Lizard",
            "subline": str(exc)[:110],
            "action_needed": False,
            "detail_kind": "jade_lizard",
            "details": {"error": str(exc)[:200], "preset": preset, "symbol": sym},
        }


def _eval_vix_curl_card(
    cache_dir: Path,
    account_usd: float,
    *,
    refresh_cache: bool = False,
    max_cache_age_hours: float | None = 20.0,
) -> tuple[StrategyCardDict, float | None]:
    try:
        spy_bars = load_or_fetch_yahoo_bars(
            "SPY", years=2, cache_dir=cache_dir, refresh_cache=refresh_cache, max_cache_age_hours=max_cache_age_hours
        )
        vix_bars = load_or_fetch_yahoo_bars(
            "^VIX", years=2, cache_dir=cache_dir, refresh_cache=refresh_cache, max_cache_age_hours=max_cache_age_hours
        )
        cfg = VixCurlConfig(account_size=account_usd)
        snap = evaluate_vix_curl_snapshot(spy_bars, vix_bars, cfg)
        snap["vix_history"] = [
            {"date": b.date.isoformat(), "close": round(float(b.close), 2)}
            for b in vix_bars[-30:]
        ]
        vix_now = float(snap["vix_close"])
        if account_usd < MIN_VIX_CURL_ACCOUNT_USD:
            return (
                {
                    "id": "vix_curl",
                    "name": "VIX Panic Curl",
                    "cadence": "Event · Crisis Handover",
                    "status": "UNDERFUNDED",
                    "tone": "muted",
                    "badge": "MIN $5K",
                    "headline": f"VIX {vix_now:.1f} · Account (${account_usd:,.0f}) below $5,000 minimum",
                    "subline": "B1 (XSP put spread) and B2 (1x MES) require >= $5,000 for disciplined crisis sizing",
                    "action_needed": False,
                    "detail_kind": "vix_curl",
                    "details": snap,
                },
                vix_now,
            )
        b1_st = str(snap["b1"]["status"])
        b2_st = str(snap["b2"]["status"])
        active_entry = b1_st.startswith("ENTER") or b2_st.startswith("ENTER")
        armed = b1_st == "ARMED_WAIT_CURL" or b2_st == "ARMED_WAIT_CURL"
        if active_entry:
            badge, tone, status = "CURL TRIGGERED", "red", "ENTER_VIX_CURL"
            headline = f"VIX {vix_now:.1f} (Peak {snap['vix_5d_peak']:.1f}, -{snap['vix_curl_drop_pct']:.1f}%) → B1/B2 LIVE"
        elif armed:
            badge, tone, status = "ARMED · HIGH VIX", "amber", "ARMED_WAIT_CURL"
            headline = f"VIX {vix_now:.1f} (5d Peak {snap['vix_5d_peak']:.1f}) — waiting for -5% curl down"
        else:
            badge, tone, status = "CALM", "muted", "STAND_DOWN_CALM"
            headline = f"Calm regime: VIX {vix_now:.1f} (5d Peak {snap['vix_5d_peak']:.1f} < 25)"
        if snap.get("is_prolonged_bear"):
            subline = f"Prolonged Bear ({snap.get('days_since_126d_high', 0)}d off 126d high) — B1 cut to 0.5x BPR, B2 MES skipped"
        else:
            subline = "Acute panic handover on VIX >= 25 (B1 XSP Put Spread / B2 1x MES)"
        return (
            {
                "id": "vix_curl",
                "name": "VIX Panic Curl",
                "cadence": "Event · Crisis Handover",
                "status": status,
                "tone": tone,
                "badge": badge,
                "headline": headline,
                "subline": subline,
                "action_needed": active_entry,
                "detail_kind": "vix_curl",
                "details": snap,
            },
            vix_now,
        )
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        logger.warning("VIX Curl board evaluation failed: %s", exc)
        return (
            {
                "id": "vix_curl",
                "name": "VIX Panic Curl",
                "cadence": "Event · Crisis Handover",
                "status": "UNAVAILABLE",
                "tone": "muted",
                "badge": "SYNC NEEDED",
                "headline": "Click Sync to check ^VIX panic curl",
                "subline": str(exc)[:110],
                "action_needed": False,
                "detail_kind": "vix_curl",
                "details": {"error": str(exc)[:200]},
            },
            None,
        )


def _build_jdb_card(
    signals: Sequence[Mapping[str, Any]],
    macro: Mapping[str, Any],
    *,
    strategy_mode: str | None = None,
) -> StrategyCardDict:
    if strategy_mode in ("timeflies_only", "mean_reversion_only"):
        return {
            "id": "jdb",
            "name": "JDB Convexity",
            "cadence": "Weekly / Monthly · Core",
            "status": "INACTIVE",
            "tone": "muted",
            "badge": "OFF IN PROFILE",
            "headline": f"Disabled in {strategy_mode.replace('_', ' ')} profile",
            "subline": "Switch Active Sleeves in Settings to enable JDB Weekly/Monthly swings",
            "action_needed": False,
            "detail_kind": "filter",
            "details": {"entries": 0, "approaching": 0, "armed": 0, "sleeve": "jdb"},
        }
    jdb_sigs = [s for s in signals if s.get("sleeve") == "jdb" and s.get("state") not in ("FILLED", "DISMISSED", "INVALIDATED")]
    entries = [s for s in jdb_sigs if s.get("state") == "ENTRY_SIGNAL"]
    appr = [s for s in jdb_sigs if s.get("state") == "APPROACHING"]
    armed = [s for s in jdb_sigs if s.get("state") == "ARMED"]
    regime = str(macro.get("jdb_macro_verdict") or macro.get("regime_verdict") or "Synced")
    if entries:
        syms = ", ".join(str(s["symbol"]) for s in entries[:4])
        badge, tone, status = f"{len(entries)} READY", "green", "ENTRY_SIGNAL"
        headline = f"Actionable now: {syms}"
    elif appr:
        syms = ", ".join(str(s["symbol"]) for s in appr[:4])
        badge, tone, status = f"{len(appr)} NEAR", "amber", "APPROACHING"
        headline = f"Approaching trigger: {syms}"
    else:
        badge, tone, status = f"{len(armed)} ARMED" if armed else "QUIET", "muted", "ARMED"
        headline = f"Monitoring {len(armed)} higher-TF setups (>= 5x R/R)" if armed else "No active JDB triggers yet"
    return {
        "id": "jdb",
        "name": "JDB Convexity",
        "cadence": "Weekly / Monthly · Core",
        "status": status,
        "tone": tone,
        "badge": badge,
        "headline": headline,
        "subline": regime[:110],
        "action_needed": bool(entries or appr),
        "detail_kind": "filter",
        "details": {"entries": len(entries), "approaching": len(appr), "armed": len(armed), "sleeve": "jdb"},
    }


def _build_timeflies_card(
    signals: Sequence[Mapping[str, Any]],
    today: dt.date,
    *,
    account_usd: float = 20_000.0,
    strategy_mode: str | None = None,
    tf_open_count: int | None = None,
) -> StrategyCardDict:
    has_open_tf_pos = bool(tf_open_count and tf_open_count > 0)
    if strategy_mode in ("jdb_only", "mean_reversion_only") and not has_open_tf_pos:
        is_large = account_usd > BARBELL_MAX_ACCOUNT_USD
        headline = (
            "Pure JDB tier (TimeFlies disabled > $35k)"
            if is_large
            else f"Disabled in {strategy_mode.replace('_', ' ')} profile"
        )
        subline = (
            "Weekly butterflies are a small-account (<= $35k) theta bridge; large accounts use JDB + HAA + SPX Jade Lizard"
            if is_large
            else "Focused on JDB + HAA + event sleeves (re-enable via Settings → Active Sleeves)"
        )
        return {
            "id": "timeflies",
            "name": "TimeFlies Income",
            "cadence": "Weekly (Thu→Wed)",
            "status": "INACTIVE",
            "tone": "muted",
            "badge": "OFF IN PROFILE",
            "headline": headline,
            "subline": subline,
            "action_needed": False,
            "detail_kind": "filter",
            "details": {"sleeve": "timeflies", "count": 0},
        }
    tf_sigs = [s for s in signals if s.get("sleeve") == "timeflies" and s.get("state") not in ("DISMISSED",)]
    if not tf_sigs:
        if account_usd < MIN_TIMEFLIES_ACCOUNT_USD:
            return {
                "id": "timeflies",
                "name": "TimeFlies Income",
                "cadence": "Weekly (Thu→Wed)",
                "status": "UNDERFUNDED",
                "tone": "muted",
                "badge": "MIN $3K",
                "headline": f"Account (${account_usd:,.0f}) below $3,000 TimeFlies minimum",
                "subline": "1 lot of XSP 5-leg butterfly requires >= $3,000 cash sleeve",
                "action_needed": False,
                "detail_kind": "filter",
                "details": {"sleeve": "timeflies", "count": 0},
            }
        is_large = account_usd > BARBELL_MAX_ACCOUNT_USD
        headline = (
            "Pure JDB tier (TimeFlies disabled > $35k)"
            if is_large
            else f"Disabled in {(strategy_mode or 'current').replace('_', ' ')} profile"
        )
        subline = (
            "Weekly butterflies are a small-account (<= $35k) theta bridge; large accounts use JDB + HAA + SPX Jade Lizard"
            if is_large
            else "Switch Active Sleeves in Settings to enable weekly theta income"
        )
        return {
            "id": "timeflies",
            "name": "TimeFlies Income",
            "cadence": "Weekly (Thu→Wed)",
            "status": "INACTIVE",
            "tone": "muted",
            "badge": "OFF IN PROFILE",
            "headline": headline,
            "subline": subline,
            "action_needed": False,
            "detail_kind": "filter",
            "details": {"sleeve": "timeflies", "count": 0},
        }
    s = tf_sigs[0]
    st = str(s.get("state") or "ARMED")
    pl = s.get("payload") or {}
    sym = str(s.get("symbol") or "XSP")
    iv_txt = f"IV {pl['atm_iv_pct']}%" if pl.get("atm_iv_pct") is not None else ""
    vrp_txt = f"VRP {float(pl['vrp_pts']):+.1f}" if pl.get("vrp_pts") is not None else ""
    metrics = " · ".join(x for x in (sym, iv_txt, vrp_txt) if x)
    has_open_tf = (tf_open_count > 0) if tf_open_count is not None else (st == "FILLED")
    card_status = st
    if has_open_tf:
        badge, tone, action = "OPEN TRADE", "green", False
        headline = f"{metrics} · Position logged (manage to Wed 2 DTE)"
        card_status = "FILLED"
    elif st == "FILLED":
        badge, tone, action = "CYCLE DONE", "muted", False
        headline = f"{metrics} · This week's cycle closed — next window Thu"
        card_status = "CYCLE_DONE"
    elif st == "ENTRY_SIGNAL":
        badge, tone, action = "ENTER THU", "green", True
        headline = f"{metrics} · Entry window OPEN"
    elif st in ("BLOCKED_NEG_VRP", "BLOCKED_IV_CAP", "INVALIDATED"):
        badge, tone, action = "STAND DOWN", "red", False
        headline = f"{metrics} · Blocked by VRP/IV guard"
    else:
        badge, tone, action = ("THU CHECK" if today.weekday() == 3 else "WAIT THU"), ("amber" if today.weekday() == 3 else "muted"), False
        headline = f"{metrics} · Next entry window Thursday"
    return {
        "id": "timeflies",
        "name": "TimeFlies Income",
        "cadence": "Weekly (Thu→Wed)",
        "status": card_status,
        "tone": tone,
        "badge": badge,
        "headline": headline,
        "subline": str(s.get("wait_note") or s.get("execution_summary") or "")[:110],
        "action_needed": action,
        "detail_kind": "filter",
        "details": {"sleeve": "timeflies", "signal_key": s.get("signal_key"), "state": card_status},
    }


def _build_mr_card(
    signals: Sequence[Mapping[str, Any]],
    *,
    enable_mr: bool = True,
) -> StrategyCardDict:
    if not enable_mr:
        return {
            "id": "mean_reversion",
            "name": "Connors RSI(2)+IBS",
            "cadence": "Daily EOD · 2-Day Dip",
            "status": "INACTIVE",
            "tone": "muted",
            "badge": "OFF IN PROFILE",
            "headline": "Disabled in current profile",
            "subline": "Check '2-Day Dip Overlay (Connors RSI(2)+IBS)' in Settings to enable daily dip scanning",
            "action_needed": False,
            "detail_kind": "filter",
            "details": {"sleeve": "mean_reversion", "entries": 0, "approaching": 0, "armed": 0},
        }
    mr_sigs = [s for s in signals if s.get("sleeve") == "mean_reversion" and s.get("state") not in ("FILLED", "DISMISSED", "INVALIDATED")]
    entries = [s for s in mr_sigs if s.get("state") == "ENTRY_SIGNAL"]
    appr = [s for s in mr_sigs if s.get("state") == "APPROACHING"]
    if entries:
        syms = ", ".join(str(s["symbol"]) for s in entries[:3])
        badge, tone, status = f"{len(entries)} DIP BUY", "green", "ENTRY_SIGNAL"
        headline = f"Oversold dip ready: {syms}"
    elif appr:
        syms = ", ".join(str(s["symbol"]) for s in appr[:3])
        badge, tone, status = f"{len(appr)} WATCH", "amber", "APPROACHING"
        headline = f"Approaching RSI(2)<10 & IBS<0.25: {syms}"
    else:
        badge, tone, status = "CALM", "muted", "ARMED"
        headline = f"Monitoring {len(mr_sigs)} micro futures (SPY/DIA/GLD/QQQ/IWM)" if mr_sigs else "No oversold dips today"
    return {
        "id": "mean_reversion",
        "name": "Connors RSI(2)+IBS",
        "cadence": "Daily EOD · 2-Day Dip",
        "status": status,
        "tone": tone,
        "badge": badge,
        "headline": headline,
        "subline": "Bull-market dip overlay (Close > SMA200, RSI(2) < 10, IBS < 0.25)",
        "action_needed": bool(entries or appr),
        "detail_kind": "filter",
        "details": {"sleeve": "mean_reversion", "entries": len(entries), "approaching": len(appr), "armed": len(mr_sigs)},
    }


def build_todays_playbook(
    today: dt.date,
    cards: Sequence[StrategyCardDict],
    vix_close: float | None,
) -> tuple[str, list[PlaybookStepDict]]:
    """Build a concise, calendar-aware Playbook headline and step pills for Today."""
    steps: list[PlaybookStepDict] = []
    by_id = {c["id"]: c for c in cards}

    if vix_close is not None and vix_close >= 25.0:
        steps.append(
            {
                "kind": "vix_curl",
                "label": f"High-Vol Regime (VIX {vix_close:.1f})",
                "detail": "TimeFlies stands down; watch VIX Panic Curl & High-IV Jade Lizard.",
                "priority": "high",
            }
        )

    haa = by_id.get("haa")
    if haa and haa["action_needed"]:
        steps.append(
            {
                "kind": "haa",
                "label": "Month-End HAA Rebalance",
                "detail": haa["headline"],
                "priority": "high",
            }
        )

    wd = today.weekday()
    tf_card = by_id.get("timeflies")
    tf_active = bool(tf_card and tf_card["status"] not in ("INACTIVE", "UNDERFUNDED"))
    if wd == 3 and tf_active:
        steps.append(
            {
                "kind": "timeflies",
                "label": "Thursday · TimeFlies Window",
                "detail": "Check VRP >= 0 & IV cap (15:30–22:00 CET) for weekly XSP/RUT entry.",
                "priority": "normal",
            }
        )
    elif wd in (4, 5, 6):
        steps.append(
            {
                "kind": "jdb",
                "label": "Friday / Weekend · JDB Weekly Review",
                "detail": "Review closed weekly bars for Tier 1/2 >= 5x R/R setups.",
                "priority": "normal",
            }
        )
    else:
        steps.append(
            {
                "kind": "mean_reversion",
                "label": f"{today.strftime('%A')} · Daily Dip & Exit Watch",
                "detail": "Check open stops/TP50 intraday and Connors RSI(2)+IBS near 21:55 CET.",
                "priority": "normal",
            }
        )

    active_names = [c["name"] for c in cards if c["action_needed"]]
    eligible_count = sum(1 for c in cards if c["status"] not in ("INACTIVE", "UNDERFUNDED"))
    scope_txt = "All 6 strategies assessed" if eligible_count == len(cards) else f"{eligible_count} of {len(cards)} strategies active for this account tier"
    if active_names:
        singular = len(active_names) == 1
        headline = f"{len(active_names)} strateg{'y needs' if singular else 'ies need'} attention today: {', '.join(active_names)}"
    else:
        headline = f"{today.strftime('%A, %b %d')} — {scope_txt} · Calm day, no immediate orders required"
    return headline, steps


def _extract_profile_flags(capital: Mapping[str, Any] | None) -> tuple[str | None, bool]:
    if not isinstance(capital, Mapping):
        return None, True
    sm_raw = capital.get("strategy_mode")
    strategy_mode = str(sm_raw) if sm_raw else None
    if strategy_mode == "mean_reversion_only":
        return strategy_mode, True
    en = capital.get("enable_mean_reversion")
    enable_mr = True if en is None else bool(en)
    return strategy_mode, enable_mr


def build_strategy_board(
    signals: Sequence[Mapping[str, Any]],
    macro: Mapping[str, Any],
    cache_dir: Path,
    account_usd: float,
    settings: Mapping[str, Any] | None = None,
    *,
    today: dt.date | None = None,
    refresh_cache: bool = False,
    max_cache_age_hours: float | None = 20.0,
    capital: Mapping[str, Any] | None = None,
) -> StrategyBoardDict:
    """Assess all 6 strategies in one unified snapshot for the Web Desk `Today` tab."""
    ref_day = today or dt.date.today()
    norm = normalize_board_settings(settings, fallback_account_usd=account_usd)
    strategy_mode, enable_mr = _extract_profile_flags(capital)

    haa_card = _eval_haa_card(
        cache_dir, norm, ref_day, refresh_cache=refresh_cache, max_cache_age_hours=max_cache_age_hours
    )
    jdb_card = _build_jdb_card(signals, macro, strategy_mode=strategy_mode)
    tf_card = _build_timeflies_card(signals, ref_day, account_usd=account_usd, strategy_mode=strategy_mode)
    mr_card = _build_mr_card(signals, enable_mr=enable_mr)
    jl_card = _eval_jade_lizard_card(
        cache_dir, norm, account_usd, refresh_cache=refresh_cache, max_cache_age_hours=max_cache_age_hours
    )
    vc_card, vix_close = _eval_vix_curl_card(
        cache_dir, account_usd, refresh_cache=refresh_cache, max_cache_age_hours=max_cache_age_hours
    )

    cards: list[StrategyCardDict] = [haa_card, jdb_card, tf_card, mr_card, jl_card, vc_card]
    playbook_headline, playbook_steps = build_todays_playbook(ref_day, cards, vix_close)
    action_count = sum(1 for c in cards if c["action_needed"])
    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "as_of": ref_day.isoformat(),
        "playbook_headline": playbook_headline,
        "playbook_steps": playbook_steps,
        "action_count": action_count,
        "settings": norm,
        "cards": cards,
    }


def hydrate_board_with_live_signals(
    stored_board: Mapping[str, Any] | None,
    signals: Sequence[Mapping[str, Any]],
    macro: Mapping[str, Any],
    settings_raw: Mapping[str, Any] | None,
    account_usd: float,
    *,
    today: dt.date | None = None,
    capital: Mapping[str, Any] | None = None,
    tf_open_count: int | None = None,
) -> StrategyBoardDict:
    """Refresh JDB / TimeFlies / MR cards from live SQLite signals while keeping cached HAA / JL / VIX Curl cards."""
    ref_day = today or dt.date.today()
    norm = normalize_board_settings(settings_raw, fallback_account_usd=account_usd)
    strategy_mode, enable_mr = _extract_profile_flags(capital)
    stored_cards: dict[str, StrategyCardDict] = {}
    if isinstance(stored_board, Mapping) and isinstance(stored_board.get("cards"), list):
        for c in stored_board["cards"]:
            if isinstance(c, Mapping) and c.get("id"):
                stored_cards[str(c["id"])] = cast(StrategyCardDict, dict(c))

    def _placeholder(cid: str, name: str, cadence: str, detail_kind: str) -> StrategyCardDict:
        return {
            "id": cid,
            "name": name,
            "cadence": cadence,
            "status": "UNAVAILABLE",
            "tone": "muted",
            "badge": "SYNC NEEDED",
            "headline": f"Click Sync to assess {name}",
            "subline": "Uses cached Yahoo bars — no extra API keys required",
            "action_needed": False,
            "detail_kind": detail_kind,
            "details": {},
        }

    haa_card = stored_cards.get("haa") or _placeholder("haa", "HAA Collateral", "Monthly · Base (USD + PLN)", "haa")
    jdb_card = _build_jdb_card(signals, macro, strategy_mode=strategy_mode)
    tf_card = _build_timeflies_card(
        signals, ref_day, account_usd=account_usd, strategy_mode=strategy_mode, tf_open_count=tf_open_count
    )
    mr_card = _build_mr_card(signals, enable_mr=enable_mr)
    jl_card = stored_cards.get("jade_lizard") or _placeholder("jade_lizard", "Jade Lizard", "21→7 DTE · Credit", "jade_lizard")
    vc_card = stored_cards.get("vix_curl") or _placeholder("vix_curl", "VIX Panic Curl", "Event · Crisis Handover", "vix_curl")
    if vc_card.get("status") == "STAND_DOWN_CALM" and vc_card.get("badge") == "DORMANT":
        vc_card["badge"] = "CALM"

    vix_close: float | None = None
    vc_det = vc_card.get("details")
    if isinstance(vc_det, Mapping) and vc_det.get("vix_close") is not None:
        try:
            vix_close = float(vc_det["vix_close"])
        except (TypeError, ValueError):
            vix_close = None

    cards: list[StrategyCardDict] = [haa_card, jdb_card, tf_card, mr_card, jl_card, vc_card]
    playbook_headline, playbook_steps = build_todays_playbook(ref_day, cards, vix_close)
    action_count = sum(1 for c in cards if c["action_needed"])
    gen_at = str(stored_board.get("generated_at") or "") if isinstance(stored_board, Mapping) else ""
    return {
        "generated_at": gen_at or dt.datetime.now().isoformat(timespec="seconds"),
        "as_of": ref_day.isoformat(),
        "playbook_headline": playbook_headline,
        "playbook_steps": playbook_steps,
        "action_count": action_count,
        "settings": norm,
        "cards": cards,
    }
