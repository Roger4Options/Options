"""Shared OHLC Bar model, resampling, CSV persistence, and smart deduplicated Yahoo Finance cache."""

from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import io
import logging
import math
import re
import threading
import urllib.parse
from pathlib import Path
from typing import Literal

from options_lab.core.calendar import is_us_market_holiday, to_ny_time, us_market_close_minutes
from options_lab.core.http import safe_http_get_json
from options_lab.core.storage import atomic_write_text

logger = logging.getLogger(__name__)

# Records tickers whose latest load fell back to stale local cache due to Yahoo fetch failure
_STALE_FALLBACKS_LOCK = threading.Lock()
LAST_STALE_FALLBACKS: dict[str, str] = {}


def get_stale_fallbacks() -> dict[str, str]:
    """Return a thread-safe snapshot of tickers currently using stale fallback cache."""
    with _STALE_FALLBACKS_LOCK:
        return dict(LAST_STALE_FALLBACKS)


def _ny_now_and_close(now_utc: dt.datetime | None = None) -> tuple[dt.datetime, int]:
    """Return current US Eastern datetime and today's NYSE close time in minutes (780 on half-days, 960 normally)."""
    ny = to_ny_time(now_utc)
    return ny, us_market_close_minutes(ny.date())


def _has_remaining_us_trading_day_in_month(ref: dt.date) -> bool:
    cur = ref + dt.timedelta(days=1)
    while cur.month == ref.month:
        if cur.weekday() < 5 and not is_us_market_holiday(cur):
            return True
        cur += dt.timedelta(days=1)
    return False


@dataclasses.dataclass(frozen=True)
class Bar:
    date: dt.date
    open: float
    high: float
    low: float
    close: float


def resample_bars(
    daily_bars: list[Bar],
    timeframe: Literal["D", "W", "M", "Q"],
    drop_incomplete: bool = False,
    reference_date: dt.date | None = None,
    now_utc: dt.datetime | None = None,
) -> list[Bar]:
    if not daily_bars:
        return []
    if timeframe == "D":
        out_d = sorted(daily_bars, key=lambda x: x.date)
        if drop_incomplete and out_d:
            ny, close_mins = _ny_now_and_close(now_utc)
            ref = reference_date or ny.date()
            ny_mins = ny.hour * 60 + ny.minute
            # If bar is from today's still-open session (before NYSE close + 5m), drop the incomplete daily candle
            if out_d[-1].date == ref and reference_date is None and ny.weekday() < 5 and ny_mins < (close_mins + 5):
                out_d.pop()
        return out_d

    def bucket_key(d: dt.date) -> tuple[int, int]:
        if timeframe == "W":
            iso = d.isocalendar()
            return (iso.year, iso.week)
        if timeframe == "M":
            return (d.year, d.month)
        if timeframe == "Q":
            return (d.year, (d.month - 1) // 3 + 1)
        raise ValueError(f"Unsupported timeframe: {timeframe}")

    grouped: list[Bar] = []
    cur_key: tuple[int, int] | None = None
    cur_o = cur_h = cur_l = cur_c = 0.0
    cur_d = daily_bars[0].date

    for b in sorted(daily_bars, key=lambda x: x.date):
        k = bucket_key(b.date)
        if cur_key is None:
            cur_key = k
            cur_o, cur_h, cur_l, cur_c, cur_d = b.open, b.high, b.low, b.close, b.date
        elif k == cur_key:
            cur_h = max(cur_h, b.high)
            cur_l = min(cur_l, b.low)
            cur_c = b.close
            cur_d = b.date
        else:
            grouped.append(Bar(cur_d, cur_o, cur_h, cur_l, cur_c))
            cur_key = k
            cur_o, cur_h, cur_l, cur_c, cur_d = b.open, b.high, b.low, b.close, b.date

    if cur_key is not None:
        grouped.append(Bar(cur_d, cur_o, cur_h, cur_l, cur_c))

    # Drop in-progress current week/month/quarter bar using US Eastern market time (never local OS clock!)
    if drop_incomplete and grouped:
        ny, close_mins = _ny_now_and_close(now_utc)
        ref = reference_date or ny.date()
        ny_mins = ny.hour * 60 + ny.minute
        market_still_open_today = (reference_date is None) and (ref.weekday() < 5) and (not is_us_market_holiday(ref)) and (ny_mins < close_mins + 5)
        last_d = grouped[-1].date
        if timeframe == "W":
            if last_d.isocalendar()[:2] == ref.isocalendar()[:2]:
                friday = ref + dt.timedelta(days=(4 - ref.weekday()))
                last_trading_day = friday - dt.timedelta(days=1) if is_us_market_holiday(friday) else friday
                if ref < last_trading_day or (ref == last_trading_day and market_still_open_today):
                    grouped.pop()
        elif timeframe == "M":
            if (last_d.year, last_d.month) == (ref.year, ref.month):
                if _has_remaining_us_trading_day_in_month(ref) or market_still_open_today:
                    grouped.pop()
        elif timeframe == "Q":
            if (last_d.year, (last_d.month - 1) // 3) == (ref.year, (ref.month - 1) // 3):
                q_end_month = ((ref.month - 1) // 3 + 1) * 3
                if ref.month < q_end_month or _has_remaining_us_trading_day_in_month(ref) or market_still_open_today:
                    grouped.pop()
    return grouped


def bars_per_year_for_timeframe(timeframe: Literal["D", "W", "M", "Q"]) -> float:
    return {"D": 252.0, "W": 52.0, "M": 12.0, "Q": 4.0}[timeframe]


def load_csv_bars(path: Path) -> list[Bar]:
    bars: list[Bar] = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError(f"Empty CSV: {path}")
        cols = {c.strip().lower(): c for c in reader.fieldnames}
        for req in ("date", "open", "high", "low", "close"):
            if req not in cols:
                raise ValueError(f"CSV missing required column '{req}': found {reader.fieldnames}")
        for row in reader:
            try:
                raw_date = row[cols["date"]].strip()[:10]
                d = dt.date.fromisoformat(raw_date)
                o = float(row[cols["open"]])
                h = float(row[cols["high"]])
                low = float(row[cols["low"]])
                c = float(row[cols["close"]])
                if not all(math.isfinite(v) and v > 0.0 for v in (o, h, low, c)):
                    continue
                bars.append(Bar(d, o, h, low, c))
            except (ValueError, KeyError):
                continue
    return sorted(bars, key=lambda b: b.date)


def save_csv_bars(path: Path, bars: list[Bar]) -> None:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["Date", "Open", "High", "Low", "Close"])
    for b in bars:
        writer.writerow([b.date.isoformat(), f"{b.open:.6f}", f"{b.high:.6f}", f"{b.low:.6f}", f"{b.close:.6f}"])
    atomic_write_text(path, buf.getvalue(), prefix=".csv_")


def _slice_bars_to_years(bars: list[Bar], years: int) -> list[Bar]:
    if not bars or years <= 0:
        return bars
    cutoff = bars[-1].date - dt.timedelta(days=years * 366)
    sliced = [b for b in bars if b.date >= cutoff]
    return sliced if sliced else bars


def _safe_cache_stem(ticker: str) -> str:
    """Convert a ticker symbol to a traversal-proof cache filename stem."""
    raw = str(ticker or "").strip()
    if not raw or raw in (".", "..") or ".." in raw:
        raise ValueError(f"Unsafe ticker symbol for cache path: '{ticker}'")
    stem = raw.replace("^", "IDX_")
    stem = re.sub(r"[^A-Za-z0-9._-]", "_", stem).strip(".")
    if not stem or ".." in stem:
        raise ValueError(f"Unsafe ticker symbol for cache path: '{ticker}'")
    return stem


def _cache_file_path(cache_dir: Path, filename: str) -> Path:
    base = cache_dir.resolve()
    cand = (cache_dir / filename).resolve()
    if not cand.is_relative_to(base):
        raise ValueError(f"Cache path escaped cache_dir: '{filename}'")
    return cand


def fetch_yahoo_bars(ticker: str, years: int = 15) -> list[Bar]:
    """Fetch daily OHLC from Yahoo Finance chart JSON endpoint via hardened core.http."""
    enc_ticker = urllib.parse.quote(str(ticker or "").strip(), safe="")
    if not enc_ticker or str(ticker or "").strip() in (".", ".."):
        raise ValueError(f"Invalid ticker symbol: '{ticker}'")
    end_ts = int(dt.datetime.now(dt.UTC).timestamp())
    start_ts = int((dt.datetime.now(dt.UTC) - dt.timedelta(days=years * 366)).timestamp())
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{enc_ticker}"
        f"?period1={start_ts}&period2={end_ts}&interval=1d&events=div%2Csplits"
    )
    payload = safe_http_get_json(url, timeout=20.0, max_bytes=8 * 1024 * 1024, retries=2)
    result = payload["chart"]["result"][0]
    timestamps = result["timestamp"]
    quote = result["indicators"]["quote"][0]
    adj = result["indicators"].get("adjclose", [{}])[0].get("adjclose")
    bars: list[Bar] = []
    for i, ts in enumerate(timestamps):
        o, h, low, c = quote["open"][i], quote["high"][i], quote["low"][i], quote["close"][i]
        if None in (o, h, low, c):
            continue
        vals = (float(o), float(h), float(low), float(c))
        if not all(math.isfinite(v) and v > 0.0 for v in vals):
            continue
        adj_v = float(adj[i]) if (adj and adj[i] is not None) else None
        scale = (adj_v / vals[3]) if (adj_v is not None and math.isfinite(adj_v) and adj_v > 0.0) else 1.0
        d = dt.datetime.fromtimestamp(ts, tz=dt.UTC).date()
        bars.append(Bar(d, vals[0] * scale, vals[1] * scale, vals[2] * scale, vals[3] * scale))
    return sorted(bars, key=lambda b: b.date)


def _last_completed_nyse_close_utc(now_dt: dt.datetime) -> dt.datetime:
    """Return UTC timestamp of the most recent completed NYSE close (+5m buffer) strictly <= now_dt."""
    now_ny = to_ny_time(now_dt)
    d = now_ny.date()
    for _ in range(10):
        if d.weekday() < 5 and not is_us_market_holiday(d):
            close_mins = us_market_close_minutes(d) + 5
            close_ny = dt.datetime.combine(
                d,
                dt.time(close_mins // 60, close_mins % 60),
                tzinfo=now_ny.tzinfo,
            )
            # Re-resolve exact ET DST offset for historical date d
            close_utc_approx = close_ny.astimezone(dt.UTC)
            close_ny_exact = dt.datetime.combine(
                d,
                dt.time(close_mins // 60, close_mins % 60),
                tzinfo=to_ny_time(close_utc_approx).tzinfo,
            )
            close_utc = close_ny_exact.astimezone(dt.UTC)
            if close_utc <= now_dt:
                return close_utc
        d -= dt.timedelta(days=1)
    return now_dt - dt.timedelta(days=7)


def _is_cache_fresh(path: Path, max_age_hours: float | None, now_utc: dt.datetime | None = None) -> bool:
    if not path.exists():
        return False
    if max_age_hours is None or max_age_hours <= 0:
        return True
    now_dt = now_utc or dt.datetime.now(dt.UTC)
    mtime_utc = dt.datetime.fromtimestamp(path.stat().st_mtime, tz=dt.UTC)
    age_h = (now_dt - mtime_utc).total_seconds() / 3600.0
    if age_h > max_age_hours:
        return False
    # M9 fix: if ANY NYSE session has closed since the cache file was written (whether written
    # pre-market in EU morning OR intraday), invalidate it so the completed daily/weekly close is fetched!
    last_close_utc = _last_completed_nyse_close_utc(now_dt)
    if mtime_utc < last_close_utc:
        return False
    return True


def load_or_fetch_yahoo_bars(
    ticker: str,
    years: int = 15,
    cache_dir: Path | None = None,
    refresh_cache: bool = False,
    max_cache_age_hours: float | None = None,
) -> list[Bar]:
    """
    Load daily OHLC from local CSV cache if fresh, otherwise fetch from Yahoo Finance.
    Smart deduplication: if a longer cached file (e.g. 30y) already exists, slice it in memory
    instead of storing duplicate 12y/15y CSV copies for the same ticker.
    """
    cache_path: Path | None = None
    safe_name = _safe_cache_stem(ticker) if cache_dir is not None else ""

    def _safe_load_cached(p: Path) -> list[Bar]:
        try:
            return load_csv_bars(p)
        except (OSError, ValueError, KeyError) as exc:
            logger.warning("Ignoring corrupt/empty cache file %s: %s", p.name, exc)
            return []

    if cache_dir is not None:
        exact_path = _cache_file_path(cache_dir, f"{safe_name}_{years}y_1d.csv")
        unified_30y = _cache_file_path(cache_dir, f"{safe_name}_30y_1d.csv")
        cache_path = exact_path
        if not refresh_cache:
            if _is_cache_fresh(exact_path, max_cache_age_hours):
                cached = _safe_load_cached(exact_path)
                if cached:
                    return cached
            if years < 30 and _is_cache_fresh(unified_30y, max_cache_age_hours):
                cached = _safe_load_cached(unified_30y)
                if cached:
                    return _slice_bars_to_years(cached, years)
            if cache_dir.exists():
                for cand in sorted(cache_dir.glob(f"{safe_name}_*y_1d.csv")):
                    try:
                        cand_years = int(cand.stem.split("_")[-2].rstrip("y"))
                    except (ValueError, IndexError):
                        continue
                    if cand_years >= years and _is_cache_fresh(cand, max_cache_age_hours):
                        cached = _safe_load_cached(cand)
                        if cached:
                            return _slice_bars_to_years(cached, years)
    fetch_years = max(years, 30) if (cache_dir is not None and (refresh_cache or max_cache_age_hours is not None)) else years
    try:
        bars = fetch_yahoo_bars(ticker, years=fetch_years)
        with _STALE_FALLBACKS_LOCK:
            LAST_STALE_FALLBACKS.pop(ticker.upper(), None)
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        # Graceful fallback to stale cache if Yahoo is momentarily unreachable — log explicitly!
        if cache_dir is not None:
            for fallback in (
                _cache_file_path(cache_dir, f"{safe_name}_{years}y_1d.csv"),
                _cache_file_path(cache_dir, f"{safe_name}_30y_1d.csv"),
            ):
                if fallback.exists():
                    cached = _safe_load_cached(fallback)
                    if cached:
                        age_h = round((dt.datetime.now().timestamp() - fallback.stat().st_mtime) / 3600.0, 1)
                        msg = f"Yahoo fetch failed for {ticker} ({exc}); using stale cache {fallback.name} ({age_h}h old)"
                        with _STALE_FALLBACKS_LOCK:
                            LAST_STALE_FALLBACKS[ticker.upper()] = msg
                        logger.warning("[Cache Warning] %s", msg)
                        return _slice_bars_to_years(cached, years)
        raise
    if cache_dir is not None and bars:
        save_path = _cache_file_path(cache_dir, f"{safe_name}_30y_1d.csv") if fetch_years >= 30 else cache_path
        if save_path is not None:
            save_csv_bars(save_path, bars)
    return _slice_bars_to_years(bars, years) if fetch_years > years else bars
