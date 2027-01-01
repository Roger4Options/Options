"""Strict TypedDict schemas for read-only IBKR Flex sync, portfolio reconciliation, and live option chains."""

from __future__ import annotations

from typing import Literal, NotRequired, TypedDict

from options_lab.core.types import Direction, SleeveName

BrokerSource = Literal["manual", "ibkr_flex", "ike_external"]
TWSAccountMode = Literal["PAPER", "LIVE", "OFFLINE"]
PricingSource = Literal["ibkr_live", "ibkr_delayed", "bs_estimate"]


class BrokerCashBalanceDict(TypedDict):
    currency: str
    ending_cash: float
    ending_settled_cash: float
    fx_rate_to_base: float
    value_in_base: float


class BrokerNavPointDict(TypedDict):
    date: str
    nlv_base: float
    nlv_usd: float
    base_currency: str
    net_deposit_base: NotRequired[float]
    net_deposit_usd: NotRequired[float]


class BrokerNavSummaryDict(TypedDict):
    from_date: str
    to_date: str
    base_currency: str
    starting_base: float
    starting_usd: float
    ending_base: float
    ending_usd: float
    net_deposits_base: float
    net_deposits_usd: float
    value_change_base: float
    value_change_usd: float
    value_change_pct: float | None
    has_deposit_data: bool
    has_daily_deposits: bool
    mtm_base: NotRequired[float]
    fx_translation_base: NotRequired[float]


class BrokerPositionDict(TypedDict):
    broker_ref: str
    symbol: str
    asset_class: str
    description: str
    currency: str
    qty: int
    direction: Direction
    mark_price: float
    cost_basis_price: float
    cost_basis_money: float
    position_value: float
    position_value_base: float
    position_value_usd: float
    cost_basis_usd: float
    unrealized_pnl_base: float
    unrealized_pnl_usd: float
    fx_rate_to_base: float
    expiry: str
    open_date: str
    has_cost_basis: bool
    has_unrealized_pnl: bool
    strike: float | None
    put_call: str
    multiplier: float
    inferred_sleeve: SleeveName
    instrument: str


class BrokerTradeDict(TypedDict):
    broker_ref: str
    trade_id: str
    symbol: str
    asset_class: str
    description: str
    currency: str
    trade_date: str
    buy_sell: str
    open_close: str
    qty: int
    trade_price: float
    proceeds: float
    proceeds_usd: float
    commission_base: float
    commission_usd: float
    realized_pnl_base: float
    realized_pnl_usd: float
    fx_rate_to_base: float
    inferred_sleeve: SleeveName
    instrument: str
    entry_date: NotRequired[str]
    entry_cost_usd: NotRequired[float]


class BrokerSnapshotDict(TypedDict):
    adapter: str
    connected: bool
    read_only: bool
    masked_account_id: str
    base_currency: str
    as_of: str
    fetched_at: str
    net_liquidation_base: float
    net_liquidation_usd: float
    usd_to_base_fx: float
    cash_balances: list[BrokerCashBalanceDict]
    positions: list[BrokerPositionDict]
    closed_trades: list[BrokerTradeDict]
    warnings: list[str]
    nav_history: NotRequired[list[BrokerNavPointDict]]
    nav_summary: NotRequired[BrokerNavSummaryDict]


class BrokerStatusDict(TypedDict):
    configured: bool
    adapter: str
    read_only: bool
    masked_account_id: str
    last_sync_at: str
    base_currency: str
    net_liquidation_base: float
    net_liquidation_usd: float
    usd_to_base_fx: float
    cash_balances: list[BrokerCashBalanceDict]
    missing_env_vars: list[str]
    is_stale: NotRequired[bool]
    age_hours: NotRequired[float | None]
    pending_changes_count: NotRequired[int]


class ReconcileItemDict(TypedDict):
    action: Literal["add_open", "update_open", "close_open", "add_closed"]
    symbol: str
    sleeve: SleeveName
    instrument: str
    qty: int
    broker_ref: str
    detail: str
    pnl_usd: NotRequired[float | None]


class ReconcileDiffDict(TypedDict):
    masked_account_id: str
    as_of: str
    base_currency: str
    net_liquidation_base: float
    ibkr_usd_total_est: float
    usd_to_base_fx: NotRequired[float]
    cash_balances: list[BrokerCashBalanceDict]
    new_open_positions: list[ReconcileItemDict]
    updated_open_positions: list[ReconcileItemDict]
    closed_open_positions: list[ReconcileItemDict]
    new_closed_trades: list[ReconcileItemDict]
    preserved_manual_or_ike_count: int
    warnings: list[str]
    applied: bool
    updated_haa_ibkr_usd: NotRequired[bool]
    updated_usd_pln_rate: NotRequired[bool]


class TWSStatusDict(TypedDict):
    installed: bool
    configured: bool
    connected: bool
    read_only: bool
    host: str
    port: int
    client_id: int
    account_mode: TWSAccountMode
    masked_account_id: str
    market_data_type: int
    last_check_at: str
    live_read_allowed: bool
    error: NotRequired[str]
    hint: NotRequired[str]


class OptionLegRequestDict(TypedDict):
    symbol: str
    expiry: str
    strike: float
    right: Literal["C", "P"]
    action: Literal["BUY", "SELL"]
    qty: int
    label: NotRequired[str]
    sec_type: NotRequired[Literal["OPT", "FUT", "STK"]]
    exchange: NotRequired[str]


class LiveOptionQuoteDict(TypedDict):
    symbol: str
    con_id: int
    expiry: str
    strike: float
    right: Literal["C", "P"]
    action: Literal["BUY", "SELL"]
    qty: int
    label: str
    bid: float | None
    ask: float | None
    mid: float | None
    last: float | None
    iv_pct: float | None
    delta: float | None
    gamma: float | None
    theta: float | None
    vega: float | None
    open_interest: int | None
    volume: int | None
    half_spread_pct: float | None
    liquidity_ok: bool
    oi_ok: bool
    pricing_source: PricingSource
    warnings: list[str]


class LiveNetGreeksDict(TypedDict):
    delta: float | None
    gamma: float | None
    theta: float | None
    vega: float | None


class LiveChainQuoteResultDict(TypedDict):
    connected: bool
    read_only: bool
    account_mode: TWSAccountMode
    pricing_source: PricingSource
    symbol: str
    strategy: str
    underlying_spot: float | None
    as_of: str
    legs: list[LiveOptionQuoteDict]
    net_mid: float
    net_worst: float
    price_kind: Literal["debit", "credit"]
    net_greeks: LiveNetGreeksDict
    max_half_spread_pct: float
    min_open_interest: int | None
    liquidity_ok: bool
    oi_ok: bool
    strategy_checks: dict[str, object]
    warnings: list[str]


class LiveOpenMtmEntryDict(TypedDict):
    position_id: str
    symbol: str
    mark_value_usd: float
    unrealized_pnl_usd: float
    pricing_source: PricingSource
    as_of: str
    net_mid_pts: float
    legs_quoted: int
    legs_total: int
    max_half_spread_pct: float | None


class LiveOpenMtmResultDict(TypedDict):
    connected: bool
    account_mode: TWSAccountMode
    pricing_source: PricingSource
    as_of: str
    marked_count: int
    eligible_count: int
    marks: dict[str, LiveOpenMtmEntryDict]
    skipped_ids: list[str]
    warnings: list[str]
