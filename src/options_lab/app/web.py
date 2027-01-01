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

from options_lab.app.db import SignalDB
from options_lab.app.discovery import (
    UNIVERSE_PACKS,
    add_custom_ticker,
    analyze_single_ticker,
    list_universe_packs,
    load_custom_tickers,
    remove_custom_ticker,
    run_global_discovery,
    search_yahoo_tickers,
    validate_symbol,
)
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
from options_lab.app.jdb_feed import (
    build_jdb_feed_payload,
    delete_jdb_post,
    ingest_jdb_post,
    save_social_config,
    sync_remote_jdb_feed,
)
from options_lab.app.journal import compute_directional_exposure
from options_lab.app.market_feed import is_us_market_hours
from options_lab.app.notifier import AlertNotifier, load_alert_config
from options_lab.app.scheduler import maybe_run_scheduled_jobs, send_weekly_digest
from options_lab.app.signal_engine import (
    build_dashboard_snapshot,
    poll_live_and_evaluate,
    sync_armed_setups,
)
from options_lab.app.strategy_board import (
    build_strategy_board,
    normalize_board_settings,
)
from options_lab.app.visualizer import (
    build_position_chart_payload,
    build_signal_chart_payload,
)
from options_lab.app.watcher import reconcile_filled_signals_with_positions
from options_lab.broker.ibkr_flex import IBKRFlexAdapter
from options_lab.broker.ibkr_tws import IBKRTWSAdapter
from options_lab.broker.protocol import BrokerAdapter
from options_lab.broker.reconcile import apply_flex_reconciliation, preview_flex_reconciliation
from options_lab.broker.tws_controller import (
    get_flex_broker_status as _get_flex_broker_status,
)
from options_lab.broker.tws_controller import (
    get_tws_status as _get_tws_status,
)
from options_lab.broker.tws_controller import (
    probe_tws_connection as _probe_tws_connection,
)
from options_lab.broker.tws_controller import (
    quote_broker_chain as _quote_broker_chain,
)
from options_lab.broker.tws_controller import (
    refresh_open_positions_mtm as _refresh_open_positions_mtm,
)
from options_lab.broker.tws_controller import (
    save_flex_sync_meta as _save_flex_sync_meta,
)
from options_lab.broker.types import (
    BrokerStatusDict,
    LiveChainQuoteResultDict,
    LiveOpenMtmResultDict,
    ReconcileDiffDict,
    TWSStatusDict,
)
from options_lab.core.instruments import VALID_INSTRUMENT_MODES
from options_lab.core.paths import resolve_user_data_dir
from options_lab.core.types import (
    ClosePositionResultDict,
    CustomTickerDict,
    DashboardSnapshotDict,
    Direction,
    DiscoveryItemDict,
    DiscoveryReportDict,
    DismissSignalResultDict,
    FastTickResultDict,
    JdbFeedPostDict,
    JdbPostsStoreDict,
    JdbSyncResultDict,
    MarkFilledResultDict,
    PublicSocialConfigDict,
    SleeveName,
    StrategyBoardDict,
    YahooSearchResultDict,
)
from options_lab.portfolio.model_snapshot import (
    extract_manual_model_snapshot,
    extract_signal_model_snapshot,
)
from options_lab.portfolio.positions import (
    add_position,
    close_position,
    delete_position,
    load_positions,
    update_position,
)

logger = logging.getLogger(__name__)


def _finite_float(val: Any, name: str, min_val: float | None = None, max_val: float | None = None) -> float:
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"Invalid non-finite numeric value for '{name}'")
    if min_val is not None and f < min_val:
        raise ValueError(f"'{name}' must be >= {min_val}")
    if max_val is not None and f > max_val:
        raise ValueError(f"'{name}' must be <= {max_val}")
    return f


_VALID_POSITION_INSTRUMENTS = frozenset({
    "option_spread",
    "option_combo",
    "option_4leg",
    "option_5leg",
    "cme_micro_future",
    "cme_emini_future",
    "jdb_original",
    "linear_shares",
    "linear_short",
    "etf_ucits",
})


def _validate_watchlist_path(root_dir: Path, raw_watchlist: Any) -> str:
    default_rel = "config/watchlists/jdb_50.json"
    raw = str(raw_watchlist or default_rel).strip() or default_rel
    base_dir = (root_dir / "config" / "watchlists").resolve()
    cand = Path(raw)
    resolved = (cand if cand.is_absolute() else (root_dir / cand)).resolve()
    if not resolved.is_relative_to(base_dir) or resolved == base_dir:
        raise ValueError("Invalid watchlist path: must stay inside config/watchlists/")
    if resolved.suffix.lower() not in (".json", ".txt"):
        raise ValueError("Invalid watchlist file type: must be .json or .txt")
    if resolved.name != "global_all.json" and not resolved.is_file():
        raise ValueError(f"Watchlist file does not exist: '{raw}'")
    return str(resolved.relative_to(root_dir.resolve())).replace("\\", "/")


class SignalAppController:
    """Coordinates Slow Clock sync, Fast Clock background polling thread, and REST actions."""

    def __init__(
        self,
        root_dir: Path,
        profile_name: str | None = None,
        poll_interval_sec: int = 300,
        market_hours_only: bool = True,
        db_path: Path | None = None,
        positions_path: Path | None = None,
        profile_override: dict[str, Any] | None = None,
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

    def sync_now(self, profile_name: str | None = None, refresh_cache: bool = False) -> dict[str, Any]:
        with self._op_lock:
            target = profile_name or self.active_profile
            use_override = self.profile_override if (self.profile_override and target == self.profile_override.get("name")) else None
            res = sync_armed_setups(
                self.db,
                target,
                self.profiles_path,
                self.cache_dir,
                self.positions_path,
                refresh_cache=refresh_cache,
                profile_override=use_override,
            )
            self.active_profile = res["profile"]
            return res

    def sync_custom(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """Apply an ad-hoc custom strategy setup (jdb, timeflies, both, or mean_reversion) directly from the Web UI."""
        strat = str(body.get("strategy", "both")).lower()
        mode_map = {
            "both": "barbell",
            "barbell": "barbell",
            "jdb": "jdb_only",
            "jdb_only": "jdb_only",
            "timeflies": "timeflies_only",
            "timeflies_only": "timeflies_only",
            "mean_reversion": "mean_reversion_only",
            "mean_reversion_only": "mean_reversion_only",
            "mr": "mean_reversion_only",
        }
        strategy_mode = mode_map.get(strat, "barbell")
        enable_mr = bool(body.get("enable_mean_reversion", strategy_mode == "mean_reversion_only"))
        account = _finite_float(body.get("account", 20000.0), "account", min_val=500.0, max_val=100_000_000.0)
        tf_cap = account if strategy_mode == "timeflies_only" else (0.0 if strategy_mode in ("jdb_only", "mean_reversion_only") else _finite_float(body.get("timeflies_capital", 3000.0), "timeflies_capital", min_val=0.0))
        tf_bp = 0.0 if strategy_mode in ("jdb_only", "mean_reversion_only") else _finite_float(body.get("timeflies_bp", min(1000.0, tf_cap)), "timeflies_bp", min_val=0.0)
        jdb_risk = _finite_float(body.get("jdb_risk", 0.02), "jdb_risk", min_val=0.001, max_val=0.25)
        jdb_inst = str(body.get("jdb_instrument", "both")).strip().lower()
        if jdb_inst not in VALID_INSTRUMENT_MODES:
            raise ValueError(f"Unsupported jdb_instrument '{jdb_inst}'. Valid modes: {sorted(VALID_INSTRUMENT_MODES)}")
        refresh = bool(body.get("refresh_cache", False))
        watchlist_rel = _validate_watchlist_path(self.root_dir, body.get("watchlist"))
        tag_inst = "tf" if strategy_mode == "timeflies_only" else ("mr" if strategy_mode == "mean_reversion_only" else jdb_inst)
        override = {
            "name": f"custom_{strategy_mode}_{int(account // 1000)}k_{tag_inst}",
            "strategy_mode": strategy_mode,
            "enable_mean_reversion": enable_mr,
            "account": account,
            "timeflies_capital": tf_cap,
            "timeflies_bp": tf_bp,
            "jdb_risk": jdb_risk,
            "jdb_instrument": jdb_inst,
            "jdb_watchlist": watchlist_rel,
            "allow_large_barbell": True,  # User explicitly chose Both in Custom Setup UI
            "description": f"Custom UI ({strategy_mode}{' + MR' if enable_mr and strategy_mode != 'mean_reversion_only' else ''}): ${account:,.0f}",
        }
        with self._op_lock:
            sb_raw = body.get("strategy_board_settings")
            raw_prev = self.db.get_meta("strategy_board_settings_json") or "{}"
            try:
                prev = json.loads(raw_prev)
                if not isinstance(prev, dict):
                    prev = {}
            except (ValueError, TypeError):
                prev = {}
            if isinstance(sb_raw, Mapping):
                norm_sb = normalize_board_settings({**prev, **dict(sb_raw)}, fallback_account_usd=account)
                self.db.set_meta("strategy_board_settings_json", json.dumps(norm_sb, allow_nan=False))
            else:
                merged = dict(prev)
                merged["haa_ibkr_usd"] = account
                if account >= 100_000.0 and "jl_symbol" not in prev:
                    merged["jl_symbol"] = "^GSPC"
                norm_sb = normalize_board_settings(merged, fallback_account_usd=account)
                self.db.set_meta("strategy_board_settings_json", json.dumps(norm_sb, allow_nan=False))
            self.profile_override = override
            self.db.set_meta("profile_override_json", json.dumps(override))
            return self.sync_now(profile_name=str(override["name"]), refresh_cache=refresh)

    def poll_now(self, market_closed_tag: bool | None = None) -> FastTickResultDict:
        with self._op_lock:
            closed = (not is_us_market_hours()) if market_closed_tag is None else market_closed_tag
            return poll_live_and_evaluate(
                self.db,
                self.active_profile,
                self.positions_path,
                notifier=self.notifier,
                market_closed_tag=closed,
            )

    def get_signal_chart(self, signal_key: str) -> dict[str, Any]:
        sig = self.db.get_signal(signal_key)
        if sig is None:
            raise KeyError(f"Signal not found: {signal_key}")
        return build_signal_chart_payload(sig, self.cache_dir)

    def get_position_chart(self, pos_id: str) -> dict[str, Any]:
        with self._op_lock:
            positions = load_positions(self.positions_path)
            pos = next((p for p in positions if p.id == pos_id), None)
            if pos is None:
                raise KeyError(f"Position not found: {pos_id}")
            raw_q = self.db.get_meta("last_live_quotes_json") or "{}"
            try:
                quotes = json.loads(raw_q)
            except (ValueError, TypeError):
                quotes = {}
            q = quotes.get(pos.symbol)
            live_px = float(q["price"]) if isinstance(q, dict) and q.get("price") is not None else None
            matched = next(
                (
                    s
                    for s in self.db.list_signals(self.active_profile)
                    if s["symbol"] == pos.symbol and s["sleeve"] == pos.sleeve
                ),
                None,
            )
            return build_position_chart_payload(pos, self.cache_dir, live_price=live_px, matched_signal=matched)

    def get_state(self) -> DashboardSnapshotDict:
        snap = build_dashboard_snapshot(
            self.db, self.profiles_path, self.positions_path, cache_dir=self.cache_dir
        )
        snap["discovery_universes"] = list_universe_packs(self.root_dir)
        snap["custom_tickers"] = load_custom_tickers(self.custom_tickers_path)
        snap["jdb_feed"] = build_jdb_feed_payload(self.root_dir)
        active_wl = "config/watchlists/jdb_50.json"
        if self.profile_override and self.profile_override.get("jdb_watchlist"):
            active_wl = str(self.profile_override["jdb_watchlist"])
        else:
            for p in snap.get("profiles") or []:
                if p.get("name") == snap.get("active_profile") and p.get("jdb_watchlist"):
                    active_wl = str(p["jdb_watchlist"])
                    break
        snap["active_watchlist"] = active_wl
        snap["broker_status"] = self.get_broker_status()
        snap["tws_status"] = self.get_tws_status()
        return snap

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

    def get_broker_status(self) -> BrokerStatusDict:
        """Return read-only broker status (masked account + multi-currency cash; zero secrets)."""
        return _get_flex_broker_status(self)

    def preview_broker_sync(self) -> ReconcileDiffDict:
        """Fetch read-only IBKR Flex snapshot and return non-destructive diff preview (zero writes)."""
        with self._op_lock:
            if isinstance(self.broker, IBKRFlexAdapter):
                self.broker.fallback_usd_pln = self._configured_usd_pln()
            snapshot = self.broker.fetch_snapshot()
            positions = load_positions(self.positions_path)
            diff = preview_flex_reconciliation(snapshot, positions, cache_dir=self.cache_dir)
            self._broker_pending_changes = (
                len(diff["new_open_positions"])
                + len(diff["updated_open_positions"])
                + len(diff["closed_open_positions"])
                + len(diff["new_closed_trades"])
            )
            return diff

    def start_broker_startup_check(self) -> None:
        """Non-destructively peek at IBKR Flex in a background daemon thread so stale/new fills surface in Topbar."""
        if not self.broker.is_configured:
            return

        def _bg_peek() -> None:
            try:
                self.preview_broker_sync()
            except (OSError, RuntimeError, ValueError):
                logger.debug("Non-destructive IBKR Flex startup peek skipped", exc_info=True)

        threading.Thread(target=_bg_peek, name="options-lab-flex-peek", daemon=True).start()

    def apply_broker_sync(self, *, update_haa_ibkr: bool = False, update_usd_pln: bool = False) -> ReconcileDiffDict:
        """Fetch read-only IBKR Flex snapshot, reconcile positions atomically, and save masked metadata."""
        with self._op_lock:
            if isinstance(self.broker, IBKRFlexAdapter):
                self.broker.fallback_usd_pln = self._configured_usd_pln()
            snapshot = self.broker.fetch_snapshot()
            diff = apply_flex_reconciliation(self.positions_path, snapshot, cache_dir=self.cache_dir)
            reconcile_filled_signals_with_positions(self.db, self.active_profile, load_positions(self.positions_path))
            self._broker_pending_changes = 0
            _save_flex_sync_meta(self, snapshot)

            board_updates: dict[str, Any] = {}
            if update_haa_ibkr and diff["ibkr_usd_total_est"] > 0:
                board_updates["haa_ibkr_usd"] = diff["ibkr_usd_total_est"]
            fx_live = float(snapshot.get("usd_to_base_fx") or 0.0)
            if update_usd_pln and snapshot["base_currency"] == "PLN" and 1.01 < fx_live <= 20.0:
                board_updates["usd_pln_rate"] = round(fx_live, 4)
            if board_updates:
                self.update_strategy_board_settings(board_updates)
            diff["updated_haa_ibkr_usd"] = "haa_ibkr_usd" in board_updates
            diff["updated_usd_pln_rate"] = "usd_pln_rate" in board_updates

            self.db.add_alert(
                "INFO",
                f"BROKER:{snapshot['masked_account_id'] or 'IBKR'}",
                "IBKR",
                "BROKER_SYNC",
                f"IBKR FLEX SYNC ({snapshot['masked_account_id']}): +{len(diff['new_open_positions'])} open, +{len(diff['new_closed_trades'])} closed",
                f"Read-only Flex sync completed ({diff['preserved_manual_or_ike_count']} manual/IKE positions preserved untouched).",
            )
            return diff

    def get_tws_status(self) -> TWSStatusDict:
        return _get_tws_status(self)

    def probe_tws_connection(self, body: Mapping[str, Any]) -> TWSStatusDict:
        with self._tws_lock:
            return _probe_tws_connection(self, body)

    def quote_broker_chain(self, body: Mapping[str, Any]) -> LiveChainQuoteResultDict:
        with self._tws_lock:
            return _quote_broker_chain(self, body)

    def refresh_open_positions_mtm(self) -> LiveOpenMtmResultDict:
        with self._tws_lock:
            return _refresh_open_positions_mtm(self)

    def _active_account_usd(self) -> float:
        cap_raw = self.db.get_meta("capital_summary_json") or "{}"
        try:
            cap = json.loads(cap_raw)
        except (ValueError, TypeError):
            cap = {}
        return float(cap.get("total_account_usd") or 20_000.0) if isinstance(cap, dict) else 20_000.0

    def jdb_feed_ingest(self, body: Mapping[str, Any]) -> JdbFeedPostDict:
        with self._op_lock:
            active_sigs = self.db.list_signals(self.active_profile)
            rec = ingest_jdb_post(
                self.root_dir,
                str(body.get("text", "")),
                url=str(body.get("url", "") or ""),
                posted_at=str(body.get("posted_at", "") or ""),
                account_usd=self._active_account_usd(),
                active_signals=active_sigs,
                auto_add_watchlist=bool(body.get("auto_add", False)),
                refresh_cache=bool(body.get("refresh_cache", False)),
            )
            for cmp_row in (rec.get("comparisons") or []):
                if cmp_row["change_type"] in ("NEW_TICKER", "DIRECTION_FLIP", "EXIT_OR_TRIM"):
                    sev = "ACTION" if cmp_row["verdict"] == "ALIGNED" else "WARN"
                    self.db.add_alert(
                        sev,
                        f"JDB_X:{rec['post_id']}:{cmp_row['symbol']}",
                        cmp_row["symbol"],
                        cmp_row["change_type"],
                        f"@JDB_trading {cmp_row['change_type']}: {cmp_row['symbol']} ({cmp_row['verdict']})",
                        f"JDB {cmp_row['jdb_direction']} ({rec['sentiment']}) vs Engine {cmp_row['engine_primary']} | {cmp_row['verdict_note']}",
                    )
            return rec

    def jdb_feed_sync(self) -> JdbSyncResultDict:
        with self._op_lock:
            active_sigs = self.db.list_signals(self.active_profile)
            res = sync_remote_jdb_feed(
                self.root_dir,
                account_usd=self._active_account_usd(),
                active_signals=active_sigs,
            )
            for rec in (res.get("new_posts") or []):
                for cmp_row in (rec.get("comparisons") or []):
                    sev = "ACTION" if cmp_row["verdict"] == "ALIGNED" else "INFO"
                    self.db.add_alert(
                        sev,
                        f"JDB_X:{rec['post_id']}:{cmp_row['symbol']}",
                        cmp_row["symbol"],
                        cmp_row["change_type"],
                        f"@JDB_trading posted {cmp_row['symbol']} ({cmp_row['verdict']})",
                        f"{cmp_row['change_note']} | {cmp_row['verdict_note']}",
                    )
            return res

    def jdb_feed_config(self, body: Mapping[str, Any]) -> PublicSocialConfigDict:
        with self._op_lock:
            return save_social_config(self.root_dir, body)

    def jdb_feed_delete(self, post_id: str) -> JdbPostsStoreDict:
        with self._op_lock:
            return delete_jdb_post(self.root_dir, post_id)

    def discovery_search(self, query: str) -> list[YahooSearchResultDict]:
        return search_yahoo_tickers(query, max_results=10)

    def discovery_inspect_symbol(self, symbol: str, refresh_cache: bool = False) -> DiscoveryItemDict:
        from options_lab.core.data import load_or_fetch_yahoo_bars

        sym = validate_symbol(symbol)
        bars = load_or_fetch_yahoo_bars(sym, years=15, cache_dir=self.cache_dir, refresh_cache=refresh_cache, max_cache_age_hours=20.0)
        acct = self._active_account_usd()
        return analyze_single_ticker(sym, bars, category="OnDemand_Lookup", account_size=acct, risk_pct=0.02)

    def discovery_scan(self, body: Mapping[str, Any]) -> DiscoveryReportDict:
        universe = str(body.get("universe", "eu_uk_leaders")).strip()
        if universe not in UNIVERSE_PACKS:
            universe = "global_all"
        include_scr = bool(body.get("include_live_screener", False))
        refresh = bool(body.get("refresh_cache", False))
        acct = self._active_account_usd()
        return run_global_discovery(
            self.root_dir,
            universe_id=universe,
            include_live_screener=include_scr,
            account_size=acct,
            risk_pct=0.02,
            refresh_cache=refresh,
            max_results=50,
        )

    def discovery_chart(self, symbol: str) -> dict[str, Any]:
        from options_lab.core.data import load_or_fetch_yahoo_bars

        sym = validate_symbol(symbol)
        bars = load_or_fetch_yahoo_bars(sym, years=15, cache_dir=self.cache_dir, refresh_cache=False, max_cache_age_hours=20.0)
        item = analyze_single_ticker(sym, bars, category="Discovery", account_size=20_000.0, risk_pct=0.02)
        synth_sig = {
            "signal_key": f"DISC:{sym}",
            "sleeve": "mean_reversion" if item["primary_opportunity"] == "RSI2_IBS_ENTRY" else "jdb",
            "symbol": sym,
            "timeframe": "D" if item["primary_opportunity"] == "RSI2_IBS_ENTRY" else "W",
            "tier": "DISCOVERY",
            "setup_type": item["primary_opportunity"],
            "direction": item["direction"],
            "state": "DISCOVERY",
            "trigger_price": item["entry_price"],
            "stop_price": item["stop_price"],
            "k1_price": 0.0,
            "target_price": item["target_price"],
            "last_price": item["close"],
            "distance_pct": item["dist_52w_pct"],
            "execution_summary": item["execution_ticket"],
            "wait_note": f"{item['exchange']} ({item['display_ccy']}) · 1Y {item['ret_1y_pct']:+.1f}% · {item['summary']}",
            "payload": {
                "rsi2": item["rsi2"],
                "ibs": item["ibs"],
                "above_trend": item["above_daily_sma200"],
                "default_risk_usd": 400.0,
            },
        }
        chart = build_signal_chart_payload(synth_sig, self.cache_dir)
        chart["is_open_position"] = True  # Hide Mark Filled button on ad-hoc discovery preview
        return chart

    def manage_custom_watchlist(self, action: str, symbol: str, category: str = "Custom_Discovery", notes: str = "") -> list[CustomTickerDict]:
        with self._op_lock:
            if action == "remove":
                return remove_custom_ticker(self.custom_tickers_path, symbol)
            return add_custom_ticker(self.custom_tickers_path, symbol, category=category, notes=notes)

    def mark_filled(self, signal_key: str, body: Mapping[str, Any]) -> MarkFilledResultDict:
        with self._op_lock:
            sig = self.db.get_signal(signal_key)
            if sig is None:
                raise KeyError(f"Signal not found: {signal_key}")
            # M12 fix: prevent accidental double-click / duplicate fills on an already-FILLED signal
            if str(sig.get("state") or "").upper() == "FILLED":
                raise ValueError(f"Signal '{signal_key}' is already marked FILLED.")
            payload = sig.get("payload", {})
            qty = int(body.get("qty", payload.get("recommended_qty", payload.get("recommended_lots", 1))))
            if qty < 1 or qty > 100_000:
                raise ValueError("qty must be between 1 and 100000")
            combo_a_bp = _finite_float(body.get("combo_a_bp_usd") or 0.0, "combo_a_bp_usd", min_val=0.0)
            combo_b_bp = _finite_float(body.get("combo_b_bp_usd") or 0.0, "combo_b_bp_usd", min_val=0.0)
            if combo_a_bp > 0 or combo_b_bp > 0:
                bp = round(combo_a_bp + combo_b_bp, 2)
            else:
                bp = _finite_float(body.get("buying_power_usd", payload.get("recommended_bp_usd", payload.get("deployed_bp_usd", payload.get("default_risk_usd", 500.0)))), "buying_power_usd", min_val=0.0)
            default_risk = round(bp * 0.18, 2) if (sig["sleeve"] == "timeflies" and (combo_a_bp > 0 or combo_b_bp > 0)) else payload.get("recommended_risk_usd", payload.get("risk_usd", payload.get("default_risk_usd", 500.0)))
            risk = _finite_float(body.get("risk_usd", default_risk), "risk_usd", min_val=0.0)
            inst = str(body.get("instrument", payload.get("recommended_instrument", "option_5leg" if sig["sleeve"] == "timeflies" else "option_spread"))).strip().lower()
            if inst not in _VALID_POSITION_INSTRUMENTS:
                raise ValueError(f"Unsupported instrument '{inst}'. Allowed: {sorted(_VALID_POSITION_INSTRUMENTS)}")
            notes = str(body.get("notes", sig.get("execution_summary", "")))
            if (combo_a_bp > 0 or combo_b_bp > 0) and "Combo A BP:" not in notes:
                notes = f"{notes} | Combo A BP: ${combo_a_bp:,.0f} + Combo B BP: ${combo_b_bp:,.0f}"
            notes = notes[:240]
            raw_entry = body.get("entry_price") if body.get("entry_price") is not None else (sig["last_price"] or sig["trigger_price"])
            entry_px = _finite_float(raw_entry, "entry_price", min_val=0.0)
            raw_stop = body.get("stop_price") if body.get("stop_price") is not None else sig["stop_price"]
            stop_px = _finite_float(raw_stop, "stop_price", min_val=0.0) if (raw_stop is not None and float(raw_stop) > 0) else None
            raw_k1 = body.get("k1_price") if body.get("k1_price") is not None else sig["k1_price"]
            k1_px = _finite_float(raw_k1, "k1_price", min_val=0.0) if (raw_k1 is not None and float(raw_k1) > 0) else None
            raw_tgt = body.get("target_price") if body.get("target_price") is not None else sig["target_price"]
            target_px = _finite_float(raw_tgt, "target_price", min_val=0.0) if (raw_tgt is not None and float(raw_tgt) > 0) else None
            exit_by = payload.get("hard_exit_date") if sig["sleeve"] == "timeflies" else None

            raw_slv = str(sig["sleeve"]).strip().lower()
            pos_sleeve: SleeveName = (
                "timeflies" if raw_slv == "timeflies" else ("mean_reversion" if raw_slv in ("mr", "mean_reversion") else "jdb")
            )
            raw_dir = str(sig["direction"]).strip().lower()
            pos_dir: Direction = (
                "short" if raw_dir == "short" else ("neutral" if raw_dir == "neutral" else "long")
            )
            cur_positions = load_positions(self.positions_path)
            cap_meta = json.loads(self.db.get_meta("capital_summary_json") or "{}")
            jdb_cap = float(cap_meta.get("jdb_sleeve_usd") or cap_meta.get("total_account_usd") or 20_000.0)
            exp_snap = compute_directional_exposure(cur_positions, jdb_capital=jdb_cap, cache_dir=self.cache_dir)
            m_snap = extract_signal_model_snapshot(
                sig,
                body,
                instrument=inst,
                qty=qty,
                bp_usd=bp,
                risk_usd=risk,
                exposure=exp_snap,
                cache_dir=self.cache_dir,
            )
            pos = add_position(
                self.positions_path,
                sleeve=pos_sleeve,
                symbol=sig["symbol"],
                category=sig["category"],
                instrument=inst,
                direction=pos_dir,
                qty=qty,
                buying_power_usd=bp,
                risk_usd=risk,
                notes=notes,
                entry_price=entry_px,
                stop_price=stop_px,
                k1_price=k1_px,
                target_price=target_px,
                exit_by_date=exit_by,
                **m_snap,
            )
            self.db.set_signal_status(signal_key, "FILLED")
            self.db.add_alert(
                "INFO",
                signal_key,
                sig["symbol"],
                "FILLED",
                f"FILLED: {sig['symbol']} logged as {pos.id}",
                f"Recorded {qty}x {inst} (BP=${bp:,.0f}, Risk=${risk:,.0f}) in {self.positions_path.name}",
            )
            return {"position_id": pos.id, "signal_key": signal_key, "status": "FILLED"}

    def dismiss_signal(self, signal_key: str) -> DismissSignalResultDict:
        with self._op_lock:
            ok = self.db.set_signal_status(signal_key, "DISMISSED")
            if not ok:
                raise KeyError(f"Signal not found: {signal_key}")
            return {"signal_key": signal_key, "status": "DISMISSED"}

    def close_open_position(self, pos_id: str, realized_pnl: float) -> ClosePositionResultDict:
        pnl_val = _finite_float(realized_pnl, "realized_pnl")
        with self._op_lock:
            closed = close_position(self.positions_path, pos_id, realized_pnl_usd=pnl_val)
            reconcile_filled_signals_with_positions(self.db, self.active_profile, load_positions(self.positions_path))
            self.db.add_alert(
                "INFO",
                pos_id,
                closed.symbol,
                "CLOSED",
                f"CLOSED: {closed.symbol} ({pos_id}) PnL ${pnl_val:+,.2f}",
                f"Closed on {closed.exit_date} with realized net PnL ${pnl_val:+,.2f}.",
            )
            return {"position_id": pos_id, "realized_pnl_usd": closed.realized_pnl_usd}

    def delete_open_position(self, pos_id: str) -> dict[str, str]:
        """Void a mistyped open position so it does not pollute closed journal or tax CSV."""
        with self._op_lock:
            removed = delete_position(self.positions_path, pos_id)
            reconcile_filled_signals_with_positions(
                self.db, self.active_profile, load_positions(self.positions_path),
                voided_symbol=removed.symbol, voided_sleeve=removed.sleeve,
            )
            self.db.add_alert(
                "INFO",
                pos_id,
                removed.symbol,
                "VOIDED",
                f"VOIDED: {removed.symbol} ({pos_id}) removed",
                "Open position was voided/deleted without recording realized PnL.",
            )
            return {"position_id": pos_id, "symbol": removed.symbol, "status": "deleted"}

    def edit_open_position(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """Edit Sleeve, Stop/K1/Target, or Notes on an open position (preserved across IBKR Flex syncs)."""
        pos_id = str(body.get("id") or "").strip()
        if not pos_id:
            raise ValueError("Missing position 'id'.")
        sleeve = str(body["sleeve"]).strip().lower() if body.get("sleeve") is not None else None

        def _opt_px(key: str) -> float | None:
            if key not in body:
                return None
            raw = body.get(key)
            if raw is None or str(raw).strip() == "":
                return 0.0  # Clear field cleanly
            return _finite_float(raw, key, min_val=0.0)

        notes = str(body["notes"]) if "notes" in body and body.get("notes") is not None else None
        with self._op_lock:
            pos = update_position(
                self.positions_path,
                pos_id,
                sleeve=sleeve,
                stop_price=_opt_px("stop_price"),
                k1_price=_opt_px("k1_price"),
                target_price=_opt_px("target_price"),
                notes=notes,
            )
            return {
                "position_id": pos.id,
                "sleeve": pos.sleeve,
                "stop_price": pos.stop_price,
                "k1_price": pos.k1_price,
                "target_price": pos.target_price,
                "notes": pos.notes,
            }

    def log_manual_position(self, body: Mapping[str, Any]) -> MarkFilledResultDict:
        """Log a filled position directly from Jade Lizard, VIX Curl, or HAA drawers into Portfolio."""
        with self._op_lock:
            sym = validate_symbol(str(body.get("symbol", "")))
            raw_slv = str(body.get("sleeve", "jade_lizard")).strip().lower()
            slv_map: dict[str, SleeveName] = {
                "timeflies": "timeflies",
                "tf": "timeflies",
                "jdb": "jdb",
                "mean_reversion": "mean_reversion",
                "mr": "mean_reversion",
                "jade_lizard": "jade_lizard",
                "jl": "jade_lizard",
                "vix_curl": "vix_curl",
                "vix": "vix_curl",
                "haa": "haa",
            }
            if raw_slv not in slv_map:
                raise ValueError(f"Unsupported sleeve '{raw_slv}'. Allowed: {sorted(set(slv_map.values()))}")
            pos_sleeve: SleeveName = slv_map[raw_slv]
            inst = str(body.get("instrument", "option_4leg")).strip().lower()
            if inst not in _VALID_POSITION_INSTRUMENTS:
                raise ValueError(f"Unsupported instrument '{inst}'. Allowed: {sorted(_VALID_POSITION_INSTRUMENTS)}")
            raw_dir = str(body.get("direction", "neutral")).strip().lower()
            pos_dir: Direction = (
                "short" if raw_dir == "short" else ("long" if raw_dir == "long" else "neutral")
            )
            qty = int(body.get("qty", 1))
            if qty < 1 or qty > 100_000:
                raise ValueError("qty must be between 1 and 100000")
            bp = _finite_float(body.get("buying_power_usd", 0.0), "buying_power_usd", min_val=0.0)
            risk = _finite_float(body.get("risk_usd", 0.0), "risk_usd", min_val=0.0)
            raw_entry = body.get("entry_price")
            entry_px = _finite_float(raw_entry, "entry_price", min_val=0.0) if (raw_entry is not None and raw_entry != "") else None
            raw_stop = body.get("stop_price")
            stop_px = _finite_float(raw_stop, "stop_price", min_val=0.0) if (raw_stop is not None and raw_stop != "" and float(raw_stop) > 0) else None
            exit_by = str(body.get("exit_by_date") or "").strip()[:10] or None
            category = str(body.get("category", "Strategy_Board")).strip()[:48] or "Strategy_Board"
            notes = str(body.get("notes", "")).strip()[:240]
            m_snap = extract_manual_model_snapshot(
                body, sleeve=pos_sleeve, instrument=inst, qty=qty, bp_usd=bp, risk_usd=risk
            )
            pos = add_position(
                self.positions_path,
                sleeve=pos_sleeve,
                symbol=sym,
                category=category,
                instrument=inst,
                direction=pos_dir,
                qty=qty,
                buying_power_usd=bp,
                risk_usd=risk,
                notes=notes,
                entry_price=entry_px,
                stop_price=stop_px,
                exit_by_date=exit_by,
                **m_snap,
            )
            self.db.add_alert(
                "INFO",
                f"POS:{pos.id}",
                sym,
                "FILLED",
                f"FILLED: {sym} ({category}) logged as {pos.id}",
                f"Recorded {qty}x {inst} (BP=${bp:,.0f}, Risk=${risk:,.0f}) in {self.positions_path.name}",
            )
            return {"position_id": pos.id, "signal_key": f"MANUAL:{pos.id}", "status": "FILLED"}

    def send_digest(self, digest_type: str = "auto", force: bool = True) -> dict[str, Any]:
        with self._op_lock:
            return send_weekly_digest(self, digest_type=digest_type, force=force)

    def update_strategy_board_settings(self, body: Mapping[str, Any]) -> StrategyBoardDict:
        """Persist HAA (USD+PLN) & Jade Lizard preset settings and refresh all 6 strategy cards immediately."""
        with self._op_lock:
            raw_prev = self.db.get_meta("strategy_board_settings_json") or "{}"
            try:
                prev = json.loads(raw_prev)
                if not isinstance(prev, dict):
                    prev = {}
            except (ValueError, TypeError):
                prev = {}
            merged = {**prev, **dict(body)}
            acct = self._active_account_usd()
            norm = normalize_board_settings(merged, fallback_account_usd=acct)
            self.db.set_meta("strategy_board_settings_json", json.dumps(norm, allow_nan=False))

            macro_raw = self.db.get_meta("macro_summary_json") or "{}"
            try:
                macro = json.loads(macro_raw)
                if not isinstance(macro, dict):
                    macro = {}
            except (ValueError, TypeError):
                macro = {}

            board = build_strategy_board(
                self.db.list_signals(self.active_profile),
                macro,
                self.cache_dir,
                acct,
                norm,
                refresh_cache=bool(body.get("refresh_cache", False)),
            )
            self.db.set_meta("strategy_board_json", json.dumps(board, allow_nan=False))
            return board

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
    profile_override: dict[str, Any] | None = None,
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
    profile_override: dict[str, Any] | None = None,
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
