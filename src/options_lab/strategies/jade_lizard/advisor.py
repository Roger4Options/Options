"""
Defined-Risk Jade Lizard — Standalone Weekly Action Plan Advisor (CLI only).

Evaluates live XSP / ^GSPC (SPX) volatility & trend regime, checks the signature
zero-upside-risk rule (`Total Net Credit >= Call Spread Width`), snaps expiration to
OCC holiday-adjusted U.S. trading Fridays, enforces fee-to-target drag guards, and
writes reports/jade_lizard_action_plan.md + out/jade_lizard_action_plan.json.

NOTE: Strictly standalone CLI strategy (not wired into the live Web Desk).
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
from pathlib import Path
from typing import Any

from options_lab.core.calendar import is_us_market_holiday
from options_lab.core.calendar import snap_occ_friday_expiry as _snap_to_trading_friday
from options_lab.core.data import Bar
from options_lab.core.indicators import compute_realized_vol
from options_lab.core.paths import resolve_workspace_root
from options_lab.strategies.jade_lizard.backtest import (
    JadeLizardConfig,
    build_jade_lizard_structure,
    run_jade_lizard_backtest,
)
from options_lab.strategies.timeflies.backtest import load_symbol_and_vol_series


@dataclasses.dataclass
class JadeLizardAdvisorConfig:
    account_size: float = 20_000.0
    symbol: str = "XSP"                        # "XSP" for $20k EU accounts, "^GSPC" (SPX) for >=$100k
    max_bpr_per_tranche_pct: float = 0.15      # 15% BPR per tranche ($3,000 on $20k)
    max_concurrent_trades: int = 3
    dte: int = 42
    exit_dte: int = 21
    short_put_delta: float = 0.25
    long_put_delta: float = 0.10
    short_call_delta: float = 0.25
    call_width_pct: float = 0.010              # ~1.0% of spot call spread width
    max_iv_cap_pct: float = 35.0
    require_positive_vrp: bool = True
    require_above_ma200: bool = True
    max_fee_drag_pct: float = 25.0
    commission_per_contract: float = 1.15
    slip_per_leg_usd: float = 1.50
    years_backtest: int = 12


def run_jade_lizard_advisor(
    bars: list[Bar],
    vol_map: dict[dt.date, float],
    profile: dict[str, Any],
    acfg: JadeLizardAdvisorConfig,
    include_backtest: bool = True,
) -> dict[str, Any]:
    """Evaluate current market regime & build a 4-leg Defined-Risk Jade Lizard action ticket."""
    if not bars:
        raise ValueError(f"No historical bars available for {acfg.symbol}.")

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
    step = float(profile.get("strike_step", 1.0 if acfg.symbol.upper() == "XSP" else 5.0))

    bt_cfg = JadeLizardConfig(
        symbol=acfg.symbol,
        initial_capital=acfg.account_size,
        max_bpr_allocation_pct=acfg.max_bpr_per_tranche_pct,
        max_concurrent_trades=acfg.max_concurrent_trades,
        dte=acfg.dte,
        exit_dte=acfg.exit_dte,
        short_put_delta=acfg.short_put_delta,
        long_put_delta=acfg.long_put_delta,
        short_call_delta=acfg.short_call_delta,
        call_width_pct=acfg.call_width_pct,
        max_iv_cap=acfg.max_iv_cap_pct / 100.0,
        require_positive_vrp=acfg.require_positive_vrp,
        require_above_ma200=acfg.require_above_ma200,
        commission_per_contract=acfg.commission_per_contract,
        slip_per_leg_usd=acfg.slip_per_leg_usd,
    )

    real_exp = _snap_to_trading_friday(as_of, acfg.dte)
    exit_d = real_exp - dt.timedelta(days=acfg.exit_dte)
    while exit_d.weekday() >= 5 or is_us_market_holiday(exit_d):
        exit_d -= dt.timedelta(days=1)

    st = build_jade_lizard_structure(as_of, spot, atm_iv, step, bt_cfg, expiry_override=real_exp)
    tranche_budget = acfg.account_size * acfg.max_bpr_per_tranche_pct
    lots = int(tranche_budget // st["bpr_per_lot_usd"])
    fits_budget = lots >= 1
    display_lots = max(1, lots)
    total_bpr = round(st["bpr_per_lot_usd"] * display_lots, 2)
    total_credit = round(st["net_credit_usd"] * display_lots, 2)
    total_tp = round(st["tp_per_lot_usd"] * display_lots, 2)
    total_sl = round(st["sl_per_lot_usd"] * display_lots, 2)
    rt_cost = round(display_lots * st["leg_contracts_per_lot"] * 2.0 * (acfg.commission_per_contract + acfg.slip_per_leg_usd), 2)
    fee_drag_pct = round((rt_cost / total_tp) * 100.0, 1) if total_tp > 0 else 999.0

    reasons: list[str] = []
    if atm_iv_pct > acfg.max_iv_cap_pct:
        verdict = "STAND_DOWN_HIGH_IV"
        reasons.append(f"ATM IV {atm_iv_pct:.1f}% > {acfg.max_iv_cap_pct:.0f}% cap")
    elif acfg.require_positive_vrp and vrp_pts < 0.0:
        verdict = "STAND_DOWN_NEG_VRP"
        reasons.append(f"Negative VRP ({vrp_pts:+.1f} pts < 0) — options underpriced vs realized vol")
    elif acfg.require_above_ma200 and not above_ma200:
        verdict = "STAND_DOWN_BELOW_MA200"
        reasons.append(f"Spot {spot:,.2f} < SMA200 {sma200:,.2f} — avoid short-put exposure in bear trend")
    elif not st["no_upside_risk"]:
        verdict = "STAND_DOWN_NO_UPSIDE_CREDIT"
        reasons.append(
            f"Net credit (${st['net_credit_usd']:,.0f}) < call width (${st['call_width_usd']:,.0f}) — "
            f"IV too cheap to eliminate upside risk (wait for richer IV)"
        )
    elif not fits_budget:
        verdict = "SKIP_BPR_TOO_LARGE"
        reasons.append(f"1-lot BPR ${st['bpr_per_lot_usd']:,.0f} > tranche cap ${tranche_budget:,.0f}")
    elif fee_drag_pct > acfg.max_fee_drag_pct:
        verdict = "STAND_DOWN_FEE_TRAP"
        reasons.append(f"RT fee+slip ${rt_cost:.0f} = {fee_drag_pct:.1f}% of TP > {acfg.max_fee_drag_pct:.0f}% guard")
    else:
        verdict = "ENTER_JADE_LIZARD"
        reasons.append(
            f"Zero upside risk passed (Credit ${st['net_credit_usd']:,.0f} >= Call Width ${st['call_width_usd']:,.0f}, "
            f"+${st['upside_profit_cushion_usd']:,.0f} upside cushion) · VRP {vrp_pts:+.1f} pts · Above SMA200"
        )

    bt_summary = run_jade_lizard_backtest(bars, vol_map, {"strike_step": step}, bt_cfg) if include_backtest else None

    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "as_of": as_of.isoformat(),
        "symbol": acfg.symbol,
        "account_size": acfg.account_size,
        "tranche_budget_usd": round(tranche_budget, 2),
        "regime": {
            "spot": round(spot, 2),
            "sma200": sma200,
            "above_ma200": above_ma200,
            "atm_iv_pct": atm_iv_pct,
            "rvol_20d_pct": rvol_pct,
            "vrp_pts": vrp_pts,
            "max_iv_cap_pct": acfg.max_iv_cap_pct,
        },
        "proposal": {
            "strategy": "JADE_LIZARD",
            "verdict": verdict,
            "reason": "; ".join(reasons),
            "lots": lots if verdict == "ENTER_JADE_LIZARD" else 0,
            "display_lots": display_lots,
            "expiry": real_exp.isoformat(),
            "dte": (real_exp - as_of).days,
            "hard_exit_date": exit_d.isoformat(),
            "exit_dte": acfg.exit_dte,
            "strikes": st["strikes"],
            "put_width_pts": st["put_width_pts"],
            "call_width_pts": st["call_width_pts"],
            "net_credit_usd": total_credit,
            "call_width_usd": round(st["call_width_usd"] * display_lots, 2),
            "no_upside_risk": st["no_upside_risk"],
            "upside_max_risk_usd": round(st["upside_max_risk_usd"] * display_lots, 2),
            "upside_profit_cushion_usd": round(st["upside_profit_cushion_usd"] * display_lots, 2),
            "bpr_total_usd": total_bpr,
            "downside_breakeven": st["downside_breakeven"],
            "tp_total_usd": total_tp,
            "sl_total_usd": total_sl,
            "rt_cost_usd": rt_cost,
            "fee_drag_pct": fee_drag_pct,
            "greeks": st["greeks"],
            "ticket_str": st["ticket_str"],
        },
        "backtest_12y": bt_summary,
    }


def render_jade_lizard_markdown(report: dict[str, Any]) -> str:
    reg = report["regime"]
    p = report["proposal"]
    bt = report.get("backtest_12y")
    sma_str = f"`{reg['sma200']:,.2f}`" if reg["sma200"] is not None else "`n/a`"
    trend_tag = "ABOVE" if reg["above_ma200"] else "BELOW"
    upside_tag = (
        f"**ZERO RISK** (`+${p['upside_profit_cushion_usd']:,.0f}` upside cushion)"
        if p["no_upside_risk"]
        else f"**FAIL** (`-${p['upside_max_risk_usd']:,.0f}` upside risk)"
    )

    lines = [
        f"# Defined-Risk Jade Lizard — Weekly Action Plan (`{report['as_of']}`)",
        "",
        f"*Generated: `{report['generated_at']}` | Underlying: **`{report['symbol']}`** | Account: **`${report['account_size']:,.0f}`** | Tranche Cap: **`${report['tranche_budget_usd']:,.0f}`** (`<= 3` staggered tranches)*",
        "",
        "> **Scope Note:** Standalone CLI strategy (not wired into the live Web Desk). Always submit as a single **4-leg defined-risk combo limit order** (never naked short put on `$20k`).",
        "",
        "---",
        "",
        "## 1. Current Market & Volatility Regime",
        "",
        "| Underlying | Spot | `SMA200` Trend | ATM IV | 20d RVol | **VRP (`IV − RV`)** | IV Cap | Zero-Upside-Risk Check |",
        "| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        f"| **`{report['symbol']}`** | `{reg['spot']:,.2f}` | `{trend_tag}` ({sma_str}) | `{reg['atm_iv_pct']:.1f}%` | `{reg['rvol_20d_pct']:.1f}%` | **`{reg['vrp_pts']:+.1f} pts`** | `<= {reg['max_iv_cap_pct']:.0f}%` | {upside_tag} |",
        "",
        "---",
        "",
        "## 2. Weekly Proposal & IBKR 4-Leg Combo Ticket",
        "",
        f"- **Verdict:** **`{p['verdict']}`** — {p['reason']}",
        f"- **Order Ticket (`{p['lots']}x` active / `{p['display_lots']}x` ref):** `{p['ticket_str']}`",
        f"- **Expiry & Exit:** `{p['expiry']}` (`{p['dte']} DTE`) · Hard Exit **`{p['hard_exit_date']}`** (`{p['exit_dte']} DTE`)",
        f"- **Credit, BPR & Targets:** Net Credit **`+${p['net_credit_usd']:,.0f}`** (Call Width `${p['call_width_usd']:,.0f}`) | BPR **`${p['bpr_total_usd']:,.0f}`** | Downside BE **`{p['downside_breakeven']:,.2f}`** | TP (`50%`): **`+${p['tp_total_usd']:,.0f}`** | SL (`2×`): **`-${abs(p['sl_total_usd']):,.0f}`** | Fee Drag: `{p['fee_drag_pct']:.1f}%`",
        f"- **Per-Lot Greeks:** Delta `{p['greeks']['delta']:+.1f}` · Theta **`+${p['greeks']['theta_per_day_usd']:.2f}/day`** · Vega `{p['greeks']['vega_per_1pct_iv_usd']:+.2f}/1%IV`",
    ]

    if bt:
        lines.extend(
            [
                "",
                "---",
                "",
                "## 3. 12-Year Backtest Context (Same Account & Guards, Net of IBKR Fees & Slippage)",
                "",
                "| Period | Trades | Win Rate | Profit Factor | Net CAGR | Total Return | MTM Max DD | Sharpe | Avg Hold | Total Costs |",
                "| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |",
                f"| `{bt['period']}` | `{bt['trades']}` | `{bt['win_rate_pct']:.1f}%` | **`{bt['profit_factor']}`** | `{bt['cagr_pct']:+.1f}%` | `{bt['total_return_pct']:+.1f}%` | `{bt['max_dd_pct']:.1f}%` | `{bt['sharpe']:.2f}` | `{bt['avg_hold_days']:.1f}d` | `${bt['total_costs_usd']:,.0f}` |",
            ]
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Live Execution Checklist (EU Trader)",
            "1. **Verify Live Zero-Upside-Risk Rule:** In IBKR OptionTrader, confirm `Net Combo Mid Credit >= Call Spread Width` before transmitting (never introduce upside risk).",
            "2. **4-Leg Defined-Risk Only:** Always include the `~10Δ` protective Long Put (`+1 LP`) so BPR is strictly capped inside `<= 15%` of account equity.",
            "3. **Exit Discipline:** Place a GTC closing combo limit at `50%` credit profit, monitor `-2×` credit stop loss, and close cleanly at `21 DTE` (`hard_exit_date`) regardless of PnL.",
        ]
    )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    root = resolve_workspace_root()
    p = argparse.ArgumentParser(description="Defined-Risk Jade Lizard — Standalone Weekly Action Plan (CLI)")
    p.add_argument("--symbol", default="XSP", choices=["XSP", "^GSPC"], help="XSP ($20k EU) or ^GSPC (SPX $100k+)")
    p.add_argument("--account", type=float, default=20_000.0)
    p.add_argument("--tranche-pct", type=float, default=0.15, help="Max BPR % per weekly tranche (default 0.15)")
    p.add_argument("--call-width-pct", type=float, default=0.010, help="Spot-scaled call spread width fraction (default 0.010)")
    p.add_argument("--max-iv", type=float, default=35.0, help="Max ATM IV cap pct (default 35.0)")
    p.add_argument("--allow-below-ma200", action="store_true", help="Allow entries even below SMA200")
    p.add_argument("--refresh-cache", action="store_true")
    p.add_argument("--no-backtest", action="store_true")
    p.add_argument("--md-out", type=Path, default=root / "reports" / "jade_lizard_action_plan.md")
    p.add_argument("--json-out", type=Path, default=root / "out" / "jade_lizard_action_plan.json")
    args = p.parse_args(argv)

    cache_dir = root / "data" / "cache"
    bars, vol_map, prof = load_symbol_and_vol_series(args.symbol, 12, cache_dir, args.refresh_cache)
    acfg = JadeLizardAdvisorConfig(
        account_size=args.account,
        symbol=args.symbol,
        max_bpr_per_tranche_pct=args.tranche_pct,
        call_width_pct=args.call_width_pct,
        max_iv_cap_pct=args.max_iv,
        require_above_ma200=(not args.allow_below_ma200),
    )
    rep = run_jade_lizard_advisor(bars, vol_map, prof, acfg, include_backtest=(not args.no_backtest))
    md = render_jade_lizard_markdown(rep)

    args.md_out.parent.mkdir(parents=True, exist_ok=True)
    args.md_out.write_text(md, encoding="utf-8")
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(rep, indent=2), encoding="utf-8")

    reg = rep["regime"]
    prop = rep["proposal"]
    print(f"\n=== DEFINED-RISK JADE LIZARD WEEKLY PLAN ({rep['as_of']}, {rep['symbol']}, ${rep['account_size']:,.0f}) ===")
    print(f"Regime  : Spot {reg['spot']:,.2f} | SMA200 {reg['sma200']} | IV {reg['atm_iv_pct']:.1f}% | VRP {reg['vrp_pts']:+.1f} pts")
    print(f"Verdict : {prop['verdict']} ({prop['lots']}x) | {prop['ticket_str']}")
    print(f"Metrics : Credit +${prop['net_credit_usd']:,.0f} (Call W ${prop['call_width_usd']:,.0f}) | BPR ${prop['bpr_total_usd']:,.0f} | TP +${prop['tp_total_usd']:,.0f} | SL -${abs(prop['sl_total_usd']):,.0f}")
    print(f"Saved   : {args.md_out} & {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
