"""Local Signal-to-Entry Web Application & Background Intraday Watcher (pure Python stdlib)."""

from __future__ import annotations

import json
import logging
import math
import threading
import time
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional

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
from options_lab.app.jdb_feed import (
    build_jdb_feed_payload,
    delete_jdb_post,
    ingest_jdb_post,
    save_social_config,
    sync_remote_jdb_feed,
)
from options_lab.app.journal import export_positions_csv
from options_lab.app.market_feed import is_us_market_hours
from options_lab.app.notifier import AlertNotifier, load_alert_config
from options_lab.app.scheduler import maybe_run_scheduled_jobs, send_weekly_digest
from options_lab.app.signal_engine import (
    build_dashboard_snapshot,
    poll_live_and_evaluate,
    sync_armed_setups,
)
from options_lab.app.visualizer import (
    build_position_chart_payload,
    build_signal_chart_payload,
    evaluate_custom_broker_spread,
)
from options_lab.core.instruments import VALID_INSTRUMENT_MODES
from options_lab.portfolio.positions import add_position, close_position, load_positions

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent / "static"
ALLOWED_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _finite_float(val: Any, name: str, min_val: Optional[float] = None, max_val: Optional[float] = None) -> float:
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"Invalid non-finite numeric value for '{name}'")
    if min_val is not None and f < min_val:
        raise ValueError(f"'{name}' must be >= {min_val}")
    if max_val is not None and f > max_val:
        raise ValueError(f"'{name}' must be <= {max_val}")
    return f


def _is_allowed_local_origin(origin: str) -> bool:
    if not origin:
        return True
    parsed = urllib.parse.urlparse(origin)
    return parsed.scheme == "http" and (parsed.hostname or "").lower() in ALLOWED_LOCAL_HOSTS


def _is_allowed_local_host(host_header: str) -> bool:
    if not host_header:
        return True
    parsed = urllib.parse.urlparse(f"http://{host_header.strip()}")
    return (parsed.hostname or "").lower() in ALLOWED_LOCAL_HOSTS


def _validate_watchlist_path(root_dir: Path, raw_watchlist: Any) -> str:
    default_rel = "config/watchlists/jdb_50.json"
    raw = str(raw_watchlist or default_rel).strip() or default_rel
    base_dir = (root_dir / "config" / "watchlists").resolve()
    cand = Path(raw)
    resolved = (cand if cand.is_absolute() else (root_dir / cand)).resolve()
    if not resolved.is_relative_to(base_dir):
        raise ValueError("Invalid watchlist path: must stay inside config/watchlists/")
    return str(resolved.relative_to(root_dir.resolve())).replace("\\", "/")


class SignalAppController:
    """Coordinates Slow Clock sync, Fast Clock background polling thread, and REST actions."""

    def __init__(
        self,
        root_dir: Path,
        profile_name: Optional[str] = None,
        poll_interval_sec: int = 300,
        market_hours_only: bool = True,
        db_path: Optional[Path] = None,
        positions_path: Optional[Path] = None,
        profile_override: Optional[dict[str, Any]] = None,
        alerts_cfg_path: Optional[Path] = None,
        cache_dir: Optional[Path] = None,
    ) -> None:
        self.root_dir = root_dir
        self.profiles_path = root_dir / "config" / "profiles.json"
        self.alerts_cfg_path = alerts_cfg_path if alerts_cfg_path is not None else (root_dir / "config" / "alerts.json")
        self.cache_dir = cache_dir if cache_dir is not None else (root_dir / "data" / "cache")
        self.positions_path = positions_path or (root_dir / "data" / "positions.json")
        self.custom_tickers_path = self.positions_path.parent / "custom_tickers.json"
        self.db = SignalDB(db_path or (root_dir / "data" / "signals.db"))
        self.notifier = AlertNotifier(load_alert_config(self.alerts_cfg_path))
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
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        saved_active = self.db.get_meta("active_profile")
        default_name = (profile_override.get("name") if profile_override else None) or profile_name or saved_active or "small_20k"
        self.active_profile = str(default_name)
        self.db.set_meta("active_profile", self.active_profile)
        self.db.set_meta("poll_interval_sec", str(self.poll_interval_sec))

    def sync_now(self, profile_name: Optional[str] = None, refresh_cache: bool = False) -> dict[str, Any]:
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

    def sync_custom(self, body: dict[str, Any]) -> dict[str, Any]:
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
            self.profile_override = override
            self.db.set_meta("profile_override_json", json.dumps(override))
            return self.sync_now(profile_name=override["name"], refresh_cache=refresh)

    def poll_now(self, market_closed_tag: Optional[bool] = None) -> dict[str, Any]:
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

    def get_state(self) -> dict[str, Any]:
        snap = build_dashboard_snapshot(self.db, self.profiles_path, self.positions_path)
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
        return snap

    def _active_account_usd(self) -> float:
        cap_raw = self.db.get_meta("capital_summary_json") or "{}"
        try:
            cap = json.loads(cap_raw)
        except Exception:
            cap = {}
        return float(cap.get("total_account_usd") or 20_000.0)

    def jdb_feed_ingest(self, body: dict[str, Any]) -> dict[str, Any]:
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

    def jdb_feed_sync(self) -> dict[str, Any]:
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

    def jdb_feed_config(self, body: dict[str, Any]) -> dict[str, Any]:
        with self._op_lock:
            return save_social_config(self.root_dir, body)

    def jdb_feed_delete(self, post_id: str) -> dict[str, Any]:
        with self._op_lock:
            return delete_jdb_post(self.root_dir, post_id)

    def discovery_search(self, query: str) -> list[dict[str, Any]]:
        return search_yahoo_tickers(query, max_results=10)

    def discovery_inspect_symbol(self, symbol: str, refresh_cache: bool = False) -> dict[str, Any]:
        from options_lab.core.data import load_or_fetch_yahoo_bars

        sym = validate_symbol(symbol)
        bars = load_or_fetch_yahoo_bars(sym, years=15, cache_dir=self.cache_dir, refresh_cache=refresh_cache, max_cache_age_hours=20.0)
        cap_raw = self.db.get_meta("capital_summary_json") or "{}"
        try:
            cap = json.loads(cap_raw)
        except Exception:
            cap = {}
        acct = float(cap.get("total_account_usd") or 20_000.0)
        return analyze_single_ticker(sym, bars, category="OnDemand_Lookup", account_size=acct, risk_pct=0.02)

    def discovery_scan(self, body: dict[str, Any]) -> dict[str, Any]:
        universe = str(body.get("universe", "eu_uk_leaders")).strip()
        if universe not in UNIVERSE_PACKS:
            universe = "global_all"
        include_scr = bool(body.get("include_live_screener", False))
        refresh = bool(body.get("refresh_cache", False))
        cap_raw = self.db.get_meta("capital_summary_json") or "{}"
        try:
            cap = json.loads(cap_raw)
        except Exception:
            cap = {}
        acct = float(cap.get("total_account_usd") or 20_000.0)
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

    def manage_custom_watchlist(self, action: str, symbol: str, category: str = "Custom_Discovery", notes: str = "") -> list[dict[str, Any]]:
        with self._op_lock:
            if action == "remove":
                return remove_custom_ticker(self.custom_tickers_path, symbol)
            return add_custom_ticker(self.custom_tickers_path, symbol, category=category, notes=notes)

    def mark_filled(self, signal_key: str, body: dict[str, Any]) -> dict[str, Any]:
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
            inst = str(body.get("instrument", payload.get("recommended_instrument", "option_5leg" if sig["sleeve"] == "timeflies" else "option_spread")))
            notes = str(body.get("notes", sig.get("execution_summary", "")))
            if (combo_a_bp > 0 or combo_b_bp > 0) and "Combo A BP:" not in notes:
                notes = f"{notes} | Combo A BP: ${combo_a_bp:,.0f} + Combo B BP: ${combo_b_bp:,.0f}"
            notes = notes[:240]
            entry_px = _finite_float(body.get("entry_price", sig["last_price"] or sig["trigger_price"]), "entry_price", min_val=0.0)
            stop_px = _finite_float(body.get("stop_price", sig["stop_price"]), "stop_price", min_val=0.0) if sig["stop_price"] else None
            k1_px = _finite_float(body.get("k1_price", sig["k1_price"]), "k1_price", min_val=0.0) if sig["k1_price"] else None
            target_px = _finite_float(body.get("target_price", sig["target_price"]), "target_price", min_val=0.0) if sig["target_price"] else None
            exit_by = payload.get("hard_exit_date") if sig["sleeve"] == "timeflies" else None

            pos = add_position(
                self.positions_path,
                sleeve=sig["sleeve"],
                symbol=sig["symbol"],
                category=sig["category"],
                instrument=inst,
                direction=sig["direction"],
                qty=qty,
                buying_power_usd=bp,
                risk_usd=risk,
                notes=notes,
                entry_price=entry_px,
                stop_price=stop_px,
                k1_price=k1_px,
                target_price=target_px,
                exit_by_date=exit_by,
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

    def dismiss_signal(self, signal_key: str) -> dict[str, Any]:
        with self._op_lock:
            ok = self.db.set_signal_status(signal_key, "DISMISSED")
            if not ok:
                raise KeyError(f"Signal not found: {signal_key}")
            return {"signal_key": signal_key, "status": "DISMISSED"}

    def close_open_position(self, pos_id: str, realized_pnl: float) -> dict[str, Any]:
        pnl_val = _finite_float(realized_pnl, "realized_pnl")
        with self._op_lock:
            closed = close_position(self.positions_path, pos_id, realized_pnl_usd=pnl_val)
            self.db.add_alert(
                "INFO",
                pos_id,
                closed.symbol,
                "CLOSED",
                f"CLOSED: {closed.symbol} ({pos_id}) PnL ${pnl_val:+,.2f}",
                f"Closed on {closed.exit_date} with realized net PnL ${pnl_val:+,.2f}.",
            )
            return {"position_id": pos_id, "realized_pnl_usd": closed.realized_pnl_usd}

    def send_digest(self, digest_type: str = "auto", force: bool = True) -> dict[str, Any]:
        with self._op_lock:
            return send_weekly_digest(self, digest_type=digest_type, force=force)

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


def _make_handler(ctrl: SignalAppController) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def setup(self) -> None:
            super().setup()
            try:
                self.request.settimeout(30.0)
            except OSError:
                pass

        def log_message(self, format: str, *args: Any) -> None:
            logger.debug("HTTP %s - %s", self.address_string(), format % args)

        def _send_security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'",
            )

        def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self._send_security_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _read_json_body(self) -> tuple[Optional[dict[str, Any]], Optional[tuple[int, str]]]:
            """Parse JSON request body strictly (S12: reject malformed JSON / >1MB payloads instead of silently using {})."""
            raw_len = self.headers.get("Content-Length")
            if raw_len is None or str(raw_len).strip() == "":
                return {}, None
            try:
                length = int(raw_len)
            except ValueError:
                return None, (int(HTTPStatus.BAD_REQUEST), "Invalid Content-Length header.")
            if length < 0:
                return None, (int(HTTPStatus.BAD_REQUEST), "Negative Content-Length header.")
            if length == 0:
                return {}, None
            if length > 1_048_576:
                return None, (int(HTTPStatus.REQUEST_ENTITY_TOO_LARGE), "Request body exceeds 1 MB limit.")
            raw = self.rfile.read(length)
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                return None, (int(HTTPStatus.BAD_REQUEST), f"Malformed JSON body: {exc}")
            if not isinstance(parsed, dict):
                return None, (int(HTTPStatus.BAD_REQUEST), "JSON request body must be an object.")
            return parsed, None

        def do_GET(self) -> None:
            if not _is_allowed_local_host(self.headers.get("Host") or ""):
                self._send_json({"ok": False, "error": "Forbidden Host header."}, status=HTTPStatus.FORBIDDEN)
                return
            try:
                self._handle_get()
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception:
                logger.exception("Unhandled error in GET %s", self.path)
                self._send_json({"ok": False, "error": "Internal server error."}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def _handle_get(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if path in ("/", "/index.html"):
                html = (STATIC_DIR / "index.html").read_bytes()
                self.send_response(HTTPStatus.OK)
                self._send_security_headers()
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(html)
                return
            if path == "/styles.css":
                css = (STATIC_DIR / "styles.css").read_bytes()
                self.send_response(HTTPStatus.OK)
                self._send_security_headers()
                self.send_header("Content-Type", "text/css; charset=utf-8")
                self.send_header("Content-Length", str(len(css)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(css)
                return
            if path == "/app.js":
                js = (STATIC_DIR / "app.js").read_bytes()
                self.send_response(HTTPStatus.OK)
                self._send_security_headers()
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(js)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(js)
                return
            if path.startswith("/js/") and path.endswith(".js"):
                js_dir = (STATIC_DIR / "js").resolve()
                cand = (STATIC_DIR / path.lstrip("/")).resolve()
                if not cand.is_relative_to(js_dir) or not cand.is_file():
                    self._send_json({"ok": False, "error": "Not found"}, status=HTTPStatus.NOT_FOUND)
                    return
                js_mod = cand.read_bytes()
                self.send_response(HTTPStatus.OK)
                self._send_security_headers()
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(js_mod)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(js_mod)
                return
            if path == "/favicon.ico":
                self.send_response(HTTPStatus.NO_CONTENT)
                self._send_security_headers()
                self.end_headers()
                return
            if path == "/api/state":
                self._send_json(ctrl.get_state())
                return
            if path == "/api/journal/export.csv":
                csv_bytes = export_positions_csv(load_positions(ctrl.positions_path)).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self._send_security_headers()
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="options_lab_journal.csv"')
                self.send_header("Content-Length", str(len(csv_bytes)))
                self.end_headers()
                self.wfile.write(csv_bytes)
                return
            if path == "/api/signals/chart":
                qs = urllib.parse.parse_qs(parsed.query)
                key = (qs.get("key") or [""])[0]
                if not key:
                    self._send_json({"ok": False, "error": "Missing 'key' query parameter"}, status=HTTPStatus.BAD_REQUEST)
                    return
                try:
                    self._send_json({"ok": True, "chart": ctrl.get_signal_chart(key)})
                except KeyError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.NOT_FOUND)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
            if path == "/api/positions/chart":
                qs = urllib.parse.parse_qs(parsed.query)
                pid = (qs.get("id") or [""])[0]
                if not pid:
                    self._send_json({"ok": False, "error": "Missing 'id' query parameter"}, status=HTTPStatus.BAD_REQUEST)
                    return
                try:
                    self._send_json({"ok": True, "chart": ctrl.get_position_chart(pid)})
                except KeyError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.NOT_FOUND)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
            if path == "/api/discovery/search":
                qs = urllib.parse.parse_qs(parsed.query)
                q = (qs.get("q") or [""])[0]
                self._send_json({"ok": True, "results": ctrl.discovery_search(q)})
                return
            if path == "/api/discovery/chart":
                qs = urllib.parse.parse_qs(parsed.query)
                sym = (qs.get("symbol") or [""])[0]
                if not sym:
                    self._send_json({"ok": False, "error": "Missing 'symbol' query parameter"}, status=HTTPStatus.BAD_REQUEST)
                    return
                try:
                    self._send_json({"ok": True, "chart": ctrl.discovery_chart(sym)})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
            if path == "/api/discovery/watchlist":
                self._send_json({"ok": True, "tickers": load_custom_tickers(ctrl.custom_tickers_path)})
                return
            if path == "/api/jdb-feed":
                self._send_json({"ok": True, "feed": build_jdb_feed_payload(ctrl.root_dir)})
                return
            self._send_json({"ok": False, "error": "Not found"}, status=HTTPStatus.NOT_FOUND)

        def _check_csrf(self) -> bool:
            """Reject cross-origin / DNS-rebinding / non-JSON form POSTs."""
            if not _is_allowed_local_host(self.headers.get("Host") or ""):
                return False
            ctype = (self.headers.get("Content-Type") or "").lower()
            if not ctype.startswith("application/json"):
                return False
            if self.headers.get("X-OptionsLab-Client") != "1":
                return False
            origin = (self.headers.get("Origin") or "").strip()
            if origin and not _is_allowed_local_origin(origin):
                return False
            return True

        def do_POST(self) -> None:
            if not self._check_csrf():
                # Drain small unread POST payload so Windows TCP doesn't send RST (WinError 10053) before client reads 403
                try:
                    clen = min(max(0, int(self.headers.get("Content-Length", "0") or "0")), 4096)
                    if clen > 0:
                        self.rfile.read(clen)
                except Exception:
                    pass
                self._send_json(
                    {"ok": False, "error": "Forbidden: JSON Content-Type and X-OptionsLab-Client header required."},
                    status=HTTPStatus.FORBIDDEN,
                )
                return
            body, body_err = self._read_json_body()
            if body_err is not None or body is None:
                status_code, msg = body_err or (int(HTTPStatus.BAD_REQUEST), "Invalid JSON body.")
                self._send_json({"ok": False, "error": msg}, status=status_code)
                return
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                if path == "/api/sync":
                    res = ctrl.sync_now(
                        profile_name=body.get("profile"),
                        refresh_cache=bool(body.get("refresh_cache", False)),
                    )
                    self._send_json({"ok": True, "result": res, "state": ctrl.get_state()})
                    return
                if path == "/api/custom-sync":
                    with ctrl._op_lock:
                        res = ctrl.sync_custom(body)
                        ctrl.poll_now()
                    self._send_json({"ok": True, "result": res, "state": ctrl.get_state()})
                    return
                if path == "/api/poll":
                    res = ctrl.poll_now()
                    self._send_json({"ok": True, "result": res, "state": ctrl.get_state()})
                    return
                if path == "/api/tools/spread-check":
                    res = evaluate_custom_broker_spread(
                        direction=str(body.get("direction", "short")),
                        long_strike=float(body["long_strike"]),
                        short_strike=float(body["short_strike"]),
                        long_bid=float(body["long_bid"]),
                        long_ask=float(body["long_ask"]),
                        short_bid=float(body["short_bid"]),
                        short_ask=float(body["short_ask"]),
                        risk_usd=float(body.get("risk_usd", 500.0)),
                    )
                    self._send_json({"ok": True, "audit": res})
                    return
                if path == "/api/signals/fill":
                    res = ctrl.mark_filled(str(body["signal_key"]), body)
                    self._send_json({"ok": True, "result": res, "state": ctrl.get_state()})
                    return
                if path == "/api/signals/dismiss":
                    res = ctrl.dismiss_signal(str(body["signal_key"]))
                    self._send_json({"ok": True, "result": res, "state": ctrl.get_state()})
                    return
                if path == "/api/positions/close":
                    res = ctrl.close_open_position(str(body["id"]), float(body["pnl"]))
                    self._send_json({"ok": True, "result": res, "state": ctrl.get_state()})
                    return
                if path == "/api/discovery/inspect":
                    sym = str(body.get("symbol", "")).strip()
                    res = ctrl.discovery_inspect_symbol(sym, refresh_cache=bool(body.get("refresh_cache", False)))
                    self._send_json({"ok": True, "item": res})
                    return
                if path == "/api/discovery/scan":
                    res = ctrl.discovery_scan(body)
                    self._send_json({"ok": True, "report": res})
                    return
                if path == "/api/discovery/watchlist":
                    act = str(body.get("action", "add")).lower()
                    sym = str(body.get("symbol", "")).strip()
                    tickers = ctrl.manage_custom_watchlist(
                        act,
                        sym,
                        category=str(body.get("category", "Custom_Discovery")),
                        notes=str(body.get("notes", "")),
                    )
                    self._send_json({"ok": True, "tickers": tickers, "state": ctrl.get_state()})
                    return
                if path == "/api/jdb-feed/ingest":
                    rec = ctrl.jdb_feed_ingest(body)
                    self._send_json({"ok": True, "post": rec, "state": ctrl.get_state()})
                    return
                if path == "/api/jdb-feed/sync":
                    res = ctrl.jdb_feed_sync()
                    self._send_json({"ok": True, "result": res, "state": ctrl.get_state()})
                    return
                if path == "/api/jdb-feed/config":
                    cfg = ctrl.jdb_feed_config(body)
                    self._send_json({"ok": True, "config": cfg, "state": ctrl.get_state()})
                    return
                if path == "/api/jdb-feed/delete":
                    pid = str(body.get("post_id", "")).strip()
                    ctrl.jdb_feed_delete(pid)
                    self._send_json({"ok": True, "state": ctrl.get_state()})
                    return
                if path == "/api/alerts/ack":
                    aid = body.get("id")
                    cnt = ctrl.db.acknowledge_alerts(int(aid) if aid is not None else None)
                    self._send_json({"ok": True, "acknowledged": cnt, "state": ctrl.get_state()})
                    return
                if path == "/api/actions/send-digest":
                    res = ctrl.send_digest(
                        digest_type=str(body.get("digest_type", "auto")),
                        force=bool(body.get("force", True)),
                    )
                    self._send_json({"ok": True, "result": res, "state": ctrl.get_state()})
                    return
                self._send_json({"ok": False, "error": "Unknown endpoint"}, status=HTTPStatus.NOT_FOUND)
            except (ValueError, KeyError, TypeError) as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception:
                logger.exception("Unhandled error in POST %s", path)
                self._send_json({"ok": False, "error": "Internal server error."}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    return Handler


def run_web_app(
    root_dir: Path,
    profile_name: Optional[str] = None,
    host: str = "127.0.0.1",
    port: int = 8080,
    poll_interval_sec: int = 300,
    market_hours_only: bool = True,
    open_browser: bool = True,
    initial_sync: bool = True,
    profile_override: Optional[dict[str, Any]] = None,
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
    server = ThreadingHTTPServer((host, port), _make_handler(ctrl))
    url = f"http://{host}:{port}"
    print(f"\n=== Options Lab Signal-to-Entry App running at {url} ===", flush=True)
    print(f"Profile: {ctrl.active_profile} | Fast Poll: every {poll_interval_sec}s | Press Ctrl+C to stop.\n", flush=True)
    browser_timer: Optional[threading.Timer] = None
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
    profile_name: Optional[str] = None,
    poll_interval_sec: int = 300,
    market_hours_only: bool = False,
    once: bool = False,
    refresh_cache: bool = False,
    profile_override: Optional[dict[str, Any]] = None,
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
