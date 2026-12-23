"""Canonical strictly causal technical indicators reused across all strategies."""

from __future__ import annotations

import math
import statistics

from options_lab.core.data import Bar


def compute_sma(values: list[float], period: int) -> list[float | None]:
    """Strictly causal O(N) simple moving average."""
    n = len(values)
    out: list[float | None] = [None] * n
    if period <= 0:
        return out
    run = 0.0
    for i, v in enumerate(values):
        run += v
        if i >= period:
            run -= values[i - period]
        if i >= period - 1:
            out[i] = run / period
    return out


def compute_ema(values: list[float], period: int) -> list[float | None]:
    """Strictly causal exponential moving average seeded with initial SMA."""
    out: list[float | None] = [None] * len(values)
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
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """Strictly causal Bollinger Bands (upper, mid, lower)."""
    mid = compute_sma(values, period)
    upper: list[float | None] = [None] * len(values)
    lower: list[float | None] = [None] * len(values)
    if period <= 0:
        return upper, mid, lower
    for i in range(period - 1, len(values)):
        window = values[i - period + 1 : i + 1]
        m = mid[i]
        if m is None:
            continue
        variance = sum((x - m) ** 2 for x in window) / period
        sd = math.sqrt(variance)
        upper[i] = m + num_std * sd
        lower[i] = m - num_std * sd
    return upper, mid, lower


def compute_rsi(values: list[float], period: int = 14) -> list[float | None]:
    """Strictly causal Wilder RSI."""
    n = len(values)
    out: list[float | None] = [None] * n
    if period <= 0 or n <= period:
        return out
    gains = [max(0.0, values[i] - values[i - 1]) for i in range(1, period + 1)]
    losses = [max(0.0, values[i - 1] - values[i]) for i in range(1, period + 1)]
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    out[period] = 50.0 if (avg_gain == 0.0 and avg_loss == 0.0) else (100.0 if avg_loss == 0.0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss)))
    for i in range(period + 1, n):
        delta = values[i] - values[i - 1]
        gain = max(0.0, delta)
        loss = max(0.0, -delta)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        out[i] = 50.0 if (avg_gain == 0.0 and avg_loss == 0.0) else (100.0 if avg_loss == 0.0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss)))
    return out


def compute_realized_vol(values: list[float], bars_per_year: float, window: int = 20) -> list[float]:
    """Strictly causal annualized close-to-close log-return volatility clamped to [0.12, 1.50]."""
    n = len(values)
    vols = [0.30] * n
    log_rets: list[float | None] = [None] * n
    for i in range(1, n):
        if values[i] > 0 and values[i - 1] > 0:
            log_rets[i] = math.log(values[i] / values[i - 1])
    for i in range(window, n):
        sample = [r for r in log_rets[i - window + 1 : i + 1] if r is not None]
        if len(sample) >= 5:
            sd = statistics.stdev(sample)
            vols[i] = max(0.12, min(1.50, sd * math.sqrt(bars_per_year)))
    return vols


def compute_atr(bars: list[Bar], period: int = 14) -> list[float | None]:
    """Strictly causal Average True Range."""
    n = len(bars)
    out: list[float | None] = [None] * n
    trs: list[float] = [0.0] * n
    for i in range(n):
        if i == 0:
            trs[i] = bars[i].high - bars[i].low
        else:
            prev_c = bars[i - 1].close
            trs[i] = max(
                bars[i].high - bars[i].low,
                abs(bars[i].high - prev_c),
                abs(bars[i].low - prev_c),
            )
        if i >= period:
            out[i] = sum(trs[i - period + 1 : i + 1]) / period
    return out


def compute_ibs(b: Bar) -> float:
    """Internal Bar Strength: (Close - Low) / (High - Low) in [0, 1]."""
    rng = b.high - b.low
    return ((b.close - b.low) / rng) if rng > 1e-9 else 0.5
