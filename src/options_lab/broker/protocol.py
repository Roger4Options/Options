"""Read-only BrokerAdapter protocol, account masking, and offline NullBrokerAdapter fallback."""

from __future__ import annotations

import datetime as dt
import re
from typing import Protocol, runtime_checkable

from options_lab.broker.types import BrokerSnapshotDict, BrokerStatusDict


def mask_account_id(raw_id: str) -> str:
    """Mask raw broker account identifiers (e.g. 'U1234567' -> 'U***567', 'DU987654' -> 'DU***654')."""
    s = re.sub(r"[^A-Za-z0-9]", "", str(raw_id or "").strip())
    if not s:
        return ""
    if len(s) <= 4:
        return "***"
    prefix_match = re.match(r"^([A-Za-z]{1,2})", s)
    prefix = prefix_match.group(1) if prefix_match else s[:1]
    return f"{prefix}***{s[-3:]}"


@runtime_checkable
class BrokerAdapter(Protocol):
    """Read-only broker adapter contract (portfolio snapshots & status; zero order-submission methods)."""

    @property
    def name(self) -> str: ...

    @property
    def read_only(self) -> bool: ...

    @property
    def is_configured(self) -> bool: ...

    def get_status(self) -> BrokerStatusDict: ...

    def fetch_snapshot(self) -> BrokerSnapshotDict: ...


class NullBrokerAdapter:
    """Zero-dependency offline fallback used when no broker credentials are configured."""

    @property
    def name(self) -> str:
        return "none"

    @property
    def read_only(self) -> bool:
        return True

    @property
    def is_configured(self) -> bool:
        return False

    def get_status(self) -> BrokerStatusDict:
        return {
            "configured": False,
            "adapter": "none",
            "read_only": True,
            "masked_account_id": "",
            "last_sync_at": "never",
            "base_currency": "USD",
            "net_liquidation_base": 0.0,
            "net_liquidation_usd": 0.0,
            "usd_to_base_fx": 1.0,
            "cash_balances": [],
            "missing_env_vars": ["IBKR_FLEX_TOKEN", "IBKR_FLEX_QUERY_ID"],
        }

    def fetch_snapshot(self) -> BrokerSnapshotDict:
        return {
            "adapter": "none",
            "connected": False,
            "read_only": True,
            "masked_account_id": "",
            "base_currency": "USD",
            "as_of": dt.date.today().isoformat(),
            "fetched_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
            "net_liquidation_base": 0.0,
            "net_liquidation_usd": 0.0,
            "usd_to_base_fx": 1.0,
            "cash_balances": [],
            "positions": [],
            "closed_trades": [],
            "warnings": ["Broker not configured. Set IBKR_FLEX_TOKEN and IBKR_FLEX_QUERY_ID in environment."],
        }
