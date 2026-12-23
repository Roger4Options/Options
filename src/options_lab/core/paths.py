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
    # Check both installed-wheel site-packages root (parents[2]) and git checkout root (parents[3])
    here = Path(__file__).resolve()
    for depth in (3, 2):
        if len(here.parents) > depth:
            cand = here.parents[depth]
            if (cand / "config" / "profiles.json").exists():
                return cand
    if len(here.parents) > 3 and (here.parents[3] / "run.py").exists():
        return here.parents[3]
    return cwd
