"""Canonical account profile loader (single source of truth for Barbell <= $35k vs. Pure JDB)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

DEFAULT_BARBELL_MAX_ACCOUNT_USD = 35_000.0


def load_profiles_config(profiles_path: Path) -> dict[str, Any]:
    data = json.loads(profiles_path.read_text(encoding="utf-8"))
    max_b = float(data.get("barbell_max_account_usd", DEFAULT_BARBELL_MAX_ACCOUNT_USD))
    data["barbell_max_account_usd"] = max_b
    return data


def load_profile(name: Optional[str], profiles_path: Path) -> tuple[str, dict[str, Any]]:
    data = load_profiles_config(profiles_path)
    prof_name = name or data.get("default_profile", "small_20k")
    profiles = data.get("profiles", {})
    if prof_name not in profiles:
        avail = ", ".join(sorted(profiles.keys()))
        raise ValueError(f"Unknown profile '{prof_name}'. Available profiles: {avail}")
    prof = dict(profiles[prof_name])
    max_b = float(data["barbell_max_account_usd"])
    prof["barbell_max_account_usd"] = max_b
    if "strategy_mode" not in prof:
        prof["strategy_mode"] = "barbell" if float(prof["account"]) <= max_b else "jdb_only"
    return prof_name, prof


def list_profiles(profiles_path: Path) -> list[dict[str, Any]]:
    data = load_profiles_config(profiles_path)
    max_b = float(data["barbell_max_account_usd"])
    default_name = data.get("default_profile", "")
    out: list[dict[str, Any]] = []
    for k, v in data.get("profiles", {}).items():
        mode = v.get("strategy_mode", "barbell" if float(v["account"]) <= max_b else "jdb_only")
        out.append(
            {
                "name": k,
                "is_default": k == default_name,
                "strategy_mode": mode,
                "account": float(v["account"]),
                "timeflies_capital": float(v.get("timeflies_capital", 0.0)),
                "timeflies_bp": float(v.get("timeflies_bp", 0.0)),
                "jdb_risk": float(v["jdb_risk"]),
                "jdb_instrument": str(v["jdb_instrument"]),
                "description": str(v.get("description", "")),
                "barbell_max_account_usd": max_b,
            }
        )
    return out
