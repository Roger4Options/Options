"""Cross-platform workspace root resolution (works from repo checkout, wheel install, or any CWD)."""

from __future__ import annotations

import os
from pathlib import Path


def resolve_workspace_root() -> Path:
    """Resolve workspace root cleanly on Windows, macOS, and Linux (wheel or git checkout)."""
    env_home = os.environ.get("OPTIONS_LAB_HOME", "").strip()
    if env_home:
        p = Path(env_home).expanduser().resolve()
        if p.exists():
            return p
    cwd = Path.cwd().resolve()
    if (cwd / "config" / "profiles.json").exists():
        return cwd
    # src/options_lab/core/paths.py -> parents[3] is repo root
    pkg_repo = Path(__file__).resolve().parents[3]
    if (pkg_repo / "config" / "profiles.json").exists() or (pkg_repo / "run.py").exists():
        return pkg_repo
    return cwd
