"""Cross-process file locking and atomic JSON/text persistence utilities (pure Python stdlib)."""

from __future__ import annotations

import contextlib
import json
import os
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

_IN_PROCESS_LOCKS_GUARD = threading.Lock()
_IN_PROCESS_LOCKS: dict[str, threading.RLock] = {}


def _get_in_process_lock(lock_key: str) -> threading.RLock:
    with _IN_PROCESS_LOCKS_GUARD:
        lk = _IN_PROCESS_LOCKS.get(lock_key)
        if lk is None:
            lk = threading.RLock()
            _IN_PROCESS_LOCKS[lock_key] = lk
        return lk


@contextlib.contextmanager
def file_lock(path: Path, timeout_sec: float = 10.0) -> Iterator[None]:
    """
    Serialize read-modify-write access across both threads and processes using an in-process RLock
    plus a sidecar `.lock` advisory OS file lock (`msvcrt.locking` on Windows, `fcntl.flock` on Unix).
    """
    resolved = path.resolve()
    lock_path = resolved.parent / f".{resolved.name}.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    thread_lock = _get_in_process_lock(str(lock_path))

    with thread_lock:
        fh = lock_path.open("a+b")
        locked = False
        deadline = time.monotonic() + timeout_sec
        try:
            if sys.platform == "win32":
                # Ensure lock file has at least 1 byte ONCE (outside retry loop) without growing unboundedly
                if os.fstat(fh.fileno()).st_size == 0:
                    fh.write(b"\0")
                    fh.flush()
            while True:
                try:
                    if sys.platform == "win32":
                        import msvcrt

                        fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    locked = True
                    break
                except OSError as exc:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"Timed out waiting for file lock: {lock_path}") from exc
                    time.sleep(0.02)
            yield
        finally:
            if locked:
                try:
                    if sys.platform == "win32":
                        import msvcrt

                        fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
            fh.close()


def atomic_write_text(path: Path, text: str, *, prefix: str = ".tmp_") -> None:
    """Atomically write UTF-8 text via temp file in same directory + `os.replace`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=prefix, suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def atomic_write_json(path: Path, payload: Any, *, prefix: str = ".json_") -> None:
    """Atomically serialize strict RFC-8259 JSON (no NaN/Infinity) to `path` with trailing newline."""
    raw = json.dumps(payload, indent=2, allow_nan=False) + "\n"
    atomic_write_text(path, raw, prefix=prefix)
