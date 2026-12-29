"""
Read-Only IBKR Paper / TWS Live Intraday Mark-to-Market Engine for Open Option Spreads.

Quotes all open vertical option spreads across the portfolio in ONE single read-only
IB Gateway / TWS socket session (`qualifyContracts` batch + concurrent streaming snapshot)
so Portfolio P&L refreshes in ~2s without waiting for IBKR's nightly Flex EOD statement.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from options_lab.broker.ibkr_tws import (
    IBKRTWSAdapter,
    _classify_ibkr_error_codes,
    _fetch_tickers_streaming,
    _pricing_source_for_mdt,
    _qualify_legs_batch,
    _run_with_thread_event_loop,
    format_iso_expiry,
    parse_tws_option_ticker,
)
from options_lab.broker.protocol import mask_account_id
from options_lab.broker.types import (
    LiveOpenMtmEntryDict,
    LiveOpenMtmResultDict,
    LiveOptionQuoteDict,
    OptionLegRequestDict,
    PricingSource,
)
from options_lab.portfolio.positions import Position

_STRIKE_PAIR_RE = re.compile(r"(\d+(?:\.\d+)?)\s*([CP])\s*/\s*(\d+(?:\.\d+)?)\s*([CP])", re.IGNORECASE)
_ISO_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")


@dataclass(frozen=True)
class _SpreadMtmSpec:
    pos: Position
    legs: tuple[OptionLegRequestDict, OptionLegRequestDict]
    price_kind: Literal["debit", "credit"]
    width_pts: float


def _resolve_position_expiry(pos: Position) -> str | None:
    for raw in (pos.exit_by_date or "", pos.broker_ref or "", pos.notes or ""):
        m = _ISO_DATE_RE.search(raw)
        if m:
            try:
                return format_iso_expiry(m.group(1))
            except ValueError:
                continue
    return None


def parse_position_option_legs(
    pos: Position,
) -> tuple[list[OptionLegRequestDict], Literal["debit", "credit"], float] | None:
    """Extract the 2 option legs, spread pricing side (debit/credit), and strike width from an open spread."""
    if pos.status != "open" or str(pos.instrument or "").lower() != "option_spread":
        return None
    expiry = _resolve_position_expiry(pos)
    if not expiry:
        return None
    m = _STRIKE_PAIR_RE.search(pos.notes or "")
    if not m:
        return None
    k1, r1, k2, r2 = float(m.group(1)), m.group(2).upper(), float(m.group(3)), m.group(4).upper()
    if r1 != r2 or k1 <= 0 or k2 <= 0 or abs(k1 - k2) < 1e-6:
        return None
    right: Literal["C", "P"] = "C" if r1 == "C" else "P"
    lo, hi = min(k1, k2), max(k1, k2)
    width = round(hi - lo, 4)
    direction = str(pos.direction or "short").strip().lower()
    low_notes = (pos.notes or "").lower()
    is_credit = (
        "credit" in low_notes
        or "bull put" in low_notes
        or "bear call" in low_notes
        or (direction == "long" and right == "P")
        or (direction == "short" and right == "C")
    )
    if right == "P":
        k_long, k_short = (lo, hi) if is_credit else (hi, lo)
    else:
        k_long, k_short = (hi, lo) if is_credit else (lo, hi)

    qty = max(1, int(pos.qty or 1))
    sym = pos.symbol.strip().upper()
    legs: list[OptionLegRequestDict] = [
        {
            "symbol": sym,
            "expiry": expiry,
            "strike": k_long,
            "right": right,
            "action": "BUY",
            "qty": qty,
            "label": f"{sym} Long {k_long:g}{right}",
        },
        {
            "symbol": sym,
            "expiry": expiry,
            "strike": k_short,
            "right": right,
            "action": "SELL",
            "qty": qty,
            "label": f"{sym} Short {k_short:g}{right}",
        },
    ]
    return legs, ("credit" if is_credit else "debit"), width


def _compute_spread_mtm_entry(
    spec: _SpreadMtmSpec,
    quotes: tuple[LiveOptionQuoteDict, LiveOptionQuoteDict],
    *,
    as_of: str,
    pricing_source: PricingSource,
) -> LiveOpenMtmEntryDict | None:
    q_long, q_short = quotes
    if q_long["mid"] is None or q_long["mid"] <= 0.0 or q_short["mid"] is None or q_short["mid"] <= 0.0:
        return None
    qty = max(1, int(spec.pos.qty or 1))
    bp = float(spec.pos.buying_power_usd or spec.pos.risk_usd or 0.0)
    if spec.price_kind == "debit":
        net_mid_pts = max(0.0, float(q_long["mid"]) - float(q_short["mid"]))
        mark_val_usd = round(net_mid_pts * 100.0 * qty, 2)
        unrl_usd = round(mark_val_usd - bp, 2)
    else:
        close_pts = max(0.0, float(q_short["mid"]) - float(q_long["mid"]))
        entry_credit_usd = max(0.0, spec.width_pts * 100.0 * qty - bp)
        mark_val_usd = round(-close_pts * 100.0 * qty, 2)
        unrl_usd = round(entry_credit_usd - (close_pts * 100.0 * qty), 2)
        net_mid_pts = close_pts

    hs_vals = [float(q["half_spread_pct"]) for q in quotes if q["half_spread_pct"] is not None]
    return {
        "position_id": spec.pos.id,
        "symbol": spec.pos.symbol.upper(),
        "mark_value_usd": mark_val_usd,
        "unrealized_pnl_usd": unrl_usd,
        "pricing_source": pricing_source,
        "as_of": as_of,
        "net_mid_pts": round(net_mid_pts, 4),
        "legs_quoted": 2,
        "legs_total": 2,
        "max_half_spread_pct": round(max(hs_vals), 2) if hs_vals else None,
    }


def mark_open_positions_tws(
    adapter: IBKRTWSAdapter,
    positions: Sequence[Position],
) -> LiveOpenMtmResultDict:
    """Fetch live/delayed intraday Bid/Ask MTM for all eligible open option spreads in one IBKR session."""
    now_iso = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    psrc = _pricing_source_for_mdt(adapter.market_data_type)
    specs: list[_SpreadMtmSpec] = []
    skipped_ids: list[str] = []
    for p in positions:
        if p.status != "open":
            continue
        parsed = parse_position_option_legs(p)
        if parsed is None:
            if str(p.instrument or "").lower().startswith("option"):
                skipped_ids.append(p.id)
            continue
        legs, pkind, width = parsed
        specs.append(_SpreadMtmSpec(pos=p, legs=(legs[0], legs[1]), price_kind=pkind, width_pts=width))

    if not specs:
        return {
            "connected": False,
            "account_mode": "OFFLINE",
            "pricing_source": psrc,
            "as_of": now_iso,
            "marked_count": 0,
            "eligible_count": 0,
            "marks": {},
            "skipped_ids": skipped_ids,
            "warnings": ["No open option spreads with strikes and expiry found to mark via IB Gateway."],
        }

    if not adapter.is_installed():
        return {
            "connected": False,
            "account_mode": "OFFLINE",
            "pricing_source": "bs_estimate",
            "as_of": now_iso,
            "marked_count": 0,
            "eligible_count": len(specs),
            "marks": {},
            "skipped_ids": skipped_ids,
            "warnings": ["Optional 'ib_async' is not installed — cannot fetch live IB Gateway MTM."],
        }

    all_legs: list[OptionLegRequestDict] = []
    for sp in specs:
        all_legs.extend(sp.legs)

    def _do_mark() -> LiveOpenMtmResultDict:
        ib_mod = adapter._load_ib_module()
        ib = None
        warnings: list[str] = []
        seen_err_codes: set[int] = set()

        def _on_ib_error(_req_id: Any, error_code: Any, _error_str: Any, _contract: Any = None) -> None:
            try:
                seen_err_codes.add(int(error_code))
            except (TypeError, ValueError):
                pass

        adapter._last_check_at = now_iso
        try:
            ib = adapter._connect_readonly(ib_mod)
            err_ev = getattr(ib, "errorEvent", None)
            if err_ev is not None and hasattr(err_ev, "__iadd__"):
                err_ev += _on_ib_error
            accts = list(ib.managedAccounts() or []) if hasattr(ib, "managedAccounts") else []
            adapter._last_masked_account = mask_account_id(accts[0]) if accts else ""
            adapter._last_connected = True
            adapter._last_error = ""

            qual_legs, eff_legs, qual_notes = _qualify_legs_batch(ib, ib_mod, None, all_legs)
            warnings.extend(qual_notes)

            req_slots = [
                (idx, ql)
                for idx, ql in enumerate(qual_legs)
                if ql is not None and int(getattr(ql, "conId", 0) or 0) > 0
            ]
            tkr_by_slot = _fetch_tickers_streaming(ib, req_slots, seen_err_codes=seen_err_codes)

            parsed_legs: list[LiveOptionQuoteDict] = [
                parse_tws_option_ticker(eff_legs[i], tkr_by_slot.get(i, object()), pricing_source=psrc)
                for i in range(len(eff_legs))
            ]

            marks: dict[str, LiveOpenMtmEntryDict] = {}
            missing_syms: list[str] = []
            for sp_idx, sp in enumerate(specs):
                q_pair = (parsed_legs[sp_idx * 2], parsed_legs[sp_idx * 2 + 1])
                entry = _compute_spread_mtm_entry(sp, q_pair, as_of=now_iso, pricing_source=psrc)
                if entry is not None:
                    marks[sp.pos.id] = entry
                else:
                    missing_syms.append(sp.pos.symbol.upper())

            for diag in _classify_ibkr_error_codes(seen_err_codes):
                if diag not in warnings:
                    warnings.insert(0, diag)
            if missing_syms and not (seen_err_codes & {10197, 354, 10089}):
                warnings.append(
                    f"IBKR Paper returned incomplete Bid/Ask quotes for {', '.join(missing_syms)} — kept previous Flex EOD mark."
                )

            return {
                "connected": True,
                "account_mode": adapter.account_mode,
                "pricing_source": psrc,
                "as_of": now_iso,
                "marked_count": len(marks),
                "eligible_count": len(specs),
                "marks": marks,
                "skipped_ids": skipped_ids,
                "warnings": warnings,
            }
        except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
            adapter._last_connected = False
            adapter._last_error = f"TWS MTM fetch failed ({adapter.host}:{adapter.port}): {exc}"[:220]
            raise RuntimeError(adapter._last_error) from exc
        finally:
            if ib is not None:
                err_ev = getattr(ib, "errorEvent", None)
                if err_ev is not None and hasattr(err_ev, "__isub__"):
                    try:
                        err_ev -= _on_ib_error
                    except (ValueError, RuntimeError):
                        pass
            adapter._safe_disconnect(ib)

    return _run_with_thread_event_loop(_do_mark)
