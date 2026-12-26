"""Strategy implementations and uniform Protocol registry (JDB, TimeFlies, Mean Reversion, VIX Curl, DDO, Jade Lizard, HAA)."""

from options_lab.core.types import CanonicalBacktestSummaryDict, StrategyId, StrategyMetadata
from options_lab.strategies.base import (
    STRATEGY_REGISTRY,
    DDOStrategyAdapter,
    HAAStrategyAdapter,
    JadeLizardStrategyAdapter,
    JDBStrategyAdapter,
    MeanReversionStrategyAdapter,
    StrategyAdapter,
    TimeFliesStrategyAdapter,
    VixCurlStrategyAdapter,
    get_strategy,
    list_strategies,
)

__all__ = [
    "CanonicalBacktestSummaryDict",
    "DDOStrategyAdapter",
    "HAAStrategyAdapter",
    "JDBStrategyAdapter",
    "JadeLizardStrategyAdapter",
    "MeanReversionStrategyAdapter",
    "STRATEGY_REGISTRY",
    "StrategyAdapter",
    "StrategyId",
    "StrategyMetadata",
    "TimeFliesStrategyAdapter",
    "VixCurlStrategyAdapter",
    "get_strategy",
    "list_strategies",
]
