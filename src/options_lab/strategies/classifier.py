"""
Centralized Strategy & Instrument Classification Rules for Broker Positions and Closed Trades.

Keeps domain classification rules (HAA UCITS ETFs, CME Micro/E-Mini futures, TimeFlies index
symbols, vertical spreads, VIX Curl puts, multi-leg option combos) in `strategies/` rather
than scattering heuristics across broker XML parsers and combo groupers.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from options_lab.core.types import Direction, SleeveName

TIMEFLIES_INDEX_SYMBOLS: frozenset[str] = frozenset({"RUT", "XSP", "SPX", "IWM"})

HAA_UCITS_HINTS: frozenset[str] = frozenset(
    {
        "SPXS", "SPYL", "XNAS", "SXRV", "ZPRR", "EXUS", "IS3N", "EIMI",
        "IUSP", "TRET", "CMOD", "SGLD", "EGLN", "SXRM", "CBU7", "DTLA",
        "IB01", "XEON", "CSH2", "ITPS",
    }
)

EU_UCITS_EXCHANGES: frozenset[str] = frozenset({"IBIS", "IBIS2", "AEB", "LSE", "LSEETF", "BVME"})

MICRO_FUT_PREFIXES: tuple[str, ...] = (
    "MES", "MNQ", "M2K", "MYM", "MGC", "SIL", "MHG", "MCL", "MNG", "M6E", "M6B", "XC", "XW", "XK", "MBT",
)
EMINI_FUT_PREFIXES: tuple[str, ...] = (
    "ES", "NQ", "RTY", "YM", "GC", "SI", "HG", "CL", "NG", "6E", "6B", "ZN", "ZB", "ZC", "ZW", "ZS", "BTC",
)


@dataclass(frozen=True)
class OptionLegSpec:
    """Minimal option leg shape needed for strategy/instrument classification."""

    signed_qty: float
    qty: int
    put_call: str
    strike: float | None
    multiplier: float


def canonical_underlying_symbol(symbol: str) -> str:
    """Normalize Yahoo vs. IBKR index symbols (`^RUT` == `RUT`, `^GSPC` == `SPX`)."""
    s = str(symbol or "").strip().upper()
    if s.startswith("^"):
        s = s[1:]
    if s == "GSPC":
        return "SPX"
    return s


def classify_single_asset(
    symbol: str,
    asset_class: str,
    currency: str,
    exchange: str = "",
) -> tuple[SleeveName, str]:
    """Classify a single non-combo broker position/trade into `(sleeve, instrument)`."""
    sym = symbol.upper().split()[0] if symbol else ""
    ac = asset_class.upper()
    exch = exchange.upper()
    if ac in ("OPT", "FOP"):
        if sym in ("XSP", "SPX", "RUT"):
            return "timeflies", "option_spread"
        return "jdb", "option_spread"
    if ac == "FUT":
        if any(sym.startswith(p) for p in MICRO_FUT_PREFIXES):
            return "jdb", "cme_micro_future"
        if any(sym.startswith(p) for p in EMINI_FUT_PREFIXES):
            return "jdb", "cme_emini_future"
        return "jdb", "cme_micro_future"
    if sym in HAA_UCITS_HINTS or (currency.upper() in ("EUR", "GBP") and exch in EU_UCITS_EXCHANGES):
        return "haa", "etf_ucits"
    return "jdb", "linear_shares"


def classify_same_expiry_option_combo(
    symbol: str,
    expiry: str,
    legs: Sequence[OptionLegSpec],
) -> tuple[Direction, str, SleeveName, str, float | None]:
    """Classify a same-expiry multi-leg option position into `(direction, instrument, sleeve, label, width_usd)`."""
    sym = canonical_underlying_symbol(symbol)
    puts = [lg for lg in legs if lg.put_call == "P"]
    calls = [lg for lg in legs if lg.put_call == "C"]
    qty = min(lg.qty for lg in legs)
    mult = legs[0].multiplier

    if len(legs) == 2 and (len(puts) == 2 or len(calls) == 2):
        pc = "P" if len(puts) == 2 else "C"
        long_legs = [lg for lg in legs if lg.signed_qty > 0]
        short_legs = [lg for lg in legs if lg.signed_qty < 0]
        k_long = long_legs[0].strike if long_legs and long_legs[0].strike else 0.0
        k_short = short_legs[0].strike if short_legs and short_legs[0].strike else 0.0
        width_usd = round(abs(k_long - k_short) * mult * qty, 2) if (k_long > 0 and k_short > 0) else None
        if pc == "P":
            is_bear_put = k_long >= k_short
            direction: Direction = "short" if is_bear_put else "long"
            lbl = (
                f"Bear Put Spread {k_long:g}P/{k_short:g}P"
                if is_bear_put
                else f"Bull Put Spread {k_short:g}P/{k_long:g}P"
            )
        else:
            is_bull_call = k_long <= k_short
            direction = "long" if is_bull_call else "short"
            lbl = (
                f"Bull Call Spread {k_long:g}C/{k_short:g}C"
                if is_bull_call
                else f"Bear Call Spread {k_short:g}C/{k_long:g}C"
            )
        sleeve: SleeveName = "vix_curl" if (sym in ("XSP", "SPX") and pc == "P" and direction == "long") else "jdb"
        return direction, "option_spread", sleeve, lbl, width_usd

    if len(legs) == 4 and len(puts) == 2 and len(calls) == 2:
        sleeve = "jade_lizard" if sym in ("XSP", "SPX") else "jdb"
        return "neutral", "option_4leg", sleeve, f"4-Leg Combo ({expiry})", None

    inst = "option_5leg" if len(legs) >= 5 else "option_combo"
    sleeve = "timeflies" if sym in TIMEFLIES_INDEX_SYMBOLS else "jdb"
    return "neutral", inst, sleeve, f"{len(legs)}-Leg Option Combo ({expiry})", None


def classify_closed_option_combo(
    symbol: str,
    n_legs: int,
    fallback_sleeve: SleeveName,
) -> tuple[str, SleeveName, str]:
    """Classify a same-day multi-leg closed option combo into `(instrument, sleeve, label)`.

    Never guesses `jade_lizard` / `option_4leg` from a 4-leg closing batch alone (which
    commonly occurs on partial TimeFlies or multi-leg index closes).
    """
    sym = canonical_underlying_symbol(symbol)
    if n_legs >= 5:
        sleeve: SleeveName = "timeflies" if sym in TIMEFLIES_INDEX_SYMBOLS else fallback_sleeve
        return "option_5leg", sleeve, f"{symbol} TimeFlies 5-Leg Close ({n_legs} legs)"
    if n_legs >= 3:
        sleeve = "timeflies" if sym in TIMEFLIES_INDEX_SYMBOLS else fallback_sleeve
        return "option_combo", sleeve, f"{symbol} {n_legs}-Leg Option Combo Close ({n_legs} legs)"
    return "option_spread", fallback_sleeve, f"{symbol} Option Spread Close ({n_legs} legs)"
