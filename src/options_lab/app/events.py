"""
Earnings & Macro Event Blackout Guard (FOMC / CPI / NFP / Single-Stock Earnings).

Zero-dependency event risk checks:
  - TimeFlies: warns whenever FOMC, CPI, or NFP falls inside the upcoming 8-day weekly cycle.
  - JDB Single Stocks: caches upcoming earnings dates (24h TTL in SQLite app_meta) and flags
    any ticker with earnings <= 14 days away (`EARNINGS IN XD — DEFINED-RISK SPREADS ONLY`).
"""

from __future__ import annotations

import datetime as dt
import http.cookiejar
import json
import logging
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from options_lab.app.db import SignalDB
from options_lab.core.http import _read_capped, _SafeHTTPSRedirectHandler, safe_http_get_json
from options_lab.core.types import (
    EarningsStatusDict,
    EventRiskDict,
    MacroCalendarStatusDict,
    UpcomingMacroEventDict,
)

logger = logging.getLogger(__name__)

_YAHOO_CRUMB_LOCK = threading.Lock()
_YAHOO_CRUMB_STATE: dict[str, Any] = {"opener": None, "crumb": "", "ts": 0.0}
_YAHOO_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


def _get_yahoo_crumb_opener(timeout: float = 5.0) -> tuple[urllib.request.OpenerDirector, str]:
    """Acquire and cache a Yahoo Finance cookie + crumb pair using pure stdlib CookieJar (30m TTL)."""
    now_ts = dt.datetime.now(dt.UTC).timestamp()
    with _YAHOO_CRUMB_LOCK:
        if _YAHOO_CRUMB_STATE["opener"] is not None and _YAHOO_CRUMB_STATE["crumb"] and (now_ts - float(_YAHOO_CRUMB_STATE["ts"])) < 1800.0:
            return _YAHOO_CRUMB_STATE["opener"], str(_YAHOO_CRUMB_STATE["crumb"])
        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cj),
            _SafeHTTPSRedirectHandler(resolve_dns=True),
        )
        try:
            with opener.open(
                urllib.request.Request("https://fc.yahoo.com", headers={"User-Agent": _YAHOO_BROWSER_UA}),
                timeout=timeout,
            ) as _resp:
                _resp.read(1024)
        except (urllib.error.URLError, OSError):
            logger.debug("fc.yahoo.com consent cookie probe returned non-2xx as expected")
        req_c = urllib.request.Request("https://query1.finance.yahoo.com/v1/test/getcrumb", headers={"User-Agent": _YAHOO_BROWSER_UA})
        with opener.open(req_c, timeout=timeout) as resp_c:
            crumb = _read_capped(resp_c, 1024).decode("utf-8", errors="replace").strip()
        if not crumb:
            raise ValueError("Empty Yahoo crumb returned")
        _YAHOO_CRUMB_STATE.update({"opener": opener, "crumb": crumb, "ts": now_ts})
        return opener, crumb

# Indices & ETFs do not have single-stock quarterly earnings releases
NON_EARNINGS_SYMBOLS: set[str] = {
    "SPY", "QQQ", "IWM", "DIA", "XSP", "^GSPC", "^RUT", "^VIX", "^RVX", "^VXN",
    "SOXX", "TLT", "GLD", "SLV", "USO", "UUP", "HYG", "XLE", "XLF", "XLI",
    "EEM", "EWG", "EWJ", "EWN", "FXI", "ARKK",
}


def load_macro_events(path: Path | None = None) -> list[dict[str, str]]:
    if path is None or not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return [e for e in raw.get("events", []) if "date" in e and "type" in e]
    except (OSError, json.JSONDecodeError):
        return []


def get_macro_calendar_status(
    as_of: dt.date | None = None,
    macro_path: Path | None = None,
) -> MacroCalendarStatusDict:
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
    as_of: dt.date | None = None,
    window_days: int = 8,
    macro_path: Path | None = None,
) -> list[UpcomingMacroEventDict]:
    ref = as_of or dt.date.today()
    out: list[UpcomingMacroEventDict] = []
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


def fetch_next_earnings_status(symbol: str, timeout: float = 5.0) -> EarningsStatusDict:
    """
    3-state earnings lookup (M8 fix — uses Yahoo cookie+crumb handshake AND never confuses error with 'clear'):
      - `not_applicable`: index/ETF with no earnings
      - `known_event`: verified upcoming ISO date returned
      - `known_clear`: Yahoo responded 200 OK with empty upcoming earnings list
      - `unknown`: Yahoo returned 401/403/5xx/network error — caller MUST warn user!
    """
    sym = symbol.upper()
    if sym in NON_EARNINGS_SYMBOLS or sym.startswith("^") or sym.endswith("=F"):
        return {"status": "not_applicable", "date": None, "error": None}
    enc = urllib.parse.quote(sym, safe="")
    try:
        try:
            opener, crumb = _get_yahoo_crumb_opener(timeout=timeout)
            url = (
                f"https://query1.finance.yahoo.com/v10/finance/quoteSummary/{enc}"
                f"?modules=calendarEvents&crumb={urllib.parse.quote(crumb, safe='')}"
            )
            req = urllib.request.Request(url, headers={"User-Agent": _YAHOO_BROWSER_UA})
            with opener.open(req, timeout=timeout) as resp:
                payload = json.loads(_read_capped(resp, 512_000).decode("utf-8"))
        except (OSError, urllib.error.URLError, ValueError, RuntimeError):
            # Fallback to direct SSRF-hardened request
            url = f"https://query1.finance.yahoo.com/v10/finance/quoteSummary/{enc}?modules=calendarEvents"
            payload = safe_http_get_json(
                url,
                headers={"User-Agent": _YAHOO_BROWSER_UA},
                timeout=timeout,
                max_bytes=512_000,
                retries=0,
            )
        res = (payload.get("quoteSummary", {}).get("result") or [{}])[0]
        dates = res.get("calendarEvents", {}).get("earnings", {}).get("earningsDate") or []
        if dates and isinstance(dates[0], dict) and dates[0].get("raw"):
            ts = int(dates[0]["raw"])
            return {
                "status": "known_event",
                "date": dt.datetime.fromtimestamp(ts, tz=dt.UTC).date().isoformat(),
                "error": None,
            }
        return {"status": "known_clear", "date": None, "error": None}
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, KeyError, ValueError) as exc:
        return {"status": "unknown", "date": None, "error": str(exc)[:160]}


def fetch_next_earnings_date(symbol: str, timeout: float = 5.0) -> str | None:
    """Backwards-compatible wrapper returning ISO date or None."""
    return fetch_next_earnings_status(symbol, timeout=timeout).get("date")


def get_cached_earnings_status(
    db: SignalDB | None,
    symbol: str,
    allow_network: bool = True,
    ttl_hours: float = 24.0,
    error_ttl_hours: float = 0.5,
) -> EarningsStatusDict:
    """Return 3-state earnings status cached in SQLite (errors cached only 30m, never 24h!)."""
    sym = symbol.upper()
    if sym in NON_EARNINGS_SYMBOLS or sym.startswith("^") or sym.endswith("=F"):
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
    db: SignalDB | None,
    symbol: str,
    allow_network: bool = True,
    ttl_hours: float = 24.0,
) -> str | None:
    """Backwards-compatible helper returning cached ISO earnings date or None."""
    return get_cached_earnings_status(db, symbol, allow_network=allow_network, ttl_hours=ttl_hours).get("date")


def evaluate_signal_event_risk(
    symbol: str,
    sleeve: str,
    as_of: dt.date | None = None,
    earnings_date: str | None = None,
    upcoming_macro: Sequence[UpcomingMacroEventDict] | None = None,
    earnings_blackout_days: int = 14,
    earnings_status: str | None = None,
) -> EventRiskDict:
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
    if earnings_status == "unknown" and sym not in NON_EARNINGS_SYMBOLS and not sym.startswith("^") and not sym.endswith("=F"):
        return {
            "has_warning": True,
            "kind": "EARNINGS_UNKNOWN",
            "badge": "EARNINGS UNVERIFIED",
            "note": "Upcoming earnings date could not be verified (Yahoo feed unavailable) — check earnings date manually before entry.",
        }
    return {"has_warning": False, "kind": "", "badge": "", "note": ""}
