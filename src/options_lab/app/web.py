"""Local Signal-to-Entry Web Application & Background Intraday Watcher (pure Python stdlib)."""

from __future__ import annotations

import json
import logging
import math
import threading
import time
import webbrowser
from collections.abc import Mapping
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

from options_lab.app.broker_service import BrokerService
from options_lab.app.db import SignalDB
from options_lab.app.http_router import (
    ALLOWED_LOCAL_HOSTS as ALLOWED_LOCAL_HOSTS,
)
from options_lab.app.http_router import (
    STATIC_DIR as STATIC_DIR,
)
from options_lab.app.http_router import (
    _is_allowed_local_host as _is_allowed_local_host,
)
from options_lab.app.http_router import (
    _is_allowed_local_origin as _is_allowed_local_origin,
)
from options_lab.app.http_router import (
    _make_handler as _make_handler,
)
from options_lab.app.market_feed import is_us_market_hours
from options_lab.app.notifier import AlertNotifier, load_alert_config
from options_lab.app.portfolio_service import (
    VALID_POSITION_INSTRUMENTS as _VALID_POSITION_INSTRUMENTS,
)
from options_lab.app.portfolio_service import (
    PortfolioService,
)
from options_lab.app.portfolio_service import (
    finite_float as _finite_float,
)
from options_lab.app.scheduler import maybe_run_scheduled_jobs, send_weekly_digest
from options_lab.app.signal_service import (
    SignalService,
)
from options_lab.app.signal_service import (
    validate_watchlist_path as _validate_watchlist_path,
)
from options_lab.broker.ibkr_flex import IBKRFlexAdapter
from options_lab.broker.ibkr_tws import IBKRTWSAdapter
from options_lab.broker.protocol import BrokerAdapter
from options_lab.broker.types import (
    BrokerStatusDict,
    LiveChainQuoteResultDict,
    LiveOpenMtmResultDict,
    ReconcileDiffDict,
    TWSStatusDict,
)
from options_lab.core.paths import resolve_user_data_dir
from options_lab.core.profiles import extract_broker_nlv_usd
from options_lab.core.types import (
    ClosePositionResultDict,
    CustomTickerDict,
    DashboardSnapshotDict,
    DiscoveryItemDict,
    DiscoveryReportDict,
    DismissSignalResultDict,
    FastTickResultDict,
    JdbFeedPostDict,
    JdbPostsStoreDict,
    JdbSyncResultDict,
    MarkFilledResultDict,
    PublicSocialConfigDict,
    StrategyBoardDict,
    YahooSearchResultDict,
)

logger = logging.getLogger(__name__)

# Re-export helpers for direct unit-test imports
__all__ = [
    "ALLOWED_LOCAL_HOSTS",
    "STATIC_DIR",
    "SignalAppController",
    "_VALID_POSITION_INSTRUMENTS",
    "_finite_float",
    "_is_allowed_local_host",
    "_is_allowed_local_origin",
    "_make_handler",
    "_validate_watchlist_path",
    "run_headless_watcher",
    "run_web_app",
]


class SignalAppController:
    """Thin coordinator facade delegating to `SignalService`, `BrokerService`, and `PortfolioService`."""

    def __init__(
        self,
        root_dir: Path,
        profile_name: str | None = None,
        poll_interval_sec: int = 300,
        market_hours_only: bool = True,
        db_path: Path | None = None,
        positions_path: Path | None = None,
        profile_override: Mapping[str, Any] | None = None,
        alerts_cfg_path: Path | None = None,
        cache_dir: Path | None = None,
    ) -> None:
        self.root_dir = root_dir
        data_dir = resolve_user_data_dir(root_dir)
        self.profiles_path = root_dir / "config" / "profiles.json"
        self.alerts_cfg_path = alerts_cfg_path if alerts_cfg_path is not None else (root_dir / "config" / "alerts.json")
        self.cache_dir = cache_dir if cache_dir is not None else (data_dir / "cache")
        self.positions_path = positions_path or (data_dir / "positions.json")
        self.custom_tickers_path = self.positions_path.parent / "custom_tickers.json"
        self.db = SignalDB(db_path or (data_dir / "signals.db"))
        self.notifier = AlertNotifier(load_alert_config(self.alerts_cfg_path))
        self.broker: BrokerAdapter = IBKRFlexAdapter()
        self.tws: IBKRTWSAdapter = IBKRTWSAdapter()
        self.poll_interval_sec = max(30, poll_interval_sec)
        self.market_hours_only = market_hours_only
        self.profile_override = profile_override
        if self.profile_override is None:
            saved_ov = self.db.get_meta("profile_override_json")
            if saved_ov:
                try:
                    parsed_ov = json.loads(saved_ov)
                    if isinstance(parsed_ov, dict) and parsed_ov.get("name"):
                        self.profile_override = parsed_ov
                except (ValueError, TypeError):
                    logger.warning("Ignoring malformed profile_override_json in app_meta")
        self._op_lock = threading.RLock()
        self._tws_lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._broker_pending_changes: int = 0

        saved_active = self.db.get_meta("active_profile")
        default_name = (profile_override.get("name") if profile_override else None) or profile_name or saved_active or "small_20k"
        self.active_profile = str(default_name)
        self.db.set_meta("active_profile", self.active_profile)
        self.db.set_meta("poll_interval_sec", str(self.poll_interval_sec))

        self.signals_svc = SignalService(self)
        self.broker_svc = BrokerService(self)
        self.portfolio_svc = PortfolioService(self)

    def _configured_usd_pln(self) -> float:
        raw = self.db.get_meta("strategy_board_settings_json") or "{}"
        try:
            cfg = json.loads(raw)
        except (ValueError, TypeError):
            cfg = {}
        if isinstance(cfg, dict):
            try:
                fx = float(cfg.get("usd_pln_rate") or 4.0)
                if math.isfinite(fx) and 1.0 <= fx <= 20.0:
                    return fx
            except (ValueError, TypeError):
                pass
        return 4.0

    def _active_account_usd(self) -> float:
        if self.profile_override is None:
            nlv = extract_broker_nlv_usd(self.db.get_all_meta())
            if nlv > 0.0:
                return nlv
        cap_raw = self.db.get_meta("capital_summary_json") or "{}"
        try:
            cap = json.loads(cap_raw)
        except (ValueError, TypeError):
            cap = {}
        return float(cap.get("total_account_usd") or 20_000.0) if isinstance(cap, dict) else 20_000.0

    # ── Signal, Discovery & Feed Service Delegation ─────────────────────────
    def sync_now(self, profile_name: str | None = None, refresh_cache: bool = False) -> dict[str, object]:
        return self.signals_svc.sync_now(profile_name=profile_name, refresh_cache=refresh_cache)

    def sync_custom(self, body: Mapping[str, Any]) -> dict[str, object]:
        return self.signals_svc.sync_custom(body)

    def poll_now(self, market_closed_tag: bool | None = None) -> FastTickResultDict:
        return self.signals_svc.poll_now(market_closed_tag=market_closed_tag)

    def get_signal_chart(self, signal_key: str) -> dict[str, Any]:
        return self.signals_svc.get_signal_chart(signal_key)

    def get_position_chart(self, pos_id: str) -> dict[str, Any]:
        return self.signals_svc.get_position_chart(pos_id)

    def get_state(self) -> DashboardSnapshotDict:
        return self.signals_svc.get_state()

    def jdb_feed_ingest(self, body: Mapping[str, Any]) -> JdbFeedPostDict:
        return self.signals_svc.jdb_feed_ingest(body)

    def jdb_feed_sync(self) -> JdbSyncResultDict:
        return self.signals_svc.jdb_feed_sync()

    def jdb_feed_config(self, body: Mapping[str, Any]) -> PublicSocialConfigDict:
        return self.signals_svc.jdb_feed_config(body)

    def jdb_feed_delete(self, post_id: str) -> JdbPostsStoreDict:
        return self.signals_svc.jdb_feed_delete(post_id)

    def discovery_search(self, query: str) -> list[YahooSearchResultDict]:
        return self.signals_svc.discovery_search(query)

    def discovery_inspect_symbol(self, symbol: str, refresh_cache: bool = False) -> DiscoveryItemDict:
        return self.signals_svc.discovery_inspect_symbol(symbol, refresh_cache=refresh_cache)

    def discovery_scan(self, body: Mapping[str, Any]) -> DiscoveryReportDict:
        return self.signals_svc.discovery_scan(body)

    def discovery_chart(self, symbol: str) -> dict[str, Any]:
        return self.signals_svc.discovery_chart(symbol)

    def manage_custom_watchlist(self, action: str, symbol: str, category: str = "Custom_Discovery", notes: str = "") -> list[CustomTickerDict]:
        return self.signals_svc.manage_custom_watchlist(action, symbol, category=category, notes=notes)

    def update_strategy_board_settings(self, body: Mapping[str, Any]) -> StrategyBoardDict:
        return self.signals_svc.update_strategy_board_settings(body)

    # ── Broker Service Delegation ───────────────────────────────────────────
    def get_broker_status(self) -> BrokerStatusDict:
        return self.broker_svc.get_broker_status()

    def preview_broker_sync(self) -> ReconcileDiffDict:
        return self.broker_svc.preview_broker_sync()

    def start_broker_startup_check(self) -> None:
        self.broker_svc.start_broker_startup_check()

    def apply_broker_sync(self, *, update_haa_ibkr: bool = False, update_usd_pln: bool = False) -> ReconcileDiffDict:
        return self.broker_svc.apply_broker_sync(update_haa_ibkr=update_haa_ibkr, update_usd_pln=update_usd_pln)

    def get_tws_status(self) -> TWSStatusDict:
        return self.broker_svc.get_tws_status()

    def probe_tws_connection(self, body: Mapping[str, Any]) -> TWSStatusDict:
        return self.broker_svc.probe_tws_connection(body)

    def quote_broker_chain(self, body: Mapping[str, Any]) -> LiveChainQuoteResultDict:
        return self.broker_svc.quote_broker_chain(body)

    def refresh_open_positions_mtm(self) -> LiveOpenMtmResultDict:
        return self.broker_svc.refresh_open_positions_mtm()

    # ── Portfolio Service Delegation ────────────────────────────────────────
    def mark_filled(self, signal_key: str, body: Mapping[str, Any]) -> MarkFilledResultDict:
        return self.portfolio_svc.mark_filled(signal_key, body)

    def dismiss_signal(self, signal_key: str) -> DismissSignalResultDict:
        return self.portfolio_svc.dismiss_signal(signal_key)

    def close_open_position(self, pos_id: str, realized_pnl: float) -> ClosePositionResultDict:
        return self.portfolio_svc.close_open_position(pos_id, realized_pnl)

    def delete_open_position(self, pos_id: str) -> dict[str, str]:
        return self.portfolio_svc.delete_open_position(pos_id)

    def edit_open_position(self, body: Mapping[str, Any]) -> dict[str, object]:
        return self.portfolio_svc.edit_open_position(body)

    def log_manual_position(self, body: Mapping[str, Any]) -> MarkFilledResultDict:
        return self.portfolio_svc.log_manual_position(body)

    def send_digest(self, digest_type: str = "auto", force: bool = True) -> dict[str, Any]:
        with self._op_lock:
            return send_weekly_digest(self, digest_type=digest_type, force=force)

    # ── Background Watcher Thread Lifecycle ─────────────────────────────────
    def start_background_watcher(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self.db.set_meta("watcher_running", "true")

        def _loop() -> None:
            while not self._stop_event.wait(self.poll_interval_sec):
                try:
                    if not self.market_hours_only or is_us_market_hours():
                        self.poll_now()
                    maybe_run_scheduled_jobs(self)
                except Exception as exc:
                    logger.exception("Background watcher tick failed")
                    self.db.set_meta("last_error", str(exc)[:240])

        self._thread = threading.Thread(target=_loop, name="options-lab-watcher", daemon=True)
        self._thread.start()

    def stop_background_watcher(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self.db.set_meta("watcher_running", "false")


def run_web_app(
    root_dir: Path,
    profile_name: str | None = None,
    host: str = "127.0.0.1",
    port: int = 8080,
    poll_interval_sec: int = 300,
    market_hours_only: bool = True,
    open_browser: bool = True,
    initial_sync: bool = True,
    profile_override: Mapping[str, Any] | None = None,
) -> int:
    ctrl = SignalAppController(
        root_dir=root_dir,
        profile_name=profile_name,
        poll_interval_sec=poll_interval_sec,
        market_hours_only=market_hours_only,
        profile_override=profile_override,
    )
    if initial_sync or not ctrl.db.list_signals(ctrl.active_profile):
        print(f"[App] Running initial Slow Clock sync for profile '{ctrl.active_profile}'...", flush=True)
        sync_res = ctrl.sync_now(ctrl.active_profile, refresh_cache=False)
        print(f"[App] Synced {sync_res['synced_count']} armed setups ({sync_res['strategy_mode']}).", flush=True)

    print("[App] Running initial Fast Clock live price poll...", flush=True)
    poll_res = ctrl.poll_now()
    print(
        f"[App] Live poll complete: {poll_res['quotes_fetched']} quotes, "
        f"{poll_res['signals_updated']} signals updated, {len(poll_res['alerts_emitted'])} new alerts.",
        flush=True,
    )

    ctrl.start_background_watcher()
    ctrl.start_broker_startup_check()
    server = ThreadingHTTPServer((host, port), _make_handler(ctrl))
    url = f"http://{host}:{port}"
    print(f"\n=== Options Lab Signal-to-Entry App running at {url} ===", flush=True)
    print(f"Profile: {ctrl.active_profile} | Fast Poll: every {poll_interval_sec}s | Press Ctrl+C to stop.\n", flush=True)
    browser_timer: threading.Timer | None = None
    if open_browser:
        def _safe_open() -> None:
            try:
                webbrowser.open(url)
            except Exception:
                logger.debug("Failed to auto-open browser", exc_info=True)
        browser_timer = threading.Timer(0.6, _safe_open)
        browser_timer.daemon = True
        browser_timer.start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[App] Shutting down watcher and server...", flush=True)
    finally:
        if browser_timer is not None:
            browser_timer.cancel()
        ctrl.stop_background_watcher()
        server.server_close()
    return 0


def run_headless_watcher(
    root_dir: Path,
    profile_name: str | None = None,
    poll_interval_sec: int = 300,
    market_hours_only: bool = False,
    once: bool = False,
    refresh_cache: bool = False,
    profile_override: Mapping[str, Any] | None = None,
) -> int:
    """Headless CLI signal watcher (run once for Task Scheduler or continuously in terminal)."""
    ctrl = SignalAppController(
        root_dir=root_dir,
        profile_name=profile_name,
        poll_interval_sec=poll_interval_sec,
        market_hours_only=market_hours_only,
        profile_override=profile_override,
    )
    if refresh_cache or not ctrl.db.list_signals(ctrl.active_profile):
        sres = ctrl.sync_now(ctrl.active_profile, refresh_cache=refresh_cache)
        print(f"[Watch] Synced {sres['synced_count']} armed setups for '{sres['profile']}' ({sres['strategy_mode']}).")

    def _tick() -> None:
        pres = ctrl.poll_now()
        sigs = ctrl.db.list_signals(ctrl.active_profile)
        entries = [s for s in sigs if s["state"] == "ENTRY_SIGNAL"]
        approaching = [s for s in sigs if s["state"] == "APPROACHING"]
        print(
            f"[Watch {pres['polled_at']}] Quotes={pres['quotes_fetched']} | "
            f"ENTRY_SIGNAL={len(entries)} | APPROACHING={len(approaching)} | NewAlerts={len(pres['alerts_emitted'])}",
            flush=True,
        )
        for e in entries:
            print(f"  * ENTRY: {e['symbol']:<6} {e['setup_type']:<17} Live={e['last_price']} Trig={e['trigger_price']} SL={e['stop_price']} | {e['execution_summary']}")
        for a in approaching:
            print(f"  ~ NEAR : {a['symbol']:<6} {a['setup_type']:<17} Live={a['last_price']} Trig={a['trigger_price']} ({a['distance_pct']:+.2f}%)")

    _tick()
    if once:
        try:
            maybe_run_scheduled_jobs(ctrl)
        except Exception as exc:
            print(f"[Watch] Scheduled job warning: {exc}", flush=True)
        return 0
    print(f"[Watch] Polling every {poll_interval_sec}s (Ctrl+C to stop)...", flush=True)
    try:
        while True:
            time.sleep(poll_interval_sec)
            try:
                if not market_hours_only or is_us_market_hours():
                    _tick()
                maybe_run_scheduled_jobs(ctrl)
            except Exception as exc:
                print(f"[Watch] Transient poll/schedule error (continuing): {exc}", flush=True)
    except KeyboardInterrupt:
        print("\n[Watch] Stopped.")
    return 0
