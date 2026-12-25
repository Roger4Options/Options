"""Zero-dependency multi-channel alert dispatcher (Console, Cross-Platform Desktop Notification, Telegram, Discord)."""

from __future__ import annotations

import dataclasses
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.error
from pathlib import Path

from options_lab.core.http import safe_http_post_json, validate_public_https_url

logger = logging.getLogger(__name__)
_TELEGRAM_TOKEN_RE = re.compile(r"^[0-9]{4,20}:[A-Za-z0-9_-]{16,128}$")


def _spawn_reaped(cmd: list[str], *, env: dict[str, str] | None = None) -> bool:
    """Spawn a non-blocking subprocess and reap it in a daemon thread to avoid zombies."""
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
        )
    except OSError:
        return False

    def _wait() -> None:
        try:
            proc.wait(timeout=15)
        except (subprocess.SubprocessError, OSError):
            pass

    threading.Thread(target=_wait, daemon=True).start()
    return True


def _sanitize_notification_text(text: str, max_len: int) -> str:
    """Strip ASCII control characters and collapse whitespace before passing to OS notification tools."""
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", " ", str(text or "")).strip()
    return cleaned[:max_len]


def _is_safe_https_url(url: str) -> bool:
    try:
        return bool(validate_public_https_url(url, resolve_dns=False))
    except ValueError:
        return False


@dataclasses.dataclass
class AlertConfig:
    console_enabled: bool = True
    windows_toast_enabled: bool = False          # Legacy alias for desktop_notifications_enabled
    desktop_notifications_enabled: bool = False  # Cross-platform: Windows Balloon / macOS osascript / Linux notify-send
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    discord_webhook_url: str = ""


def load_alert_config(path: Path | None = None) -> AlertConfig:
    cfg = AlertConfig()
    if path is not None and path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                logger.warning("Ignoring non-object alert config in %s", path)
                raw = {}
            cfg.console_enabled = bool(raw.get("console_enabled", True))
            cfg.windows_toast_enabled = bool(raw.get("windows_toast_enabled", False))
            cfg.desktop_notifications_enabled = bool(
                raw.get("desktop_notifications_enabled", cfg.windows_toast_enabled)
            )
            cfg.telegram_bot_token = str(raw.get("telegram_bot_token", "") or "")
            cfg.telegram_chat_id = str(raw.get("telegram_chat_id", "") or "")
            cfg.discord_webhook_url = str(raw.get("discord_webhook_url", "") or "")
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            logger.warning("Failed to load alert config %s: %s", path, exc)

    # Environment variables always override JSON config if set
    cfg.telegram_bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", cfg.telegram_bot_token)
    cfg.telegram_chat_id = os.environ.get("TELEGRAM_CHAT_ID", cfg.telegram_chat_id)
    cfg.discord_webhook_url = os.environ.get("DISCORD_WEBHOOK_URL", cfg.discord_webhook_url)
    return cfg


class AlertNotifier:
    """Dispatches non-blocking push alerts to configured channels without crashing the watcher."""

    def __init__(self, cfg: AlertConfig | None = None) -> None:
        self.cfg = cfg or AlertConfig()

    def send(self, title: str, message: str, severity: str = "ACTION") -> dict[str, bool]:
        results: dict[str, bool] = {}
        if self.cfg.console_enabled:
            prefix = ">>> [ENTRY/ACTION]" if severity == "ACTION" else f"    [{severity}]"
            print(f"{prefix} {title} | {message}", flush=True)
            results["console"] = True

        if self.cfg.telegram_bot_token and self.cfg.telegram_chat_id:
            results["telegram"] = self._send_telegram(title, message)

        if self.cfg.discord_webhook_url:
            results["discord"] = self._send_discord(title, message, severity)

        desktop_on = self.cfg.desktop_notifications_enabled or self.cfg.windows_toast_enabled
        if desktop_on and severity == "ACTION":
            results["desktop"] = self._send_desktop_notification(title, message)

        return results

    def _send_telegram(self, title: str, message: str) -> bool:
        token = str(self.cfg.telegram_bot_token or "").strip()
        if not _TELEGRAM_TOKEN_RE.match(token):
            logger.warning("Invalid Telegram bot token format; skipping send.")
            return False
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        try:
            safe_http_post_json(url, {"chat_id": self.cfg.telegram_chat_id, "text": f"{title}\n{message}"}, timeout=8.0)
            return True
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return False

    def _send_discord(self, title: str, message: str, severity: str) -> bool:
        if not _is_safe_https_url(self.cfg.discord_webhook_url):
            return False
        color = 0x22C55E if severity == "ACTION" else (0xF59E0B if severity == "WARN" else 0x3B82F6)
        try:
            safe_http_post_json(
                self.cfg.discord_webhook_url,
                {"embeds": [{"title": title, "description": message, "color": color}]},
                timeout=8.0,
            )
            return True
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return False

    def _send_desktop_notification(self, title: str, message: str) -> bool:
        """Send a non-blocking native desktop notification on Windows, macOS, or Linux."""
        if sys.platform == "win32":
            return self._send_windows_balloon(title, message)
        if sys.platform == "darwin":
            return self._send_macos_notification(title, message)
        return self._send_linux_notification(title, message)

    def _send_macos_notification(self, title: str, message: str) -> bool:
        if not shutil.which("osascript"):
            return False
        safe_title = _sanitize_notification_text(title, 64).replace("\\", "\\\\").replace('"', '\\"')
        safe_msg = _sanitize_notification_text(message, 200).replace("\\", "\\\\").replace('"', '\\"')
        script = f'display notification "{safe_msg}" with title "{safe_title}"'
        return _spawn_reaped(["osascript", "-e", script])

    def _send_linux_notification(self, title: str, message: str) -> bool:
        if not shutil.which("notify-send"):
            return False
        return _spawn_reaped(
            ["notify-send", "--", _sanitize_notification_text(title, 64), _sanitize_notification_text(message, 200)]
        )

    def _send_windows_balloon(self, title: str, message: str) -> bool:
        # Pass text strictly via environment variables (zero string interpolation in PS code —
        # completely immune to ASCII and Unicode smart-quote tokenizer injection in PowerShell 5.1).
        safe_title = _sanitize_notification_text(title, 64)
        safe_msg = _sanitize_notification_text(message, 200)
        ps = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$n = New-Object System.Windows.Forms.NotifyIcon; "
            "$n.Icon = [System.Drawing.SystemIcons]::Information; "
            "$n.Visible = $true; "
            "$n.ShowBalloonTip(6000, $env:OL_NOTIFY_TITLE, $env:OL_NOTIFY_MSG, "
            "[System.Windows.Forms.ToolTipIcon]::Info); "
            "Start-Sleep -Seconds 2; $n.Dispose()"
        )
        env = dict(os.environ)
        env["OL_NOTIFY_TITLE"] = safe_title
        env["OL_NOTIFY_MSG"] = safe_msg
        return _spawn_reaped(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            env=env,
        )
