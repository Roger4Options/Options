"""
Data Driven Options (datadrivenoptions.com) — Standalone Weekly Plan Advisor.

Generates a clean, EU-friendly weekly Markdown & JSON action plan for the Top 3 validated
DataDrivenOptions strategies (DDO_CPS, DDO_BWBF, DDO_1122) with:
  - Live VRP (IV - 20d RVol), IV Cap, and SMA200 macro regime checks
  - OCC/CBOE holiday-adjusted option expirations (never schedules Christmas / New Year's Fridays)
  - Exact IBKR-ready option legs, structural BPR, TP / SL / Time Exit rules
  - Explicit Fee-to-Target drag guard (flags small-lot XSP fee traps automatically)
  - 12-year validated backtest context embedded alongside live weekly tickets

NOTE: Strictly standalone weekly plan (NOT wired into the live Web App yet).
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
from pathlib import Path
from typing import Any, Optional

from options_lab.app.market_feed import is_us_market_holiday
from options_lab.core.data import Bar
from options_lab.strategies.ddo.backtest import (
    DDOBacktestConfig,
    StrategyId,
    build_ddo_structure,
    run_ddo_backtest,
)
from options_lab.strategies.jdb.backtest import compute_realized_vol
from options_lab.strategies.timeflies.backtest import load_symbol_and_vol_series

ALL_DDO_STRATEGIES: tuple[StrategyId, ...] = ("DDO_CPS", "DDO_BWBF", "DDO_1122")


@dataclasses.dataclass
class DDOAdvisorConfig:
    account_size: float = 20_000.0
    symbol: str = "XSP"                         # "XSP" for small accounts ($20k), "^GSPC" (SPX) for >=$100k
    max_bpr_per_tranche_pct: float = 0.15       # 15% BPR per weekly tranche ($3,000 on $20k)
    max_iv_cap_pct: float = 30.0
    require_positive_vrp: bool = True
    require_above_ma200: bool = True
    max_fee_drag_pct: float = 25.0              # Flag fee trap if RT commission+slip > 25% of TP
    commission_per_contract: float = 1.15
    slip_per_leg_usd: float = 1.50
    years_backtest: int = 12


def _snap_to_trading_friday(as_of: dt.date, target_dte: int) -> dt.date:
    """Snap target_dte to the nearest Friday expiry, rolling back off NYSE holidays (OCC rule)."""
    d = as_of + dt.timedelta(days=target_dte)
    # Snap to nearest Friday (weekday == 4)
    delta = (4 - d.weekday()) % 7
    if delta > 3:
        d -= dt.timedelta(days=7 - delta)
    else:
        d += dt.timedelta(days=delta)
    while d.weekday() >= 5 or is_us_market_holiday(d):
        d -= dt.timedelta(days=1)
    return d


def run_ddo_weekly_advisor(
    bars: list[Bar],
    vol_map: dict[dt.date, float],
    profile: dict[str, Any],
    acfg: DDOAdvisorConfig,
    include_backtest: bool = True,
) -> dict[str, Any]:
    """Evaluate current regime & build weekly action tickets for all 3 DDO strategies."""
    last_bar = bars[-1]
    as_of = last_bar.date
    spot = last_bar.close
    closes = [b.close for b in bars]
    rvol_20 = compute_realized_vol(closes, 252.0, window=20)[-1]
    atm_iv = vol_map.get(as_of, rvol_20 * 1.15)
    atm_iv_pct = round(atm_iv * 100.0, 2)
    rvol_pct = round(rvol_20 * 100.0, 2)
    vrp_pts = round(atm_iv_pct - rvol_pct, 2)
    sma200 = round(sum(closes[-200:]) / 200.0, 2) if len(closes) >= 200 else None
    above_ma200 = (sma200 is None) or (spot >= sma200)
    # On 1/10th-size XSP, enforce >=5pt strike step so spreads avoid 1pt commission traps
    eff_profile = dict(profile)
    if acfg.symbol.upper() == "XSP" and float(eff_profile.get("strike_step", 1.0)) < 5.0:
        eff_profile["strike_step"] = 5.0
    step = float(eff_profile["strike_step"])

    proposals: list[dict[str, Any]] = []
    for strat in ALL_DDO_STRATEGIES:
        st = build_ddo_structure(strat, as_of, spot, atm_iv, step)
        # Snap expiry & exit date to real holiday-adjusted U.S. trading days
        real_exp = _snap_to_trading_friday(as_of, st["dte"])
        exit_d = real_exp - dt.timedelta(days=st["exit_dte"])
        while exit_d.weekday() >= 5 or is_us_market_holiday(exit_d):
            exit_d -= dt.timedelta(days=1)

        tranche_budget = acfg.account_size * acfg.max_bpr_per_tranche_pct
        lots = int(tranche_budget // st["bpr_per_lot_usd"])
        fits_budget = lots >= 1
        display_lots = max(1, lots)
        total_bpr = round(st["bpr_per_lot_usd"] * display_lots, 2)
        total_tp = round(st["tp_per_lot_usd"] * display_lots, 2)
        total_sl = round(st["sl_per_lot_usd"] * display_lots, 2)
        rt_cost = round(
            display_lots * st["leg_contracts_per_lot"] * 2.0 * (acfg.commission_per_contract + acfg.slip_per_leg_usd),
            2,
        )
        fee_drag_pct = round((rt_cost / total_tp) * 100.0, 1) if total_tp > 0 else 100.0

        # Determine verdict
        reasons: list[str] = []
        if acfg.require_positive_vrp and vrp_pts < 0.0:
            verdict = "STAND_DOWN_NEG_VRP"
            reasons.append(f"Negative VRP ({vrp_pts:+.1f} pts < 0) — options underpriced vs realized vol")
        elif atm_iv_pct > acfg.max_iv_cap_pct:
            verdict = "STAND_DOWN_HIGH_IV"
            reasons.append(f"ATM IV {atm_iv_pct:.1f}% > {acfg.max_iv_cap_pct:.0f}% cap")
        elif acfg.require_above_ma200 and not above_ma200:
            verdict = "STAND_DOWN_BELOW_MA200"
            reasons.append(f"Spot {spot:.2f} < SMA200 {sma200:.2f} (macro downtrend)")
        elif not fits_budget:
            verdict = "SKIP_BPR_EXCEEDS_TRANCHE"
            reasons.append(f"1-lot BPR ${st['bpr_per_lot_usd']:,.0f} > {acfg.max_bpr_per_tranche_pct*100:.0f}% tranche budget (${tranche_budget:,.0f})")
        elif fee_drag_pct > acfg.max_fee_drag_pct:
            verdict = "STAND_DOWN_FEE_TRAP"
            reasons.append(f"RT cost ${rt_cost:.2f} is {fee_drag_pct:.1f}% of TP (${total_tp:.0f} > {acfg.max_fee_drag_pct:.0f}% limit)")
        else:
            verdict = "ENTER_WEEKLY_TRANCHE"
            reasons.append(f"All guards passed (VRP {vrp_pts:+.1f}, IV {atm_iv_pct:.1f}%, Fee drag {fee_drag_pct:.1f}%)")

        bt_summary: Optional[dict[str, Any]] = None
        if include_backtest:
            bt_cfg = DDOBacktestConfig(
                strategy=strat,
                symbol=acfg.symbol,
                initial_capital=acfg.account_size,
                max_bpr_allocation_pct=acfg.max_bpr_per_tranche_pct,
                max_concurrent_trades=3,
                max_iv_cap=acfg.max_iv_cap_pct / 100.0,
                require_positive_vrp=acfg.require_positive_vrp,
                require_above_ma200=acfg.require_above_ma200,
                commission_per_contract=acfg.commission_per_contract,
                slip_per_leg_usd=acfg.slip_per_leg_usd,
                years=acfg.years_backtest,
            )
            bt_summary = run_ddo_backtest(bars, vol_map, eff_profile, bt_cfg)

        proposals.append(
            {
                "strategy": strat,
                "name": st["name"],
                "verdict": verdict,
                "reasons": reasons,
                "expiry": real_exp.isoformat(),
                "dte_calendar": (real_exp - as_of).days,
                "hard_exit_date": exit_d.isoformat(),
                "exit_dte": st["exit_dte"],
                "recommended_lots": lots,
                "display_lots": display_lots,
                "bpr_per_lot_usd": st["bpr_per_lot_usd"],
                "total_bpr_usd": total_bpr,
                "net_credit_per_lot_usd": st["net_credit_usd"],
                "tp_usd": total_tp,
                "sl_usd": total_sl,
                "tp_roc_pct": round((total_tp / total_bpr) * 100.0, 1) if total_bpr > 0 else 0.0,
                "est_rt_cost_usd": rt_cost,
                "fee_drag_pct": fee_drag_pct,
                "label": st["label"].replace(st["expiry"].isoformat(), real_exp.isoformat()),
                "strikes": st["strikes"],
                "backtest_12y": bt_summary,
            }
        )

    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "as_of": as_of.isoformat(),
        "symbol": acfg.symbol,
        "account_size": acfg.account_size,
        "tranche_budget_usd": round(acfg.account_size * acfg.max_bpr_per_tranche_pct, 2),
        "regime": {
            "spot": round(spot, 2),
            "sma200": sma200,
            "above_ma200": above_ma200,
            "atm_iv_pct": atm_iv_pct,
            "rvol_20d_pct": rvol_pct,
            "vrp_pts": vrp_pts,
            "max_iv_cap_pct": acfg.max_iv_cap_pct,
        },
        "proposals": proposals,
    }


def render_ddo_weekly_markdown(report: dict[str, Any]) -> str:
    """Render a clean operator-ready Markdown weekly action plan for the Top 3 DDO strategies."""
    reg = report["regime"]
    lines = [
        f"# Data Driven Options (`datadrivenoptions.com`) — Weekly Action Plan (`{report['as_of']}`)",
        "",
        f"*Generated: `{report['generated_at']}` | Underlying: **`{report['symbol']}`** | Account: **`${report['account_size']:,.0f}`** | Tranche Cap: **`${report['tranche_budget_usd']:,.0f}`** (`<= 3` staggered tranches)*",
        "",
        "> **Scope Note:** Standalone weekly plan only — not yet integrated into the live Web App.",
        "",
        "---",
        "",
        "## 1. Current Market & Volatility Regime",
        "",
        f"| Underlying | Spot | `SMA200` Trend | ATM IV | 20d RVol | **VRP (`IV − RV`)** | IV Cap |",
        f"| :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        f"| **`{report['symbol']}`** | `{reg['spot']:,.2f}` | `{'ABOVE' if reg['above_ma200'] else 'BELOW'}` (`{reg['sma200']}`) | `{reg['atm_iv_pct']:.1f}%` | `{reg['rvol_20d_pct']:.1f}%` | **`{reg['vrp_pts']:+.1f} pts`** | `<= {reg['max_iv_cap_pct']:.0f}%` |",
        "",
        "---",
        "",
        "## 2. Weekly Proposals — Top 3 Validated Strategies",
        "",
        "| Strategy | Verdict | Lots | Expiry (`DTE`) | Hard Exit | BPR | Target (`TP`) | Stop (`SL`) | Fee Drag | Order Ticket |",
        "| :--- | :---: | :-: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for p in report["proposals"]:
        lines.append(
            f"| **{p['strategy']}** ({p['name']}) | **`{p['verdict']}`** | `{p['recommended_lots']}x` | "
            f"`{p['expiry']}` (`{p['dte_calendar']}d`) | `{p['hard_exit_date']}` (`{p['exit_dte']} DTE`) | "
            f"`${p['total_bpr_usd']:,.0f}` | `+$ {p['tp_usd']:,.0f}` (`+{p['tp_roc_pct']}%`) | "
            f"`-${abs(p['sl_usd']):,.0f}` | `{p['fee_drag_pct']}%` | `{p['label']}` |"
        )

    lines.extend(["", "### Guardrail & Rolling Management Notes"])
    for p in report["proposals"]:
        lines.append(f"- **`{p['strategy']}` (`{p['verdict']}`):** {'; '.join(p['reasons'])}")
    lines.extend(
        [
            "- **Rolling Rule (`DDO_CPS`):** Do **not** roll mechanically every 7 days (12y backtest: `PF 1.17–1.27`, 2×–4× fee drag). Roll out to a fresh `42-DTE` `20/13Δ` spread **at `21 DTE` or `50% TP`** when regime guards pass (`PF 1.61`, `+13.7%` Net CAGR), and cut at `2×` credit loss rather than forcing a deep-ITM debit roll.",
            "- **Exit Discipline (`DDO_BWBF` / `DDO_1122`):** Harvest at `+10%` BPR TP, cut at `-20%` BPR SL, or exit cleanly at `7 DTE` (`BWBF`) / `14 DTE` (`1-1-2-2`).",
        ]
    )

    if any(p.get("backtest_12y") for p in report["proposals"]):
        lines.extend(
            [
                "",
                "---",
                "",
                "## 3. 12-Year Backtest Context (Same Account & Guards, Net of IBKR Fees & Slippage)",
                "",
                "| Strategy | Period | Trades | Win Rate | Profit Factor | Net CAGR | Max DD | Sharpe | Avg Hold |",
                "| :--- | :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: |",
            ]
        )
        for p in report["proposals"]:
            bt = p.get("backtest_12y")
            if not bt:
                continue
            lines.append(
                f"| **`{p['strategy']}`** | `{bt['period']}` | `{bt['trades']}` | `{bt['win_rate_pct']}%` | "
                f"**`{bt['profit_factor']}`** | `{bt['cagr_pct']:+.1f}%` | `{bt['max_dd_pct']}%` | "
                f"`{bt['sharpe']}` | `{bt['avg_hold_days']}d` |"
            )

    lines.append("")
    return "\n".join(lines)


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="run.py ddo", description="DataDrivenOptions Top-3 Weekly Plan Advisor")
    p.add_argument("--symbol", choices=["XSP", "^GSPC", "^RUT"], default="XSP", help="Underlying index (default: XSP for $20k)")
    p.add_argument("--account", type=float, default=20_000.0, help="Account size in USD (default: 20000)")
    p.add_argument("--tranche-pct", type=float, default=0.15, help="Max BPR fraction per weekly tranche (default: 0.15)")
    p.add_argument("--no-ma200", action="store_true", help="Disable Close > SMA200 trend filter")
    p.add_argument("--no-backtest", action="store_true", help="Skip 12-year backtest context for faster run")
    p.add_argument("--refresh-cache", action="store_true", help="Refresh Yahoo Finance cache")
    p.add_argument("--md-out", type=Path, default=Path("reports/ddo_weekly_action_plan.md"))
    p.add_argument("--json-out", type=Path, default=Path("out/ddo_weekly_action_plan.json"))
    args = p.parse_args(argv)

    root = Path(__file__).resolve().parents[4]
    cache_dir = root / "data" / "cache"
    bars, vol_map, prof = load_symbol_and_vol_series(args.symbol, 12, cache_dir, args.refresh_cache)
    acfg = DDOAdvisorConfig(
        account_size=args.account,
        symbol=args.symbol,
        max_bpr_per_tranche_pct=args.tranche_pct,
        require_above_ma200=not args.no_ma200,
    )
    rep = run_ddo_weekly_advisor(bars, vol_map, prof, acfg, include_backtest=not args.no_backtest)
    md = render_ddo_weekly_markdown(rep)

    md_path = args.md_out if args.md_out.is_absolute() else (root / args.md_out)
    json_path = args.json_out if args.json_out.is_absolute() else (root / args.json_out)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(md, encoding="utf-8")
    json_path.write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(f"[DDO Weekly Plan] Wrote {md_path} and {json_path}")
    for pr in rep["proposals"]:
        print(f"  - {pr['strategy']:<8} | {pr['verdict']:<24} | {pr['recommended_lots']}x | Exp {pr['expiry']} | BPR ${pr['total_bpr_usd']:,.0f} | TP +${pr['tp_usd']:,.0f} | FeeDrag {pr['fee_drag_pct']}%")
    return 0
