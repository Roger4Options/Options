"""Read-only IBKR Flex & IB Gateway/TWS service extracted from SignalAppController."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from options_lab.app.watcher import reconcile_filled_signals_with_positions
from options_lab.broker.ibkr_flex import IBKRFlexAdapter
from options_lab.broker.reconcile import apply_flex_reconciliation, preview_flex_reconciliation
from options_lab.broker.tws_controller import (
    get_flex_broker_status,
    get_tws_status,
    probe_tws_connection,
    quote_broker_chain,
    refresh_open_positions_mtm,
    save_flex_sync_meta,
)
from options_lab.broker.types import (
    BrokerStatusDict,
    LiveChainQuoteResultDict,
    LiveOpenMtmResultDict,
    ReconcileDiffDict,
    TWSStatusDict,
)
from options_lab.core.profiles import extract_broker_nlv_usd, resolve_effective_capital
from options_lab.portfolio.positions import load_positions

if TYPE_CHECKING:
    from options_lab.app.web import SignalAppController

logger = logging.getLogger(__name__)


class BrokerService:
    """Coordinates read-only IBKR Flex reconciliation and IB Gateway/TWS live quote operations."""

    def __init__(self, ctrl: SignalAppController) -> None:
        self._ctrl = ctrl

    def get_broker_status(self) -> BrokerStatusDict:
        """Return read-only broker status (masked account + multi-currency cash; zero secrets)."""
        return get_flex_broker_status(self._ctrl)

    def preview_broker_sync(self) -> ReconcileDiffDict:
        """Fetch read-only IBKR Flex snapshot and return non-destructive diff preview (zero writes)."""
        c = self._ctrl
        with c._op_lock:
            if isinstance(c.broker, IBKRFlexAdapter):
                c.broker.fallback_usd_pln = c._configured_usd_pln()
            snapshot = c.broker.fetch_snapshot()
            positions = load_positions(c.positions_path)
            diff = preview_flex_reconciliation(snapshot, positions, cache_dir=c.cache_dir)
            c._broker_pending_changes = (
                len(diff["new_open_positions"])
                + len(diff["updated_open_positions"])
                + len(diff["closed_open_positions"])
                + len(diff["new_closed_trades"])
            )
            return diff

    def start_broker_startup_check(self) -> None:
        """Non-destructively peek at IBKR Flex in a background daemon thread."""
        if not self._ctrl.broker.is_configured:
            return

        def _bg_peek() -> None:
            try:
                self.preview_broker_sync()
            except (OSError, RuntimeError, ValueError):
                logger.debug("Non-destructive IBKR Flex startup peek skipped", exc_info=True)

        threading.Thread(target=_bg_peek, name="options-lab-flex-peek", daemon=True).start()

    def apply_broker_sync(
        self,
        *,
        update_haa_ibkr: bool = False,
        update_usd_pln: bool = False,
    ) -> ReconcileDiffDict:
        """Fetch read-only IBKR Flex snapshot, reconcile positions atomically, and save masked metadata."""
        c = self._ctrl
        with c._op_lock:
            if isinstance(c.broker, IBKRFlexAdapter):
                c.broker.fallback_usd_pln = c._configured_usd_pln()
            snapshot = c.broker.fetch_snapshot()
            diff = apply_flex_reconciliation(c.positions_path, snapshot, cache_dir=c.cache_dir)
            reconcile_filled_signals_with_positions(c.db, c.active_profile, load_positions(c.positions_path))
            c._broker_pending_changes = 0
            save_flex_sync_meta(c, snapshot)
            raw_cap_str = c.db.get_meta("capital_summary_json") or "{}"
            try:
                raw_cap = json.loads(raw_cap_str)
            except (ValueError, TypeError):
                raw_cap = {}
            if isinstance(raw_cap, dict) and raw_cap:
                eff_cap = resolve_effective_capital(raw_cap, extract_broker_nlv_usd(c.db.get_all_meta()))
                c.db.set_meta("capital_summary_json", json.dumps(eff_cap, allow_nan=False))

            board_updates: dict[str, float] = {}
            if update_haa_ibkr and diff["ibkr_usd_total_est"] > 0:
                board_updates["haa_ibkr_usd"] = diff["ibkr_usd_total_est"]
            fx_live = float(snapshot.get("usd_to_base_fx") or 0.0)
            if update_usd_pln and snapshot["base_currency"] == "PLN" and 1.01 < fx_live <= 20.0:
                board_updates["usd_pln_rate"] = round(fx_live, 4)
            if board_updates:
                c.update_strategy_board_settings(board_updates)
            diff["updated_haa_ibkr_usd"] = "haa_ibkr_usd" in board_updates
            diff["updated_usd_pln_rate"] = "usd_pln_rate" in board_updates

            c.db.add_alert(
                "INFO",
                f"BROKER:{snapshot['masked_account_id'] or 'IBKR'}",
                "IBKR",
                "BROKER_SYNC",
                f"IBKR FLEX SYNC ({snapshot['masked_account_id']}): +{len(diff['new_open_positions'])} open, +{len(diff['new_closed_trades'])} closed",
                f"Read-only Flex sync completed ({diff['preserved_manual_or_ike_count']} manual/IKE positions preserved untouched).",
            )
            return diff

    def get_tws_status(self) -> TWSStatusDict:
        return get_tws_status(self._ctrl)

    def probe_tws_connection(self, body: Mapping[str, Any]) -> TWSStatusDict:
        with self._ctrl._tws_lock:
            return probe_tws_connection(self._ctrl, body)

    def quote_broker_chain(self, body: Mapping[str, Any]) -> LiveChainQuoteResultDict:
        with self._ctrl._tws_lock:
            return quote_broker_chain(self._ctrl, body)

    def refresh_open_positions_mtm(self) -> LiveOpenMtmResultDict:
        with self._ctrl._tws_lock:
            return refresh_open_positions_mtm(self._ctrl)
