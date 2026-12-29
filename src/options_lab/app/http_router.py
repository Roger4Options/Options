"""
HTTP Router, Security Headers, CSRF Guard & Static Asset Server for Options Lab Web UI.

Uses declarative route tables (`_GET_API_ROUTES` / `_POST_API_ROUTES`) so transport
and security enforcement stay concise and decoupled from endpoint dispatch.
"""

from __future__ import annotations

import json
import logging
import urllib.parse
from collections.abc import Callable, Mapping
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any

from options_lab.app.discovery import load_custom_tickers
from options_lab.app.jdb_feed import build_jdb_feed_payload
from options_lab.app.journal import export_positions_csv
from options_lab.app.visualizer import evaluate_custom_broker_spread
from options_lab.core.types import ApiResponseDict
from options_lab.portfolio.positions import load_positions

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent / "static"
ALLOWED_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
CSP_HEADER = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
)

_STATIC_FILES: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}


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


# ---------------------------------------------------------------------------
# Declarative GET Route Handlers
# ---------------------------------------------------------------------------


def _get_state(h: Any, ctrl: Any, _qs: dict[str, list[str]]) -> None:
    h._send_json(ctrl.get_state())


def _get_journal_csv(h: Any, ctrl: Any, qs: dict[str, list[str]]) -> None:
    raw_yr = (qs.get("year") or [""])[0].strip()
    year: str | None = None
    if raw_yr and raw_yr.upper() != "ALL":
        if not (len(raw_yr) == 4 and raw_yr.isdigit()):
            h._send_json({"ok": False, "error": "Invalid 'year' parameter (expected 4-digit YYYY)."}, status=HTTPStatus.BAD_REQUEST)
            return
        year = raw_yr
    taxable_only = (qs.get("taxable_only") or [""])[0].strip().lower() in ("1", "true", "yes")
    csv_bytes = export_positions_csv(
        load_positions(ctrl.positions_path),
        year=year,
        taxable_only=taxable_only,
    ).encode("utf-8")
    fname = f"options_lab_pit38_{year or 'all'}.csv" if taxable_only else (f"options_lab_journal_{year}.csv" if year else "options_lab_journal.csv")
    h._send_bytes(
        csv_bytes,
        "text/csv; charset=utf-8",
        extra_headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


def _get_signal_chart(h: Any, ctrl: Any, qs: dict[str, list[str]]) -> None:
    key = (qs.get("key") or [""])[0]
    if not key:
        h._send_json({"ok": False, "error": "Missing 'key' query parameter"}, status=HTTPStatus.BAD_REQUEST)
        return
    try:
        h._send_json({"ok": True, "chart": ctrl.get_signal_chart(key)})
    except KeyError as exc:
        h._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.NOT_FOUND)
    except ValueError as exc:
        h._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)


def _get_position_chart(h: Any, ctrl: Any, qs: dict[str, list[str]]) -> None:
    pid = (qs.get("id") or [""])[0]
    if not pid:
        h._send_json({"ok": False, "error": "Missing 'id' query parameter"}, status=HTTPStatus.BAD_REQUEST)
        return
    try:
        h._send_json({"ok": True, "chart": ctrl.get_position_chart(pid)})
    except KeyError as exc:
        h._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.NOT_FOUND)
    except ValueError as exc:
        h._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)


def _get_discovery_search(h: Any, ctrl: Any, qs: dict[str, list[str]]) -> None:
    q = (qs.get("q") or [""])[0]
    h._send_json({"ok": True, "results": ctrl.discovery_search(q)})


def _get_discovery_chart(h: Any, ctrl: Any, qs: dict[str, list[str]]) -> None:
    sym = (qs.get("symbol") or [""])[0]
    if not sym:
        h._send_json({"ok": False, "error": "Missing 'symbol' query parameter"}, status=HTTPStatus.BAD_REQUEST)
        return
    try:
        h._send_json({"ok": True, "chart": ctrl.discovery_chart(sym)})
    except ValueError as exc:
        h._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)


def _get_discovery_watchlist(h: Any, ctrl: Any, _qs: dict[str, list[str]]) -> None:
    h._send_json({"ok": True, "tickers": load_custom_tickers(ctrl.custom_tickers_path)})


def _get_jdb_feed(h: Any, ctrl: Any, _qs: dict[str, list[str]]) -> None:
    h._send_json({"ok": True, "feed": build_jdb_feed_payload(ctrl.root_dir)})


def _get_broker_status(h: Any, ctrl: Any, _qs: dict[str, list[str]]) -> None:
    h._send_json({"ok": True, "broker_status": ctrl.get_broker_status()})


def _get_broker_tws_status(h: Any, ctrl: Any, _qs: dict[str, list[str]]) -> None:
    h._send_json({"ok": True, "tws_status": ctrl.get_tws_status()})


_GET_API_ROUTES: dict[str, Callable[[Any, Any, dict[str, list[str]]], None]] = {
    "/api/state": _get_state,
    "/api/journal/export.csv": _get_journal_csv,
    "/api/signals/chart": _get_signal_chart,
    "/api/positions/chart": _get_position_chart,
    "/api/discovery/search": _get_discovery_search,
    "/api/discovery/chart": _get_discovery_chart,
    "/api/discovery/watchlist": _get_discovery_watchlist,
    "/api/jdb-feed": _get_jdb_feed,
    "/api/broker/status": _get_broker_status,
    "/api/broker/tws/status": _get_broker_tws_status,
}


# ---------------------------------------------------------------------------
# Declarative POST Route Handlers
# ---------------------------------------------------------------------------


def _post_sync(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    res = ctrl.sync_now(profile_name=body.get("profile"), refresh_cache=bool(body.get("refresh_cache", False)))
    return {"ok": True, "result": res, "state": ctrl.get_state()}


def _post_custom_sync(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    with ctrl._op_lock:
        res = ctrl.sync_custom(body)
        ctrl.poll_now()
    return {"ok": True, "result": res, "state": ctrl.get_state()}


def _post_poll(ctrl: Any, _body: Mapping[str, Any]) -> ApiResponseDict:
    res = ctrl.poll_now()
    return {"ok": True, "result": res, "state": ctrl.get_state()}


def _post_spread_check(_ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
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
    return {"ok": True, "audit": res}


def _post_signals_fill(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    res = ctrl.mark_filled(str(body["signal_key"]), body)
    return {"ok": True, "result": res, "state": ctrl.get_state()}


def _post_signals_dismiss(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    res = ctrl.dismiss_signal(str(body["signal_key"]))
    return {"ok": True, "result": res, "state": ctrl.get_state()}


def _post_positions_close(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    res = ctrl.close_open_position(str(body["id"]), float(body["pnl"]))
    return {"ok": True, "result": res, "state": ctrl.get_state()}


def _post_positions_delete(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    res = ctrl.delete_open_position(str(body["id"]))
    return {"ok": True, "result": res, "state": ctrl.get_state()}


def _post_positions_add(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    res = ctrl.log_manual_position(body)
    return {"ok": True, "result": res, "state": ctrl.get_state()}


def _post_positions_edit(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    res = ctrl.edit_open_position(body)
    return {"ok": True, "result": res, "state": ctrl.get_state()}


def _post_discovery_inspect(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    sym = str(body.get("symbol", "")).strip()
    res = ctrl.discovery_inspect_symbol(sym, refresh_cache=bool(body.get("refresh_cache", False)))
    return {"ok": True, "item": res}


def _post_discovery_scan(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    return {"ok": True, "report": ctrl.discovery_scan(body)}


def _post_discovery_watchlist(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    act = str(body.get("action", "add")).lower()
    sym = str(body.get("symbol", "")).strip()
    tickers = ctrl.manage_custom_watchlist(
        act,
        sym,
        category=str(body.get("category", "Custom_Discovery")),
        notes=str(body.get("notes", "")),
    )
    return {"ok": True, "tickers": tickers, "state": ctrl.get_state()}


def _post_jdb_feed_ingest(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    return {"ok": True, "post": ctrl.jdb_feed_ingest(body), "state": ctrl.get_state()}


def _post_jdb_feed_sync(ctrl: Any, _body: Mapping[str, Any]) -> ApiResponseDict:
    return {"ok": True, "result": ctrl.jdb_feed_sync(), "state": ctrl.get_state()}


def _post_jdb_feed_config(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    return {"ok": True, "config": ctrl.jdb_feed_config(body), "state": ctrl.get_state()}


def _post_jdb_feed_delete(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    ctrl.jdb_feed_delete(str(body.get("post_id", "")).strip())
    return {"ok": True, "state": ctrl.get_state()}


def _post_alerts_ack(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    aid = body.get("id")
    cnt = ctrl.db.acknowledge_alerts(int(aid) if aid is not None else None)
    return {"ok": True, "acknowledged": cnt, "state": ctrl.get_state()}


def _post_send_digest(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    res = ctrl.send_digest(digest_type=str(body.get("digest_type", "auto")), force=bool(body.get("force", True)))
    return {"ok": True, "result": res, "state": ctrl.get_state()}


def _post_strategy_board_settings(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    res = ctrl.update_strategy_board_settings(body)
    return {"ok": True, "result": res, "state": ctrl.get_state()}


def _post_broker_preview(ctrl: Any, _body: Mapping[str, Any]) -> ApiResponseDict:
    diff = ctrl.preview_broker_sync()
    return {"ok": True, "diff": diff}


def _post_broker_sync(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    diff = ctrl.apply_broker_sync(
        update_haa_ibkr=bool(body.get("update_haa_ibkr", False)),
        update_usd_pln=bool(body.get("update_usd_pln", False)),
    )
    return {"ok": True, "diff": diff, "state": ctrl.get_state()}


def _post_broker_tws_connect(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    tws_status = ctrl.probe_tws_connection(body)
    return {"ok": True, "tws_status": tws_status, "state": ctrl.get_state()}


def _post_broker_quote_chain(ctrl: Any, body: Mapping[str, Any]) -> ApiResponseDict:
    chain = ctrl.quote_broker_chain(body)
    return {"ok": True, "chain": chain}


def _post_broker_tws_refresh_mtm(ctrl: Any, _body: Mapping[str, Any]) -> ApiResponseDict:
    mtm = ctrl.refresh_open_positions_mtm()
    return {"ok": True, "mtm": mtm, "state": ctrl.get_state()}


_POST_API_ROUTES: dict[str, Callable[[Any, Mapping[str, Any]], ApiResponseDict]] = {
    "/api/sync": _post_sync,
    "/api/custom-sync": _post_custom_sync,
    "/api/poll": _post_poll,
    "/api/strategy-board/settings": _post_strategy_board_settings,
    "/api/broker/preview": _post_broker_preview,
    "/api/broker/sync": _post_broker_sync,
    "/api/broker/tws/connect": _post_broker_tws_connect,
    "/api/broker/tws/refresh-mtm": _post_broker_tws_refresh_mtm,
    "/api/broker/quote-chain": _post_broker_quote_chain,
    "/api/tools/spread-check": _post_spread_check,
    "/api/signals/fill": _post_signals_fill,
    "/api/signals/dismiss": _post_signals_dismiss,
    "/api/positions/add": _post_positions_add,
    "/api/positions/edit": _post_positions_edit,
    "/api/positions/close": _post_positions_close,
    "/api/positions/delete": _post_positions_delete,
    "/api/discovery/inspect": _post_discovery_inspect,
    "/api/discovery/scan": _post_discovery_scan,
    "/api/discovery/watchlist": _post_discovery_watchlist,
    "/api/jdb-feed/ingest": _post_jdb_feed_ingest,
    "/api/jdb-feed/sync": _post_jdb_feed_sync,
    "/api/jdb-feed/config": _post_jdb_feed_config,
    "/api/jdb-feed/delete": _post_jdb_feed_delete,
    "/api/alerts/ack": _post_alerts_ack,
    "/api/actions/send-digest": _post_send_digest,
}


def _handle_post_exception(h: Any, path: str, exc: Exception) -> None:
    if isinstance(exc, BrokenPipeError | ConnectionResetError | ConnectionAbortedError):
        logger.debug("Client aborted POST %s", path)
        return
    if isinstance(exc, ValueError | KeyError | TypeError):
        h._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
        return
    if isinstance(exc, RuntimeError) and path.startswith("/api/broker/"):
        logger.warning("Broker request failed on %s: %s", path, exc)
        h._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_GATEWAY)
        return
    logger.exception("Unhandled error in POST %s", path)
    h._send_json({"ok": False, "error": "Internal server error."}, status=HTTPStatus.INTERNAL_SERVER_ERROR)


def _make_handler(ctrl: Any) -> type[BaseHTTPRequestHandler]:
    """Create a hardened localhost-only BaseHTTPRequestHandler bound to `ctrl`."""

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
            self.send_header("Content-Security-Policy", CSP_HEADER)

        def _send_bytes(
            self,
            raw: bytes,
            content_type: str,
            status: int = HTTPStatus.OK,
            *,
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            try:
                self.send_response(status)
                self._send_security_headers()
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                if extra_headers:
                    for hk, hv in extra_headers.items():
                        self.send_header(hk, hv)
                self.end_headers()
                if raw:
                    self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                logger.debug("Client disconnected while sending response for %s", self.path)

        def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
            raw = json.dumps(payload, allow_nan=False).encode("utf-8")
            self._send_bytes(raw, "application/json; charset=utf-8", status=status)

        def _read_json_body(self) -> tuple[dict[str, Any] | None, tuple[int, str] | None]:
            """Parse JSON request body strictly (reject malformed JSON or >1 MB payloads)."""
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

        def _try_serve_static(self, path: str) -> bool:
            static_hit = _STATIC_FILES.get(path)
            if static_hit is not None:
                fname, ctype = static_hit
                self._send_bytes((STATIC_DIR / fname).read_bytes(), ctype)
                return True
            if path.startswith("/js/") and path.endswith(".js"):
                js_dir = (STATIC_DIR / "js").resolve()
                cand = (STATIC_DIR / path.lstrip("/")).resolve()
                if not cand.is_relative_to(js_dir) or not cand.is_file():
                    self._send_json({"ok": False, "error": "Not found"}, status=HTTPStatus.NOT_FOUND)
                    return True
                self._send_bytes(cand.read_bytes(), "application/javascript; charset=utf-8")
                return True
            if path == "/favicon.ico":
                self._send_bytes(b"", "image/x-icon", status=HTTPStatus.NO_CONTENT)
                return True
            return False

        def do_GET(self) -> None:
            if not _is_allowed_local_host(self.headers.get("Host") or ""):
                self._send_json({"ok": False, "error": "Forbidden Host header."}, status=HTTPStatus.FORBIDDEN)
                return
            try:
                parsed = urllib.parse.urlparse(self.path)
                if self._try_serve_static(parsed.path):
                    return
                handler_fn = _GET_API_ROUTES.get(parsed.path)
                if handler_fn is None:
                    self._send_json({"ok": False, "error": "Not found"}, status=HTTPStatus.NOT_FOUND)
                    return
                handler_fn(self, ctrl, urllib.parse.parse_qs(parsed.query))
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                logger.debug("Client aborted GET %s", self.path)
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception:
                logger.exception("Unhandled error in GET %s", self.path)
                self._send_json({"ok": False, "error": "Internal server error."}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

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
                try:
                    clen = min(max(0, int(self.headers.get("Content-Length", "0") or "0")), 4096)
                    if clen > 0:
                        self.rfile.read(clen)
                except (OSError, ValueError):
                    pass  # Best-effort drain before returning 403
                self._send_json(
                    {"ok": False, "error": "Forbidden: JSON Content-Type and X-OptionsLab-Client header required."},
                    status=HTTPStatus.FORBIDDEN,
                )
                return
            try:
                body, body_err = self._read_json_body()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                logger.debug("Client aborted POST body read for %s", self.path)
                return
            if body_err is not None or body is None:
                status_code, msg = body_err or (int(HTTPStatus.BAD_REQUEST), "Invalid JSON body.")
                self._send_json({"ok": False, "error": msg}, status=status_code)
                return
            path = urllib.parse.urlparse(self.path).path
            handler_fn = _POST_API_ROUTES.get(path)
            if handler_fn is None:
                self._send_json({"ok": False, "error": "Unknown endpoint"}, status=HTTPStatus.NOT_FOUND)
                return
            try:
                self._send_json(handler_fn(ctrl, body))
            except Exception as exc:
                _handle_post_exception(self, path, exc)

    return Handler
