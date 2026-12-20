"""Zero-dependency multi-channel alert dispatcher (Console, Cross-Platform Desktop Notification, Telegram, Discord)."""

from __future__ import annotations

import base64
import dataclasses
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Optional


def _sanitize_notification_text(text: str, max_len: int) -> str:
    """Strip ASCII control characters and collapse whitespace before passing to OS notification tools."""
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", " ", str(text or "")).strip()
    return cleaned[:max_len]


def _is_safe_https_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url.strip())
    return parsed.scheme == "https" and bool(parsed.netloc)


@dataclasses.dataclass
class AlertConfig:
    console_enabled: bool = True
    windows_toast_enabled: bool = False          # Legacy alias for desktop_notifications_enabled
    desktop_notifications_enabled: bool = False  # Cross-platform: Windows Balloon / macOS osascript / Linux notify-send
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    discord_webhook_url: str = ""


def load_alert_config(path: Optional[Path] = None) -> AlertConfig:
    cfg = AlertConfig()
    if path is not None and path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            cfg.console_enabled = bool(raw.get("console_enabled", True))
            cfg.windows_toast_enabled = bool(raw.get("windows_toast_enabled", False))
            cfg.desktop_notifications_enabled = bool(
                raw.get("desktop_notifications_enabled", cfg.windows_toast_enabled)
            )
            cfg.telegram_bot_token = str(raw.get("telegram_bot_token", "") or "")
            cfg.telegram_chat_id = str(raw.get("telegram_chat_id", "") or "")
            cfg.discord_webhook_url = str(raw.get("discord_webhook_url", "") or "")
        except (OSError, json.JSONDecodeError):
            pass

    # Environment variables always override JSON config if set
    cfg.telegram_bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", cfg.telegram_bot_token)
    cfg.telegram_chat_id = os.environ.get("TELEGRAM_CHAT_ID", cfg.telegram_chat_id)
    cfg.discord_webhook_url = os.environ.get("DISCORD_WEBHOOK_URL", cfg.discord_webhook_url)
    return cfg


class AlertNotifier:
    """Dispatches non-blocking push alerts to configured channels without crashing the watcher."""

    def __init__(self, cfg: Optional[AlertConfig] = None) -> None:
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
        url = f"https://api.telegram.org/bot{self.cfg.telegram_bot_token}/sendMessage"
        body = json.dumps({"chat_id": self.cfg.telegram_chat_id, "text": f"{title}\n{message}"}).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                return 200 <= resp.status < 300
        except (urllib.error.URLError, TimeoutError, OSError):
            return False

    def _send_discord(self, title: str, message: str, severity: str) -> bool:
        if not _is_safe_https_url(self.cfg.discord_webhook_url):
            return False
        color = 0x22C55E if severity == "ACTION" else (0xF59E0B if severity == "WARN" else 0x3B82F6)
        body = json.dumps({"embeds": [{"title": title, "description": message, "color": color}]}).encode("utf-8")
        req = urllib.request.Request(
            self.cfg.discord_webhook_url,
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": "OptionsLab/2.0"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                return 200 <= resp.status < 300
        except (urllib.error.URLError, TimeoutError, OSError):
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
        try:
            subprocess.Popen(
                ["osascript", "-e", script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except OSError:
            return False

    def _send_linux_notification(self, title: str, message: str) -> bool:
        if not shutil.which("notify-send"):
            return False
        try:
            subprocess.Popen(
                ["notify-send", "--", _sanitize_notification_text(title, 64), _sanitize_notification_text(message, 200)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except OSError:
            return False

    def _send_windows_balloon(self, title: str, message: str) -> bool:
        safe_title = _sanitize_notification_text(title, 64).replace("'", "''")
        safe_msg = _sanitize_notification_text(message, 200).replace("'", "''")
        ps = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$n = New-Object System.Windows.Forms.NotifyIcon; "
            "$n.Icon = [System.Drawing.SystemIcons]::Information; "
            "$n.Visible = $true; "
            f"$n.ShowBalloonTip(6000, '{safe_title}', '{safe_msg}', [System.Windows.Forms.ToolTipIcon]::Info); "
            "Start-Sleep -Seconds 2; $n.Dispose()"
        )
        encoded_ps = base64.b64encode(ps.encode("utf-16le")).decode("ascii")
        try:
            subprocess.Popen(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-EncodedCommand", encoded_ps],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except OSError:
            return False
