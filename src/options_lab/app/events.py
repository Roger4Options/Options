"""
Earnings & Macro Event Blackout Guard (FOMC / CPI / NFP / Single-Stock Earnings).

Zero-dependency event risk checks:
  - TimeFlies: warns whenever FOMC, CPI, or NFP falls inside the upcoming 8-day weekly cycle.
  - JDB Single Stocks: caches upcoming earnings dates (24h TTL in SQLite app_meta) and flags
    any ticker with earnings <= 14 days away (`EARNINGS IN XD — DEFINED-RISK SPREADS ONLY`).
"""

from __future__ import annotations

import datetime as dt
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Optional

from options_lab.app.db import SignalDB

# Indices & ETFs do not have single-stock quarterly earnings releases
NON_EARNINGS_SYMBOLS: set[str] = {
    "SPY", "QQQ", "IWM", "DIA", "XSP", "^GSPC", "^RUT", "^VIX", "^RVX", "^VXN",
    "SOXX", "TLT", "GLD", "SLV", "USO", "UUP", "HYG", "XLE", "XLF", "XLI",
    "EEM", "EWG", "EWJ", "EWN", "FXI", "ARKK",
}


def load_macro_events(path: Optional[Path] = None) -> list[dict[str, str]]:
    if path is None or not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return [e for e in raw.get("events", []) if "date" in e and "type" in e]
    except (OSError, json.JSONDecodeError):
        return []


def get_upcoming_macro_events(
    as_of: Optional[dt.date] = None,
    window_days: int = 8,
    macro_path: Optional[Path] = None,
) -> list[dict[str, Any]]:
    ref = as_of or dt.date.today()
    out: list[dict[str, Any]] = []
    for ev in load_macro_events(macro_path):
        try:
            ev_date = dt.date.fromisoformat(ev["date"])
        except ValueError:
            continue
        delta = (ev_date - ref).days
        if 0 <= delta <= window_days:
            out.append(
                {
                    "date": ev["date"],
                    "type": ev["type"],
                    "label": ev.get("label", ev["type"]),
                    "days_away": delta,
                }
            )
    return sorted(out, key=lambda x: x["days_away"])


def fetch_next_earnings_date(symbol: str, timeout: float = 5.0) -> Optional[str]:
    """Best-effort Yahoo Finance upcoming earnings date lookup (returns ISO date or None)."""
    sym = symbol.upper()
    if sym in NON_EARNINGS_SYMBOLS or sym.startswith("^"):
        return None
    enc = urllib.parse.quote(sym, safe="")
    url = f"https://query1.finance.yahoo.com/v10/finance/quoteSummary/{enc}?modules=calendarEvents"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; OptionsLab/2.0)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        res = (payload.get("quoteSummary", {}).get("result") or [{}])[0]
        dates = res.get("calendarEvents", {}).get("earnings", {}).get("earningsDate") or []
        if dates and isinstance(dates[0], dict) and dates[0].get("raw"):
            ts = int(dates[0]["raw"])
            return dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).date().isoformat()
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, KeyError, ValueError):
        return None
    return None


def get_cached_earnings_date(
    db: Optional[SignalDB],
    symbol: str,
    allow_network: bool = True,
    ttl_hours: float = 24.0,
) -> Optional[str]:
    """Return cached ISO earnings date (or fetch & cache for 24h in SQLite app_meta)."""
    sym = symbol.upper()
    if sym in NON_EARNINGS_SYMBOLS or sym.startswith("^"):
        return None
    meta_key = f"earnings_cache:{sym}"
    now_ts = dt.datetime.now().timestamp()
    if db is not None:
        raw = db.get_meta(meta_key)
        if raw:
            try:
                obj = json.loads(raw)
                if (now_ts - float(obj.get("ts", 0))) / 3600.0 <= ttl_hours:
                    return obj.get("date")
            except json.JSONDecodeError:
                pass
    if not allow_network:
        return None
    edate = fetch_next_earnings_date(sym)
    if db is not None:
        db.set_meta(meta_key, json.dumps({"ts": now_ts, "date": edate}))
    return edate


def evaluate_signal_event_risk(
    symbol: str,
    sleeve: str,
    as_of: Optional[dt.date] = None,
    earnings_date: Optional[str] = None,
    upcoming_macro: Optional[list[dict[str, Any]]] = None,
    earnings_blackout_days: int = 14,
) -> dict[str, Any]:
    """Evaluate event blackout risk for a JDB or TimeFlies signal."""
    ref = as_of or dt.date.today()
    macro_list = upcoming_macro or []

    if sleeve == "timeflies":
        if macro_list:
            ev_tags = ", ".join(f"{e['type']} ({e['date']})" for e in macro_list[:2])
            return {
                "has_warning": True,
                "kind": "MACRO_EVENT",
                "badge": f"MACRO: {ev_tags}",
                "note": f"High-impact macro event in cycle ({ev_tags}) — consider smaller size or skipping week.",
            }
        return {"has_warning": False, "kind": "", "badge": "", "note": ""}

    # JDB single-stock earnings blackout
    if earnings_date:
        try:
            ed = dt.date.fromisoformat(earnings_date)
            delta = (ed - ref).days
            if 0 <= delta <= earnings_blackout_days:
                return {
                    "has_warning": True,
                    "kind": "EARNINGS_BLACKOUT",
                    "badge": f"EARNINGS IN {delta}D ({earnings_date})",
                    "note": f"Earnings in {delta} days ({earnings_date}) — avoid linear short stops; use defined-risk vertical spreads only.",
                    "days_away": delta,
                }
        except ValueError:
            pass
    return {"has_warning": False, "kind": "", "badge": "", "note": ""}
