"""
Canonical strict payload schemas (`TypedDict` and `frozen=True` dataclasses) shared across
Options Lab core, strategies, portfolio ledger, valuation, journal, and web dashboard APIs.

Zero third-party dependencies — pure Python 3.12+ `typing` & `dataclasses`.
"""

import dataclasses
from collections.abc import Mapping
from typing import Any, Literal, NotRequired, TypedDict

from options_lab.core.board_types import (
    ClosePositionResultDict as ClosePositionResultDict,
)
from options_lab.core.board_types import (
    DismissSignalResultDict as DismissSignalResultDict,
)
from options_lab.core.board_types import (
    HaaAllocationDict as HaaAllocationDict,
)
from options_lab.core.board_types import (
    HaaSummaryDict as HaaSummaryDict,
)
from options_lab.core.board_types import (
    JadeLizardClosedTradeDict as JadeLizardClosedTradeDict,
)
from options_lab.core.board_types import (
    JadeLizardSummaryDict as JadeLizardSummaryDict,
)
from options_lab.core.board_types import (
    JdbComparisonDict as JdbComparisonDict,
)
from options_lab.core.board_types import (
    JdbFeedPayloadDict as JdbFeedPayloadDict,
)
from options_lab.core.board_types import (
    JdbFeedPostDict as JdbFeedPostDict,
)
from options_lab.core.board_types import (
    JdbOverallSentimentDict as JdbOverallSentimentDict,
)
from options_lab.core.board_types import (
    JdbPostsStoreDict as JdbPostsStoreDict,
)
from options_lab.core.board_types import (
    JdbSyncResultDict as JdbSyncResultDict,
)
from options_lab.core.board_types import (
    MarkFilledResultDict as MarkFilledResultDict,
)
from options_lab.core.board_types import (
    ParsedJdbPostDict as ParsedJdbPostDict,
)
from options_lab.core.board_types import (
    PlaybookStepDict as PlaybookStepDict,
)
from options_lab.core.board_types import (
    PublicSocialConfigDict as PublicSocialConfigDict,
)
from options_lab.core.board_types import (
    RemoteFetchResultDict as RemoteFetchResultDict,
)
from options_lab.core.board_types import (
    RssPostItemDict as RssPostItemDict,
)
from options_lab.core.board_types import (
    SocialConfigDict as SocialConfigDict,
)
from options_lab.core.board_types import (
    StrategyBoardDict as StrategyBoardDict,
)
from options_lab.core.board_types import (
    StrategyBoardSettingsDict as StrategyBoardSettingsDict,
)
from options_lab.core.board_types import (
    StrategyCardDict as StrategyCardDict,
)
from options_lab.core.calibration_types import (
    ModelCalibrationDict as ModelCalibrationDict,
)
from options_lab.core.board_types import (
    ClosePositionResultDict as ClosePositionResultDict,
)
from options_lab.core.board_types import (
    DismissSignalResultDict as DismissSignalResultDict,
)
from options_lab.core.board_types import (
    HaaAllocationDict as HaaAllocationDict,
)
from options_lab.core.board_types import (
    HaaSummaryDict as HaaSummaryDict,
)
from options_lab.core.board_types import (
    JadeLizardClosedTradeDict as JadeLizardClosedTradeDict,
)
from options_lab.core.board_types import (
    JadeLizardSummaryDict as JadeLizardSummaryDict,
)
from options_lab.core.board_types import (
    JdbComparisonDict as JdbComparisonDict,
)
from options_lab.core.board_types import (
    JdbFeedPayloadDict as JdbFeedPayloadDict,
)
from options_lab.core.board_types import (
    JdbFeedPostDict as JdbFeedPostDict,
)
from options_lab.core.board_types import (
    JdbOverallSentimentDict as JdbOverallSentimentDict,
)
from options_lab.core.board_types import (
    JdbPostsStoreDict as JdbPostsStoreDict,
)
from options_lab.core.board_types import (
    JdbSyncResultDict as JdbSyncResultDict,
)
from options_lab.core.board_types import (
    MarkFilledResultDict as MarkFilledResultDict,
)
from options_lab.core.board_types import (
    ParsedJdbPostDict as ParsedJdbPostDict,
)
from options_lab.core.board_types import (
    PlaybookStepDict as PlaybookStepDict,
)
from options_lab.core.board_types import (
    PublicSocialConfigDict as PublicSocialConfigDict,
)
from options_lab.core.board_types import (
    RemoteFetchResultDict as RemoteFetchResultDict,
)
from options_lab.core.board_types import (
    RssPostItemDict as RssPostItemDict,
)
from options_lab.core.board_types import (
    SocialConfigDict as SocialConfigDict,
)
from options_lab.core.board_types import (
    StrategyBoardDict as StrategyBoardDict,
)
from options_lab.core.board_types import (
    StrategyBoardSettingsDict as StrategyBoardSettingsDict,
)
from options_lab.core.board_types import (
    StrategyCardDict as StrategyCardDict,
)
from options_lab.core.calibration_types import (
    SignalMaxReturnDict as SignalMaxReturnDict,
)
from options_lab.core.board_types import (
    ClosePositionResultDict as ClosePositionResultDict,
)
from options_lab.core.board_types import (
    DismissSignalResultDict as DismissSignalResultDict,
)
from options_lab.core.board_types import (
    HaaAllocationDict as HaaAllocationDict,
)
from options_lab.core.board_types import (
    HaaSummaryDict as HaaSummaryDict,
)
from options_lab.core.board_types import (
    JadeLizardClosedTradeDict as JadeLizardClosedTradeDict,
)
from options_lab.core.board_types import (
    JadeLizardSummaryDict as JadeLizardSummaryDict,
)
from options_lab.core.board_types import (
    JdbComparisonDict as JdbComparisonDict,
)
from options_lab.core.board_types import (
    JdbFeedPayloadDict as JdbFeedPayloadDict,
)
from options_lab.core.board_types import (
    JdbFeedPostDict as JdbFeedPostDict,
)
from options_lab.core.board_types import (
    JdbOverallSentimentDict as JdbOverallSentimentDict,
)
from options_lab.core.board_types import (
    JdbPostsStoreDict as JdbPostsStoreDict,
)
from options_lab.core.board_types import (
    JdbSyncResultDict as JdbSyncResultDict,
)
from options_lab.core.board_types import (
    MarkFilledResultDict as MarkFilledResultDict,
)
from options_lab.core.board_types import (
    ParsedJdbPostDict as ParsedJdbPostDict,
)
from options_lab.core.board_types import (
    PlaybookStepDict as PlaybookStepDict,
)
from options_lab.core.board_types import (
    PublicSocialConfigDict as PublicSocialConfigDict,
)
from options_lab.core.board_types import (
    RemoteFetchResultDict as RemoteFetchResultDict,
)
from options_lab.core.board_types import (
    RssPostItemDict as RssPostItemDict,
)
from options_lab.core.board_types import (
    SocialConfigDict as SocialConfigDict,
)
from options_lab.core.board_types import (
    StrategyBoardDict as StrategyBoardDict,
)
from options_lab.core.board_types import (
    StrategyBoardSettingsDict as StrategyBoardSettingsDict,
)
from options_lab.core.board_types import (
    StrategyCardDict as StrategyCardDict,
)
from options_lab.core.calibration_types import (
    StressScenarioDict as StressScenarioDict,
)

# ---------------------------------------------------------------------------
# Literal Domain Aliases
# ---------------------------------------------------------------------------

SleeveName = Literal["timeflies", "jdb", "mean_reversion", "jade_lizard", "vix_curl", "haa"]
StrategyId = Literal["jdb", "timeflies", "mean_reversion", "vix_curl", "jade_lizard", "haa"]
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
    raw: Mapping[str, Any]


# ---------------------------------------------------------------------------
# Valuation & Open-Position Mark-to-Market Schemas
# ---------------------------------------------------------------------------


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
    pricing_source: NotRequired[str]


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
    pricing_source: NotRequired[str]
    mark_as_of: NotRequired[str]


# Portfolio Ledger, Journal & Risk Exposure Schemas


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
    equity_base: NotRequired[float]
    base_currency: NotRequired[str]
    deposited_usd: NotRequired[float]
    deposit_usd: NotRequired[float]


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
    source: NotRequired[str]


class Pit38YearSummaryDict(TypedDict):
    year: str
    taxable_trades: int
    taxable_pnl_usd: float
    taxable_pnl_pln: float
    commissions_usd: float
    commissions_pln: float
    est_belka_tax_pln: float
    ike_taxfree_trades: int
    ike_taxfree_pnl_usd: float
    ike_taxfree_pnl_pln: float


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
    equity_curve_source: NotRequired[str]
    equity_curve_summary: NotRequired[dict[str, object]]
    closed_trades: list[ClosedTradeRowDict]
    tax_summary: NotRequired[dict[str, Pit38YearSummaryDict]]


class CategoryExposureDict(TypedDict):
    long_risk_usd: float
    short_risk_usd: float
    net_risk_usd: float
    count: int
    is_equity_beta: bool


class PositionCorrelationDict(TypedDict):
    symbol: str
    direction: str
    risk_usd: float
    corr_spy: float | None
    beta_spy: float | None
    max_peer_corr: float | None
    max_peer_symbol: str | None
    is_correlated: bool
    method: str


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
    correlation_method: NotRequired[str]
    position_correlations: NotRequired[list[PositionCorrelationDict]]
    beta_weighted_net_risk_usd: NotRequired[float]
    beta_weighted_direction: NotRequired[NetDirection]


class CorrelationCapCheckDict(TypedDict):
    would_breach: bool
    badge: str | None
    warning: str | None
    projected_risk_usd: NotRequired[float]
    projected_pct: NotRequired[float]
    cap_pct: NotRequired[float]
    corr_spy: NotRequired[float | None]
    beta_spy: NotRequired[float | None]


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
    event_risk: NotRequired["EventRiskDict"]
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
    profiles: list["ProfileConfigDict"]
    meta: DashboardMetaDict
    capital: dict[str, Any]
    macro: dict[str, Any]
    upcoming_macro_events: list["UpcomingMacroEventDict"]
    positions_summary: OpenPositionsSummaryDict
    directional_exposure: DirectionalExposureDict
    journal: PortfolioAnalyticsDict
    signals: list[SignalRecordDict]
    alerts: list[AlertEventDict]
    stale_cache_warnings: dict[str, str]
    discovery_universes: NotRequired[list["UniversePackDict"]]
    custom_tickers: NotRequired[list["CustomTickerDict"]]
    jdb_feed: NotRequired["JdbFeedPayloadDict"]
    active_watchlist: NotRequired[str]
    strategy_board: NotRequired["StrategyBoardDict"]
    stress_scenarios: NotRequired[list["StressScenarioDict"]]
    model_calibration: NotRequired["ModelCalibrationDict"]
    broker_status: NotRequired[Any]
    tws_status: NotRequired[Any]


# ---------------------------------------------------------------------------
# Account Profiles, Events & Execution Instrument Schemas
# ---------------------------------------------------------------------------


class ProfileConfigDict(TypedDict):
    name: NotRequired[str]
    is_default: NotRequired[bool]
    strategy_mode: NotRequired[str]
    account: float
    timeflies_capital: NotRequired[float]
    timeflies_bp: NotRequired[float]
    jdb_risk: float
    jdb_instrument: str
    jdb_watchlist: NotRequired[str]
    description: NotRequired[str]
    barbell_max_account_usd: NotRequired[float]
    enable_mean_reversion: NotRequired[bool]
    allow_large_barbell: NotRequired[bool]


class ProfilesFileDict(TypedDict):
    default_profile: NotRequired[str]
    barbell_max_account_usd: float
    profiles: dict[str, ProfileConfigDict]


class MacroCalendarStatusDict(TypedDict):
    expired: bool
    warning: str
    valid_until: NotRequired[str | None]


class UpcomingMacroEventDict(TypedDict):
    date: str
    type: str
    label: str
    days_away: int


class EarningsStatusDict(TypedDict):
    status: str
    date: str | None
    error: str | None


class EventRiskDict(TypedDict):
    has_warning: bool
    kind: str
    badge: str
    note: str
    days_away: NotRequired[int]


class CmeFuturesSpecDict(TypedDict):
    micro: str
    full: str
    ratio: int
    price_mult: float
    micro_pt_val: float
    micro_margin: float
    name: str


class FuturesProposalDict(TypedDict, total=False):
    supported: bool
    contract: str | None
    micro_symbol: str
    full_symbol: str
    ratio: int
    contract_name: str
    action: str
    fut_entry: float
    fut_stop: float
    fut_target: float
    stop_pts: float
    risk_per_micro_usd: float
    reward_per_micro_usd: float
    risk_per_full_usd: float
    reward_per_full_usd: float
    notional_per_micro_usd: float
    margin_per_micro_usd: float
    margin_per_full_usd: float
    full_pt_val: float
    micro_contracts: int
    full_contracts: int
    rem_micros: int
    fits_full_emini: bool
    emini_risk_usd: float
    emini_margin_usd: float
    emini_summary: str
    primary_future_instrument: str
    rr: float
    actual_risk_usd: float
    actual_margin_usd: float
    fits_1r: bool
    summary: str
    cake_cherry_note: str


class OptionSpreadProposalDict(TypedDict, total=False):
    supported: bool
    strategy: str
    spread_type: str
    legs_label: str
    long_strike: float
    short_strike: float
    width: float
    dte: int
    est_debit: float
    cost_per_contract_usd: float
    max_profit_per_contract_usd: float
    est_max_profit: float
    est_spread_rr: float
    breakeven: float
    contracts_for_1R: int
    exact_contracts_for_1R: float
    total_max_risk_usd: float
    contracts_1r: int
    cost_per_spread_usd: float
    max_loss_usd: float
    max_gain_usd: float
    iv_used_pct: float
    sizing_note: str
    summary: str
    note: str


class BrokerSpreadAuditDict(TypedDict, total=False):
    direction: str
    spread_type: str
    legs_label: str
    width: float
    net_debit_mid: float
    net_debit_nat: float
    max_profit_mid: float
    max_profit_nat: float
    rr_mid: float
    rr_nat: float
    breakeven_nat: float
    half_spread_pct: float
    contracts_1r: int
    total_cost_usd: float
    max_gain_usd: float
    passes_min_rr: bool
    verdict: str
    note: str


class JdbOriginalProposalDict(TypedDict, total=False):
    strategy: str
    action: str
    dte: int
    cake_shares: int
    cake_notional_usd: float
    cake_risk_usd: float
    cake_notional_capped: bool
    full_linear_shares: int
    full_linear_notional_usd: float
    full_linear_risk_usd: float
    linear_rr: float
    passes_5x_staged: bool
    recommended_vehicle: str
    verdict_badge: str
    strikes: dict[str, float]
    est_asks: dict[str, float]
    ladder_label: str
    ladder_cost_1set_usd: float
    ladder_sets_for_cherry: int
    cherry_budget_usd: float
    actual_cherry_cost_usd: float
    staged_rr_at_target: float
    tail_rr_plus20pct: float
    cake_label: str
    cherry_sizing_note: str
    summary: str


# ---------------------------------------------------------------------------
# Global Discovery & Exchange Schemas
# ---------------------------------------------------------------------------


class ExchangeInfoDict(TypedDict):
    exchange: str
    quote_ccy: str
    display_ccy: str
    price_divisor: float
    is_us: bool
    linear_shares_preferred: bool


class UniversePackDict(TypedDict):
    id: str
    label: str
    path: str
    count: int
    exists: bool


class CustomTickerDict(TypedDict):
    symbol: str
    category: str
    notes: str
    added_at: str


class YahooSearchResultDict(TypedDict):
    symbol: str
    name: str
    exchange: str
    quote_type: NotRequired[str]
    sector: NotRequired[str]
    currency: NotRequired[str]


class SecularSignalDict(TypedDict):
    status: str
    score: int
    summary: str
    stop_price: NotRequired[float]
    target_price: NotRequired[float]
    dist_52w_pct: NotRequired[float]
    ret_1y_pct: NotRequired[float]
    ret_6m_pct: NotRequired[float]
    ext_ma200: NotRequired[float | None]
    high_52w: NotRequired[float]
    low_52w: NotRequired[float]
    w_ema20: NotRequired[float | None]
    w_ema50: NotRequired[float | None]
    w_sma200: NotRequired[float | None]


class DiscoveryCountsDict(TypedDict):
    opportunities: int
    secular_leaders: int
    jdb_setups: int
    rsi2_ibs_entries: int


class DiscoveryItemDict(TypedDict):
    symbol: str
    category: str
    notes: str
    exchange: str
    quote_ccy: str
    display_ccy: str
    as_of: str
    close: float
    close_display: float
    score: int
    primary_opportunity: str
    direction: str
    badges: list[str]
    entry_price: float
    stop_price: float
    target_price: float
    ret_1y_pct: float
    ret_6m_pct: float
    dist_52w_pct: float
    ext_ma200: float | None
    rsi2: float
    ibs: float
    above_daily_sma200: bool
    vehicle: str
    shares_1r: int
    execution_ticket: str
    summary: str


class DiscoveryReportDict(TypedDict):
    generated_at: str
    universe: str
    account_size: float
    scanned_count: int
    total_candidates: int
    screener_added: int
    error_count: int
    errors: dict[str, str]
    counts: DiscoveryCountsDict
    opportunities: list[DiscoveryItemDict]
    all_results_count: int



class ApiResponseDict(TypedDict, total=False):
    ok: bool
    error: str
    result: Any
    state: DashboardSnapshotDict
    audit: Any
    item: Any
    report: Any
    watchlist: list[CustomTickerDict]
    tickers: list[CustomTickerDict]
    post: JdbFeedPostDict
    config: PublicSocialConfigDict
    acknowledged: int
    feed: JdbFeedPayloadDict
    chart: Any
    results: list[YahooSearchResultDict]
    broker_status: Any
    tws_status: Any
    chain: Any
    mtm: Any
    diff: Any


