#!/usr/bin/env python3
"""
Options Lab — Single Unified Command-Line Entry Point.

Clean 1-line commands backed by named account profiles (config/profiles.json) and
your live open-position risk ledger (data/positions.json):

  python run.py profiles
  python run.py barbell --profile small_20k
  python run.py barbell --profile large_200k --refresh-cache
  python run.py jdb --profile small_20k --instrument both
  python run.py timeflies --profile small_20k_rut
  python run.py positions list
  python run.py positions add --sleeve jdb --symbol FXI --category China_EM --instrument option_spread --direction long --qty 2 --bp 356 --risk 356 --notes "2x 32C/50C"
  python run.py positions close --id JDB-2026-12-11-FXI --pnl 420
  python run.py options-check --json data/quotes/live_option_quotes_2026_12_11.json --mode spread --fill ask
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

from options_lab.portfolio import barbell as barbell_mod  # noqa: E402
from options_lab.portfolio.positions import (  # noqa: E402
    add_position,
    close_position,
    load_positions,
)
from options_lab.strategies.jdb import advisor as jdb_advisor_mod  # noqa: E402
from options_lab.strategies.jdb import options_check as jdb_opt_mod  # noqa: E402
from options_lab.strategies.timeflies import advisor as tf_advisor_mod  # noqa: E402

PROFILES_PATH = ROOT / "config" / "profiles.json"
DEFAULT_POSITIONS_PATH = ROOT / "data" / "positions.json"


def load_profile(name: Optional[str], profiles_path: Path = PROFILES_PATH) -> tuple[str, dict[str, Any]]:
    data = json.loads(profiles_path.read_text(encoding="utf-8"))
    prof_name = name or data.get("default_profile", "small_20k")
    profiles = data.get("profiles", {})
    if prof_name not in profiles:
        avail = ", ".join(sorted(profiles.keys()))
        raise SystemExit(f"Unknown profile '{prof_name}'. Available profiles: {avail}")
    return prof_name, profiles[prof_name]


def _cmd_profiles() -> int:
    data = json.loads(PROFILES_PATH.read_text(encoding="utf-8"))
    default_name = data.get("default_profile", "")
    print("\nConfigured Account Profiles (config/profiles.json):")
    for k, p in data.get("profiles", {}).items():
        tag = " [DEFAULT]" if k == default_name else ""
        print(
            f"  - {k:<15}{tag}: Account=${p['account']:,.0f} | TF=${p['timeflies_capital']:,.0f} (BP<=${p['timeflies_bp']:,.0f}) | "
            f"JDB Risk={p['jdb_risk']*100:.1f}% | Mode={p['jdb_instrument'].upper()}"
        )
        print(f"    {p.get('description', '')}")
    return 0


def _cmd_barbell(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="run.py barbell", add_help=True)
    p.add_argument("--profile", type=str, default=None, help="Named profile from config/profiles.json (default: small_20k)")
    known, extra = p.parse_known_args(argv)
    prof_name, prof = load_profile(known.profile)
    print(f"[Profile: {prof_name}] {prof.get('description', '')}")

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
        jdb_cap = max(1000.0, float(prof["account"]) - float(prof["timeflies_capital"]))
        print(f"[Profile: {prof_name} -> JDB Sleeve ${jdb_cap:,.0f}]")
        forwarded = [
            "--account", str(jdb_cap),
            "--risk", str(prof["jdb_risk"]),
            "--instrument", str(prof["jdb_instrument"]),
            "--watchlist", str(prof.get("jdb_watchlist", "config/watchlists/jdb_50.json")),
            "--md-out", "reports/jdb_live_action_plan.md",
            "--json-out", "out/jdb_live_action_plan.json",
        ]
    return jdb_advisor_mod.main(forwarded + extra)


def _cmd_timeflies(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="run.py timeflies", add_help=True)
    p.add_argument("--profile", type=str, default=None, help="Optional profile from config/profiles.json")
    known, extra = p.parse_known_args(argv)
    forwarded: list[str] = []
    if known.profile is not None:
        prof_name, prof = load_profile(known.profile)
        print(f"[Profile: {prof_name} -> TimeFlies Sleeve ${prof['timeflies_capital']:,.0f}, BP <= ${prof['timeflies_bp']:,.0f}]")
        forwarded = [
            "--account", str(prof["timeflies_capital"]),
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
    p_add.add_argument("--instrument", type=str, default="option_spread", help="option_5leg | option_spread | cme_micro_future")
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
    if cmd == "barbell":
        return _cmd_barbell(rest)
    if cmd == "jdb":
        return _cmd_jdb(rest)
    if cmd == "timeflies":
        return _cmd_timeflies(rest)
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
