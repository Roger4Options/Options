"""Local Signal-to-Entry Web Application & Background Intraday Watcher (pure Python stdlib)."""

from __future__ import annotations

import json
import threading
import time
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional

from options_lab.app.db import SignalDB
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
from options_lab.portfolio.positions import add_position, close_position, load_positions

STATIC_DIR = Path(__file__).resolve().parent / "static"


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
    ) -> None:
        self.root_dir = root_dir
        self.profiles_path = root_dir / "config" / "profiles.json"
        self.alerts_cfg_path = root_dir / "config" / "alerts.json"
        self.cache_dir = root_dir / "data" / "cache"
        self.positions_path = positions_path or (root_dir / "data" / "positions.json")
        self.db = SignalDB(db_path or (root_dir / "data" / "signals.db"))
        self.notifier = AlertNotifier(load_alert_config(self.alerts_cfg_path))
        self.poll_interval_sec = max(30, poll_interval_sec)
        self.market_hours_only = market_hours_only
        self.profile_override = profile_override
        self._op_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        default_name = (profile_override.get("name") if profile_override else None) or profile_name or self.db.get_meta("active_profile") or "small_20k"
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
        account = max(500.0, float(body.get("account", 20000.0)))
        tf_cap = account if strategy_mode == "timeflies_only" else (0.0 if strategy_mode in ("jdb_only", "mean_reversion_only") else float(body.get("timeflies_capital", 3000.0)))
        tf_bp = 0.0 if strategy_mode in ("jdb_only", "mean_reversion_only") else float(body.get("timeflies_bp", min(1000.0, tf_cap)))
        jdb_risk = float(body.get("jdb_risk", 0.02))
        jdb_inst = str(body.get("jdb_instrument", "both"))
        refresh = bool(body.get("refresh_cache", False))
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
            "jdb_watchlist": str(body.get("watchlist", "config/watchlists/jdb_50.json")),
            "allow_large_barbell": True,  # User explicitly chose Both in Custom Setup UI
            "description": f"Custom UI ({strategy_mode}{' + MR' if enable_mr and strategy_mode != 'mean_reversion_only' else ''}): ${account:,.0f}",
        }
        self.profile_override = override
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
        positions = load_positions(self.positions_path)
        pos = next((p for p in positions if p.id == pos_id), None)
        if pos is None:
            raise KeyError(f"Position not found: {pos_id}")
        raw_q = self.db.get_meta("last_live_quotes_json") or "{}"
        try:
            quotes = json.loads(raw_q)
        except Exception:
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
        return build_dashboard_snapshot(self.db, self.profiles_path, self.positions_path)

    def mark_filled(self, signal_key: str, body: dict[str, Any]) -> dict[str, Any]:
        sig = self.db.get_signal(signal_key)
        if sig is None:
            raise KeyError(f"Signal not found: {signal_key}")
        payload = sig.get("payload", {})
        qty = int(body.get("qty", payload.get("recommended_qty", payload.get("recommended_lots", 1))))
        combo_a_bp = float(body.get("combo_a_bp_usd") or 0.0)
        combo_b_bp = float(body.get("combo_b_bp_usd") or 0.0)
        if combo_a_bp > 0 or combo_b_bp > 0:
            bp = round(combo_a_bp + combo_b_bp, 2)
        else:
            bp = float(body.get("buying_power_usd", payload.get("recommended_bp_usd", payload.get("deployed_bp_usd", payload.get("default_risk_usd", 500.0)))))
        default_risk = round(bp * 0.18, 2) if (sig["sleeve"] == "timeflies" and (combo_a_bp > 0 or combo_b_bp > 0)) else payload.get("recommended_risk_usd", payload.get("risk_usd", payload.get("default_risk_usd", 500.0)))
        risk = float(body.get("risk_usd", default_risk))
        inst = str(body.get("instrument", payload.get("recommended_instrument", "option_5leg" if sig["sleeve"] == "timeflies" else "option_spread")))
        notes = str(body.get("notes", sig.get("execution_summary", "")))
        if (combo_a_bp > 0 or combo_b_bp > 0) and "Combo A BP:" not in notes:
            notes = f"{notes} | Combo A BP: ${combo_a_bp:,.0f} + Combo B BP: ${combo_b_bp:,.0f}"
        notes = notes[:240]
        entry_px = float(body.get("entry_price", sig["last_price"] or sig["trigger_price"]))
        stop_px = float(body.get("stop_price", sig["stop_price"])) if sig["stop_price"] else None
        k1_px = float(body.get("k1_price", sig["k1_price"])) if sig["k1_price"] else None
        target_px = float(body.get("target_price", sig["target_price"])) if sig["target_price"] else None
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
        ok = self.db.set_signal_status(signal_key, "DISMISSED")
        if not ok:
            raise KeyError(f"Signal not found: {signal_key}")
        return {"signal_key": signal_key, "status": "DISMISSED"}

    def close_open_position(self, pos_id: str, realized_pnl: float) -> dict[str, Any]:
        closed = close_position(self.positions_path, pos_id, realized_pnl_usd=realized_pnl)
        self.db.add_alert(
            "INFO",
            pos_id,
            closed.symbol,
            "CLOSED",
            f"CLOSED: {closed.symbol} ({pos_id}) PnL ${realized_pnl:+,.2f}",
            f"Closed on {closed.exit_date} with realized net PnL ${realized_pnl:+,.2f}.",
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
                    self.db.set_meta("last_error", str(exc)[:240])

        self._thread = threading.Thread(target=_loop, name="options-lab-watcher", daemon=True)
        self._thread.start()

    def stop_background_watcher(self) -> None:
        self._stop_event.set()
        self.db.set_meta("watcher_running", "false")


def _make_handler(ctrl: SignalAppController) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return  # Keep terminal clean for signal alerts

        def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            try:
                return json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                return {}

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if path in ("/", "/index.html"):
                html = (STATIC_DIR / "index.html").read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
                return
            if path == "/favicon.ico":
                self.send_response(HTTPStatus.NO_CONTENT)
                self.end_headers()
                return
            if path == "/api/state":
                self._send_json(ctrl.get_state())
                return
            if path == "/api/journal/export.csv":
                csv_bytes = export_positions_csv(load_positions(ctrl.positions_path)).encode("utf-8")
                self.send_response(HTTPStatus.OK)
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
            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

        def _check_csrf(self) -> bool:
            """Reject cross-origin / non-JSON form POSTs (#14 CSRF hardening)."""
            ctype = (self.headers.get("Content-Type") or "").lower()
            if not ctype.startswith("application/json"):
                return False
            if self.headers.get("X-OptionsLab-Client") != "1":
                return False
            origin = (self.headers.get("Origin") or "").lower()
            if origin and not (origin.startswith("http://127.0.0.1") or origin.startswith("http://localhost")):
                return False
            return True

        def do_POST(self) -> None:
            body = self._read_json_body()
            if not self._check_csrf():
                self._send_json(
                    {"ok": False, "error": "Forbidden: JSON Content-Type and X-OptionsLab-Client header required."},
                    status=HTTPStatus.FORBIDDEN,
                )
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
                self._send_json({"error": "Unknown endpoint"}, status=HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)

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
    if open_browser:
        def _safe_open() -> None:
            try:
                webbrowser.open(url)
            except Exception:
                pass
        threading.Timer(0.6, _safe_open).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[App] Shutting down watcher and server...", flush=True)
    finally:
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
        return 0
    print(f"[Watch] Polling every {poll_interval_sec}s (Ctrl+C to stop)...", flush=True)
    try:
        while True:
            time.sleep(poll_interval_sec)
            if not market_hours_only or is_us_market_hours():
                _tick()
    except KeyboardInterrupt:
        print("\n[Watch] Stopped.")
    return 0
