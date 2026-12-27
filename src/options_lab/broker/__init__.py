"""Broker integration package (Level 2A: read-only, zero-dependency IBKR Flex sync)."""

from options_lab.broker.ibkr_flex import IBKRFlexAdapter, parse_flex_statement_xml
from options_lab.broker.protocol import BrokerAdapter, NullBrokerAdapter, mask_account_id
from options_lab.broker.reconcile import apply_flex_reconciliation, preview_flex_reconciliation
from options_lab.broker.types import (
    BrokerCashBalanceDict,
    BrokerPositionDict,
    BrokerSnapshotDict,
    BrokerStatusDict,
    BrokerTradeDict,
    ReconcileDiffDict,
)

__all__ = [
    "BrokerAdapter",
    "BrokerCashBalanceDict",
    "BrokerPositionDict",
    "BrokerSnapshotDict",
    "BrokerStatusDict",
    "BrokerTradeDict",
    "IBKRFlexAdapter",
    "NullBrokerAdapter",
    "ReconcileDiffDict",
    "apply_flex_reconciliation",
    "mask_account_id",
    "parse_flex_statement_xml",
    "preview_flex_reconciliation",
]
