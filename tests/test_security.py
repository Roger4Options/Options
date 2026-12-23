"""Security hardening regression tests (path traversal, CSRF/Host, headers, CSV formula, notifier, scheduler, input bounds)."""

from __future__ import annotations

import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from options_lab.app.journal import export_positions_csv  # noqa: E402
from options_lab.app.notifier import AlertConfig, AlertNotifier, _is_safe_https_url  # noqa: E402
from options_lab.app.scheduler import build_windows_scheduler_spec  # noqa: E402
from options_lab.app.web import (  # noqa: E402
    SignalAppController,
    _finite_float,
    _is_allowed_local_host,
    _is_allowed_local_origin,
    _make_handler,
    _validate_watchlist_path,
)
from options_lab.portfolio.positions import Position  # noqa: E402


class TestSecurityHardening(unittest.TestCase):
    def test_watchlist_path_traversal_blocked(self) -> None:
        ok_path = _validate_watchlist_path(ROOT, "config/watchlists/jdb_50.json")
        self.assertEqual(ok_path, "config/watchlists/jdb_50.json")
        for bad in ("../profiles.json", "config/profiles.json", "../../etc/passwd", str(ROOT / "README.md")):
            with self.assertRaises(ValueError):
                _validate_watchlist_path(ROOT, bad)

    def test_origin_prefix_bypass_and_host_rebinding_blocked(self) -> None:
        self.assertTrue(_is_allowed_local_origin("http://127.0.0.1:8080"))
        self.assertTrue(_is_allowed_local_origin("http://localhost:8080"))
        self.assertFalse(_is_allowed_local_origin("http://localhost.evil.example"))
        self.assertFalse(_is_allowed_local_origin("http://127.0.0.1.evil.example"))
        self.assertFalse(_is_allowed_local_origin("https://localhost:8080"))

        self.assertTrue(_is_allowed_local_host("127.0.0.1:8080"))
        self.assertTrue(_is_allowed_local_host("localhost:8080"))
        self.assertFalse(_is_allowed_local_host("evil.example:8080"))
        self.assertFalse(_is_allowed_local_host("localhost.evil.example:8080"))

    def test_http_security_headers_and_host_enforcement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ctrl = SignalAppController(ROOT, db_path=Path(tmp) / "s.db", positions_path=Path(tmp) / "p.json")
            srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(ctrl))
            port = srv.server_address[1]
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as resp:
                    self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
                    self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")
                    self.assertEqual(resp.headers.get("Referrer-Policy"), "no-referrer")
                    self.assertIn("default-src 'self'", resp.headers.get("Content-Security-Policy", ""))

                # Reject spoofed Origin prefix bypass on POST
                req_bad_origin = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/alerts/ack",
                    data=b"{}",
                    headers={
                        "Content-Type": "application/json",
                        "X-OptionsLab-Client": "1",
                        "Origin": "http://localhost.evil.example",
                    },
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req_bad_origin, timeout=5)
                self.assertEqual(ctx.exception.code, 403)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_scheduler_rejects_unsafe_profile_characters(self) -> None:
        spec = build_windows_scheduler_spec(ROOT, python_exe="python", profile="small_20k-custom_1")
        self.assertEqual(spec["profile"], "small_20k-custom_1")
        for bad in ("small_20k; whoami", "a & calc", "../bad", "space name"):
            with self.assertRaises(ValueError):
                build_windows_scheduler_spec(ROOT, python_exe="python", profile=bad)

    def test_notifier_https_scheme_and_encoded_command(self) -> None:
        self.assertTrue(_is_safe_https_url("https://discord.com/api/webhooks/123/abc"))
        self.assertFalse(_is_safe_https_url("file:///etc/passwd"))
        self.assertFalse(_is_safe_https_url("http://discord.com/api/webhooks/123/abc"))

        n_bad = AlertNotifier(AlertConfig(console_enabled=False, discord_webhook_url="file:///etc/passwd"))
        res = n_bad.send("Alert", "Body", severity="INFO")
        self.assertFalse(res.get("discord"))

        n_win = AlertNotifier(AlertConfig(console_enabled=False, desktop_notifications_enabled=True))
        with mock.patch.object(sys, "platform", "win32"), mock.patch("subprocess.Popen") as popen:
            n_win.send("Title\nLine2\u2019; calc", "Body\r\nEvil", severity="ACTION")
            cmd = popen.call_args[0][0]
            env = popen.call_args.kwargs.get("env") or {}
            # Static PowerShell script reads untrusted title/body solely from environment variables
            self.assertIn("$env:OL_NOTIFY_TITLE", cmd[-1])
            self.assertIn("$env:OL_NOTIFY_MSG", cmd[-1])
            self.assertNotIn("Evil", cmd[-1])
            self.assertNotIn("calc", cmd[-1])
            self.assertIn("Title", env.get("OL_NOTIFY_TITLE", ""))
            self.assertIn("Evil", env.get("OL_NOTIFY_MSG", ""))

    def test_csv_formula_injection_neutralized(self) -> None:
        p = Position(
            id="JDB-2026-12-19-SPY",
            sleeve="jdb",
            status="open",
            symbol="SPY",
            category="=HYPERLINK(\"http://x\")",
            instrument="option_spread",
            direction="short",
            qty=1,
            entry_date="2026-12-19",
            buying_power_usd=500.0,
            risk_usd=500.0,
            notes="+CMD|' /C calc'!A0",
        )
        csv_text = export_positions_csv([p])
        self.assertIn("'=HYPERLINK", csv_text)
        self.assertIn("'+CMD", csv_text)

    def test_finite_float_rejects_nan_and_inf(self) -> None:
        self.assertEqual(_finite_float("12.5", "x", min_val=0.0), 12.5)
        for bad in ("nan", "inf", "-inf", -1.0):
            with self.assertRaises(ValueError):
                _finite_float(bad, "x", min_val=0.0)


if __name__ == "__main__":
    unittest.main()
