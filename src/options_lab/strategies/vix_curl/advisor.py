"""
VIX Panic Spike Mean-Reversion (`VIX Curl`) Daily Advisor & Scanner.

Evaluates live `^VIX` + `SPY`/`XSP` regime, detects panic spikes (`>= 25` / `>= 28`) and
curl-down exhaustion (`>= 5%` / `>= 6%` off 5-day VIX peak), proposes OCC holiday-safe
30-DTE `XSP` 10-pt Bull Put Spread (B1) and `1x MES` Relief Bounce (B2) tickets,
and writes reports/vix_curl_action_plan.md + out/vix_curl_action_plan.json.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
from typing import Any

from options_lab.core.calendar import snap_occ_friday_expiry as _snap_friday_expiry
from options_lab.core.data import Bar, load_or_fetch_yahoo_bars
from options_lab.core.indicators import compute_atr
from options_lab.core.instruments import CME_FUTURES_SPECS
from options_lab.core.paths import resolve_workspace_root
from options_lab.core.pricing import black_scholes_price as bs_price
from options_lab.strategies.vix_curl.backtest import (
    VixCurlConfig,
    _align_spy_and_vix,
    _solve_put_strike_by_delta,
    compute_days_since_rolling_high,
    run_vix_curl_b1_backtest,
    run_vix_curl_b2_backtest,
)

# Friday expiry snapping imported cleanly from options_lab.core.calendar (_snap_friday_expiry)


def evaluate_vix_curl_snapshot(
    spy_bars: list[Bar],
    vix_bars: list[Bar],
    cfg: VixCurlConfig,
) -> dict[str, Any]:
    """Evaluate current ^VIX panic/curl state and generate live B1 (XSP) & B2 (MES) tickets."""
    bars, vixes = _align_spy_and_vix(spy_bars, vix_bars)
    if len(bars) < 20:
        raise ValueError("Need at least 20 aligned SPY and ^VIX daily bars.")

    last_bar = bars[-1]
    vix_now = vixes[-1]
    vix_5d_peak = max(vixes[-cfg.peak_lookback_days - 1 : -1])
    curl_drop_pct = ((vix_5d_peak - vix_now) / vix_5d_peak) if vix_5d_peak > 0 else 0.0
    days_off_hi = compute_days_since_rolling_high(bars, cfg.prolonged_bear_high_window)[-1]
    is_prolonged_bear = bool(
        cfg.prolonged_bear_days_threshold > 0 and days_off_hi >= cfg.prolonged_bear_days_threshold
    )

    atr14 = compute_atr(bars, 14)[-1] or (last_bar.close * 0.015)
    iv = max(0.08, vix_now / 100.0)
    exp_date = _snap_friday_expiry(last_bar.date, cfg.b1_dte)
    actual_dte = max(1, (exp_date - last_bar.date).days)
    t_yr = actual_dte / 365.0

    # B1 (XSP 10-pt 30-DTE 25-delta Bull Put Spread — 0.5x BPR in Prolonged Bear)
    k_short = _solve_put_strike_by_delta(last_bar.close, t_yr, cfg.risk_free_rate, iv, 0.25, step=1.0)
    k_long = k_short - cfg.b1_spread_width
    sp_px = bs_price(last_bar.close, k_short, t_yr, cfg.risk_free_rate, iv + 0.02, "put")
    lp_px = bs_price(last_bar.close, k_long, t_yr, cfg.risk_free_rate, iv + 0.03, "put")
    est_credit = round(max(0.0, sp_px - lp_px), 2)
    bpr_1 = round(max(100.0, (cfg.b1_spread_width - est_credit) * 100.0), 0)
    b1_bpr_mult = cfg.b1_prolonged_bear_bpr_mult if is_prolonged_bear else 1.0
    b1_qty = max(1, int((cfg.account_size * cfg.b1_max_bpr_pct * b1_bpr_mult) // bpr_1))

    # B2 (1x MES Relief Bounce)
    spec = CME_FUTURES_SPECS["SPY"]
    mes_entry = round(last_bar.close * float(spec["price_mult"]), 1)
    stop_spy = round(last_bar.close - cfg.b2_stop_atr_mult * atr14, 2)
    mes_stop = round(stop_spy * float(spec["price_mult"]), 1)
    pt_val = float(spec["micro_pt_val"]) * float(spec["price_mult"])
    mes_risk = round((last_bar.close - stop_spy) * pt_val, 0)
    vix_exit_target = round(vix_now * (1.0 - cfg.b2_vix_crush_exit_pct), 2)

    # Determine status
    bear_prefix = (
        f"[PROLONGED BEAR ({days_off_hi}d >= {cfg.prolonged_bear_days_threshold}d off 126d high) -> 0.5x BPR] "
        if is_prolonged_bear
        else ""
    )
    if vix_5d_peak >= cfg.vix_spike_threshold and curl_drop_pct >= cfg.b1_curl_drop_pct:
        b1_status = "ENTER_B1_XSP"
        b1_note = (
            f"{bear_prefix}SELL {b1_qty}x XSP {exp_date.isoformat()} ({actual_dte} DTE) "
            f"-{k_short:.0f}P / +{k_long:.0f}P | Est Credit ~${est_credit:.2f} | "
            f"BPR ~${bpr_1 * b1_qty:,.0f} | TP 50% (~${est_credit * 0.5:.2f}) | SL 2x | Exit 10 DTE"
        )
    elif vix_5d_peak >= cfg.vix_spike_threshold or vix_now >= cfg.vix_spike_threshold:
        b1_status = "ARMED_WAIT_CURL"
        req_vix = round(max(vix_5d_peak, vix_now) * (1.0 - cfg.b1_curl_drop_pct), 2)
        b1_note = f"{bear_prefix}Panic regime ACTIVE (5d Peak {vix_5d_peak:.2f} >= {cfg.vix_spike_threshold:.0f}) — wait for VIX close <= {req_vix:.2f} (-5% curl)"
    else:
        b1_status = "STAND_DOWN_CALM"
        b1_note = f"Calm regime (5d VIX Peak {vix_5d_peak:.2f} < {cfg.vix_spike_threshold:.0f}) — TimeFlies handles calm markets; VIX Curl stays flat"

    if is_prolonged_bear and cfg.b2_skip_prolonged_bear and (vix_5d_peak >= cfg.vix_spike_threshold or vix_now >= cfg.vix_spike_threshold):
        b2_status = "STAND_DOWN_PROLONGED_BEAR"
        b2_note = (
            f"Prolonged Bear Guard ({days_off_hi}d >= {cfg.prolonged_bear_days_threshold}d off 126d high) — "
            "skipping 1x MES relief bounce to avoid multi-month bear whipsaw (B1 reduced to 0.5x)"
        )
    elif vix_5d_peak >= cfg.vix_spike_threshold and curl_drop_pct >= cfg.b2_curl_drop_pct:
        b2_status = "ENTER_B2_MES"
        b2_note = (
            f"BUY 1x MES @ ~{mes_entry:,.1f} | Hard SL ~{mes_stop:,.1f} (Risk ~${mes_risk:,.0f}) | "
            f"Exit when VIX <= {vix_exit_target:.2f} (-20%) or {cfg.b2_max_hold_days}d"
        )
    elif vix_5d_peak >= cfg.vix_spike_threshold or vix_now >= cfg.vix_spike_threshold:
        b2_status = "ARMED_WAIT_CURL"
        req_vix = round(max(vix_5d_peak, vix_now) * (1.0 - cfg.b2_curl_drop_pct), 2)
        b2_note = f"Panic regime ACTIVE — wait for VIX close <= {req_vix:.2f} (-6% curl)"
    else:
        b2_status = "STAND_DOWN_CALM"
        b2_note = f"Calm regime (5d VIX Peak {vix_5d_peak:.2f} < {cfg.vix_spike_threshold:.0f}) — stay flat"

    return {
        "as_of": last_bar.date.isoformat(),
        "spy_close": round(last_bar.close, 2),
        "vix_close": round(vix_now, 2),
        "vix_5d_peak": round(vix_5d_peak, 2),
        "vix_curl_drop_pct": round(curl_drop_pct * 100.0, 2),
        "vix_threshold": cfg.vix_spike_threshold,
        "days_since_126d_high": days_off_hi,
        "prolonged_bear_threshold": cfg.prolonged_bear_days_threshold,
        "is_prolonged_bear": is_prolonged_bear,
        "market_stress_regime": "PROLONGED_BEAR" if is_prolonged_bear else "ACUTE_OR_NORMAL",
        "timeflies_handover_active": bool(vix_now >= 25.0 or vix_5d_peak >= 25.0),
        "b1": {
            "status": b1_status,
            "expiry": exp_date.isoformat(),
            "dte": actual_dte,
            "k_short": k_short,
            "k_long": k_long,
            "est_credit": est_credit,
            "bpr_total_usd": round(bpr_1 * b1_qty, 0),
            "qty": b1_qty,
            "action_note": b1_note,
        },
        "b2": {
            "status": b2_status,
            "mes_entry": mes_entry,
            "mes_stop": mes_stop,
            "risk_usd": mes_risk,
            "vix_exit_target": vix_exit_target,
            "action_note": b2_note,
        },
    }


def run_vix_curl_advisor(
    spy_bars: list[Bar],
    vix_bars: list[Bar],
    cfg: VixCurlConfig,
    include_backtest: bool = True,
) -> dict[str, Any]:
    snap = evaluate_vix_curl_snapshot(spy_bars, vix_bars, cfg)
    bt_rows: list[dict[str, Any]] = []
    if include_backtest:
        bt_rows.append(run_vix_curl_b1_backtest(spy_bars, vix_bars, cfg, vix_threshold=25.0))
        bt_rows.append(run_vix_curl_b1_backtest(spy_bars, vix_bars, cfg, vix_threshold=28.0))
        bt_rows.append(run_vix_curl_b2_backtest(spy_bars, vix_bars, cfg, vix_threshold=25.0))
        bt_rows.append(run_vix_curl_b2_backtest(spy_bars, vix_bars, cfg, vix_threshold=28.0))

    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "as_of": snap["as_of"],
        "account_size": cfg.account_size,
        "snapshot": snap,
        "backtest_15y": bt_rows,
    }


def render_vix_curl_markdown(report: dict[str, Any]) -> str:
    s = report["snapshot"]
    b1 = s["b1"]
    b2 = s["b2"]
    lines = [
        f"# VIX Panic Spike Mean-Reversion (`VIX Curl`) Plan (`{report['as_of']}`)",
        "",
        f"*Generated: `{report['generated_at']}` | Account: **`${report['account_size']:,.0f}`** | Trigger: `^VIX 5d Peak >= {s['vix_threshold']:.0f}` + Curl Down (`-5%` B1 / `-6%` B2)*",
        "",
        "> **Portfolio Role:** TimeFlies stands down when `^VIX > 25%`. VIX Panic Curl turns **ON** during those exact high-IV post-panic windows to harvest IV crush via defined-risk `XSP` Bull Put Spreads (`B1`) or a `1x MES` relief bounce (`B2`).",
        "",
        "---",
        "",
        "## 1. Live Regime & VIX Curl Monitor",
        "",
        "| Metric | Live Reading | Threshold / Rule |",
        "| :--- | :---: | :--- |",
        f"| **SPY / XSP Spot** | `{s['spy_close']:.2f}` | Underlying reference for `XSP` / `MES` |",
        f"| **`^VIX` Close** | **`{s['vix_close']:.2f}`** | Panic handover activates when `>= 25.0` |",
        f"| **`^VIX` 5-Day Peak** | **`{s['vix_5d_peak']:.2f}`** | Must reach `>= {s['vix_threshold']:.0f}` within prior 5 sessions |",
        f"| **Curl Off 5d Peak** | **`{s['vix_curl_drop_pct']:+.2f}%`** | Need `>= +5.0%` drop (B1) / `>= +6.0%` drop (B2) |",
        f"| **TimeFlies Handover** | **`{'ACTIVE (High-IV)' if s['timeflies_handover_active'] else 'CALM (TimeFlies On)'}`** | VIX Curl only fires during post-spike exhaustion |",
        f"| **Bear-Duration Guard** | **`{'PROLONGED BEAR' if s.get('is_prolonged_bear') else 'ACUTE / NORMAL'}`** (`{s.get('days_since_126d_high', 0)}d` off 126d high) | `>= {s.get('prolonged_bear_threshold', 63)}d` cuts B1 to `0.5x` BPR & skips B2 MES |",
        "",
        "---",
        "",
        "## 2. Live Variant Tickets",
        "",
        "| Variant | Status | Execution Ticket / Action |",
        "| :--- | :---: | :--- |",
        f"| **`B1` (`XSP` 10pt Put Spread — Primary)** | **`{b1['status']}`** | {b1['action_note']} |",
        f"| **`B2` (`1x MES` Relief Bounce)** | **`{b2['status']}`** | {b2['action_note']} |",
    ]

    if report.get("backtest_15y"):
        lines.extend(
            [
                "",
                "---",
                "",
                "## 3. 15-Year Backtest Context (Net of Commissions & Slippage)",
                "",
                "| Variant | Trades | Win Rate | Profit Factor | Net CAGR | Total Ret | Max DD | Sharpe | Avg Hold | 15y Costs |",
                "| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |",
            ]
        )
        for bt in report["backtest_15y"]:
            lines.append(
                f"| **{bt['variant']}** | `{bt['trades']}` | `{bt['win_rate_pct']}%` | "
                f"**`{bt['profit_factor']}`** | `{bt['cagr_pct']:+.1f}%` | `{bt['total_return_pct']:+.1f}%` | "
                f"`{bt['max_dd_pct']}%` | `{bt['sharpe']}` | `{bt['avg_hold_days']}d` | `${bt['total_costs_usd']:,.0f}` |"
            )

    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="run.py vix-curl", description="VIX Panic Spike Curl Scanner & Backtester")
    p.add_argument("--account", type=float, default=20_000.0, help="Account size in USD (default: 20000)")
    p.add_argument("--vix-threshold", type=float, default=25.0, help="VIX 5-day peak threshold (25.0 or 28.0)")
    p.add_argument("--refresh-cache", action="store_true", help="Refresh Yahoo Finance daily cache")
    p.add_argument("--no-backtest", action="store_true", help="Skip 15y backtest summary for instant scan")
    p.add_argument("--md-out", type=Path, default=Path("reports/vix_curl_action_plan.md"))
    p.add_argument("--json-out", type=Path, default=Path("out/vix_curl_action_plan.json"))
    args = p.parse_args(argv)

    root = resolve_workspace_root()
    cache_dir = root / "data" / "cache"
    spy_bars = load_or_fetch_yahoo_bars("SPY", years=15, cache_dir=cache_dir, refresh_cache=args.refresh_cache)
    vix_bars = load_or_fetch_yahoo_bars("^VIX", years=15, cache_dir=cache_dir, refresh_cache=args.refresh_cache)

    cfg = VixCurlConfig(account_size=args.account, vix_spike_threshold=args.vix_threshold)
    rep = run_vix_curl_advisor(spy_bars, vix_bars, cfg, include_backtest=not args.no_backtest)
    md = render_vix_curl_markdown(rep)

    md_path = args.md_out if args.md_out.is_absolute() else (root / args.md_out)
    json_path = args.json_out if args.json_out.is_absolute() else (root / args.json_out)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(md, encoding="utf-8")
    json_path.write_text(json.dumps(rep, indent=2), encoding="utf-8")

    s = rep["snapshot"]
    print(f"[VIX Curl Scanner] Wrote {md_path} and {json_path} (As of {rep['as_of']})")
    print(f"  [^VIX] Close={s['vix_close']:.2f} | 5d Peak={s['vix_5d_peak']:.2f} | Curl={s['vix_curl_drop_pct']:+.2f}%")
    print(f"  [B1]   {s['b1']['status']:<18} | {s['b1']['action_note']}")
    print(f"  [B2]   {s['b2']['status']:<18} | {s['b2']['action_note']}")
    return 0
