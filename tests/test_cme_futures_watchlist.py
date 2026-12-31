import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from options_lab.app.db import SignalDB  # noqa: E402
from options_lab.app.discovery import (  # noqa: E402
    analyze_single_ticker,
    infer_exchange_and_currency,
    list_universe_packs,
    validate_symbol,
)
from options_lab.app.events import (  # noqa: E402
    evaluate_signal_event_risk,
    fetch_next_earnings_status,
    get_cached_earnings_status,
)
from options_lab.app.journal import _is_equity_beta_category  # noqa: E402
from options_lab.app.market_feed import LiveQuote  # noqa: E402
from options_lab.app.sync import _extract_fill_defaults, _format_exec_summary, sync_armed_setups  # noqa: E402
from options_lab.app.valuation import compute_signal_max_return  # noqa: E402
from options_lab.app.visualizer import build_signal_chart_payload  # noqa: E402
from options_lab.app.watcher import evaluate_fast_tick  # noqa: E402
from options_lab.core.data import Bar, save_csv_bars  # noqa: E402
from options_lab.core.instruments import (  # noqa: E402
    CME_FUTURES_SPECS,
    build_futures_proposal,
    is_direct_future_symbol,
    round_market_price,
    select_most_efficient_instrument,
)
from options_lab.strategies.jdb.advisor import (  # noqa: E402
    AdvisorConfig,
    _build_execution_proposals,
    analyze_macro_regime,
)
from options_lab.strategies.jdb.portfolio import load_watchlist_metadata  # noqa: E402


class _FutCfg:
    futures_max_margin_pct: float = 0.30


def _make_daily_bars(n: int = 400, start_px: float = 1.05, drift: float = 0.0004) -> list[Bar]:
    bars: list[Bar] = []
    px = start_px
    cur = dt.date(2024, 1, 2)
    while len(bars) < n:
        if cur.weekday() < 5:
            px *= 1.0 + drift
            bars.append(Bar(cur, px * 0.998, px * 1.005, px * 0.995, px))
        cur += dt.timedelta(days=1)
    return bars


class TestCMEFuturesWatchlist(unittest.TestCase):
    def test_cme_futures_watchlist_and_specs_integrity(self) -> None:
        wl_path = ROOT / "config" / "watchlists" / "cme_futures.json"
        syms, cats = load_watchlist_metadata(wl_path)
        self.assertEqual(len(syms), 17)
        self.assertEqual(len(set(syms)), 17)
        for sym in syms:
            self.assertTrue(is_direct_future_symbol(sym))
            self.assertEqual(validate_symbol(sym), sym)
            self.assertIn(sym, CME_FUTURES_SPECS)
            self.assertEqual(CME_FUTURES_SPECS[sym]["price_mult"], 1.0)
            self.assertTrue(cats[sym].startswith("Futures_"))

        packs = {p["id"]: p for p in list_universe_packs(ROOT)}
        self.assertIn("cme_futures", packs)
        self.assertEqual(packs["cme_futures"]["count"], 17)
        self.assertGreaterEqual(packs["global_all"]["count"], 200)

    def test_futures_proposals_preserve_fx_energy_metals_agri_and_crypto_precision(self) -> None:
        cfg = _FutCfg()
        # FX (6E=F): 4-decimal precision & exact $12,500/pt M6E sizing
        fx = build_futures_proposal("6E=F", "long", 1.0603, 1.0350, 1.2000, 17_000.0, 510.0, cfg)
        self.assertTrue(fx["supported"])
        self.assertTrue(fx["fits_1r"])
        self.assertEqual(fx["micro_symbol"], "M6E")
        self.assertEqual(fx["micro_contracts"], 1)
        self.assertEqual(fx["fut_entry"], 1.0603)
        self.assertIn("1.0603", fx["summary"])
        self.assertAlmostEqual(fx["risk_per_micro_usd"], 316.0, delta=2.0)

        # Crude Oil (CL=F): MCL $100/pt fits 1x on $510 1R
        oil = build_futures_proposal("CL=F", "short", 80.50, 84.00, 62.00, 17_000.0, 510.0, cfg)
        self.assertTrue(oil["fits_1r"])
        self.assertEqual(oil["micro_symbol"], "MCL")
        self.assertEqual(oil["micro_contracts"], 1)
        self.assertAlmostEqual(oil["actual_risk_usd"], 350.0, delta=1.0)

        # Silver (SI=F) wide stop > 1R: never recommends EU Option Spread
        ag = build_futures_proposal("SI=F", "short", 42.80, 46.00, 25.00, 17_000.0, 510.0, cfg)
        self.assertTrue(ag["supported"])
        self.assertFalse(ag["fits_1r"])
        self.assertEqual(ag["micro_contracts"], 0)
        self.assertNotIn("Option Spread", ag["summary"])

        # Corn (ZC=F) & Bitcoin (BTC=F)
        corn = build_futures_proposal("ZC=F", "long", 442.75, 420.00, 580.00, 17_000.0, 510.0, cfg)
        self.assertTrue(corn["fits_1r"])
        self.assertEqual(corn["micro_symbol"], "XC")
        self.assertEqual(corn["micro_contracts"], 2)

        btc = build_futures_proposal("BTC=F", "long", 51120.0, 48000.0, 72000.0, 17_000.0, 510.0, cfg)
        self.assertTrue(btc["fits_1r"])
        self.assertEqual(btc["micro_symbol"], "MBT")
        self.assertEqual(btc["micro_contracts"], 1)

    def test_direct_future_execution_never_fabricates_equity_option_spreads(self) -> None:
        acfg = AdvisorConfig(account_size=17_000.0, risk_per_trade=0.03, instrument_mode="both")
        # Fitting 1R future (CL=F)
        props_ok = _build_execution_proposals("CL=F", "short", 80.50, 84.00, 62.00, 0.30, acfg)
        self.assertEqual(props_ok["option_spread"], {})
        self.assertEqual(props_ok["jdb_original_proposal"], {})
        self.assertTrue(props_ok["futures_proposal"]["fits_1r"])
        for mode in ("both", "options", "auto", "mes", "emini", "jdb_original"):
            fill = _extract_fill_defaults(props_ok, mode, 510.0)
            self.assertEqual(fill["recommended_instrument"], "cme_micro_future")
            self.assertEqual(fill["recommended_qty"], 1)
            summary = _format_exec_summary(props_ok, mode, 510.0)
            self.assertIn("MCL", summary)
            self.assertNotIn("Opts:", summary)

        # Oversized (>1R) direct future (SI=F) still resolves to cme_micro_future (0x), never option_spread
        props_big = _build_execution_proposals("SI=F", "short", 42.80, 46.00, 25.00, 0.35, acfg)
        best = select_most_efficient_instrument(props_big, default_1r_usd=510.0)
        self.assertEqual(best["best_instrument"], "cme_micro_future")
        self.assertEqual(best["qty"], 0)
        fill_big = _extract_fill_defaults(props_big, "both", 510.0)
        self.assertEqual(fill_big["recommended_instrument"], "cme_micro_future")
        self.assertEqual(fill_big["recommended_qty"], 0)

    def test_futures_skip_earnings_and_classify_equity_beta_cleanly(self) -> None:
        self.assertEqual(fetch_next_earnings_status("CL=F")["status"], "not_applicable")
        self.assertEqual(get_cached_earnings_status(None, "6E=F", allow_network=False)["status"], "not_applicable")
        ev = evaluate_signal_event_risk("GC=F", "jdb", earnings_status="unknown")
        self.assertFalse(ev["has_warning"])

        for non_eq in ("Futures_Metals", "Futures_Energy", "Futures_FX", "Futures_Rates", "Futures_Agri", "Futures_Crypto"):
            self.assertFalse(_is_equity_beta_category(non_eq), f"{non_eq} should be non-equity")
        self.assertTrue(_is_equity_beta_category("Futures_Indices"))

    def test_macro_breadth_excludes_direct_futures(self) -> None:
        bars_bull = _make_daily_bars(n=250, start_px=100.0, drift=0.002)
        bars_bear = _make_daily_bars(n=250, start_px=100.0, drift=-0.002)
        macro = analyze_macro_regime(
            {"QQQ": bars_bull, "CL=F": bars_bear, "NG=F": bars_bear},
            {"QQQ": "US_Indices", "CL=F": "Futures_Energy", "NG=F": "Futures_Energy"},
            AdvisorConfig(),
        )
        self.assertEqual(macro["warm_tickers"], 1)
        self.assertEqual(macro["pct_above_weekly_ema20"], 100.0)

    def test_sync_merges_all_17_cme_futures_alongside_jdb_50(self) -> None:
        captured_tickers: list[str] = []

        def _fake_fetch(tickers: list[str], *_args: object, **_kwargs: object) -> tuple[dict[str, list[Bar]], dict[str, str]]:
            if not captured_tickers:
                captured_tickers.extend(tickers)
            return {}, {}

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            db = SignalDB(t / "signals.db")
            pos_path = t / "positions.json"
            pos_path.write_text("[]", encoding="utf-8")
            with (
                mock.patch("options_lab.app.sync.fetch_watchlist_bars", side_effect=_fake_fetch),
                mock.patch("options_lab.app.sync._load_timeflies_series", return_value={}),
                mock.patch("options_lab.app.sync.build_strategy_board", return_value={}),
            ):
                sync_armed_setups(
                    db,
                    "small_20k",
                    ROOT / "config" / "profiles.json",
                    t / "cache",
                    pos_path,
                    profile_override={
                        "name": "test_fut_merge",
                        "strategy_mode": "jdb_only",
                        "enable_mean_reversion": False,
                        "account": 20_000.0,
                        "jdb_risk": 0.03,
                        "jdb_instrument": "both",
                        "jdb_watchlist": str(ROOT / "config" / "watchlists" / "jdb_50.json"),
                    },
                )
        # All 17 CME futures (including ES=F, NQ=F, RTY=F, YM=F) are merged alongside jdb_50
        for expected in (
            "ES=F", "NQ=F", "RTY=F", "YM=F",
            "GC=F", "SI=F", "HG=F", "CL=F", "NG=F",
            "6E=F", "6B=F", "ZN=F", "ZB=F", "ZC=F", "ZW=F", "ZS=F", "BTC=F",
        ):
            self.assertIn(expected, captured_tickers)

    def test_discovery_and_chart_payload_handle_direct_futures_and_fx_precision(self) -> None:
        exch = infer_exchange_and_currency("6E=F")
        self.assertEqual(exch["exchange"], "CME Futures")
        self.assertEqual(exch["display_ccy"], "USD")
        self.assertEqual(round_market_price(1.06034), 1.0603)
        self.assertEqual(round_market_price(0.00624), 0.00624)

        bars = _make_daily_bars(n=450, start_px=1.02, drift=0.0005)
        item = analyze_single_ticker("6E=F", bars, category="Futures_FX", account_size=20_000.0, risk_pct=0.02)
        self.assertEqual(item["exchange"], "CME Futures")
        self.assertGreater(item["close"], 1.0)
        if item["primary_opportunity"] != "MONITOR":
            self.assertIn("M6E", item["execution_ticket"])

        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp)
            save_csv_bars(cdir / "6E_F_15y_1d.csv", bars)
            sig = {
                "signal_key": "test:jdb:6E=F:W:1.0603:T2",
                "sleeve": "jdb",
                "symbol": "6E=F",
                "timeframe": "W",
                "tier": "TIER2",
                "setup_type": "C2_FIB50_SHORT",
                "direction": "short",
                "state": "ARMED",
                "trigger_price": 1.1525,
                "stop_price": 1.1785,
                "k1_price": 1.1125,
                "target_price": 1.0325,
                "last_price": 1.1325,
                "distance_pct": 1.77,
                "execution_summary": "SELL 1x M6E",
                "wait_note": "FX test",
                "payload": {"default_risk_usd": 510.0},
            }
            chart = build_signal_chart_payload(sig, cdir)
            self.assertEqual(chart["spread_suggestions"], [])
            self.assertEqual(chart["levels"]["trigger"], 1.1525)
            self.assertEqual(chart["levels"]["stop"], 1.1785)

    def test_account_1r_vs_trade_rr_and_live_futures_stop_risk_guard(self) -> None:
        # 1. Oversized 1x spread (DIA): separates Trade R/R (3.4x) from Account-1R units (-2.45R -> +8.3R on $510 1R)
        dia_mr = compute_signal_max_return(
            {
                "sleeve": "jdb",
                "symbol": "DIA",
                "direction": "short",
                "trigger_price": 510.67,
                "last_price": 504.08,
                "stop_price": 523.26,
                "target_price": 412.18,
                "payload": {
                    "recommended_instrument": "option_spread",
                    "recommended_qty": 1,
                    "recommended_bp_usd": 1247.0,
                    "recommended_risk_usd": 1247.0,
                    "recommended_max_profit_usd": 4252.0,
                },
            },
            default_jdb_1r_usd=510.0,
            account_usd=20_000.0,
        )
        self.assertEqual(dia_mr["trade_rr"], 3.4)
        self.assertEqual(dia_mr["max_r"], 8.3)
        self.assertEqual(dia_mr["risk_in_1r"], 2.45)
        self.assertTrue(dia_mr["exceeds_1r"])

        # 2. Live 1x MES stop risk catches price drift away from stop (7364.75 vs 7592.05 = $1,136.50 = 2.23R)
        es_mr = compute_signal_max_return(
            {
                "sleeve": "jdb",
                "symbol": "ES=F",
                "direction": "short",
                "tier": "TIER1",
                "trigger_price": 7397.75,
                "last_price": 7364.75,
                "stop_price": 7592.05,
                "target_price": 5848.73,
                "payload": {
                    "recommended_instrument": "cme_micro_future",
                    "recommended_qty": 1,
                    "recommended_bp_usd": 1500.0,
                    "recommended_risk_usd": 489.0,
                    "recommended_max_profit_usd": 8225.0,
                },
            },
            default_jdb_1r_usd=510.0,
            account_usd=20_000.0,
        )
        self.assertEqual(es_mr["live_fut_micro"], "MES")
        self.assertEqual(es_mr["live_fut_risk_1x_usd"], 1136.5)
        self.assertEqual(es_mr["live_fut_risk_in_1r"], 2.23)
        self.assertTrue(es_mr["live_fut_exceeds_1r"])
        self.assertEqual(es_mr["live_fut_notional_usd"], 36824.0)

        # 3. Fast Clock watcher blocks ENTRY_SIGNAL -> BLOCKED_RISK when live 1x MES stop > 1R, allows when inside 1R
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            db = SignalDB(t / "signals.db")
            pos_path = t / "positions.json"
            pos_path.write_text("[]", encoding="utf-8")
            db.set_meta("capital_summary_json", '{"jdb_max_open_risk_usd": 1700.0, "jdb_1r_usd": 510.0}')
            key = "small_20k:jdb:ES=F:W:2026-12-04:T1_C2_FIB50_SHORT"
            db.upsert_armed_signal(
                {
                    "signal_key": key,
                    "profile": "small_20k",
                    "sleeve": "jdb",
                    "symbol": "ES=F",
                    "category": "Futures_Indices",
                    "timeframe": "W",
                    "setup_type": "C2_FIB50_SHORT",
                    "direction": "short",
                    "tier": "TIER1",
                    "score": 88,
                    "trigger_price": 7397.75,
                    "stop_price": 7592.05,
                    "target_price": 5848.73,
                    "k1_price": 6945.74,
                    "last_price": 7494.25,
                    "distance_pct": 0.0,
                    "state": "ARMED",
                    "execution_summary": "SELL 1x MES",
                    "wait_note": "Tier 1",
                    "payload": {
                        "min_rr": 5.0,
                        "default_risk_usd": 510.0,
                        "recommended_instrument": "cme_micro_future",
                        "recommended_qty": 1,
                        "recommended_bp_usd": 1500.0,
                        "recommended_risk_usd": 489.0,
                    },
                }
            )
            q_far = {"ES=F": LiveQuote("ES=F", 7364.75, 7380.0, 7350.0, 7391.5, -0.36, "REGULAR", "2026-12-31T15:00:00+00:00")}
            evaluate_fast_tick(db, "small_20k", q_far, pos_path)
            sig_far = db.get_signal(key)
            assert sig_far is not None
            self.assertEqual(sig_far["state"], "BLOCKED_RISK")

            q_near = {"ES=F": LiveQuote("ES=F", 7494.0, 7500.0, 7480.0, 7391.5, 1.39, "REGULAR", "2026-12-31T15:05:00+00:00")}
            evaluate_fast_tick(db, "small_20k", q_near, pos_path)
            sig_near = db.get_signal(key)
            assert sig_near is not None
            self.assertEqual(sig_near["state"], "ENTRY_SIGNAL")


if __name__ == "__main__":
    unittest.main()
