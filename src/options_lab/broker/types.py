"""Strict TypedDict schemas for Level 2A read-only broker sync & portfolio reconciliation."""

from __future__ import annotations

from typing import Literal, NotRequired, TypedDict

from options_lab.core.types import Direction, SleeveName

BrokerSource = Literal["manual", "ibkr_flex", "ike_external"]


class BrokerCashBalanceDict(TypedDict):
    currency: str
    ending_cash: float
    ending_settled_cash: float
    fx_rate_to_base: float
    value_in_base: float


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
