"""Defined-Risk Jade Lizard strategy (4-leg zero-upside-risk asymmetric credit structure)."""

from options_lab.strategies.jade_lizard.advisor import (
    JadeLizardAdvisorConfig,
    render_jade_lizard_comparison_markdown,
    render_jade_lizard_markdown,
    run_jade_lizard_advisor,
    run_jade_lizard_preset_comparison,
)
from options_lab.strategies.jade_lizard.backtest import (
    JADE_LIZARD_PRESETS,
    JadeLizardConfig,
    JadeLizardPreset,
    build_jade_lizard_structure,
    get_jade_lizard_preset,
    run_jade_lizard_backtest,
    strike_for_call_delta,
    strike_for_put_delta,
)

__all__ = [
    "JADE_LIZARD_PRESETS",
    "JadeLizardAdvisorConfig",
    "JadeLizardConfig",
    "JadeLizardPreset",
    "build_jade_lizard_structure",
    "get_jade_lizard_preset",
    "render_jade_lizard_comparison_markdown",
    "render_jade_lizard_markdown",
    "run_jade_lizard_advisor",
    "run_jade_lizard_backtest",
    "run_jade_lizard_preset_comparison",
    "strike_for_call_delta",
    "strike_for_put_delta",
]
