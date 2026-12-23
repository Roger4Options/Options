"""
HTTP Router, Security Headers, CSRF Guard & Static Asset Server for Options Lab Web UI.

Extracted from `web.py` so HTTP transport/security concerns stay cleanly decoupled
from `SignalAppController` orchestration.
"""

from __future__ import annotations

import json
import logging
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any

from options_lab.app.discovery import load_custom_tickers
from options_lab.app.jdb_feed import build_jdb_feed_payload
from options_lab.app.journal import export_positions_csv
from options_lab.app.visualizer import evaluate_custom_broker_spread
from options_lab.portfolio.positions import load_positions

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent / "static"
ALLOWED_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
CSP_HEADER = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
)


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

        def _send_bytes(self, raw: bytes, content_type: str, status: int = HTTPStatus.OK, *, extra_headers: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self._send_security_headers()
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for hk, hv in extra_headers.items():
                    self.send_header(hk, hv)
            self.end_headers()
            self.wfile.write(raw)

        def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
            self._send_bytes(json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8", status=status)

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
            if path in ("/", "/index.html"):
                self._send_bytes((STATIC_DIR / "index.html").read_bytes(), "text/html; charset=utf-8")
                return True
            if path == "/styles.css":
                self._send_bytes((STATIC_DIR / "styles.css").read_bytes(), "text/css; charset=utf-8")
                return True
            if path == "/app.js":
                self._send_bytes((STATIC_DIR / "app.js").read_bytes(), "application/javascript; charset=utf-8")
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
                self.send_response(HTTPStatus.NO_CONTENT)
                self._send_security_headers()
                self.end_headers()
                return True
            return False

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
            if self._try_serve_static(path):
                return
            if path == "/api/state":
                self._send_json(ctrl.get_state())
                return
            if path == "/api/journal/export.csv":
                csv_bytes = export_positions_csv(load_positions(ctrl.positions_path)).encode("utf-8")
                self._send_bytes(
                    csv_bytes,
                    "text/csv; charset=utf-8",
                    extra_headers={"Content-Disposition": 'attachment; filename="options_lab_journal.csv"'},
                )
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
            path = urllib.parse.urlparse(self.path).path
            try:
                self._handle_post(path, body)
            except (ValueError, KeyError, TypeError) as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception:
                logger.exception("Unhandled error in POST %s", path)
                self._send_json({"ok": False, "error": "Internal server error."}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def _handle_post(self, path: str, body: dict[str, Any]) -> None:
            if path == "/api/sync":
                res = ctrl.sync_now(profile_name=body.get("profile"), refresh_cache=bool(body.get("refresh_cache", False)))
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
                    act, sym, category=str(body.get("category", "Custom_Discovery")), notes=str(body.get("notes", "")),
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
                ctrl.jdb_feed_delete(str(body.get("post_id", "")).strip())
                self._send_json({"ok": True, "state": ctrl.get_state()})
                return
            if path == "/api/alerts/ack":
                aid = body.get("id")
                cnt = ctrl.db.acknowledge_alerts(int(aid) if aid is not None else None)
                self._send_json({"ok": True, "acknowledged": cnt, "state": ctrl.get_state()})
                return
            if path == "/api/actions/send-digest":
                res = ctrl.send_digest(digest_type=str(body.get("digest_type", "auto")), force=bool(body.get("force", True)))
                self._send_json({"ok": True, "result": res, "state": ctrl.get_state()})
                return
            self._send_json({"ok": False, "error": "Unknown endpoint"}, status=HTTPStatus.NOT_FOUND)

    return Handler
