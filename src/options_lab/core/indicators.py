"""Shared strictly causal technical indicators (SMA, ATR, IBS) reused across strategies."""

from __future__ import annotations

from typing import Optional

from options_lab.core.data import Bar


def compute_sma(values: list[float], period: int) -> list[Optional[float]]:
    """Strictly causal O(N) simple moving average."""
    n = len(values)
    out: list[Optional[float]] = [None] * n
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


def compute_atr(bars: list[Bar], period: int = 14) -> list[Optional[float]]:
    """Strictly causal Average True Range."""
    n = len(bars)
    out: list[Optional[float]] = [None] * n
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
