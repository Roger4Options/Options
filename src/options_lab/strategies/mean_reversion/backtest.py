"""
Connors RSI(2) + Internal Bar Strength (IBS) Mean-Reversion Backtest Engine.

Strictly causal daily & weekly backtester on 1-leg CME Micro Futures
(MES, MNQ, M2K, MYM, MGC) net of IBKR commissions and 2-tick slippage.
"""

from __future__ import annotations

import dataclasses
import math
import statistics
from typing import Any

from options_lab.core.data import Bar
from options_lab.core.indicators import compute_atr, compute_ibs, compute_rsi, compute_sma
from options_lab.core.instruments import CME_FUTURES_SPECS

DEFAULT_MR_SYMBOLS: tuple[str, ...] = ("SPY", "QQQ", "IWM", "DIA", "GLD")


@dataclasses.dataclass
class RSI2IBSConfig:
    account_size: float = 20_000.0
    risk_pct_per_trade: float = 0.03            # 3% max risk ($600 on $20k)
    max_margin_pct: float = 0.30                # 30% max margin ($6,000 on $20k)
    daily_rsi_threshold: float = 10.0           # Strict Connors RSI(2) < 10
    daily_ibs_threshold: float = 0.25           # Close in bottom 25% of day's range
    weekly_rsi_threshold: float = 15.0          # Weekly pullback RSI(2) < 15
    weekly_ibs_threshold: float = 0.30          # Weekly close in bottom 30% of week's range
    stop_atr_mult: float = 3.0                  # Hard protective stop = entry - 3.0 * ATR(14)
    max_hold_bars: int = 7                      # Time exit: 7 trading days (daily) / 4 weeks (weekly)
    years: int = 15


def run_rsi2_ibs_backtest(
    symbol: str,
    bars: list[Bar],
    cfg: RSI2IBSConfig,
    timeframe: str = "D",
) -> dict[str, Any]:
    """Strictly causal RSI(2) + IBS backtest on CME Micro Futures (net of IBKR commission & 2-tick slip)."""
    spec = CME_FUTURES_SPECS[symbol.upper()]
    pt_val = float(spec["micro_pt_val"]) * float(spec["price_mult"])
    rt_cost_1 = 2.50 + 0.02 * pt_val

    closes = [b.close for b in bars]
    rsi2 = compute_rsi(closes, 2)
    trend_len = 200 if timeframe == "D" else 50
    sma_trend = compute_sma(closes, trend_len)
    sma5 = compute_sma(closes, 5)
    atr14 = compute_atr(bars, 14)

    rsi_thr = cfg.daily_rsi_threshold if timeframe == "D" else cfg.weekly_rsi_threshold
    ibs_thr = cfg.daily_ibs_threshold if timeframe == "D" else cfg.weekly_ibs_threshold
    max_hold = cfg.max_hold_bars if timeframe == "D" else 4

    eq = cfg.account_size
    pk = eq
    mdd = 0.0
    trades: list[dict[str, Any]] = []
    costs = 0.0
    pos: dict[str, Any] | None = None
    start_idx = max(trend_len, 20)

    for i in range(start_idx, len(bars)):
        b = bars[i]
        tr_ma = sma_trend[i]
        s5 = sma5[i]
        atr = atr14[i]
        if tr_ma is None or s5 is None or atr is None:
            continue

        r2_val = rsi2[i]
        if pos is not None:
            hold = i - pos["idx"]
            hit_sl = b.low <= pos["stop"]
            exit_sig = (
                (b.close > bars[i - 1].high)
                or (b.close > s5)
                or (r2_val is not None and float(r2_val) > 70.0)
                or (hold >= max_hold)
            )
            if hit_sl or exit_sig:
                # S14 fix: realistic gap-down fill — if open gaps below stop, fill at open (not stop)!
                ex_px = min(pos["stop"], b.open) if hit_sl else b.close
                c = rt_cost_1 * pos["qty"]
                pnl = (ex_px - pos["entry"]) * pt_val * pos["qty"] - c
                eq += pnl
                pk = max(pk, eq)
                mdd = max(mdd, (pk - eq) / pk * 100.0)
                costs += c
                trades.append({"pnl": pnl, "hold": hold, "sl": hit_sl})
                pos = None
            else:
                mtm_eq = eq + (b.close - pos["entry"]) * pt_val * pos["qty"]
                pk = max(pk, mtm_eq)
                mdd = max(mdd, (pk - mtm_eq) / pk * 100.0)

        if pos is None and b.close > tr_ma and r2_val is not None and float(r2_val) < rsi_thr:
            if compute_ibs(b) < ibs_thr:
                stop_px = b.close - cfg.stop_atr_mult * atr
                risk_1 = (b.close - stop_px) * pt_val
                qty = min(
                    int((eq * cfg.risk_pct_per_trade) // max(risk_1, 1.0)),
                    int((eq * cfg.max_margin_pct) // float(spec["micro_margin"])),
                )
                if qty == 0 and risk_1 <= eq * (cfg.risk_pct_per_trade * 1.5) and float(spec["micro_margin"]) <= eq * cfg.max_margin_pct:
                    qty = 1
                if qty >= 1:
                    pos = {"idx": i, "entry": b.close, "stop": stop_px, "qty": qty}

    # Force-close open position at end of series so unrealized PnL is reflected
    if pos is not None and bars:
        last_i = len(bars) - 1
        c = rt_cost_1 * pos["qty"]
        pnl = (bars[last_i].close - pos["entry"]) * pt_val * pos["qty"] - c
        eq += pnl
        pk = max(pk, eq)
        mdd = max(mdd, (pk - eq) / pk * 100.0)
        costs += c
        trades.append({"pnl": pnl, "hold": last_i - pos["idx"]})

    n = len(trades)
    wins = [t["pnl"] for t in trades if t["pnl"] > 0]
    losses = [t["pnl"] for t in trades if t["pnl"] < 0]
    pf = round(sum(wins) / abs(sum(losses)), 2) if losses else (99.9 if wins else 0.0)
    wr = round((len(wins) / n) * 100.0, 1) if n else 0.0
    yrs = max(0.5, (bars[-1].date - bars[start_idx].date).days / 365.25) if len(bars) > start_idx else 1.0
    cagr = round(((max(eq, 1.0) / cfg.account_size) ** (1.0 / yrs) - 1.0) * 100.0, 1)
    tot_ret = round(((eq / cfg.account_size) - 1.0) * 100.0, 1)
    rets = [t["pnl"] / cfg.account_size for t in trades]
    sharpe = (
        round((statistics.mean(rets) / statistics.stdev(rets)) * math.sqrt(n / yrs), 2)
        if len(rets) >= 5 and statistics.stdev(rets) > 1e-9
        else 0.0
    )
    avg_hold = round(statistics.mean([t["hold"] for t in trades]), 1) if n else 0.0
    return {
        "symbol": symbol,
        "micro": spec["micro"],
        "timeframe": timeframe,
        "trades": n,
        "win_rate_pct": wr,
        "profit_factor": pf,
        "cagr_pct": cagr,
        "total_return_pct": tot_ret,
        "max_dd_pct": round(mdd, 1),
        "sharpe": sharpe,
        "avg_hold_bars": avg_hold,
        "total_costs_usd": round(costs, 0),
    }
