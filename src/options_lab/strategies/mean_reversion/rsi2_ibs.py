"""Backwards-compatible facade re-exporting Connors RSI(2)+IBS backtest & advisor."""

from options_lab.strategies.mean_reversion.advisor import (
    evaluate_ticker_snapshot,
    main,
    render_rsi2_ibs_markdown,
    run_rsi2_ibs_scanner,
)
from options_lab.strategies.mean_reversion.backtest import (
    DEFAULT_MR_SYMBOLS,
    RSI2IBSConfig,
    compute_atr,
    compute_ibs,
    compute_sma,
    run_rsi2_ibs_backtest,
)

__all__ = [
    "DEFAULT_MR_SYMBOLS",
    "RSI2IBSConfig",
    "compute_atr",
    "compute_ibs",
    "compute_sma",
    "evaluate_ticker_snapshot",
    "main",
    "render_rsi2_ibs_markdown",
    "run_rsi2_ibs_backtest",
    "run_rsi2_ibs_scanner",
]
