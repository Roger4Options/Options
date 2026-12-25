"""@JDB_trading X/Twitter Monitor, Sentiment & Proposal Parser, and Engine Comparator.

Zero third-party dependencies (pure Python 3.12 stdlib).
Supports three sanctioned ingestion paths (never bypasses anti-bot/CAPTCHA gates):
  1. Official X API v2 (when `X_BEARER_TOKEN` env var or `config/social.json` token is configured).
  2. User-configured `https://` RSS/Atom feed URL (e.g., RSS.app / RSSHub / Nitter RSS).
  3. Zero-friction Manual Paste / Import in Web UI or CLI (works offline with zero API keys).

Every post is parsed for:
  - Mentioned tickers (cashtags `$PLTR`, `$RR.L`, `$NVDA` + exact non-ambiguous known tickers)
  - Sentiment score (-100..+100) and directional stance (LONG / SHORT / NEUTRAL)
  - Trade proposal hints (C1/C2/C3/C4, 50% Fib, Cake+Cherry, Option Ladder, Entry / SL / K1 / Target / R/R)
  - Change tracking across time on the same ticker (NEW_TICKER, DIRECTION_FLIP, LEVEL_UPDATE, EXIT_OR_TRIM)
  - Live side-by-side comparison against the Options Lab Engine (`SignalDB` + `discovery.analyze_single_ticker`)
  - 1-click or optional auto-add into `data/custom_tickers.json`.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from options_lab.app.discovery import (
    add_custom_ticker,
    analyze_single_ticker,
    load_custom_tickers,
    validate_symbol,
)
from options_lab.core.data import load_or_fetch_yahoo_bars
from options_lab.core.http import safe_http_get_text, validate_public_https_url
from options_lab.core.storage import atomic_write_json as _core_atomic_write_json
from options_lab.core.storage import file_lock
from options_lab.strategies.jdb.portfolio import load_watchlist_metadata

logger = logging.getLogger(__name__)

_HANDLE_RE = re.compile(r"^[A-Za-z0-9_]{1,30}$")
_CASHTAG_RE = re.compile(r"(?<![A-Za-z0-9_])\$([A-Z]{1,5}(?:\.[A-Z]{1,2}|-[A-Z])?)(?![A-Za-z0-9])")
_HTML_TAG_RE = re.compile(r"<[^>]+>")

# Currency codes that should never be extracted even with `$` (e.g. `$USD`, `$EUR`)
_CASHTAG_IGNORE = {"USD", "EUR", "GBP", "CHF", "JPY", "CAD", "AUD", "DKK", "SEK", "NOK"}

# Common English/finance tokens that must NEVER be matched as bare tickers without `$`
_STOP_WORDS = {
    "A", "I", "AM", "AN", "AS", "AT", "BE", "BY", "DO", "GO", "HE", "IF", "IN", "IS", "IT",
    "ME", "MY", "NO", "OF", "ON", "OR", "SO", "TO", "UP", "US", "WE", "ALL", "AND", "ANY",
    "ARE", "BIG", "BUY", "CAN", "CEO", "CFO", "CPI", "DAY", "DIP", "DTE", "EMA", "ETF",
    "FED", "FIB", "FOR", "GDP", "GET", "HAS", "HER", "HIM", "HIS", "HOW", "IBS", "IPO",
    "ITS", "JDB", "KEY", "LET", "LOG", "LOW", "MAX", "MAY", "MIN", "NEW", "NFP", "NOT",
    "NOW", "OFF", "OLD", "ONE", "OTM", "ATM", "ITM", "OUT", "OWN", "PAY", "PUT", "RED",
    "RSI", "RUN", "SAY", "SEE", "SET", "SMA", "SPY", "THE", "TOP", "TOO", "TRY", "TWO",
    "USA", "USD", "EUR", "GBP", "CHF", "VIX", "RVX", "VRP", "WAY", "WHO", "WHY", "WIN",
    "YOY", "YTD", "ATH", "ATL", "FOMC", "LONG", "SHORT", "CALL", "CALLS", "PUTS", "STOP",
    "HIGH", "HOLD", "OPEN", "COST", "CASH", "FAST", "REAL", "WELL", "LOVE", "TRUE", "NEXT",
    "RISK", "WEEK", "YEAR", "TIME", "GOOD", "BEST", "MOVE", "OVER", "BACK", "DOWN", "HERE",
    "JUST", "KEEP", "LAST", "LESS", "LIKE", "LOOK", "MAKE", "MORE", "MOST", "MUCH", "MUST",
    "NEED", "ONLY", "PART", "PLAN", "PLAY", "PULL", "PUSH", "RATE", "REST", "SELL", "SHOW",
    "SIZE", "SOME", "STAY", "STEP", "SURE", "TAKE", "TECH", "TEST", "THAN", "THAT", "THEM",
    "THEN", "THEY", "THIS", "TRIM", "TURN", "VERY", "WAIT", "WANT", "WHAT", "WHEN", "WILL",
    "WITH", "WORK", "ZERO", "CAKE", "BEAR", "BULL", "GOLD", "BOND", "DATA", "LIVE", "WIDE",
}

_BULL_TERMS: list[tuple[str, int]] = [
    ("breakout", 22), ("reclaim", 20), ("long", 20), ("bullish", 24), ("buy", 18),
    ("buying", 18), ("adding", 14), ("add to", 14), ("calls", 18), ("call ladder", 22),
    ("bull call", 22), ("upside", 15), ("higher", 10), ("support", 12), ("bounce", 12),
    ("accumulat", 16), ("turnaround", 16), ("new high", 18), ("52w high", 18),
    ("leader", 12), ("strong", 12), ("rebound", 14), ("undervalued", 14), ("convex long", 24),
    ("cake", 10), ("cherry", 10), ("5x+", 12), ("10x", 14),
]
_BEAR_TERMS: list[tuple[str, int]] = [
    ("short", 22), ("bearish", 24), ("breakdown", 24), ("broke", 16), ("puts", 20),
    ("put ladder", 24), ("bear put", 22), ("bubble", 22), ("parabolic", 16),
    ("overextended", 18), ("distribution", 18), ("crash", 20), ("rejection", 16),
    ("divergence", 14), ("fade", 16), ("downside", 16), ("lower", 10), ("selloff", 18),
    ("dead cat", 20), ("50% fib", 14), ("retracement short", 24), ("topping", 18),
    ("blow-off", 18), ("blow off", 18), ("exhaustion", 16), ("warning", 12), ("caution", 12),
]
_UPDATE_TERMS = (
    "trim", "trimmed", "trimming", "taking profit", "took profit", "booked", "closed",
    "closing", "stopped out", "stopped", "raising stop", "raised stop", "move stop",
    "moved stop", "trail stop", "trailing stop", "breakeven", "handoff", "k1 hit",
    "invalidated", "cancelled", "canceled", "update", "adding to", "scaling out",
)
_EXIT_TERMS = (
    "trim", "trimmed", "trimming", "taking profit", "took profit", "booked", "closed",
    "closing", "stopped out", "invalidated", "scaling out", "exit", "exited", "flat now",
)


# ---------------------------------------------------------------------------
# Validation & Safe Config / Storage
# ---------------------------------------------------------------------------


def validate_handle(handle: str) -> str:
    h = str(handle or "").strip().lstrip("@")
    if not _HANDLE_RE.match(h):
        raise ValueError(f"Invalid X/Twitter handle: {handle!r}")
    return h


def validate_https_url(url: str) -> str:
    return validate_public_https_url(url, resolve_dns=False)


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    _core_atomic_write_json(path, payload, prefix=".jdb_feed_")


def _load_social_file_only(root_dir: Path) -> dict[str, Any]:
    """Read raw config/social.json WITHOUT overlaying env vars (S1: never write env tokens to disk!)."""
    cfg: dict[str, Any] = {
        "handle": "JDB_trading",
        "rss_feed_url": "",
        "x_bearer_token": "",
        "auto_add_to_watchlist": False,
        "max_posts": 60,
    }
    p = root_dir / "config" / "social.json"
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                cfg.update(raw)
        except (OSError, json.JSONDecodeError):
            pass
    return cfg


def load_social_config(root_dir: Path) -> dict[str, Any]:
    cfg = _load_social_file_only(root_dir)
    env_tok = os.environ.get("X_BEARER_TOKEN", "").strip()
    if env_tok:
        cfg["x_bearer_token"] = env_tok
    env_rss = os.environ.get("JDB_RSS_FEED_URL", "").strip()
    if env_rss:
        cfg["rss_feed_url"] = env_rss
    return cfg


def public_social_config(cfg: dict[str, Any]) -> dict[str, Any]:
    has_tok = bool(str(cfg.get("x_bearer_token") or "").strip())
    rss = str(cfg.get("rss_feed_url") or "").strip()
    if has_tok:
        mode = "X API v2"
    elif rss:
        mode = "RSS / Atom Feed"
    else:
        mode = "Manual Paste (Zero-Key)"
    return {
        "handle": str(cfg.get("handle") or "JDB_trading"),
        "rss_feed_url": rss,
        "has_x_token": has_tok,
        "auto_add_to_watchlist": bool(cfg.get("auto_add_to_watchlist", False)),
        "active_source": mode,
    }


def save_social_config(root_dir: Path, updates: dict[str, Any]) -> dict[str, Any]:
    # S1 fix: load ONLY disk file so X_BEARER_TOKEN env var is NEVER leaked into config/social.json!
    p = root_dir / "config" / "social.json"
    with file_lock(p):
        cfg = _load_social_file_only(root_dir)
        if "handle" in updates and updates["handle"] is not None:
            cfg["handle"] = validate_handle(str(updates["handle"]))
        if "rss_feed_url" in updates and updates["rss_feed_url"] is not None:
            cfg["rss_feed_url"] = validate_https_url(str(updates["rss_feed_url"]))
        if "auto_add_to_watchlist" in updates:
            cfg["auto_add_to_watchlist"] = bool(updates["auto_add_to_watchlist"])
        if "x_bearer_token" in updates and str(updates["x_bearer_token"]).strip():
            cfg["x_bearer_token"] = str(updates["x_bearer_token"]).strip()[:256]
        _atomic_write_json(p, cfg)
    return public_social_config(load_social_config(root_dir))


def load_jdb_posts_store(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"updated_at": "", "last_sync_at": "", "last_sync_note": "", "posts": []}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("posts"), list):
            return raw
    except (OSError, json.JSONDecodeError):
        pass
    return {"updated_at": "", "last_sync_at": "", "last_sync_note": "", "posts": []}


def save_jdb_posts_store(path: Path, store: dict[str, Any]) -> None:
    store["updated_at"] = dt.datetime.now().isoformat(timespec="seconds")
    _atomic_write_json(path, store)


def collect_known_tickers(root_dir: Path) -> set[str]:
    known: set[str] = set()
    wl_dir = root_dir / "config" / "watchlists"
    if wl_dir.exists():
        for p in wl_dir.glob("*.json"):
            try:
                syms, _ = load_watchlist_metadata(p)
                known.update(s.upper() for s in syms)
            except (OSError, ValueError, KeyError) as exc:
                logger.debug("Skipping unreadable watchlist %s: %s", p, exc)
    for item in load_custom_tickers(root_dir / "data" / "custom_tickers.json"):
        known.add(str(item["symbol"]).upper())
    return known


# ---------------------------------------------------------------------------
# JDB Post NLP Parser (Tickers, Sentiment, Proposals, Levels & Changes)
# ---------------------------------------------------------------------------


def _extract_level(text: str, patterns: list[str]) -> float | None:
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            try:
                val = float(m.group(1).replace(",", ""))
                if val > 0:
                    return round(val, 2)
            except (ValueError, IndexError):
                pass
    return None


def parse_jdb_post(text: str, known_tickers: set[str] | None = None) -> dict[str, Any]:
    """Parse a @JDB_trading post for tickers, sentiment, direction, setup hints, and numeric levels."""
    clean = re.sub(r"\s+", " ", html.unescape(_HTML_TAG_RE.sub(" ", str(text or "")))).strip()
    low = clean.lower()

    # 1. Tickers: explicit $CASHTAG first (allows $SPY, $QQQ, etc.; ignores currency codes like $USD),
    # then unambiguous known watchlist symbols
    tickers: list[str] = []
    seen: set[str] = set()
    for m in _CASHTAG_RE.finditer(clean):
        sym = m.group(1).upper()
        if sym in _CASHTAG_IGNORE or len(sym) < 1:
            continue
        try:
            sym = validate_symbol(sym)
        except ValueError:
            continue
        if sym not in seen:
            seen.add(sym)
            tickers.append(sym)

    if known_tickers:
        for tok in re.findall(r"\b[A-Z]{2,5}(?:\.[A-Z]{1,2}|-[A-Z])?\b", clean):
            if tok in seen or tok in _STOP_WORDS:
                continue
            if tok in known_tickers:
                seen.add(tok)
                tickers.append(tok)

    # 2. Sentiment & Directional Stance
    bull_score = sum(w for term, w in _BULL_TERMS if term in low)
    bear_score = sum(w for term, w in _BEAR_TERMS if term in low)
    net = max(-100, min(100, bull_score - bear_score))

    if net >= 22:
        sentiment = "BULLISH"
    elif net >= 8:
        sentiment = "LEANING_BULLISH"
    elif net <= -22:
        sentiment = "BEARISH"
    elif net <= -8:
        sentiment = "LEANING_BEARISH"
    elif any(w in low for w in ("caution", "warning", "overextended", "trim", "bubble")):
        sentiment = "CAUTIOUS"
    else:
        sentiment = "NEUTRAL"

    # Explicit direction cue overrides ambiguous lexicon when stated clearly
    explicit_short = bool(re.search(r"\b(short|shorting|bear put|put ladder|buy puts|buying puts|breakdown)\b", low))
    explicit_long = bool(re.search(r"\b(long|going long|bull call|call ladder|buy calls|buying calls|breakout|reclaim)\b", low))
    if explicit_short and not explicit_long:
        direction = "SHORT"
        if net > -10:
            net = min(net, -20)
            sentiment = "BEARISH" if net <= -22 else "LEANING_BEARISH"
    elif explicit_long and not explicit_short:
        direction = "LONG"
        if net < 10:
            net = max(net, 20)
            sentiment = "BULLISH" if net >= 22 else "LEANING_BULLISH"
    elif net >= 12:
        direction = "LONG"
    elif net <= -12:
        direction = "SHORT"
    else:
        direction = "NEUTRAL"

    # 3. Post Category (New Proposal vs Position Update vs Macro Commentary)
    has_exit_cue = any(w in low for w in _EXIT_TERMS)
    has_update_cue = any(w in low for w in _UPDATE_TERMS)
    if has_exit_cue and tickers:
        post_kind = "EXIT_OR_TRIM"
    elif has_update_cue and tickers:
        post_kind = "POSITION_UPDATE"
    elif tickers and (direction in ("LONG", "SHORT") or any(w in low for w in ("entry", "trigger", "target", "sl ", "stop", "fib", "ema", "sma", "ladder", "spread"))):
        post_kind = "NEW_PROPOSAL"
    else:
        post_kind = "MACRO_COMMENTARY"

    # 4. JDB Setup Hints
    setup_hints: list[str] = []
    if any(w in low for w in ("50% fib", "50%", "61.8%", "golden pocket", "retracement", "dead cat", "c2")):
        setup_hints.append("C2 · 50% Fib Retracement")
    if any(w in low for w in ("dominant ma", "ema20", "ema 20", "w-ema20", "sma50", "ma200", "200ma", "c1")):
        setup_hints.append("C1 · Dominant MA Structure")
    if any(w in low for w in ("bollinger", "lower band", "upper band", "bb(", "c3")):
        setup_hints.append("C3 · Bollinger Band")
    if any(w in low for w in ("divergence", "rsi div", "c4")):
        setup_hints.append("C4 · RSI Divergence")
    if any(w in low for w in ("cake", "cherry", "ladder", "k1", "k2", "k3")):
        setup_hints.append("Cake + Cherry Ladder")
    if any(w in low for w in ("vertical", "spread", "put spread", "call spread", "puts", "calls")):
        setup_hints.append("Options Execution")

    # 5. Extract Explicit Price Levels Mentioned by JDB (D1: supports comma-separated thousands like 1,234.50)
    num_pat = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    entry_px = _extract_level(
        clean,
        [
            rf"(?:entry|enter|trigger|limit|bounce|at|@)\s*(?:around|near|~|:|=)?\s*\$?{num_pat}",
        ],
    )
    stop_px = _extract_level(
        clean,
        [
            rf"(?:\bsl\b|stop[\s-]*loss|\bstop\b|invalidation)\s*(?:at|@|near|~|:|=)?\s*\$?{num_pat}",
        ],
    )
    target_px = _extract_level(
        clean,
        [
            rf"(?:target|tgt|tp|ma200|200\s*ma)\s*(?:at|@|near|~|:|=)?\s*\$?{num_pat}",
        ],
    )
    k1_px = _extract_level(clean, [rf"\bk1\b\s*(?:at|@|near|~|:|=)?\s*\$?{num_pat}"])
    rr_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:x\s*r/r|r/r|x\s*rr|:1\s*r/r)", low)
    rr_val = round(float(rr_match.group(1)), 1) if rr_match else None

    return {
        "clean_text": clean,
        "tickers": tickers[:8],
        "sentiment": sentiment,
        "sentiment_score": net,
        "direction": direction,
        "post_kind": post_kind,
        "setup_hints": setup_hints,
        "levels": {
            "entry": entry_px,
            "stop": stop_px,
            "target": target_px,
            "k1": k1_px,
            "rr": rr_val,
        },
    }


def detect_ticker_change(symbol: str, parsed: dict[str, Any], prior_posts: list[dict[str, Any]]) -> dict[str, str]:
    """Compare JDB's latest mention of `symbol` against his most recent previous post on `symbol`."""
    prev_post = None
    for p in prior_posts:
        if symbol in (p.get("tickers") or []):
            prev_post = p
            break

    if not prev_post:
        return {"change_type": "NEW_TICKER", "change_note": f"First tracked @JDB_trading mention of {symbol}"}

    prev_dir = str(prev_post.get("direction") or "NEUTRAL")
    cur_dir = str(parsed.get("direction") or "NEUTRAL")
    if parsed.get("post_kind") == "EXIT_OR_TRIM":
        return {"change_type": "EXIT_OR_TRIM", "change_note": f"Position update: trim / profit-take / exit (was {prev_dir})"}
    if prev_dir in ("LONG", "SHORT") and cur_dir in ("LONG", "SHORT") and prev_dir != cur_dir:
        return {"change_type": "DIRECTION_FLIP", "change_note": f"Stance flipped: {prev_dir} -> {cur_dir}"}

    prev_lv = prev_post.get("levels") or {}
    cur_lv = parsed.get("levels") or {}
    diffs: list[str] = []
    for k, lbl in (("entry", "Entry"), ("stop", "SL"), ("target", "Target")):
        if cur_lv.get(k) and prev_lv.get(k) and cur_lv[k] != prev_lv[k]:
            diffs.append(f"{lbl} {prev_lv[k]} -> {cur_lv[k]}")
    if diffs:
        return {"change_type": "LEVEL_UPDATE", "change_note": "Levels updated: " + ", ".join(diffs)}

    if parsed.get("post_kind") == "POSITION_UPDATE":
        return {"change_type": "POSITION_UPDATE", "change_note": f"Follow-up management update ({cur_dir})"}

    return {"change_type": "REITERATED", "change_note": f"Reiterated {cur_dir} stance (prev {prev_post.get('posted_at', '')[:10]})"}


# ---------------------------------------------------------------------------
# Side-by-Side Comparison: JDB Proposal vs Options Lab Engine
# ---------------------------------------------------------------------------


def compare_ticker_jdb_vs_engine(
    symbol: str,
    parsed: dict[str, Any],
    root_dir: Path,
    *,
    account_usd: float = 20000.0,
    active_signals: Sequence[Mapping[str, Any]] | None = None,
    tracked_symbols: set[str] | None = None,
    prior_posts: list[dict[str, Any]] | None = None,
    refresh_cache: bool = False,
) -> dict[str, Any]:
    sym = validate_symbol(symbol)
    change = detect_ticker_change(sym, parsed, prior_posts or [])
    tracked = tracked_symbols if tracked_symbols is not None else {
        x["symbol"].upper() for x in load_custom_tickers(root_dir / "data" / "custom_tickers.json")
    }

    # 1. Check active SignalDB radar first
    radar_match = None
    for sig in (active_signals or []):
        if str(sig.get("symbol") or "").upper() == sym and sig.get("state") not in ("INVALIDATED", "DISMISSED"):
            radar_match = sig
            break

    # 2. Run live 3-lens engine inspection via discovery.analyze_single_ticker
    eng: dict[str, Any] | None = None
    eng_error = ""
    try:
        daily_bars = load_or_fetch_yahoo_bars(
            sym,
            years=15,
            cache_dir=root_dir / "data" / "cache",
            refresh_cache=refresh_cache,
            max_cache_age_hours=20.0,
        )
        eng = analyze_single_ticker(
            sym,
            daily_bars,
            category="JDB_X_Feed",
            account_size=account_usd,
        )
    except Exception as exc:
        eng_error = str(exc)

    jdb_dir = str(parsed.get("direction") or "NEUTRAL")
    eng_primary = "UNAVAILABLE"
    eng_dir = "NEUTRAL"
    eng_close = None
    eng_ccy = "USD"
    eng_exch = ""
    eng_score = 0
    eng_trigger = None
    eng_stop = None
    eng_target = None
    eng_rr = None
    eng_ticket = ""
    eng_summary = eng_error or "No market data available"

    if radar_match:
        eng_primary = str(radar_match.get("setup_type") or radar_match.get("tier") or "ACTIVE_SIGNAL")
        eng_dir = str(radar_match.get("direction") or "NEUTRAL").upper()
        eng_close = radar_match.get("last_price")
        eng_trigger = radar_match.get("trigger_price")
        eng_stop = radar_match.get("stop_price")
        eng_target = radar_match.get("target_price")
        eng_ticket = str(radar_match.get("execution_summary") or "")
        eng_summary = f"Active in Radar [{radar_match.get('state')}]: {radar_match.get('wait_note') or eng_primary}"
        eng_score = 85 if radar_match.get("state") == "ENTRY_SIGNAL" else 72

    if eng:
        eng_close = eng.get("close_display")
        eng_ccy = str(eng.get("display_ccy") or "USD")
        eng_exch = str(eng.get("exchange") or "")
        div = 100.0 if eng.get("quote_ccy") == "GBp" else 1.0
        if not radar_match:
            eng_primary = str(eng.get("primary_opportunity") or "MONITOR")
            eng_score = int(eng.get("score") or 0)
            eng_ticket = str(eng.get("execution_ticket") or "")
            eng_summary = str(eng.get("summary") or "")
            raw_dir = str(eng.get("direction") or "neutral").upper()
            badges = eng.get("badges") or []
            if ("PARABOLIC_WATCH" in badges or "PARABOLIC_EXTENDED_WATCH" in badges) and eng_primary == "MONITOR":
                eng_primary = "PARABOLIC_WATCH"
                eng_dir = "EXTENDED"
            elif eng_primary == "MONITOR":
                eng_dir = "NEUTRAL"
            elif raw_dir in ("LONG", "SHORT"):
                eng_dir = raw_dir
            if eng.get("entry_price"):
                eng_trigger = round(float(eng["entry_price"]) / div, 2)
            if eng.get("stop_price"):
                eng_stop = round(float(eng["stop_price"]) / div, 2)
            if eng.get("target_price"):
                eng_target = round(float(eng["target_price"]) / div, 2)
            if eng_trigger and eng_stop and eng_target and abs(eng_trigger - eng_stop) > 1e-4:
                eng_rr = round(abs(eng_target - eng_trigger) / abs(eng_trigger - eng_stop), 1)

    # Compute Agreement Verdict
    if eng_primary == "UNAVAILABLE":
        verdict = "NO_DATA"
        verdict_note = f"Could not fetch live OHLC for {sym} ({eng_error[:80]})."
    elif change["change_type"] == "EXIT_OR_TRIM":
        verdict = "MANAGEMENT_UPDATE"
        verdict_note = "JDB posted a trim/exit/stop update — review open positions."
    elif jdb_dir == "NEUTRAL":
        verdict = "INFO_WATCH"
        verdict_note = f"JDB commentary without explicit direction. Engine reads {eng_primary} ({eng_dir})."
    elif eng_primary in ("PARABOLIC_WATCH", "PARABOLIC_EXTENDED_WATCH") and jdb_dir == "LONG":
        verdict = "CONFLICT"
        verdict_note = "Caution: JDB is bullish, but Engine flags Parabolic Extension (>1.7x W-SMA200) — wait for pullback."
    elif eng_dir in ("LONG", "SHORT") and eng_dir == jdb_dir:
        verdict = "ALIGNED"
        verdict_note = f"Both @JDB_trading and Options Lab Engine agree on {jdb_dir} ({eng_primary})."
    elif eng_dir in ("LONG", "SHORT") and eng_dir != jdb_dir:
        verdict = "CONFLICT"
        verdict_note = f"Direction conflict: JDB is {jdb_dir}, while Engine sees {eng_dir} ({eng_primary})."
    else:
        verdict = "JDB_EARLY"
        verdict_note = f"JDB flagged {jdb_dir}, while Engine is currently Monitor-only (waiting for confirmed W/M structure or 5x R/R)."

    return {
        "symbol": sym,
        "change_type": change["change_type"],
        "change_note": change["change_note"],
        "jdb_direction": jdb_dir,
        "jdb_sentiment": parsed.get("sentiment"),
        "jdb_setup_hints": parsed.get("setup_hints") or [],
        "jdb_levels": parsed.get("levels") or {},
        "engine_primary": eng_primary,
        "engine_direction": eng_dir,
        "engine_score": eng_score,
        "engine_close": eng_close,
        "engine_ccy": eng_ccy,
        "engine_exchange": eng_exch,
        "engine_trigger": eng_trigger,
        "engine_stop": eng_stop,
        "engine_target": eng_target,
        "engine_rr": eng_rr,
        "engine_ticket": eng_ticket,
        "engine_summary": eng_summary,
        "in_active_radar": bool(radar_match),
        "in_watchlist": sym in tracked,
        "verdict": verdict,
        "verdict_note": verdict_note,
    }


# ---------------------------------------------------------------------------
# Remote Fetchers (Official X API v2 + User-Configured https:// RSS/Atom)
# ---------------------------------------------------------------------------


def _http_get_text(url: str, headers: dict[str, str] | None = None, timeout: float = 10.0) -> str:
    return safe_http_get_text(url, headers=headers, timeout=timeout, max_bytes=2 * 1024 * 1024, retries=1)


def fetch_from_x_api(handle: str, bearer_token: str, max_results: int = 10) -> list[dict[str, Any]]:
    h = validate_handle(handle)
    headers = {"Authorization": f"Bearer {bearer_token}"}
    u_raw = json.loads(_http_get_text(f"https://api.x.com/2/users/by/username/{urllib.parse.quote(h)}", headers=headers))
    uid = (u_raw.get("data") or {}).get("id")
    if not uid:
        raise RuntimeError(f"X API did not return a user ID for @{h}")
    n = max(5, min(25, int(max_results)))
    t_url = (
        f"https://api.x.com/2/users/{urllib.parse.quote(str(uid))}/tweets"
        f"?max_results={n}&exclude=retweets&tweet.fields=created_at,text"
    )
    t_raw = json.loads(_http_get_text(t_url, headers=headers))
    out: list[dict[str, Any]] = []
    for row in (t_raw.get("data") or []):
        tid = str(row.get("id") or "")
        txt = str(row.get("text") or "").strip()
        if not txt:
            continue
        out.append(
            {
                "post_id": f"x_{tid}" if tid else hashlib.sha256(txt.encode("utf-8")).hexdigest()[:16],
                "posted_at": str(row.get("created_at") or dt.datetime.now().isoformat(timespec="seconds"))[:19],
                "url": f"https://x.com/{h}/status/{tid}" if tid else f"https://x.com/{h}",
                "text": txt,
                "source": "x_api_v2",
            }
        )
    return out


def parse_rss_or_atom(xml_text: str, handle: str = "JDB_trading") -> list[dict[str, Any]]:
    """Parse standard RSS 2.0 or Atom XML feed into normalized posts (DTD/entity & depth guarded)."""
    if len(xml_text) > 2 * 1024 * 1024:
        raise ValueError("RSS/Atom XML feed exceeds 2 MB safety limit.")
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", xml_text, flags=re.IGNORECASE):
        raise ValueError("Rejected XML feed containing DOCTYPE/ENTITY declarations.")
    # Guard against deep-nesting / excessive element count DoS using incremental XMLPullParser
    parser = ET.XMLPullParser(events=("start", "end"))
    parser.feed(xml_text)
    depth = 0
    elem_count = 0
    root: ET.Element | None = None
    for ev in parser.read_events():
        if len(ev) < 2:
            continue
        event, elem = ev[0], ev[1]
        if event == "start":
            depth += 1
            elem_count += 1
            if depth > 32:
                raise ValueError("RSS/Atom XML exceeds maximum nesting depth (32).")
            if elem_count > 50_000:
                raise ValueError("RSS/Atom XML exceeds maximum element limit (50,000).")
            if root is None and isinstance(elem, ET.Element):
                root = elem
        elif event == "end":
            depth = max(0, depth - 1)
    parser.close()
    if root is None:
        return []
    items: list[dict[str, Any]] = []

    def _local(tag: str) -> str:
        return tag.rsplit("}", 1)[-1].lower()

    for elem in root.iter():
        lname = _local(elem.tag)
        if lname not in ("item", "entry"):
            continue
        title = ""
        desc = ""
        link = ""
        pub = ""
        guid = ""
        for child in elem:
            c = _local(child.tag)
            txt = (child.text or "").strip()
            if c == "title" and not title:
                title = txt
            elif c in ("description", "summary", "content") and not desc:
                desc = txt
            elif c == "link":
                link = txt or str(child.attrib.get("href") or "").strip()
            elif c in ("pubdate", "published", "updated") and not pub:
                pub = txt
            elif c in ("guid", "id") and not guid:
                guid = txt

        body = html.unescape(_HTML_TAG_RE.sub(" ", desc or title)).strip()
        if title and desc and title.lower() not in body.lower():
            body = f"{html.unescape(title)} — {body}"
        body = re.sub(r"\s+", " ", body).strip()
        if not body:
            continue
        pid = hashlib.sha256((guid or link or body).encode("utf-8")).hexdigest()[:16]
        items.append(
            {
                "post_id": f"rss_{pid}",
                "posted_at": pub[:25] or dt.datetime.now().isoformat(timespec="seconds"),
                "url": link if link.startswith("https://") else f"https://x.com/{handle}",
                "text": body[:1200],
                "source": "rss_feed",
            }
        )
    return items


def fetch_remote_jdb_posts(cfg: dict[str, Any], max_results: int = 12) -> dict[str, Any]:
    handle = validate_handle(str(cfg.get("handle") or "JDB_trading"))
    tok = str(cfg.get("x_bearer_token") or "").strip()
    rss = str(cfg.get("rss_feed_url") or "").strip()

    if tok:
        try:
            posts = fetch_from_x_api(handle, tok, max_results=max_results)
            return {"ok": True, "source": "x_api_v2", "posts": posts, "note": f"Fetched {len(posts)} posts from Official X API v2 (@{handle})."}
        except Exception as exc:
            return {"ok": False, "source": "x_api_v2", "posts": [], "note": f"X API v2 fetch failed: {exc}"}

    if rss:
        try:
            validate_https_url(rss)
            xml_txt = _http_get_text(rss, timeout=12.0)
            posts = parse_rss_or_atom(xml_txt, handle=handle)[:max_results]
            return {"ok": True, "source": "rss_feed", "posts": posts, "note": f"Fetched {len(posts)} posts from configured RSS/Atom feed."}
        except Exception as exc:
            return {"ok": False, "source": "rss_feed", "posts": [], "note": f"RSS/Atom feed fetch failed: {exc}"}

    return {
        "ok": False,
        "source": "manual",
        "posts": [],
        "note": "No X API token or RSS feed URL configured yet. Paste any @JDB_trading post below, or add an RSS URL / X_BEARER_TOKEN in Feed Settings.",
    }


# ---------------------------------------------------------------------------
# High-Level Ingestion, Sentiment Summary & Markdown Rendering
# ---------------------------------------------------------------------------


def ingest_jdb_post(
    root_dir: Path,
    text: str,
    *,
    url: str = "",
    posted_at: str = "",
    source: str = "manual_paste",
    post_id: str = "",
    account_usd: float = 20000.0,
    active_signals: Sequence[Mapping[str, Any]] | None = None,
    auto_add_watchlist: bool = False,
    refresh_cache: bool = False,
) -> dict[str, Any]:
    """Parse one @JDB_trading post, compare every ticker vs Engine, persist, and optionally track tickers."""
    clean_text = str(text or "").strip()
    if not clean_text:
        raise ValueError("Post text cannot be empty.")
    safe_url = validate_https_url(url) if url else ""

    store_path = root_dir / "data" / "jdb_posts.json"
    store = load_jdb_posts_store(store_path)
    posts: list[dict[str, Any]] = store.get("posts") or []

    pid = post_id or f"man_{hashlib.sha256(clean_text.encode('utf-8')).hexdigest()[:16]}"
    known = collect_known_tickers(root_dir)
    parsed = parse_jdb_post(clean_text, known_tickers=known)

    prior_posts = [p for p in posts if p.get("post_id") != pid]
    wl_path = root_dir / "data" / "custom_tickers.json"
    tracked = {x["symbol"].upper() for x in load_custom_tickers(wl_path)}

    added_tickers: list[str] = []
    if auto_add_watchlist:
        for sym in parsed["tickers"]:
            if sym not in tracked:
                add_custom_ticker(wl_path, sym, category="JDB_X_Feed", notes=f"@JDB_trading ({parsed['direction']}): {parsed['clean_text'][:120]}")
                tracked.add(sym)
                added_tickers.append(sym)

    comparisons = [
        compare_ticker_jdb_vs_engine(
            sym,
            parsed,
            root_dir,
            account_usd=account_usd,
            active_signals=active_signals,
            tracked_symbols=tracked,
            prior_posts=prior_posts,
            refresh_cache=refresh_cache,
        )
        for sym in parsed["tickers"]
    ]

    record = {
        "post_id": pid,
        "handle": load_social_config(root_dir).get("handle", "JDB_trading"),
        "posted_at": str(posted_at or dt.datetime.now().isoformat(timespec="seconds"))[:25],
        "ingested_at": dt.datetime.now().isoformat(timespec="seconds"),
        "source": source,
        "url": safe_url,
        "text": parsed["clean_text"][:1400],
        "tickers": parsed["tickers"],
        "sentiment": parsed["sentiment"],
        "sentiment_score": parsed["sentiment_score"],
        "direction": parsed["direction"],
        "post_kind": parsed["post_kind"],
        "setup_hints": parsed["setup_hints"],
        "levels": parsed["levels"],
        "comparisons": comparisons,
        "auto_added": added_tickers,
    }

    # Upsert newest-first, capped at max_posts
    with file_lock(store_path):
        store = load_jdb_posts_store(store_path)
        prior_posts_locked = [p for p in (store.get("posts") or []) if p.get("post_id") != pid]
        max_posts = int(load_social_config(root_dir).get("max_posts", 60) or 60)
        updated = [record] + prior_posts_locked
        store["posts"] = updated[:max_posts]
        save_jdb_posts_store(store_path, store)
    return record


def sync_remote_jdb_feed(
    root_dir: Path,
    *,
    account_usd: float = 20000.0,
    active_signals: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Pull remote posts from X API v2 / RSS feed, ingest new items, and return summary."""
    cfg = load_social_config(root_dir)
    store_path = root_dir / "data" / "jdb_posts.json"
    store = load_jdb_posts_store(store_path)
    existing_ids = {p.get("post_id") for p in (store.get("posts") or [])}

    fetched = fetch_remote_jdb_posts(cfg)
    new_records: list[dict[str, Any]] = []
    if fetched.get("ok"):
        # Ingest oldest-first so change detection sees chronological order
        for raw_post in reversed(fetched.get("posts") or []):
            if raw_post["post_id"] in existing_ids:
                continue
            rec = ingest_jdb_post(
                root_dir,
                raw_post["text"],
                url=raw_post.get("url", ""),
                posted_at=raw_post.get("posted_at", ""),
                source=raw_post.get("source", fetched["source"]),
                post_id=raw_post["post_id"],
                account_usd=account_usd,
                active_signals=active_signals,
                auto_add_watchlist=bool(cfg.get("auto_add_to_watchlist", False)),
            )
            new_records.append(rec)
            existing_ids.add(raw_post["post_id"])

    with file_lock(store_path):
        store = load_jdb_posts_store(store_path)
        store["last_sync_at"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        store["last_sync_note"] = fetched.get("note", "")
        save_jdb_posts_store(store_path, store)
    return {
        "ok": bool(fetched.get("ok")),
        "source": fetched.get("source"),
        "note": fetched.get("note", ""),
        "new_count": len(new_records),
        "new_posts": new_records,
    }


def delete_jdb_post(root_dir: Path, post_id: str) -> dict[str, Any]:
    store_path = root_dir / "data" / "jdb_posts.json"
    with file_lock(store_path):
        store = load_jdb_posts_store(store_path)
        store["posts"] = [p for p in (store.get("posts") or []) if p.get("post_id") != post_id]
        save_jdb_posts_store(store_path, store)
        return store


def build_jdb_feed_payload(root_dir: Path) -> dict[str, Any]:
    """Build complete Web UI / CLI payload with aggregate sentiment & tracked flags refreshed."""
    cfg = load_social_config(root_dir)
    store = load_jdb_posts_store(root_dir / "data" / "jdb_posts.json")
    posts: list[dict[str, Any]] = store.get("posts") or []
    tracked = {x["symbol"].upper() for x in load_custom_tickers(root_dir / "data" / "custom_tickers.json")}

    # Refresh in_watchlist flag dynamically
    for p in posts:
        for cmp_row in (p.get("comparisons") or []):
            cmp_row["in_watchlist"] = str(cmp_row.get("symbol") or "").upper() in tracked

    recent = posts[:10]
    avg_score = round(sum(int(p.get("sentiment_score") or 0) for p in recent) / len(recent), 1) if recent else 0.0
    if not recent:
        overall_label = "NO POSTS YET"
    elif avg_score >= 18:
        overall_label = "BULLISH"
    elif avg_score >= 6:
        overall_label = "LEANING BULLISH"
    elif avg_score <= -18:
        overall_label = "BEARISH"
    elif avg_score <= -6:
        overall_label = "CAUTIOUS / BEARISH"
    else:
        overall_label = "MIXED / NEUTRAL"

    # Latest distinct ticker ledger across JDB posts
    ticker_latest: dict[str, dict[str, Any]] = {}
    for p in posts:
        for cmp_row in (p.get("comparisons") or []):
            sym = cmp_row["symbol"]
            if sym not in ticker_latest:
                ticker_latest[sym] = {
                    **cmp_row,
                    "posted_at": p.get("posted_at", ""),
                    "post_id": p.get("post_id", ""),
                }

    return {
        "config": public_social_config(cfg),
        "last_sync_at": store.get("last_sync_at", ""),
        "last_sync_note": store.get("last_sync_note", ""),
        "post_count": len(posts),
        "overall_sentiment": {
            "label": overall_label,
            "avg_score": avg_score,
            "sample_size": len(recent),
        },
        "ticker_summary": list(ticker_latest.values()),
        "posts": posts,
    }


def render_jdb_feed_markdown(payload: dict[str, Any]) -> str:
    ov = payload.get("overall_sentiment") or {}
    lines = [
        f"# @{payload['config']['handle']} X/Twitter Monitor & Engine Comparison",
        "",
        f"*Source: `{payload['config']['active_source']}` | Overall Sentiment (last {ov.get('sample_size', 0)} posts): **`{ov.get('label', 'N/A')}`** (`{ov.get('avg_score', 0):+.1f}`) | Tracked Posts: `{payload.get('post_count', 0)}`*",
        "",
        "## Latest Ticker Comparisons (JDB vs. Options Lab Engine)",
        "",
        "| Ticker | Change | JDB Stance & Levels | Options Lab Engine | Verdict | Tracked |",
        "| :--- | :--- | :--- | :--- | :---: | :---: |",
    ]
    rows = payload.get("ticker_summary") or []
    if not rows:
        lines.append("| — | — | No ticker posts ingested yet | — | — | — |")
    for r in rows:
        lv = r.get("jdb_levels") or {}
        lv_bits = [f"{k.upper()} {lv[k]}" for k in ("entry", "stop", "target") if lv.get(k)]
        jdb_cell = f"**{r['jdb_direction']}** ({r.get('jdb_sentiment')})" + (f" · {', '.join(lv_bits)}" if lv_bits else "")
        eng_cell = f"**{r['engine_primary']}** (`{r['engine_close']} {r['engine_ccy']}`) · {r.get('engine_summary', '')[:90]}"
        lines.append(
            f"| **{r['symbol']}** | `{r['change_type']}` | {jdb_cell} | {eng_cell} | **`{r['verdict']}`** | {'Yes' if r.get('in_watchlist') else 'No'} |"
        )
    return "\n".join(lines) + "\n"
