"""Hybrid Asset Allocation (HAA) & BAA-G12 monthly base-collateral strategy (standalone CLI)."""

from options_lab.strategies.haa.advisor import (
    HAAAdvisorConfig,
    load_haa_universe_bars,
    render_haa_comparison_markdown,
    render_haa_markdown,
    run_haa_advisor,
    run_haa_preset_comparison,
)
from options_lab.strategies.haa.backtest import (
    EU_UCITS_MAP,
    HAA_PRESETS,
    HAAConfig,
    HAAPreset,
    evaluate_haa_allocation,
    generate_synthetic_haa_bars,
    get_haa_preset,
    run_haa_backtest,
    score_13612u,
    score_13612w,
    score_sma13_ratio,
    to_monthly_closes,
)

__all__ = [
    "EU_UCITS_MAP",
    "HAAAdvisorConfig",
    "HAAConfig",
    "HAAPreset",
    "HAA_PRESETS",
    "evaluate_haa_allocation",
    "generate_synthetic_haa_bars",
    "get_haa_preset",
    "load_haa_universe_bars",
    "render_haa_comparison_markdown",
    "render_haa_markdown",
    "run_haa_advisor",
    "run_haa_backtest",
    "run_haa_preset_comparison",
    "score_13612u",
    "score_13612w",
    "score_sma13_ratio",
    "to_monthly_closes",
]
