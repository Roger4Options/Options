"""
Global Multi-Strategy Opportunity Discovery Engine.

Expands Options Lab beyond a static 50-ticker list into a general global opportunity finder:
  1. Multi-Universe Packs (`jdb_50`, `eu_uk_leaders`, `us_growth_leaders`, `global_all`)
  2. Live Yahoo Finance Search ("Rolls Royce" -> RR.L / RYCEY) & Predefined Global Screeners
  3. Three-Lens Multi-Strategy Evaluation on ANY ticker in the world:
       - Secular Breakout / Turnaround & Pullback Detector ("Rolls-Royce" multi-year compounders)
       - JDB Higher-Timeframe (Weekly & Monthly C1-C4 / C2 50%-61.8% Golden Pocket)
       - Connors RSI(2) + IBS Daily Mean-Reversion (bull-market dip overlay)
  4. Exchange/Currency Intelligence (handles LSE GBp pence -> GBP, XETRA/Euronext EUR, CHF, etc.)
  5. Persistent User Custom Watchlist (`data/custom_tickers.json`, auto-merged into Slow Clock syncs)
"""

from __future__ import annotations

import concurrent.futures
import dataclasses
import datetime as dt
import json
import logging
import re
import urllib.error
import urllib.parse
from pathlib import Path
from typing import Any

from options_lab.core.data import Bar, load_or_fetch_yahoo_bars, resample_bars
from options_lab.core.http import safe_http_get_json
from options_lab.core.indicators import compute_atr, compute_ibs, compute_sma
from options_lab.core.instruments import (
    CME_FUTURES_SPECS,
    format_market_price,
    is_direct_future_symbol,
    round_market_price,
)
from options_lab.core.storage import atomic_write_json, file_lock
from options_lab.core.types import (
    CustomTickerDict,
    DiscoveryItemDict,
    DiscoveryReportDict,
    ExchangeInfoDict,
    SecularSignalDict,
    UniversePackDict,
    YahooSearchResultDict,
)
from options_lab.strategies.jdb.advisor import AdvisorConfig, run_advisor
from options_lab.strategies.jdb.backtest import compute_ema, compute_rsi
from options_lab.strategies.jdb.portfolio import load_watchlist_metadata

logger = logging.getLogger(__name__)

_SAFE_SYMBOL_RE = re.compile(r"^[A-Za-z0-9._^=-]{1,18}$")

UNIVERSE_PACKS: dict[str, tuple[str, str]] = {
    "global_all": ("config/watchlists/global_all.json", "Global All (~210 US, EU/UK Leaders & CME Futures)"),
    "cme_futures": ("config/watchlists/cme_futures.json", "CME Micro & Mini Futures (17: ES, NQ, GC, SI, CL, NG, 6E, ZN, ZC, BTC)"),
    "eu_uk_leaders": ("config/watchlists/eu_uk_leaders.json", "EU & UK Leaders (~60: RR.L, RHM.DE, ENR.DE, ASML.AS)"),
    "us_growth_leaders": ("config/watchlists/us_growth_leaders.json", "US Growth & Breakout Leaders (~85: GEV, VST, VRT, APP)"),
    "jdb_50": ("config/watchlists/jdb_50.json", "Core JDB 50 Watchlist"),
}

DEFAULT_YAHOO_SCREENERS: tuple[str, ...] = (
    "growth_technology_stocks",
    "undervalued_growth_stocks",
    "day_gainers",
    "most_actives",
)

_EXCHANGE_MAP: dict[str, ExchangeInfoDict] = {
    ".L": {"exchange": "LSE (London)", "quote_ccy": "GBp", "display_ccy": "GBP", "price_divisor": 100.0, "is_us": False, "linear_shares_preferred": True},
    ".DE": {"exchange": "XETRA (Germany)", "quote_ccy": "EUR", "display_ccy": "EUR", "price_divisor": 1.0, "is_us": False, "linear_shares_preferred": True},
    ".PA": {"exchange": "Euronext Paris", "quote_ccy": "EUR", "display_ccy": "EUR", "price_divisor": 1.0, "is_us": False, "linear_shares_preferred": True},
    ".AS": {"exchange": "Euronext Amsterdam", "quote_ccy": "EUR", "display_ccy": "EUR", "price_divisor": 1.0, "is_us": False, "linear_shares_preferred": True},
    ".MI": {"exchange": "Borsa Italiana", "quote_ccy": "EUR", "display_ccy": "EUR", "price_divisor": 1.0, "is_us": False, "linear_shares_preferred": True},
    ".MC": {"exchange": "BME Madrid", "quote_ccy": "EUR", "display_ccy": "EUR", "price_divisor": 1.0, "is_us": False, "linear_shares_preferred": True},
    ".SW": {"exchange": "SIX Swiss", "quote_ccy": "CHF", "display_ccy": "CHF", "price_divisor": 1.0, "is_us": False, "linear_shares_preferred": True},
    ".CO": {"exchange": "Nasdaq Copenhagen", "quote_ccy": "DKK", "display_ccy": "DKK", "price_divisor": 1.0, "is_us": False, "linear_shares_preferred": True},
    ".ST": {"exchange": "Nasdaq Stockholm", "quote_ccy": "SEK", "display_ccy": "SEK", "price_divisor": 1.0, "is_us": False, "linear_shares_preferred": True},
    ".OL": {"exchange": "Oslo Bors", "quote_ccy": "NOK", "display_ccy": "NOK", "price_divisor": 1.0, "is_us": False, "linear_shares_preferred": True},
    ".TO": {"exchange": "TSX (Toronto)", "quote_ccy": "CAD", "display_ccy": "CAD", "price_divisor": 1.0, "is_us": False, "linear_shares_preferred": True},
    ".HK": {"exchange": "HKEX", "quote_ccy": "HKD", "display_ccy": "HKD", "price_divisor": 1.0, "is_us": False, "linear_shares_preferred": True},
    ".T": {"exchange": "TSE (Tokyo)", "quote_ccy": "JPY", "display_ccy": "JPY", "price_divisor": 1.0, "is_us": False, "linear_shares_preferred": True},
}

# Conservative reference FX rates (USD per 1 unit of display currency; dated 2026-12)
FX_USD_PER_UNIT: dict[str, float] = {
    "USD": 1.00,
    "GBP": 1.27,
    "EUR": 1.08,
    "CHF": 1.13,
    "DKK": 0.145,
    "SEK": 0.095,
    "NOK": 0.092,
    "JPY": 0.0066,
    "CAD": 0.72,
    "HKD": 0.128,
}


# Cross-listed ADR -> Primary Exchange mapping so global scans don't double-count single issuers
ADR_CANONICAL_MAP: dict[str, str] = {
    "RYCEY": "RR.L",
    "ASML": "ASML.AS",
    "NVO": "NOVO-B.CO",
}


def deduplicate_cross_listed_symbols(
    symbols: list[str],
    cat_map: dict[str, str],
) -> tuple[list[str], dict[str, str]]:
    """Drop US ADR duplicates when the primary exchange listing is already present in the universe."""
    present = {s.upper() for s in symbols}
    deduped: list[str] = []
    out_cats: dict[str, str] = {}
    for s in symbols:
        su = s.upper()
        primary = ADR_CANONICAL_MAP.get(su)
        if primary and primary in present:
            continue
        if su not in out_cats:
            deduped.append(su)
            out_cats[su] = cat_map.get(s, cat_map.get(su, "Global"))
    return deduped, out_cats


def currency_to_usd_rate(display_ccy: str) -> float:
    """Return approximate USD value per 1 unit of `display_ccy` (e.g. GBP -> ~1.27 USD)."""
    return float(FX_USD_PER_UNIT.get(str(display_ccy or "USD").upper(), 1.0))


def validate_symbol(symbol: str) -> str:
    s = str(symbol or "").strip().upper()
    if not _SAFE_SYMBOL_RE.match(s) or s in (".", "..") or s.startswith(".") or ".." in s:
        raise ValueError(f"Invalid ticker symbol: '{symbol}'")
    return s


def infer_exchange_and_currency(symbol: str) -> ExchangeInfoDict:
    """Infer exchange, quote currency (including LSE GBp pence -> GBP), and preferred EU execution vehicle."""
    s = symbol.strip().upper()
    if is_direct_future_symbol(s):
        return {
            "exchange": "CME Futures",
            "quote_ccy": "USD",
            "display_ccy": "USD",
            "price_divisor": 1.0,
            "is_us": True,
            "linear_shares_preferred": False,
        }
    for suffix, info in _EXCHANGE_MAP.items():
        if s.endswith(suffix):
            return info.copy()
    return {
        "exchange": "US (NYSE/NASDAQ)",
        "quote_ccy": "USD",
        "display_ccy": "USD",
        "price_divisor": 1.0,
        "is_us": True,
        "linear_shares_preferred": False,
    }


def list_universe_packs(root_dir: Path) -> list[UniversePackDict]:
    out: list[UniversePackDict] = []
    for key, (rel_path, label) in UNIVERSE_PACKS.items():
        if key == "global_all":
            # Dynamically composed from the 3 canonical packs (single source of truth; no duplicate static JSON)
            union_syms: set[str] = set()
            any_exists = False
            for sub_id in ("jdb_50", "eu_uk_leaders", "us_growth_leaders", "cme_futures"):
                sp = root_dir / UNIVERSE_PACKS[sub_id][0]
                if sp.exists():
                    any_exists = True
                    try:
                        syms, _ = load_watchlist_metadata(sp)
                        union_syms.update(s.upper() for s in syms)
                    except (OSError, ValueError, KeyError) as exc:
                        logger.debug("Skipping unreadable watchlist %s: %s", sp, exc)
            out.append({"id": key, "label": label, "path": "dynamic(jdb_50+eu_uk+us_growth)", "count": len(union_syms), "exists": any_exists})
            continue
        p = root_dir / rel_path
        cnt = 0
        if p.exists():
            try:
                syms, _ = load_watchlist_metadata(p)
                cnt = len(syms)
            except (OSError, ValueError, KeyError):
                cnt = 0
        out.append({"id": key, "label": label, "path": rel_path, "count": cnt, "exists": p.exists()})
    return out


# ---------------------------------------------------------------------------
# User Custom Watchlist Persistence (data/custom_tickers.json)
# ---------------------------------------------------------------------------


def load_custom_tickers(path: Path) -> list[CustomTickerDict]:
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        items = raw.get("tickers", raw) if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            return []
        out: list[CustomTickerDict] = []
        for row in items:
            if isinstance(row, dict) and row.get("symbol"):
                out.append(
                    {
                        "symbol": str(row["symbol"]).strip().upper(),
                        "category": str(row.get("category", "Custom_Discovery")).strip() or "Custom_Discovery",
                        "notes": str(row.get("notes", ""))[:200],
                        "added_at": str(row.get("added_at", "")),
                    }
                )
        return out
    except (OSError, json.JSONDecodeError):
        return []


def _save_custom_tickers(path: Path, tickers: list[CustomTickerDict]) -> None:
    payload = {
        "updated_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "tickers": tickers,
    }
    atomic_write_json(path, payload, prefix=".custom_wl_")


def add_custom_ticker(path: Path, symbol: str, category: str = "Custom_Discovery", notes: str = "") -> list[CustomTickerDict]:
    sym = validate_symbol(symbol)
    with file_lock(path):
        items = load_custom_tickers(path)
        items = [x for x in items if x["symbol"] != sym]
        items.append(
            {
                "symbol": sym,
                "category": str(category or "Custom_Discovery").strip()[:48],
                "notes": str(notes or "").strip()[:200],
                "added_at": dt.date.today().isoformat(),
            }
        )
        _save_custom_tickers(path, items)
        return items


def remove_custom_ticker(path: Path, symbol: str) -> list[CustomTickerDict]:
    sym = validate_symbol(symbol)
    with file_lock(path):
        items = [x for x in load_custom_tickers(path) if x["symbol"] != sym]
        _save_custom_tickers(path, items)
        return items


# ---------------------------------------------------------------------------
# Live Yahoo Finance Search & Global Predefined Screeners (Zero-Dependency)
# ---------------------------------------------------------------------------


def search_yahoo_tickers(query: str, max_results: int = 10, timeout: float = 8.0) -> list[YahooSearchResultDict]:
    """Resolve company names or tickers globally (e.g. 'Rolls Royce' -> RR.L, RYCEY) via Yahoo Finance Search API."""
    q = re.sub(r"[\x00-\x1f\x7f]+", " ", str(query or "")).strip()[:64]
    if not q:
        return []
    url = (
        "https://query1.finance.yahoo.com/v1/finance/search"
        f"?q={urllib.parse.quote(q)}&quotesCount={max(1, min(20, max_results))}&newsCount=0&enableFuzzyQuery=true"
    )
    try:
        payload = safe_http_get_json(url, timeout=timeout, retries=1)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError):
        return []

    out: list[YahooSearchResultDict] = []
    for item in payload.get("quotes", []):
        sym = str(item.get("symbol", "")).strip().upper()
        qtype = str(item.get("quoteType", "")).upper()
        if not sym or not _SAFE_SYMBOL_RE.match(sym) or qtype not in ("EQUITY", "ETF", "INDEX", "FUTURE"):
            continue
        meta = infer_exchange_and_currency(sym)
        out.append(
            {
                "symbol": sym,
                "name": str(item.get("shortname") or item.get("longname") or sym),
                "quote_type": qtype,
                "exchange": str(item.get("exchDisp") or meta["exchange"]),
                "currency": meta["display_ccy"],
                "sector": str(item.get("sectorDisp") or item.get("sector") or ""),
            }
        )
    return out[:max_results]


def fetch_yahoo_screener_symbols(
    screener_ids: tuple[str, ...] = DEFAULT_YAHOO_SCREENERS,
    count_per_screener: int = 20,
    min_price: float = 5.0,
    min_market_cap_usd: float = 1_000_000_000.0,
    timeout: float = 8.0,
) -> list[dict[str, str]]:
    """Fetch live liquid momentum/growth equity candidates from Yahoo's public predefined screeners."""
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for scr_id in screener_ids:
        url = (
            "https://query1.finance.yahoo.com/v1/finance/screener/predefined/saved"
            f"?formatted=false&scrIds={urllib.parse.quote(scr_id)}&count={max(5, min(50, count_per_screener))}"
        )
        try:
            payload = safe_http_get_json(url, timeout=timeout, retries=1)
            quotes = payload.get("finance", {}).get("result", [{}])[0].get("quotes", [])
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, IndexError, KeyError, ValueError):
            continue
        for q in quotes:
            sym = str(q.get("symbol", "")).strip().upper()
            if not sym or sym in seen or not _SAFE_SYMBOL_RE.match(sym):
                continue
            px = float(q.get("regularMarketPrice") or 0.0)
            mcap = float(q.get("marketCap") or 0.0)
            vol = float(q.get("averageDailyVolume3Month") or q.get("regularMarketVolume") or 0.0)
            # Quality filter: reject penny stocks and illiquid microcaps
            if px < min_price or (mcap > 0 and mcap < min_market_cap_usd) or vol < 250_000:
                continue
            seen.add(sym)
            out.append(
                {
                    "symbol": sym,
                    "category": f"Screener_{scr_id}",
                    "notes": f"{q.get('shortName', sym)} (Live Yahoo {scr_id})",
                }
            )
    return out


# ---------------------------------------------------------------------------
# Secular Compounder / Turnaround ("Rolls-Royce") Detector + Unified Analyzer
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class _SecularMetrics:
    close: float
    last_low: float
    e20: float | None
    e50: float | None
    s200: float | None
    w_atr: float
    high_52w: float
    low_52w: float
    dist_52w_pct: float
    ret_1y_pct: float
    ret_6m_pct: float
    ext_ma200: float | None
    rising_20: bool
    rising_50: bool
    bull_stack: bool
    was_below_200: bool


def _compute_secular_metrics(weekly_bars: list[Bar]) -> _SecularMetrics:
    n = len(weekly_bars)
    closes = [b.close for b in weekly_bars]
    ema20 = compute_ema(closes, 20)
    ema50 = compute_ema(closes, 50)
    sma200 = compute_sma(closes, 200)
    atr14 = compute_atr(weekly_bars, 14)

    last = weekly_bars[-1]
    c = last.close
    e20, e50, s200 = ema20[-1], ema50[-1], sma200[-1]
    e20_prev = ema20[-5] if n >= 25 else None
    e50_prev = ema50[-5] if n >= 55 else None
    w_atr = atr14[-1] or (c * 0.04)

    win_52 = weekly_bars[max(0, n - 52) :]
    high_52w = max(b.high for b in win_52)
    low_52w = min(b.low for b in win_52)
    dist_52w_pct = round(((c / high_52w) - 1.0) * 100.0, 1) if high_52w > 0 else 0.0
    base_1y = closes[max(0, n - 53)] if n >= 53 else closes[0]
    ret_1y_pct = round(((c / base_1y) - 1.0) * 100.0, 1)
    ret_6m_pct = round(((c / closes[max(0, n - 27)]) - 1.0) * 100.0, 1) if n >= 27 else ret_1y_pct
    ext_ma200 = round(c / s200, 2) if (s200 is not None and s200 > 0) else None

    rising_20 = e20 is not None and e20_prev is not None and e20 > e20_prev
    rising_50 = e50 is not None and e50_prev is not None and e50 > e50_prev
    above_200 = s200 is None or c > s200
    bull_stack = above_200 and e20 is not None and e50 is not None and c > e50 and e20 >= e50

    was_below_200 = False
    if s200 is not None and n >= 205:
        was_below_200 = any(
            sma200[k] is not None and closes[k] < float(sma200[k] or 0.0)
            for k in range(max(200, n - 27), n - 1)
        )

    return _SecularMetrics(
        close=c,
        last_low=last.low,
        e20=e20,
        e50=e50,
        s200=s200,
        w_atr=w_atr,
        high_52w=high_52w,
        low_52w=low_52w,
        dist_52w_pct=dist_52w_pct,
        ret_1y_pct=ret_1y_pct,
        ret_6m_pct=ret_6m_pct,
        ext_ma200=ext_ma200,
        rising_20=rising_20,
        rising_50=rising_50,
        bull_stack=bull_stack,
        was_below_200=was_below_200,
    )


def _match_secular_breakout(m: _SecularMetrics) -> tuple[str, int, float, float, str] | None:
    if not (m.bull_stack and m.e20 is not None and m.e50 is not None and m.rising_20 and m.rising_50):
        return None
    if m.dist_52w_pct < -3.5 or (m.ret_1y_pct < 25.0 and m.ret_6m_pct < 20.0):
        return None
    stop_px = round(min(m.close * 0.94, max(m.e20 * 0.97, m.e50 * 0.98)), 2)
    target_px = round(m.close + 3.0 * max(m.close - stop_px, m.close * 0.05), 2)
    bonus = 6 if (m.ext_ma200 is not None and m.ext_ma200 < 1.8) else 0
    score = min(96, int(74 + min(15, max(0, m.ret_1y_pct / 5.0)) + bonus))
    summary = (
        f"Secular 52w Breakout ({m.dist_52w_pct:+.1f}% from 52wH, 1Y {m.ret_1y_pct:+.1f}%) "
        f"above rising W-EMA20 ({m.e20:.2f}) > W-EMA50 ({m.e50:.2f})"
    )
    return "SECULAR_BREAKOUT_LONG", score, stop_px, target_px, summary


def _match_secular_pullback(m: _SecularMetrics) -> tuple[str, int, float, float, str] | None:
    if not (m.bull_stack and m.e50 is not None and m.rising_50 and m.ret_1y_pct >= 30.0):
        return None
    if not (-18.0 <= m.dist_52w_pct <= -3.5):
        return None
    near_20 = m.e20 is not None and abs(m.last_low - m.e20) / m.e20 <= 0.035 and m.close >= m.e20 * 0.97
    near_50 = abs(m.last_low - m.e50) / m.e50 <= 0.04 and m.close >= m.e50 * 0.97
    if not (near_20 or near_50):
        return None
    anchor_ma = m.e20 if (near_20 and m.e20 is not None) else m.e50
    anchor_lbl = "W-EMA20" if (near_20 and m.e20 is not None) else "W-EMA50"
    stop_px = round((m.e50 * 0.96) if near_20 else (m.e50 * 0.94), 2)
    target_px = round(max(m.high_52w, m.close + 3.0 * max(m.close - stop_px, m.close * 0.04)), 2)
    score = min(94, int(72 + min(16, m.ret_1y_pct / 5.0)))
    summary = (
        f"Secular Leader Pullback to {anchor_lbl} ({anchor_ma:.2f}) | "
        f"1Y {m.ret_1y_pct:+.1f}%, {m.dist_52w_pct:+.1f}% off 52wH"
    )
    return "SECULAR_PULLBACK_LONG", score, stop_px, target_px, summary


def _match_turnaround_reclaim(m: _SecularMetrics) -> tuple[str, int, float, float, str] | None:
    if not (m.s200 is not None and m.was_below_200 and m.close > m.s200 and m.e20 is not None and m.close > m.e20):
        return None
    if m.close > m.s200 * 1.18:
        return None
    stop_px = round(m.s200 * 0.95, 2)
    target_px = round(m.close + 3.5 * max(m.close - stop_px, m.close * 0.05), 2)
    summary = f"Stage-2 Turnaround: Reclaimed W-SMA200 ({m.s200:.2f}) with rising W-EMA20 ({m.e20:.2f})"
    return "TURNAROUND_RECLAIM_LONG", 78, stop_px, target_px, summary


def _match_parabolic_watch(m: _SecularMetrics) -> tuple[str, int, float, float, str] | None:
    if m.ext_ma200 is None or m.ext_ma200 < 1.75:
        return None
    raw_stop = max((m.e50 * 0.97 if (m.e50 is not None and m.e50 < m.close) else m.close * 0.88), m.close - 2.5 * m.w_atr)
    stop_px = round(min(m.close * 0.95, raw_stop), 2)
    target_px = round(m.close + 3.0 * max(m.close - stop_px, m.close * 0.04), 2)
    summary = f"Parabolic Extension ({m.ext_ma200:.2f}x W-SMA200, 1Y {m.ret_1y_pct:+.1f}%) — trail stops / watch for JDB C2 breakdown"
    return "PARABOLIC_EXTENDED_WATCH", 52, stop_px, target_px, summary


_SECULAR_RULES = (
    _match_secular_breakout,
    _match_secular_pullback,
    _match_turnaround_reclaim,
    _match_parabolic_watch,
)


def detect_secular_opportunity(weekly_bars: list[Bar]) -> SecularSignalDict:
    """
    Detect multi-year secular compounders & turnarounds (e.g. Rolls-Royce RR.L, Rheinmetall RHM.DE, GE Vernova):
      - SECULAR_BREAKOUT_LONG    : Fresh 52w/multi-year breakout above rising W-EMA20 > W-EMA50 > W-SMA200
      - SECULAR_PULLBACK_LONG    : Strong secular winner (+30% YoY) pulling back to rising W-EMA20 / W-EMA50 support
      - TURNAROUND_RECLAIM_LONG  : Early Stage-2 turnaround reclaiming W-SMA200 after trading below it
      - PARABOLIC_EXTENDED_WATCH : Extreme extension (>= 1.75x W-SMA200) -> watch for future JDB C2 short setup
    """
    if len(weekly_bars) < 30:
        return {"status": "INSUFFICIENT_DATA", "score": 0, "summary": "Fewer than 30 weekly bars"}

    m = _compute_secular_metrics(weekly_bars)
    raw_stop = max((m.e50 * 0.97 if (m.e50 is not None and m.e50 < m.close) else m.close * 0.88), m.close - 2.5 * m.w_atr)
    status = "NEUTRAL"
    score = 0
    stop_px = round(min(m.close * 0.95, raw_stop), 2)
    target_px = round(m.close + 3.0 * max(m.close - stop_px, m.close * 0.04), 2)
    summary = "No secular breakout/pullback trigger"

    for rule in _SECULAR_RULES:
        hit = rule(m)
        if hit is not None:
            status, score, stop_px, target_px, summary = hit
            break

    return {
        "status": status,
        "score": score,
        "ret_1y_pct": m.ret_1y_pct,
        "ret_6m_pct": m.ret_6m_pct,
        "high_52w": round(m.high_52w, 2),
        "low_52w": round(m.low_52w, 2),
        "dist_52w_pct": m.dist_52w_pct,
        "w_ema20": round(m.e20, 2) if m.e20 is not None else None,
        "w_ema50": round(m.e50, 2) if m.e50 is not None else None,
        "w_sma200": round(m.s200, 2) if m.s200 is not None else None,
        "ext_ma200": m.ext_ma200,
        "stop_price": stop_px,
        "target_price": target_px,
        "summary": summary,
    }


def _eval_jdb_discovery_lens(
    sym: str,
    weekly: list[Bar],
    monthly: list[Bar],
    category: str,
    account_size: float,
    risk_pct: float,
) -> tuple[dict[str, Any] | None, str]:
    """Run Lens 2 (JDB Weekly & Monthly advisor) and return (top_pick, tier_tag)."""
    if len(weekly) < 30:
        return None, ""
    jdb_acfg = AdvisorConfig(account_size=account_size, risk_per_trade=risk_pct)
    try:
        jdb_rep = run_advisor(
            {sym: weekly},
            {sym: monthly} if len(monthly) >= 30 else {},
            {sym: category},
            jdb_acfg,
            include_backtest=False,
        )
        for key, prefix in (
            ("tier1_actionable_picks", "JDB_TIER1"),
            ("tier2_armed_limit_picks", "JDB_TIER2_C2"),
            ("possible_setups_now", "JDB_POSSIBLE"),
        ):
            picks = jdb_rep.get(key)
            if picks:
                pick = picks[0]
                return pick, f"{prefix}_{pick.get('timeframe', 'W')}"
    except (ValueError, KeyError, TypeError, ZeroDivisionError):
        return None, ""
    return None, ""


@dataclasses.dataclass(frozen=True)
class _DiscoverySynthesisCtx:
    secular: SecularSignalDict
    jdb_hit: dict[str, Any] | None
    jdb_tier: str
    mr_hit: bool
    mr_appr: bool
    last_d: Bar
    r2: float
    ibs_val: float
    sma5_last: float | None
    atr14_last: float | None


def _synthesize_discovery_opportunity(
    ctx: _DiscoverySynthesisCtx,
) -> tuple[str, str, int, list[str], float, float, float, str]:
    """Combine all 3 lenses into (primary_type, direction, score, badges, entry, stop, target, summary)."""
    secular = ctx.secular
    jdb_hit = ctx.jdb_hit
    jdb_tier = ctx.jdb_tier
    mr_hit = ctx.mr_hit
    mr_appr = ctx.mr_appr
    last_d = ctx.last_d
    r2 = ctx.r2
    ibs_val = ctx.ibs_val
    sma5_last = ctx.sma5_last
    atr14_last = ctx.atr14_last
    close_raw = last_d.close
    badges: list[str] = []
    if secular["status"] in ("SECULAR_BREAKOUT_LONG", "SECULAR_PULLBACK_LONG", "TURNAROUND_RECLAIM_LONG"):
        badges.append(secular["status"])
    elif secular["status"] == "PARABOLIC_EXTENDED_WATCH":
        badges.append("PARABOLIC_WATCH")
    if jdb_tier:
        badges.append(jdb_tier)
    if mr_hit:
        badges.append("RSI2_IBS_ENTRY")
    elif mr_appr:
        badges.append("RSI2_IBS_WATCH")

    primary_type = "MONITOR"
    direction = "long"
    score = int(secular["score"])
    entry_px = round(close_raw, 2)
    stop_px = float(secular["stop_price"])
    target_px = float(secular["target_price"])
    summary = str(secular["summary"])

    if jdb_hit and jdb_tier.startswith(("JDB_TIER1", "JDB_TIER2")):
        primary_type = jdb_tier
        direction = str(jdb_hit.get("direction") or ("short" if "TIER2" in jdb_tier else "long"))
        score = max(score, 90 if "TIER1" in jdb_tier else 84)
        entry_px = float(jdb_hit.get("limit_entry_50") or jdb_hit.get("signal_entry") or jdb_hit.get("entry") or close_raw)
        stop_px = float(jdb_hit.get("stop_70") or jdb_hit.get("signal_stop") or jdb_hit.get("stop") or stop_px)
        target_px = float(jdb_hit.get("target_ma200") or jdb_hit.get("signal_target") or jdb_hit.get("target") or target_px)
        setup_lbl = jdb_hit.get("setup_type") or jdb_hit.get("component") or ("C2_FIB50_SHORT" if "TIER2" in jdb_tier else "JDB")
        summary = f"{jdb_tier}: {setup_lbl} ({direction.upper()})"
    elif secular["status"] in ("SECULAR_BREAKOUT_LONG", "SECULAR_PULLBACK_LONG", "TURNAROUND_RECLAIM_LONG"):
        primary_type = secular["status"]
    elif mr_hit:
        primary_type = "RSI2_IBS_ENTRY"
        score = max(score, 85)
        atr_v = atr14_last or (close_raw * 0.015)
        stop_px = round(close_raw - 3.0 * atr_v, 2)
        target_px = round(max(last_d.high, sma5_last or close_raw), 2)
        summary = f"Daily Connors RSI(2)={r2} + IBS={ibs_val:.2f} oversold dip above SMA200"
    elif jdb_hit:
        primary_type = jdb_tier
        direction = str(jdb_hit.get("direction", "long"))
        score = max(score, 62)
        entry_px = float(jdb_hit.get("trigger_level") or close_raw)
        stop_px = float(jdb_hit.get("stop") or stop_px)
        target_px = float(jdb_hit.get("target") or target_px)
        summary = f"{jdb_tier}: {jdb_hit.get('status')} — {jdb_hit.get('what_to_wait_for', '')}"

    return primary_type, direction, score, badges, entry_px, stop_px, target_px, summary


@dataclasses.dataclass(frozen=True)
class _DiscoveryExecutionCtx:
    sym: str
    exch: ExchangeInfoDict
    secular: SecularSignalDict
    primary_type: str
    direction: str
    close_raw: float
    close_display: float
    entry_px: float
    stop_px: float
    target_px: float
    risk_1r_usd: float


def _format_discovery_execution(ctx: _DiscoveryExecutionCtx) -> tuple[str, int, str]:
    """Compute (vehicle, shares_1r, execution_ticket) with FX-adjusted local 1R sizing."""
    sym = ctx.sym
    exch = ctx.exch
    secular = ctx.secular
    primary_type = ctx.primary_type
    direction = ctx.direction
    close_raw = ctx.close_raw
    close_display = ctx.close_display
    entry_px = ctx.entry_px
    stop_px = ctx.stop_px
    target_px = ctx.target_px
    risk_1r_usd = ctx.risk_1r_usd
    div = float(exch["price_divisor"])
    fx_usd_per_local = currency_to_usd_rate(exch["display_ccy"])
    risk_1r_local = round(risk_1r_usd / fx_usd_per_local, 2) if fx_usd_per_local > 0 else risk_1r_usd
    risk_per_share_disp = abs(entry_px - stop_px) / div
    shares_1r = int(risk_1r_local // risk_per_share_disp) if risk_per_share_disp > 1e-4 else 0
    notional_1r = round(shares_1r * (entry_px / div), 0)

    if primary_type == "MONITOR":
        vehicle = f"EU/UK Linear Shares ({exch['display_ccy']})" if exch["linear_shares_preferred"] else "US Shares / Spread"
        ticket = (
            f"MONITOR ONLY ({exch['display_ccy']}) — wait for breakout, W-EMA20 pullback, or JDB trigger"
            if secular["status"] != "PARABOLIC_EXTENDED_WATCH"
            else f"PARABOLIC_EXTENDED_WATCH ({secular['ext_ma200']}x W-SMA200) — trail stop ~{stop_px / div:.2f} {exch['display_ccy']} / watch for JDB C2 breakdown"
        )
        return vehicle, shares_1r, ticket
    if sym in CME_FUTURES_SPECS:
        spec = CME_FUTURES_SPECS[sym]
        micro = spec["micro"]
        e_s, sl_s, t_s = format_market_price(entry_px), format_market_price(stop_px), format_market_price(target_px)
        if is_direct_future_symbol(sym):
            risk_per_1 = abs(entry_px - stop_px) * float(spec["micro_pt_val"])
            cts = int(risk_1r_usd // risk_per_1) if risk_per_1 > 1e-6 else 0
            return (
                f"CME Future ({micro})",
                cts,
                f"{direction.upper()} {max(0, cts)}x {micro} ({spec['name']}) | Entry {e_s} | SL {sl_s} | Tgt {t_s}",
            )
        return (
            f"CME Micro ({micro}) / US Spread",
            shares_1r,
            f"{direction.upper()} {micro} or EU Spread | Entry {e_s} | SL {sl_s} | Tgt {t_s}",
        )
    if exch["linear_shares_preferred"]:
        price_lbl = f"{close_display:.2f} {exch['display_ccy']}" + (f" ({close_raw:.1f} GBp)" if exch["quote_ccy"] == "GBp" else "")
        ticket = (
            f"BUY ~{shares_1r} shs {sym} @ {price_lbl} | SL {stop_px / div:.2f} {exch['display_ccy']} "
            f"(~{notional_1r:,.0f} {exch['display_ccy']} notional, 1R ~{risk_1r_local:,.0f} {exch['display_ccy']} / ${risk_1r_usd:,.0f})"
            if direction == "long"
            else f"WATCH SHORT / HEDGE {sym} ({exch['exchange']}) | Level {entry_px / div:.2f} {exch['display_ccy']}"
        )
        return f"EU/UK Linear Shares ({exch['display_ccy']})", shares_1r, ticket
    return (
        "US Shares / Vertical Spread",
        shares_1r,
        f"{direction.upper()} ~{shares_1r} shs {sym} (or 180-DTE Vertical Spread) | Entry {entry_px:.2f} | SL {stop_px:.2f} | Tgt {target_px:.2f}",
    )


def analyze_single_ticker(
    symbol: str,
    daily_bars: list[Bar],
    category: str = "Global",
    account_size: float = 20_000.0,
    risk_pct: float = 0.02,
    notes: str = "",
) -> DiscoveryItemDict:
    """Run all 3 opportunity lenses (Secular Breakout/Pullback, JDB W/M, Connors RSI(2)+IBS) on ANY ticker."""
    sym = symbol.strip().upper()
    exch = infer_exchange_and_currency(sym)
    if len(daily_bars) < 60:
        raise ValueError(f"Insufficient daily history for {sym} ({len(daily_bars)} bars).")

    weekly = resample_bars(daily_bars, "W", drop_incomplete=False)
    monthly = resample_bars(daily_bars, "M", drop_incomplete=False)
    last_d = daily_bars[-1]
    close_raw = last_d.close
    close_display = close_raw / float(exch["price_divisor"])
    risk_1r_usd = round(account_size * risk_pct, 2)

    secular = detect_secular_opportunity(weekly)
    jdb_hit, jdb_tier = _eval_jdb_discovery_lens(sym, weekly, monthly, category, account_size, risk_pct)

    closes_d = [b.close for b in daily_bars]
    rsi2_s = compute_rsi(closes_d, 2)
    sma200_d = compute_sma(closes_d, 200)
    sma5_d = compute_sma(closes_d, 5)
    atr14_d = compute_atr(daily_bars, 14)
    r2 = round(float(rsi2_s[-1]), 1) if rsi2_s[-1] is not None else 50.0
    ibs_val = round(compute_ibs(last_d), 3)
    d_above_200 = (sma200_d[-1] is None) or (close_raw > sma200_d[-1])
    mr_hit = bool(d_above_200 and r2 < 10.0 and ibs_val < 0.25)
    mr_appr = bool(d_above_200 and not mr_hit and (r2 < 20.0 or ibs_val < 0.30))

    primary_type, direction, score, badges, entry_px, stop_px, target_px, summary = _synthesize_discovery_opportunity(
        _DiscoverySynthesisCtx(
            secular=secular,
            jdb_hit=jdb_hit,
            jdb_tier=jdb_tier,
            mr_hit=mr_hit,
            mr_appr=mr_appr,
            last_d=last_d,
            r2=r2,
            ibs_val=ibs_val,
            sma5_last=sma5_d[-1],
            atr14_last=atr14_d[-1],
        )
    )
    vehicle, shares_1r, exec_ticket = _format_discovery_execution(
        _DiscoveryExecutionCtx(
            sym=sym,
            exch=exch,
            secular=secular,
            primary_type=primary_type,
            direction=direction,
            close_raw=close_raw,
            close_display=close_display,
            entry_px=entry_px,
            stop_px=stop_px,
            target_px=target_px,
            risk_1r_usd=risk_1r_usd,
        )
    )

    return {
        "symbol": sym,
        "category": category,
        "notes": notes,
        "exchange": exch["exchange"],
        "quote_ccy": exch["quote_ccy"],
        "display_ccy": exch["display_ccy"],
        "as_of": last_d.date.isoformat(),
        "close": round_market_price(close_raw),
        "close_display": round_market_price(close_display),
        "score": score,
        "primary_opportunity": primary_type,
        "direction": direction,
        "badges": badges,
        "entry_price": round_market_price(entry_px),
        "stop_price": round_market_price(stop_px),
        "target_price": round_market_price(target_px),
        "ret_1y_pct": secular["ret_1y_pct"],
        "ret_6m_pct": secular["ret_6m_pct"],
        "dist_52w_pct": secular["dist_52w_pct"],
        "ext_ma200": secular["ext_ma200"],
        "rsi2": r2,
        "ibs": ibs_val,
        "above_daily_sma200": d_above_200,
        "vehicle": vehicle,
        "shares_1r": shares_1r,
        "execution_ticket": exec_ticket,
        "summary": summary,
    }


def run_global_discovery(
    root_dir: Path,
    universe_id: str = "global_all",
    extra_symbols: list[str] | None = None,
    include_live_screener: bool = False,
    account_size: float = 20_000.0,
    risk_pct: float = 0.02,
    refresh_cache: bool = False,
    max_workers: int = 8,
    max_results: int = 40,
) -> DiscoveryReportDict:
    """Scan a global universe pack + user custom tickers + optional live Yahoo screener for top opportunities."""
    cache_dir = root_dir / "data" / "cache"
    custom_path = root_dir / "data" / "custom_tickers.json"
    candidates: dict[str, dict[str, str]] = {}

    if universe_id == "global_all":
        # Dynamically compose jdb_50 + eu_uk_leaders + us_growth_leaders + cme_futures
        for pack_id in ("jdb_50", "eu_uk_leaders", "us_growth_leaders", "cme_futures"):
            wl_path = root_dir / UNIVERSE_PACKS[pack_id][0]
            if wl_path.exists():
                raw = json.loads(wl_path.read_text(encoding="utf-8"))
                for row in raw.get("tickers", []):
                    sym = str(row["symbol"]).strip().upper()
                    candidates.setdefault(sym, {"category": str(row.get("category", "Global")), "notes": str(row.get("notes", ""))})
    elif universe_id in UNIVERSE_PACKS:
        wl_path = root_dir / UNIVERSE_PACKS[universe_id][0]
        if wl_path.exists():
            raw = json.loads(wl_path.read_text(encoding="utf-8"))
            for row in raw.get("tickers", []):
                sym = str(row["symbol"]).strip().upper()
                candidates[sym] = {"category": str(row.get("category", "Global")), "notes": str(row.get("notes", ""))}

    for c_row in load_custom_tickers(custom_path):
        candidates.setdefault(c_row["symbol"], {"category": c_row["category"], "notes": c_row["notes"]})

    # Deduplicate ADR cross-listings when the primary listing is already in candidates
    dedup_syms, _ = deduplicate_cross_listed_symbols(
        list(candidates.keys()), {k: v["category"] for k, v in candidates.items()}
    )
    candidates = {k: candidates[k] for k in dedup_syms}

    for es in (extra_symbols or []):
        try:
            sym = validate_symbol(es)
            candidates.setdefault(sym, {"category": "AdHoc_Scan", "notes": "On-demand scan"})
        except ValueError:
            continue

    screener_added = 0
    if include_live_screener:
        for s_row in fetch_yahoo_screener_symbols():
            if s_row["symbol"] not in candidates:
                candidates[s_row["symbol"]] = {"category": s_row["category"], "notes": s_row["notes"]}
                screener_added += 1

    results: list[DiscoveryItemDict] = []
    errors: dict[str, str] = {}

    def _scan_one(sym: str, meta: dict[str, str]) -> tuple[str, DiscoveryItemDict | None, str | None]:
        try:
            bars = load_or_fetch_yahoo_bars(
                sym, years=15, cache_dir=cache_dir, refresh_cache=refresh_cache, max_cache_age_hours=20.0
            )
            if len(bars) < 60:
                return sym, None, f"too few bars ({len(bars)})"
            item = analyze_single_ticker(
                sym,
                bars,
                category=meta["category"],
                account_size=account_size,
                risk_pct=risk_pct,
                notes=meta["notes"],
            )
            return sym, item, None
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            return sym, None, str(exc)

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(12, max_workers))) as pool:
        futs = [pool.submit(_scan_one, sym, meta) for sym, meta in candidates.items()]
        for fut in concurrent.futures.as_completed(futs):
            sym, item, err = fut.result()
            if item is not None:
                results.append(item)
            elif err:
                errors[sym] = err

    results.sort(key=lambda r: (-r["score"], -r["ret_1y_pct"], r["symbol"]))
    actionable = [r for r in results if r["primary_opportunity"] != "MONITOR"]
    secular_leaders = [r for r in results if r["primary_opportunity"] in ("SECULAR_BREAKOUT_LONG", "SECULAR_PULLBACK_LONG", "TURNAROUND_RECLAIM_LONG")]
    jdb_setups = [r for r in results if any(b.startswith("JDB_") for b in r["badges"])]
    mr_setups = [r for r in results if "RSI2_IBS_ENTRY" in r["badges"]]

    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "universe": universe_id,
        "account_size": account_size,
        "scanned_count": len(results),
        "total_candidates": len(candidates),
        "screener_added": screener_added,
        "error_count": len(errors),
        "errors": dict(list(errors.items())[:30]),
        "counts": {
            "opportunities": len(actionable),
            "secular_leaders": len(secular_leaders),
            "jdb_setups": len(jdb_setups),
            "rsi2_ibs_entries": len(mr_setups),
        },
        "opportunities": (actionable if actionable else results)[:max_results],
        "all_results_count": len(results),
    }


def render_discovery_markdown(rep: DiscoveryReportDict) -> str:
    """Render clean Markdown Global Discovery Action Plan."""
    cnt = rep["counts"]
    lines = [
        f"# Global Multi-Strategy Opportunity Discovery (`{rep['universe']}`)",
        "",
        f"*Generated: `{rep['generated_at']}` | Account: **`${rep['account_size']:,.0f}`** | Scanned: **`{rep['scanned_count']}/{rep['total_candidates']}`** tickers (`+{rep['screener_added']}` from live Yahoo screener)*",
        "",
        f"> **Summary:** `{cnt['opportunities']}` actionable opportunities · `{cnt['secular_leaders']}` Secular Leaders/Turnarounds · `{cnt['jdb_setups']}` JDB setups · `{cnt['rsi2_ibs_entries']}` Daily `RSI(2)+IBS` entries.",
        "",
        "| Score | Ticker | Exchange | Primary Setup | Price | 1Y Ret | vs 52wH | `RSI(2)` | Execution Proposal |",
        "| :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |",
    ]
    for r in rep.get("opportunities", []):
        px_str = f"`{r['close_display']:.2f} {r['display_ccy']}`"
        lines.append(
            f"| **{r['score']}** | **{r['symbol']}** (`{r['category']}`) | {r['exchange']} | "
            f"**`{r['primary_opportunity']}`** | {px_str} | `{r['ret_1y_pct']:+.1f}%` | `{r['dist_52w_pct']:+.1f}%` | "
            f"`{r['rsi2']}` | {r['execution_ticket']} |"
        )
    lines.append("")
    return "\n".join(lines)
