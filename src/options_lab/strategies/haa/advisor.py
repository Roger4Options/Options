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
import concurrent.futures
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

SUPPORTED_CURRENCIES: tuple[str, ...] = ("USD", "EUR", "PLN")


def normalize_currency(currency: str) -> str:
    """Validate and normalize display currency code (`USD`, `EUR`, or `PLN`)."""
    code = str(currency or "USD").strip().upper()
    if code not in SUPPORTED_CURRENCIES:
        valid = ", ".join(SUPPORTED_CURRENCIES)
        raise ValueError(f"Unsupported currency '{currency}'. Valid currencies: {valid}")
    return code


def format_currency(amount: float, currency: str = "USD", *, signed: bool = False) -> str:
    """Format a monetary amount cleanly for USD (`$20,000`), EUR (`€20,000`), or PLN (`190,000 PLN`)."""
    code = normalize_currency(currency)
    sign = "+" if (signed and amount > 0) else ("-" if amount < 0 else "")
    mag = f"{abs(amount):,.0f}"
    if code == "USD":
        return f"{sign}${mag}"
    if code == "EUR":
        return f"{sign}€{mag}"
    return f"{sign}{mag} PLN"


@dataclasses.dataclass
class HAAAdvisorConfig:
    account_size: float = 20_000.0
    monthly_deposit_usd: float = 1_000.0        # Recurring monthly contribution added on rebalance day
    collateral_pct: float = 0.70                # Fraction of total account allocated to HAA base collateral
    ibkr_margin_loan_pct: float = 0.70          # Conservative IBKR margin value on UCITS ETF collateral
    preset: str = "balanced"                    # balanced | growth | baa_g12
    currency: str = "USD"                       # USD | EUR | PLN (display & allocation sizing currency)
    fee_bps_per_side: float = 5.0
    years_history: int = 25

    @classmethod
    def from_preset(cls, preset_name: str = "balanced", **overrides: Any) -> HAAAdvisorConfig:
        preset = get_haa_preset(preset_name)
        kwargs: dict[str, Any] = {"preset": preset.name}
        kwargs.update({k: v for k, v in overrides.items() if v is not None})
        if "currency" in kwargs:
            kwargs["currency"] = normalize_currency(str(kwargs["currency"]))
        return cls(**kwargs)


def load_haa_universe_bars(
    symbols: tuple[str, ...],
    years: int,
    cache_dir: Path,
    refresh_cache: bool = False,
) -> dict[str, list[Bar]]:
    """Load Total-Return daily Yahoo Finance history for all required HAA/BAA symbols in parallel."""
    if len(symbols) <= 1:
        return {
            sym: load_or_fetch_yahoo_bars(sym, years=years, cache_dir=cache_dir, refresh_cache=refresh_cache)
            for sym in symbols
        }
    out: dict[str, list[Bar]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(symbols))) as pool:
        futs = {
            pool.submit(load_or_fetch_yahoo_bars, sym, years=years, cache_dir=cache_dir, refresh_cache=refresh_cache): sym
            for sym in symbols
        }
        for fut in concurrent.futures.as_completed(futs):
            sym = futs[fut]
            out[sym] = fut.result()
    return {sym: out[sym] for sym in symbols}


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
    ccy = normalize_currency(acfg.currency)
    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "as_of": as_of.isoformat(),
        "as_of_month": f"{last_ym[0]}-{last_ym[1]:02d}",
        "preset": preset_obj.name,
        "preset_label": preset_obj.label,
        "currency": ccy,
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
    ccy = normalize_currency(str(report.get("currency", "USD")))

    def fmt(v: float, signed: bool = False) -> str:
        return format_currency(float(v), ccy, signed=signed)
    canary_rows = " | ".join(
        f"`{s}`: **`{v:+.2f}%`** ({'OK' if v > 0 else 'TRIPPED'})"
        for s, v in report["canary_scores_pct"].items()
    )
    is_full_spot = float(report["collateral_pct"]) >= 0.999
    margin_cell = (
        "**100% Spot / IKE (No Margin)**"
        if is_full_spot
        else f"**`~{fmt(report['est_margin_power_usd'])}`**"
    )
    lines = [
        f"# Hybrid Asset Allocation (HAA) — Monthly Collateral Action Plan (`{report['as_of']}`)",
        "",
        f"*Generated: `{report['generated_at']}` | Preset: **`{report['preset_label']}`** | Month: **`{report['as_of_month']}`** | Currency: **`{ccy}`***",
        "",
        "> **Scope Note:** Standalone monthly CLI strategy (not wired into the live Web Desk). Rebalance **once per month** on the final trading day EOD using EU UCITS ETFs — ideal for tax-free wrappers like **IKE (0% Belka tax)** or IBKR base collateral.",
        "",
        "---",
        "",
        "## 1. Capital & Allocation Budget",
        "",
        "| Current Account | Monthly Deposit | Total Capital | HAA Target Basket (`{:.0f}%`) | Free Cash Buffer | {} |".format(
            report["collateral_pct"] * 100.0,
            "Account Mode" if is_full_spot else "Est. IBKR Margin Power (for Options Sleeves)",
        ),
        "| :-: | :-: | :-: | :-: | :-: | :-: |",
        f"| `{fmt(report['account_size'])}` | `{fmt(report['monthly_deposit_usd'], signed=True)}` | **`{fmt(report['total_after_deposit_usd'])}`** | **`{fmt(report['haa_budget_usd'])}`** | `{fmt(report['cash_buffer_usd'])}` | {margin_cell} |",
        "",
        "---",
        "",
        "## 2. Canary Regime & Monthly Target Allocation (EU UCITS)",
        "",
        f"- **Regime Verdict:** **`{report['regime']}`**",
        f"- **Canary Momentum:** {canary_rows}",
        "",
        f"| US Signal ETF | **EU UCITS Ticker** | Target Weight | **Target Allocation ({ccy})** | Momentum Score | Product Description |",
        "| :---: | :---: | :-: | :-: | :-: | :--- |",
    ]
    for a in report["allocations"]:
        sc_s = f"`{a['momentum_pct']:+.2f}%`" if a["momentum_pct"] is not None else "`n/a`"
        lines.append(
            f"| `{a['signal_symbol']}` | **`{a['eu_ucits']}`** | `{a['weight_pct']:.1f}%` | "
            f"**`{fmt(a['target_usd'])}`** | {sc_s} | {a['eu_name']} |"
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
                "## 3. Historical Total-Return Backtest (USD Signal Basis, Net of Rebalance Costs)",
                "",
                f"| Window | CAGR | Max DD | Sharpe | Calmar | Time Defensive | Green Years | `2022` | Final Equity (`{fmt(report['account_size'])}` base) |",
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
                f"`{bt['green_years']}` | {y22_s} | `{fmt(bt['final_equity_usd'])}` |"
            )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Monthly Execution Checklist (EU Trader)",
            "1. **Run on Last Trading Day EOD:** Run `python run.py haa --refresh-cache` in the final 30 minutes before U.S. close (or first European morning of the new month).",
            "2. **Buy EU UCITS Twins Only:** Translate US signal tickers using the table above (`TIP` is read as a signal only — never required to buy in HAA).",
            f"3. **Deploy Fresh Cash First:** Funnel any monthly contribution (`{fmt(report['monthly_deposit_usd'], signed=True)}`) into under-weight target ETFs first to minimize turnover.",
            "4. **Wrapper Choice:** Running HAA at `100%` inside a tax-free wrapper (e.g., Polish **IKE**, `0%` Belka tax) eliminates capital-gains tax on monthly rotations.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_haa_preset_comparison(
    bars_map: dict[str, list[Bar]],
    *,
    account_size: float = 20_000.0,
    monthly_deposit_usd: float = 1_000.0,
    collateral_pct: float = 0.70,
    currency: str = "USD",
    include_backtest: bool = True,
) -> dict[str, Any]:
    """Evaluate all 3 Tactical Asset Allocation presets side-by-side (`balanced`, `growth`, `baa_g12`)."""
    ccy = normalize_currency(currency)
    reports: list[dict[str, Any]] = []
    for pname in HAA_PRESETS:
        acfg = HAAAdvisorConfig.from_preset(
            pname,
            account_size=account_size,
            monthly_deposit_usd=monthly_deposit_usd,
            collateral_pct=collateral_pct,
            currency=ccy,
        )
        reports.append(run_haa_advisor(bars_map, acfg, include_backtest=include_backtest))

    first = reports[0]
    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "as_of": first["as_of"],
        "as_of_month": first["as_of_month"],
        "preset": "all",
        "currency": ccy,
        "account_size": account_size,
        "monthly_deposit_usd": monthly_deposit_usd,
        "total_after_deposit_usd": first["total_after_deposit_usd"],
        "collateral_pct": collateral_pct,
        "haa_budget_usd": first["haa_budget_usd"],
        "cash_buffer_usd": first["cash_buffer_usd"],
        "est_margin_power_usd": first["est_margin_power_usd"],
        "presets": reports,
    }


def render_haa_comparison_markdown(comp: dict[str, Any]) -> str:
    ccy = normalize_currency(str(comp.get("currency", "USD")))

    def fmt(v: float) -> str:
        return format_currency(float(v), ccy)
    is_full_spot = float(comp.get("collateral_pct", 0.70)) >= 0.999
    tail_hdr = "Mode: **100% Spot / IKE**" if is_full_spot else f"Est. Margin Power: **`~{fmt(comp['est_margin_power_usd'])}`**"
    lines = [
        f"# Hybrid Asset Allocation (HAA / BAA) — All-Presets Comparison (`{comp['as_of']}`)",
        "",
        f"*Generated: `{comp['generated_at']}` | Month: **`{comp['as_of_month']}`** | Currency: **`{ccy}`** | Capital: **`{fmt(comp['account_size'])}` + `{fmt(comp['monthly_deposit_usd'])}` = `{fmt(comp['total_after_deposit_usd'])}`** | HAA Basket: **`{fmt(comp['haa_budget_usd'])}`** | {tail_hdr}*",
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
        alloc_s = " + ".join(f"**{a['weight_pct']:.0f}% `{a['eu_ucits']}`** (`{a['signal_symbol']}`, `{fmt(a['target_usd'])}`)" for a in r["allocations"])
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
    p.add_argument("--account", type=float, default=20_000.0, help="Current account equity (default 20000)")
    p.add_argument("--deposit", type=float, default=1_000.0, help="Recurring monthly deposit (default 1000)")
    p.add_argument("--collateral-pct", type=float, default=0.70, help="Share of capital allocated to HAA basket (default 0.70; use 1.0 for 100%% IKE)")
    p.add_argument("--currency", default="USD", type=str.upper, choices=list(SUPPORTED_CURRENCIES), help="Display/sizing currency: USD, EUR, or PLN (default USD)")
    p.add_argument("--refresh-cache", action="store_true", help="Refresh Yahoo Finance history cache")
    p.add_argument("--no-backtest", action="store_true", help="Skip multi-decade historical backtest tables")
    p.add_argument("--md-out", type=Path, default=root / "reports" / "haa_monthly_action_plan.md")
    p.add_argument("--json-out", type=Path, default=root / "out" / "haa_monthly_action_plan.json")
    args = p.parse_args(argv)

    cache_dir = root / "data" / "cache"
    ccy = normalize_currency(args.currency)
    if args.preset == "all":
        all_syms = tuple(sorted({s for pr in HAA_PRESETS.values() for s in pr.required_symbols}))
        bars_map = load_haa_universe_bars(all_syms, years=25, cache_dir=cache_dir, refresh_cache=args.refresh_cache)
        comp = run_haa_preset_comparison(
            bars_map,
            account_size=args.account,
            monthly_deposit_usd=args.deposit,
            collateral_pct=args.collateral_pct,
            currency=ccy,
            include_backtest=(not args.no_backtest),
        )
        md = render_haa_comparison_markdown(comp)
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(md, encoding="utf-8")
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(comp, indent=2), encoding="utf-8")

        tot_s = format_currency(comp["total_after_deposit_usd"], ccy)
        print(f"\n=== HYBRID ASSET ALLOCATION (ALL PRESETS | {comp['as_of']} | {tot_s}) ===")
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
        currency=ccy,
    )
    rep = run_haa_advisor(bars_map, acfg, include_backtest=(not args.no_backtest))
    md = render_haa_markdown(rep)
    args.md_out.parent.mkdir(parents=True, exist_ok=True)
    args.md_out.write_text(md, encoding="utf-8")
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(rep, indent=2), encoding="utf-8")

    picks = ", ".join(f"{a['weight_pct']:.0f}% {a['eu_ucits']} ({format_currency(a['target_usd'], ccy)})" for a in rep["allocations"])
    tot_s = format_currency(rep["total_after_deposit_usd"], ccy)
    bud_s = format_currency(rep["haa_budget_usd"], ccy)
    mode_s = "100% Spot / IKE" if acfg.collateral_pct >= 0.999 else f"Est Margin Power: ~{format_currency(rep['est_margin_power_usd'], ccy)}"
    print(f"\n=== HAA [{rep['preset'].upper()}] MONTHLY PLAN ({rep['as_of']}, {tot_s}) ===")
    print(f"Regime : {rep['regime']} | Basket: {bud_s} | {mode_s}")
    print(f"Picks  : {picks}")
    print(f"Saved  : {args.md_out} & {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
