"""
Installable cross-platform CLI entry point for Poetry (`poetry run options-lab ...`).

Resolves the Options Lab workspace root cleanly on Windows, macOS, and Linux:
  1. `OPTIONS_LAB_HOME` environment variable (if set)
  2. Current working directory (if `config/profiles.json` exists there)
  3. Repository root containing `run.py` (editable / source checkout install)
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from typing import Optional


def resolve_workspace_root() -> Path:
    env_home = os.environ.get("OPTIONS_LAB_HOME", "").strip()
    if env_home:
        p = Path(env_home).expanduser().resolve()
        if p.exists():
            return p
    cwd = Path.cwd().resolve()
    if (cwd / "config" / "profiles.json").exists():
        return cwd
    pkg_repo = Path(__file__).resolve().parents[2]
    if (pkg_repo / "run.py").exists():
        return pkg_repo
    return cwd


def main(argv: Optional[list[str]] = None) -> int:
    root = resolve_workspace_root()
    run_py = root / "run.py"
    if not run_py.exists():
        print(
            f"[options-lab] Could not locate run.py in workspace '{root}'. "
            "Run from the Options Lab repository root or set OPTIONS_LAB_HOME.",
            file=sys.stderr,
        )
        return 2
    spec = importlib.util.spec_from_file_location("_options_lab_run", str(run_py))
    if spec is None or spec.loader is None:
        print(f"[options-lab] Failed to load CLI module from {run_py}", file=sys.stderr)
        return 2
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return int(mod.main(argv))


if __name__ == "__main__":
    raise SystemExit(main())
