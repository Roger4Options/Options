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


def get_macro_calendar_status(
    as_of: Optional[dt.date] = None,
    macro_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Check whether `config/macro_events.json` is expired or nearing expiry (S5)."""
    ref = as_of or dt.date.today()
    if macro_path is None or not macro_path.exists():
        return {"expired": True, "warning": "Macro event calendar file missing (config/macro_events.json)."}
    try:
        raw = json.loads(macro_path.read_text(encoding="utf-8"))
        valid_until = raw.get("valid_until")
        if not valid_until:
            ev_dates = [e["date"] for e in raw.get("events", []) if "date" in e]
            valid_until = max(ev_dates) if ev_dates else None
        if valid_until:
            vu = dt.date.fromisoformat(valid_until)
            days_left = (vu - ref).days
            if days_left < 0:
                return {
                    "expired": True,
                    "valid_until": valid_until,
                    "warning": f"Macro event calendar expired on {valid_until} — update config/macro_events.json!",
                }
            if days_left <= 14:
                return {
                    "expired": False,
                    "valid_until": valid_until,
                    "warning": f"Macro event calendar expires in {days_left}d ({valid_until}) — refresh config/macro_events.json soon.",
                }
        return {"expired": False, "valid_until": valid_until, "warning": ""}
    except (OSError, json.JSONDecodeError, ValueError):
        return {"expired": True, "warning": "Macro event calendar unreadable."}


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
    cal_st = get_macro_calendar_status(ref, macro_path)
    if cal_st.get("warning"):
        out.append(
            {
                "date": cal_st.get("valid_until") or ref.isoformat(),
                "type": "CALENDAR",
                "label": cal_st["warning"],
                "days_away": 0,
            }
        )
    return sorted(out, key=lambda x: x["days_away"])


def fetch_next_earnings_status(symbol: str, timeout: float = 5.0) -> dict[str, Any]:
    """
    3-state earnings lookup (M8 fix — never confuse HTTP 401/error with 'no earnings'!):
      - `not_applicable`: index/ETF with no earnings
      - `known_event`: verified upcoming ISO date returned
      - `known_clear`: Yahoo responded 200 OK with empty upcoming earnings list
      - `unknown`: Yahoo returned 401/403/5xx/network error — caller MUST warn user!
    """
    sym = symbol.upper()
    if sym in NON_EARNINGS_SYMBOLS or sym.startswith("^"):
        return {"status": "not_applicable", "date": None, "error": None}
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
            return {
                "status": "known_event",
                "date": dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).date().isoformat(),
                "error": None,
            }
        return {"status": "known_clear", "date": None, "error": None}
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, KeyError, ValueError) as exc:
        return {"status": "unknown", "date": None, "error": str(exc)[:160]}


def fetch_next_earnings_date(symbol: str, timeout: float = 5.0) -> Optional[str]:
    """Backwards-compatible wrapper returning ISO date or None."""
    return fetch_next_earnings_status(symbol, timeout=timeout).get("date")


def get_cached_earnings_status(
    db: Optional[SignalDB],
    symbol: str,
    allow_network: bool = True,
    ttl_hours: float = 24.0,
    error_ttl_hours: float = 0.5,
) -> dict[str, Any]:
    """Return 3-state earnings status cached in SQLite (errors cached only 30m, never 24h!)."""
    sym = symbol.upper()
    if sym in NON_EARNINGS_SYMBOLS or sym.startswith("^"):
        return {"status": "not_applicable", "date": None, "error": None}
    meta_key = f"earnings_cache:{sym}"
    now_ts = dt.datetime.now().timestamp()
    if db is not None:
        raw = db.get_meta(meta_key)
        if raw:
            try:
                obj = json.loads(raw)
                st = obj.get("status")
                if not st:
                    st = "known_event" if obj.get("date") else "unknown"
                eff_ttl = error_ttl_hours if st == "unknown" else ttl_hours
                if (now_ts - float(obj.get("ts", 0))) / 3600.0 <= eff_ttl:
                    return {"status": st, "date": obj.get("date"), "error": obj.get("error")}
            except json.JSONDecodeError:
                pass
    if not allow_network:
        return {"status": "unknown", "date": None, "error": "network disabled"}
    info = fetch_next_earnings_status(sym)
    if db is not None:
        db.set_meta(meta_key, json.dumps({"ts": now_ts, **info}))
    return info


def get_cached_earnings_date(
    db: Optional[SignalDB],
    symbol: str,
    allow_network: bool = True,
    ttl_hours: float = 24.0,
) -> Optional[str]:
    """Backwards-compatible helper returning cached ISO earnings date or None."""
    return get_cached_earnings_status(db, symbol, allow_network=allow_network, ttl_hours=ttl_hours).get("date")


def evaluate_signal_event_risk(
    symbol: str,
    sleeve: str,
    as_of: Optional[dt.date] = None,
    earnings_date: Optional[str] = None,
    upcoming_macro: Optional[list[dict[str, Any]]] = None,
    earnings_blackout_days: int = 14,
    earnings_status: Optional[str] = None,
) -> dict[str, Any]:
    """Evaluate event blackout risk for a JDB or TimeFlies signal (explicitly flags 'unknown' earnings!)."""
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

    sym = symbol.upper()
    if earnings_status == "unknown" and sym not in NON_EARNINGS_SYMBOLS and not sym.startswith("^"):
        return {
            "has_warning": True,
            "kind": "EARNINGS_UNKNOWN",
            "badge": "EARNINGS UNVERIFIED",
            "note": "Upcoming earnings date could not be verified (Yahoo feed unavailable) — check earnings date manually before entry.",
        }
    return {"has_warning": False, "kind": "", "badge": "", "note": ""}
