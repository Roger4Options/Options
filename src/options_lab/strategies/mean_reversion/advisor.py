"""
Connors RSI(2) + Internal Bar Strength (IBS) Daily & Weekly Advisor / Scanner.

Evaluates live daily & weekly CME Micro-backed ETFs (SPY/MES, QQQ/MNQ, IWM/M2K, DIA/MYM, GLD/MGC)
and writes reports/rsi2_ibs_action_plan.md + out/rsi2_ibs_action_plan.json.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
from typing import Any

from options_lab.core.data import Bar, load_or_fetch_yahoo_bars, resample_bars
from options_lab.core.indicators import compute_rsi
from options_lab.core.instruments import CME_FUTURES_SPECS
from options_lab.core.paths import resolve_workspace_root
from options_lab.strategies.mean_reversion.backtest import (
    DEFAULT_MR_SYMBOLS,
    RSI2IBSConfig,
    compute_atr,
    compute_ibs,
    compute_sma,
    run_rsi2_ibs_backtest,
)


def evaluate_ticker_snapshot(
    symbol: str,
    bars: list[Bar],
    cfg: RSI2IBSConfig,
    timeframe: str = "D",
) -> dict[str, Any]:
    """Evaluate latest completed bar for RSI(2) + IBS entry, approaching, or stand-down status."""
    spec = CME_FUTURES_SPECS[symbol.upper()]
    closes = [b.close for b in bars]
    rsi2 = compute_rsi(closes, 2)
    trend_len = 200 if timeframe == "D" else 50
    sma_trend = compute_sma(closes, trend_len)
    sma5 = compute_sma(closes, 5)
    atr14 = compute_atr(bars, 14)

    i = len(bars) - 1
    b = bars[i]
    tr_ma = sma_trend[i]
    s5 = sma5[i]
    atr = atr14[i] or (b.close * 0.015)
    r2_cur = rsi2[i]
    r2 = float(r2_cur) if r2_cur is not None else 50.0
    ibs_val = round(compute_ibs(b), 3)
    above_trend = (tr_ma is None) or (b.close > tr_ma)

    rsi_thr = cfg.daily_rsi_threshold if timeframe == "D" else cfg.weekly_rsi_threshold
    ibs_thr = cfg.daily_ibs_threshold if timeframe == "D" else cfg.weekly_ibs_threshold

    pt_val = float(spec["micro_pt_val"]) * float(spec["price_mult"])
    stop_px = round(b.close - cfg.stop_atr_mult * atr, 2)
    risk_per_micro = round((b.close - stop_px) * pt_val, 0)
    max_risk_usd = cfg.account_size * cfg.risk_pct_per_trade
    max_margin_usd = cfg.account_size * cfg.max_margin_pct
    qty = min(int(max_risk_usd // max(risk_per_micro, 1.0)), int(max_margin_usd // float(spec["micro_margin"])))
    if qty == 0 and risk_per_micro <= max_risk_usd * 1.5 and float(spec["micro_margin"]) <= max_margin_usd:
        qty = 1
    fits_micro = qty >= 1

    if not above_trend:
        status = "STAND_DOWN_BEAR"
        action_note = f"Close {b.close:.2f} < {'SMA200' if timeframe == 'D' else 'W-SMA50'} ({tr_ma:.2f}) — no dip buying in downtrend"
    elif r2 < rsi_thr and ibs_val < ibs_thr:
        status = "ENTER_LONG" if fits_micro else "ENTER_LONG_USE_SPREAD"
        fut_entry = round(b.close * float(spec["price_mult"]), 1)
        fut_stop = round(stop_px * float(spec["price_mult"]), 1)
        sma5_str = f"{s5:.2f}" if s5 is not None else "n/a"
        action_note = (
            f"BUY {qty}x {spec['micro']} @ ~{fut_entry:,.1f} | SL ~{fut_stop:,.1f} "
            f"(Risk ~${risk_per_micro * qty:,.0f}, Margin ~${float(spec['micro_margin']) * qty:,.0f}) | "
            f"Exit: Close > Prev High ({b.high:.2f}) or SMA5 ({sma5_str}) or {cfg.max_hold_bars}d"
            if fits_micro
            else f"Signal active but 1x {spec['micro']} stop (${risk_per_micro:,.0f}) > 1R (${max_risk_usd:,.0f}) -> use 21-DTE ATM Bull Call Spread"
        )
    elif r2 < (rsi_thr + 15.0) or ibs_val < (ibs_thr + 0.10):
        status = "APPROACHING"
        action_note = f"Watching pullback (need RSI(2) < {rsi_thr:.0f} AND IBS < {ibs_thr:.2f})"
    else:
        status = "NEUTRAL"
        action_note = "Extended / mid-range — wait for sharp 2-day washout"

    return {
        "symbol": symbol,
        "micro": spec["micro"],
        "timeframe": timeframe,
        "as_of": b.date.isoformat(),
        "close": round(b.close, 2),
        "prev_high": round(b.high, 2),
        "trend_ma": round(tr_ma, 2) if tr_ma is not None else None,
        "above_trend": above_trend,
        "sma5": round(s5, 2) if s5 is not None else None,
        "atr14": round(atr, 2),
        "rsi2": round(r2, 1),
        "ibs": ibs_val,
        "status": status,
        "stop_price": stop_px,
        "recommended_qty": qty,
        "risk_usd": round(risk_per_micro * max(1, qty), 0),
        "margin_usd": round(float(spec["micro_margin"]) * max(1, qty), 0),
        "action_note": action_note,
    }


def run_rsi2_ibs_scanner(
    bars_by_symbol: dict[str, list[Bar]],
    cfg: RSI2IBSConfig,
    include_backtest: bool = True,
) -> dict[str, Any]:
    """Run both Daily (primary) and Weekly (swing) RSI(2)+IBS scans across the CME Micro universe."""
    daily_rows: list[dict[str, Any]] = []
    weekly_rows: list[dict[str, Any]] = []
    bt_daily: list[dict[str, Any]] = []

    for sym, daily_bars in bars_by_symbol.items():
        d_bars = resample_bars(daily_bars, "D", drop_incomplete=True)
        if len(d_bars) < 210:
            continue
        daily_rows.append(evaluate_ticker_snapshot(sym, d_bars, cfg, timeframe="D"))
        w_bars = resample_bars(daily_bars, "W", drop_incomplete=True)
        if len(w_bars) >= 55:
            weekly_rows.append(evaluate_ticker_snapshot(sym, w_bars, cfg, timeframe="W"))
        if include_backtest:
            bt_daily.append(run_rsi2_ibs_backtest(sym, d_bars, cfg, timeframe="D"))

    prio = {"ENTER_LONG": 0, "ENTER_LONG_USE_SPREAD": 1, "APPROACHING": 2, "NEUTRAL": 3, "STAND_DOWN_BEAR": 4}
    daily_rows.sort(key=lambda r: (prio.get(r["status"], 9), r["rsi2"]))
    weekly_rows.sort(key=lambda r: (prio.get(r["status"], 9), r["rsi2"]))

    as_of = daily_rows[0]["as_of"] if daily_rows else dt.date.today().isoformat()
    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "as_of": as_of,
        "account_size": cfg.account_size,
        "risk_1r_usd": round(cfg.account_size * cfg.risk_pct_per_trade, 2),
        "daily_scan": daily_rows,
        "weekly_scan": weekly_rows,
        "backtest_15y_daily": bt_daily,
    }


def render_rsi2_ibs_markdown(report: dict[str, Any]) -> str:
    """Render clean Markdown Daily & Weekly RSI(2)+IBS Action Plan."""
    lines = [
        f"# Connors `RSI(2) + IBS` Daily & Weekly Mean-Reversion Plan (`{report['as_of']}`)",
        "",
        f"*Generated: `{report['generated_at']}` | Account: **`${report['account_size']:,.0f}`** | Risk/Trade: **`${report['risk_1r_usd']:,.0f}`** (`<= 3%`) | Vehicle: **CME Micro Futures (`MES`/`MNQ`/`M2K`/`MYM`/`MGC`)***",
        "",
        "> **Entry Rules (Daily):** `Close > SMA200` AND `RSI(2) < 10` AND `IBS < 0.25`. **Exit:** First of `Close > Prev High`, `Close > SMA5`, `RSI(2) > 70`, hard stop `-3×ATR(14)`, or `7` trading days max.",
        "",
        "---",
        "",
        "## 1. Daily Scan (Primary — 15y Validated)",
        "",
        "| Ticker (Micro) | Status | Close | `SMA200` | `RSI(2)` | `IBS` | Stop (`-3×ATR`) | Ticket / Action |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for r in report["daily_scan"]:
        lines.append(
            f"| **{r['symbol']}** (`{r['micro']}`) | **`{r['status']}`** | `{r['close']:.2f}` | "
            f"`{'ABOVE' if r['above_trend'] else 'BELOW'}` (`{r['trend_ma']}`) | **`{r['rsi2']}`** | **`{r['ibs']:.2f}`** | "
            f"`{r['stop_price']:.2f}` | {r['action_note']} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 2. Weekly Scan (Multi-Week Swing Pullbacks)",
            "",
            "| Ticker (Micro) | Status | W-Close | `W-SMA50` | `W-RSI(2)` | `W-IBS` | Stop (`-3×ATR`) | Action |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
        ]
    )
    for r in report["weekly_scan"]:
        lines.append(
            f"| **{r['symbol']}** (`{r['micro']}`) | **`{r['status']}`** | `{r['close']:.2f}` | "
            f"`{'ABOVE' if r['above_trend'] else 'BELOW'}` (`{r['trend_ma']}`) | **`{r['rsi2']}`** | **`{r['ibs']:.2f}`** | "
            f"`{r['stop_price']:.2f}` | {r['action_note']} |"
        )

    if report.get("backtest_15y_daily"):
        lines.extend(
            [
                "",
                "---",
                "",
                "## 3. 15-Year Daily Backtest Context (Net of IBKR Micro Fees & Slippage)",
                "",
                "| Ticker (Micro) | Trades | Win Rate | Profit Factor | Net CAGR | Total Ret | Max DD | Sharpe | Avg Hold | 15y Costs |",
                "| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |",
            ]
        )
        for bt in report["backtest_15y_daily"]:
            lines.append(
                f"| **{bt['symbol']}** (`{bt['micro']}`) | `{bt['trades']}` | `{bt['win_rate_pct']}%` | "
                f"**`{bt['profit_factor']}`** | `{bt['cagr_pct']:+.1f}%` | `{bt['total_return_pct']:+.1f}%` | "
                f"`{bt['max_dd_pct']}%` | `{bt['sharpe']}` | `{bt['avg_hold_bars']}d` | `${bt['total_costs_usd']:,.0f}` |"
            )

    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="run.py mr", description="Connors RSI(2)+IBS Daily & Weekly Mean-Reversion Scanner")
    p.add_argument("--account", type=float, default=20_000.0, help="Account size in USD (default: 20000)")
    p.add_argument("--risk", type=float, default=0.03, help="Max risk fraction per trade (default: 0.03)")
    p.add_argument("--symbols", type=str, default=",".join(DEFAULT_MR_SYMBOLS), help="Comma-separated CME-backed ETFs")
    p.add_argument("--refresh-cache", action="store_true", help="Refresh Yahoo Finance daily cache")
    p.add_argument("--no-backtest", action="store_true", help="Skip 15y backtest summary for instant scan")
    p.add_argument("--md-out", type=Path, default=Path("reports/rsi2_ibs_action_plan.md"))
    p.add_argument("--json-out", type=Path, default=Path("out/rsi2_ibs_action_plan.json"))
    args = p.parse_args(argv)

    root = resolve_workspace_root()
    cache_dir = root / "data" / "cache"
    syms = [s.strip().upper() for s in args.symbols.split(",") if s.strip().upper() in CME_FUTURES_SPECS]
    bars_map: dict[str, list[Bar]] = {}
    for s in syms:
        bars_map[s] = load_or_fetch_yahoo_bars(s, years=15, cache_dir=cache_dir, refresh_cache=args.refresh_cache)

    cfg = RSI2IBSConfig(account_size=args.account, risk_pct_per_trade=args.risk)
    rep = run_rsi2_ibs_scanner(bars_map, cfg, include_backtest=not args.no_backtest)
    md = render_rsi2_ibs_markdown(rep)

    md_path = args.md_out if args.md_out.is_absolute() else (root / args.md_out)
    json_path = args.json_out if args.json_out.is_absolute() else (root / args.json_out)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(md, encoding="utf-8")
    json_path.write_text(json.dumps(rep, indent=2), encoding="utf-8")

    print(f"[RSI2+IBS Scanner] Wrote {md_path} and {json_path} (As of {rep['as_of']})")
    for r in rep["daily_scan"]:
        print(f"  [DAILY]  {r['symbol']:<4} ({r['micro']:<3}) | {r['status']:<21} | Close {r['close']:<7.2f} | RSI(2)={r['rsi2']:<5.1f} | IBS={r['ibs']:.2f} | {r['action_note']}")
    return 0
