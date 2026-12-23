"""Allow invoking the CLI via `python -m options_lab`."""

from __future__ import annotations

from options_lab.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
