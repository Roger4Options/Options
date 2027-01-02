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


def extract_broker_nlv_usd(meta: Mapping[str, str]) -> float:
    """Extract live IBKR Net Liquidation Value (USD) from SQLite app_meta, or 0.0 if unsynced."""
    raw = meta.get("broker_status_json") or "{}"
    try:
        bm = json.loads(raw)
    except (ValueError, TypeError):
        return 0.0
    if not isinstance(bm, dict):
        return 0.0
    try:
        nlv_usd = float(bm.get("net_liquidation_usd") or 0.0)
    except (ValueError, TypeError):
        nlv_usd = 0.0
    if nlv_usd > 0.0:
        return round(nlv_usd, 2)
    try:
        nlv_base = float(bm.get("net_liquidation_base") or 0.0)
        fx = float(bm.get("usd_to_base_fx") or 0.0)
    except (ValueError, TypeError):
        return 0.0
    base_ccy = str(bm.get("base_currency") or "USD").upper()
    if nlv_base > 0.0:
        if base_ccy == "USD":
            return round(nlv_base, 2)
        if fx > 0.0:
            return round(nlv_base / fx, 2)
    return 0.0


def resolve_effective_capital(
    cap: Mapping[str, Any],
    broker_nlv_usd: float,
) -> dict[str, Any]:
    """
    Re-anchor portfolio risk guards (1R, 10% max open risk, JDB sleeve for 6% correlated cap)
    to live IBKR NLV whenever synced, unless the user explicitly set a custom simulated override.
    """
    out: dict[str, Any] = dict(cap)
    if broker_nlv_usd <= 0.0 or bool(cap.get("is_custom_override")):
        if cap:
            out.setdefault("account_source", "profile")
        return out

    mode = str(cap.get("strategy_mode") or "jdb_only").lower()
    enable_mr = bool(cap.get("enable_mean_reversion", mode == "mean_reversion_only"))
    orig_total = float(cap.get("total_account_usd") or 0.0)
    orig_jdb_sleeve = float(cap.get("jdb_sleeve_usd") or orig_total or broker_nlv_usd)
    orig_1r = float(cap.get("jdb_1r_usd") or 0.0)
    risk_pct = float(cap.get("jdb_risk_pct") or 0.0)
    if risk_pct <= 0.0:
        risk_pct = round(orig_1r / orig_jdb_sleeve, 6) if (orig_jdb_sleeve > 0.0 and orig_1r > 0.0) else 0.03

    acct = round(broker_nlv_usd, 2)
    out["profile_account_usd"] = round(orig_total, 2) if orig_total > 0 else acct
    out["total_account_usd"] = acct
    out["account_source"] = "ibkr_nlv"
    out["jdb_risk_pct"] = risk_pct

    if mode == "barbell":
        tf_sleeve = round(min(float(cap.get("timeflies_sleeve_usd") or 0.0), acct * 0.50), 2)
        jdb_sleeve = round(max(0.0, acct - tf_sleeve), 2)
        out["timeflies_sleeve_usd"] = tf_sleeve
        out["timeflies_target_bp_usd"] = round(min(float(cap.get("timeflies_target_bp_usd") or 0.0), tf_sleeve), 2)
        out["jdb_sleeve_usd"] = jdb_sleeve
        out["jdb_1r_usd"] = round(jdb_sleeve * risk_pct, 2)
        out["jdb_max_open_risk_usd"] = round(jdb_sleeve * 0.10, 2)
        out["mr_max_open_risk_usd"] = out["jdb_max_open_risk_usd"]
    elif mode == "timeflies_only":
        out["timeflies_sleeve_usd"] = acct
        out["jdb_sleeve_usd"] = 0.0
        out["jdb_1r_usd"] = round(acct * risk_pct, 2) if enable_mr else 0.0
        out["jdb_max_open_risk_usd"] = round(acct * 0.10, 2) if enable_mr else 0.0
        out["mr_max_open_risk_usd"] = out["jdb_max_open_risk_usd"]
    elif mode == "mean_reversion_only":
        out["timeflies_sleeve_usd"] = 0.0
        out["timeflies_target_bp_usd"] = 0.0
        out["jdb_sleeve_usd"] = 0.0
        out["jdb_1r_usd"] = round(acct * risk_pct, 2)
        out["jdb_max_open_risk_usd"] = round(acct * 0.10, 2)
        out["mr_max_open_risk_usd"] = out["jdb_max_open_risk_usd"]
    else:
        out["timeflies_sleeve_usd"] = 0.0
        out["timeflies_target_bp_usd"] = 0.0
        out["jdb_sleeve_usd"] = acct
        out["jdb_1r_usd"] = round(acct * risk_pct, 2)
        out["jdb_max_open_risk_usd"] = round(acct * 0.10, 2)
        out["mr_max_open_risk_usd"] = out["jdb_max_open_risk_usd"]
    return out
