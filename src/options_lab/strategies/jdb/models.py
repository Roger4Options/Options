"""
JDB (@JDB_trading) Domain Models, Causal Dominant-MA Detectors, and Synthetic Benchmark Generator.

Extracted from `strategies/jdb/backtest.py` so shared data structures (`StrategyConfig`,
`OptionLeg`, `Signal`, `Component2State`, `Trade`), Dominant-MA streak helpers
(`measure_ma_streak`, `detect_dominant_ma`), and the deterministic synthetic benchmark
(`generate_jdb_synthetic_weekly_bars`) stay decoupled from the backtesting engine.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import math
from typing import Literal

from options_lab.core.data import Bar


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
    stop_buffer_pct: float = 0.025        # 2.5% pre-sized hysteresis buffer beyond candle/MA/band (absorbs wick stop-hunts while preserving 1R)
    trail_activation_r: float = 1.0       # Activate trailing MA stop after +1R

    # Component 2: Golden Pocket Retracement Short (55% entry / 78% stop hysteresis)
    enable_comp1: bool = True
    enable_comp2: bool = True
    enable_comp3: bool = True
    enable_comp4_confluence: bool = True
    blowoff_rise_bars: int = 26           # ~6 months on weekly bars
    blowoff_min_gain: float = 0.80        # >= +80% parabolic surge
    blowoff_min_drop: float = 0.20        # >= 20% sharp drop within <= rise_bars
    retracement_entry_fib: float = 0.55   # Deeper Golden Pocket entry (avoids premature 50% fills; improves C2 WR & AvgR)
    retracement_stop_fib: float = 0.78    # Hysteresis stop above 61.8%-70% liquidity-sweep wicks (sized pre-entry to 1R)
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
    exit_bar: int | None = None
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
    cake_exit_bar: int | None = None
    cake_exit_reason: str = ""
    option_legs: list[OptionLeg] = dataclasses.field(default_factory=list)
    closed: bool = False
    exit_bar: int | None = None
    exit_date: dt.date | None = None
    total_pnl: float = 0.0
    r_multiple: float = 0.0


def measure_ma_streak(
    closes: list[float],
    ma_series: list[float | None],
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
    mas: dict[str, list[float | None]],
    end_idx: int,
    side: Literal["above", "below"],
    cfg: StrategyConfig,
) -> tuple[str, int, int] | None:
    """
    Identify the dominant MA (strictly from MA20 / MA50 SMA & EMA) at `end_idx`.
    Prefers shorter MA (20 over 50) per JDB's Golden MA Rule (wider gap to MA200).
    """
    min_req = cfg.min_bull_candles if side == "above" else cfg.min_bear_candles
    for period_prefix in ("20", "50"):
        best: tuple[str, int, int] | None = None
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

    def add_bar(idx: int, o: float, h: float, lo: float, c: float) -> None:
        bars.append(Bar(start + dt.timedelta(days=7 * idx), o, max(o, h, c), min(o, lo, c), c))

    price = 40.0
    idx = 0

    # Phase 1: Base warm-up (200 weeks: 40 -> 60)
    for k in range(200):
        nxt = 40.0 + 20.0 * (k / 199.0) + 1.2 * math.sin(k * 0.25)
        add_bar(idx, price, max(price, nxt) * 1.01, min(price, nxt) * 0.99, nxt)
        price = nxt
        idx += 1

    # Phase 2: Clean bull trend >75 bars above EMA20 (80 weeks: 60 -> 145)
    for _ in range(80):
        nxt = price * 1.0112
        add_bar(idx, price, nxt * 1.008, price * 0.995, nxt)
        price = nxt
        idx += 1

    # Phase 3: Euphoric melt-up blow-off top (23 weeks: ~145 -> ~290)
    for _ in range(23):
        nxt = price * 1.031
        add_bar(idx, price, nxt * 1.012, price * 0.994, nxt)
        price = nxt
        idx += 1

    peak = price

    # Phase 4: Sharp Pointed-Roof breakdown (-32% in 10 weeks, breaks EMA20)
    trough_target = peak * 0.68
    step = (trough_target - price) / 10.0
    for _ in range(10):
        nxt = price + step
        add_bar(idx, price, price * 1.008, nxt * 0.992, nxt)
        price = nxt
        idx += 1

    trough = min(b.low for b in bars[-10:])

    # Phase 5: 50%-61.8% retracement rally ("return to normal", 8 weeks up to ~55% fib)
    fib_55 = trough + 0.55 * (peak - trough)
    step_up = (fib_55 - price) / 8.0
    for _ in range(8):
        nxt = price + step_up
        add_bar(idx, price, nxt * 1.01, price * 0.992, nxt)
        price = nxt
        idx += 1

    # Phase 6: Prolonged bear collapse back below MA200 (59 weeks: fib_55 -> 85)
    for _ in range(59):
        nxt = max(80.0, price * 0.981)
        add_bar(idx, price, price * 1.01, nxt * 0.99, nxt)
        price = nxt
        idx += 1

    return bars
