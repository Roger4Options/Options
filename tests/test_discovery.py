"""Unit tests for the Global Multi-Strategy Opportunity Discovery Engine."""

from __future__ import annotations

import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from options_lab.app.discovery import (  # noqa: E402
    add_custom_ticker,
    analyze_single_ticker,
    detect_secular_opportunity,
    infer_exchange_and_currency,
    list_universe_packs,
    load_custom_tickers,
    remove_custom_ticker,
    validate_symbol,
)
from options_lab.core.data import Bar  # noqa: E402


def _make_secular_leader_daily_bars(n: int = 1200, start_px: float = 150.0, pullback_end: bool = False) -> list[Bar]:
    """Build a multi-year Rolls-Royce-style secular bull compounder (in GBp pence)."""
    start = dt.date(2022, 1, 3)
    bars: list[Bar] = []
    px = start_px
    for i in range(n):
        d = start + dt.timedelta(days=i)
        if d.weekday() >= 5:
            continue
        if pullback_end and i >= n - 18:
            px *= 0.994  # Controlled pullback into rising W-EMA20
        else:
            px *= 1.0018
        bars.append(Bar(d, px * 0.995, px * 1.01, px * 0.99, px))
    return bars


class TestGlobalDiscovery(unittest.TestCase):
    def test_universe_packs_exist_and_include_rolls_royce(self) -> None:
        packs = {p["id"]: p for p in list_universe_packs(ROOT)}
        self.assertIn("global_all", packs)
        self.assertIn("eu_uk_leaders", packs)
        self.assertIn("us_growth_leaders", packs)
        self.assertGreaterEqual(packs["global_all"]["count"], 180)
        eu_text = (ROOT / "config/watchlists/eu_uk_leaders.json").read_text(encoding="utf-8")
        self.assertIn('"RR.L"', eu_text)
        self.assertIn('"RHM.DE"', eu_text)

    def test_exchange_and_currency_pence_conversion_for_lse(self) -> None:
        lse = infer_exchange_and_currency("RR.L")
        self.assertEqual(lse["quote_ccy"], "GBp")
        self.assertEqual(lse["display_ccy"], "GBP")
        self.assertEqual(lse["price_divisor"], 100.0)
        self.assertTrue(lse["linear_shares_preferred"])

        xetra = infer_exchange_and_currency("RHM.DE")
        self.assertEqual(xetra["display_ccy"], "EUR")
        self.assertTrue(xetra["linear_shares_preferred"])

        us = infer_exchange_and_currency("GEV")
        self.assertEqual(us["display_ccy"], "USD")
        self.assertFalse(us["linear_shares_preferred"])

    def test_secular_breakout_and_analyze_single_ticker_rolls_royce(self) -> None:
        daily = _make_secular_leader_daily_bars(n=1200, start_px=150.0, pullback_end=False)
        item = analyze_single_ticker("RR.L", daily, category="EU_Aerospace_Defense", account_size=20_000.0, risk_pct=0.02)
        self.assertEqual(item["symbol"], "RR.L")
        self.assertEqual(item["display_ccy"], "GBP")
        self.assertAlmostEqual(item["close_display"], item["close"] / 100.0, places=2)
        self.assertEqual(item["primary_opportunity"], "SECULAR_BREAKOUT_LONG")
        self.assertGreaterEqual(item["score"], 75)
        self.assertGreater(item["shares_1r"], 0)
        self.assertIn("GBP", item["execution_ticket"])

    def test_custom_watchlist_crud_and_symbol_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "custom_tickers.json"
            items = add_custom_ticker(p, "rr.l", category="EU_Aerospace", notes="Rolls-Royce")
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["symbol"], "RR.L")
            self.assertEqual(len(load_custom_tickers(p)), 1)
            after = remove_custom_ticker(p, "RR.L")
            self.assertEqual(len(after), 0)

        for bad in ("../bad", "RR L", "A;whoami", ""):
            with self.assertRaises(ValueError):
                validate_symbol(bad)


if __name__ == "__main__":
    unittest.main()
