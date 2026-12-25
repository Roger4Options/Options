"""Defined-Risk Jade Lizard strategy (4-leg zero-upside-risk asymmetric credit structure)."""

from options_lab.strategies.jade_lizard.advisor import (
    JadeLizardAdvisorConfig,
    render_jade_lizard_markdown,
    run_jade_lizard_advisor,
)
from options_lab.strategies.jade_lizard.backtest import (
    JadeLizardConfig,
    build_jade_lizard_structure,
    run_jade_lizard_backtest,
    strike_for_call_delta,
)

__all__ = [
    "JadeLizardAdvisorConfig",
    "JadeLizardConfig",
    "build_jade_lizard_structure",
    "render_jade_lizard_markdown",
    "run_jade_lizard_advisor",
    "run_jade_lizard_backtest",
    "strike_for_call_delta",
]
