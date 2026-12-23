"""Markdown and terminal report formatters for the JDB Advisor."""

from __future__ import annotations

from typing import Any, Literal

from options_lab.core.instruments import format_execution_cell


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
