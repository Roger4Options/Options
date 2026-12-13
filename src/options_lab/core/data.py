"""Shared OHLC Bar model, resampling, CSV persistence, and smart deduplicated Yahoo Finance cache."""

from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import json
import urllib.request
from pathlib import Path
from typing import Literal, Optional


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
    reference_date: Optional[dt.date] = None,
) -> list[Bar]:
    if timeframe == "D" or not daily_bars:
        return list(daily_bars)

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
    cur_key: Optional[tuple[int, int]] = None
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

    # Drop in-progress current week/month bar on mid-week runs so signals don't flicker before candle close
    if drop_incomplete and grouped:
        ref = reference_date or dt.date.today()
        last_d = grouped[-1].date
        if timeframe == "W":
            # Incomplete if last bar is in the current ISO week and it's Mon-Thu (Friday close hasn't happened)
            if last_d.isocalendar()[:2] == ref.isocalendar()[:2] and ref.weekday() < 4:
                grouped.pop()
        elif timeframe == "M":
            # Incomplete if last bar is in the current calendar month and month hasn't ended yet
            next_day = ref + dt.timedelta(days=1)
            if (last_d.year, last_d.month) == (ref.year, ref.month) and next_day.month == ref.month:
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
                l = float(row[cols["low"]])
                c = float(row[cols["close"]])
                if min(o, h, l, c) <= 0:
                    continue
                bars.append(Bar(d, o, h, l, c))
            except (ValueError, KeyError):
                continue
    return sorted(bars, key=lambda b: b.date)


def save_csv_bars(path: Path, bars: list[Bar]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Date", "Open", "High", "Low", "Close"])
        for b in bars:
            writer.writerow([b.date.isoformat(), f"{b.open:.6f}", f"{b.high:.6f}", f"{b.low:.6f}", f"{b.close:.6f}"])


def _slice_bars_to_years(bars: list[Bar], years: int) -> list[Bar]:
    if not bars or years <= 0:
        return bars
    cutoff = bars[-1].date - dt.timedelta(days=years * 366)
    sliced = [b for b in bars if b.date >= cutoff]
    return sliced if sliced else bars


def fetch_yahoo_bars(ticker: str, years: int = 15) -> list[Bar]:
    """Fetch daily OHLC from Yahoo Finance chart JSON endpoint via stdlib urllib."""
    end_ts = int(dt.datetime.now(dt.timezone.utc).timestamp())
    start_ts = int((dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=years * 366)).timestamp())
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
        f"?period1={start_ts}&period2={end_ts}&interval=1d&events=div%2Csplits"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; OptionsLab/2.0)"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    result = payload["chart"]["result"][0]
    timestamps = result["timestamp"]
    quote = result["indicators"]["quote"][0]
    adj = result["indicators"].get("adjclose", [{}])[0].get("adjclose")
    bars: list[Bar] = []
    for i, ts in enumerate(timestamps):
        o, h, l, c = quote["open"][i], quote["high"][i], quote["low"][i], quote["close"][i]
        if None in (o, h, l, c) or c <= 0:
            continue
        scale = (adj[i] / c) if (adj and adj[i] is not None and adj[i] > 0) else 1.0
        d = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).date()
        bars.append(Bar(d, o * scale, h * scale, l * scale, c * scale))
    return sorted(bars, key=lambda b: b.date)


def _is_cache_fresh(path: Path, max_age_hours: Optional[float]) -> bool:
    if not path.exists():
        return False
    if max_age_hours is None or max_age_hours <= 0:
        return True
    age_h = (dt.datetime.now().timestamp() - path.stat().st_mtime) / 3600.0
    return age_h <= max_age_hours


def load_or_fetch_yahoo_bars(
    ticker: str,
    years: int = 15,
    cache_dir: Optional[Path] = None,
    refresh_cache: bool = False,
    max_cache_age_hours: Optional[float] = None,
) -> list[Bar]:
    """
    Load daily OHLC from local CSV cache if fresh, otherwise fetch from Yahoo Finance.
    Smart deduplication: if a longer cached file (e.g. 30y) already exists, slice it in memory
    instead of storing duplicate 12y/15y CSV copies for the same ticker.
    """
    cache_path: Optional[Path] = None
    if cache_dir is not None:
        safe_name = ticker.replace("^", "IDX_").replace("/", "_").replace(":", "_")
        exact_path = cache_dir / f"{safe_name}_{years}y_1d.csv"
        unified_30y = cache_dir / f"{safe_name}_30y_1d.csv"
        cache_path = exact_path
        if not refresh_cache:
            if _is_cache_fresh(exact_path, max_cache_age_hours):
                cached = load_csv_bars(exact_path)
                if cached:
                    return cached
            if years < 30 and _is_cache_fresh(unified_30y, max_cache_age_hours):
                cached = load_csv_bars(unified_30y)
                if cached:
                    return _slice_bars_to_years(cached, years)
            if cache_dir.exists():
                for cand in sorted(cache_dir.glob(f"{safe_name}_*y_1d.csv")):
                    try:
                        cand_years = int(cand.stem.split("_")[-2].rstrip("y"))
                    except (ValueError, IndexError):
                        continue
                    if cand_years >= years and _is_cache_fresh(cand, max_cache_age_hours):
                        cached = load_csv_bars(cand)
                        if cached:
                            return _slice_bars_to_years(cached, years)
    fetch_years = max(years, 30) if (cache_dir is not None and (refresh_cache or max_cache_age_hours is not None)) else years
    try:
        bars = fetch_yahoo_bars(ticker, years=fetch_years)
    except Exception:
        # Graceful fallback to stale cache if Yahoo is momentarily unreachable
        if cache_dir is not None:
            safe_name = ticker.replace("^", "IDX_").replace("/", "_").replace(":", "_")
            for fallback in (cache_dir / f"{safe_name}_{years}y_1d.csv", cache_dir / f"{safe_name}_30y_1d.csv"):
                if fallback.exists():
                    cached = load_csv_bars(fallback)
                    if cached:
                        return _slice_bars_to_years(cached, years)
        raise
    if cache_dir is not None and bars:
        safe_name = ticker.replace("^", "IDX_").replace("/", "_").replace(":", "_")
        save_path = (cache_dir / f"{safe_name}_30y_1d.csv") if fetch_years >= 30 else cache_path
        if save_path is not None:
            save_csv_bars(save_path, bars)
    return _slice_bars_to_years(bars, years) if fetch_years > years else bars
