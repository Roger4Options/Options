#!/usr/bin/env python3
"""
JDB (@JDB_trading) Quantitative Strategy Scanner & Backtesting Engine.

Zero-dependency Python 3.12 implementation formalizing:
  - Component 1: Dominant MA (SMA/EMA 20, 50, 200) breakout with >=70 bull / >=40 bear
                 candle streak, 1-bad-candle tolerance, next-MA target, and trailing MA stop.
  - Component 2: 50%-61.8% retracement short (post-MA-break or Pointed-Roof blow-off top),
                 strict stop at 61.8% + 0.20*(100%-61.8%) = 69.44% (~70%), target = MA200.
  - Component 3: Bollinger Bands (20, 2.0) trend pullbacks & flattening-band rejection setups.
  - Component 4: Deep-extreme RSI(14) causal pivot divergences (confluence / Double Intersection).
  - Risk Engine: Fixed-risk sizing, >=1:5 R/R gate, and "Cake (2/3 linear) vs. Cherry (1/3 laddered
                 3-strike OTM options)" staged hand-off simulator.

Usage:
  python src/jdb_backtest.py --demo
  python src/jdb_backtest.py --csv data/NVDA_daily.csv --timeframe W
  python src/jdb_backtest.py --ticker SOXX --timeframe W --years 15
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import datetime as dt
import json
import math
import statistics
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Literal, Optional


# ---------------------------------------------------------------------------
# Data Structures
# ---------------------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class Bar:
    date: dt.date
    open: float
    high: float
    low: float
    close: float


@dataclasses.dataclass
class StrategyConfig:
    # Account & Risk Management
    initial_capital: float = 100_000.0
    risk_per_trade: float = 0.01          # 1.0% of equity per trade (1R)
    min_rr: float = 5.0                   # JDB minimum 1:5 R/R filter
    min_stop_dist_pct: float = 0.02       # Reject <2% stops on higher timeframes (prevents gap-sizing blowups)
    max_position_notional_pct: float = 0.50  # Cap linear Cake notional at 50% of equity per trade
    use_cake_cherry: bool = True          # 2/3 linear + 1/3 3-strike OTM option ladder
    cake_risk_share: float = 2.0 / 3.0
    cherry_risk_share: float = 1.0 / 3.0
    slippage_bps: float = 10.0            # 10 bps linear slippage per side
    option_spread_pct: float = 0.05       # 5% half-spread haircut on OTM option fills
    risk_free_rate: float = 0.04
    option_maturity_years: float = 1.0    # 12-month options for weekly/monthly higher-timeframe targets
    low_iv_discount: float = 0.85         # IV discount at retracements / flat-BB tops

    # Component 1: Dominant MA
    min_bull_candles: int = 70            # JDB: >=70 candles above dominant MA
    min_bear_candles: int = 40            # JDB: >=40 candles below dominant MA
    max_bad_candles: int = 1              # JDB "1 Bad Candle Rule"
    max_bad_breach_pct: float = 0.03      # Max 3% minor breach for tolerated bad candle
    stop_buffer_pct: float = 0.005        # 0.5% logical buffer beyond candle/MA/band
    trail_activation_r: float = 1.0       # Activate trailing MA stop after +1R

    # Component 2: 50%-61.8% Retracement Short
    enable_comp1: bool = True
    enable_comp2: bool = True
    enable_comp3: bool = True
    enable_comp4_confluence: bool = True
    blowoff_rise_bars: int = 26           # ~6 months on weekly bars
    blowoff_min_gain: float = 0.80        # >= +80% parabolic surge
    blowoff_min_drop: float = 0.20        # >= 20% sharp drop within <= rise_bars
    retracement_entry_fib: float = 0.50   # Exact 50% retracement
    retracement_stop_fib: float = 0.618 + 0.20 * (1.0 - 0.618)  # 0.6944 (~70%)
    max_arm_bars: int = 40

    # Component 3 & 4: Bollinger + RSI Divergence
    bb_period: int = 20
    bb_std: float = 2.0
    flat_slope_lookback: int = 4
    flat_slope_max: float = 0.006         # <=0.6% per bar = flattening band
    rsi_period: int = 14
    pivot_left: int = 3
    pivot_right: int = 2
    div_max_span: int = 30
    div_min_rsi_delta: float = 3.0
    rsi_extreme_high: float = 70.0
    rsi_extreme_low: float = 30.0
    require_div_for_speculative_top: bool = True


@dataclasses.dataclass
class OptionLeg:
    strike: float
    option_type: Literal["call", "put"]
    contracts: float                      # Continuous unit-equivalent exposure
    entry_price: float
    entry_bar: int
    expiry_bar: int
    iv_entry: float
    closed: bool = False
    exit_price: float = 0.0
    exit_bar: Optional[int] = None
    exit_reason: str = ""

    @property
    def cost(self) -> float:
        return self.contracts * self.entry_price

    @property
    def pnl(self) -> float:
        if not self.closed:
            return 0.0
        return self.contracts * (self.exit_price - self.entry_price)


@dataclasses.dataclass
class Signal:
    bar_idx: int
    date: dt.date
    component: str                        # "C1_MA_BREAK_SHORT", "C2_FIB50_SHORT", "C3_BB_BULL_LONG", "C3_C4_TOP_SHORT"
    direction: Literal["long", "short"]
    entry_price: float
    stop_price: float
    target_price: float
    dominant_ma_name: str
    rr_ratio: float
    confluence_tags: list[str] = dataclasses.field(default_factory=list)
    low_iv_regime: bool = False
    notes: str = ""
    ticker: str = ""


@dataclasses.dataclass
class Component2State:
    armed: bool = False
    arm_bar: int = -1
    peak_high: float = 0.0
    trough_low: float = float("inf")
    trough_bar: int = -1
    reason: str = ""
    dominant_ma: str = "EMA20"


@dataclasses.dataclass
class Trade:
    signal: Signal
    entry_bar: int
    entry_date: dt.date
    risk_budget: float
    cake_units: float
    cake_entry_price: float
    current_stop: float
    cake_closed: bool = False
    cake_exit_price: float = 0.0
    cake_exit_bar: Optional[int] = None
    cake_exit_reason: str = ""
    option_legs: list[OptionLeg] = dataclasses.field(default_factory=list)
    closed: bool = False
    exit_bar: Optional[int] = None
    exit_date: Optional[dt.date] = None
    total_pnl: float = 0.0
    r_multiple: float = 0.0


# ---------------------------------------------------------------------------
# Math & Option Pricing (Black-Scholes via stdlib math.erf)
# ---------------------------------------------------------------------------

def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def black_scholes_price(
    spot: float,
    strike: float,
    time_years: float,
    rate: float,
    vol: float,
    option_type: Literal["call", "put"],
) -> float:
    """European Black-Scholes price per 1 underlying unit."""
    intrinsic = max(0.0, spot - strike) if option_type == "call" else max(0.0, strike - spot)
    if time_years <= 1e-6 or vol <= 1e-6 or spot <= 0.0 or strike <= 0.0:
        return intrinsic
    sqrt_t = math.sqrt(time_years)
    d1 = (math.log(spot / strike) + (rate + 0.5 * vol * vol) * time_years) / (vol * sqrt_t)
    d2 = d1 - vol * sqrt_t
    if option_type == "call":
        price = spot * _norm_cdf(d1) - strike * math.exp(-rate * time_years) * _norm_cdf(d2)
    else:
        price = strike * math.exp(-rate * time_years) * _norm_cdf(-d2) - spot * _norm_cdf(-d1)
    return max(intrinsic, price)


# ---------------------------------------------------------------------------
# Indicators (Strictly Causal)
# ---------------------------------------------------------------------------

def compute_sma(values: list[float], period: int) -> list[Optional[float]]:
    out: list[Optional[float]] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return out
    running = sum(values[:period])
    out[period - 1] = running / period
    for i in range(period, len(values)):
        running += values[i] - values[i - period]
        out[i] = running / period
    return out


def compute_ema(values: list[float], period: int) -> list[Optional[float]]:
    out: list[Optional[float]] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return out
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    alpha = 2.0 / (period + 1.0)
    prev = seed
    for i in range(period, len(values)):
        prev = alpha * values[i] + (1.0 - alpha) * prev
        out[i] = prev
    return out


def compute_bollinger(
    values: list[float], period: int = 20, num_std: float = 2.0
) -> tuple[list[Optional[float]], list[Optional[float]], list[Optional[float]]]:
    mid = compute_sma(values, period)
    upper: list[Optional[float]] = [None] * len(values)
    lower: list[Optional[float]] = [None] * len(values)
    for i in range(period - 1, len(values)):
        window = values[i - period + 1 : i + 1]
        m = mid[i]
        assert m is not None
        variance = sum((x - m) ** 2 for x in window) / period
        sd = math.sqrt(variance)
        upper[i] = m + num_std * sd
        lower[i] = m - num_std * sd
    return upper, mid, lower


def compute_rsi(values: list[float], period: int = 14) -> list[Optional[float]]:
    n = len(values)
    out: list[Optional[float]] = [None] * n
    if n <= period:
        return out
    gains = [max(0.0, values[i] - values[i - 1]) for i in range(1, period + 1)]
    losses = [max(0.0, values[i - 1] - values[i]) for i in range(1, period + 1)]
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    out[period] = 100.0 if avg_loss == 0.0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    for i in range(period + 1, n):
        delta = values[i] - values[i - 1]
        gain = max(0.0, delta)
        loss = max(0.0, -delta)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        out[i] = 100.0 if avg_loss == 0.0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    return out


def compute_realized_vol(values: list[float], bars_per_year: float, window: int = 20) -> list[float]:
    n = len(values)
    vols = [0.30] * n
    log_rets: list[Optional[float]] = [None] * n
    for i in range(1, n):
        if values[i] > 0 and values[i - 1] > 0:
            log_rets[i] = math.log(values[i] / values[i - 1])
    for i in range(window, n):
        sample = [r for r in log_rets[i - window + 1 : i + 1] if r is not None]
        if len(sample) >= 5:
            sd = statistics.stdev(sample)
            vols[i] = max(0.12, min(1.50, sd * math.sqrt(bars_per_year)))
    return vols


# ---------------------------------------------------------------------------
# Higher-Timeframe Resampling & Data Loading
# ---------------------------------------------------------------------------

def resample_bars(daily_bars: list[Bar], timeframe: Literal["D", "W", "M", "Q"]) -> list[Bar]:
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
        required = ("date", "open", "high", "low", "close")
        for req in required:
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


def load_or_fetch_yahoo_bars(
    ticker: str,
    years: int = 15,
    cache_dir: Optional[Path] = None,
    refresh_cache: bool = False,
) -> list[Bar]:
    """Load daily OHLC from local CSV cache if available, otherwise fetch from Yahoo Finance."""
    cache_path: Optional[Path] = None
    if cache_dir is not None:
        safe_name = ticker.replace("^", "IDX_").replace("/", "_").replace(":", "_")
        cache_path = cache_dir / f"{safe_name}_{years}y_1d.csv"
        if not refresh_cache and cache_path.exists():
            cached = load_csv_bars(cache_path)
            if cached:
                return cached
    bars = fetch_yahoo_bars(ticker, years=years)
    if cache_path is not None and bars:
        save_csv_bars(cache_path, bars)
    return bars


def fetch_yahoo_bars(ticker: str, years: int = 15) -> list[Bar]:
    """Fetch daily OHLC from Yahoo Finance chart JSON endpoint via stdlib urllib."""
    end_ts = int(dt.datetime.now(dt.timezone.utc).timestamp())
    start_ts = int((dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=years * 366)).timestamp())
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
        f"?period1={start_ts}&period2={end_ts}&interval=1d&events=div%2Csplits"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; JDBBacktest/1.0)"})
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


# ---------------------------------------------------------------------------
# JDB Strategy Engine
# ---------------------------------------------------------------------------

def measure_ma_streak(
    closes: list[float],
    ma_series: list[Optional[float]],
    end_idx: int,
    side: Literal["above", "below"],
    max_bad_candles: int = 1,
    max_bad_breach_pct: float = 0.03,
) -> tuple[int, int]:
    """
    Count contiguous bars ending at `end_idx` where close stays on `side` of `ma_series`,
    tolerating up to `max_bad_candles` minor isolated breaches (JDB's "1 Bad Candle Rule").

    Returns: (streak_length, near_touch_count)
    """
    if end_idx < 0 or ma_series[end_idx] is None:
        return 0, 0
    streak = 0
    bad_used = 0
    touches = 0
    i = end_idx
    while i >= 0:
        m = ma_series[i]
        if m is None or m <= 0:
            break
        c = closes[i]
        on_side = (c > m) if side == "above" else (c < m)
        if on_side:
            streak += 1
            if abs(c - m) / m <= 0.025:
                touches += 1
            i -= 1
            continue
        # Breach bar: check if eligible as tolerated "1 bad candle"
        breach_pct = abs(c - m) / m
        prev_on_side = False
        if i - 1 >= 0 and ma_series[i - 1] is not None:
            pm = ma_series[i - 1]
            assert pm is not None
            prev_on_side = (closes[i - 1] > pm) if side == "above" else (closes[i - 1] < pm)
        # Must be strictly inside the streak (not the final bar at end_idx) and isolated
        if (
            i < end_idx
            and bad_used < max_bad_candles
            and breach_pct <= max_bad_breach_pct
            and prev_on_side
        ):
            bad_used += 1
            streak += 1
            i -= 1
            continue
        break
    return streak, touches


def detect_dominant_ma(
    closes: list[float],
    mas: dict[str, list[Optional[float]]],
    end_idx: int,
    side: Literal["above", "below"],
    cfg: StrategyConfig,
) -> Optional[tuple[str, int, int]]:
    """
    Identify the dominant MA (strictly from MA20 / MA50 SMA & EMA) at `end_idx`.
    Prefers shorter MA (20 over 50) per JDB's Golden MA Rule (wider gap to MA200).
    """
    min_req = cfg.min_bull_candles if side == "above" else cfg.min_bear_candles
    for period_prefix in ("20", "50"):
        best: Optional[tuple[str, int, int]] = None
        for name in (f"EMA{period_prefix}", f"SMA{period_prefix}"):
            streak, touches = measure_ma_streak(
                closes, mas[name], end_idx, side, cfg.max_bad_candles, cfg.max_bad_breach_pct
            )
            if streak >= min_req:
                if best is None or (streak, touches) > (best[1], best[2]):
                    best = (name, streak, touches)
        if best is not None:
            return best
    return None


class JDBBacktester:
    def __init__(
        self,
        bars: list[Bar],
        timeframe: Literal["D", "W", "M", "Q"] = "W",
        cfg: Optional[StrategyConfig] = None,
        ticker: str = "",
    ):
        self.bars = bars
        self.timeframe = timeframe
        self.cfg = cfg or StrategyConfig()
        self.ticker = ticker
        self.bars_per_year = bars_per_year_for_timeframe(timeframe)
        self.closes = [b.close for b in bars]
        self.highs = [b.high for b in bars]
        self.lows = [b.low for b in bars]

        # Precompute strictly causal indicators
        self.mas: dict[str, list[Optional[float]]] = {
            "SMA20": compute_sma(self.closes, 20),
            "EMA20": compute_ema(self.closes, 20),
            "SMA50": compute_sma(self.closes, 50),
            "EMA50": compute_ema(self.closes, 50),
            "SMA200": compute_sma(self.closes, 200),
            "EMA200": compute_ema(self.closes, 200),
        }
        self.bb_upper, self.bb_mid, self.bb_lower = compute_bollinger(
            self.closes, self.cfg.bb_period, self.cfg.bb_std
        )
        self.rsi = compute_rsi(self.closes, self.cfg.rsi_period)
        self.rvol = compute_realized_vol(self.closes, self.bars_per_year)

        # Causal pivot storage for Component 4 RSI divergence
        self._pivot_highs: list[int] = []
        self._pivot_lows: list[int] = []

    def _update_pivots(self, t: int) -> None:
        p = t - self.cfg.pivot_right
        if p < self.cfg.pivot_left or p + self.cfg.pivot_right > t:
            return
        window_h = self.highs[p - self.cfg.pivot_left : p + self.cfg.pivot_right + 1]
        window_l = self.lows[p - self.cfg.pivot_left : p + self.cfg.pivot_right + 1]
        if self.highs[p] == max(window_h) and self.rsi[p] is not None:
            self._pivot_highs.append(p)
        if self.lows[p] == min(window_l) and self.rsi[p] is not None:
            self._pivot_lows.append(p)

    def _has_negative_rsi_divergence(self, t: int) -> bool:
        if len(self._pivot_highs) < 2:
            return False
        p2 = self._pivot_highs[-1]
        if t - p2 > 6:
            return False
        for p1 in reversed(self._pivot_highs[:-1]):
            if p2 - p1 > self.cfg.div_max_span:
                break
            r1, r2 = self.rsi[p1], self.rsi[p2]
            if r1 is None or r2 is None:
                continue
            if (
                self.highs[p2] > self.highs[p1]
                and r1 >= self.cfg.rsi_extreme_high
                and (r1 - r2) >= self.cfg.div_min_rsi_delta
            ):
                return True
        return False

    def _has_positive_rsi_divergence(self, t: int) -> bool:
        if len(self._pivot_lows) < 2:
            return False
        p2 = self._pivot_lows[-1]
        if t - p2 > 6:
            return False
        for p1 in reversed(self._pivot_lows[:-1]):
            if p2 - p1 > self.cfg.div_max_span:
                break
            r1, r2 = self.rsi[p1], self.rsi[p2]
            if r1 is None or r2 is None:
                continue
            if (
                self.lows[p2] < self.lows[p1]
                and r1 <= self.cfg.rsi_extreme_low
                and (r2 - r1) >= self.cfg.div_min_rsi_delta
            ):
                return True
        return False

    def _detect_pointed_roof_blowoff(self, t: int) -> Optional[tuple[int, float]]:
        """
        Detect JDB's Pointed-Roof / House Pattern blow-off top strictly causally at bar t:
        - Parabolic rise >= blowoff_min_gain within <= blowoff_rise_bars into peak H
        - Breakdown >= blowoff_min_drop from H in fall_bars <= rise_bars
        Returns (peak_idx, peak_high) if triggered at bar t.
        """
        lookback = min(t, self.cfg.blowoff_rise_bars * 2)
        if lookback < 6:
            return None
        start = t - lookback
        peak_idx = max(range(start, t), key=lambda i: self.highs[i])
        peak_high = self.highs[peak_idx]
        fall_bars = t - peak_idx
        if fall_bars < 2 or fall_bars > self.cfg.blowoff_rise_bars:
            return None
        rise_start = max(0, peak_idx - self.cfg.blowoff_rise_bars)
        trough_before = min(self.lows[rise_start : peak_idx + 1])
        if trough_before <= 0:
            return None
        gain = (peak_high / trough_before) - 1.0
        drop = 1.0 - (self.lows[t] / peak_high)
        if gain >= self.cfg.blowoff_min_gain and drop >= self.cfg.blowoff_min_drop:
            # Verify symmetric speed: breakdown bars <= rise bars from trough_before
            trough_idx = min(range(rise_start, peak_idx + 1), key=lambda i: self.lows[i])
            rise_bars = max(1, peak_idx - trough_idx)
            if fall_bars <= max(rise_bars, 4):
                return peak_idx, peak_high
        return None

    def _build_option_ladder(
        self,
        entry_bar: int,
        entry_price: float,
        target_price: float,
        direction: Literal["long", "short"],
        cherry_budget: float,
        low_iv_regime: bool,
    ) -> list[OptionLeg]:
        """Build JDB's 3-strike OTM option ladder (50%, 75%, 100% of Entry->Target distance)."""
        dist = abs(target_price - entry_price)
        if dist <= 0 or cherry_budget <= 0:
            return []
        sign = 1.0 if direction == "long" else -1.0
        opt_type: Literal["call", "put"] = "call" if direction == "long" else "put"
        strikes = [
            entry_price + sign * 0.50 * dist,
            entry_price + sign * 0.75 * dist,
            entry_price + sign * 1.00 * dist,
        ]
        # Avoid non-positive put strikes on extreme targets
        strikes = [max(entry_price * 0.10, k) for k in strikes]

        iv = self.rvol[entry_bar] * (self.cfg.low_iv_discount if low_iv_regime else 1.0)
        t_years = self.cfg.option_maturity_years
        expiry_bar = entry_bar + max(4, int(round(t_years * self.bars_per_year)))

        # Equal risk budget split across the 3 ladder strikes (each 1/3 of Cherry budget)
        per_leg_budget = cherry_budget / len(strikes)
        legs: list[OptionLeg] = []
        for k in strikes:
            theo = black_scholes_price(entry_price, k, t_years, self.cfg.risk_free_rate, iv, opt_type)
            ask_price = max(theo * (1.0 + self.cfg.option_spread_pct), entry_price * 0.002)
            contracts = per_leg_budget / ask_price
            legs.append(
                OptionLeg(
                    strike=k,
                    option_type=opt_type,
                    contracts=contracts,
                    entry_price=ask_price,
                    entry_bar=entry_bar,
                    expiry_bar=expiry_bar,
                    iv_entry=iv,
                )
            )
        return legs

    def _effective_rr_with_cake_cherry(
        self,
        entry_price: float,
        stop_price: float,
        target_price: float,
        direction: Literal["long", "short"],
        bar_idx: int,
        low_iv_regime: bool,
    ) -> float:
        """
        Compute expected R/R using JDB's intrinsic-value mental math:
        - If linear-only: |Target - Entry| / |Entry - Stop|
        - If Cake+Cherry: (Cake profit at K1 + K1 intrinsic at K2 + K2 intrinsic at K3) / RiskBudget
        """
        stop_dist = abs(entry_price - stop_price)
        if stop_dist <= 0 or entry_price <= 0:
            return 0.0
        if (stop_dist / entry_price) < self.cfg.min_stop_dist_pct:
            return 0.0
        linear_rr = abs(target_price - entry_price) / stop_dist
        if not self.cfg.use_cake_cherry:
            return linear_rr

        unit_risk = 1000.0
        cake_risk = unit_risk * self.cfg.cake_risk_share
        cherry_risk = unit_risk * self.cfg.cherry_risk_share
        cake_units = cake_risk / stop_dist
        legs = self._build_option_ladder(bar_idx, entry_price, target_price, direction, cherry_risk, low_iv_regime)
        if len(legs) != 3:
            return linear_rr

        k1, k2, k3 = legs[0].strike, legs[1].strike, legs[2].strike
        cake_profit_at_k1 = cake_units * abs(k1 - entry_price)
        leg0_profit_at_k2 = legs[0].contracts * max(0.0, abs(k2 - k1)) - legs[0].cost
        leg1_profit_at_k3 = legs[1].contracts * max(0.0, abs(k3 - k2)) - legs[1].cost
        # Deepest OTM runner (leg 2 at K3) is assumed 0 intrinsic right at K3 (bonus beyond K3)
        leg2_cost = legs[2].cost
        total_profit = cake_profit_at_k1 + leg0_profit_at_k2 + leg1_profit_at_k3 - leg2_cost
        return max(linear_rr, total_profit / unit_risk)

    def _open_trade(self, sig: Signal, equity: float) -> Trade:
        risk_budget = equity * self.cfg.risk_per_trade
        stop_dist = abs(sig.entry_price - sig.stop_price)
        slip = self.cfg.slippage_bps / 10_000.0
        fill_price = sig.entry_price * (1.0 + slip) if sig.direction == "long" else sig.entry_price * (1.0 - slip)

        if self.cfg.use_cake_cherry:
            cake_budget = risk_budget * self.cfg.cake_risk_share
            cherry_budget = risk_budget * self.cfg.cherry_risk_share
            raw_units = cake_budget / stop_dist
            legs = self._build_option_ladder(
                sig.bar_idx, fill_price, sig.target_price, sig.direction, cherry_budget, sig.low_iv_regime
            )
        else:
            raw_units = risk_budget / stop_dist
            legs = []

        max_units = (equity * self.cfg.max_position_notional_pct) / fill_price if fill_price > 0 else raw_units
        cake_units = min(raw_units, max_units)

        return Trade(
            signal=sig,
            entry_bar=sig.bar_idx,
            entry_date=sig.date,
            risk_budget=risk_budget,
            cake_units=cake_units,
            cake_entry_price=fill_price,
            current_stop=sig.stop_price,
            option_legs=legs,
        )

    def _mark_option(self, leg: OptionLeg, spot: float, bar_idx: int) -> float:
        rem_bars = max(0, leg.expiry_bar - bar_idx)
        t_rem = rem_bars / self.bars_per_year
        theo = black_scholes_price(spot, leg.strike, t_rem, self.cfg.risk_free_rate, leg.iv_entry, leg.option_type)
        # Apply exit spread haircut
        return max(0.0, theo * (1.0 - self.cfg.option_spread_pct))

    def _update_open_trade(self, trade: Trade, t: int) -> float:
        """Advance an open trade by 1 bar; returns realized PnL if trade fully closes."""
        bar = self.bars[t]
        sig = trade.signal
        slip = self.cfg.slippage_bps / 10_000.0
        is_long = sig.direction == "long"

        # 1. Manage Linear "Cake" leg
        if not trade.cake_closed:
            hit_stop = (bar.low <= trade.current_stop) if is_long else (bar.high >= trade.current_stop)
            cake_target = trade.option_legs[0].strike if trade.option_legs else sig.target_price
            hit_target = (bar.high >= cake_target) if is_long else (bar.low <= cake_target)

            # Conservative tie-break: stop wins if both touched in same bar
            if hit_stop:
                raw_exit = min(bar.open, trade.current_stop) if is_long else max(bar.open, trade.current_stop)
                trade.cake_exit_price = raw_exit * (1.0 - slip) if is_long else raw_exit * (1.0 + slip)
                trade.cake_closed = True
                trade.cake_exit_bar = t
                trade.cake_exit_reason = "stop_loss"
            elif hit_target:
                trade.cake_exit_price = cake_target * (1.0 - slip) if is_long else cake_target * (1.0 + slip)
                trade.cake_closed = True
                trade.cake_exit_bar = t
                trade.cake_exit_reason = "handoff_K1" if trade.option_legs else "target_reached"
            else:
                # Trail stop behind dominant MA once >= trail_activation_r unrealized profit
                stop_dist = abs(sig.entry_price - sig.stop_price)
                unrealized_r = (
                    (bar.close - trade.cake_entry_price) / stop_dist
                    if is_long
                    else (trade.cake_entry_price - bar.close) / stop_dist
                )
                ma_val = self.mas.get(sig.dominant_ma_name, [None] * len(self.bars))[t]
                if unrealized_r >= self.cfg.trail_activation_r and ma_val is not None:
                    if is_long:
                        new_sl = ma_val * (1.0 - self.cfg.stop_buffer_pct)
                        if new_sl > trade.current_stop and new_sl < bar.close:
                            trade.current_stop = new_sl
                    else:
                        new_sl = ma_val * (1.0 + self.cfg.stop_buffer_pct)
                        if new_sl < trade.current_stop and new_sl > bar.close:
                            trade.current_stop = new_sl

        # 2. Manage Laddered OTM "Cherry" Options (exact JDB hand-off rules)
        if trade.option_legs:
            k1, k2, k3 = trade.option_legs[0], trade.option_legs[1], trade.option_legs[2]

            # Hand-off 1 -> 2: when price reaches K2, sell K1 option
            if not k1.closed:
                reached_k2 = (bar.high >= k2.strike) if is_long else (bar.low <= k2.strike)
                if reached_k2:
                    k1.exit_price = self._mark_option(k1, k2.strike, t)
                    k1.closed = True
                    k1.exit_bar = t
                    k1.exit_reason = "handoff_at_K2"
                elif t >= k1.expiry_bar:
                    k1.exit_price = self._mark_option(k1, bar.close, t)
                    k1.closed = True
                    k1.exit_bar = t
                    k1.exit_reason = "expiry"

            # Hand-off 2 -> 3: when price reaches K3, sell K2 option
            if not k2.closed:
                reached_k3 = (bar.high >= k3.strike) if is_long else (bar.low <= k3.strike)
                if reached_k3:
                    k2.exit_price = self._mark_option(k2, k3.strike, t)
                    k2.closed = True
                    k2.exit_bar = t
                    k2.exit_reason = "handoff_at_K3"
                elif t >= k2.expiry_bar:
                    k2.exit_price = self._mark_option(k2, bar.close, t)
                    k2.closed = True
                    k2.exit_bar = t
                    k2.exit_reason = "expiry"

            # Deepest OTM runner K3: stays open until expiry (uncapped tail runner)
            if not k3.closed and t >= k3.expiry_bar:
                k3.exit_price = self._mark_option(k3, bar.close, t)
                k3.closed = True
                k3.exit_bar = t
                k3.exit_reason = "expiry_runner"

        # 3. Check if entire trade (Cake + all Cherry legs) is closed
        all_opts_closed = all(leg.closed for leg in trade.option_legs)
        if trade.cake_closed and all_opts_closed:
            cake_pnl = (
                trade.cake_units * (trade.cake_exit_price - trade.cake_entry_price)
                if is_long
                else trade.cake_units * (trade.cake_entry_price - trade.cake_exit_price)
            )
            opt_pnl = sum(leg.pnl for leg in trade.option_legs)
            trade.total_pnl = cake_pnl + opt_pnl
            trade.r_multiple = trade.total_pnl / trade.risk_budget if trade.risk_budget > 0 else 0.0
            trade.closed = True
            trade.exit_bar = t
            trade.exit_date = bar.date
            return trade.total_pnl
        return 0.0

    def force_close_trade(self, trade: Trade, last_t: int) -> float:
        """Mark-to-market close all remaining Cake and Cherry legs at `last_t`."""
        last_bar = self.bars[last_t]
        is_long = trade.signal.direction == "long"
        if not trade.cake_closed:
            trade.cake_exit_price = last_bar.close
            trade.cake_closed = True
            trade.cake_exit_bar = last_t
            trade.cake_exit_reason = "end_of_data"
        for leg in trade.option_legs:
            if not leg.closed:
                leg.exit_price = self._mark_option(leg, last_bar.close, last_t)
                leg.closed = True
                leg.exit_bar = last_t
                leg.exit_reason = "end_of_data"
        cake_pnl = (
            trade.cake_units * (trade.cake_exit_price - trade.cake_entry_price)
            if is_long
            else trade.cake_units * (trade.cake_entry_price - trade.cake_exit_price)
        )
        trade.total_pnl = cake_pnl + sum(leg.pnl for leg in trade.option_legs)
        trade.r_multiple = trade.total_pnl / trade.risk_budget if trade.risk_budget > 0 else 0.0
        trade.closed = True
        trade.exit_bar = last_t
        trade.exit_date = last_bar.date
        return trade.total_pnl

    def evaluate_bar_signals(self, t: int, c2: Component2State) -> list[Signal]:
        """Strictly causal signal evaluation for bar `t`, updating `c2` state in-place."""
        bar = self.bars[t]
        self._update_pivots(t)
        ma200 = self.mas["SMA200"][t]
        if ma200 is None or t < 205:
            return []

        neg_div = self._has_negative_rsi_divergence(t) if self.cfg.enable_comp4_confluence else False
        pos_div = self._has_positive_rsi_divergence(t) if self.cfg.enable_comp4_confluence else False
        new_signals: list[Signal] = []

        # Component 1: Dominant MA Breakout
        if self.cfg.enable_comp1:
            bull_dom = detect_dominant_ma(self.closes, self.mas, t - 1, "above", self.cfg)
            if bull_dom is not None:
                ma_name, streak, _ = bull_dom
                ma_val = self.mas[ma_name][t]
                if ma_val is not None and bar.close < ma_val:
                    c2.armed = True
                    c2.arm_bar = t
                    recent_start = max(0, t - 26)
                    c2.peak_high = max(self.highs[recent_start : t + 1])
                    c2.trough_low = bar.low
                    c2.trough_bar = t
                    c2.reason = f"post_{ma_name}_break"
                    c2.dominant_ma = ma_name

                    entry = bar.close
                    stop = max(bar.high, ma_val) * (1.0 + self.cfg.stop_buffer_pct)
                    target = ma200
                    if target < entry and stop > entry:
                        rr = self._effective_rr_with_cake_cherry(entry, stop, target, "short", t, low_iv_regime=False)
                        if rr >= self.cfg.min_rr:
                            tags = [f"streak={streak}"]
                            if neg_div:
                                tags.append("C4_neg_RSI_div")
                            new_signals.append(
                                Signal(
                                    t, bar.date, "C1_MA_BREAK_SHORT", "short", entry, stop, target,
                                    ma_name, rr, tags, low_iv_regime=False,
                                    notes=f"Broke dominant {ma_name} after {streak} bars",
                                    ticker=self.ticker,
                                )
                            )

            bear_dom = detect_dominant_ma(self.closes, self.mas, t - 1, "below", self.cfg)
            if bear_dom is not None:
                ma_name, streak, _ = bear_dom
                ma_val = self.mas[ma_name][t]
                if ma_val is not None and bar.close > ma_val:
                    entry = bar.close
                    stop = min(bar.low, ma_val) * (1.0 - self.cfg.stop_buffer_pct)
                    target = ma200
                    if target > entry and stop < entry:
                        rr = self._effective_rr_with_cake_cherry(entry, stop, target, "long", t, low_iv_regime=False)
                        if rr >= self.cfg.min_rr:
                            tags = [f"streak={streak}"]
                            if pos_div:
                                tags.append("C4_pos_RSI_div")
                            new_signals.append(
                                Signal(
                                    t, bar.date, "C1_MA_BREAK_LONG", "long", entry, stop, target,
                                    ma_name, rr, tags, low_iv_regime=False,
                                    notes=f"Broke above dominant {ma_name} after {streak} bear bars",
                                    ticker=self.ticker,
                                )
                            )

        # Component 2: 50%-61.8% Retracement Short
        if self.cfg.enable_comp2:
            blowoff = self._detect_pointed_roof_blowoff(t)
            if blowoff is not None:
                _, pk_high = blowoff
                if not c2.armed or pk_high > c2.peak_high:
                    c2.armed = True
                    c2.arm_bar = t
                    c2.peak_high = pk_high
                    c2.trough_low = bar.low
                    c2.trough_bar = t
                    c2.reason = "pointed_roof_blowoff"
                    c2.dominant_ma = "EMA20"

            if c2.armed:
                if bar.low < c2.trough_low:
                    c2.trough_low = bar.low
                    c2.trough_bar = t
                elif t > c2.trough_bar and (c2.peak_high > c2.trough_low):
                    fib_range = c2.peak_high - c2.trough_low
                    entry_50 = c2.trough_low + self.cfg.retracement_entry_fib * fib_range
                    stop_70 = c2.trough_low + self.cfg.retracement_stop_fib * fib_range
                    target_200 = ma200

                    if bar.low <= target_200 or (t - c2.arm_bar) > self.cfg.max_arm_bars:
                        c2.armed = False
                    elif bar.open >= stop_70 or bar.open > (c2.trough_low + 0.618 * fib_range):
                        # Open already gapped past 61.8%/70% invalidation zone -> disarm cleanly
                        c2.armed = False
                    elif bar.high >= entry_50 and target_200 < entry_50:
                        fill_e = max(entry_50, bar.open)
                        # Ensure remaining distance to stop meets min_stop_dist_pct and bar didn't blow past stop
                        if fill_e < stop_70 and bar.high < stop_70 and (stop_70 - fill_e) / fill_e >= self.cfg.min_stop_dist_pct:
                            rr = self._effective_rr_with_cake_cherry(
                                fill_e, stop_70, target_200, "short", t, low_iv_regime=True
                            )
                            if rr >= self.cfg.min_rr:
                                tags = [c2.reason, "low_IV_retracement"]
                                if neg_div:
                                    tags.append("C4_neg_RSI_div")
                                new_signals.append(
                                    Signal(
                                        t, bar.date, "C2_FIB50_SHORT", "short", fill_e, stop_70, target_200,
                                        c2.dominant_ma, rr, tags, low_iv_regime=True,
                                        notes=f"50% Fib short ({c2.reason}), SL@69.44%, target MA200",
                                        ticker=self.ticker,
                                    )
                                )
                        c2.armed = False

        # Component 3 (+ Component 4 Confluence): Bollinger Bands
        if self.cfg.enable_comp3 and t >= self.cfg.flat_slope_lookback + self.cfg.bb_period:
            bb_u, bb_m, bb_l = self.bb_upper[t], self.bb_mid[t], self.bb_lower[t]
            bb_u_prev = self.bb_upper[t - self.cfg.flat_slope_lookback]
            bb_m_prev = self.bb_mid[t - self.cfg.flat_slope_lookback]
            if None not in (bb_u, bb_m, bb_l, bb_u_prev, bb_m_prev):
                assert bb_u is not None and bb_m is not None and bb_l is not None
                assert bb_u_prev is not None and bb_m_prev is not None
                slope_u = (bb_u - bb_u_prev) / (self.cfg.flat_slope_lookback * bb_u_prev)
                mid_rising = bb_m > bb_m_prev

                if bar.close > ma200 and mid_rising and bar.low <= bb_l and bar.close > bb_l:
                    entry = bar.close
                    stop = min(bar.low, bb_l) * (1.0 - self.cfg.stop_buffer_pct)
                    target = entry + 2.5 * (bb_u - bb_l)
                    if stop < entry:
                        rr = self._effective_rr_with_cake_cherry(entry, stop, target, "long", t, low_iv_regime=False)
                        if rr >= self.cfg.min_rr:
                            tags = ["C3_lower_BB_bull_pullback"]
                            if pos_div:
                                tags.append("C4_pos_RSI_div")
                            new_signals.append(
                                Signal(
                                    t, bar.date, "C3_BB_BULL_LONG", "long", entry, stop, target,
                                    "EMA20", rr, tags, low_iv_regime=False,
                                    notes="Bull continuation bounce off lower Bollinger Band",
                                    ticker=self.ticker,
                                )
                            )

                is_flat_upper = abs(slope_u) <= self.cfg.flat_slope_max
                wick_upper = bar.high >= bb_u * 0.99 and bar.close < bb_u
                div_ok = neg_div if self.cfg.require_div_for_speculative_top else True
                if bar.close > ma200 and is_flat_upper and wick_upper and div_ok:
                    entry = bar.close
                    stop = max(bar.high, bb_u) * (1.0 + self.cfg.stop_buffer_pct)
                    target = ma200
                    if target < entry and stop > entry:
                        rr = self._effective_rr_with_cake_cherry(entry, stop, target, "short", t, low_iv_regime=True)
                        if rr >= self.cfg.min_rr:
                            tags = ["C3_flat_upper_BB_wick", "low_IV_top"]
                            if neg_div:
                                tags.append("C4_neg_RSI_div")
                            new_signals.append(
                                Signal(
                                    t, bar.date, "C3_C4_TOP_SHORT", "short", entry, stop, target,
                                    "EMA20", rr, tags, low_iv_regime=True,
                                    notes="Flattening upper Bollinger rejection + negative RSI divergence",
                                    ticker=self.ticker,
                                )
                            )

        return new_signals

    def run(self) -> dict[str, Any]:
        equity = self.cfg.initial_capital
        equity_curve: list[tuple[dt.date, float]] = []
        open_trades: list[Trade] = []
        closed_trades: list[Trade] = []
        all_signals: list[Signal] = []
        c2 = Component2State()

        for t, bar in enumerate(self.bars):
            # Update existing open trades first
            still_open: list[Trade] = []
            for tr in open_trades:
                pnl = self._update_open_trade(tr, t)
                if tr.closed:
                    equity += pnl
                    closed_trades.append(tr)
                else:
                    still_open.append(tr)
            open_trades = still_open

            new_signals = self.evaluate_bar_signals(t, c2)

            # Open at most 1 concurrent active linear (Cake) trade per direction;
            # lingering capped-risk option runners from an already-closed Cake do not block new signals.
            for sig in new_signals:
                all_signals.append(sig)
                if not any(tr.signal.direction == sig.direction and not tr.cake_closed for tr in open_trades):
                    open_trades.append(self._open_trade(sig, equity))

            equity_curve.append((bar.date, equity))

        # Force mark-to-market close of any remaining open trades at the final bar
        if self.bars:
            last_t = len(self.bars) - 1
            last_bar = self.bars[last_t]
            for tr in open_trades:
                equity += self.force_close_trade(tr, last_t)
                closed_trades.append(tr)
            equity_curve[-1] = (last_bar.date, equity)

        return self._summarize(equity_curve, closed_trades, all_signals)

    def _summarize(
        self,
        equity_curve: list[tuple[dt.date, float]],
        trades: list[Trade],
        signals: list[Signal],
    ) -> dict[str, Any]:
        init_eq = self.cfg.initial_capital
        final_eq = equity_curve[-1][1] if equity_curve else init_eq
        peak = init_eq
        max_dd = 0.0
        for _, eq in equity_curve:
            peak = max(peak, eq)
            dd = (peak - eq) / peak if peak > 0 else 0.0
            max_dd = max(max_dd, dd)

        wins = [tr for tr in trades if tr.total_pnl > 0]
        losses = [tr for tr in trades if tr.total_pnl <= 0]
        gross_win = sum(tr.total_pnl for tr in wins)
        gross_loss = abs(sum(tr.total_pnl for tr in losses))
        r_multiples = [tr.r_multiple for tr in trades]

        years = max(0.25, len(self.bars) / self.bars_per_year)
        cagr = (final_eq / init_eq) ** (1.0 / years) - 1.0 if final_eq > 0 else -1.0

        return {
            "timeframe": self.timeframe,
            "bars": len(self.bars),
            "mode": "Cake+Cherry (2/3 linear + 1/3 3-strike OTM options)" if self.cfg.use_cake_cherry else "Linear Only",
            "initial_capital": round(init_eq, 2),
            "final_equity": round(final_eq, 2),
            "total_return_pct": round(((final_eq / init_eq) - 1.0) * 100.0, 2),
            "cagr_pct": round(cagr * 100.0, 2),
            "max_drawdown_pct": round(max_dd * 100.0, 2),
            "signals_detected": len(signals),
            "trades_executed": len(trades),
            "win_rate_pct": round((len(wins) / len(trades) * 100.0) if trades else 0.0, 2),
            "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else (float("inf") if gross_win > 0 else 0.0),
            "avg_r_multiple": round(statistics.mean(r_multiples), 2) if r_multiples else 0.0,
            "max_r_win": round(max(r_multiples), 2) if r_multiples else 0.0,
            "worst_r_loss": round(min(r_multiples), 2) if r_multiples else 0.0,
            "trades": [
                {
                    "component": tr.signal.component,
                    "direction": tr.signal.direction,
                    "entry_date": tr.entry_date.isoformat(),
                    "exit_date": tr.exit_date.isoformat() if tr.exit_date else None,
                    "entry_price": round(tr.cake_entry_price, 2),
                    "stop_price": round(tr.signal.stop_price, 2),
                    "target_price": round(tr.signal.target_price, 2),
                    "expected_rr": round(tr.signal.rr_ratio, 2),
                    "cake_exit": round(tr.cake_exit_price, 2),
                    "cake_reason": tr.cake_exit_reason,
                    "option_strikes": [round(l.strike, 2) for l in tr.option_legs],
                    "option_exits": [l.exit_reason for l in tr.option_legs],
                    "pnl": round(tr.total_pnl, 2),
                    "r_multiple": round(tr.r_multiple, 2),
                    "tags": tr.signal.confluence_tags,
                }
                for tr in trades
            ],
        }


# ---------------------------------------------------------------------------
# Deterministic Synthetic Benchmark (Demonstrates JDB Bubble & Trend Cycles)
# ---------------------------------------------------------------------------

def generate_jdb_synthetic_weekly_bars() -> list[Bar]:
    """
    Create a deterministic 380-week (~7.3-year) synthetic series modeling a classic JDB cycle:
      1. Warm-up steady base (weeks 0-199) around 40 -> 60 (warms MA200).
      2. Prolonged bull trend staying >75 weeks above EMA20 (weeks 200-279) -> 60 -> 140.
      3. Final euphoric melt-up blow-off top (weeks 280-302) -> 140 -> 285 (+100%+ parabolic surge).
      4. Sharp pointed-roof breakdown (weeks 303-312) -> 285 -> 195 (-31.5%, breaking EMA20).
      5. Textbook 50%-61.8% retracement rally ("return to normal", weeks 313-321) -> 195 -> 244 (~54% fib, <69.44% SL).
      6. Multi-month bear collapse back to/below weekly MA200 (weeks 322-379) -> 244 -> 90.
    """
    bars: list[Bar] = []
    start = dt.date(2019, 1, 4)

    def add_bar(idx: int, o: float, h: float, l: float, c: float) -> None:
        bars.append(Bar(start + dt.timedelta(days=7 * idx), o, max(o, h, c), min(o, l, c), c))

    price = 40.0
    idx = 0

    # Phase 1: Base warm-up (200 weeks: 40 -> 60)
    for k in range(200):
        nxt = 40.0 + 20.0 * (k / 199.0) + 1.2 * math.sin(k * 0.25)
        add_bar(idx, price, max(price, nxt) * 1.01, min(price, nxt) * 0.99, nxt)
        price = nxt
        idx += 1

    # Phase 2: Clean bull trend >75 bars above EMA20 (80 weeks: 60 -> 145)
    for k in range(80):
        nxt = price * 1.0112
        add_bar(idx, price, nxt * 1.008, price * 0.995, nxt)
        price = nxt
        idx += 1

    # Phase 3: Euphoric melt-up blow-off top (23 weeks: ~145 -> ~290)
    for k in range(23):
        nxt = price * 1.031
        add_bar(idx, price, nxt * 1.012, price * 0.994, nxt)
        price = nxt
        idx += 1

    peak = price

    # Phase 4: Sharp Pointed-Roof breakdown (-32% in 10 weeks, breaks EMA20)
    trough_target = peak * 0.68
    step = (trough_target - price) / 10.0
    for k in range(10):
        nxt = price + step
        add_bar(idx, price, price * 1.008, nxt * 0.992, nxt)
        price = nxt
        idx += 1

    trough = min(b.low for b in bars[-10:])

    # Phase 5: 50%-61.8% retracement rally ("return to normal", 8 weeks up to ~55% fib)
    fib_55 = trough + 0.55 * (peak - trough)
    step_up = (fib_55 - price) / 8.0
    for k in range(8):
        nxt = price + step_up
        add_bar(idx, price, nxt * 1.01, price * 0.992, nxt)
        price = nxt
        idx += 1

    # Phase 6: Prolonged bear collapse back below MA200 (59 weeks: fib_55 -> 85)
    for k in range(59):
        nxt = max(80.0, price * 0.981)
        add_bar(idx, price, price * 1.01, nxt * 0.99, nxt)
        price = nxt
        idx += 1

    return bars


# ---------------------------------------------------------------------------
# CLI Entry Point
# ---------------------------------------------------------------------------

def print_summary(label: str, result: dict[str, Any]) -> None:
    print(f"\n=== {label} ===")
    print(f"Mode           : {result['mode']}")
    print(f"Timeframe/Bars : {result['timeframe']} ({result['bars']} bars)")
    print(f"Equity         : ${result['initial_capital']:,.2f} -> ${result['final_equity']:,.2f} "
          f"({result['total_return_pct']:+.2f}% | CAGR {result['cagr_pct']:+.2f}%)")
    print(f"Max Drawdown   : {result['max_drawdown_pct']:.2f}%")
    print(f"Signals/Trades : {result['signals_detected']} signals -> {result['trades_executed']} trades")
    print(f"Win Rate / PF  : {result['win_rate_pct']:.1f}% | Profit Factor: {result['profit_factor']}")
    print(f"R-Multiples    : Avg {result['avg_r_multiple']:+.2f}R | Max Win {result['max_r_win']:+.2f}R | "
          f"Worst Loss {result['worst_r_loss']:+.2f}R")
    if result["trades"]:
        print("\nTrades:")
        for i, tr in enumerate(result["trades"], 1):
            print(
                f"  {i}. [{tr['component']}] {tr['direction'].upper()} {tr['entry_date']} -> {tr['exit_date']} | "
                f"E={tr['entry_price']} SL={tr['stop_price']} T={tr['target_price']} (exp R/R {tr['expected_rr']}x) | "
                f"Cake={tr['cake_exit']} ({tr['cake_reason']}) | "
                f"Opts={tr['option_strikes']} {tr['option_exits']} | "
                f"PnL=${tr['pnl']:+,.2f} ({tr['r_multiple']:+.2f}R)"
            )


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="JDB (@JDB_trading) Quantitative Strategy Backtester")
    src_group = parser.add_mutually_exclusive_group(required=True)
    src_group.add_argument("--demo", action="store_true", help="Run built-in synthetic JDB bubble/trend benchmark")
    src_group.add_argument("--csv", type=Path, help="Path to OHLC CSV file (Date,Open,High,Low,Close)")
    src_group.add_argument("--ticker", type=str, help="Ticker symbol to fetch via Yahoo Finance (e.g. NVDA, SOXX, TLT)")

    parser.add_argument("--timeframe", choices=["D", "W", "M", "Q"], default="W", help="Execution timeframe (default: W)")
    parser.add_argument("--years", type=int, default=15, help="Lookback years when using --ticker (default: 15)")
    parser.add_argument("--min-rr", type=float, default=5.0, help="Minimum R/R ratio filter (JDB default: 5.0)")
    parser.add_argument("--risk", type=float, default=0.01, help="Risk per trade as fraction of equity (default: 0.01)")
    parser.add_argument("--opt-years", type=float, default=1.0, help="Option ladder maturity in years (default: 1.0)")
    parser.add_argument("--linear-only", action="store_true", help="Disable Cake+Cherry options and trade linear only")
    parser.add_argument("--compare", action="store_true", help="Compare Linear-Only vs Cake+Cherry side-by-side")
    parser.add_argument("--json-out", type=Path, help="Optional path to save full JSON report")
    args = parser.parse_args(argv)

    if args.demo:
        bars = generate_jdb_synthetic_weekly_bars()
        tf: Literal["D", "W", "M", "Q"] = "W"
        title = "Synthetic JDB Bubble & Retracement Benchmark"
    elif args.csv:
        daily = load_csv_bars(args.csv)
        bars = resample_bars(daily, args.timeframe)
        tf = args.timeframe
        title = f"CSV: {args.csv.name}"
    else:
        try:
            daily = fetch_yahoo_bars(args.ticker, args.years)
        except (urllib.error.URLError, KeyError, IndexError, ValueError) as exc:
            print(f"Failed to fetch data for {args.ticker}: {exc}", file=sys.stderr)
            return 1
        bars = resample_bars(daily, args.timeframe)
        tf = args.timeframe
        title = f"Ticker: {args.ticker} ({args.years}y)"

    if args.compare:
        cfg_lin = StrategyConfig(
            min_rr=args.min_rr, risk_per_trade=args.risk, option_maturity_years=args.opt_years, use_cake_cherry=False
        )
        cfg_opt = StrategyConfig(
            min_rr=args.min_rr, risk_per_trade=args.risk, option_maturity_years=args.opt_years, use_cake_cherry=True
        )
        res_lin = JDBBacktester(bars, tf, cfg_lin).run()
        res_opt = JDBBacktester(bars, tf, cfg_opt).run()
        print_summary(f"{title} — Linear Only", res_lin)
        print_summary(f"{title} — Cake + Cherry", res_opt)
        output = {"linear_only": res_lin, "cake_cherry": res_opt}
    else:
        cfg = StrategyConfig(
            min_rr=args.min_rr,
            risk_per_trade=args.risk,
            option_maturity_years=args.opt_years,
            use_cake_cherry=not args.linear_only,
        )
        res = JDBBacktester(bars, tf, cfg).run()
        print_summary(title, res)
        output = res

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(output, indent=2), encoding="utf-8")
        print(f"\nSaved JSON report to {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
