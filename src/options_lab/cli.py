"""
Options Lab — Unified Cross-Platform CLI (`options-lab` / `python run.py`).

Clean 1-line commands backed by named account profiles (`config/profiles.json`) and
your live open-position risk ledger (`data/positions.json`):

  - Small accounts (<= $35k) run BARBELL mode (Simon Black TimeFlies + JDB + Connors RSI(2)+IBS).
  - Larger accounts (> $35k) run PURE JDB mode (NO TimeFlies barbell) — either
    Original @JDB_trading instruments (`jdb_original`: 2/3 Cake Shares + 1/3 K1/K2/K3 OTM Ladder)
    or EU spreads / CME Micro & E-Mini futures (`options`, `mes`, `emini`, `both`, `auto`).

Usage:
  options-lab profiles                               # (or `python run.py profiles`)
  options-lab app --profile small_20k                # Launch Level 1 Signal-to-Entry Web UI + 5m Watcher
  options-lab watch --profile small_20k --once       # Headless CLI signal check (cron / Task Scheduler)
  options-lab digest --profile small_20k --send      # Print & push Thursday TimeFlies / Friday JDB digest
  options-lab schedule show --profile small_20k      # Print/export Windows Task Scheduler or Unix crontab
  options-lab plan --profile small_20k               # Auto-routes to Small-Account Barbell
  options-lab plan --profile jdb_original_100k       # Pure Original JDB ($100k, NO Barbell)
  options-lab barbell --profile small_20k            # Explicit Small-Account Barbell (<= $35k guardrail)
  options-lab jdb --profile jdb_original_100k        # Explicit Standalone JDB
  options-lab timeflies --profile small_20k_rut
  options-lab ddo --symbol ^GSPC --account 20000     # Standalone DataDrivenOptions Top-3 weekly plan
  options-lab mr --account 20000                     # Standalone Connors RSI(2)+IBS CME Micro Scanner
  options-lab vix-curl --account 20000               # Standalone VIX Panic Curl (XSP Put Spread / MES) Scanner
  options-lab discover --universe global_all         # Global Opportunity Discovery (~193 US+EU/UK + live Yahoo screener)
  options-lab scan RR.L RHM.DE GEV                   # Instant multi-strategy scan of ANY global ticker(s)
  options-lab jdb-feed list | sync | add --text ...  # @JDB_trading X/Twitter monitor, sentiment & Engine comparator
  options-lab positions list | add | close
  options-lab options-check --json data/quotes/live_option_quotes_2026_12_11.json --fill ask
  options-lab test
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import unittest
from pathlib import Path
from typing import Any

from options_lab.app.discovery import (
    UNIVERSE_PACKS,
    add_custom_ticker,
    analyze_single_ticker,
    render_discovery_markdown,
    run_global_discovery,
    search_yahoo_tickers,
    validate_symbol,
)
from options_lab.app.jdb_feed import (
    build_jdb_feed_payload,
    ingest_jdb_post,
    render_jdb_feed_markdown,
    save_social_config,
    sync_remote_jdb_feed,
)
from options_lab.app.scheduler import (
    build_weekly_digest,
    build_windows_scheduler_spec,
    render_unix_crontab,
    render_windows_tasks_ps1,
    send_weekly_digest,
)
from options_lab.app.web import SignalAppController, run_headless_watcher, run_web_app
from options_lab.core.profiles import (
    DEFAULT_BARBELL_MAX_ACCOUNT_USD,
)
from options_lab.core.profiles import (
    list_profiles as _list_profiles_core,
)
from options_lab.core.profiles import (
    load_profile as _load_profile_core,
)
from options_lab.portfolio import barbell as barbell_mod
from options_lab.portfolio.positions import (
    add_position,
    close_position,
    load_positions,
)
from options_lab.strategies.ddo import advisor as ddo_advisor_mod
from options_lab.strategies.jdb import advisor as jdb_advisor_mod
from options_lab.strategies.jdb import options_check as jdb_opt_mod
from options_lab.strategies.mean_reversion import advisor as mr_mod
from options_lab.strategies.timeflies import advisor as tf_advisor_mod
from options_lab.strategies.vix_curl import advisor as vix_curl_mod


def resolve_workspace_root() -> Path:
    """Resolve workspace root cleanly on Windows, macOS, and Linux (wheel or git checkout)."""
    env_home = os.environ.get("OPTIONS_LAB_HOME", "").strip()
    if env_home:
        p = Path(env_home).expanduser().resolve()
        if p.exists():
            return p
    cwd = Path.cwd().resolve()
    if (cwd / "config" / "profiles.json").exists():
        return cwd
    pkg_repo = Path(__file__).resolve().parents[2]
    if (pkg_repo / "config" / "profiles.json").exists() or (pkg_repo / "run.py").exists():
        return pkg_repo
    return cwd


ROOT = resolve_workspace_root()
PROFILES_PATH = ROOT / "config" / "profiles.json"
DEFAULT_POSITIONS_PATH = ROOT / "data" / "positions.json"


def load_profile(name: str | None, profiles_path: Path = PROFILES_PATH) -> tuple[str, dict[str, Any]]:
    try:
        return _load_profile_core(name, profiles_path)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc


def _cmd_profiles() -> int:
    profs = _list_profiles_core(PROFILES_PATH)
    max_barbell = profs[0]["barbell_max_account_usd"] if profs else DEFAULT_BARBELL_MAX_ACCOUNT_USD
    print(f"\nConfigured Account Profiles (config/profiles.json | Barbell limited to accounts <= ${max_barbell:,.0f}):")
    for p in profs:
        tag = " [DEFAULT]" if p["is_default"] else ""
        mode = p["strategy_mode"]
        mode_lbl = "BARBELL (Small Acct)" if mode == "barbell" else "JDB ONLY (No Barbell)"
        tf_part = (
            f"TF=${p['timeflies_capital']:,.0f} (BP<=${p['timeflies_bp']:,.0f}) | "
            if mode == "barbell"
            else "No TimeFlies | "
        )
        print(
            f"  - {p['name']:<19}{tag} [{mode_lbl}]: Account=${p['account']:,.0f} | {tf_part}"
            f"JDB Risk={p['jdb_risk']*100:.1f}% | Inst={p['jdb_instrument'].upper()}"
        )
        print(f"    {p['description']}")
    return 0


def _cmd_plan(argv: list[str]) -> int:
    """Smart router: runs Barbell for small-account profiles (<= $35k), or pure JDB for larger profiles."""
    p = argparse.ArgumentParser(prog="options-lab plan", add_help=True)
    p.add_argument("--profile", type=str, default=None, help="Named profile from config/profiles.json")
    known, extra = p.parse_known_args(argv)
    prof_name, prof = load_profile(known.profile)
    mode = prof["strategy_mode"]
    if mode == "barbell":
        return _cmd_barbell(["--profile", prof_name] + extra)
    return _cmd_jdb(["--profile", prof_name] + extra)


def _resolve_root_path(raw: str) -> str:
    p = Path(raw)
    return str(p if p.is_absolute() else (ROOT / p))


def _cmd_barbell(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="options-lab barbell", add_help=True)
    p.add_argument("--profile", type=str, default=None, help="Named small-account profile from config/profiles.json")
    known, extra = p.parse_known_args(argv)
    prof_name, prof = load_profile(known.profile)
    force = "--force-barbell" in extra
    max_barbell = float(prof.get("barbell_max_account_usd", DEFAULT_BARBELL_MAX_ACCOUNT_USD))

    if not force and (prof["strategy_mode"] != "barbell" or float(prof["account"]) > max_barbell):
        print(
            f"[Guardrail] Profile '{prof_name}' (${prof['account']:,.0f}) is configured for PURE JDB (no Barbell).\n"
            f"Barbell (TimeFlies + JDB) is reserved for small accounts (<= ${max_barbell:,.0f}).\n"
            f"Use `python run.py plan --profile {prof_name}` or `python run.py jdb --profile {prof_name}` instead "
            f"(or pass `--force-barbell` to explicitly override).",
            file=sys.stderr,
        )
        return 2

    print(f"[Profile: {prof_name} | SMALL-ACCOUNT BARBELL] {prof.get('description', '')}")
    forwarded = [
        "--account", str(prof["account"]),
        "--timeflies-capital", str(prof["timeflies_capital"]),
        "--timeflies-bp", str(prof["timeflies_bp"]),
        "--jdb-risk", str(prof["jdb_risk"]),
        "--jdb-instrument", str(prof["jdb_instrument"]),
        "--jdb-watchlist", _resolve_root_path(str(prof.get("jdb_watchlist", "config/watchlists/jdb_50.json"))),
        "--positions", _resolve_root_path(str(prof.get("positions_file", "data/positions.json"))),
        "--cache-dir", _resolve_root_path("data/cache"),
        "--md-out", _resolve_root_path(str(prof.get("md_out", "reports/barbell_live_action_plan.md"))),
        "--json-out", _resolve_root_path(str(prof.get("json_out", "out/barbell_live_action_plan.json"))),
    ] + extra
    return barbell_mod.main(forwarded)


def _cmd_jdb(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="options-lab jdb", add_help=True)
    p.add_argument("--profile", type=str, default=None, help="Optional profile from config/profiles.json")
    known, extra = p.parse_known_args(argv)
    forwarded: list[str] = []
    if known.profile is not None:
        prof_name, prof = load_profile(known.profile)
        is_barbell = prof["strategy_mode"] == "barbell"
        jdb_cap = max(1000.0, float(prof["account"]) - (float(prof["timeflies_capital"]) if is_barbell else 0.0))
        default_md = prof.get("md_out") if not is_barbell else "reports/jdb_live_action_plan.md"
        default_json = prof.get("json_out") if not is_barbell else "out/jdb_live_action_plan.json"
        print(f"[Profile: {prof_name} | PURE JDB ${jdb_cap:,.0f} ({prof['jdb_instrument'].upper()})] {prof.get('description', '')}")
        forwarded = [
            "--account", str(jdb_cap),
            "--risk", str(prof["jdb_risk"]),
            "--instrument", str(prof["jdb_instrument"]),
            "--watchlist", _resolve_root_path(str(prof.get("jdb_watchlist", "config/watchlists/jdb_50.json"))),
            "--cache-dir", _resolve_root_path("data/cache"),
            "--md-out", _resolve_root_path(str(default_md)),
            "--json-out", _resolve_root_path(str(default_json)),
        ]
    else:
        if "--watchlist" not in extra:
            forwarded += ["--watchlist", _resolve_root_path("config/watchlists/jdb_50.json")]
        if "--cache-dir" not in extra:
            forwarded += ["--cache-dir", _resolve_root_path("data/cache")]
    return jdb_advisor_mod.main(forwarded + extra)


def _cmd_timeflies(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="options-lab timeflies", add_help=True)
    p.add_argument("--profile", type=str, default=None, help="Optional small-account profile from config/profiles.json")
    known, extra = p.parse_known_args(argv)
    forwarded: list[str] = []
    if known.profile is not None:
        prof_name, prof = load_profile(known.profile)
        tf_cap = float(prof.get("timeflies_capital", 0.0))
        if tf_cap <= 0:
            print(
                f"[Notice] Profile '{prof_name}' has no TimeFlies allocation (JDB-only profile). "
                "Use a small-account profile (e.g. `small_20k`, `small_20k_rut`) or pass `--account` directly.",
                file=sys.stderr,
            )
            return 2
        print(f"[Profile: {prof_name} -> TimeFlies Sleeve ${tf_cap:,.0f}, BP <= ${prof['timeflies_bp']:,.0f}]")
        forwarded = [
            "--account", str(tf_cap),
            "--max-util", "1.0",
            "--cache-dir", _resolve_root_path("data/cache"),
            "--md-out", _resolve_root_path("reports/timeflies_live_action_plan.md"),
            "--json-out", _resolve_root_path("out/timeflies_live_action_plan.json"),
        ]
    elif "--cache-dir" not in extra:
        forwarded = ["--cache-dir", _resolve_root_path("data/cache")]
    return tf_advisor_mod.main(forwarded + extra)


def _cmd_positions(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="options-lab positions", description="Manage live open positions ledger (data/positions.json)")
    parser.add_argument("--file", type=Path, default=DEFAULT_POSITIONS_PATH)
    sub = parser.add_subparsers(dest="action", required=True)

    sub.add_parser("list", help="List open and recently closed positions")

    p_add = sub.add_parser("add", help="Record a new open live trade")
    p_add.add_argument("--sleeve", choices=["timeflies", "jdb", "mean_reversion"], required=True)
    p_add.add_argument("--symbol", type=str, required=True)
    p_add.add_argument("--category", type=str, default="Uncategorized")
    p_add.add_argument("--instrument", type=str, default="option_spread", help="option_5leg | option_spread | cme_micro_future | cme_emini_future | jdb_original")
    p_add.add_argument("--direction", choices=["long", "short", "neutral"], default="neutral")
    p_add.add_argument("--qty", type=int, default=1)
    p_add.add_argument("--bp", type=float, required=True, help="Deployed Buying Power / debit paid in USD")
    p_add.add_argument("--risk", type=float, required=True, help="Hard stop risk (1R) in USD")
    p_add.add_argument("--entry", type=float, default=None, help="Entry underlying price (enables live unrealized marks)")
    p_add.add_argument("--stop", type=float, default=None, help="Hard stop-loss price (enables EXIT_SL alerts)")
    p_add.add_argument("--k1", type=float, default=None, help="K1 Cake hand-off price (enables HANDOFF_K1 alerts)")
    p_add.add_argument("--target", type=float, default=None, help="Primary target price (enables TARGET_HIT alerts)")
    p_add.add_argument("--exit-by", dest="exit_by", type=str, default=None, help="Hard exit ISO date YYYY-MM-DD (e.g. TimeFlies 2-DTE)")
    p_add.add_argument("--notes", type=str, default="")
    p_add.add_argument("--entry-date", type=str, default=None)

    p_close = sub.add_parser("close", help="Close an open trade and log realized PnL")
    p_close.add_argument("--id", type=str, required=True)
    p_close.add_argument("--pnl", type=float, required=True, help="Realized net PnL in USD")
    p_close.add_argument("--exit-date", type=str, default=None)

    args = parser.parse_args(argv)
    if args.action == "list":
        pos = load_positions(args.file)
        if not pos:
            print(f"No positions recorded in {args.file}. (See config/positions.example.json or run `python run.py positions add ...`)")
            return 0
        open_p = [x for x in pos if x.status == "open"]
        closed_p = [x for x in pos if x.status == "closed"]
        print(f"\nOpen Positions ({len(open_p)}) in {args.file}:")
        for x in open_p:
            print(
                f"  {x.id:<22} | {x.sleeve.upper():<14} | {x.symbol:<6} ({x.category:<17}) | "
                f"{x.instrument:<16} {x.direction.upper():<7} x{x.qty} | BP=${x.buying_power_usd:,.0f} Risk=${x.risk_usd:,.0f} | {x.notes}"
            )
        if closed_p:
            tot_pnl = sum(x.realized_pnl_usd or 0.0 for x in closed_p)
            print(f"\nClosed Positions ({len(closed_p)} | Total Realized PnL: ${tot_pnl:+,.2f}):")
            for x in closed_p[-10:]:
                print(f"  {x.id:<22} | {x.symbol:<6} | Closed {x.exit_date} | PnL=${(x.realized_pnl_usd or 0.0):+,.2f}")
        return 0

    if args.action == "add":
        created = add_position(
            args.file,
            sleeve=args.sleeve,
            symbol=args.symbol,
            category=args.category,
            instrument=args.instrument,
            direction=args.direction,
            qty=args.qty,
            buying_power_usd=args.bp,
            risk_usd=args.risk,
            notes=args.notes,
            entry_date=args.entry_date,
            entry_price=args.entry,
            stop_price=args.stop,
            k1_price=args.k1,
            target_price=args.target,
            exit_by_date=args.exit_by,
        )
        print(f"Added open position: {created.id} ({created.symbol}, Risk=${created.risk_usd:,.0f}, BP=${created.buying_power_usd:,.0f})")
        return 0

    if args.action == "close":
        closed = close_position(args.file, args.id, realized_pnl_usd=args.pnl, exit_date=args.exit_date)
        print(f"Closed position: {closed.id} ({closed.symbol}, Realized PnL=${closed.realized_pnl_usd:+,.2f})")
        return 0

    return 1


def _add_custom_setup_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--strategy", choices=["jdb", "timeflies", "both", "mean_reversion"], default=None, help="Strategy to run: jdb, timeflies, both (barbell), or mean_reversion")
    p.add_argument("--account", type=float, default=None, help="Custom account equity in USD (overrides profile)")
    p.add_argument("--jdb-risk", type=float, default=None, help="Custom JDB risk fraction per trade (e.g. 0.02)")
    p.add_argument("--jdb-instrument", choices=["auto", "options", "mes", "emini", "both", "jdb_original"], default=None, help="Custom JDB instrument mode")
    p.add_argument("--timeflies-capital", type=float, default=None, help="Custom TimeFlies cash sleeve in USD")
    p.add_argument("--timeflies-bp", type=float, default=None, help="Custom TimeFlies target Buying Power in USD")
    p.add_argument("--watchlist", type=Path, default=None, help="Custom JDB watchlist JSON/TXT path")
    p.add_argument("--jdb-only", action="store_true", help="Alias for --strategy jdb (pure JDB, no TimeFlies)")
    p.add_argument("--force-barbell", action="store_true", help="Force Barbell mode even above $35k")


def _build_profile_override(args: argparse.Namespace) -> dict[str, Any] | None:
    has_custom = any(
        x is not None
        for x in (args.strategy, args.account, args.jdb_risk, args.jdb_instrument, args.timeflies_capital, args.timeflies_bp, args.watchlist)
    ) or args.jdb_only or args.force_barbell
    if not has_custom:
        return None
    base_name, base = load_profile(args.profile)
    acct = float(args.account if args.account is not None else base["account"])
    max_b = float(base.get("barbell_max_account_usd", DEFAULT_BARBELL_MAX_ACCOUNT_USD))
    if args.strategy == "mean_reversion":
        mode = "mean_reversion_only"
    elif args.strategy == "timeflies":
        mode = "timeflies_only"
    elif args.strategy == "jdb" or args.jdb_only:
        mode = "jdb_only"
    elif args.strategy == "both" or args.force_barbell:
        mode = "barbell"
    else:
        mode = "barbell" if acct <= max_b else "jdb_only"
    if mode == "timeflies_only":
        tf_cap = float(args.timeflies_capital if args.timeflies_capital is not None else acct)
        tf_bp = float(args.timeflies_bp if args.timeflies_bp is not None else min(1000.0, tf_cap))
    elif mode in ("jdb_only", "mean_reversion_only"):
        tf_cap, tf_bp = 0.0, 0.0
    else:
        tf_cap = float(args.timeflies_capital if args.timeflies_capital is not None else (base.get("timeflies_capital") or 3000.0))
        tf_bp = float(args.timeflies_bp if args.timeflies_bp is not None else (base.get("timeflies_bp") or 1000.0))
    inst = str(args.jdb_instrument or base["jdb_instrument"])
    tag_inst = "tf" if mode == "timeflies_only" else ("mr" if mode == "mean_reversion_only" else inst)
    return {
        "name": f"custom_{mode}_{int(acct // 1000)}k_{tag_inst}",
        "strategy_mode": mode,
        "enable_mean_reversion": bool(mode == "mean_reversion_only" or base.get("enable_mean_reversion", False)),
        "account": acct,
        "timeflies_capital": tf_cap,
        "timeflies_bp": tf_bp,
        "jdb_risk": float(args.jdb_risk if args.jdb_risk is not None else base["jdb_risk"]),
        "jdb_instrument": inst,
        "jdb_watchlist": str(args.watchlist or base.get("jdb_watchlist", "config/watchlists/jdb_50.json")),
        "allow_large_barbell": bool(args.force_barbell or args.strategy == "both"),
        "description": f"Custom setup (base={base_name}): ${acct:,.0f}, {mode}, {tag_inst.upper()}",
    }


def _cmd_app(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="options-lab app", description="Launch Level 1 Signal-to-Entry Web App & Live Watcher")
    p.add_argument("--profile", type=str, default=None, help="Profile from config/profiles.json (default: small_20k)")
    _add_custom_setup_args(p)
    p.add_argument("--host", type=str, default="127.0.0.1")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--interval", type=int, default=300, help="Fast Clock poll interval in seconds (default: 300)")
    p.add_argument("--all-hours", action="store_true", help="Poll even outside U.S. regular market hours")
    p.add_argument("--no-browser", action="store_true", help="Do not auto-open browser tab")
    p.add_argument("--no-initial-sync", action="store_true", help="Reuse existing SQLite armed setups without re-syncing on startup")
    args = p.parse_args(argv)
    override = _build_profile_override(args)
    return run_web_app(
        root_dir=ROOT,
        profile_name=args.profile,
        host=args.host,
        port=args.port,
        poll_interval_sec=args.interval,
        market_hours_only=not args.all_hours,
        open_browser=not args.no_browser,
        initial_sync=not args.no_initial_sync,
        profile_override=override,
    )


def _cmd_watch(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="options-lab watch", description="Headless CLI live signal watcher")
    p.add_argument("--profile", type=str, default=None, help="Profile from config/profiles.json")
    _add_custom_setup_args(p)
    p.add_argument("--interval", type=int, default=300, help="Poll interval in seconds (default: 300)")
    p.add_argument("--once", action="store_true", help="Run a single live check and exit")
    p.add_argument("--market-hours-only", action="store_true", help="Skip polling outside U.S. regular session")
    p.add_argument("--refresh-cache", action="store_true", help="Refresh Yahoo Finance history before syncing armed setups")
    args = p.parse_args(argv)
    override = _build_profile_override(args)
    return run_headless_watcher(
        root_dir=ROOT,
        profile_name=args.profile,
        poll_interval_sec=args.interval,
        market_hours_only=args.market_hours_only,
        once=args.once,
        refresh_cache=args.refresh_cache,
        profile_override=override,
    )


def _cmd_digest(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="options-lab digest", description="Build and optionally push Thursday TimeFlies / Friday JDB digest")
    p.add_argument("--profile", type=str, default=None, help="Profile from config/profiles.json")
    _add_custom_setup_args(p)
    p.add_argument("--type", dest="digest_type", choices=["auto", "thursday_timeflies", "friday_jdb", "full"], default="auto")
    p.add_argument("--sync", action="store_true", help="Refresh Yahoo cache and run Slow Clock sync before building digest")
    p.add_argument("--send", action="store_true", help="Dispatch digest via configured AlertNotifier channels")
    p.add_argument("--force", action="store_true", help="Send even if this digest type was already sent today")
    args = p.parse_args(argv)
    override = _build_profile_override(args)
    ctrl = SignalAppController(root_dir=ROOT, profile_name=args.profile, profile_override=override)
    if args.sync:
        ctrl.sync_now(ctrl.active_profile, refresh_cache=True)
    if args.send:
        res = send_weekly_digest(ctrl, digest_type=args.digest_type, force=args.force)
        print(res["digest"]["markdown"])
        status_s = "SENT" if res["sent"] else f"SKIPPED ({res.get('skipped_reason')})"
        print(f"\n[Digest] Status: {status_s}")
    else:
        d = build_weekly_digest(ctrl, digest_type=args.digest_type)
        print(d["markdown"])
    return 0


def _cmd_schedule(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="options-lab schedule", description="Cross-platform scheduler helper (Windows Task Scheduler / macOS & Linux cron)")
    p.add_argument("action", nargs="?", choices=["show", "export", "export-ps1", "export-cron"], default="show")
    p.add_argument("--profile", type=str, default="small_20k", help="Profile to schedule (default: small_20k)")
    p.add_argument("--platform", choices=["auto", "windows", "unix"], default="auto", help="Target OS scheduler format (default: auto)")
    p.add_argument("--out", type=str, default=None, help="Output file path for export")
    p.add_argument("--uninstall", action="store_true", help="Generate uninstall/delete commands (Windows only)")
    args = p.parse_args(argv)
    spec = build_windows_scheduler_spec(ROOT, python_exe=sys.executable, profile=args.profile)
    target_os = ("windows" if sys.platform == "win32" else "unix") if args.platform == "auto" else args.platform
    if args.action == "export-ps1":
        target_os = "windows"
    elif args.action == "export-cron":
        target_os = "unix"

    content = render_windows_tasks_ps1(spec, uninstall=args.uninstall) if target_os == "windows" else render_unix_crontab(spec)
    if args.action in ("export", "export-ps1", "export-cron"):
        if target_os == "windows":
            default_name = "uninstall_options_lab_tasks.ps1" if args.uninstall else "install_options_lab_tasks.ps1"
        else:
            default_name = "options_lab.crontab"
        out_path = Path(args.out) if args.out else (ROOT / "out" / default_name)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content, encoding="utf-8")
        print(f"[Schedule] Wrote {target_os} scheduler script to: {out_path}")
        return 0
    print(content)
    return 0


def _cmd_discover(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="options-lab discover", description="Global Multi-Strategy Opportunity Discovery Scanner")
    p.add_argument("--universe", choices=list(UNIVERSE_PACKS.keys()), default="global_all", help="Universe pack to scan")
    p.add_argument("--live-screener", action="store_true", help="Also pull live liquid candidates from Yahoo Finance screeners")
    p.add_argument("--extra", type=str, default="", help="Comma-separated extra global tickers (e.g. RR.L,RHM.DE,GEV)")
    p.add_argument("--account", type=float, default=20_000.0, help="Account size in USD (default: 20000)")
    p.add_argument("--risk", type=float, default=0.02, help="Risk fraction per trade (default: 0.02)")
    p.add_argument("--refresh-cache", action="store_true", help="Refresh Yahoo Finance historical cache")
    p.add_argument("--top", type=int, default=30, help="Max opportunities to display/save")
    p.add_argument("--md-out", type=Path, default=Path("reports/global_discovery_plan.md"))
    p.add_argument("--json-out", type=Path, default=Path("out/global_discovery_plan.json"))
    args = p.parse_args(argv)
    import json

    extras = [s.strip() for s in args.extra.split(",") if s.strip()]
    rep = run_global_discovery(
        ROOT,
        universe_id=args.universe,
        extra_symbols=extras,
        include_live_screener=args.live_screener,
        account_size=args.account,
        risk_pct=args.risk,
        refresh_cache=args.refresh_cache,
        max_results=args.top,
    )
    md = render_discovery_markdown(rep)
    md_path = args.md_out if args.md_out.is_absolute() else (ROOT / args.md_out)
    json_path = args.json_out if args.json_out.is_absolute() else (ROOT / args.json_out)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(md, encoding="utf-8")
    json_path.write_text(json.dumps(rep, indent=2), encoding="utf-8")

    cnt = rep["counts"]
    print(
        f"[Global Discovery] Scanned {rep['scanned_count']}/{rep['total_candidates']} ({args.universe}) -> "
        f"{cnt['opportunities']} opportunities ({cnt['secular_leaders']} Secular, {cnt['jdb_setups']} JDB, {cnt['rsi2_ibs_entries']} RSI2+IBS)"
    )
    print(f"  Wrote {md_path} and {json_path}")
    for r in rep["opportunities"][:15]:
        print(
            f"  [S{r['score']:2d}] {r['symbol']:<10} | {r['primary_opportunity']:<24} | "
            f"{r['close_display']:<8.2f} {r['display_ccy']:<3} | 1Y {r['ret_1y_pct']:>+6.1f}% | vs52wH {r['dist_52w_pct']:>+5.1f}% | {r['summary']}"
        )
    return 0


def _cmd_scan(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="options-lab scan", description="Instant multi-strategy scan of ANY global ticker(s) or company search")
    p.add_argument("symbols", nargs="*", help="Global ticker symbols (e.g. RR.L RHM.DE GEV NVDA)")
    p.add_argument("--search", type=str, default=None, help="Search global company/ticker name (e.g. 'Rolls Royce')")
    p.add_argument("--account", type=float, default=20_000.0)
    p.add_argument("--risk", type=float, default=0.02)
    p.add_argument("--add", action="store_true", help="Add scanned symbol(s) to your persistent custom watchlist")
    p.add_argument("--refresh-cache", action="store_true")
    args = p.parse_args(argv)

    from options_lab.core.data import load_or_fetch_yahoo_bars

    targets = [validate_symbol(s) for s in args.symbols]
    if args.search:
        hits = search_yahoo_tickers(args.search, max_results=6)
        print(f"\nSearch matches for '{args.search}':")
        for h in hits:
            print(f"  - {h['symbol']:<10} | {h['name']:<32} | {h['exchange']} ({h['currency']})")
        if not targets and hits:
            targets = [hits[0]["symbol"]]

    if not targets:
        print("Provide at least one ticker (e.g. `python run.py scan RR.L`) or `--search 'Rolls Royce'`.", file=sys.stderr)
        return 2

    cache_dir = ROOT / "data" / "cache"
    for sym in targets:
        bars = load_or_fetch_yahoo_bars(sym, years=15, cache_dir=cache_dir, refresh_cache=args.refresh_cache)
        item = analyze_single_ticker(sym, bars, account_size=args.account, risk_pct=args.risk)
        print(f"\n=== {item['symbol']} ({item['exchange']} | {item['close_display']:.2f} {item['display_ccy']}) ===")
        print(f"  Score       : {item['score']}/100 | Primary: {item['primary_opportunity']} ({item['direction'].upper()})")
        print(f"  Badges      : {', '.join(item['badges']) if item['badges'] else 'None'}")
        print(f"  Momentum    : 1Y {item['ret_1y_pct']:+.1f}% | 6M {item['ret_6m_pct']:+.1f}% | vs 52wH {item['dist_52w_pct']:+.1f}% | Ext vs W-SMA200: {item['ext_ma200']}x")
        print(f"  Daily MR    : RSI(2)={item['rsi2']} | IBS={item['ibs']:.2f} | Above D-SMA200: {item['above_daily_sma200']}")
        print(f"  Summary     : {item['summary']}")
        print(f"  Proposal    : {item['execution_ticket']}")
        if args.add:
            add_custom_ticker(ROOT / "data" / "custom_tickers.json", sym, notes=item["summary"])
            print(f"  [Watchlist] Added {sym} to data/custom_tickers.json")
    return 0


def _cmd_jdb_feed(argv: list[str]) -> int:
    p = argparse.ArgumentParser(
        prog="options-lab jdb-feed",
        description="Monitor @JDB_trading X/Twitter posts, assess sentiment/changes, and compare vs Options Lab Engine",
    )
    sub = p.add_subparsers(dest="action", required=True)

    p_list = sub.add_parser("list", help="Show tracked @JDB_trading posts, sentiment & Engine comparisons")
    p_list.add_argument("--md-out", type=Path, default=ROOT / "reports" / "jdb_feed_comparison.md")

    p_sync = sub.add_parser("sync", help="Fetch new posts from configured X API v2 or https:// RSS feed")
    p_sync.add_argument("--account", type=float, default=20_000.0)
    p_sync.add_argument("--md-out", type=Path, default=ROOT / "reports" / "jdb_feed_comparison.md")

    p_add = sub.add_parser("add", help="Ingest a pasted @JDB_trading post, analyze sentiment & compare vs Engine")
    p_add.add_argument("--text", type=str, required=True, help="Post/tweet text from @JDB_trading")
    p_add.add_argument("--url", type=str, default="", help="Optional https://x.com/... link")
    p_add.add_argument("--date", type=str, default="", help="Optional post timestamp (ISO)")
    p_add.add_argument("--account", type=float, default=20_000.0)
    p_add.add_argument("--auto-add", action="store_true", help="Automatically add extracted tickers to data/custom_tickers.json")
    p_add.add_argument("--md-out", type=Path, default=ROOT / "reports" / "jdb_feed_comparison.md")

    p_cfg = sub.add_parser("config", help="Configure @JDB_trading handle, RSS feed URL, or auto-add toggle")
    p_cfg.add_argument("--handle", type=str, default=None)
    p_cfg.add_argument("--rss", type=str, default=None, help="https:// RSS/Atom feed URL for @JDB_trading")
    p_cfg.add_argument("--auto-add", choices=["on", "off"], default=None)

    args = p.parse_args(argv)
    if args.action == "config":
        updates: dict[str, Any] = {}
        if args.handle is not None:
            updates["handle"] = args.handle
        if args.rss is not None:
            updates["rss_feed_url"] = args.rss
        if args.auto_add is not None:
            updates["auto_add_to_watchlist"] = args.auto_add == "on"
        pub = save_social_config(ROOT, updates)
        print(f"Saved config/social.json -> @{pub['handle']} | Source: {pub['active_source']} | Auto-add: {pub['auto_add_to_watchlist']}")
        return 0

    if args.action == "sync":
        res = sync_remote_jdb_feed(ROOT, account_usd=args.account)
        print(f"[JDB Feed Sync] {res['note']} (new={res['new_count']})")
    elif args.action == "add":
        rec = ingest_jdb_post(
            ROOT,
            args.text,
            url=args.url,
            posted_at=args.date,
            account_usd=args.account,
            auto_add_watchlist=args.auto_add,
        )
        print(f"\nIngested post {rec['post_id']} | Sentiment: {rec['sentiment']} ({rec['sentiment_score']:+d}) | Direction: {rec['direction']} | Kind: {rec['post_kind']}")
        for c in rec.get("comparisons") or []:
            print(f"  - {c['symbol']:<8} [{c['change_type']}] | Verdict: {c['verdict']:<10} | JDB: {c['jdb_direction']} vs Engine: {c['engine_primary']} ({c['engine_close']} {c['engine_ccy']})")
            print(f"    {c['verdict_note']}")
        if rec.get("auto_added"):
            print(f"  [Watchlist] Auto-added to data/custom_tickers.json: {', '.join(rec['auto_added'])}")

    payload = build_jdb_feed_payload(ROOT)
    md = render_jdb_feed_markdown(payload)
    if getattr(args, "md_out", None):
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(md, encoding="utf-8")
    print("\n" + md)
    return 0


def _cmd_test() -> int:
    loader = unittest.TestLoader()
    suite = loader.discover(start_dir=str(ROOT / "tests"), pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    return 0 if result.wasSuccessful() else 1


def main(argv: list[str] | None = None) -> int:
    log_level = os.environ.get("OPTIONS_LAB_LOG_LEVEL", "WARNING").upper()
    logging.basicConfig(
        level=getattr(logging, log_level, logging.WARNING),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, rest = args[0], args[1:]
    if cmd == "profiles":
        return _cmd_profiles()
    if cmd == "app":
        return _cmd_app(rest)
    if cmd == "watch":
        return _cmd_watch(rest)
    if cmd == "digest":
        return _cmd_digest(rest)
    if cmd == "schedule":
        return _cmd_schedule(rest)
    if cmd == "plan":
        return _cmd_plan(rest)
    if cmd == "barbell":
        return _cmd_barbell(rest)
    if cmd == "jdb":
        return _cmd_jdb(rest)
    if cmd == "timeflies":
        return _cmd_timeflies(rest)
    if cmd == "ddo":
        return ddo_advisor_mod.main(rest)
    if cmd == "mr":
        return mr_mod.main(rest)
    if cmd == "vix-curl":
        return vix_curl_mod.main(rest)
    if cmd == "discover":
        return _cmd_discover(rest)
    if cmd == "scan":
        return _cmd_scan(rest)
    if cmd == "jdb-feed":
        return _cmd_jdb_feed(rest)
    if cmd == "positions":
        return _cmd_positions(rest)
    if cmd == "options-check":
        return jdb_opt_mod.main(rest)
    if cmd == "test":
        return _cmd_test()
    print(f"Unknown command: '{cmd}'. Run `options-lab --help` (or `python run.py --help`) for usage.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
