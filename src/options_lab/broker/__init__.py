"""Read-only IBKR broker integration (Flex XML portfolio sync and IB Gateway / TWS live option chains)."""

from options_lab.broker.ibkr_flex import IBKRFlexAdapter, parse_flex_statement_xml
from options_lab.broker.ibkr_tws import (
    IBKRTWSAdapter,
    IBKRTWSConfig,
    is_ib_async_installed,
    parse_tws_option_ticker,
    validate_loopback_host,
    validate_tws_port,
)
from options_lab.broker.protocol import BrokerAdapter, NullBrokerAdapter, mask_account_id
from options_lab.broker.quote_chain import (
    build_jade_lizard_legs,
    build_jdb_spread_legs,
    build_vix_curl_b1_legs,
    default_jdb_expiry,
    estimate_legs_black_scholes,
    parse_timeflies_combo_legs,
    quote_option_chain,
)
from options_lab.broker.reconcile import apply_flex_reconciliation, preview_flex_reconciliation
from options_lab.broker.types import (
    BrokerCashBalanceDict,
    BrokerPositionDict,
    BrokerSnapshotDict,
    BrokerStatusDict,
    BrokerTradeDict,
    LiveChainQuoteResultDict,
    LiveOptionQuoteDict,
    OptionLegRequestDict,
    ReconcileDiffDict,
    TWSStatusDict,
)

__all__ = [
    "BrokerAdapter",
    "BrokerCashBalanceDict",
    "BrokerPositionDict",
    "BrokerSnapshotDict",
    "BrokerStatusDict",
    "BrokerTradeDict",
    "IBKRFlexAdapter",
    "IBKRTWSAdapter",
    "IBKRTWSConfig",
    "LiveChainQuoteResultDict",
    "LiveOptionQuoteDict",
    "NullBrokerAdapter",
    "OptionLegRequestDict",
    "ReconcileDiffDict",
    "TWSStatusDict",
    "apply_flex_reconciliation",
    "build_jade_lizard_legs",
    "build_jdb_spread_legs",
    "build_vix_curl_b1_legs",
    "default_jdb_expiry",
    "estimate_legs_black_scholes",
    "is_ib_async_installed",
    "mask_account_id",
    "parse_flex_statement_xml",
    "parse_timeflies_combo_legs",
    "parse_tws_option_ticker",
    "preview_flex_reconciliation",
    "quote_option_chain",
    "validate_loopback_host",
    "validate_tws_port",
]
