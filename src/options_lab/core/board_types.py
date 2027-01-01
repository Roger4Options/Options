"""TypedDict schemas for @JDB social feed, web controller actions, HAA/Jade Lizard, and Strategy Board."""

from __future__ import annotations

from typing import Any, TypedDict

# ---------------------------------------------------------------------------
# @JDB_trading Social Feed Schemas
# ---------------------------------------------------------------------------


class SocialConfigDict(TypedDict, total=False):
    handle: str
    rss_feed_url: str
    x_bearer_token: str
    auto_add_to_watchlist: bool
    max_posts: int
    poll_interval_minutes: int


class PublicSocialConfigDict(TypedDict):
    handle: str
    rss_feed_url: str
    has_x_token: bool
    auto_add_to_watchlist: bool
    active_source: str


class RssPostItemDict(TypedDict):
    post_id: str
    posted_at: str
    url: str
    text: str
    source: str


class ParsedJdbPostDict(TypedDict):
    clean_text: str
    tickers: list[str]
    sentiment: str
    sentiment_score: int
    direction: str
    post_kind: str
    setup_hints: list[str]
    levels: dict[str, float | None]


class JdbComparisonDict(TypedDict, total=False):
    symbol: str
    change_type: str
    change_note: str
    jdb_direction: str
    jdb_sentiment: str | None
    jdb_setup_hints: list[str]
    jdb_levels: dict[str, float | None]
    engine_primary: str
    engine_direction: str
    engine_score: int
    engine_close: float | None
    engine_ccy: str
    engine_exchange: str
    engine_trigger: float | None
    engine_stop: float | None
    engine_target: float | None
    engine_rr: float | None
    engine_ticket: str
    engine_summary: str
    in_active_radar: bool
    in_watchlist: bool
    verdict: str
    verdict_note: str
    posted_at: str
    post_id: str


class JdbFeedPostDict(TypedDict):
    post_id: str
    handle: str
    posted_at: str
    ingested_at: str
    source: str
    url: str
    text: str
    tickers: list[str]
    sentiment: str
    sentiment_score: int
    direction: str
    post_kind: str
    setup_hints: list[str]
    levels: dict[str, float | None]
    comparisons: list[JdbComparisonDict]
    auto_added: list[str]


class JdbPostsStoreDict(TypedDict):
    updated_at: str
    last_sync_at: str
    last_sync_note: str
    posts: list[JdbFeedPostDict]


class JdbOverallSentimentDict(TypedDict):
    label: str
    avg_score: float
    sample_size: int


class JdbFeedPayloadDict(TypedDict):
    config: PublicSocialConfigDict
    last_sync_at: str
    last_sync_note: str
    post_count: int
    overall_sentiment: JdbOverallSentimentDict
    ticker_summary: list[JdbComparisonDict]
    posts: list[JdbFeedPostDict]


class RemoteFetchResultDict(TypedDict):
    ok: bool
    source: str
    posts: list[RssPostItemDict]
    note: str


class JdbSyncResultDict(TypedDict):
    ok: bool
    source: str | None
    note: str
    new_count: int
    new_posts: list[JdbFeedPostDict]


# ---------------------------------------------------------------------------
# Web Controller Action Schemas
# ---------------------------------------------------------------------------


class MarkFilledResultDict(TypedDict):
    position_id: str
    signal_key: str
    status: str


class DismissSignalResultDict(TypedDict):
    signal_key: str
    status: str


class ClosePositionResultDict(TypedDict):
    position_id: str
    realized_pnl_usd: float | None


# ---------------------------------------------------------------------------
# HAA & Jade Lizard Strategy Schemas
# ---------------------------------------------------------------------------


class HaaAllocationDict(TypedDict, total=False):
    regime: str
    is_defensive: bool
    canary_scores_pct: dict[str, float]
    offensive_scores_pct: dict[str, float]
    defensive_scores_pct: dict[str, float]
    safe_harbor: str
    weights: dict[str, float]


class HaaSummaryDict(TypedDict, total=False):
    strategy: str
    preset: str
    period: str
    months: int
    rebalances: int
    win_rate_pct: float
    profit_factor: float | None
    total_return_pct: float
    cagr_pct: float
    max_dd_pct: float
    sharpe: float
    calmar: float
    defensive_pct: float
    green_years: str
    yearly_returns_pct: dict[str, float]
    total_costs_usd: float
    initial_capital: float
    final_equity_usd: float
    final_equity: float
    latest_allocation: HaaAllocationDict
    as_of: str


class JadeLizardClosedTradeDict(TypedDict):
    entry_date: str
    exit_date: str
    hold_days: int
    lots: int
    bpr_usd: float
    pnl_usd: float
    roc_pct: float
    exit_reason: str


class JadeLizardSummaryDict(TypedDict, total=False):
    strategy: str
    preset: str
    symbol: str
    period: str
    filters: dict[str, object]
    trades: int
    wins: int
    losses: int
    win_rate_pct: float
    profit_factor: float | None
    total_return_pct: float
    cagr_pct: float
    max_dd_pct: float
    sharpe: float
    initial_capital: float
    final_equity_usd: float
    final_equity: float
    total_costs_usd: float
    avg_credit_usd: float
    avg_pnl_usd: float
    avg_hold_days: float
    upside_risk_free_pct: float
    exit_breakdown: dict[str, int]
    skipped: dict[str, int]


# ---------------------------------------------------------------------------
# Unified 6-Strategy Assessment Board Schemas
# ---------------------------------------------------------------------------


class StrategyBoardSettingsDict(TypedDict):
    haa_preset: str
    haa_ibkr_usd: float
    haa_ibkr_deposit_usd: float
    haa_ike_pln: float
    haa_ike_deposit_pln: float
    usd_pln_rate: float
    jl_preset: str
    jl_symbol: str


class PlaybookStepDict(TypedDict):
    kind: str
    label: str
    detail: str
    priority: str


class StrategyCardDict(TypedDict):
    id: str
    name: str
    cadence: str
    status: str
    tone: str
    badge: str
    headline: str
    subline: str
    action_needed: bool
    detail_kind: str
    details: dict[str, Any]


class StrategyBoardDict(TypedDict):
    generated_at: str
    as_of: str
    playbook_headline: str
    playbook_steps: list[PlaybookStepDict]
    action_count: int
    settings: StrategyBoardSettingsDict
    cards: list[StrategyCardDict]
