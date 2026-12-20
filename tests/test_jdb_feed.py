"""Unit & security tests for the @JDB_trading X/Twitter Monitor & Engine Comparator."""

from __future__ import annotations

import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from options_lab.app.discovery import load_custom_tickers
from options_lab.app.jdb_feed import (
    build_jdb_feed_payload,
    detect_ticker_change,
    ingest_jdb_post,
    parse_jdb_post,
    parse_rss_or_atom,
    public_social_config,
    render_jdb_feed_markdown,
    save_social_config,
    validate_handle,
    validate_https_url,
)
from options_lab.strategies.jdb.backtest import Bar


def _make_uptrend_bars(days: int = 420) -> list[Bar]:
    bars: list[Bar] = []
    d0 = dt.date(2025, 1, 2)
    px = 50.0
    for i in range(days):
        d = d0 + dt.timedelta(days=i)
        if d.weekday() >= 5:
            continue
        px *= 1.0022
        bars.append(Bar(date=d, open=px * 0.995, high=px * 1.01, low=px * 0.99, close=px))
    return bars


class TestJdbFeedMonitor(unittest.TestCase):
    def test_parser_extracts_tickers_sentiment_levels_and_avoids_stopwords(self) -> None:
        text = (
            "$PLTR broke W-EMA20 after parabolic run. Watching 50% fib bounce @ 165, "
            "SL 180, target MA200 110, K1 138. Bear put spread 5.5x R/R. Low cost risk."
        )
        parsed = parse_jdb_post(text, known_tickers={"PLTR", "COST", "LOW", "NVDA"})
        self.assertEqual(parsed["tickers"], ["PLTR"])
        self.assertEqual(parsed["direction"], "SHORT")
        self.assertIn(parsed["sentiment"], ("BEARISH", "LEANING_BEARISH"))
        self.assertEqual(parsed["post_kind"], "NEW_PROPOSAL")
        self.assertEqual(parsed["levels"]["entry"], 165.0)
        self.assertEqual(parsed["levels"]["stop"], 180.0)
        self.assertEqual(parsed["levels"]["target"], 110.0)
        self.assertEqual(parsed["levels"]["k1"], 138.0)
        self.assertEqual(parsed["levels"]["rr"], 5.5)
        self.assertTrue(any("50% Fib" in h for h in parsed["setup_hints"]))

    def test_change_detection_tracks_new_level_update_flip_and_trim(self) -> None:
        p1 = parse_jdb_post("Going long $RR.L breakout @ 14.20, SL 12.50, target 22.00")
        c1 = detect_ticker_change("RR.L", p1, [])
        self.assertEqual(c1["change_type"], "NEW_TICKER")

        prior1 = [{"tickers": ["RR.L"], "direction": "LONG", "levels": p1["levels"], "posted_at": "2026-12-10"}]
        p2 = parse_jdb_post("Update $RR.L raising stop SL 13.40, target 24.00, still long")
        c2 = detect_ticker_change("RR.L", p2, prior1)
        self.assertEqual(c2["change_type"], "LEVEL_UPDATE")

        p3 = parse_jdb_post("Bearish breakdown on $RR.L now short puts below EMA20")
        c3 = detect_ticker_change("RR.L", p3, prior1)
        self.assertEqual(c3["change_type"], "DIRECTION_FLIP")

        p4 = parse_jdb_post("Trimmed $RR.L and taking profit here after big move")
        c4 = detect_ticker_change("RR.L", p4, prior1)
        self.assertEqual(c4["change_type"], "EXIT_OR_TRIM")

    def test_rss_parsing_and_security_validation(self) -> None:
        xml_sample = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>@JDB_trading</title>
          <item>
            <title>$NVDA update</title>
            <description><![CDATA[Bullish reclaim on $NVDA above EMA20, long calls target 220]]></description>
            <link>https://x.com/JDB_trading/status/123456</link>
            <pubDate>Sun, 20 Dec 2026 12:00:00 GMT</pubDate>
          </item>
        </channel></rss>"""
        items = parse_rss_or_atom(xml_sample, handle="JDB_trading")
        self.assertEqual(len(items), 1)
        self.assertIn("$NVDA", items[0]["text"])
        self.assertEqual(items[0]["url"], "https://x.com/JDB_trading/status/123456")

        with self.assertRaises(ValueError):
            validate_https_url("http://insecure.example/feed.xml")
        with self.assertRaises(ValueError):
            validate_https_url("https://127.0.0.1/secret")
        with self.assertRaises(ValueError):
            validate_handle("bad handle; rm -rf")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pub = save_social_config(
                root,
                {
                    "handle": "@JDB_trading",
                    "rss_feed_url": "https://rss.app/feeds/jdb.xml",
                    "x_bearer_token": "SUPER_SECRET_TOKEN_XYZ",
                    "auto_add_to_watchlist": True,
                },
            )
            self.assertEqual(pub["handle"], "JDB_trading")
            self.assertTrue(pub["has_x_token"])
            self.assertNotIn("x_bearer_token", pub)
            self.assertEqual(pub["active_source"], "X API v2")
            self.assertNotIn("SUPER_SECRET_TOKEN_XYZ", str(public_social_config({"x_bearer_token": "SUPER_SECRET_TOKEN_XYZ"})))

    def test_ingest_compares_against_engine_and_adds_to_watchlist(self) -> None:
        bars = _make_uptrend_bars(420)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch("options_lab.app.jdb_feed.load_or_fetch_yahoo_bars", return_value=bars):
                rec = ingest_jdb_post(
                    root,
                    "Going long $GEV secular breakout near 52w high @ 110, SL 95, target 160",
                    url="https://x.com/JDB_trading/status/999",
                    auto_add_watchlist=True,
                )
            self.assertEqual(rec["tickers"], ["GEV"])
            self.assertEqual(rec["auto_added"], ["GEV"])
            self.assertEqual(len(rec["comparisons"]), 1)
            cmp_row = rec["comparisons"][0]
            self.assertEqual(cmp_row["symbol"], "GEV")
            self.assertTrue(cmp_row["in_watchlist"])
            self.assertEqual(cmp_row["verdict"], "ALIGNED")

            wl = load_custom_tickers(root / "data" / "custom_tickers.json")
            self.assertEqual([x["symbol"] for x in wl], ["GEV"])

            payload = build_jdb_feed_payload(root)
            self.assertEqual(payload["post_count"], 1)
            self.assertEqual(payload["overall_sentiment"]["label"], "BULLISH")
            md = render_jdb_feed_markdown(payload)
            self.assertIn("GEV", md)
            self.assertIn("ALIGNED", md)


if __name__ == "__main__":
    unittest.main()
