"""Canonical account profile loader (single source of truth for Barbell <= $35k vs. Pure JDB)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

from options_lab.core.instruments import VALID_INSTRUMENT_MODES
from options_lab.core.types import ProfileConfigDict, ProfilesFileDict

DEFAULT_BARBELL_MAX_ACCOUNT_USD = 35_000.0
VALID_STRATEGY_MODES = frozenset({"barbell", "jdb_only", "timeflies_only", "mean_reversion_only"})


def validate_profile_dict(name: str, prof: Mapping[str, Any]) -> None:
    """Validate schema & numeric bounds of one profile entry from config/profiles.json."""
    acct = float(prof.get("account", 0.0))
    if acct <= 0:
        raise ValueError(f"Profile '{name}': account must be > 0, got {acct}")
    risk = float(prof.get("jdb_risk", 0.0))
    if not (0.0 < risk <= 0.5):
        raise ValueError(f"Profile '{name}': jdb_risk must be in (0, 0.5], got {risk}")
    inst = str(prof.get("jdb_instrument", "both")).strip().lower()
    if inst not in VALID_INSTRUMENT_MODES:
        raise ValueError(f"Profile '{name}': invalid jdb_instrument '{inst}'")
    mode = str(prof.get("strategy_mode", "barbell")).strip().lower()
    if mode not in VALID_STRATEGY_MODES:
        raise ValueError(f"Profile '{name}': invalid strategy_mode '{mode}'")


def load_profiles_config(profiles_path: Path) -> ProfilesFileDict:
    data = json.loads(profiles_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("profiles"), dict):
        raise ValueError(f"Invalid profiles config schema in {profiles_path}")
    max_b = float(data.get("barbell_max_account_usd", DEFAULT_BARBELL_MAX_ACCOUNT_USD))
    data["barbell_max_account_usd"] = max_b
    for pname, pval in data["profiles"].items():
        if not isinstance(pval, dict):
            raise ValueError(f"Profile '{pname}' must be a JSON object")
        validate_profile_dict(str(pname), pval)
    return cast(ProfilesFileDict, data)


def load_profile(name: str | None, profiles_path: Path) -> tuple[str, ProfileConfigDict]:
    data = load_profiles_config(profiles_path)
    prof_name = name or data.get("default_profile", "small_20k")
    profiles = data.get("profiles", {})
    if prof_name not in profiles:
        avail = ", ".join(sorted(profiles.keys()))
        raise ValueError(f"Unknown profile '{prof_name}'. Available profiles: {avail}")
    prof: ProfileConfigDict = cast(ProfileConfigDict, dict(profiles[prof_name]))
    max_b = float(data["barbell_max_account_usd"])
    prof["barbell_max_account_usd"] = max_b
    if "strategy_mode" not in prof:
        prof["strategy_mode"] = "barbell" if float(prof["account"]) <= max_b else "jdb_only"
    return prof_name, prof


def list_profiles(profiles_path: Path) -> list[ProfileConfigDict]:
    data = load_profiles_config(profiles_path)
    max_b = float(data["barbell_max_account_usd"])
    default_name = data.get("default_profile", "")
    out: list[ProfileConfigDict] = []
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
                "jdb_watchlist": str(v.get("jdb_watchlist", "config/watchlists/jdb_50.json")),
                "description": str(v.get("description", "")),
                "barbell_max_account_usd": max_b,
            }
        )
    return out
