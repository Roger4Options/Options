"""
JDB Developing / Near-Trigger ("Possible Setups Now") Multi-Timeframe Scanner.

Extracted from `strategies/jdb/advisor.py` to keep near-trigger C1/C2/C3 scanning and
Monthly-over-Weekly deduplication cleanly decoupled from the top-level advisor orchestrator.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Literal

from options_lab.core.data import Bar
from options_lab.core.instruments import format_market_price, is_direct_future_symbol, round_market_price
from options_lab.strategies.jdb.backtest import (
    Component2State,
    JDBBacktester,
    StrategyConfig,
    measure_ma_streak,
)


@dataclasses.dataclass(frozen=True)
class _BarScanCtx:
    sym: str
    cat: str
    tf: Literal["W", "M"]
    eng: JDBBacktester
    last_t: int
    last_bar: Bar
    ma200: float
    shorts_allowed: bool
    scfg_relaxed: StrategyConfig
    acfg: Any


@dataclasses.dataclass(frozen=True)
class PossibleScanRequest:
    bars_weekly: dict[str, list[Bar]]
    bars_monthly: dict[str, list[Bar]]
    cat_map: dict[str, str]
    shorts_allowed: bool
    acfg: Any
    tier1_tickers: set[tuple[str, str]]
    tier2_tickers: set[str]
    tier1_deferred: Sequence[Mapping[str, Any]]
    tier2_deferred: Sequence[Mapping[str, Any]]
    build_proposals_fn: Callable[..., dict[str, Any]]


def _possible_near_rr_c2(
    ctx: _BarScanCtx,
    c2: Component2State,
) -> dict[str, Any] | None:
    fib_range = c2.peak_high - c2.trough_low
    if fib_range <= 0:
        return None
    close = ctx.last_bar.close
    entry_50 = c2.trough_low + ctx.scfg_relaxed.retracement_entry_fib * fib_range
    stop_70 = c2.trough_low + ctx.scfg_relaxed.retracement_stop_fib * fib_range
    if not (ctx.ma200 < entry_50 < stop_70 and close < stop_70):
        return None
    rr = (entry_50 - ctx.ma200) / (stop_70 - entry_50)
    bounce_pct = ((entry_50 / close) - 1.0) * 100.0
    if not (3.0 <= rr < ctx.acfg.min_rr and bounce_pct > -2.0):
        return None
    e_fmt = format_market_price(entry_50)
    is_fut = is_direct_future_symbol(ctx.sym)
    return {
        "ticker": ctx.sym, "category": ctx.cat, "timeframe": "W",
        "setup_type": "C2_FIB50_SHORT", "direction": "short", "status": "NEAR_RR_ARMED_C2",
        "as_of": ctx.last_bar.date.isoformat(), "last_close": round_market_price(close),
        "trigger_level": round_market_price(entry_50), "distance_pct": round(bounce_pct, 1),
        "stop": round_market_price(stop_70), "target": round_market_price(ctx.ma200), "est_rr": round(rr, 2),
        "swing_high": round_market_price(c2.peak_high),
        "post_break_low": round_market_price(c2.trough_low),
        "entry_fib": round(ctx.scfg_relaxed.retracement_entry_fib, 4),
        "stop_fib": round(ctx.scfg_relaxed.retracement_stop_fib, 4),
        "why_possible": f"Armed C2 ({c2.reason}) with {rr:.2f}x linear R/R (just below {ctx.acfg.min_rr:.1f}x gate)",
        "what_to_wait_for": (
            f"Bounce to {e_fmt} (+{bounce_pct:.1f}%) -> Short CME Future"
            if is_fut
            else (
                f"Bounce to {e_fmt} (+{bounce_pct:.1f}%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3)"
                if ctx.acfg.instrument_mode == "jdb_original"
                else f"Bounce to {e_fmt} (+{bounce_pct:.1f}%) -> Bear Put Spread or CME Micro Future"
            )
        ),
    }


def _possible_c1_long(ctx: _BarScanCtx) -> dict[str, Any] | None:
    close = ctx.last_bar.close
    is_fut = is_direct_future_symbol(ctx.sym)
    for ma_name in ("EMA20", "SMA20", "EMA50"):
        ma_val = ctx.eng.mas[ma_name][ctx.last_t]
        if ma_val is None or ma_val <= 0:
            continue
        dist_pct = (close / ma_val - 1.0) * 100.0
        ma_fmt = format_market_price(ma_val)
        prev_bear_streak, _ = measure_ma_streak(ctx.eng.closes, ctx.eng.mas[ma_name], ctx.last_t - 1, "below", 1, 0.03)
        cur_bear_streak, _ = measure_ma_streak(ctx.eng.closes, ctx.eng.mas[ma_name], ctx.last_t, "below", 1, 0.03)
        if prev_bear_streak >= 20 and close > ma_val and ctx.ma200 > close:
            stop = min(ctx.last_bar.low, ma_val) * (1.0 - ctx.scfg_relaxed.stop_buffer_pct)
            rr = (ctx.ma200 - close) / max(1e-6, close - stop) if close > stop else 0.0
            return {
                "ticker": ctx.sym, "category": ctx.cat, "timeframe": ctx.tf,
                "setup_type": "C1_MA_BREAK_LONG", "direction": "long", "status": "DEVELOPING_C1_LONG",
                "as_of": ctx.last_bar.date.isoformat(), "last_close": round_market_price(close),
                "trigger_level": round_market_price(ma_val), "distance_pct": round(dist_pct, 2),
                "stop": round_market_price(stop), "target": round_market_price(ctx.ma200), "est_rr": round(rr, 2),
                "why_possible": f"Just closed above {ctx.tf} {ma_name} after {prev_bear_streak} bear bars (R/R {rr:.2f}x to MA200)",
                "what_to_wait_for": (
                    f"Hold above {ma_fmt} -> Long CME Future"
                    if is_fut
                    else (
                        f"Hold above {ma_fmt} -> Buy 2/3 Cake + 1/3 Call Ladder (K1/K2/K3)"
                        if ctx.acfg.instrument_mode == "jdb_original"
                        else f"Hold above {ma_fmt} -> Bull Call Spread or UCITS ETF"
                    )
                ),
            }
        if cur_bear_streak >= 20 and -6.0 <= dist_pct <= 0.0 and ctx.ma200 > ma_val:
            stop = min(ctx.last_bar.low, ma_val) * (1.0 - ctx.scfg_relaxed.stop_buffer_pct)
            rr = (ctx.ma200 - ma_val) / max(1e-6, ma_val - stop) if ma_val > stop else 0.0
            return {
                "ticker": ctx.sym, "category": ctx.cat, "timeframe": ctx.tf,
                "setup_type": "C1_MA_BREAK_LONG", "direction": "long", "status": "APPROACHING_C1_LONG",
                "as_of": ctx.last_bar.date.isoformat(), "last_close": round_market_price(close),
                "trigger_level": round_market_price(ma_val), "distance_pct": round(dist_pct, 2),
                "stop": round_market_price(stop), "target": round_market_price(ctx.ma200), "est_rr": round(rr, 2),
                "why_possible": f"{cur_bear_streak} {ctx.tf} bars below {ma_name}, now within {abs(dist_pct):.1f}% of breakout",
                "what_to_wait_for": (
                    f"{ctx.tf} close above {ma_fmt} -> Long CME Future"
                    if is_fut
                    else (
                        f"{ctx.tf} close above {ma_fmt} -> Buy 2/3 Cake + 1/3 Call Ladder"
                        if ctx.acfg.instrument_mode == "jdb_original"
                        else f"{ctx.tf} close above {ma_fmt} -> Bull Call Spread"
                    )
                ),
            }
    return None


def _possible_c3_bollinger(ctx: _BarScanCtx) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    bb_u = ctx.eng.bb_upper[ctx.last_t]
    bb_m = ctx.eng.bb_mid[ctx.last_t]
    bb_l = ctx.eng.bb_lower[ctx.last_t]
    bb_m_prev = ctx.eng.bb_mid[ctx.last_t - 4] if ctx.last_t >= 4 else None
    bb_u_prev = ctx.eng.bb_upper[ctx.last_t - 4] if ctx.last_t >= 4 else None
    if None in (bb_u, bb_m, bb_l, bb_m_prev, bb_u_prev):
        return out
    assert bb_u is not None and bb_m is not None and bb_l is not None
    assert bb_m_prev is not None and bb_u_prev is not None
    close = ctx.last_bar.close
    is_fut = is_direct_future_symbol(ctx.sym)

    dist_bbl = (close / bb_l - 1.0) * 100.0
    if close > ctx.ma200 and bb_m > bb_m_prev and -1.0 <= dist_bbl <= 5.0:
        stop = min(ctx.last_bar.low, bb_l) * (1.0 - ctx.scfg_relaxed.stop_buffer_pct)
        target = close + 2.5 * (bb_u - bb_l)
        rr = (target - close) / max(1e-6, close - stop) if close > stop else 0.0
        if rr >= 3.0:
            bbl_fmt = format_market_price(bb_l)
            out.append(
                {
                    "ticker": ctx.sym, "category": ctx.cat, "timeframe": ctx.tf,
                    "setup_type": "C3_BB_BULL_LONG", "direction": "long", "status": "NEAR_LOWER_BB_LONG",
                    "as_of": ctx.last_bar.date.isoformat(), "last_close": round_market_price(close),
                    "trigger_level": round_market_price(bb_l), "distance_pct": round(dist_bbl, 2),
                    "stop": round_market_price(stop), "target": round_market_price(target), "est_rr": round(rr, 2),
                    "why_possible": f"Uptrend (>MA200, rising BB mid) within {dist_bbl:+.1f}% of {ctx.tf} Lower BB ({bbl_fmt})",
                    "what_to_wait_for": (
                        f"Wick touch of {bbl_fmt} closing above band -> Long CME Future"
                        if is_fut
                        else (
                            f"Wick touch of {bbl_fmt} closing above band -> Buy 2/3 Cake + 1/3 Call Ladder"
                            if ctx.acfg.instrument_mode == "jdb_original"
                            else f"Wick touch of {bbl_fmt} closing above band -> Bull Call Spread"
                        )
                    ),
                }
            )

    slope_u = (bb_u - bb_u_prev) / (4.0 * bb_u_prev)
    dist_bbu = (bb_u / close - 1.0) * 100.0
    if ctx.tf == "W" and ctx.shorts_allowed and close > ctx.ma200 and abs(slope_u) <= 0.01 and -1.0 <= dist_bbu <= 4.0:
        neg_div = ctx.eng._has_negative_rsi_divergence(ctx.last_t)
        stop = max(ctx.last_bar.high, bb_u) * (1.0 + ctx.scfg_relaxed.stop_buffer_pct)
        rr = (close - ctx.ma200) / max(1e-6, stop - close) if stop > close else 0.0
        if rr >= 3.0:
            div_note = " + C4 neg RSI div" if neg_div else " (no C4 RSI div yet)"
            bbu_fmt = format_market_price(bb_u)
            out.append(
                {
                    "ticker": ctx.sym, "category": ctx.cat, "timeframe": "W",
                    "setup_type": "C3_C4_TOP_SHORT", "direction": "short", "status": "NEAR_FLAT_UPPER_BB_SHORT",
                    "as_of": ctx.last_bar.date.isoformat(), "last_close": round_market_price(close),
                    "trigger_level": round_market_price(bb_u), "distance_pct": round(dist_bbu, 2),
                    "stop": round_market_price(stop), "target": round_market_price(ctx.ma200), "est_rr": round(rr, 2),
                    "why_possible": f"Within {dist_bbu:.1f}% of flattening W Upper BB ({bbu_fmt}){div_note}",
                    "what_to_wait_for": (
                        f"Rejection wick at {bbu_fmt} closing below band -> Short CME Future"
                        if is_fut
                        else (
                            f"Rejection wick at {bbu_fmt} closing below band -> Short 2/3 Cake + 1/3 Put Ladder"
                            if ctx.acfg.instrument_mode == "jdb_original"
                            else f"Rejection wick at {bbu_fmt} closing below band -> Bear Put Spread or CME Micro"
                        )
                    ),
                }
            )
    return out


_POSSIBLE_STATUS_PRIORITY: dict[str, int] = {
    "DEVELOPING_C1_LONG": 0,
    "NEAR_LOWER_BB_LONG": 1,
    "NEAR_FLAT_UPPER_BB_SHORT": 2,
    "APPROACHING_C1_LONG": 3,
    "DEFERRED_BY_SECTOR_CAP": 4,
    "NEAR_RR_ARMED_C2": 5,
}


def _deduplicate_monthly_priority(possible: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Enforce Monthly (M) Dominant MA priority over Weekly (W) on the same (ticker, direction)."""
    possible.sort(
        key=lambda x: (
            0 if x["timeframe"] == "M" else 1,
            _POSSIBLE_STATUS_PRIORITY.get(x["status"], 9),
            abs(x["distance_pct"]),
            -x["est_rr"],
            x["ticker"],
        )
    )
    deduped: list[dict[str, Any]] = []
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
        deduped.append(item)
    deduped.sort(
        key=lambda x: (
            _POSSIBLE_STATUS_PRIORITY.get(x["status"], 9),
            0 if x["timeframe"] == "M" else 1,
            abs(x["distance_pct"]),
            -x["est_rr"],
            x["ticker"],
        )
    )
    return deduped


def scan_possible_setups_now(req: PossibleScanRequest) -> list[dict[str, Any]]:
    """
    Surface developing, near-trigger, and near-R/R (3.0x-4.99x) 'Possible Setups Right Now'
    across Weekly and Monthly charts so the trader sees every emerging JDB opportunity
    clearly distinguished from strict Tier 1 / Tier 2 picks.
    """
    possible: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str]] = set()

    def _add(item: dict[str, Any], rvol_val: float = 0.30) -> None:
        key = (item["ticker"], item["timeframe"], item["setup_type"])
        if key in seen_keys:
            return
        seen_keys.add(key)
        ref_px = (
            item["trigger_level"]
            if item["status"] in ("NEAR_RR_ARMED_C2", "DEFERRED_BY_SECTOR_CAP")
            else item["last_close"]
        )
        proposals = req.build_proposals_fn(
            item["ticker"], item["direction"], ref_px, item["stop"], item["target"], rvol_val, req.acfg
        )
        for pk, pv in proposals.items():
            item.setdefault(pk, pv)
        possible.append(item)

    for item in req.tier1_deferred:
        _add(
            {
                "ticker": item["ticker"], "category": item["category"], "timeframe": item["timeframe"],
                "setup_type": item["component"], "direction": item["direction"],
                "status": "DEFERRED_BY_SECTOR_CAP", "as_of": item["as_of"],
                "last_close": item["last_close"], "trigger_level": item["signal_entry"],
                "distance_pct": item["pct_from_entry"], "stop": item["stop"], "target": item["target"],
                "est_rr": item["live_rr_at_close"],
                "why_possible": f"Valid Tier 1 setup (Score {item['score']}) deferred by Max {req.acfg.max_per_category}/Category cap",
                "what_to_wait_for": "Take if you prefer this ticker over a higher-scored pick in the same sector",
            }
        )
    for item in req.tier2_deferred:
        _add(
            {
                "ticker": item["ticker"], "category": item["category"], "timeframe": "W",
                "setup_type": "C2_FIB50_SHORT", "direction": "short",
                "status": "DEFERRED_BY_SECTOR_CAP", "as_of": item["as_of"],
                "last_close": item["last_close"], "trigger_level": item["limit_entry_50"],
                "distance_pct": item["bounce_needed_pct"], "stop": item["stop_70"], "target": item["target_ma200"],
                "est_rr": item["expected_rr"],
                "why_possible": f"Valid >=5x Armed C2 setup deferred by Max {req.acfg.max_per_category}/Category cap",
                "what_to_wait_for": f"Watch for bounce to {item['limit_entry_50']} (+{item['bounce_needed_pct']:.1f}%)",
            }
        )

    scfg_relaxed = StrategyConfig(min_rr=3.0, use_cake_cherry=False)
    tf_maps: tuple[tuple[Literal["W", "M"], dict[str, list[Bar]]], ...] = (("W", req.bars_weekly), ("M", req.bars_monthly))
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
            ma200 = eng.mas["SMA200"][last_t]
            if ma200 is None:
                continue
            rvol = eng.rvol[last_t]
            cat = req.cat_map.get(sym, "Uncategorized")
            sym_shorts_allowed = req.shorts_allowed or (is_direct_future_symbol(sym) and cat != "Futures_Indices")
            ctx = _BarScanCtx(
                sym=sym,
                cat=cat,
                tf=tf,
                eng=eng,
                last_t=last_t,
                last_bar=last_bar,
                ma200=ma200,
                shorts_allowed=sym_shorts_allowed,
                scfg_relaxed=scfg_relaxed,
                acfg=req.acfg,
            )

            if tf == "W" and sym_shorts_allowed and c2.armed and sym not in req.tier2_tickers:
                c2_item = _possible_near_rr_c2(ctx, c2)
                if c2_item is not None:
                    _add(c2_item, rvol_val=rvol)

            if (sym, tf) not in req.tier1_tickers:
                c1_item = _possible_c1_long(ctx)
                if c1_item is not None:
                    _add(c1_item, rvol_val=rvol)
                for bb_item in _possible_c3_bollinger(ctx):
                    _add(bb_item, rvol_val=rvol)

    return _deduplicate_monthly_priority(possible)
