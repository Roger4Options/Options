"""Options Lab — Modular Multi-Strategy Research, Backtesting & EU Execution Suite."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("options-lab")
except PackageNotFoundError:
    __version__ = "1.0.0"

__all__ = ["__version__"]
