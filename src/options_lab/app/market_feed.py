"""Zero-dependency live intraday quote feed via Yahoo Finance chart API (5m bars + regularMarketPrice)."""

from __future__ import annotations

import concurrent.futures
import dataclasses
import datetime as dt
import json
import logging
import urllib.error
import urllib.parse

from options_lab.core.calendar import (
    count_us_trading_days as count_us_trading_days,
)
from options_lab.core.calendar import (
    is_timeflies_entry_window as is_timeflies_entry_window,
)
from options_lab.core.calendar import (
    is_us_early_close_day as is_us_early_close_day,
)
from options_lab.core.calendar import (
    is_us_market_holiday as is_us_market_holiday,
)
from options_lab.core.calendar import (
    is_us_market_hours as is_us_market_hours,
)
from options_lab.core.calendar import (
    to_ny_time as to_ny_time,
)
from options_lab.core.http import safe_http_get_json
from options_lab.core.instruments import round_market_price

logger = logging.getLogger(__name__)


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


def _yahoo_symbol_for_ticker(symbol: str) -> tuple[str, float]:
    """Map IBKR / synthetic index tickers (XSP, RUT, SPX) to their Yahoo Finance live spot symbols."""
    s = symbol.upper()
    if s == "XSP":
        return "^GSPC", 0.1
    if s == "RUT":
        return "^RUT", 1.0
    if s == "SPX":
        return "^GSPC", 1.0
    return s, 1.0


def fetch_live_quote(symbol: str, timeout: float = 10.0) -> LiveQuote | None:
    """Fetch latest intraday quote & session high/low for one symbol via stdlib urllib."""
    ysym, scale = _yahoo_symbol_for_ticker(symbol)
    enc = urllib.parse.quote(ysym, safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{enc}?range=5d&interval=5m"
    try:
        payload = safe_http_get_json(url, timeout=timeout, retries=1)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, ValueError):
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
    close_by_session: dict[dt.date, float] = {}
    for ts, c in zip(timestamps, closes, strict=False):
        if c is not None and c > 0:
            ny_d = to_ny_time(dt.datetime.fromtimestamp(ts, tz=dt.UTC)).date()
            close_by_session[ny_d] = float(c)
            last_bar_close = float(c)
            last_bar_date = ny_d

    raw_price = meta.get("regularMarketPrice") or last_bar_close
    if raw_price is None or float(raw_price) <= 0:
        return None
    price = float(raw_price) * scale

    sess_highs: list[float] = []
    sess_lows: list[float] = []
    if last_bar_date is not None:
        for ts, hi, lo in zip(timestamps, highs, lows, strict=False):
            d = to_ny_time(dt.datetime.fromtimestamp(ts, tz=dt.UTC)).date()
            if d == last_bar_date:
                if hi is not None and hi > 0:
                    sess_highs.append(float(hi) * scale)
                if lo is not None and lo > 0:
                    sess_lows.append(float(lo) * scale)

    meta_hi = meta.get("regularMarketDayHigh")
    meta_lo = meta.get("regularMarketDayLow")
    day_high = max(
        [price] + sess_highs + ([float(meta_hi) * scale] if meta_hi and float(meta_hi) > 0 else [])
    )
    day_low = min(
        [price] + sess_lows + ([float(meta_lo) * scale] if meta_lo and float(meta_lo) > 0 else [])
    )
    # Use the true prior trading session close (NOT Yahoo's `chartPreviousClose`, which is 5 sessions ago!)
    sorted_sessions = sorted(close_by_session.keys())
    prior_session_close = close_by_session[sorted_sessions[-2]] if len(sorted_sessions) >= 2 else None
    prev_raw = (
        meta.get("regularMarketPreviousClose")
        or meta.get("previousClose")
        or prior_session_close
        or meta.get("chartPreviousClose")
        or raw_price
    )
    prev_close = float(prev_raw) * scale
    chg_pct = ((price / prev_close) - 1.0) * 100.0 if prev_close > 0 else 0.0
    m_time = meta.get("regularMarketTime")
    as_of = (
        dt.datetime.fromtimestamp(int(m_time), tz=dt.UTC).isoformat(timespec="seconds")
        if m_time
        else dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    )

    return LiveQuote(
        symbol=symbol.upper(),
        price=round_market_price(price),
        day_high=round_market_price(day_high),
        day_low=round_market_price(day_low),
        prev_close=round_market_price(prev_close),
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
            except (OSError, ValueError, KeyError, RuntimeError) as exc:
                logger.warning("Live quote fetch failed for %s: %s", sym, exc)
                continue
    return out
