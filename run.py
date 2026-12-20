#!/usr/bin/env python3
"""Zero-install launcher delegating to `options_lab.cli` (keeps `python run.py ...` 100% compatible)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from options_lab.cli import (  # noqa: E402, F401
    DEFAULT_POSITIONS_PATH,
    PROFILES_PATH,
    _cmd_barbell,
    _cmd_profiles,
    load_profile,
    main,
)

if __name__ == "__main__":
    raise SystemExit(main())
