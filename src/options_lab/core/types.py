"""
Canonical strict payload schemas (`TypedDict` and `frozen=True` dataclasses) shared across
Options Lab core, strategies, portfolio ledger, valuation, journal, and web dashboard APIs.

Zero third-party dependencies — pure Python 3.12+ `typing` & `dataclasses`.
"""

import dataclasses
from typing import Any, Literal, NotRequired, TypedDict

# ---------------------------------------------------------------------------
# Literal Domain Aliases
# ---------------------------------------------------------------------------

SleeveName = Literal["timeflies", "jdb", "mean_reversion"]
StrategyId = Literal["jdb", "timeflies", "mean_reversion", "vix_curl", "ddo", "jade_lizard", "haa"]
Direction = Literal["long", "short", "neutral"]
CapacityStatus = Literal["OK", "NEAR_OR_AT_CAP", "OVER_CAP"]
NetDirection = Literal["LONG", "SHORT", "FLAT"]
AlertSeverity = Literal["INFO", "WARNING", "ACTION", "EXIT", "ERROR"]
SignalState = Literal[
    "ARMED",
    "APPROACHING",
    "ENTRY_SIGNAL",
    "FILLED",
    "DISMISSED",
    "INVALIDATED",
    "BLOCKED_HELD",
    "BLOCKED_SECTOR",
    "BLOCKED_RISK",
    "BLOCKED_IV_CAP",
    "BLOCKED_NEG_VRP",
    "BLOCKED_OPEN",
]


# ---------------------------------------------------------------------------
# Frozen Strategy Metadata & Uniform Backtest Summary
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class StrategyMetadata:
    """Immutable descriptor exposed by every strategy in the uniform strategy registry."""

    id: StrategyId
    name: str
    sleeve: str
    cadence: str
    directionality: Literal["directional", "neutral_income", "long_mean_reversion", "vol_harvest", "tactical_allocation"]
    primary_instruments: tuple[str, ...]
    desk_integrated: bool
    description: str


class TradeStatsSummaryDict(TypedDict):
    """Standardized quantitative trade statistics returned by `core.metrics.summarize_trade_stats`."""

    trades: int
    wins: int
    losses: int
    breakevens: int
    win_rate_pct: float
    profit_factor: float | None
    total_return_pct: float
    cagr_pct: float
    max_drawdown_pct: float


class CanonicalBacktestSummaryDict(TypedDict):
    """Uniform backtest output contract returned by every `StrategyAdapter.run_backtest()`."""

    strategy_id: StrategyId
    symbol: str
    trades: int
    win_rate_pct: float
    profit_factor: float | None
    total_return_pct: float
    cagr_pct: float
    max_drawdown_pct: float
    initial_capital: float
    final_equity: float
    raw: dict[str, Any]


# ---------------------------------------------------------------------------
# Valuation & Open-Position Mark-to-Market Schemas
# ---------------------------------------------------------------------------


class SignalMaxReturnDict(TypedDict):
    max_return_usd: float
    max_r: float
    return_on_bp_pct: float
    return_on_risk_pct: float
    return_on_acct_pct: float | None
    risk_usd: float
    bp_usd: float
    instrument: str
    basis: str
    label: str


class SignalSimPnlDict(TypedDict):
    available: bool
    sim_pnl_usd: float | None
    sim_return_pct: float | None
    sim_r: float | None
    label: str
    note: str
    is_estimate: NotRequired[bool]
    viz: NotRequired[dict[str, Any]]


class OpenUnrealizedDict(TypedDict):
    live_price: float | None
    unrealized_pnl_usd: float | None
    unrealized_r: float | None
    unrealized_bp_pct: float | None
    underlying_move_pct: float | None
    is_estimate: bool
    mark_note: str


class OpenMaxPotentialDict(TypedDict):
    max_profit_usd: float | None
    max_rr: float | None
    max_return_bp_pct: float | None
    max_potential_note: str


class OpenDteDict(TypedDict):
    dte: int | None
    days_to_exit: int | None
    dte_label: str | None


class QuickTP50Dict(TypedDict):
    eligible: bool
    triggered: bool
    badge: str | None
    note: str
    target_usd: NotRequired[float]
    target_bp_pct: NotRequired[float]
    initial_dte: NotRequired[int]
    remaining_dte: NotRequired[int]
    time_remaining_pct: NotRequired[float]
    more_than_half_time_left: NotRequired[bool]


class OpenPositionMarkDict(TypedDict):
    live_price: float | None
    unrealized_pnl_usd: float | None
    unrealized_r: float | None
    unrealized_bp_pct: float | None
    underlying_move_pct: float | None
    is_estimate: bool
    mark_note: str
    max_profit_usd: float | None
    max_rr: float | None
    max_return_bp_pct: float | None
    max_potential_note: str
    dte: int | None
    days_to_exit: int | None
    dte_label: str | None
    quick_tp_50: QuickTP50Dict


# ---------------------------------------------------------------------------
# Portfolio Ledger, Journal & Risk Exposure Schemas
# ---------------------------------------------------------------------------


class SleeveAnalyticsDict(TypedDict):
    trades: int
    wins: int
    pnl: float
    open_count: int
    open_risk_usd: float
    open_bp_usd: float
    unrealized_pnl_usd: float


class EquityCurvePointDict(TypedDict):
    date: str
    id: str
    symbol: str
    pnl: float
    equity: float


class ClosedTradeRowDict(TypedDict):
    id: str
    sleeve: str
    symbol: str
    category: str
    instrument: str
    direction: str
    qty: int
    entry_date: str
    exit_date: str
    risk_usd: float
    buying_power_usd: float
    realized_pnl_usd: float
    return_pct: float
    r_multiple: float
    notes: str


class PortfolioAnalyticsDict(TypedDict):
    open_marks: dict[str, OpenPositionMarkDict]
    total_unrealized_pnl_usd: float | None
    total_unrealized_pct: float | None
    total_unrealized_r: float | None
    has_estimated_marks: bool
    closed_count: int
    wins: int
    losses: int
    win_rate_pct: float
    total_realized_pnl_usd: float
    total_realized_return_pct: float
    profit_factor: float
    avg_r: float
    max_drawdown_usd: float
    by_sleeve: dict[str, SleeveAnalyticsDict]
    equity_curve: list[EquityCurvePointDict]
    closed_trades: list[ClosedTradeRowDict]


class CategoryExposureDict(TypedDict):
    long_risk_usd: float
    short_risk_usd: float
    net_risk_usd: float
    count: int
    is_equity_beta: bool


class DirectionalExposureDict(TypedDict):
    jdb_capital: float
    long_risk_usd: float
    short_risk_usd: float
    net_risk_usd: float
    gross_risk_usd: float
    net_direction: NetDirection
    equity_long_risk_usd: float
    equity_short_risk_usd: float
    equity_net_risk_usd: float
    equity_dominant_side: NetDirection
    equity_dominant_risk_usd: float
    equity_dominant_pct: float
    uncorrelated_risk_usd: float
    cap_pct: float
    cap_usd: float
    cap_breached: bool
    near_cap: bool
    warning_message: str | None
    by_category: dict[str, CategoryExposureDict]


class CorrelationCapCheckDict(TypedDict):
    would_breach: bool
    badge: str | None
    warning: str | None
    projected_risk_usd: NotRequired[float]
    projected_pct: NotRequired[float]
    cap_pct: NotRequired[float]


class OpenPositionsSummaryDict(TypedDict):
    open_count: int
    closed_count: int
    realized_pnl_usd: float
    tf_open_count: int
    tf_used_bp_usd: float
    tf_remaining_bp_usd: float
    tf_remaining_cash_usd: float
    tf_used_risk_usd: float
    jdb_open_count: int
    jdb_used_bp_usd: float
    jdb_used_risk_usd: float
    jdb_remaining_risk_usd: float
    jdb_capacity_status: CapacityStatus
    jdb_open_symbols: list[str]
    jdb_category_counts: dict[str, int]
    jdb_saturated_categories: list[str]
    mr_open_count: int
    mr_used_bp_usd: float
    mr_used_risk_usd: float
    mr_open_symbols: list[str]
    open_positions: list[dict[str, Any]]


# ---------------------------------------------------------------------------
# SignalDB, Fast-Clock Watcher & Web Dashboard Snapshot Schemas
# ---------------------------------------------------------------------------


class AlertEventDict(TypedDict):
    id: int | None
    created_at: str
    severity: str
    signal_key: str
    symbol: str
    event_type: str
    title: str
    message: str
    acknowledged: int


class SignalRecordDict(TypedDict):
    signal_key: str
    profile: str
    sleeve: str
    symbol: str
    category: str
    timeframe: str
    setup_type: str
    direction: str
    tier: str
    score: int
    trigger_price: float
    stop_price: float
    target_price: float
    k1_price: float
    last_price: float
    day_high: float
    day_low: float
    distance_pct: float
    state: str
    notified_state: str
    execution_summary: str
    wait_note: str
    payload: dict[str, Any]
    created_at: str
    updated_at: str
    event_risk: NotRequired[dict[str, Any]]
    max_return: NotRequired[SignalMaxReturnDict]
    simulated_pnl: NotRequired[SignalSimPnlDict]
    correlation_risk: NotRequired[CorrelationCapCheckDict]


class FastTickResultDict(TypedDict):
    polled_at: str
    quotes_fetched: int
    signals_updated: int
    alerts_emitted: list[AlertEventDict]


class DashboardMetaDict(TypedDict):
    last_slow_sync_at: str
    last_fast_poll_at: str
    last_quotes_count: int
    poll_interval_sec: int
    watcher_running: bool
    last_digest_sent_at: str
    last_digest_type: str
    last_error: str


class DashboardSnapshotDict(TypedDict):
    active_profile: str
    profiles: list[dict[str, Any]]
    meta: DashboardMetaDict
    capital: dict[str, Any]
    macro: dict[str, Any]
    upcoming_macro_events: list[dict[str, Any]]
    positions_summary: OpenPositionsSummaryDict
    directional_exposure: DirectionalExposureDict
    journal: PortfolioAnalyticsDict
    signals: list[SignalRecordDict]
    alerts: list[AlertEventDict]
    stale_cache_warnings: dict[str, str]
    discovery_universes: NotRequired[list[dict[str, Any]]]
    custom_tickers: NotRequired[list[dict[str, Any]]]
    jdb_feed: NotRequired[dict[str, Any]]
    active_watchlist: NotRequired[str]
