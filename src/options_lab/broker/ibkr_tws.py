"""
Read-Only IBKR IB Gateway / TWS Live Option Chain & Greeks Adapter.

Security & Zero-Dependency Guarantees:
  - Base Options Lab runtime has ZERO third-party dependencies. `ib_async` is imported
    lazily only when installed (`poetry install --with ibkr` or `pip install ib_async`).
  - Strictly enforces loopback-only host (`127.0.0.1`, `localhost`, `::1`).
  - Strictly restricts ports to official IBKR TWS/Gateway sockets (Paper `7497`/`4002`
    by default; Live `7496`/`4001` blocked unless `IBKR_ALLOW_LIVE_READ=1`).
  - Hard-locked `readonly=True` on every socket session; zero order-entry methods.
  - Masks account IDs (`DU***789` / `U***456`) and never stores secrets on disk.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import importlib
import importlib.util
import math
import os
import re
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from options_lab.broker.protocol import mask_account_id
from options_lab.broker.types import (
    LiveOptionQuoteDict,
    OptionLegRequestDict,
    PricingSource,
    TWSAccountMode,
    TWSStatusDict,
)

ALLOWED_TWS_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
PAPER_TWS_PORTS = frozenset({7497, 4002})
LIVE_TWS_PORTS = frozenset({7496, 4001})
ALLOWED_TWS_PORTS = PAPER_TWS_PORTS | LIVE_TWS_PORTS

DEFAULT_TWS_HOST = "127.0.0.1"
DEFAULT_TWS_PORT = 4002  # IB Gateway Paper default (7497 for TWS Paper)
DEFAULT_TWS_CLIENT_ID = 41
CLIENT_ID_POOL_SIZE = 50
MAX_CONNECT_RETRIES_326 = 4
DEFAULT_TWS_TIMEOUT_SEC = 5.0
STREAM_SNAPSHOT_MAX_SEC = 5.5
STREAM_POLL_STEP_SEC = 0.15
DEFAULT_MARKET_DATA_TYPE = 4  # 1=Live, 3=Delayed, 4=Delayed-Frozen (best for Paper + EU morning hours)

MAX_HALF_SPREAD_PCT = 5.0
MIN_OPEN_INTEREST = 100

_INDEX_SPEC_MAP: dict[str, tuple[str, str, str]] = {
    "^GSPC": ("SPX", "CBOE", "SPXW"),
    "SPX": ("SPX", "CBOE", "SPXW"),
    "XSP": ("XSP", "CBOE", "XSP"),
    "^RUT": ("RUT", "RUSSELL", "RUTW"),
    "RUT": ("RUT", "RUSSELL", "RUTW"),
    "^VIX": ("VIX", "CBOE", "VIX"),
    "VIX": ("VIX", "CBOE", "VIX"),
}


def is_ib_async_installed() -> bool:
    """Return True if the optional `ib_async` package is importable."""
    return importlib.util.find_spec("ib_async") is not None


def validate_loopback_host(host: str) -> str:
    """Reject any non-loopback IBKR TWS/Gateway host immediately."""
    cleaned = str(host or "").strip().lower()
    if cleaned not in ALLOWED_TWS_HOSTS:
        raise ValueError(
            f"Forbidden IBKR TWS host '{host}'. Only loopback hosts {sorted(ALLOWED_TWS_HOSTS)} are permitted."
        )
    return cleaned


def validate_tws_port(port: int, *, allow_live_read: bool = False) -> tuple[int, TWSAccountMode]:
    """Enforce official IBKR TWS/Gateway ports and Paper-first guard."""
    try:
        p = int(port)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid IBKR TWS port: {port!r}") from exc
    if p not in ALLOWED_TWS_PORTS:
        raise ValueError(
            f"Unsupported IBKR port {p}. Allowed official ports: "
            f"Paper (7497 TWS / 4002 Gateway) or Live (7496 TWS / 4001 Gateway)."
        )
    if p in LIVE_TWS_PORTS:
        if not allow_live_read:
            raise ValueError(
                f"Live IBKR port {p} is blocked by Paper-first guard. "
                "Use Paper port 7497/4002, or set IBKR_ALLOW_LIVE_READ=1 for read-only live quotes."
            )
        return p, "LIVE"
    return p, "PAPER"


def normalize_ibkr_expiry(expiry: str) -> str:
    """Normalize ISO 'YYYY-MM-DD' or 'YYYYMMDD' expiry string into IBKR 'YYYYMMDD' format."""
    digits = re.sub(r"[^0-9]", "", str(expiry or "").strip())
    if len(digits) != 8:
        raise ValueError(f"Invalid option expiry '{expiry}': expected YYYY-MM-DD or YYYYMMDD.")
    dt.date(int(digits[:4]), int(digits[4:6]), int(digits[6:8]))
    return digits


def format_iso_expiry(yyyymmdd: str) -> str:
    """Convert 'YYYYMMDD' to 'YYYY-MM-DD'."""
    d = normalize_ibkr_expiry(yyyymmdd)
    return f"{d[:4]}-{d[4:6]}-{d[6:8]}"


def _is_third_friday(yyyymmdd: str) -> bool:
    d = dt.date(int(yyyymmdd[:4]), int(yyyymmdd[4:6]), int(yyyymmdd[6:8]))
    return d.weekday() == 4 and 15 <= d.day <= 21


def _clean_positive_float(val: object) -> float | None:
    if val is None or isinstance(val, bool) or not isinstance(val, int | float | str):
        return None
    try:
        f = float(val)
    except ValueError:
        return None
    if not math.isfinite(f) or f < 0.0:
        return None
    return f


def _clean_signed_float(val: object) -> float | None:
    if val is None or isinstance(val, bool) or not isinstance(val, int | float | str):
        return None
    try:
        f = float(val)
    except ValueError:
        return None
    if not math.isfinite(f):
        return None
    return f


def _clean_nonneg_int(val: object) -> int | None:
    f = _clean_positive_float(val)
    if f is None:
        return None
    return int(round(f))


def _pricing_source_for_mdt(market_data_type: int) -> PricingSource:
    return "ibkr_live" if int(market_data_type) in (1, 2) else "ibkr_delayed"


def _extract_ticker_greeks(ticker: Any) -> Any:
    for attr in ("modelGreeks", "lastGreeks", "bidGreeks", "askGreeks"):
        g = getattr(ticker, attr, None)
        if g is not None and (
            _clean_signed_float(getattr(g, "delta", None)) is not None
            or _clean_positive_float(getattr(g, "impliedVol", None)) is not None
        ):
            return g
    return None


def _extract_open_interest(ticker: Any, right: Literal["C", "P"]) -> int | None:
    primary = "callOpenInterest" if right == "C" else "putOpenInterest"
    for attr in (primary, "openInterest"):
        oi = _clean_nonneg_int(getattr(ticker, attr, None))
        if oi is not None:
            return oi
    return None


def _evaluate_ticker_liquidity(
    leg: OptionLegRequestDict,
    bid: float | None,
    ask: float | None,
    half_spread_pct: float | None,
    oi: int | None,
) -> tuple[bool, bool, list[str]]:
    warnings: list[str] = []
    tag = f"{leg['symbol']} {leg['strike']:g}{leg['right']}"
    if bid is None or ask is None or bid <= 0.0 or ask <= 0.0:
        warnings.append(f"{tag}: missing live Bid/Ask quote")
    liquidity_ok = half_spread_pct is not None and half_spread_pct <= MAX_HALF_SPREAD_PCT
    if half_spread_pct is not None and half_spread_pct > MAX_HALF_SPREAD_PCT:
        warnings.append(f"{tag}: wide half-spread {half_spread_pct:.1f}% (> {MAX_HALF_SPREAD_PCT:.0f}%)")
    oi_ok = oi is None or oi >= MIN_OPEN_INTEREST
    if oi is not None and oi < MIN_OPEN_INTEREST:
        warnings.append(f"{tag}: low open interest {oi} (< {MIN_OPEN_INTEREST})")
    return liquidity_ok, oi_ok, warnings


def parse_tws_option_ticker(
    leg: OptionLegRequestDict,
    ticker: Any,
    *,
    pricing_source: PricingSource = "ibkr_live",
) -> LiveOptionQuoteDict:
    """Parse an `ib_async.Ticker` (or mock equivalent) into a validated `LiveOptionQuoteDict`."""
    bid = _clean_positive_float(getattr(ticker, "bid", None))
    ask = _clean_positive_float(getattr(ticker, "ask", None))
    last = _clean_positive_float(getattr(ticker, "last", None))
    close_px = _clean_positive_float(getattr(ticker, "close", None))

    mid: float | None = None
    if bid is not None and ask is not None and bid > 0.0 and ask >= bid:
        mid = round(0.5 * (bid + ask), 4)
    elif last is not None and last > 0.0:
        mid = round(last, 4)
    elif close_px is not None and close_px > 0.0:
        mid = round(close_px, 4)

    half_spread_pct: float | None = None
    if bid is not None and ask is not None and bid > 0.0 and ask >= bid and mid is not None and mid > 0.0:
        half_spread_pct = round(((ask - bid) / (2.0 * mid)) * 100.0, 2)

    greeks = _extract_ticker_greeks(ticker)
    raw_iv = _clean_positive_float(getattr(greeks, "impliedVol", None)) if greeks is not None else None
    iv_pct = round(raw_iv * 100.0, 2) if (raw_iv is not None and raw_iv > 0.0) else None
    delta = _clean_signed_float(getattr(greeks, "delta", None)) if greeks is not None else None
    gamma = _clean_signed_float(getattr(greeks, "gamma", None)) if greeks is not None else None
    theta = _clean_signed_float(getattr(greeks, "theta", None)) if greeks is not None else None
    vega = _clean_signed_float(getattr(greeks, "vega", None)) if greeks is not None else None

    oi = _extract_open_interest(ticker, leg["right"])
    vol = _clean_nonneg_int(getattr(ticker, "volume", None))
    contract = getattr(ticker, "contract", None)
    con_id = int(getattr(contract, "conId", 0) or 0)
    liquidity_ok, oi_ok, warnings = _evaluate_ticker_liquidity(leg, bid, ask, half_spread_pct, oi)

    lbl = str(leg.get("label") or f"{leg['action']} {leg['qty']}x {leg['strike']:g}{leg['right']}")
    return {
        "symbol": str(leg["symbol"]).upper(),
        "con_id": con_id,
        "expiry": format_iso_expiry(leg["expiry"]),
        "strike": float(leg["strike"]),
        "right": leg["right"],
        "action": leg["action"],
        "qty": max(1, int(leg["qty"])),
        "label": lbl,
        "bid": round(bid, 4) if bid is not None else None,
        "ask": round(ask, 4) if ask is not None else None,
        "mid": mid,
        "last": round(last, 4) if last is not None else None,
        "iv_pct": iv_pct,
        "delta": round(delta, 4) if delta is not None else None,
        "gamma": round(gamma, 5) if gamma is not None else None,
        "theta": round(theta, 4) if theta is not None else None,
        "vega": round(vega, 4) if vega is not None else None,
        "open_interest": oi,
        "volume": vol,
        "half_spread_pct": half_spread_pct,
        "liquidity_ok": liquidity_ok,
        "oi_ok": oi_ok,
        "pricing_source": pricing_source,
        "warnings": warnings,
    }


def _build_option_contract(
    ib_mod: Any,
    leg: OptionLegRequestDict,
    *,
    expiry_override: str | None = None,
    use_trading_class: bool = True,
) -> Any:
    raw_sym = str(leg["symbol"]).strip().upper()
    exp_ib = normalize_ibkr_expiry(expiry_override or leg["expiry"])
    strike = float(leg["strike"])
    right = leg["right"]
    exch = str(leg.get("exchange") or "SMART")
    idx_spec = _INDEX_SPEC_MAP.get(raw_sym)
    if idx_spec is not None:
        ib_sym, _idx_exch, pm_tc = idx_spec
        if use_trading_class:
            return ib_mod.Option(
                symbol=ib_sym,
                lastTradeDateOrContractMonth=exp_ib,
                strike=strike,
                right=right,
                exchange=exch,
                currency="USD",
                tradingClass=pm_tc,
            )
        return ib_mod.Option(
            symbol=ib_sym,
            lastTradeDateOrContractMonth=exp_ib,
            strike=strike,
            right=right,
            exchange=exch,
            currency="USD",
        )
    if use_trading_class:
        return ib_mod.Option(
            symbol=raw_sym,
            lastTradeDateOrContractMonth=exp_ib,
            strike=strike,
            right=right,
            exchange=exch,
            currency="USD",
            tradingClass=raw_sym,
        )
    return ib_mod.Option(
        symbol=raw_sym,
        lastTradeDateOrContractMonth=exp_ib,
        strike=strike,
        right=right,
        exchange=exch,
        currency="USD",
    )


def _fetch_listed_expirations(
    ib: Any,
    und_contract: Any,
    symbol: str,
    exp_cache: dict[str, set[str]],
) -> set[str]:
    """Fetch and cache listed IBKR option expirations once per underlying per session."""
    key = symbol.upper()
    if key in exp_cache:
        return exp_cache[key]
    if not hasattr(ib, "reqSecDefOptParams") or und_contract is None:
        exp_cache[key] = set()
        return set()
    con_id = int(getattr(und_contract, "conId", 0) or 0)
    if con_id <= 0:
        exp_cache[key] = set()
        return set()
    sec_type = str(getattr(und_contract, "secType", "") or ("IND" if key in _INDEX_SPEC_MAP else "STK"))
    ib_sym = _INDEX_SPEC_MAP[key][0] if key in _INDEX_SPEC_MAP else key
    try:
        chains = list(ib.reqSecDefOptParams(ib_sym, "", sec_type, con_id) or [])
    except (OSError, RuntimeError, TimeoutError, ValueError):
        exp_cache[key] = set()
        return set()
    std_chains = [
        c
        for c in chains
        if str(getattr(c, "multiplier", "100")) == "100"
        and str(getattr(c, "exchange", "")) in ("SMART", "CBOE", "RUSSELL")
        and str(getattr(c, "tradingClass", "")) in (ib_sym, f"{ib_sym}W")
    ]
    all_exps: set[str] = set()
    for ch in (std_chains or chains):
        for e in getattr(ch, "expirations", ()) or ():
            if isinstance(e, str) and len(e) == 8 and e.isdigit():
                all_exps.add(e)
    exp_cache[key] = all_exps
    return all_exps


def _find_nearest_listed_expiry(
    ib: Any,
    und_contract: Any,
    symbol: str,
    requested_yyyymmdd: str,
    max_day_diff: int = 7,
    exp_cache: dict[str, set[str]] | None = None,
) -> str | None:
    """Query IBKR option chain params to snap holiday/non-standard expiries to the nearest listed expiry."""
    all_exps = _fetch_listed_expirations(ib, und_contract, symbol, exp_cache if exp_cache is not None else {})
    if not all_exps:
        return None
    req_d = dt.date(int(requested_yyyymmdd[:4]), int(requested_yyyymmdd[4:6]), int(requested_yyyymmdd[6:8]))
    best_exp: str | None = None
    best_diff = max_day_diff + 1
    for exp_s in sorted(all_exps):
        try:
            d = dt.date(int(exp_s[:4]), int(exp_s[4:6]), int(exp_s[6:8]))
        except ValueError:
            continue
        diff = abs((d - req_d).days)
        if diff < best_diff:
            best_diff = diff
            best_exp = exp_s
    return best_exp


def _qualify_single_leg(
    ib: Any,
    ib_mod: Any,
    und_contract: Any,
    leg: OptionLegRequestDict,
    *,
    skip_with_tc: bool = False,
    exp_cache: dict[str, set[str]] | None = None,
) -> tuple[Any | None, str, str | None]:
    """Qualify one option leg with fallback (without tradingClass, then nearest IBKR listed expiry)."""
    req_exp = normalize_ibkr_expiry(leg["expiry"])
    tc_tries = (False,) if skip_with_tc else (True, False)
    for use_tc in tc_tries:
        cand = _build_option_contract(ib_mod, leg, expiry_override=req_exp, use_trading_class=use_tc)
        q_list = list(ib.qualifyContracts(cand) or [])
        q0 = q_list[0] if q_list else None
        if q0 is not None and int(getattr(q0, "conId", 0) or 0) > 0:
            return q0, req_exp, None

    snapped = _find_nearest_listed_expiry(ib, und_contract, leg["symbol"], req_exp, exp_cache=exp_cache)
    if snapped and snapped != req_exp:
        for use_tc in (True, False):
            cand = _build_option_contract(ib_mod, leg, expiry_override=snapped, use_trading_class=use_tc)
            q_list = list(ib.qualifyContracts(cand) or [])
            q0 = q_list[0] if q_list else None
            if q0 is not None and int(getattr(q0, "conId", 0) or 0) > 0:
                note = f"Snapped expiry {format_iso_expiry(req_exp)} -> {format_iso_expiry(snapped)} (nearest IBKR listed expiry)"
                return q0, snapped, note
    return None, req_exp, f"IBKR could not qualify contract {leg['symbol']} {format_iso_expiry(req_exp)} {leg['strike']:g}{leg['right']}"


def _qualify_legs_batch(
    ib: Any,
    ib_mod: Any,
    und_contract: Any,
    legs: Sequence[OptionLegRequestDict],
) -> tuple[list[Any | None], list[OptionLegRequestDict], list[str]]:
    """Qualify all legs in one parallel IBKR round-trip; fall back only for failed legs."""
    first_cands = [_build_option_contract(ib_mod, lg, use_trading_class=True) for lg in legs]
    try:
        ib.qualifyContracts(*first_cands)
    except (OSError, RuntimeError, TimeoutError, ValueError):
        pass

    qual_legs: list[Any | None] = []
    eff_legs: list[OptionLegRequestDict] = []
    notes: list[str] = []
    exp_cache: dict[str, set[str]] = {}

    for lg, cand in zip(legs, first_cands, strict=True):
        if int(getattr(cand, "conId", 0) or 0) > 0:
            qual_legs.append(cand)
            eff_legs.append(lg)
            continue
        q_leg, used_exp, note = _qualify_single_leg(
            ib, ib_mod, und_contract, lg, skip_with_tc=True, exp_cache=exp_cache
        )
        qual_legs.append(q_leg)
        if used_exp != normalize_ibkr_expiry(lg["expiry"]):
            eff_legs.append({**lg, "expiry": format_iso_expiry(used_exp)})
        else:
            eff_legs.append(lg)
        if note and note not in notes:
            notes.append(note)
    return qual_legs, eff_legs, notes


def _classify_ibkr_error_codes(error_codes: set[int]) -> list[str]:
    notes: list[str] = []
    if 10197 in error_codes:
        notes.append(
            "IBKR Error 10197: Competing IBKR live session active — explicitly click Log Out in IBKR Client Portal / "
            "Mobile (closing a tab/app leaves a ~10–15m server session lock) or restart IB Gateway Paper, then retry."
        )
    if 354 in error_codes or 10089 in error_codes:
        notes.append(
            "IBKR Error 354/10089: Market data subscription required for this symbol (try Delayed-Frozen data mode)."
        )
    return notes


def _finalize_quote_warnings(
    symbol: str,
    out_legs: Sequence[LiveOptionQuoteDict],
    warnings: list[str],
    seen_err_codes: set[int],
) -> list[str]:
    """Collapse redundant per-leg missing-quote errors into one clear root-cause message."""
    res = list(warnings)
    all_missing = bool(out_legs) and all(
        lg["bid"] is None or lg["ask"] is None or lg["bid"] <= 0.0 or lg["ask"] <= 0.0 for lg in out_legs
    )
    if all_missing:
        res = [w for w in res if not w.endswith(": missing live Bid/Ask quote")]
        if not (seen_err_codes & {10197, 354, 10089}):
            res.insert(
                0,
                f"0/{len(out_legs)} {symbol} legs received IBKR Bid/Ask quotes (no Error 10197 — IBKR Paper data farm "
                f"may be waking up or clearing a recent live session); retry in a few seconds.",
            )
    for diag in _classify_ibkr_error_codes(seen_err_codes):
        if diag not in res:
            res.insert(0, diag)
    return res


def _ticker_has_live_opt_quote(tkr: Any) -> bool:
    bid = _clean_positive_float(getattr(tkr, "bid", None))
    ask = _clean_positive_float(getattr(tkr, "ask", None))
    return bid is not None and bid > 0.0 and ask is not None and ask > 0.0 and _extract_ticker_greeks(tkr) is not None


def _ticker_has_closed_opt_quote(tkr: Any) -> bool:
    close_px = _clean_positive_float(getattr(tkr, "close", None))
    return (close_px is not None and close_px > 0.0) or _extract_ticker_greeks(tkr) is not None


def _fetch_tickers_streaming(
    ib: Any,
    req_slots: Sequence[tuple[int, Any]],
    *,
    seen_err_codes: set[int] | None = None,
) -> dict[int, Any]:
    """
    Use streaming `reqMktData(..., snapshot=False)` + generic tick `'101'` (option OI) and
    `cancelMktData()` instead of `reqTickers()` (`snapshot=True`).

    This avoids IBKR Paper's flaky `snapshot=True` Error 10197 race, cuts latency from ~12s
    to ~0.7s, and populates real Open Interest alongside Bid/Ask/IV/Greeks.
    Falls back to `reqTickers` for lightweight test doubles that only mock `reqTickers`.
    """
    if not req_slots:
        return {}
    if not (hasattr(ib, "reqMktData") and hasattr(ib, "cancelMktData") and hasattr(ib, "sleep")):
        raw_tkrs = list(ib.reqTickers(*[c for _, c in req_slots]) or [])
        return {slot: tkr for (slot, _c), tkr in zip(req_slots, raw_tkrs, strict=False)}

    tkr_by_slot: dict[int, Any] = {}
    subscribed: list[Any] = []
    try:
        for slot, contract in req_slots:
            gticks = "101" if slot >= 0 else ""
            tkr_by_slot[slot] = ib.reqMktData(contract, gticks, False, False)
            subscribed.append(contract)

        opt_tkrs = [tkr_by_slot[slot] for slot, _c in req_slots if slot >= 0]
        start = time.monotonic()
        oi_grace_until: float | None = None
        while (time.monotonic() - start) < STREAM_SNAPSHOT_MAX_SEC:
            ib.sleep(STREAM_POLL_STEP_SEC)
            now = time.monotonic()
            if (
                seen_err_codes
                and 10197 in seen_err_codes
                and (now - start) >= 1.2
                and not any(_ticker_has_closed_opt_quote(t) or _ticker_has_live_opt_quote(t) for t in opt_tkrs)
            ):
                break
            if opt_tkrs and all(_ticker_has_live_opt_quote(t) for t in opt_tkrs):
                if oi_grace_until is None:
                    oi_grace_until = now + 0.25
                if now >= oi_grace_until:
                    break
            elif opt_tkrs and (now - start) >= 3.0 and all(_ticker_has_closed_opt_quote(t) for t in opt_tkrs):
                break
        return tkr_by_slot
    finally:
        for contract in subscribed:
            try:
                ib.cancelMktData(contract)
            except (OSError, RuntimeError):
                pass
        try:
            ib.sleep(0.05)
        except (OSError, RuntimeError):
            pass


def _build_underlying_contract(ib_mod: Any, symbol: str) -> Any:
    raw_sym = str(symbol).strip().upper()
    idx_spec = _INDEX_SPEC_MAP.get(raw_sym)
    if idx_spec is not None:
        ib_sym, idx_exch, _tc = idx_spec
        return ib_mod.Index(symbol=ib_sym, exchange=idx_exch, currency="USD")
    return ib_mod.Stock(symbol=raw_sym, exchange="SMART", currency="USD")


def _run_with_thread_event_loop(fn: Callable[[], Any]) -> Any:
    """Ensure worker threads (such as ThreadingHTTPServer) have an asyncio event loop for ib_async.

    Briefly drains pending transport close callbacks before closing the loop so Windows
    ProactorEventLoop flushes TCP FIN cleanly and IB Gateway releases the client ID immediately.
    """
    try:
        asyncio.get_running_loop()
        return fn()
    except RuntimeError:
        pass
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return fn()
    finally:
        try:
            if not loop.is_closed():
                try:
                    loop.run_until_complete(asyncio.sleep(0.05))
                    loop.run_until_complete(loop.shutdown_asyncgens())
                except (OSError, RuntimeError):
                    pass
                loop.close()
        finally:
            asyncio.set_event_loop(None)


def _is_client_id_in_use_error(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return "326" in msg or "client id is already in use" in msg


@dataclass
class IBKRTWSConfig:
    host: str = DEFAULT_TWS_HOST
    port: int = DEFAULT_TWS_PORT
    client_id: int = DEFAULT_TWS_CLIENT_ID
    timeout_sec: float = DEFAULT_TWS_TIMEOUT_SEC
    market_data_type: int = DEFAULT_MARKET_DATA_TYPE
    allow_live_read: bool = False

    @classmethod
    def from_env(cls) -> IBKRTWSConfig:
        host = os.environ.get("IBKR_TWS_HOST", DEFAULT_TWS_HOST).strip() or DEFAULT_TWS_HOST
        raw_port = os.environ.get("IBKR_TWS_PORT", str(DEFAULT_TWS_PORT)).strip()
        raw_cid = os.environ.get("IBKR_TWS_CLIENT_ID", str(DEFAULT_TWS_CLIENT_ID)).strip()
        raw_mdt = os.environ.get("IBKR_TWS_MARKET_DATA_TYPE", str(DEFAULT_MARKET_DATA_TYPE)).strip()
        allow_live = os.environ.get("IBKR_ALLOW_LIVE_READ", "").strip().lower() in ("1", "true", "yes")
        port = int(raw_port) if raw_port.isdigit() else DEFAULT_TWS_PORT
        cid = int(raw_cid) if raw_cid.isdigit() else DEFAULT_TWS_CLIENT_ID
        mdt = int(raw_mdt) if raw_mdt in ("1", "2", "3", "4") else DEFAULT_MARKET_DATA_TYPE
        return cls(
            host=host,
            port=port,
            client_id=max(1, min(999, cid)),
            market_data_type=mdt,
            allow_live_read=allow_live,
        )


class IBKRTWSAdapter:
    """Read-only Paper-first IBKR TWS / IB Gateway adapter for live option chains & Greeks."""

    def __init__(
        self,
        config: IBKRTWSConfig | None = None,
        *,
        ib_module_loader: Callable[[], Any] | None = None,
    ) -> None:
        cfg = config or IBKRTWSConfig.from_env()
        self.host = validate_loopback_host(cfg.host)
        self.port, self.account_mode = validate_tws_port(cfg.port, allow_live_read=cfg.allow_live_read)
        self.client_id = max(1, min(999, int(cfg.client_id)))
        self.timeout_sec = max(1.0, min(20.0, float(cfg.timeout_sec)))
        self.market_data_type = int(cfg.market_data_type) if int(cfg.market_data_type) in (1, 2, 3, 4) else 3
        self.allow_live_read = bool(cfg.allow_live_read)
        self._ib_module_loader = ib_module_loader
        self._cid_lock = threading.Lock()
        self._cid_offset = 0
        self._last_connected = False
        self._last_masked_account = ""
        self._last_check_at = "never"
        self._last_error = ""

    @property
    def name(self) -> str:
        return "ibkr_tws"

    @property
    def read_only(self) -> bool:
        return True

    def is_installed(self) -> bool:
        if self._ib_module_loader is not None:
            return True
        return is_ib_async_installed()

    def _load_ib_module(self) -> Any:
        if self._ib_module_loader is not None:
            return self._ib_module_loader()
        if not is_ib_async_installed():
            raise RuntimeError(
                "Optional dependency 'ib_async' is not installed. "
                "Install with: poetry install --with ibkr (or pip install ib_async)."
            )
        return importlib.import_module("ib_async")

    def get_status(self) -> TWSStatusDict:
        installed = self.is_installed()
        status: TWSStatusDict = {
            "installed": installed,
            "configured": installed,
            "connected": self._last_connected,
            "read_only": True,
            "host": self.host,
            "port": self.port,
            "client_id": self.client_id,
            "account_mode": self.account_mode if self._last_connected else "OFFLINE",
            "masked_account_id": self._last_masked_account,
            "market_data_type": self.market_data_type,
            "last_check_at": self._last_check_at,
            "live_read_allowed": self.allow_live_read,
        }
        if self._last_error:
            status["error"] = self._last_error
        if not installed:
            status["hint"] = "Install optional ibkr extra (`poetry install --with ibkr` or `pip install ib_async`) to enable live Paper TWS chains."
        elif not self._last_connected:
            status["hint"] = f"Open IB Gateway / TWS Paper ({self.host}:{self.port}) with Read-Only API enabled and click Test Paper Connection."
        return status

    def _next_client_id(self) -> int:
        """Rotate across a small dedicated client-ID pool so rapid back-to-back snapshots never collide."""
        with self._cid_lock:
            base = self.client_id
            span = min(CLIENT_ID_POOL_SIZE, max(1, 999 - base + 1))
            cid = base + (self._cid_offset % span)
            self._cid_offset = (self._cid_offset + 1) % span
            return cid

    def _connect_readonly(self, ib_mod: Any) -> Any:
        last_exc: Exception | None = None
        for attempt in range(MAX_CONNECT_RETRIES_326):
            cid = self._next_client_id()
            ib = ib_mod.IB()
            try:
                # Always enforce read-only API sessions (zero order-submission capability)
                ib.connect(
                    self.host,
                    self.port,
                    clientId=cid,
                    readonly=True,
                    timeout=self.timeout_sec,
                )
                if hasattr(ib, "RequestTimeout"):
                    ib.RequestTimeout = min(8.0, max(self.timeout_sec, 6.0))
                if hasattr(ib, "reqMarketDataType"):
                    ib.reqMarketDataType(self.market_data_type)
                return ib
            except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
                self._safe_disconnect(ib)
                last_exc = exc
                if _is_client_id_in_use_error(exc) and attempt < (MAX_CONNECT_RETRIES_326 - 1):
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    def _safe_disconnect(self, ib: Any) -> None:
        if ib is None:
            return
        try:
            # Detach hasData before disconnect() so in-flight binary protobuf frames arriving
            # during Windows TCP FIN teardown cannot re-enter _onSocketHasData after reset().
            client = getattr(ib, "client", None)
            conn = getattr(client, "conn", None)
            has_data = getattr(conn, "hasData", None)
            if has_data is not None and hasattr(has_data, "clear"):
                has_data.clear()
        except (AttributeError, RuntimeError):
            pass
        try:
            ib.disconnect()
        except (OSError, RuntimeError):
            pass

    def probe_connection(self) -> TWSStatusDict:
        """Attempt a short-lived read-only loopback connection to TWS / IB Gateway and return masked status."""
        now_iso = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        self._last_check_at = now_iso
        if not self.is_installed():
            self._last_connected = False
            self._last_error = "Optional dependency 'ib_async' is not installed."
            return self.get_status()

        def _do_probe() -> TWSStatusDict:
            ib_mod = self._load_ib_module()
            ib = None
            try:
                ib = self._connect_readonly(ib_mod)
                accts = list(ib.managedAccounts() or []) if hasattr(ib, "managedAccounts") else []
                self._last_masked_account = mask_account_id(accts[0]) if accts else ""
                self._last_connected = True
                self._last_error = ""
            except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
                self._last_connected = False
                self._last_error = f"Could not reach IBKR TWS at {self.host}:{self.port}: {exc}"[:220]
            finally:
                self._safe_disconnect(ib)
            return self.get_status()

        return _run_with_thread_event_loop(_do_probe)

    def fetch_option_quotes(
        self,
        symbol: str,
        legs: Sequence[OptionLegRequestDict],
    ) -> tuple[float | None, list[LiveOptionQuoteDict], list[str]]:
        """
        Snapshot live Bid/Ask/Mid/IV/Greeks/OI for a list of option legs from local read-only TWS.
        Returns `(underlying_spot, leg_quotes, warnings)`.
        """
        if not legs:
            raise ValueError("At least one option leg is required.")
        now_iso = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        self._last_check_at = now_iso

        def _do_fetch() -> tuple[float | None, list[LiveOptionQuoteDict], list[str]]:
            ib_mod = self._load_ib_module()
            ib = None
            warnings: list[str] = []
            seen_err_codes: set[int] = set()

            def _on_ib_error(_req_id: Any, error_code: Any, _error_str: Any, _contract: Any = None) -> None:
                try:
                    seen_err_codes.add(int(error_code))
                except (TypeError, ValueError):
                    pass

            try:
                ib = self._connect_readonly(ib_mod)
                err_ev = getattr(ib, "errorEvent", None)
                if err_ev is not None and hasattr(err_ev, "__iadd__"):
                    err_ev += _on_ib_error
                accts = list(ib.managedAccounts() or []) if hasattr(ib, "managedAccounts") else []
                self._last_masked_account = mask_account_id(accts[0]) if accts else ""
                self._last_connected = True
                self._last_error = ""

                is_index = str(symbol).strip().upper() in _INDEX_SPEC_MAP
                und_raw = _build_underlying_contract(ib_mod, symbol)
                und_q_list = list(ib.qualifyContracts(und_raw) or [])
                und_q = und_q_list[0] if (und_q_list and und_q_list[0] is not None) else None

                qual_legs, eff_legs, qual_notes = _qualify_legs_batch(ib, ib_mod, und_q, legs)
                warnings.extend(qual_notes)

                req_slots: list[tuple[int, Any]] = []
                # Skip streaming cash index spot (XSP/SPX/RUT) to avoid needless Error 354;
                # option legs themselves stream free delayed-frozen quotes & Greeks cleanly.
                if not is_index and und_q is not None and int(getattr(und_q, "conId", 0) or 0) > 0:
                    req_slots.append((-1, und_q))
                for idx, ql in enumerate(qual_legs):
                    if ql is not None and int(getattr(ql, "conId", 0) or 0) > 0:
                        req_slots.append((idx, ql))

                tkr_by_slot = _fetch_tickers_streaming(ib, req_slots, seen_err_codes=seen_err_codes)

                und_spot: float | None = None
                u_tkr = tkr_by_slot.get(-1)
                if u_tkr is not None:
                    und_spot = (
                        _clean_positive_float(getattr(u_tkr, "last", None))
                        or _clean_positive_float(getattr(u_tkr, "close", None))
                        or (
                            _clean_positive_float(u_tkr.marketPrice())
                            if hasattr(u_tkr, "marketPrice")
                            else None
                        )
                    )

                psrc = _pricing_source_for_mdt(self.market_data_type)
                out_legs: list[LiveOptionQuoteDict] = []
                for idx, lg in enumerate(eff_legs):
                    tkr = tkr_by_slot.get(idx)
                    if tkr is None:
                        out_legs.append(parse_tws_option_ticker(lg, object(), pricing_source=psrc))
                    else:
                        parsed = parse_tws_option_ticker(lg, tkr, pricing_source=psrc)
                        if und_spot is None:
                            g = _extract_ticker_greeks(tkr)
                            und_spot = _clean_positive_float(getattr(g, "undPrice", None)) if g is not None else None
                        out_legs.append(parsed)
                        warnings.extend(parsed["warnings"])

                warnings = _finalize_quote_warnings(symbol, out_legs, warnings, seen_err_codes)
                return (round(und_spot, 2) if und_spot is not None else None), out_legs, warnings
            except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
                self._last_connected = False
                self._last_error = f"TWS quote fetch failed ({self.host}:{self.port}): {exc}"[:220]
                raise RuntimeError(self._last_error) from exc
            finally:
                if ib is not None:
                    err_ev = getattr(ib, "errorEvent", None)
                    if err_ev is not None and hasattr(err_ev, "__isub__"):
                        try:
                            err_ev -= _on_ib_error
                        except (ValueError, RuntimeError):
                            pass
                self._safe_disconnect(ib)

        return _run_with_thread_event_loop(_do_fetch)
