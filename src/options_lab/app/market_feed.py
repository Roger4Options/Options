"""Zero-dependency live intraday quote feed via Yahoo Finance chart API (5m bars + regularMarketPrice)."""

from __future__ import annotations

import concurrent.futures
import dataclasses
import datetime as dt
import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Optional


@dataclasses.dataclass(frozen=True)
class LiveQuote:
    symbol: str
    price: float
    day_high: float
    day_low: float
    prev_close: float
    change_pct: float
    market_state: str
    as_of: str


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> dt.date:
    """Return the nth occurrence (1-based) of `weekday` (0=Mon..6=Sun) in (year, month)."""
    first = dt.date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + dt.timedelta(days=offset + (n - 1) * 7)


def _last_weekday(year: int, month: int, weekday: int) -> dt.date:
    """Return the last occurrence of `weekday` in (year, month)."""
    nxt = dt.date(year + 1, 1, 1) if month == 12 else dt.date(year, month + 1, 1)
    last = nxt - dt.timedelta(days=1)
    offset = (last.weekday() - weekday) % 7
    return last - dt.timedelta(days=offset)


def _easter_sunday(year: int) -> dt.date:
    """Anonymous Gregorian algorithm for Easter Sunday (used for NYSE Good Friday)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return dt.date(year, month, day)


def _observed_fixed_holiday(d: dt.date) -> dt.date:
    if d.weekday() == 5:  # Saturday -> observed Friday
        return d - dt.timedelta(days=1)
    if d.weekday() == 6:  # Sunday -> observed Monday
        return d + dt.timedelta(days=1)
    return d


def is_us_market_holiday(d: dt.date) -> bool:
    """True on standard NYSE market holidays (pure stdlib, year-independent)."""
    y = d.year
    holidays = {
        _observed_fixed_holiday(dt.date(y, 1, 1)),          # New Year's Day
        _nth_weekday(y, 1, 0, 3),                           # MLK Jr. Day
        _nth_weekday(y, 2, 0, 3),                           # Presidents' Day
        _easter_sunday(y) - dt.timedelta(days=2),           # Good Friday
        _last_weekday(y, 5, 0),                             # Memorial Day
        _observed_fixed_holiday(dt.date(y, 6, 19)),         # Juneteenth
        _observed_fixed_holiday(dt.date(y, 7, 4)),          # Independence Day
        _nth_weekday(y, 9, 0, 1),                           # Labor Day
        _nth_weekday(y, 11, 3, 4),                          # Thanksgiving
        _observed_fixed_holiday(dt.date(y, 12, 25)),        # Christmas
    }
    return d in holidays


def to_ny_time(now_utc: Optional[dt.datetime] = None) -> dt.datetime:
    """Convert UTC datetime to exact US Eastern time (handles EDT/EST DST cleanly on Windows without tzdata)."""
    t = now_utc or dt.datetime.now(dt.timezone.utc)
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    else:
        t = t.astimezone(dt.timezone.utc)
    y = t.year
    dst_start_utc = dt.datetime.combine(_nth_weekday(y, 3, 6, 2), dt.time(7, 0), tzinfo=dt.timezone.utc)
    dst_end_utc = dt.datetime.combine(_nth_weekday(y, 11, 6, 1), dt.time(6, 0), tzinfo=dt.timezone.utc)
    offset = dt.timedelta(hours=-4) if (dst_start_utc <= t < dst_end_utc) else dt.timedelta(hours=-5)
    return t.astimezone(dt.timezone(offset))


def is_us_market_hours(now_utc: Optional[dt.datetime] = None) -> bool:
    """True during regular NYSE/CBOE session (Mon-Fri 09:30-16:05 ET, excluding NYSE holidays)."""
    ny = to_ny_time(now_utc)
    if ny.weekday() >= 5 or is_us_market_holiday(ny.date()):
        return False
    mins = ny.hour * 60 + ny.minute
    return (9 * 60 + 25) <= mins <= (16 * 60 + 5)


def is_timeflies_entry_window(now_utc: Optional[dt.datetime] = None) -> bool:
    """True on Thursday late U.S. session (13:30-16:00 ET, excluding holidays) for Simon Black TimeFlies."""
    ny = to_ny_time(now_utc)
    if ny.weekday() != 3 or is_us_market_holiday(ny.date()):
        return False
    mins = ny.hour * 60 + ny.minute
    return (13 * 60 + 30) <= mins <= (16 * 60)


def _yahoo_symbol_for_ticker(symbol: str) -> tuple[str, float]:
    """Map synthetic EU mini-index tickers like XSP -> (^GSPC, 0.1) for live spot pricing."""
    s = symbol.upper()
    if s == "XSP":
        return "^GSPC", 0.1
    return s, 1.0


def fetch_live_quote(symbol: str, timeout: float = 10.0) -> Optional[LiveQuote]:
    """Fetch latest intraday quote & session high/low for one symbol via stdlib urllib."""
    ysym, scale = _yahoo_symbol_for_ticker(symbol)
    enc = urllib.parse.quote(ysym, safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{enc}?range=5d&interval=5m"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; OptionsLabApp/2.0)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None

    results = payload.get("chart", {}).get("result") or []
    if not results:
        return None
    res = results[0]
    meta = res.get("meta", {})
    quote = (res.get("indicators", {}).get("quote") or [{}])[0]
    timestamps = res.get("timestamp") or []

    # Determine latest trading session date from timestamps so day_high/day_low reflect the active session
    closes = quote.get("close") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []

    last_bar_close = None
    last_bar_date = None
    for ts, c in zip(reversed(timestamps), reversed(closes)):
        if c is not None and c > 0:
            last_bar_close = float(c)
            last_bar_date = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).date()
            break

    raw_price = meta.get("regularMarketPrice") or last_bar_close
    if raw_price is None or float(raw_price) <= 0:
        return None
    price = float(raw_price) * scale

    sess_highs: list[float] = []
    sess_lows: list[float] = []
    if last_bar_date is not None:
        for ts, h, l in zip(timestamps, highs, lows):
            d = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).date()
            if d == last_bar_date:
                if h is not None and h > 0:
                    sess_highs.append(float(h) * scale)
                if l is not None and l > 0:
                    sess_lows.append(float(l) * scale)

    meta_hi = meta.get("regularMarketDayHigh")
    meta_lo = meta.get("regularMarketDayLow")
    day_high = max(
        [price] + sess_highs + ([float(meta_hi) * scale] if meta_hi and float(meta_hi) > 0 else [])
    )
    day_low = min(
        [price] + sess_lows + ([float(meta_lo) * scale] if meta_lo and float(meta_lo) > 0 else [])
    )
    prev_raw = meta.get("chartPreviousClose") or meta.get("previousClose") or raw_price
    prev_close = float(prev_raw) * scale
    chg_pct = ((price / prev_close) - 1.0) * 100.0 if prev_close > 0 else 0.0
    m_time = meta.get("regularMarketTime")
    as_of = (
        dt.datetime.fromtimestamp(int(m_time), tz=dt.timezone.utc).isoformat(timespec="seconds")
        if m_time
        else dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    )

    return LiveQuote(
        symbol=symbol.upper(),
        price=round(price, 2),
        day_high=round(day_high, 2),
        day_low=round(day_low, 2),
        prev_close=round(prev_close, 2),
        change_pct=round(chg_pct, 2),
        market_state=str(meta.get("marketState", "UNKNOWN")),
        as_of=as_of,
    )


def fetch_live_quotes(symbols: list[str], max_workers: int = 8) -> dict[str, LiveQuote]:
    """Fetch live intraday quotes for multiple symbols concurrently."""
    uniq = sorted({s.upper() for s in symbols if s})
    if not uniq:
        return {}
    out: dict[str, LiveQuote] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(max_workers, len(uniq))) as ex:
        fut_map = {ex.submit(fetch_live_quote, sym): sym for sym in uniq}
        for fut in concurrent.futures.as_completed(fut_map):
            sym = fut_map[fut]
            try:
                q = fut.result()
                if q is not None:
                    out[sym] = q
            except Exception:
                continue
    return out
