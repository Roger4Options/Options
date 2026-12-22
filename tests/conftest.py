"""Shared pytest fixtures for hermetic, isolated tests (never touching real workspace alerts or live network)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from options_lab.app.web import SignalAppController

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def isolated_controller(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SignalAppController:
    """Create a SignalAppController completely isolated from workspace alerts, DB, positions, and cache."""
    for env_key in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "DISCORD_WEBHOOK_URL", "X_BEARER_TOKEN", "JDB_RSS_FEED_URL"):
        monkeypatch.delenv(env_key, raising=False)
    alerts_cfg = tmp_path / "alerts.json"
    alerts_cfg.write_text('{"console_enabled": false, "desktop_notifications_enabled": false}\n', encoding="utf-8")
    return SignalAppController(
        root_dir=ROOT,
        profile_name="small_20k",
        db_path=tmp_path / "signals.db",
        positions_path=tmp_path / "positions.json",
        alerts_cfg_path=alerts_cfg,
        cache_dir=tmp_path / "cache",
    )


def make_isolated_controller(tmp_dir: Path, **kwargs: Any) -> SignalAppController:
    """Unittest-compatible helper for creating an isolated SignalAppController inside a TemporaryDirectory."""
    alerts_cfg = tmp_dir / "alerts.json"
    if not alerts_cfg.exists():
        alerts_cfg.write_text('{"console_enabled": false, "desktop_notifications_enabled": false}\n', encoding="utf-8")
    return SignalAppController(
        root_dir=ROOT,
        db_path=tmp_dir / "signals.db",
        positions_path=tmp_dir / "positions.json",
        alerts_cfg_path=alerts_cfg,
        cache_dir=tmp_dir / "cache",
        **kwargs,
    )
