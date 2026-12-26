"""SQLite state persistence for the Signal-to-Entry application (data/signals.db)."""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import sqlite3
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

from options_lab.core.types import AlertEventDict, SignalRecordDict


class SignalDB:
    """Thread-safe zero-dependency SQLite store for armed setups, state transitions, and alert history."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._local = threading.local()
        self._init_schema()

    @contextlib.contextmanager
    def _connect(self, *, write: bool = True) -> Iterator[sqlite3.Connection]:
        active = getattr(self._local, "conn", None)
        if active is not None:
            yield active
            return
        # Use autocommit + explicit BEGIN IMMEDIATE for write ops so multi-process contention
        # respects busy_timeout instead of immediately failing on DEFERRED SHARED->RESERVED upgrade.
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=15000;")
        started = False
        try:
            if write:
                conn.execute("BEGIN IMMEDIATE;")
                started = True
            yield conn
            if started:
                conn.execute("COMMIT;")
        except BaseException:
            if started:
                try:
                    conn.execute("ROLLBACK;")
                except sqlite3.Error:
                    pass
            raise
        finally:
            conn.close()

    @contextlib.contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Execute multiple SignalDB calls inside a single atomic BEGIN IMMEDIATE SQLite transaction."""
        with self._lock:
            existing = getattr(self._local, "conn", None)
            if existing is not None:
                yield existing
                return
            conn = sqlite3.connect(str(self.db_path), timeout=15.0, isolation_level=None)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA busy_timeout=15000;")
            conn.execute("BEGIN IMMEDIATE;")
            self._local.conn = conn
            try:
                yield conn
                conn.execute("COMMIT;")
            except BaseException:
                try:
                    conn.execute("ROLLBACK;")
                except sqlite3.Error:
                    pass
                raise
            finally:
                self._local.conn = None
                conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect(write=False) as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS armed_signals (
                    signal_key TEXT PRIMARY KEY,
                    profile TEXT NOT NULL,
                    sleeve TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    category TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    setup_type TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    tier TEXT NOT NULL,
                    score INTEGER NOT NULL DEFAULT 0,
                    trigger_price REAL NOT NULL DEFAULT 0.0,
                    stop_price REAL NOT NULL DEFAULT 0.0,
                    target_price REAL NOT NULL DEFAULT 0.0,
                    k1_price REAL NOT NULL DEFAULT 0.0,
                    last_price REAL NOT NULL DEFAULT 0.0,
                    day_high REAL NOT NULL DEFAULT 0.0,
                    day_low REAL NOT NULL DEFAULT 0.0,
                    distance_pct REAL NOT NULL DEFAULT 0.0,
                    state TEXT NOT NULL DEFAULT 'ARMED',
                    notified_state TEXT NOT NULL DEFAULT '',
                    execution_summary TEXT NOT NULL DEFAULT '',
                    wait_note TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS alert_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    signal_key TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    acknowledged INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS app_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_armed_signals_profile ON armed_signals(profile);
                CREATE INDEX IF NOT EXISTS idx_alert_events_ack ON alert_events(acknowledged, created_at);
                """
            )

    def get_meta(self, key: str, default: str = "") -> str:
        with self._lock, self._connect(write=False) as conn:
            row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def set_meta(self, key: str, value: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO app_meta (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def get_all_meta(self) -> dict[str, str]:
        with self._lock, self._connect(write=False) as conn:
            rows = conn.execute("SELECT key, value FROM app_meta").fetchall()
            return {str(r["key"]): str(r["value"]) for r in rows}

    def upsert_armed_signal(self, sig: dict[str, Any]) -> None:
        """
        Insert or refresh an armed setup from Slow Clock sync while preserving
        terminal states (FILLED / DISMISSED) and notified_state to prevent alert spam.
        """
        now = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT state, notified_state, created_at FROM armed_signals WHERE signal_key = ?",
                (sig["signal_key"],),
            ).fetchone()

            if existing:
                old_state = str(existing["state"])
                # S4 fix: never overwrite terminal states (FILLED / DISMISSED / INVALIDATED) on re-sync!
                keep_state = (
                    old_state
                    if old_state in ("FILLED", "DISMISSED", "INVALIDATED", "ENTRY_SIGNAL", "APPROACHING")
                    else sig.get("state", "ARMED")
                )
                notified = str(existing["notified_state"])
                created_at = str(existing["created_at"])
            else:
                keep_state = sig.get("state", "ARMED")
                notified = ""
                created_at = now

            conn.execute(
                """
                INSERT INTO armed_signals (
                    signal_key, profile, sleeve, symbol, category, timeframe, setup_type, direction,
                    tier, score, trigger_price, stop_price, target_price, k1_price,
                    last_price, day_high, day_low, distance_pct, state, notified_state,
                    execution_summary, wait_note, payload_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(signal_key) DO UPDATE SET
                    profile = excluded.profile,
                    category = excluded.category,
                    tier = excluded.tier,
                    score = excluded.score,
                    trigger_price = excluded.trigger_price,
                    stop_price = excluded.stop_price,
                    target_price = excluded.target_price,
                    k1_price = excluded.k1_price,
                    last_price = CASE WHEN excluded.last_price > 0 THEN excluded.last_price ELSE armed_signals.last_price END,
                    day_high = CASE WHEN armed_signals.day_high <= 0 THEN excluded.day_high ELSE armed_signals.day_high END,
                    day_low = CASE WHEN armed_signals.day_low <= 0 THEN excluded.day_low ELSE armed_signals.day_low END,
                    distance_pct = excluded.distance_pct,
                    state = ?,
                    execution_summary = excluded.execution_summary,
                    wait_note = excluded.wait_note,
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                (
                    sig["signal_key"],
                    sig["profile"],
                    sig["sleeve"],
                    sig["symbol"].upper(),
                    sig.get("category", "Uncategorized"),
                    sig.get("timeframe", "W"),
                    sig["setup_type"],
                    sig["direction"],
                    sig["tier"],
                    int(sig.get("score", 0)),
                    float(sig.get("trigger_price", 0.0)),
                    float(sig.get("stop_price", 0.0)),
                    float(sig.get("target_price", 0.0)),
                    float(sig.get("k1_price", 0.0)),
                    float(sig.get("last_price", 0.0)),
                    float(sig.get("day_high", sig.get("last_price", 0.0))),
                    float(sig.get("day_low", sig.get("last_price", 0.0))),
                    float(sig.get("distance_pct", 0.0)),
                    keep_state,
                    notified,
                    str(sig.get("execution_summary", "")),
                    str(sig.get("wait_note", "")),
                    json.dumps(sig.get("payload", {}), allow_nan=False),
                    created_at,
                    now,
                    keep_state,
                ),
            )

    def prune_stale_profile_signals(self, profile: str, valid_keys: set[str]) -> int:
        """
        Remove setups no longer returned by the latest Slow Clock scan, including old-cycle
        FILLED rows (live fills remain safely persisted in data/positions.json).
        """
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT signal_key FROM armed_signals WHERE profile = ?", (profile,)
            ).fetchall()
            removed = 0
            for r in rows:
                k = str(r["signal_key"])
                if k not in valid_keys:
                    conn.execute("DELETE FROM armed_signals WHERE signal_key = ?", (k,))
                    removed += 1
            return removed

    def list_signals(self, profile: str | None = None) -> list[SignalRecordDict]:
        with self._lock, self._connect(write=False) as conn:
            if profile:
                rows = conn.execute(
                    "SELECT * FROM armed_signals WHERE profile = ? ORDER BY score DESC, symbol ASC",
                    (profile,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM armed_signals ORDER BY score DESC, symbol ASC").fetchall()
            out: list[SignalRecordDict] = []
            for r in rows:
                d = dict(r)
                try:
                    d["payload"] = json.loads(d.pop("payload_json", "{}"))
                except json.JSONDecodeError:
                    d["payload"] = {}
                out.append(cast(SignalRecordDict, d))
            return out

    def get_signal(self, signal_key: str) -> SignalRecordDict | None:
        with self._lock, self._connect(write=False) as conn:
            row = conn.execute("SELECT * FROM armed_signals WHERE signal_key = ?", (signal_key,)).fetchone()
            if not row:
                return None
            d = dict(row)
            try:
                d["payload"] = json.loads(d.pop("payload_json", "{}"))
            except json.JSONDecodeError:
                d["payload"] = {}
            return cast(SignalRecordDict, d)

    def prune_old_alerts(self, keep_latest: int = 500) -> int:
        """Keep alert_events bounded to the most recent `keep_latest` rows."""
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                DELETE FROM alert_events
                WHERE id NOT IN (
                    SELECT id FROM alert_events ORDER BY id DESC LIMIT ?
                )
                """,
                (max(50, int(keep_latest)),),
            )
            return int(cur.rowcount)

    def update_signal_live_state(
        self,
        signal_key: str,
        last_price: float,
        day_high: float,
        day_low: float,
        distance_pct: float,
        new_state: str,
        notified_state: str | None = None,
    ) -> None:
        now = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            if notified_state is not None:
                conn.execute(
                    """
                    UPDATE armed_signals
                    SET last_price = ?, day_high = ?, day_low = ?, distance_pct = ?,
                        state = ?, notified_state = ?, updated_at = ?
                    WHERE signal_key = ?
                    """,
                    (last_price, day_high, day_low, distance_pct, new_state, notified_state, now, signal_key),
                )
            else:
                conn.execute(
                    """
                    UPDATE armed_signals
                    SET last_price = ?, day_high = ?, day_low = ?, distance_pct = ?,
                        state = ?, updated_at = ?
                    WHERE signal_key = ?
                    """,
                    (last_price, day_high, day_low, distance_pct, new_state, now, signal_key),
                )

    def set_signal_status(self, signal_key: str, state: str) -> bool:
        now = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE armed_signals SET state = ?, notified_state = ?, updated_at = ? WHERE signal_key = ?",
                (state, state, now, signal_key),
            )
            return cur.rowcount > 0

    def add_alert(
        self,
        severity: str,
        signal_key: str,
        symbol: str,
        event_type: str,
        title: str,
        message: str,
    ) -> AlertEventDict:
        now = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO alert_events (created_at, severity, signal_key, symbol, event_type, title, message, acknowledged)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (now, severity, signal_key, symbol.upper(), event_type, title, message),
            )
            aid = cur.lastrowid
        return {
            "id": aid,
            "created_at": now,
            "severity": severity,
            "signal_key": signal_key,
            "symbol": symbol.upper(),
            "event_type": event_type,
            "title": title,
            "message": message,
            "acknowledged": 0,
        }

    def list_alerts(self, limit: int = 50) -> list[AlertEventDict]:
        with self._lock, self._connect(write=False) as conn:
            rows = conn.execute(
                "SELECT * FROM alert_events ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [cast(AlertEventDict, dict(r)) for r in rows]

    def acknowledge_alerts(self, alert_id: int | None = None) -> int:
        with self._lock, self._connect() as conn:
            if alert_id is not None:
                cur = conn.execute("UPDATE alert_events SET acknowledged = 1 WHERE id = ?", (alert_id,))
            else:
                cur = conn.execute("UPDATE alert_events SET acknowledged = 1 WHERE acknowledged = 0")
            return cur.rowcount
