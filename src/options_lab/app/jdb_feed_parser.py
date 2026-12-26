"""
Pure NLP & XML/RSS/Atom Parser for @JDB_trading X/Twitter posts.

Extracted from `jdb_feed.py` so stateless parsing (ticker extraction, sentiment scoring,
setup hint classification, level extraction, change detection, and depth-guarded RSS/Atom
XML parsing) stays cleanly decoupled from storage, network fetching, and engine comparison.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import html
import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from typing import Any

from options_lab.app.discovery import validate_symbol
from options_lab.core.types import ParsedJdbPostDict, RssPostItemDict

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
_SETUP_HINT_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("C2 · 50% Fib Retracement", ("50% fib", "50%", "61.8%", "golden pocket", "retracement", "dead cat", "c2")),
    ("C1 · Dominant MA Structure", ("dominant ma", "ema20", "ema 20", "w-ema20", "sma50", "ma200", "200ma", "c1")),
    ("C3 · Bollinger Band", ("bollinger", "lower band", "upper band", "bb(", "c3")),
    ("C4 · RSI Divergence", ("divergence", "rsi div", "c4")),
    ("Cake + Cherry Ladder", ("cake", "cherry", "ladder", "k1", "k2", "k3")),
    ("Options Execution", ("vertical", "spread", "put spread", "call spread", "puts", "calls")),
)


def validate_handle(handle: str) -> str:
    h = str(handle or "").strip().lstrip("@")
    if not _HANDLE_RE.match(h):
        raise ValueError(f"Invalid X/Twitter handle: {handle!r}")
    return h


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


def _extract_post_tickers(clean: str, known_tickers: set[str] | None) -> list[str]:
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
            if tok not in seen and tok not in _STOP_WORDS and tok in known_tickers:
                seen.add(tok)
                tickers.append(tok)
    return tickers[:8]


def _score_post_sentiment(low: str) -> tuple[str, int, str]:
    """Return (sentiment_label, net_score, direction)."""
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
    return sentiment, net, direction


def _extract_post_levels(clean: str, low: str) -> dict[str, float | None]:
    num_pat = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    entry_px = _extract_level(clean, [rf"(?:entry|enter|trigger|limit|bounce|at|@)\s*(?:around|near|~|:|=)?\s*\$?{num_pat}"])
    stop_px = _extract_level(clean, [rf"(?:\bsl\b|stop[\s-]*loss|\bstop\b|invalidation)\s*(?:at|@|near|~|:|=)?\s*\$?{num_pat}"])
    target_px = _extract_level(clean, [rf"(?:target|tgt|tp|ma200|200\s*ma)\s*(?:at|@|near|~|:|=)?\s*\$?{num_pat}"])
    k1_px = _extract_level(clean, [rf"\bk1\b\s*(?:at|@|near|~|:|=)?\s*\$?{num_pat}"])
    rr_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:x\s*r/r|r/r|x\s*rr|:1\s*r/r)", low)
    rr_val = round(float(rr_match.group(1)), 1) if rr_match else None
    return {"entry": entry_px, "stop": stop_px, "target": target_px, "k1": k1_px, "rr": rr_val}


def parse_jdb_post(text: str, known_tickers: set[str] | None = None) -> ParsedJdbPostDict:
    """Parse a @JDB_trading post for tickers, sentiment, direction, setup hints, and numeric levels."""
    clean = re.sub(r"\s+", " ", html.unescape(_HTML_TAG_RE.sub(" ", str(text or "")))).strip()
    low = clean.lower()

    tickers = _extract_post_tickers(clean, known_tickers)
    sentiment, net, direction = _score_post_sentiment(low)

    if any(w in low for w in _EXIT_TERMS) and tickers:
        post_kind = "EXIT_OR_TRIM"
    elif any(w in low for w in _UPDATE_TERMS) and tickers:
        post_kind = "POSITION_UPDATE"
    elif tickers and (
        direction in ("LONG", "SHORT")
        or any(w in low for w in ("entry", "trigger", "target", "sl ", "stop", "fib", "ema", "sma", "ladder", "spread"))
    ):
        post_kind = "NEW_PROPOSAL"
    else:
        post_kind = "MACRO_COMMENTARY"

    setup_hints = [label for label, terms in _SETUP_HINT_RULES if any(w in low for w in terms)]
    levels = _extract_post_levels(clean, low)

    return {
        "clean_text": clean,
        "tickers": tickers,
        "sentiment": sentiment,
        "sentiment_score": net,
        "direction": direction,
        "post_kind": post_kind,
        "setup_hints": setup_hints,
        "levels": levels,
    }


def detect_ticker_change(
    symbol: str,
    parsed: ParsedJdbPostDict | Mapping[str, Any],
    prior_posts: Sequence[Mapping[str, Any]],
) -> dict[str, str]:
    """Compare JDB's latest mention of `symbol` against his most recent previous post on `symbol`."""
    prev_post = next((p for p in prior_posts if symbol in (p.get("tickers") or [])), None)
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
    diffs = [
        f"{lbl} {prev_lv[k]} -> {cur_lv[k]}"
        for k, lbl in (("entry", "Entry"), ("stop", "SL"), ("target", "Target"))
        if cur_lv.get(k) and prev_lv.get(k) and cur_lv[k] != prev_lv[k]
    ]
    if diffs:
        return {"change_type": "LEVEL_UPDATE", "change_note": "Levels updated: " + ", ".join(diffs)}

    if parsed.get("post_kind") == "POSITION_UPDATE":
        return {"change_type": "POSITION_UPDATE", "change_note": f"Follow-up management update ({cur_dir})"}
    return {"change_type": "REITERATED", "change_note": f"Reiterated {cur_dir} stance (prev {prev_post.get('posted_at', '')[:10]})"}


def parse_rss_or_atom(xml_text: str, handle: str = "JDB_trading") -> list[RssPostItemDict]:
    """Parse standard RSS 2.0 or Atom XML feed into normalized posts (DTD/entity & depth guarded)."""
    if len(xml_text) > 2 * 1024 * 1024:
        raise ValueError("RSS/Atom XML feed exceeds 2 MB safety limit.")
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", xml_text, flags=re.IGNORECASE):
        raise ValueError("Rejected XML feed containing DOCTYPE/ENTITY declarations.")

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

    def _local(tag: str) -> str:
        return tag.rsplit("}", 1)[-1].lower()

    items: list[RssPostItemDict] = []
    for elem in root.iter():
        if _local(elem.tag) not in ("item", "entry"):
            continue
        title = desc = link = pub = guid = ""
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
