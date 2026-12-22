#!/usr/bin/env python3
"""
JDB (@JDB_trading) Unified Backtest & Live Ticker Proposal Advisor.

Brings together all research, validated risk controls, and multi-timeframe scanners:
  1. Macro & Leader Regime Dashboard (QQQ / SPY / SOXX vs Weekly EMA20/EMA50/SMA200 + breadth).
  2. Validated Portfolio Backtest Context (Max 2/Category + QQQ<EMA20 short gate + historical
     per-ticker JDB track record).
  3. Three-Tier Live Ticker Proposal Engine across the 50-ticker watchlist (Weekly 15y + Monthly 30y):
       - TIER 1 (ACTIONABLE NOW): Freshly triggered setups (last 4 bars) still near entry,
         passing JDB's >=1:5 R/R gate, macro regime filter, and sector-correlation cap.
       - TIER 2 (ARMED LIMIT ORDERS): Component 2 50%-61.8% retracement shorts with exact
         limit entry, 69.44% stop, MA200 target, K1/K2/K3 option strikes, and position sizing.
       - TIER 3 (EARLY RADAR): Tickers building long Dominant-MA streaks (>=60 bull / >=35 bear)
         within 4% of EMA20/SMA20 or approaching Weekly/Monthly Bollinger extremes.
  4. Outputs a clean terminal report plus optional Markdown & JSON action plans.

Usage:
  python src/jdb_advisor.py
  python src/jdb_advisor.py --account 100000 --risk 0.01 --refresh-cache
  python src/jdb_advisor.py --md-out out/jdb_action_plan.md --json-out out/jdb_action_plan.json
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any, Literal

from options_lab.core.data import Bar
from options_lab.core.instruments import (
    InstrumentMode,
    build_futures_proposal,
    build_jdb_original_proposal,
    build_vertical_spread_proposal,
    format_execution_cell,
    quote_price_to_usd_multiplier,
)
from options_lab.strategies.jdb.backtest import (
    Component2State,
    JDBBacktester,
    StrategyConfig,
    measure_ma_streak,
)
from options_lab.strategies.jdb.portfolio import (
    JDBPortfolioBacktester,
    PortfolioConfig,
    fetch_watchlist_bars,
    generate_synthetic_multi_ticker_bars,
    load_watchlist_metadata,
)


@dataclasses.dataclass
class AdvisorConfig:
    account_size: float = 100_000.0
    risk_per_trade: float = 0.01
    min_rr: float = 5.0
    max_per_category: int = 2
    short_regime_ticker: str = "QQQ"
    short_regime_ma: Literal["EMA20", "SMA20", "EMA50", "SMA50"] = "EMA20"
    recent_bars_weekly: int = 4
    recent_bars_monthly: int = 2
    max_entry_drift_pct: float = 0.08     # Warn/demote if price already moved >8% past trigger toward target
    opt_spread_stress: float = 0.15       # Validated realistic half-spread for stressed CC metrics
    iv_mult_stress: float = 1.15          # Validated realistic put-skew IV multiplier
    instrument_mode: InstrumentMode = "both"  # auto, options, mes, emini, both, or jdb_original
    eu_options_only: bool = True          # European trader mode: no stock shorting; auto-False when instrument_mode=="jdb_original"
    spread_maturity_years: float = 0.5    # Default 6-month (180 DTE) vertical option spread maturity
    original_option_maturity_years: float = 1.0  # Default 12-month (365 DTE) OTM option ladder for jdb_original mode
    spread_half_spread_pct: float = 0.05  # Conservative 5% half-spread slippage per leg on liquid spreads
    futures_max_margin_pct: float = 0.30  # Max 30% of JDB sleeve allocated to initial/maint margin on any 1 futures trade
    risk_free_rate: float = 0.04


# CME_FUTURES_SPECS, build_futures_proposal, build_vertical_spread_proposal, and
# format_execution_cell are cleanly shared in options_lab.core.instruments.


def _instrument_guidance(
    direction: str, rvol: float, low_iv_regime: bool, pct_from_entry: float, eu_options_only: bool = True
) -> str:
    """Apply Validation 2 & 5 + EU trader rules (no short stock) to recommend execution vehicle."""
    if direction == "long":
        if eu_options_only:
            return "EU Options: Bull Call Debit Spread (defined risk, avoids US ETF PRIIPs block) or UCITS ETF / direct stock"
        if rvol >= 0.45:
            return "Cake (2/3) + 6-12M Call Ladder (1/3) — high vol favors options cushion"
        return "Linear Stocks/ETF (or 2/3 Cake + 1/3 6-12M Call Ladder if liquid)"
    # Short setups
    if pct_from_entry < -4.0:
        return "EU Bear Put Spread ONLY on bounce (price already below entry -> elevated IV; never chase naked puts)"
    if eu_options_only:
        return "EU Bear Put Debit Spread (no short stock needed; short leg finances put skew & caps loss at debit; verify via jdb_options_check.py)"
    if rvol >= 0.45:
        return "Options-Only / Vertical Put Spreads (high gap risk; avoid linear short stops)"
    if low_iv_regime:
        return "2/3 Linear Short + 1/3 Put Spread/Ladder (verify <5% half-spread & >=5x R/R via jdb_options_check.py)"
    return "Linear Short with strict stop OR Put Spread (avoid naked high-IV puts)"


def _compute_sizing(
    account: float,
    risk_pct: float,
    entry: float,
    stop: float,
    target: float,
    direction: Literal["long", "short"],
    max_notional_pct: float = 0.50,
    symbol: str = "",
) -> dict[str, Any]:
    risk_usd = account * risk_pct
    px_usd_mult = quote_price_to_usd_multiplier(symbol)
    entry_usd = entry * px_usd_mult
    stop_dist_usd = abs(entry - stop) * px_usd_mult
    if stop_dist_usd <= 0 or entry_usd <= 0:
        return {}
    raw_linear_units = risk_usd / stop_dist_usd
    max_units = (account * max_notional_pct) / entry_usd
    linear_units = min(raw_linear_units, max_units)
    cake_units = min((risk_usd * (2.0 / 3.0)) / stop_dist_usd, max_units)
    cherry_budget = risk_usd * (1.0 / 3.0)
    dist = abs(target - entry)
    sign = 1.0 if direction == "long" else -1.0
    strikes = [
        round(max(entry * 0.10, entry + sign * 0.50 * dist), 2),
        round(max(entry * 0.10, entry + sign * 0.75 * dist), 2),
        round(max(entry * 0.10, entry + sign * 1.00 * dist), 2),
    ]
    return {
        "risk_usd": round(risk_usd, 2),
        "linear_only_shares": round(linear_units, 1),
        "linear_notional_usd": round(linear_units * entry_usd, 2),
        "cake_shares_2_3": round(cake_units, 1),
        "cherry_budget_1_3_usd": round(cherry_budget, 2),
        "suggested_strikes_K1_K2_K3": strikes,
    }


def analyze_macro_regime(
    bars_weekly: dict[str, list[Bar]],
    cat_map: dict[str, str],
    acfg: AdvisorConfig,
) -> dict[str, Any]:
    """Compute strictly causal current macro & breadth status across the watchlist."""
    ref_summary: dict[str, dict[str, Any]] = {}
    above_ema20 = 0
    above_ma200 = 0
    semi_below_ema20 = 0
    semi_total = 0
    latest_date: dt.date | None = None

    for sym, bars in bars_weekly.items():
        if len(bars) < 205:
            continue
        eng = JDBBacktester(bars, "W", StrategyConfig(), ticker=sym)
        t = len(bars) - 1
        close = eng.closes[t]
        ema20 = eng.mas["EMA20"][t]
        ema50 = eng.mas["EMA50"][t]
        sma200 = eng.mas["SMA200"][t]
        if latest_date is None or bars[t].date > latest_date:
            latest_date = bars[t].date
        if ema20 is not None and close > ema20:
            above_ema20 += 1
        if sma200 is not None and close > sma200:
            above_ma200 += 1
        if cat_map.get(sym) == "Semiconductors_AI" and ema20 is not None:
            semi_total += 1
            if close < ema20:
                semi_below_ema20 += 1
        if sym in ("SPY", "QQQ", "SOXX", "IWM", "TLT", "GLD", acfg.short_regime_ticker):
            ref_summary[sym] = {
                "date": bars[t].date.isoformat(),
                "close": round(close, 2),
                "ema20": round(ema20, 2) if ema20 else None,
                "ema50": round(ema50, 2) if ema50 else None,
                "sma200": round(sma200, 2) if sma200 else None,
                "below_ema20": bool(ema20 is not None and close < ema20),
                "below_ema50": bool(ema50 is not None and close < ema50),
                "realized_vol_pct": round(eng.rvol[t] * 100.0, 1),
            }

    total_warm = sum(1 for b in bars_weekly.values() if len(b) >= 205)
    reg_info = ref_summary.get(acfg.short_regime_ticker, {})
    ma_key = "below_ema50" if "50" in acfg.short_regime_ma else "below_ema20"
    shorts_allowed = bool(reg_info.get(ma_key, False))

    return {
        "as_of": latest_date.isoformat() if latest_date else None,
        "warm_tickers": total_warm,
        "pct_above_weekly_ema20": round(above_ema20 / total_warm * 100.0, 1) if total_warm else 0.0,
        "pct_above_weekly_ma200": round(above_ma200 / total_warm * 100.0, 1) if total_warm else 0.0,
        "semis_below_weekly_ema20": f"{semi_below_ema20}/{semi_total}",
        "short_regime_rule": f"{acfg.short_regime_ticker} < Weekly {acfg.short_regime_ma}",
        "shorts_allowed": shorts_allowed,
        "regime_verdict": (
            "DEFENSIVE / SHORTS ACTIVE (Leader/Index below weekly regime MA — C2/C3-C4 shorts & selective C1/C3 longs active)"
            if shorts_allowed
            else "BULL TREND / LONG-ONLY BIAS (Index above weekly regime MA — skip mechanical shorts; focus on C3/C1 longs)"
        ),
        "benchmarks": ref_summary,
    }


def _scan_timeframe(
    bars_map: dict[str, list[Bar]],
    timeframe: Literal["W", "M"],
    cat_map: dict[str, str],
    hist_by_ticker: dict[str, dict[str, Any]],
    shorts_allowed: bool,
    acfg: AdvisorConfig,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Scan all tickers on one timeframe into Tier 1 (Actionable), Tier 2 (Armed C2), Tier 3 (Radar)."""
    lookback = acfg.recent_bars_weekly if timeframe == "W" else acfg.recent_bars_monthly
    scfg = StrategyConfig(min_rr=acfg.min_rr, use_cake_cherry=False)
    tier1: list[dict[str, Any]] = []
    tier2: list[dict[str, Any]] = []
    tier3: list[dict[str, Any]] = []

    for sym, bars in bars_map.items():
        if len(bars) < 206:
            continue
        eng = JDBBacktester(bars, timeframe, scfg, ticker=sym)
        c2 = Component2State()
        recent_sigs = []
        last_t = len(bars) - 1
        cutoff = max(0, last_t - lookback + 1)

        for t in range(len(bars)):
            sigs = eng.evaluate_bar_signals(t, c2)
            if t >= cutoff:
                recent_sigs.extend(sigs)

        last_bar = bars[last_t]
        last_close = last_bar.close
        rvol = eng.rvol[last_t]
        cat = cat_map.get(sym, "Uncategorized")
        hist = hist_by_ticker.get(sym, {})
        hist_avg_r = hist.get("avg_r")
        hist_trades = hist.get("trades", 0)

        # --- TIER 1: Recent triggered signals (excluding weak mechanical C1_MA_BREAK_SHORT) ---
        for sig in recent_sigs:
            if sig.component == "C1_MA_BREAK_SHORT":
                # Validated finding: use C1 short breaks to arm C2, do not chase C1 short candle
                continue
            if timeframe == "M" and sig.direction == "short":
                # Validated finding: Monthly is best for Long setups (C3_BB_BULL_LONG / C1_MA_BREAK_LONG)
                continue
            if sig.direction == "short" and not shorts_allowed:
                continue

            # Check if stop has already been breached since signal bar
            subsequent = bars[sig.bar_idx + 1 :]
            effective_stop = sig.stop_price
            extra_tags = list(sig.confluence_tags)
            if sig.direction == "long":
                invalidated = any(b.low <= sig.stop_price for b in subsequent)
                pct_from_entry = (last_close / sig.entry_price - 1.0) * 100.0
                live_rr = (sig.target_price - last_close) / max(1e-6, last_close - effective_stop) if last_close > effective_stop else 0.0
            else:
                if sig.component == "C2_FIB50_SHORT" and sig.stop_price > sig.entry_price:
                    # C2 Golden Pocket (50%-61.8%) rule:
                    # - Any weekly CLOSE >= 69.44% stop strictly invalidates the setup.
                    # - A minor intra-week stop-hunt wick (<= 2.0% overshoot) that rejects and CLOSES back
                    #   inside the 50%-61.8% Golden Pocket remains valid with stop re-anchored above the wick.
                    fib_span_ratio = max(1e-6, scfg.retracement_stop_fib - scfg.retracement_entry_fib)
                    fib_618 = sig.entry_price + ((0.618 - scfg.retracement_entry_fib) / fib_span_ratio) * (sig.stop_price - sig.entry_price)
                    closed_above_stop = any(b.close >= sig.stop_price for b in subsequent)
                    max_sub_high = max((b.high for b in subsequent), default=sig.entry_price)
                    wick_overshoot = ((max_sub_high / sig.stop_price) - 1.0) if max_sub_high > sig.stop_price else 0.0
                    if closed_above_stop or wick_overshoot > 0.02:
                        invalidated = True
                    elif max_sub_high > sig.stop_price:
                        if last_close <= fib_618:
                            invalidated = False
                            effective_stop = round(max(sig.stop_price, max_sub_high * 1.005), 2)
                            extra_tags.append(f"C2_GOLDEN_POCKET_WICK_REJECTED(H={max_sub_high:.2f}<=61.8%:{fib_618:.2f})")
                        else:
                            invalidated = True
                    else:
                        invalidated = False
                else:
                    invalidated = any(b.high >= sig.stop_price for b in subsequent)
                pct_from_entry = (last_close / sig.entry_price - 1.0) * 100.0
                live_rr = (last_close - sig.target_price) / max(1e-6, effective_stop - last_close) if effective_stop > last_close else 0.0

            if invalidated or live_rr < 2.5:
                continue

            # Conviction score (0-100) grounded in validated component hierarchy + confluence + R/R + history
            comp_base = {
                "C3_BB_BULL_LONG": 68,
                "C1_MA_BREAK_LONG": 72,
                "C2_FIB50_SHORT": 65,
                "C3_C4_TOP_SHORT": 55,
            }.get(sig.component, 50)
            score = comp_base
            score += min(15, int(live_rr * 1.5))
            if any("C4_" in tag for tag in sig.confluence_tags):
                score += 8
            if timeframe == "M" and sig.direction == "long":
                score += 10
            if abs(pct_from_entry) <= 3.0:
                score += 6
            elif abs(pct_from_entry) > acfg.max_entry_drift_pct * 100.0:
                score -= 10
            if hist_avg_r is not None and hist_trades >= 3:
                score += 6 if hist_avg_r >= 0.3 else (-6 if hist_avg_r < -0.3 else 0)
            score = max(1, min(100, score))

            tier1.append(
                {
                    "ticker": sym,
                    "category": cat,
                    "timeframe": timeframe,
                    "component": sig.component,
                    "direction": sig.direction,
                    "signal_date": sig.date.isoformat(),
                    "as_of": last_bar.date.isoformat(),
                    "score": score,
                    "signal_entry": round(sig.entry_price, 2),
                    "last_close": round(last_close, 2),
                    "pct_from_entry": round(pct_from_entry, 2),
                    "stop": round(effective_stop, 2),
                    "target": round(sig.target_price, 2),
                    "signal_rr": round(sig.rr_ratio, 2),
                    "live_rr_at_close": round(live_rr, 2),
                    "realized_vol_pct": round(rvol * 100.0, 1),
                    "tags": extra_tags,
                    "hist_jdb_record": f"{hist_trades} trades, AvgR={hist_avg_r:+.2f}R" if hist_trades else "no prior trades",
                    "sizing": _compute_sizing(
                        acfg.account_size, acfg.risk_per_trade, last_close, effective_stop, sig.target_price, sig.direction, symbol=sym
                    ),
                    "option_spread": build_vertical_spread_proposal(
                        sig.direction, last_close, sig.target_price, rvol, acfg.account_size * acfg.risk_per_trade, acfg
                    ),
                    "futures_proposal": build_futures_proposal(
                        sym, sig.direction, last_close, effective_stop, sig.target_price,
                        acfg.account_size, acfg.account_size * acfg.risk_per_trade, acfg,
                    ),
                    "jdb_original_proposal": build_jdb_original_proposal(
                        sig.direction, last_close, effective_stop, sig.target_price, rvol,
                        acfg.account_size, acfg.account_size * acfg.risk_per_trade, acfg, symbol=sym,
                    ),
                    "execution_guidance": _instrument_guidance(
                        sig.direction, rvol, sig.low_iv_regime, pct_from_entry,
                        eu_options_only=(acfg.eu_options_only and acfg.instrument_mode != "jdb_original"),
                    ),
                }
            )

        # --- TIER 2: Currently Armed C2 50%-61.8% Retracement Limit Orders (Weekly only) ---
        if timeframe == "W" and shorts_allowed and c2.armed and eng.mas["SMA200"][last_t] is not None:
            ma200 = eng.mas["SMA200"][last_t]
            assert ma200 is not None
            fib_range = c2.peak_high - c2.trough_low
            if fib_range > 0:
                entry_50 = c2.trough_low + scfg.retracement_entry_fib * fib_range
                entry_618 = c2.trough_low + 0.618 * fib_range
                stop_70 = c2.trough_low + scfg.retracement_stop_fib * fib_range
                ref_entry = last_close if (entry_50 <= last_close <= entry_618) else entry_50
                stop_dist_pct = (stop_70 - ref_entry) / ref_entry if ref_entry > 0 else 0.0
                if ma200 < entry_50 < stop_70 and last_close <= entry_618 and last_close < stop_70 and stop_dist_pct >= scfg.min_stop_dist_pct:
                    rr = (ref_entry - ma200) / (stop_70 - ref_entry)
                    bounce_needed_pct = ((entry_50 / last_close) - 1.0) * 100.0
                    in_golden_pocket = entry_50 <= last_close <= entry_618
                    if rr >= acfg.min_rr:
                        score = 62 + min(18, int(rr * 2.0))
                        if in_golden_pocket or (0.0 <= bounce_needed_pct <= 10.0):
                            score += 10  # Inside 50%-61.8% Golden Pocket or near 50% trigger zone
                        if c2.reason == "pointed_roof_blowoff":
                            score += 5
                        if hist_avg_r is not None and hist_trades >= 3:
                            score += 5 if hist_avg_r >= 0.3 else (-5 if hist_avg_r < -0.3 else 0)
                        score = max(1, min(100, score))
                        tier2.append(
                            {
                                "ticker": sym,
                                "category": cat,
                                "timeframe": "W",
                                "component": "C2_FIB50_SHORT (ARMED LIMIT)",
                                "direction": "short",
                                "as_of": last_bar.date.isoformat(),
                                "score": score,
                                "trigger_reason": c2.reason,
                                "last_close": round(last_close, 2),
                                "limit_entry_50": round(entry_50, 2),
                                "limit_entry_618": round(entry_618, 2),
                                "in_golden_pocket": in_golden_pocket,
                                "bounce_needed_pct": round(bounce_needed_pct, 1),
                                "stop_70": round(stop_70, 2),
                                "target_ma200": round(ma200, 2),
                                "expected_rr": round(rr, 2),
                                "realized_vol_pct": round(rvol * 100.0, 1),
                                "hist_jdb_record": f"{hist_trades} trades, AvgR={hist_avg_r:+.2f}R" if hist_trades else "no prior trades",
                                "sizing": _compute_sizing(
                                    acfg.account_size, acfg.risk_per_trade, ref_entry, stop_70, ma200, "short", symbol=sym
                                ),
                                "option_spread": build_vertical_spread_proposal(
                                    "short", ref_entry, ma200, rvol, acfg.account_size * acfg.risk_per_trade, acfg
                                ),
                                "futures_proposal": build_futures_proposal(
                                    sym, "short", ref_entry, stop_70, ma200,
                                    acfg.account_size, acfg.account_size * acfg.risk_per_trade, acfg,
                                ),
                                "jdb_original_proposal": build_jdb_original_proposal(
                                    "short", entry_50, stop_70, ma200, rvol,
                                    acfg.account_size, acfg.account_size * acfg.risk_per_trade, acfg, symbol=sym,
                                ),
                                "execution_guidance": (
                                    "Original JDB Cake+Cherry: When price bounces to 50% Entry (low IV), short 2/3 Cake shares (SL @ 69.44%, close @ K1) + buy 1/3 Cherry 3-strike OTM Put Ladder K1/K2/K3 (verify live Ask via `python run.py options-check`)"
                                    if acfg.instrument_mode == "jdb_original"
                                    else "EU Mode: When price bounces to 50% Entry (low IV), enter Bear Put Debit Spread or CME Micro Future (verify live Bid/Ask via `python run.py options-check --mode spread`)"
                                ),
                            }
                        )

        # --- TIER 3: Early Crossroads Radar (Approaching C1 Dominant-MA break or C3 BB touch) ---
        # 3a. Bearish-streak tickers close to breaking ABOVE dominant MA (e.g. $TLT-style C1 Long setup)
        for ma_name in ("EMA20", "SMA20"):
            ma_val = eng.mas[ma_name][last_t]
            if ma_val is None or ma_val <= 0:
                continue
            bear_streak, _ = measure_ma_streak(eng.closes, eng.mas[ma_name], last_t, "below", 1, 0.03)
            bull_streak, _ = measure_ma_streak(eng.closes, eng.mas[ma_name], last_t, "above", 1, 0.03)
            dist_pct = (last_close / ma_val - 1.0) * 100.0
            if bear_streak >= 30 and -5.0 <= dist_pct <= 0.0:
                tier3.append(
                    {
                        "ticker": sym,
                        "category": cat,
                        "timeframe": timeframe,
                        "radar_type": "APPROACHING_C1_LONG_BREAKOUT",
                        "as_of": last_bar.date.isoformat(),
                        "last_close": round(last_close, 2),
                        "key_level": round(ma_val, 2),
                        "level_name": ma_name,
                        "distance_pct": round(dist_pct, 2),
                        "streak_bars": bear_streak,
                        "note": f"{bear_streak} {timeframe} bars below {ma_name}; close above {ma_val:.2f} triggers C1 Long toward MA200",
                    }
                )
                break
            if bull_streak >= 55 and 0.0 <= dist_pct <= 4.0:
                tier3.append(
                    {
                        "ticker": sym,
                        "category": cat,
                        "timeframe": timeframe,
                        "radar_type": "APPROACHING_C1_SHORT_BREAKDOWN",
                        "as_of": last_bar.date.isoformat(),
                        "last_close": round(last_close, 2),
                        "key_level": round(ma_val, 2),
                        "level_name": ma_name,
                        "distance_pct": round(dist_pct, 2),
                        "streak_bars": bull_streak,
                        "note": f"{bull_streak} {timeframe} bars above {ma_name}; break below {ma_val:.2f} arms C2 retracement short",
                    }
                )
                break

        # 3b. Bull-trend tickers approaching lower Bollinger Band (C3 Long radar)
        bb_l = eng.bb_lower[last_t]
        bb_m = eng.bb_mid[last_t]
        bb_m_prev = eng.bb_mid[last_t - 4] if last_t >= 4 else None
        sma200 = eng.mas["SMA200"][last_t]
        if None not in (bb_l, bb_m, bb_m_prev, sma200):
            assert bb_l is not None and bb_m is not None and bb_m_prev is not None and sma200 is not None
            dist_bbl_pct = (last_close / bb_l - 1.0) * 100.0
            if last_close > sma200 and bb_m > bb_m_prev and 0.0 <= dist_bbl_pct <= 3.0:
                tier3.append(
                    {
                        "ticker": sym,
                        "category": cat,
                        "timeframe": timeframe,
                        "radar_type": "APPROACHING_C3_BB_BULL_LONG",
                        "as_of": last_bar.date.isoformat(),
                        "last_close": round(last_close, 2),
                        "key_level": round(bb_l, 2),
                        "level_name": f"{timeframe}_Lower_BB",
                        "distance_pct": round(dist_bbl_pct, 2),
                        "streak_bars": 0,
                        "note": f"Within {dist_bbl_pct:.1f}% of rising lower {timeframe} Bollinger Band (watch for wick bounce)",
                    }
                )

    tier1.sort(key=lambda x: (-x["score"], -x["live_rr_at_close"], x["ticker"]))
    tier2.sort(key=lambda x: (-x["score"], x["bounce_needed_pct"], x["ticker"]))
    tier3.sort(key=lambda x: (abs(x["distance_pct"]), -x["streak_bars"], x["ticker"]))
    return tier1, tier2, tier3


def scan_possible_setups_now(
    bars_weekly: dict[str, list[Bar]],
    bars_monthly: dict[str, list[Bar]],
    cat_map: dict[str, str],
    hist_by_ticker: dict[str, dict[str, Any]],
    shorts_allowed: bool,
    acfg: AdvisorConfig,
    tier1_tickers: set[tuple[str, str]],
    tier2_tickers: set[str],
    tier1_deferred: list[dict[str, Any]],
    tier2_deferred: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Surface developing, near-trigger, and near-R/R (3.0x-4.99x) 'Possible Setups Right Now'
    across Weekly and Monthly charts so the trader sees every emerging JDB opportunity
    clearly distinguished from strict Tier 1 / Tier 2 picks.
    """
    possible: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str]] = set()

    def _add(item: dict[str, Any], rvol_val: float = 0.30) -> None:
        key = (item["ticker"], item["timeframe"], item["setup_type"])
        if key not in seen_keys:
            seen_keys.add(key)
            if "option_spread" not in item:
                ref_px = item["trigger_level"] if item["status"] in ("NEAR_RR_ARMED_C2", "DEFERRED_BY_SECTOR_CAP") else item["last_close"]
                item["option_spread"] = build_vertical_spread_proposal(
                    item["direction"],
                    ref_px,
                    item["target"],
                    rvol_val,
                    acfg.account_size * acfg.risk_per_trade,
                    acfg,
                )
            if "futures_proposal" not in item:
                ref_px = item["trigger_level"] if item["status"] in ("NEAR_RR_ARMED_C2", "DEFERRED_BY_SECTOR_CAP") else item["last_close"]
                item["futures_proposal"] = build_futures_proposal(
                    item["ticker"],
                    item["direction"],
                    ref_px,
                    item["stop"],
                    item["target"],
                    acfg.account_size,
                    acfg.account_size * acfg.risk_per_trade,
                    acfg,
                )
            if "jdb_original_proposal" not in item:
                ref_px = item["trigger_level"] if item["status"] in ("NEAR_RR_ARMED_C2", "DEFERRED_BY_SECTOR_CAP") else item["last_close"]
                item["jdb_original_proposal"] = build_jdb_original_proposal(
                    item["direction"],
                    ref_px,
                    item["stop"],
                    item["target"],
                    rvol_val,
                    acfg.account_size,
                    acfg.account_size * acfg.risk_per_trade,
                    acfg,
                    symbol=str(item["ticker"]),
                )
            possible.append(item)

    # 1. Include any Tier 1 / Tier 2 setups deferred strictly by sector cap
    for item in tier1_deferred:
        _add(
            {
                "ticker": item["ticker"],
                "category": item["category"],
                "timeframe": item["timeframe"],
                "setup_type": item["component"],
                "direction": item["direction"],
                "status": "DEFERRED_BY_SECTOR_CAP",
                "as_of": item["as_of"],
                "last_close": item["last_close"],
                "trigger_level": item["signal_entry"],
                "distance_pct": item["pct_from_entry"],
                "stop": item["stop"],
                "target": item["target"],
                "est_rr": item["live_rr_at_close"],
                "why_possible": f"Valid Tier 1 setup (Score {item['score']}) deferred by Max {acfg.max_per_category}/Category cap",
                "what_to_wait_for": "Take if you prefer this ticker over a higher-scored pick in the same sector",
            }
        )
    for item in tier2_deferred:
        _add(
            {
                "ticker": item["ticker"],
                "category": item["category"],
                "timeframe": "W",
                "setup_type": "C2_FIB50_SHORT",
                "direction": "short",
                "status": "DEFERRED_BY_SECTOR_CAP",
                "as_of": item["as_of"],
                "last_close": item["last_close"],
                "trigger_level": item["limit_entry_50"],
                "distance_pct": item["bounce_needed_pct"],
                "stop": item["stop_70"],
                "target": item["target_ma200"],
                "est_rr": item["expected_rr"],
                "why_possible": f"Valid >=5x Armed C2 setup deferred by Max {acfg.max_per_category}/Category cap",
                "what_to_wait_for": f"Watch for bounce to {item['limit_entry_50']} (+{item['bounce_needed_pct']:.1f}%)",
            }
        )

    # 2. Scan Weekly & Monthly for near-R/R armed C2s, developing C3/C4 band setups, and C1 MA crosses
    scfg_relaxed = StrategyConfig(min_rr=3.0, use_cake_cherry=False)
    tf_maps: tuple[tuple[Literal["W", "M"], dict[str, list[Bar]]], ...] = (("W", bars_weekly), ("M", bars_monthly))
    for tf, bars_map in tf_maps:
        for sym, bars in bars_map.items():
            if len(bars) < 206:
                continue
            eng = JDBBacktester(bars, tf, scfg_relaxed, ticker=sym)
            c2 = Component2State()
            last_t = len(bars) - 1
            for t in range(len(bars)):
                eng.evaluate_bar_signals(t, c2)

            last_bar = bars[last_t]
            close = last_bar.close
            ma200 = eng.mas["SMA200"][last_t]
            rvol = eng.rvol[last_t]
            cat = cat_map.get(sym, "Uncategorized")
            if ma200 is None:
                continue

            # 2a. Armed C2 setups with 3.0x <= Exp R/R < min_rr (e.g. SOXX, MU, ASML, AVGO, GLD)
            if tf == "W" and shorts_allowed and c2.armed and sym not in tier2_tickers:
                fib_range = c2.peak_high - c2.trough_low
                if fib_range > 0:
                    entry_50 = c2.trough_low + scfg_relaxed.retracement_entry_fib * fib_range
                    stop_70 = c2.trough_low + scfg_relaxed.retracement_stop_fib * fib_range
                    if ma200 < entry_50 < stop_70 and close < stop_70:
                        rr = (entry_50 - ma200) / (stop_70 - entry_50)
                        bounce_pct = ((entry_50 / close) - 1.0) * 100.0
                        if 3.0 <= rr < acfg.min_rr and bounce_pct > -2.0:
                            _add(
                                {
                                    "ticker": sym,
                                    "category": cat,
                                    "timeframe": "W",
                                    "setup_type": "C2_FIB50_SHORT",
                                    "direction": "short",
                                    "status": "NEAR_RR_ARMED_C2",
                                    "as_of": last_bar.date.isoformat(),
                                    "last_close": round(close, 2),
                                    "trigger_level": round(entry_50, 2),
                                    "distance_pct": round(bounce_pct, 1),
                                    "stop": round(stop_70, 2),
                                    "target": round(ma200, 2),
                                    "est_rr": round(rr, 2),
                                    "why_possible": f"Armed C2 ({c2.reason}) with {rr:.2f}x linear R/R (just below {acfg.min_rr:.1f}x gate)",
                                    "what_to_wait_for": (
                                        f"Bounce to {entry_50:.2f} (+{bounce_pct:.1f}%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3)"
                                        if acfg.instrument_mode == "jdb_original"
                                        else f"Bounce to {entry_50:.2f} (+{bounce_pct:.1f}%) -> Bear Put Spread or CME Micro Future"
                                    ),
                                },
                                rvol_val=rvol,
                            )

            # 2b. Fresh / Developing C1 Long Breakout or Near-Breakout (e.g. TLT above/near EMA20 after bear trend)
            if (sym, tf) not in tier1_tickers:
                for ma_name in ("EMA20", "SMA20", "EMA50"):
                    ma_val = eng.mas[ma_name][last_t]
                    if ma_val is None or ma_val <= 0:
                        continue
                    dist_pct = (close / ma_val - 1.0) * 100.0
                    prev_bear_streak, _ = measure_ma_streak(eng.closes, eng.mas[ma_name], last_t - 1, "below", 1, 0.03)
                    cur_bear_streak, _ = measure_ma_streak(eng.closes, eng.mas[ma_name], last_t, "below", 1, 0.03)
                    if prev_bear_streak >= 20 and close > ma_val and ma200 > close:
                        stop = min(last_bar.low, ma_val) * (1.0 - scfg_relaxed.stop_buffer_pct)
                        rr = (ma200 - close) / max(1e-6, close - stop) if close > stop else 0.0
                        _add(
                            {
                                "ticker": sym,
                                "category": cat,
                                "timeframe": tf,
                                "setup_type": "C1_MA_BREAK_LONG",
                                "direction": "long",
                                "status": "DEVELOPING_C1_LONG",
                                "as_of": last_bar.date.isoformat(),
                                "last_close": round(close, 2),
                                "trigger_level": round(ma_val, 2),
                                "distance_pct": round(dist_pct, 2),
                                "stop": round(stop, 2),
                                "target": round(ma200, 2),
                                "est_rr": round(rr, 2),
                                "why_possible": f"Just closed above {tf} {ma_name} after {prev_bear_streak} bear bars (R/R {rr:.2f}x to MA200)",
                                "what_to_wait_for": (
                                    f"Hold above {ma_val:.2f} -> Buy 2/3 Cake + 1/3 Call Ladder (K1/K2/K3)"
                                    if acfg.instrument_mode == "jdb_original"
                                    else f"Hold above {ma_val:.2f} -> Bull Call Spread or UCITS ETF"
                                ),
                            },
                            rvol_val=rvol,
                        )
                        break
                    if cur_bear_streak >= 20 and -6.0 <= dist_pct <= 0.0 and ma200 > ma_val:
                        stop = min(last_bar.low, ma_val) * (1.0 - scfg_relaxed.stop_buffer_pct)
                        rr = (ma200 - ma_val) / max(1e-6, ma_val - stop) if ma_val > stop else 0.0
                        _add(
                            {
                                "ticker": sym,
                                "category": cat,
                                "timeframe": tf,
                                "setup_type": "C1_MA_BREAK_LONG",
                                "direction": "long",
                                "status": "APPROACHING_C1_LONG",
                                "as_of": last_bar.date.isoformat(),
                                "last_close": round(close, 2),
                                "trigger_level": round(ma_val, 2),
                                "distance_pct": round(dist_pct, 2),
                                "stop": round(stop, 2),
                                "target": round(ma200, 2),
                                "est_rr": round(rr, 2),
                                "why_possible": f"{cur_bear_streak} {tf} bars below {ma_name}, now within {abs(dist_pct):.1f}% of breakout",
                                "what_to_wait_for": (
                                    f"{tf} close above {ma_val:.2f} -> Buy 2/3 Cake + 1/3 Call Ladder"
                                    if acfg.instrument_mode == "jdb_original"
                                    else f"{tf} close above {ma_val:.2f} -> Bull Call Spread"
                                ),
                            },
                            rvol_val=rvol,
                        )
                        break

            # 2c. Developing Component 3 Bollinger Band Setups (Bull Lower BB pullback & Bear Upper BB rally)
            bb_u = eng.bb_upper[last_t]
            bb_m = eng.bb_mid[last_t]
            bb_l = eng.bb_lower[last_t]
            bb_m_prev = eng.bb_mid[last_t - 4] if last_t >= 4 else None
            bb_u_prev = eng.bb_upper[last_t - 4] if last_t >= 4 else None
            if None not in (bb_u, bb_m, bb_l, bb_m_prev, bb_u_prev):
                assert bb_u is not None and bb_m is not None and bb_l is not None
                assert bb_m_prev is not None and bb_u_prev is not None
                dist_bbl = (close / bb_l - 1.0) * 100.0
                if (sym, tf) not in tier1_tickers and close > ma200 and bb_m > bb_m_prev and -1.0 <= dist_bbl <= 5.0:
                    stop = min(last_bar.low, bb_l) * (1.0 - scfg_relaxed.stop_buffer_pct)
                    target = close + 2.5 * (bb_u - bb_l)
                    rr = (target - close) / max(1e-6, close - stop) if close > stop else 0.0
                    if rr >= 3.0:
                        _add(
                            {
                                "ticker": sym,
                                "category": cat,
                                "timeframe": tf,
                                "setup_type": "C3_BB_BULL_LONG",
                                "direction": "long",
                                "status": "NEAR_LOWER_BB_LONG",
                                "as_of": last_bar.date.isoformat(),
                                "last_close": round(close, 2),
                                "trigger_level": round(bb_l, 2),
                                "distance_pct": round(dist_bbl, 2),
                                "stop": round(stop, 2),
                                "target": round(target, 2),
                                "est_rr": round(rr, 2),
                                "why_possible": f"Uptrend (>MA200, rising BB mid) within {dist_bbl:+.1f}% of {tf} Lower BB ({bb_l:.2f})",
                                "what_to_wait_for": (
                                    f"Wick touch of {bb_l:.2f} closing above band -> Buy 2/3 Cake + 1/3 Call Ladder"
                                    if acfg.instrument_mode == "jdb_original"
                                    else f"Wick touch of {bb_l:.2f} closing above band -> Bull Call Spread"
                                ),
                            },
                            rvol_val=rvol,
                        )

                slope_u = (bb_u - bb_u_prev) / (4.0 * bb_u_prev)
                dist_bbu = (bb_u / close - 1.0) * 100.0
                neg_div = eng._has_negative_rsi_divergence(last_t)
                if (
                    tf == "W"
                    and shorts_allowed
                    and (sym, tf) not in tier1_tickers
                    and close > ma200
                    and abs(slope_u) <= 0.01
                    and -1.0 <= dist_bbu <= 4.0
                ):
                    stop = max(last_bar.high, bb_u) * (1.0 + scfg_relaxed.stop_buffer_pct)
                    rr = (close - ma200) / max(1e-6, stop - close) if stop > close else 0.0
                    if rr >= 3.0:
                        div_note = " + C4 neg RSI div" if neg_div else " (no C4 RSI div yet)"
                        _add(
                            {
                                "ticker": sym,
                                "category": cat,
                                "timeframe": "W",
                                "setup_type": "C3_C4_TOP_SHORT",
                                "direction": "short",
                                "status": "NEAR_FLAT_UPPER_BB_SHORT",
                                "as_of": last_bar.date.isoformat(),
                                "last_close": round(close, 2),
                                "trigger_level": round(bb_u, 2),
                                "distance_pct": round(dist_bbu, 2),
                                "stop": round(stop, 2),
                                "target": round(ma200, 2),
                                "est_rr": round(rr, 2),
                                "why_possible": f"Within {dist_bbu:.1f}% of flattening W Upper BB ({bb_u:.2f}){div_note}",
                                "what_to_wait_for": (
                                    f"Rejection wick at {bb_u:.2f} closing below band -> Short 2/3 Cake + 1/3 Put Ladder"
                                    if acfg.instrument_mode == "jdb_original"
                                    else f"Rejection wick at {bb_u:.2f} closing below band -> Bear Put Spread or CME Micro"
                                ),
                            },
                            rvol_val=rvol,
                        )

    # keep M as the authoritative setup and note W as lower-timeframe confluence.
    # Monthly (M) Dominant MA priority: if both M and W exist for the same (ticker, direction),
    status_priority = {
        "DEVELOPING_C1_LONG": 0,
        "NEAR_LOWER_BB_LONG": 1,
        "NEAR_FLAT_UPPER_BB_SHORT": 2,
        "APPROACHING_C1_LONG": 3,
        "DEFERRED_BY_SECTOR_CAP": 4,
        "NEAR_RR_ARMED_C2": 5,
    }
    possible.sort(
        key=lambda x: (
            0 if x["timeframe"] == "M" else 1,
            status_priority.get(x["status"], 9),
            abs(x["distance_pct"]),
            -x["est_rr"],
            x["ticker"],
        )
    )
    deduped_possible: list[dict[str, Any]] = []
    by_sd: dict[tuple[str, str], dict[str, Any]] = {}
    for item in possible:
        sd = (item["ticker"].upper(), item["direction"])
        if sd in by_sd:
            existing = by_sd[sd]
            if existing["timeframe"] == "M" and item["timeframe"] == "W":
                note_tag = f" [Monthly Dominant MA priority; W {item['status']} @ {item['trigger_level']} is confluence]"
                if note_tag not in existing["why_possible"]:
                    existing["why_possible"] += note_tag
            continue
        by_sd[sd] = item
        deduped_possible.append(item)

    deduped_possible.sort(
        key=lambda x: (
            status_priority.get(x["status"], 9),
            0 if x["timeframe"] == "M" else 1,
            abs(x["distance_pct"]),
            -x["est_rr"],
            x["ticker"],
        )
    )
    return deduped_possible


def apply_sector_cap_selection(
    candidates: list[dict[str, Any]], max_per_category: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Select top-ranked candidates respecting the validated max_per_category cap."""
    if max_per_category <= 0:
        return list(candidates), []
    selected: list[dict[str, Any]] = []
    deferred: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    for item in candidates:
        cat = item["category"]
        if counts.get(cat, 0) < max_per_category:
            selected.append(item)
            counts[cat] = counts.get(cat, 0) + 1
        else:
            deferred.append(item)
    return selected, deferred


def run_advisor(
    bars_weekly: dict[str, list[Bar]],
    bars_monthly: dict[str, list[Bar]],
    cat_map: dict[str, str],
    acfg: AdvisorConfig | None = None,
    include_backtest: bool = True,
) -> dict[str, Any]:
    acfg = acfg or AdvisorConfig()
    macro = analyze_macro_regime(bars_weekly, cat_map, acfg)

    # Run validated baseline portfolio backtest (MaxCat=2 + ShortRegime) to attach historical context
    bt_linear: dict[str, Any] | None = None
    bt_stressed_cc: dict[str, Any] | None = None
    hist_by_ticker: dict[str, dict[str, Any]] = {}

    if include_backtest:
        pcfg_lin = PortfolioConfig(
            strategy=StrategyConfig(
                initial_capital=acfg.account_size,
                risk_per_trade=acfg.risk_per_trade,
                min_rr=acfg.min_rr,
                use_cake_cherry=False,
            ),
            max_per_category=acfg.max_per_category,
            short_regime_ticker=acfg.short_regime_ticker,
            short_regime_ma=acfg.short_regime_ma,
        )
        bt_linear = JDBPortfolioBacktester(bars_weekly, "W", pcfg_lin, cat_map).run()
        hist_by_ticker = bt_linear["by_ticker"]

        pcfg_cc = PortfolioConfig(
            strategy=StrategyConfig(
                initial_capital=acfg.account_size,
                risk_per_trade=acfg.risk_per_trade,
                min_rr=acfg.min_rr,
                use_cake_cherry=True,
                option_spread_pct=acfg.opt_spread_stress,
                low_iv_discount=acfg.iv_mult_stress,
            ),
            max_per_category=acfg.max_per_category,
            short_regime_ticker=acfg.short_regime_ticker,
            short_regime_ma=acfg.short_regime_ma,
        )
        bt_stressed_cc = JDBPortfolioBacktester(bars_weekly, "W", pcfg_cc, cat_map).run()

    t1_w, t2_w, t3_w = _scan_timeframe(bars_weekly, "W", cat_map, hist_by_ticker, macro["shorts_allowed"], acfg)
    t1_m, _, t3_m = _scan_timeframe(bars_monthly, "M", cat_map, hist_by_ticker, macro["shorts_allowed"], acfg)

    all_t1 = sorted(t1_w + t1_m, key=lambda x: (-x["score"], -x["live_rr_at_close"], x["ticker"]))
    t1_picks, t1_deferred = apply_sector_cap_selection(all_t1, acfg.max_per_category)
    t2_picks, t2_deferred = apply_sector_cap_selection(t2_w, acfg.max_per_category)
    all_t3 = sorted(t3_w + t3_m, key=lambda x: (abs(x["distance_pct"]), -x["streak_bars"], x["ticker"]))

    t1_keys = {(p["ticker"], p["timeframe"]) for p in t1_picks}
    t2_syms = {p["ticker"] for p in t2_picks}
    possible_now = scan_possible_setups_now(
        bars_weekly,
        bars_monthly,
        cat_map,
        hist_by_ticker,
        macro["shorts_allowed"],
        acfg,
        t1_keys,
        t2_syms,
        t1_deferred,
        t2_deferred,
    )

    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "config": dataclasses.asdict(acfg),
        "macro_regime": macro,
        "validated_backtest_summary": {
            "linear_only": {
                k: bt_linear[k]
                for k in ("final_equity", "total_return_pct", "cagr_pct", "max_drawdown_pct", "trades_executed", "win_rate_pct", "profit_factor", "avg_r_multiple", "worst_r_loss")
            } if bt_linear else None,
            "stressed_cake_cherry": {
                k: bt_stressed_cc[k]
                for k in ("final_equity", "total_return_pct", "cagr_pct", "max_drawdown_pct", "trades_executed", "win_rate_pct", "profit_factor", "avg_r_multiple", "worst_r_loss")
            } if bt_stressed_cc else None,
        },
        "tier1_actionable_picks": t1_picks,
        "tier1_deferred_by_sector_cap": t1_deferred,
        "tier2_armed_limit_picks": t2_picks,
        "tier2_deferred_by_sector_cap": t2_deferred,
        "possible_setups_now": possible_now,
        "tier3_early_radar": all_t3[:20],
    }


# format_execution_cell imported from options_lab.core.instruments


def render_markdown_report(report: dict[str, Any]) -> str:
    m = report["macro_regime"]
    cfg = report["config"]
    bt = report["validated_backtest_summary"]
    inst_mode: Literal["options", "mes", "both", "jdb_original"] = cfg.get("instrument_mode", "options")
    inst_header = {
        "options": "EU Vertical Option Spread (No Short Stock)",
        "mes": "CME Micro Futures (MES/MNQ/M2K/MGC -> Opts Fallback)",
        "both": "EU Options Spread / CME Micro Futures (MES/MNQ/M2K)",
        "jdb_original": "Original JDB Cake (2/3 Shares) + Cherry (1/3 K1/K2/K3 Ladder)",
    }[inst_mode]
    lines: list[str] = [
        f"# JDB (`@JDB_trading`) Live Strategy Action Plan — `{m['as_of']}`",
        "",
        f"*Generated: `{report['generated_at']}` | Account: `${cfg['account_size']:,.0f}` | Risk/Trade: `{cfg['risk_per_trade']*100:.1f}%` (`${cfg['account_size']*cfg['risk_per_trade']:,.0f}`) | Instrument Mode: **`{inst_mode.upper()}`** | Sector Cap: `Max {cfg['max_per_category']}/Category` | Short Gate: `{m['short_regime_rule']}`*",
        "",
        "## 1. Macro & Leader Regime Dashboard",
        "",
        f"- **Regime Verdict:** **{m['regime_verdict']}**",
        f"- **Watchlist Breadth:** `{m['pct_above_weekly_ema20']}%` above Weekly `EMA20` | `{m['pct_above_weekly_ma200']}%` above Weekly `MA200` | Semiconductors below Weekly `EMA20`: `{m['semis_below_weekly_ema20']}`",
        "",
        "| Benchmark | Close | Weekly EMA20 | Weekly EMA50 | Weekly SMA200 | Below EMA20? | Realized Vol |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for sym, info in sorted(m["benchmarks"].items()):
        lines.append(
            f"| **`{sym}`** | `{info['close']}` | `{info['ema20']}` | `{info['ema50']}` | `{info['sma200']}` | "
            f"{'YES' if info['below_ema20'] else 'NO'} | `{info['realized_vol_pct']}%` |"
        )

    if bt.get("linear_only") and bt.get("stressed_cake_cherry"):
        bl, bc = bt["linear_only"], bt["stressed_cake_cherry"]
        lines.extend([
            "",
            "## 2. Validated Strategy Context (15y Weekly, Same Config)",
            "",
            "| Mode | Final Equity | Total Return | CAGR | Max DD | Trades | WR | PF | Avg R | Worst R |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
            f"| **Linear Only (`Cat<={cfg['max_per_category']}`, `{m['short_regime_rule']}`)** | `${bl['final_equity']:,.0f}` | `{bl['total_return_pct']:+.1f}%` | `{bl['cagr_pct']:+.2f}%` | `{bl['max_drawdown_pct']:.1f}%` | {bl['trades_executed']} | `{bl['win_rate_pct']:.1f}%` | `{bl['profit_factor']}` | `{bl['avg_r_multiple']:+.2f}R` | `{bl['worst_r_loss']:+.2f}R` |",
            f"| **Stressed Cake+Cherry (`15%` spread, `1.15x` IV)** | `${bc['final_equity']:,.0f}` | `{bc['total_return_pct']:+.1f}%` | `{bc['cagr_pct']:+.2f}%` | `{bc['max_drawdown_pct']:.1f}%` | {bc['trades_executed']} | `{bc['win_rate_pct']:.1f}%` | `{bc['profit_factor']}` | `{bc['avg_r_multiple']:+.2f}R` | `{bc['worst_r_loss']:+.2f}R` |",
        ])

    lines.extend(["", "## 3. Tier 1 — Actionable Now (Triggered Recently & Valid)", ""])
    if not report["tier1_actionable_picks"]:
        lines.append("_No freshly triggered setups pass all filters right now._")
    else:
        lines.extend([
            f"| Score | Ticker | Category | TF | Setup | Signal Date | Close (vs Entry) | Stop | Target | Live R/R | {inst_header} | Est R/R & Sizing (`1R`) | History |",
            "| :---: | :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- | :--- |",
        ])
        for p in report["tier1_actionable_picks"]:
            col_inst, col_sz = format_execution_cell(p, inst_mode)
            lines.append(
                f"| **{p['score']}** | **`{p['ticker']}`** | {p['category']} | `{p['timeframe']}` | `{p['component']}` ({p['direction'].upper()}) | "
                f"`{p['signal_date']}` | `{p['last_close']}` (`{p['pct_from_entry']:+.1f}%`) | `{p['stop']}` | `{p['target']}` | "
                f"**`{p['live_rr_at_close']}x`** | {col_inst} | {col_sz} | {p['hist_jdb_record']} |"
            )
        lines.append("")
        for p in report["tier1_actionable_picks"]:
            lines.append(f"- **`{p['ticker']}` execution note:** {p['execution_guidance']} | Tags: `{p['tags']}`")

    lines.extend(["", "## 4. Tier 2 — Top Armed C2 Limit Setups (Waiting for 50% Retracement Bounce)", ""])
    if not report["tier2_armed_limit_picks"]:
        lines.append("_No armed C2 setups pass >=5x R/R and regime filters right now._")
    else:
        lines.extend([
            f"| Score | Ticker | Category | Trigger | Close | 50% Limit Entry (Bounce) | SL @ 69.44% | Target MA200 | Exp R/R | {inst_header} | Est R/R & Sizing (`1R`) |",
            "| :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- |",
        ])
        for p in report["tier2_armed_limit_picks"]:
            col_inst, col_sz = format_execution_cell(p, inst_mode)
            lines.append(
                f"| **{p['score']}** | **`{p['ticker']}`** | {p['category']} | `{p['trigger_reason']}` | `{p['last_close']}` | "
                f"**`{p['limit_entry_50']}`** (`+{p['bounce_needed_pct']:.1f}%`) | `{p['stop_70']}` | `{p['target_ma200']}` | "
                f"**`{p['expected_rr']}x`** | {col_inst} | {col_sz} |"
            )

    lines.extend(["", "## 5. Possible Setups Right Now (Developing / Near-R/R / EU Option Spreads & CME Micro Futures)", ""])
    poss = report.get("possible_setups_now", [])
    poss_note = (
        "*Not strict Tier 1/2 entries yet — emerging setups formatted in **Original `@JDB_trading` Cake+Cherry** mode: `2/3` Linear Underlying Shares (hard stop, hand-off at `K1`) + `1/3` 3-Strike OTM Option Ladder (`K1`/`K2`/`K3`, ~12M maturity, uncapped `K3` runner).*"
        if inst_mode == "jdb_original"
        else f"*Not strict Tier 1/2 entries yet — emerging setups formatted for **`{inst_mode.upper()}`** execution (CME Micro Futures `MES`/`MNQ`/`M2K`/`MGC` auto-upgrade to `ES`/`NQ`/`RTY` at `>=10` micros for larger accounts, and safely fall back to EU Vertical Option Spreads when `1x` micro risk exceeds `1R` on small accounts or no direct CME micro exists).*"
    )
    if not poss:
        lines.append("_No developing or near-trigger setups detected right now._")
    else:
        lines.extend([
            poss_note,
            "",
            f"| Status | Ticker | Category | TF | Setup | Close | Trigger (Dist) | Stop | Target | Linear R/R | {inst_header} | Est R/R & Sizing | What to Wait For |",
            "| :--- | :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- | :--- |",
        ])
        for p in poss[:25]:
            col_inst, col_sz = format_execution_cell(p, inst_mode)
            lines.append(
                f"| `{p['status']}` | **`{p['ticker']}`** | {p['category']} | `{p['timeframe']}` | `{p['setup_type']}` ({p['direction'].upper()}) | "
                f"`{p['last_close']}` | `{p['trigger_level']}` (`{p['distance_pct']:+.1f}%`) | `{p['stop']}` | `{p['target']}` | "
                f"`{p['est_rr']}x` | {col_inst} | {col_sz} | {p['what_to_wait_for']} |"
            )

    lines.extend(["", "## 6. Tier 3 — Early Crossroads Radar (Watch Closely Next 1–3 Bars)", ""])
    if not report["tier3_early_radar"]:
        lines.append("_No tickers within radar proximity thresholds right now._")
    else:
        lines.extend([
            "| Ticker | Category | TF | Radar Type | Close | Key Level | Distance | Detail |",
            "| :--- | :--- | :---: | :--- | :---: | :---: | :---: | :--- |",
        ])
        for r in report["tier3_early_radar"][:12]:
            lines.append(
                f"| **`{r['ticker']}`** | {r['category']} | `{r['timeframe']}` | `{r['radar_type']}` | `{r['last_close']}` | "
                f"`{r['key_level']}` ({r['level_name']}) | `{r['distance_pct']:+.2f}%` | {r['note']} |"
            )

    return "\n".join(lines) + "\n"


def print_terminal_report(report: dict[str, Any]) -> None:
    m = report["macro_regime"]
    cfg = report["config"]
    bt = report["validated_backtest_summary"]
    inst_mode: str = cfg.get("instrument_mode", "both")
    print(f"\n================ JDB LIVE ADVISOR & TICKER PROPOSALS ({m['as_of']}) ================")
    print(f"Account  : ${cfg['account_size']:,.0f} | 1R=${cfg['account_size']*cfg['risk_per_trade']:,.0f} ({cfg['risk_per_trade']*100:.1f}%) | Instrument Mode: {inst_mode.upper()}")
    print(f"Regime   : {m['regime_verdict']}")
    print(f"Breadth  : {m['pct_above_weekly_ema20']}% > W-EMA20 | {m['pct_above_weekly_ma200']}% > W-MA200 | Semis < W-EMA20: {m['semis_below_weekly_ema20']}")
    for sym in ("SPY", "QQQ", "SOXX", "IWM", "TLT", "GLD"):
        if sym in m["benchmarks"]:
            b = m["benchmarks"][sym]
            state = "BELOW EMA20" if b["below_ema20"] else "ABOVE EMA20"
            print(f"  {sym:<5}: close={b['close']:<8} EMA20={b['ema20']:<8} SMA200={b['sma200']:<8} [{state}] (rVol {b['realized_vol_pct']}%)")

    if bt.get("linear_only") and bt.get("stressed_cake_cherry"):
        bl, bc = bt["linear_only"], bt["stressed_cake_cherry"]
        print("\nValidated 15y Weekly Baseline (same risk/regime rules):")
        print(f"  Linear Only         : ${bl['final_equity']:,.0f} ({bl['total_return_pct']:+.1f}% | CAGR {bl['cagr_pct']:+.2f}% | DD {bl['max_drawdown_pct']:.1f}% | PF {bl['profit_factor']})")
        print(f"  Stressed Cake+Cherry: ${bc['final_equity']:,.0f} ({bc['total_return_pct']:+.1f}% | CAGR {bc['cagr_pct']:+.2f}% | DD {bc['max_drawdown_pct']:.1f}% | PF {bc['profit_factor']})")

    def _print_exec(item: dict[str, Any], suffix: str = "") -> None:
        if inst_mode == "jdb_original":
            orig = item.get("jdb_original_proposal", {})
            print(f"             JDB Orig  : {orig.get('summary', 'N/A')}{suffix}")
            return
        sp = item.get("option_spread", {})
        fp = item.get("futures_proposal", {})
        sp_str = f"{sp['legs_label']} | Debit~${sp['est_debit']} | SpreadR/R={sp['est_spread_rr']}x | {sp['sizing_note']}" if sp else "N/A"
        if inst_mode in ("options", "both"):
            print(f"             EU Spread : {sp_str}{suffix}")
        if inst_mode in ("mes", "both"):
            if fp.get("supported"):
                print(f"             CME Future: {fp['summary']}")
                if fp.get("fits_1r"):
                    print(f"                         {fp['cake_cherry_note']}")
                elif inst_mode == "mes":
                    print(f"             Opts Fbck : {sp_str}{suffix}")
            elif inst_mode == "mes":
                print(f"             Opts Fbck : {sp_str} (no direct CME micro){suffix}")

    print(f"\n--- TIER 1: ACTIONABLE NOW ({len(report['tier1_actionable_picks'])} selected; {len(report['tier1_deferred_by_sector_cap'])} deferred by sector cap) ---")
    for p in report["tier1_actionable_picks"]:
        print(
            f"  [Score {p['score']:2d}] {p['ticker']:<7} ({p['category']:<18}) {p['timeframe']} {p['component']:<17} {p['direction'].upper():<5} "
            f"| Close={p['last_close']} ({p['pct_from_entry']:+.1f}%) SL={p['stop']} T={p['target']} LiveR/R={p['live_rr_at_close']}x"
        )
        _print_exec(p, f" | Hist: {p['hist_jdb_record']}")

    print(f"\n--- TIER 2: ARMED C2 50% LIMIT ORDERS ({len(report['tier2_armed_limit_picks'])} selected; {len(report['tier2_deferred_by_sector_cap'])} deferred by sector cap) ---")
    for p in report["tier2_armed_limit_picks"]:
        print(
            f"  [Score {p['score']:2d}] {p['ticker']:<7} ({p['category']:<18}) {p['trigger_reason']:<20} "
            f"| Close={p['last_close']:<7} -> Limit50={p['limit_entry_50']:<7} (+{p['bounce_needed_pct']:.1f}%) "
            f"SL70={p['stop_70']:<7} MA200={p['target_ma200']:<7} ExpR/R={p['expected_rr']}x"
        )
        _print_exec(p)

    poss = report.get("possible_setups_now", [])
    print(f"\n--- POSSIBLE SETUPS RIGHT NOW ({len(poss)} developing / near-trigger / {inst_mode.upper()}) ---")
    for p in poss[:16]:
        print(
            f"  [{p['status']:<24}] {p['ticker']:<7} ({p['category']:<18}) {p['timeframe']} {p['setup_type']:<17} {p['direction'].upper():<5} "
            f"| Close={p['last_close']:<7} Trig={p['trigger_level']:<7} ({p['distance_pct']:+.1f}%) LinR/R={p['est_rr']}x"
        )
        _print_exec(p, f" | Wait: {p['what_to_wait_for']}")

    print(f"\n--- TIER 3: EARLY CROSSROADS RADAR ({len(report['tier3_early_radar'])} shown) ---")
    for r in report["tier3_early_radar"][:10]:
        print(
            f"  {r['ticker']:<7} ({r['category']:<20}) {r['timeframe']} {r['radar_type']:<31} "
            f"| Close={r['last_close']:<7} Level={r['key_level']:<7} ({r['distance_pct']:+.2f}%) | {r['note']}"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="JDB (@JDB_trading) Unified Backtest & Live Ticker Advisor")
    parser.add_argument("--watchlist", type=Path, default=Path("config/watchlists/jdb_50.json"), help="Watchlist JSON/TXT path")
    parser.add_argument("--demo", action="store_true", help="Run offline synthetic multi-ticker demo")
    parser.add_argument("--observed-only", action="store_true", help="Restrict to @JDB_trading directly observed tickers")
    parser.add_argument("--years-weekly", type=int, default=15, help="Years of history for Weekly scan/backtest (default: 15)")
    parser.add_argument("--years-monthly", type=int, default=30, help="Years of history for Monthly scan (default: 30)")
    parser.add_argument("--cache-dir", type=Path, default=Path("data/cache"), help="Local CSV cache directory")
    parser.add_argument("--refresh-cache", action="store_true", help="Force refresh Yahoo Finance data")
    parser.add_argument("--account", type=float, default=100_000.0, help="Account size for sizing proposals (default: 100000)")
    parser.add_argument("--risk", type=float, default=0.01, help="Risk per trade fraction (default: 0.01)")
    parser.add_argument("--min-rr", type=float, default=5.0, help="Minimum R/R gate (JDB default: 5.0)")
    parser.add_argument("--max-per-category", type=int, default=2, help="Max picks per sector category (default: 2)")
    parser.add_argument("--short-regime-ticker", type=str, default="QQQ", help="Macro short-regime reference ticker (default: QQQ)")
    parser.add_argument("--short-regime-ma", choices=["EMA20", "SMA20", "EMA50", "SMA50"], default="EMA20")
    parser.add_argument("--instrument", choices=["options", "mes", "both", "jdb_original"], default="both", help="JDB execution instrument: options, mes (CME Micro/E-Mini futures), both, or jdb_original (2/3 Shares Cake + 1/3 K1/K2/K3 OTM Ladder)")
    parser.add_argument("--spread-dte", type=int, default=180, help="Target DTE for EU vertical option spreads (default: 180)")
    parser.add_argument("--original-dte", type=int, default=365, help="Target DTE for Original JDB 3-strike OTM option ladder (default: 365)")
    parser.add_argument("--skip-backtest", action="store_true", help="Skip 15y portfolio backtest context for faster scanning")
    parser.add_argument("--md-out", type=Path, help="Optional path to save Markdown Action Plan")
    parser.add_argument("--json-out", type=Path, help="Optional path to save JSON Action Plan")
    args = parser.parse_args(argv)

    acfg = AdvisorConfig(
        account_size=args.account,
        risk_per_trade=args.risk,
        min_rr=args.min_rr,
        max_per_category=args.max_per_category,
        short_regime_ticker=args.short_regime_ticker,
        short_regime_ma=args.short_regime_ma,
        instrument_mode=args.instrument,
        eu_options_only=(args.instrument != "jdb_original"),
        spread_maturity_years=max(30, args.spread_dte) / 365.0,
        original_option_maturity_years=max(90, args.original_dte) / 365.0,
    )

    if args.demo:
        bars_w = generate_synthetic_multi_ticker_bars()
        bars_m: dict[str, list[Bar]] = {}
        cat_map = {k: "Synthetic" for k in bars_w}
        acfg.short_regime_ticker = "LEADER_A"
    else:
        tickers, cat_map = load_watchlist_metadata(args.watchlist, observed_only=args.observed_only)
        if acfg.short_regime_ticker not in tickers:
            tickers.append(acfg.short_regime_ticker)
            cat_map[acfg.short_regime_ticker] = "Regime_Ref"
        bars_w, err_w = fetch_watchlist_bars(tickers, "W", args.years_weekly, args.cache_dir, args.refresh_cache, drop_incomplete=True)
        bars_m, err_m = fetch_watchlist_bars(tickers, "M", args.years_monthly, args.cache_dir, args.refresh_cache, drop_incomplete=True)
        if err_w or err_m:
            print(f"Note: fetch warnings weekly={len(err_w)}, monthly={len(err_m)}", file=sys.stderr)

    report = run_advisor(bars_w, bars_m, cat_map, acfg, include_backtest=not args.skip_backtest)
    print_terminal_report(report)

    if args.md_out:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(render_markdown_report(report), encoding="utf-8")
        print(f"\nSaved Markdown Action Plan to {args.md_out}")
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"Saved JSON Action Plan to {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
