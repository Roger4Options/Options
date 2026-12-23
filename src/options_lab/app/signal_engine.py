"""
Two-Clock Signal-to-Entry Engine facade.

Re-exports the Slow Clock arming engine (`options_lab.app.sync`) and the Fast Clock
intraday watcher & dashboard snapshot builder (`options_lab.app.watcher`) so existing
callers keep a single stable import path.
"""

from __future__ import annotations

from options_lab.app.sync import (
    _extract_fill_defaults as _extract_fill_defaults,
)
from options_lab.app.sync import (
    _format_exec_summary as _format_exec_summary,
)
from options_lab.app.sync import (
    _k1_level as _k1_level,
)
from options_lab.app.sync import (
    _load_timeflies_series as _load_timeflies_series,
)
from options_lab.app.sync import (
    _normalize_strategy_mode as _normalize_strategy_mode,
)
from options_lab.app.sync import (
    _resolve_directional_risk_budget as _resolve_directional_risk_budget,
)
from options_lab.app.sync import (
    _sync_jdb_signals as _sync_jdb_signals,
)
from options_lab.app.sync import (
    _sync_mr_sleeve as _sync_mr_sleeve,
)
from options_lab.app.sync import (
    _upsert_timeflies_signal as _upsert_timeflies_signal,
)
from options_lab.app.sync import (
    sync_armed_setups as sync_armed_setups,
)
from options_lab.app.watcher import (
    _dispatch_signal_transition_alert as _dispatch_signal_transition_alert,
)
from options_lab.app.watcher import (
    _evaluate_jdb_signal as _evaluate_jdb_signal,
)
from options_lab.app.watcher import (
    _evaluate_mr_signal as _evaluate_mr_signal,
)
from options_lab.app.watcher import (
    _evaluate_open_positions as _evaluate_open_positions,
)
from options_lab.app.watcher import (
    _evaluate_timeflies_signal as _evaluate_timeflies_signal,
)
from options_lab.app.watcher import (
    _live_rr as _live_rr,
)
from options_lab.app.watcher import (
    build_dashboard_snapshot as build_dashboard_snapshot,
)
from options_lab.app.watcher import (
    collect_watch_symbols as collect_watch_symbols,
)
from options_lab.app.watcher import (
    evaluate_fast_tick as evaluate_fast_tick,
)
from options_lab.app.watcher import (
    poll_live_and_evaluate as poll_live_and_evaluate,
)

__all__ = [
    "sync_armed_setups",
    "collect_watch_symbols",
    "evaluate_fast_tick",
    "poll_live_and_evaluate",
    "build_dashboard_snapshot",
]
