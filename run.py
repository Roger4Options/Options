#!/usr/bin/env python3
"""
Options Lab — Single Unified Command-Line Entry Point.

Clean 1-line commands backed by named account profiles (config/profiles.json) and
your live open-position risk ledger (data/positions.json):

  - Small accounts (<= $35k) run BARBELL mode (Simon Black TimeFlies + JDB).
  - Larger accounts (> $35k) run PURE JDB mode (NO TimeFlies barbell) — either
    Original @JDB_trading instruments (`jdb_original`: 2/3 Cake Shares + 1/3 K1/K2/K3 OTM Ladder)
    or EU spreads / CME Micro & E-Mini futures (`options`, `mes`, `both`).

Usage:
  python run.py profiles
  python run.py app --profile small_20k               # Launch Level 1 Signal-to-Entry Web UI + 5m Watcher
  python run.py watch --profile small_20k --once      # Headless CLI signal check (great for Task Scheduler)
  python run.py digest --profile small_20k --send     # Print & push Thursday TimeFlies / Friday JDB digest
  python run.py schedule show --profile small_20k     # Print/export Windows Task Scheduler automation commands
  python run.py plan --profile small_20k              # Auto-routes to Small-Account Barbell
  python run.py plan --profile small_20k_original     # Small-Account Barbell with Original JDB Cake+Cherry
  python run.py plan --profile jdb_original_100k      # Pure Original JDB ($100k, NO Barbell)
  python run.py plan --profile jdb_original_200k      # Pure Original JDB ($200k, NO Barbell)
  python run.py plan --profile jdb_mes_200k           # Pure JDB CME Micro/E-Mini ($200k, NO Barbell)
  python run.py barbell --profile small_20k           # Explicit Small-Account Barbell (<= $35k guardrail)
  python run.py jdb --profile jdb_original_100k       # Explicit Standalone JDB
  python run.py timeflies --profile small_20k_rut
  python run.py ddo --symbol ^GSPC --account 20000    # Standalone DataDrivenOptions Top-3 weekly plan (not in Web App)
  python run.py mr --account 20000                    # Standalone Connors RSI(2)+IBS Daily/Weekly CME Micro Scanner
  python run.py vix-curl --account 20000              # Standalone VIX Panic Curl (XSP Put Spread / MES) Scanner
  python run.py positions list | add | close
  python run.py options-check --json data/quotes/live_option_quotes_2026_12_11.json --fill ask
  python run.py test
"""

from __future__ import annotations

import argparse
import json
import sys
import unittest
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from options_lab.app.scheduler import (  # noqa: E402
    build_weekly_digest,
    build_windows_scheduler_spec,
    render_unix_crontab,
    render_windows_tasks_ps1,
    send_weekly_digest,
)
from options_lab.app.web import SignalAppController, run_headless_watcher, run_web_app  # noqa: E402
from options_lab.core.profiles import (  # noqa: E402
    DEFAULT_BARBELL_MAX_ACCOUNT_USD,
    list_profiles as _list_profiles_core,
    load_profile as _load_profile_core,
)
from options_lab.portfolio import barbell as barbell_mod  # noqa: E402
from options_lab.portfolio.positions import (  # noqa: E402
    add_position,
    close_position,
    load_positions,
)
from options_lab.strategies.ddo import advisor as ddo_advisor_mod  # noqa: E402
from options_lab.strategies.jdb import advisor as jdb_advisor_mod  # noqa: E402
from options_lab.strategies.jdb import options_check as jdb_opt_mod  # noqa: E402
from options_lab.strategies.mean_reversion import advisor as mr_mod  # noqa: E402
from options_lab.strategies.timeflies import advisor as tf_advisor_mod  # noqa: E402
from options_lab.strategies.vix_curl import advisor as vix_curl_mod  # noqa: E402

PROFILES_PATH = ROOT / "config" / "profiles.json"
DEFAULT_POSITIONS_PATH = ROOT / "data" / "positions.json"


def load_profile(name: Optional[str], profiles_path: Path = PROFILES_PATH) -> tuple[str, dict[str, Any]]:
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
    p = argparse.ArgumentParser(prog="run.py plan", add_help=True)
    p.add_argument("--profile", type=str, default=None, help="Named profile from config/profiles.json")
    known, extra = p.parse_known_args(argv)
    prof_name, prof = load_profile(known.profile)
    mode = prof["strategy_mode"]
    if mode == "barbell":
        return _cmd_barbell(["--profile", prof_name] + extra)
    return _cmd_jdb(["--profile", prof_name] + extra)


def _cmd_barbell(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="run.py barbell", add_help=True)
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
        "--jdb-watchlist", str(prof.get("jdb_watchlist", "config/watchlists/jdb_50.json")),
        "--positions", str(prof.get("positions_file", "data/positions.json")),
        "--md-out", str(prof.get("md_out", "reports/barbell_live_action_plan.md")),
        "--json-out", str(prof.get("json_out", "out/barbell_live_action_plan.json")),
    ] + extra
    return barbell_mod.main(forwarded)


def _cmd_jdb(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="run.py jdb", add_help=True)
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
            "--watchlist", str(prof.get("jdb_watchlist", "config/watchlists/jdb_50.json")),
            "--md-out", str(default_md),
            "--json-out", str(default_json),
        ]
    return jdb_advisor_mod.main(forwarded + extra)


def _cmd_timeflies(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="run.py timeflies", add_help=True)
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
            "--md-out", "reports/timeflies_live_action_plan.md",
            "--json-out", "out/timeflies_live_action_plan.json",
        ]
    return tf_advisor_mod.main(forwarded + extra)


def _cmd_positions(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="run.py positions", description="Manage live open positions ledger (data/positions.json)")
    parser.add_argument("--file", type=Path, default=DEFAULT_POSITIONS_PATH)
    sub = parser.add_subparsers(dest="action", required=True)

    sub.add_parser("list", help="List open and recently closed positions")

    p_add = sub.add_parser("add", help="Record a new open live trade")
    p_add.add_argument("--sleeve", choices=["timeflies", "jdb"], required=True)
    p_add.add_argument("--symbol", type=str, required=True)
    p_add.add_argument("--category", type=str, default="Uncategorized")
    p_add.add_argument("--instrument", type=str, default="option_spread", help="option_5leg | option_spread | cme_micro_future | jdb_original")
    p_add.add_argument("--direction", choices=["long", "short", "neutral"], default="neutral")
    p_add.add_argument("--qty", type=int, default=1)
    p_add.add_argument("--bp", type=float, required=True, help="Deployed Buying Power / debit paid in USD")
    p_add.add_argument("--risk", type=float, required=True, help="Hard stop risk (1R) in USD")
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
                f"  {x.id:<22} | {x.sleeve.upper():<9} | {x.symbol:<6} ({x.category:<17}) | "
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
        )
        print(f"Added open position: {created.id} ({created.symbol}, Risk=${created.risk_usd:,.0f}, BP=${created.buying_power_usd:,.0f})")
        return 0

    if args.action == "close":
        closed = close_position(args.file, args.id, realized_pnl_usd=args.pnl, exit_date=args.exit_date)
        print(f"Closed position: {closed.id} ({closed.symbol}, Realized PnL=${closed.realized_pnl_usd:+,.2f})")
        return 0

    return 1


def _add_custom_setup_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--strategy", choices=["jdb", "timeflies", "both"], default=None, help="Strategy to run: jdb, timeflies, or both (barbell)")
    p.add_argument("--account", type=float, default=None, help="Custom account equity in USD (overrides profile)")
    p.add_argument("--jdb-risk", type=float, default=None, help="Custom JDB risk fraction per trade (e.g. 0.02)")
    p.add_argument("--jdb-instrument", choices=["auto", "options", "mes", "emini", "both", "jdb_original"], default=None, help="Custom JDB instrument mode (use 'auto' to auto-suggest most efficient)")
    p.add_argument("--timeflies-capital", type=float, default=None, help="Custom TimeFlies cash sleeve in USD")
    p.add_argument("--timeflies-bp", type=float, default=None, help="Custom TimeFlies target Buying Power in USD")
    p.add_argument("--watchlist", type=Path, default=None, help="Custom JDB watchlist JSON/TXT path")
    p.add_argument("--jdb-only", action="store_true", help="Alias for --strategy jdb (pure JDB, no TimeFlies)")
    p.add_argument("--force-barbell", action="store_true", help="Force Barbell mode even above $35k")


def _build_profile_override(args: argparse.Namespace) -> Optional[dict[str, Any]]:
    has_custom = any(
        x is not None
        for x in (args.strategy, args.account, args.jdb_risk, args.jdb_instrument, args.timeflies_capital, args.timeflies_bp, args.watchlist)
    ) or args.jdb_only or args.force_barbell
    if not has_custom:
        return None
    base_name, base = load_profile(args.profile)
    acct = float(args.account if args.account is not None else base["account"])
    max_b = float(base.get("barbell_max_account_usd", DEFAULT_BARBELL_MAX_ACCOUNT_USD))
    if args.strategy == "timeflies":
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
    elif mode == "jdb_only":
        tf_cap, tf_bp = 0.0, 0.0
    else:
        tf_cap = float(args.timeflies_capital if args.timeflies_capital is not None else (base.get("timeflies_capital") or 3000.0))
        tf_bp = float(args.timeflies_bp if args.timeflies_bp is not None else (base.get("timeflies_bp") or 1000.0))
    inst = str(args.jdb_instrument or base["jdb_instrument"])
    tag_inst = "tf" if mode == "timeflies_only" else inst
    return {
        "name": f"custom_{mode}_{int(acct // 1000)}k_{tag_inst}",
        "strategy_mode": mode,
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
    p = argparse.ArgumentParser(prog="run.py app", description="Launch Level 1 Signal-to-Entry Web App & Live Watcher")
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
    p = argparse.ArgumentParser(prog="run.py watch", description="Headless CLI live signal watcher")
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
    p = argparse.ArgumentParser(prog="run.py digest", description="Build and optionally push Thursday TimeFlies / Friday JDB digest")
    p.add_argument("--profile", type=str, default=None, help="Profile from config/profiles.json")
    _add_custom_setup_args(p)
    p.add_argument("--type", dest="digest_type", choices=["auto", "thursday_timeflies", "friday_jdb", "full"], default="auto")
    p.add_argument("--sync", action="store_true", help="Refresh Yahoo cache and run Slow Clock sync before building digest")
    p.add_argument("--send", action="store_true", help="Dispatch digest via configured AlertNotifier channels (Telegram/Discord/Balloon)")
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
    p = argparse.ArgumentParser(prog="run.py schedule", description="Cross-platform scheduler helper (Windows Task Scheduler / macOS & Linux cron)")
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


def _cmd_test() -> int:
    loader = unittest.TestLoader()
    suite = loader.discover(start_dir=str(ROOT / "tests"), pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    return 0 if result.wasSuccessful() else 1


def main(argv: Optional[list[str]] = None) -> int:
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
    if cmd == "positions":
        return _cmd_positions(rest)
    if cmd == "options-check":
        return jdb_opt_mod.main(rest)
    if cmd == "test":
        return _cmd_test()
    print(f"Unknown command: '{cmd}'. Run `python run.py --help` for usage.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
