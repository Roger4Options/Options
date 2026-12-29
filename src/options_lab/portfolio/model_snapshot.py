"""Entry-time Model Expectation Snapshot & Rule Adherence Capture (Phase A).

Captures what the quantitative model expected when a trade was opened (cost/BPR,
target R-multiple, IV, VRP, estimated broker commission, and active guardrail
override flags) so real broker fills and closes can later be audited for slippage,
fee drag, and discipline attribution without retroactive guesswork.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, TypedDict

from options_lab.app.journal import check_candidate_correlation_cap
from options_lab.app.valuation import compute_signal_max_return
from options_lab.core.types import DirectionalExposureDict, SleeveName

_RULE_FLAG_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,39}$")

_DEFAULT_ROUNDTRIP_COMM_USD: dict[str, float] = {
    "option_5leg": 10.0,
    "option_4leg": 8.0,
    "option_spread": 4.0,
    "cme_micro_future": 2.5,
    "cme_emini_future": 4.5,
    "cake_and_cherry": 6.0,
    "etf_ucits": 4.0,
    "stock_linear": 4.0,
}


class ModelSnapshotDict(TypedDict):
    model_entry_cost_usd: float | None
    model_target_r: float | None
    model_entry_iv_pct: float | None
    model_entry_vrp_pts: float | None
    model_commission_est_usd: float | None
    rule_flags: tuple[str, ...]


def _opt_finite(val: Any, *, min_val: float | None = None) -> float | None:
    if val is None or val == "":
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    if min_val is not None and f < min_val:
        return None
    return f


def sanitize_rule_flags(raw: Any) -> tuple[str, ...]:
    """Validate and normalize rule-adherence flags to a sorted unique tuple."""
    if not isinstance(raw, Sequence) or isinstance(raw, str | bytes):
        return ()
    out: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            continue
        tok = item.strip().upper()
        if _RULE_FLAG_RE.match(tok):
            out.add(tok)
    return tuple(sorted(out))


def estimate_model_commission_usd(instrument: str, qty: int) -> float:
    """Return modeled round-trip broker commission assumption in USD."""
    inst = str(instrument or "").strip().lower()
    base = _DEFAULT_ROUNDTRIP_COMM_USD.get(inst, 4.0)
    lots = max(1, int(qty))
    if inst in ("etf_ucits", "stock_linear"):
        return round(base, 2)
    return round(base * lots, 2)


def extract_signal_model_snapshot(
    sig: Mapping[str, Any],
    body: Mapping[str, Any],
    *,
    instrument: str,
    qty: int,
    bp_usd: float,
    risk_usd: float,
    exposure: DirectionalExposureDict | None = None,
    cache_dir: Path | None = None,
) -> ModelSnapshotDict:
    """Build entry expectation snapshot and deterministic guardrail flags for a filled signal."""
    raw_pl = sig.get("payload")
    payload: Mapping[str, Any] = raw_pl if isinstance(raw_pl, Mapping) else {}
    sleeve = str(sig.get("sleeve") or "").strip().lower()
    state = str(sig.get("state") or "").strip().upper()

    model_cost = _opt_finite(body.get("model_entry_cost_usd"), min_val=0.0)
    if model_cost is None:
        raw_cost = (
            payload.get("recommended_bp_usd")
            or payload.get("deployed_bp_usd")
            or payload.get("default_risk_usd")
            or bp_usd
        )
        model_cost = _opt_finite(raw_cost, min_val=0.0)

    model_target_r = _opt_finite(body.get("model_target_r"), min_val=0.0)
    if model_target_r is None:
        if sleeve == "timeflies":
            model_target_r = round(0.10 / 0.18, 2)
        else:
            mr = compute_signal_max_return(dict(sig), default_jdb_1r_usd=max(risk_usd, 1.0))
            model_target_r = _opt_finite(mr.get("max_r"), min_val=0.0)

    model_iv = _opt_finite(body.get("model_entry_iv_pct"), min_val=0.0)
    if model_iv is None:
        model_iv = _opt_finite(payload.get("atm_iv_pct") if payload.get("atm_iv_pct") is not None else payload.get("iv_pct"), min_val=0.0)

    model_vrp = _opt_finite(body.get("model_entry_vrp_pts"))
    if model_vrp is None:
        model_vrp = _opt_finite(payload.get("vrp_pts"))

    model_comm = _opt_finite(body.get("model_commission_est_usd"), min_val=0.0)
    if model_comm is None:
        model_comm = estimate_model_commission_usd(instrument, qty)

    flags: set[str] = set(sanitize_rule_flags(body.get("rule_flags")))
    if state == "BLOCKED_NEG_VRP" or (model_vrp is not None and model_vrp < 0.0):
        flags.add("OVERRIDE_NEG_VRP")
    elif state == "BLOCKED_IV_CAP":
        flags.add("OVERRIDE_IV_CAP")
    elif state.startswith("BLOCKED_") or state == "INVALIDATED":
        flags.add("OVERRIDE_GUARD")
    elif state in ("ARMED", "APPROACHING"):
        flags.add("PRE_TRIGGER_ENTRY")

    raw_rec_qty = payload.get("recommended_qty", payload.get("recommended_lots"))
    if raw_rec_qty is not None:
        try:
            if int(raw_rec_qty) <= 0:
                flags.add("OVERRIDE_SIZE_ZERO")
        except (TypeError, ValueError):
            pass

    if sleeve == "jdb" and exposure is not None and risk_usd > 0:
        chk = check_candidate_correlation_cap(
            exposure,
            str(sig.get("category") or ""),
            str(sig.get("direction") or ""),
            candidate_risk_usd=risk_usd,
            symbol=str(sig.get("symbol") or ""),
            cache_dir=cache_dir,
        )
        if chk.get("would_breach"):
            flags.add("OVERRIDE_CORR_CAP")

    return {
        "model_entry_cost_usd": round(model_cost, 2) if model_cost is not None else None,
        "model_target_r": round(model_target_r, 2) if model_target_r is not None else None,
        "model_entry_iv_pct": round(model_iv, 2) if model_iv is not None else None,
        "model_entry_vrp_pts": round(model_vrp, 2) if model_vrp is not None else None,
        "model_commission_est_usd": round(model_comm, 2) if model_comm is not None else None,
        "rule_flags": tuple(sorted(flags)),
    }


def extract_manual_model_snapshot(
    body: Mapping[str, Any],
    *,
    sleeve: SleeveName,
    instrument: str,
    qty: int,
    bp_usd: float,
    risk_usd: float,
) -> ModelSnapshotDict:
    """Build entry expectation snapshot and sanitized adherence flags for Strategy Board fills."""
    model_cost = _opt_finite(body.get("model_entry_cost_usd"), min_val=0.0)
    if model_cost is None and bp_usd > 0:
        model_cost = bp_usd

    model_target_r = _opt_finite(body.get("model_target_r"), min_val=0.0)
    if model_target_r is None and sleeve == "timeflies":
        model_target_r = round(0.10 / 0.18, 2)

    model_iv = _opt_finite(body.get("model_entry_iv_pct"), min_val=0.0)
    model_vrp = _opt_finite(body.get("model_entry_vrp_pts"))
    model_comm = _opt_finite(body.get("model_commission_est_usd"), min_val=0.0)
    if model_comm is None:
        model_comm = estimate_model_commission_usd(instrument, qty)

    flags: set[str] = set(sanitize_rule_flags(body.get("rule_flags")))
    if model_vrp is not None and model_vrp < 0.0:
        flags.add("OVERRIDE_NEG_VRP")
    if risk_usd <= 0 and sleeve != "haa":
        flags.add("UNSPECIFIED_RISK")

    return {
        "model_entry_cost_usd": round(model_cost, 2) if model_cost is not None else None,
        "model_target_r": round(model_target_r, 2) if model_target_r is not None else None,
        "model_entry_iv_pct": round(model_iv, 2) if model_iv is not None else None,
        "model_entry_vrp_pts": round(model_vrp, 2) if model_vrp is not None else None,
        "model_commission_est_usd": round(model_comm, 2) if model_comm is not None else None,
        "rule_flags": tuple(sorted(flags)),
    }
