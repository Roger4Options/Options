"""
Hybrid Asset Allocation (HAA) & BAA-G12 — Standalone Monthly Collateral Action Plan (CLI only).

Evaluates Dr. Wouter Keller's monthly Tactical Asset Allocation models on Total-Return Yahoo bars,
maps every US signal ETF cleanly to its EU UCITS IBKR twin (`CSPX`, `EQQQ`, `SGLD`, `IDTM`, `IB01`),
sizes monthly rebalances incorporating your recurring monthly deposit (e.g. +$1,000/mo), and estimates
available IBKR margin loan value (~70% of UCITS collateral) to back Options Lab's active sleeves.

NOTE: Strictly standalone CLI strategy (not wired into the live Web Desk).
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
from pathlib import Path
from typing import Any

from options_lab.core.data import Bar, load_or_fetch_yahoo_bars
from options_lab.core.paths import resolve_workspace_root
from options_lab.strategies.haa.backtest import (
    EU_UCITS_MAP,
    HAA_PRESETS,
    HAAConfig,
    evaluate_haa_allocation,
    get_haa_preset,
    run_haa_backtest,
    to_monthly_closes,
)


@dataclasses.dataclass
class HAAAdvisorConfig:
    account_size: float = 20_000.0
    monthly_deposit_usd: float = 1_000.0        # Recurring monthly contribution added on rebalance day
    collateral_pct: float = 0.70                # Fraction of total account allocated to HAA base collateral
    ibkr_margin_loan_pct: float = 0.70          # Conservative IBKR margin value on UCITS ETF collateral
    preset: str = "balanced"                    # balanced | growth | baa_g12
    fee_bps_per_side: float = 5.0
    years_history: int = 25

    @classmethod
    def from_preset(cls, preset_name: str = "balanced", **overrides: Any) -> HAAAdvisorConfig:
        preset = get_haa_preset(preset_name)
        kwargs: dict[str, Any] = {"preset": preset.name}
        kwargs.update({k: v for k, v in overrides.items() if v is not None})
        return cls(**kwargs)


def load_haa_universe_bars(
    symbols: tuple[str, ...],
    years: int,
    cache_dir: Path,
    refresh_cache: bool = False,
) -> dict[str, list[Bar]]:
    """Load Total-Return daily Yahoo Finance history for all required HAA/BAA symbols."""
    return {
        sym: load_or_fetch_yahoo_bars(sym, years=years, cache_dir=cache_dir, refresh_cache=refresh_cache)
        for sym in symbols
    }


def run_haa_advisor(
    bars_map: dict[str, list[Bar]],
    acfg: HAAAdvisorConfig,
    include_backtest: bool = True,
) -> dict[str, Any]:
    """Evaluate latest month-end HAA/BAA regime, EU UCITS ticket, and multi-cycle backtests."""
    bt_cfg = HAAConfig.from_preset(
        acfg.preset,
        initial_capital=acfg.account_size,
        fee_bps_per_side=acfg.fee_bps_per_side,
    )
    missing = [s for s in bt_cfg.required_symbols if s not in bars_map or not bars_map[s]]
    if missing:
        raise ValueError(f"Missing historical bars for required HAA symbols: {', '.join(missing)}")

    mdata = {s: to_monthly_closes(bars_map[s]) for s in bt_cfg.required_symbols}
    common = sorted(set.intersection(*(set(m.keys()) for m in mdata.values())))
    if len(common) < 13:
        raise ValueError("Need at least 13 common monthly closes to compute HAA 13612 momentum.")

    last_ym = common[-1]
    latest_dates = [bars_map[s][-1].date for s in bt_cfg.required_symbols if bars_map[s]]
    as_of = min(latest_dates)
    decision = evaluate_haa_allocation(common, mdata, len(common) - 1, bt_cfg)

    total_after_deposit = round(acfg.account_size + acfg.monthly_deposit_usd, 2)
    haa_budget_usd = round(total_after_deposit * acfg.collateral_pct, 2)
    cash_buffer_usd = round(total_after_deposit - haa_budget_usd, 2)
    est_margin_power_usd = round(cash_buffer_usd + haa_budget_usd * acfg.ibkr_margin_loan_pct, 2)

    allocations: list[dict[str, Any]] = []
    for sym, w in sorted(decision["weights"].items(), key=lambda kv: (-kv[1], kv[0])):
        ucits_sym, ucits_desc = EU_UCITS_MAP.get(sym, (sym, sym))
        usd_amt = round(haa_budget_usd * w, 2)
        score = decision["offensive_scores_pct"].get(sym, decision["defensive_scores_pct"].get(sym))
        allocations.append(
            {
                "signal_symbol": sym,
                "eu_ucits": ucits_sym,
                "eu_name": ucits_desc,
                "weight_pct": round(w * 100.0, 1),
                "target_usd": usd_amt,
                "momentum_pct": score,
            }
        )

    bt_full = run_haa_backtest(bars_map, bt_cfg) if include_backtest else None
    bt_12y = None
    if include_backtest:
        cfg_12 = dataclasses.replace(bt_cfg, start_year=max(2008, last_ym[0] - 11))
        bt_12y = run_haa_backtest(bars_map, cfg_12)

    preset_obj = get_haa_preset(acfg.preset)
    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "as_of": as_of.isoformat(),
        "as_of_month": f"{last_ym[0]}-{last_ym[1]:02d}",
        "preset": preset_obj.name,
        "preset_label": preset_obj.label,
        "account_size": acfg.account_size,
        "monthly_deposit_usd": acfg.monthly_deposit_usd,
        "total_after_deposit_usd": total_after_deposit,
        "collateral_pct": acfg.collateral_pct,
        "haa_budget_usd": haa_budget_usd,
        "cash_buffer_usd": cash_buffer_usd,
        "est_margin_power_usd": est_margin_power_usd,
        "regime": decision["regime"],
        "is_defensive": decision["is_defensive"],
        "canary_scores_pct": decision["canary_scores_pct"],
        "offensive_scores_pct": decision["offensive_scores_pct"],
        "defensive_scores_pct": decision["defensive_scores_pct"],
        "allocations": allocations,
        "backtest_full": bt_full,
        "backtest_12y": bt_12y,
    }


def render_haa_markdown(report: dict[str, Any]) -> str:
    canary_rows = " | ".join(
        f"`{s}`: **`{v:+.2f}%`** ({'OK' if v > 0 else 'TRIPPED'})"
        for s, v in report["canary_scores_pct"].items()
    )
    lines = [
        f"# Hybrid Asset Allocation (HAA) — Monthly Collateral Action Plan (`{report['as_of']}`)",
        "",
        f"*Generated: `{report['generated_at']}` | Preset: **`{report['preset_label']}`** | Month: **`{report['as_of_month']}`***",
        "",
        "> **Scope Note:** Standalone monthly CLI strategy (not wired into the live Web Desk). Rebalance **once per month** on the final trading day EOD using EU UCITS ETFs — never buy US-domiciled ETFs directly from an EU retail account.",
        "",
        "---",
        "",
        "## 1. Capital & Return-Stacking Budget",
        "",
        "| Current Account | Monthly Deposit | Total Capital | HAA Base Collateral (`{:.0f}%`) | Free Cash Buffer | Est. IBKR Margin Power (for Options Sleeves) |".format(
            report["collateral_pct"] * 100.0
        ),
        "| :-: | :-: | :-: | :-: | :-: | :-: |",
        f"| `${report['account_size']:,.0f}` | `+${report['monthly_deposit_usd']:,.0f}` | **`${report['total_after_deposit_usd']:,.0f}`** | **`${report['haa_budget_usd']:,.0f}`** | `${report['cash_buffer_usd']:,.0f}` | **`~${report['est_margin_power_usd']:,.0f}`** |",
        "",
        "---",
        "",
        "## 2. Canary Regime & Monthly Target Allocation (EU UCITS)",
        "",
        f"- **Regime Verdict:** **`{report['regime']}`**",
        f"- **Canary Momentum:** {canary_rows}",
        "",
        "| US Signal ETF | **EU UCITS Ticker (IBKR)** | Target Weight | **Target Allocation (USD)** | Momentum Score | Product Description |",
        "| :---: | :---: | :-: | :-: | :-: | :--- |",
    ]
    for a in report["allocations"]:
        sc_s = f"`{a['momentum_pct']:+.2f}%`" if a["momentum_pct"] is not None else "`n/a`"
        lines.append(
            f"| `{a['signal_symbol']}` | **`{a['eu_ucits']}`** | `{a['weight_pct']:.1f}%` | "
            f"**`${a['target_usd']:,.0f}`** | {sc_s} | {a['eu_name']} |"
        )

    lines.extend(["", "### Ranked Offensive & Defensive Scoreboard", ""])
    off_sorted = sorted(report["offensive_scores_pct"].items(), key=lambda kv: kv[1], reverse=True)
    def_sorted = sorted(report["defensive_scores_pct"].items(), key=lambda kv: kv[1], reverse=True)
    lines.append("- **Offensive:** " + " · ".join(f"`{s}` `{v:+.1f}%`" for s, v in off_sorted))
    lines.append("- **Defensive:** " + " · ".join(f"`{s}` `{v:+.1f}%`" for s, v in def_sorted))

    bt_full = report.get("backtest_full")
    bt_12y = report.get("backtest_12y")
    if bt_full or bt_12y:
        lines.extend(
            [
                "",
                "---",
                "",
                "## 3. Historical Total-Return Backtest (Net of Rebalance Costs)",
                "",
                "| Window | CAGR | Max DD | Sharpe | Calmar | Time Defensive | Green Years | `2022` | Final Equity (`$20k` base) |",
                "| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |",
            ]
        )
        for bt in (bt_full, bt_12y):
            if not bt:
                continue
            y22 = bt["yearly_returns_pct"].get("2022")
            y22_s = f"`{y22:+.1f}%`" if y22 is not None else "`n/a`"
            lines.append(
                f"| `{bt['period']}` | **`{bt['cagr_pct']:+.1f}%`** | **`{bt['max_dd_pct']:.1f}%`** | "
                f"`{bt['sharpe']:.2f}` | `{bt['calmar']:.2f}` | `{bt['defensive_pct']:.0f}%` | "
                f"`{bt['green_years']}` | {y22_s} | `${bt['final_equity_usd']:,.0f}` |"
            )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Monthly Execution Checklist (EU IBKR Trader)",
            "1. **Run on Last Trading Day EOD:** Run `python run.py haa --refresh-cache` in the final 30 minutes before U.S. close (or first European morning of the new month).",
            "2. **Buy EU UCITS Twins Only:** Translate US signal tickers using the table above (`TIP` is read as a signal only — never required to buy in HAA).",
            "3. **Deploy Your Monthly Deposit First:** Funnel your `+$1,000` monthly contribution into under-weight target ETFs to minimize taxable selling turnover.",
            "4. **Keep Options Overlay Disciplined:** Maintain at least `25%–30%` free cash buffer so `TimeFlies`, `Jade Lizard`, `JDB`, and `Connors RSI(2)+IBS` never risk margin liquidation.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_haa_preset_comparison(
    bars_map: dict[str, list[Bar]],
    *,
    account_size: float = 20_000.0,
    monthly_deposit_usd: float = 1_000.0,
    collateral_pct: float = 0.70,
    include_backtest: bool = True,
) -> dict[str, Any]:
    """Evaluate all 3 Tactical Asset Allocation presets side-by-side (`balanced`, `growth`, `baa_g12`)."""
    reports: list[dict[str, Any]] = []
    for pname in HAA_PRESETS:
        acfg = HAAAdvisorConfig.from_preset(
            pname,
            account_size=account_size,
            monthly_deposit_usd=monthly_deposit_usd,
            collateral_pct=collateral_pct,
        )
        reports.append(run_haa_advisor(bars_map, acfg, include_backtest=include_backtest))

    first = reports[0]
    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "as_of": first["as_of"],
        "as_of_month": first["as_of_month"],
        "preset": "all",
        "account_size": account_size,
        "monthly_deposit_usd": monthly_deposit_usd,
        "total_after_deposit_usd": first["total_after_deposit_usd"],
        "haa_budget_usd": first["haa_budget_usd"],
        "cash_buffer_usd": first["cash_buffer_usd"],
        "est_margin_power_usd": first["est_margin_power_usd"],
        "presets": reports,
    }


def render_haa_comparison_markdown(comp: dict[str, Any]) -> str:
    lines = [
        f"# Hybrid Asset Allocation (HAA / BAA) — All-Presets Comparison (`{comp['as_of']}`)",
        "",
        f"*Generated: `{comp['generated_at']}` | Month: **`{comp['as_of_month']}`** | Capital: **`${comp['account_size']:,.0f}` + `${comp['monthly_deposit_usd']:,.0f}` = `${comp['total_after_deposit_usd']:,.0f}`** | Base Collateral: **`${comp['haa_budget_usd']:,.0f}`** | Est. Margin Power: **`~${comp['est_margin_power_usd']:,.0f}`***",
        "",
        "---",
        "",
        "## 1. Current Monthly Regime & EU UCITS Target Basket",
        "",
        "| Preset | Regime | Canary Status | EU UCITS Target Allocation |",
        "| :--- | :-: | :--- | :--- |",
    ]
    for r in comp["presets"]:
        can_s = ", ".join(f"`{k}` {v:+.1f}%" for k, v in r["canary_scores_pct"].items())
        alloc_s = " + ".join(f"**{a['weight_pct']:.0f}% `{a['eu_ucits']}`** (`{a['signal_symbol']}`, `${a['target_usd']:,.0f}`)" for a in r["allocations"])
        lines.append(f"| **`{r['preset']}`** | **`{r['regime']}`** | {can_s} | {alloc_s} |")

    if any(r.get("backtest_full") for r in comp["presets"]):
        lines.extend(
            [
                "",
                "---",
                "",
                "## 2. Full-History Total-Return Backtest Comparison (Net of Rebalance Costs)",
                "",
                "| Preset | Period | CAGR | **Max DD** | Sharpe | Calmar | Time Defensive | Green Yrs | `2022` |",
                "| :--- | :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: |",
            ]
        )
        for r in comp["presets"]:
            bt = r.get("backtest_full")
            if not bt:
                continue
            y22 = bt["yearly_returns_pct"].get("2022")
            y22_s = f"`{y22:+.1f}%`" if y22 is not None else "`n/a`"
            lines.append(
                f"| **`{r['preset']}`** | `{bt['period']}` | **`{bt['cagr_pct']:+.1f}%`** | **`{bt['max_dd_pct']:.1f}%`** | "
                f"`{bt['sharpe']:.2f}` | `{bt['calmar']:.2f}` | `{bt['defensive_pct']:.0f}%` | `{bt['green_years']}` | {y22_s} |"
            )

    lines.extend(["", "---", "", "## 3. Preset Guide"])
    for preset in HAA_PRESETS.values():
        lines.append(f"- **`--preset {preset.name}`** (*{preset.label}*): {preset.summary}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    root = resolve_workspace_root()
    preset_choices = [*HAA_PRESETS.keys(), "all"]
    p = argparse.ArgumentParser(description="Hybrid Asset Allocation (HAA / BAA-G12) — Monthly EU Collateral Action Plan (CLI)")
    p.add_argument("--preset", default="balanced", choices=preset_choices, help="Preset: balanced (default), growth, baa_g12, or all")
    p.add_argument("--account", type=float, default=20_000.0, help="Current account equity in USD (default 20000)")
    p.add_argument("--deposit", type=float, default=1_000.0, help="Recurring monthly deposit in USD (default 1000)")
    p.add_argument("--collateral-pct", type=float, default=0.70, help="Share of capital allocated to HAA base collateral (default 0.70)")
    p.add_argument("--refresh-cache", action="store_true", help="Refresh Yahoo Finance history cache")
    p.add_argument("--no-backtest", action="store_true", help="Skip multi-decade historical backtest tables")
    p.add_argument("--md-out", type=Path, default=root / "reports" / "haa_monthly_action_plan.md")
    p.add_argument("--json-out", type=Path, default=root / "out" / "haa_monthly_action_plan.json")
    args = p.parse_args(argv)

    cache_dir = root / "data" / "cache"
    if args.preset == "all":
        all_syms = tuple(sorted({s for pr in HAA_PRESETS.values() for s in pr.required_symbols}))
        bars_map = load_haa_universe_bars(all_syms, years=25, cache_dir=cache_dir, refresh_cache=args.refresh_cache)
        comp = run_haa_preset_comparison(
            bars_map,
            account_size=args.account,
            monthly_deposit_usd=args.deposit,
            collateral_pct=args.collateral_pct,
            include_backtest=(not args.no_backtest),
        )
        md = render_haa_comparison_markdown(comp)
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(md, encoding="utf-8")
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(comp, indent=2), encoding="utf-8")

        print(f"\n=== HYBRID ASSET ALLOCATION (ALL PRESETS | {comp['as_of']} | ${comp['total_after_deposit_usd']:,.0f}) ===")
        for r in comp["presets"]:
            bt = r.get("backtest_full")
            bt_s = f" | Full: CAGR {bt['cagr_pct']:+.1f}% DD {bt['max_dd_pct']:.1f}% Sharpe {bt['sharpe']:.2f}" if bt else ""
            picks = ", ".join(f"{a['weight_pct']:.0f}% {a['eu_ucits']}" for a in r["allocations"])
            print(f"  - {r['preset']:<9}: {r['regime']:<9} -> {picks}{bt_s}")
        print(f"Saved : {args.md_out} & {args.json_out}")
        return 0

    preset_obj = get_haa_preset(args.preset)
    bars_map = load_haa_universe_bars(preset_obj.required_symbols, years=25, cache_dir=cache_dir, refresh_cache=args.refresh_cache)
    acfg = HAAAdvisorConfig.from_preset(
        args.preset,
        account_size=args.account,
        monthly_deposit_usd=args.deposit,
        collateral_pct=args.collateral_pct,
    )
    rep = run_haa_advisor(bars_map, acfg, include_backtest=(not args.no_backtest))
    md = render_haa_markdown(rep)
    args.md_out.parent.mkdir(parents=True, exist_ok=True)
    args.md_out.write_text(md, encoding="utf-8")
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(rep, indent=2), encoding="utf-8")

    picks = ", ".join(f"{a['weight_pct']:.0f}% {a['eu_ucits']} (${a['target_usd']:,.0f})" for a in rep["allocations"])
    print(f"\n=== HAA [{rep['preset'].upper()}] MONTHLY PLAN ({rep['as_of']}, ${rep['total_after_deposit_usd']:,.0f}) ===")
    print(f"Regime : {rep['regime']} | Collateral: ${rep['haa_budget_usd']:,.0f} | Est Margin Power: ~${rep['est_margin_power_usd']:,.0f}")
    print(f"Basket : {picks}")
    print(f"Saved  : {args.md_out} & {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
