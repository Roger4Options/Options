"""Live IBKR-vs-Black-Scholes Option Quote Calibration Recorder (gitignored local JSONL).

Whenever live or delayed option chain quotes are fetched from IB Gateway / TWS,
records a compact comparison line against Black-Scholes model pricing so real
combo bid-ask slippage, half-spread drag, and IV divergence can be measured
empirically over time without paid historical OPRA feeds.
"""

from __future__ import annotations

import datetime as dt
import json
from collections import defaultdict
from pathlib import Path

from options_lab.broker.quote_chain import _compute_net_prices, estimate_legs_black_scholes
from options_lab.broker.types import LiveChainQuoteResultDict, OptionLegRequestDict
from options_lab.core.calibration_types import (
    QuoteCalibrationRecordDict,
    QuoteCalibrationStrategyDict,
    QuoteCalibrationSummaryDict,
)

MAX_CALIBRATION_RECORDS = 500


def record_quote_calibration(
    path: Path,
    chain: LiveChainQuoteResultDict,
    *,
    today: dt.date | None = None,
) -> QuoteCalibrationRecordDict | None:
    """Compare live/delayed IBKR chain quotes against BS model mid and append one JSONL row."""
    src = str(chain.get("pricing_source") or "")
    if not src.startswith("ibkr_"):
        return None
    legs = chain.get("legs") or []
    spot = chain.get("underlying_spot")
    if not legs or spot is None or float(spot) <= 0:
        return None
    # Skip incomplete / competing-session empty quotes so $0.00 rows never pollute calibration history
    if not all(
        (b := lg.get("bid")) is not None
        and (a := lg.get("ask")) is not None
        and float(b) > 0.0
        and float(a) > 0.0
        for lg in legs
    ):
        return None

    ivs = [float(v) for lg in legs if (v := lg.get("iv_pct")) is not None and float(v) > 0]
    avg_iv = round(sum(ivs) / len(ivs), 2) if ivs else 22.0
    req_legs: list[OptionLegRequestDict] = [
        {
            "symbol": str(lg["symbol"]).upper(),
            "expiry": str(lg["expiry"]),
            "strike": float(lg["strike"]),
            "right": lg["right"],
            "action": lg["action"],
            "qty": max(1, int(lg["qty"])),
            "label": str(lg["label"]),
        }
        for lg in legs
    ]
    bs_legs = estimate_legs_black_scholes(req_legs, spot=float(spot), iv_pct=avg_iv, today=today)
    bs_mid, _ = _compute_net_prices(bs_legs, chain["price_kind"])

    ibkr_mid = float(chain.get("net_mid") or 0.0)
    ibkr_worst = float(chain.get("net_worst") or ibkr_mid)
    # Positive mid_diff_usd = IBKR is richer than BS (favorable for credits, costlier for debits)
    mid_diff_usd = round((ibkr_mid - bs_mid) * 100.0, 2)
    worst_slip_usd = round(abs(ibkr_worst - ibkr_mid) * 100.0, 2)
    hs_vals = [float(v) for lg in legs if (v := lg.get("half_spread_pct")) is not None]
    avg_hs = round(sum(hs_vals) / len(hs_vals), 2) if hs_vals else 0.0
    ois = [int(v) for lg in legs if (v := lg.get("open_interest")) is not None]
    min_oi = min(ois) if ois else None

    row: QuoteCalibrationRecordDict = {
        "ts": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "symbol": str(chain.get("symbol") or "").upper(),
        "strategy": str(chain.get("strategy") or "custom"),
        "price_kind": str(chain.get("price_kind") or "debit"),
        "pricing_source": src,
        "spot": round(float(spot), 2),
        "bs_mid": round(bs_mid, 2),
        "ibkr_mid": round(ibkr_mid, 2),
        "ibkr_worst": round(ibkr_worst, 2),
        "mid_diff_usd": mid_diff_usd,
        "worst_slippage_usd": worst_slip_usd,
        "half_spread_pct": avg_hs,
        "min_oi": min_oi,
        "avg_iv_pct": avg_iv,
        "liquidity_ok": bool(chain.get("liquidity_ok", True)),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        existing_lines: list[str] = []
        if path.is_file():
            existing_lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        existing_lines.append(json.dumps(row, separators=(",", ":")))
        if len(existing_lines) > MAX_CALIBRATION_RECORDS + 100:
            existing_lines = existing_lines[-MAX_CALIBRATION_RECORDS:]
        path.write_text("\n".join(existing_lines) + "\n", encoding="utf-8")
    except OSError:
        return None
    return row


def summarize_quote_calibration(path: Path | None) -> QuoteCalibrationSummaryDict:
    """Aggregate recorded live BS-vs-IBKR calibration rows by strategy."""
    if path is None or not path.is_file():
        return {"total_samples": 0, "by_strategy": []}
    buckets: dict[str, list[dict[str, object]]] = defaultdict(list)
    total = 0
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s:
                continue
            try:
                rec = json.loads(s)
            except json.JSONDecodeError:
                continue
            if not isinstance(rec, dict) or not rec.get("strategy"):
                continue
            buckets[str(rec["strategy"])].append(rec)
            total += 1
    except OSError:
        return {"total_samples": 0, "by_strategy": []}

    out: list[QuoteCalibrationStrategyDict] = []
    for strat in sorted(buckets.keys()):
        rows = buckets[strat]
        n = len(rows)
        avg_diff = round(sum(float(str(r.get("mid_diff_usd") or 0.0)) for r in rows) / n, 2)
        avg_slip = round(sum(float(str(r.get("worst_slippage_usd") or 0.0)) for r in rows) / n, 2)
        avg_hs = round(sum(float(str(r.get("half_spread_pct") or 0.0)) for r in rows) / n, 2)
        liq_pct = round((sum(1 for r in rows if r.get("liquidity_ok")) / n) * 100.0, 1)
        out.append(
            {
                "strategy": strat,
                "samples": n,
                "avg_mid_diff_usd": avg_diff,
                "avg_worst_slippage_usd": avg_slip,
                "avg_half_spread_pct": avg_hs,
                "liquidity_ok_pct": liq_pct,
            }
        )
    return {"total_samples": total, "by_strategy": out}
