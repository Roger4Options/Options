"""Comprehensive money-math & valuation edge-case tests targeting >=95% coverage on metrics, valuation, and journal."""

from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from options_lab.app.journal import (  # noqa: E402
    _is_equity_beta_category,
    compute_directional_exposure,
    compute_portfolio_analytics,
)
from options_lab.app.market_feed import LiveQuote  # noqa: E402
from options_lab.app.valuation import (  # noqa: E402
    _compute_open_dte,
    _days_since,
    _estimate_open_max_potential,
    _estimate_open_unrealized,
    _evaluate_quick_tp_50,
    compute_signal_max_return,
    compute_signal_simulated_pnl,
)
from options_lab.core.metrics import (  # noqa: E402
    compute_equity_sharpe,
    compute_max_drawdown_pct,
    compute_profit_factor,
    summarize_trade_stats,
)
from options_lab.portfolio.positions import Position, PositionSpec, add_position_spec  # noqa: E402


def _q(sym: str, price: float) -> LiveQuote:
    return LiveQuote(sym, price, price * 1.01, price * 0.99, price, 0.0, "REGULAR", "2026-12-25T15:00:00")


class TestMoneyMathCoverage(unittest.TestCase):
    def test_core_metrics_complete_edge_cases(self) -> None:
        self.assertEqual(compute_max_drawdown_pct([]), 0.0)
        self.assertEqual(compute_max_drawdown_pct([100.0, 120.0, 90.0, 110.0]), 25.0)

        self.assertEqual(compute_profit_factor([]), 0.0)
        self.assertEqual(compute_profit_factor([100.0, 50.0]), 99.9)
        self.assertIsNone(compute_profit_factor([100.0], cap_when_no_losses=None))
        self.assertEqual(compute_profit_factor([300.0, -100.0, 0.0]), 3.0)

        # Sharpe: too short, zero-prev, flat series, valid varying series
        self.assertEqual(compute_equity_sharpe([100.0] * 5), 0.0)
        self.assertEqual(compute_equity_sharpe([0.0] * 12), 0.0)
        self.assertEqual(compute_equity_sharpe([100.0] * 15), 0.0)
        eq_up = [100.0 + i * 1.5 + (0.4 if i % 2 == 0 else -0.1) for i in range(25)]
        self.assertGreater(compute_equity_sharpe(eq_up), 0.0)

        # summarize_trade_stats: normal + wipeout + zero-start
        st = summarize_trade_stats(
            [200.0, -100.0, 0.0, 300.0],
            start_equity=10_000.0,
            end_equity=10_400.0,
            max_dd_pct=3.25,
            start_date=dt.date(2025, 1, 1),
            end_date=dt.date(2026, 1, 1),
        )
        self.assertEqual(st["wins"], 2)
        self.assertEqual(st["losses"], 1)
        self.assertEqual(st["breakevens"], 1)
        self.assertEqual(st["profit_factor"], 5.0)
        self.assertGreater(st["cagr_pct"], 0.0)

        st_wipe = summarize_trade_stats(
            [-10_000.0], 10_000.0, 0.0, 100.0, dt.date(2025, 1, 1), dt.date(2026, 1, 1)
        )
        self.assertEqual(st_wipe["cagr_pct"], -100.0)

    def test_valuation_signals_linear_missing_prices_and_track_geometry(self) -> None:
        # Linear shares max return (including LSE .L GBp conversion)
        sig_sh = {
            "sleeve": "jdb",
            "symbol": "AAPL",
            "direction": "long",
            "trigger_price": 200.0,
            "last_price": 205.0,
            "stop_price": 190.0,
            "k1_price": 225.0,
            "target_price": 260.0,
            "payload": {"recommended_instrument": "linear_shares", "recommended_qty": 10, "recommended_bp_usd": 2000.0, "recommended_risk_usd": 100.0},
        }
        mr = compute_signal_max_return(sig_sh, default_jdb_1r_usd=100.0, account_usd=20_000.0)
        self.assertEqual(mr["max_return_usd"], 600.0)
        self.assertIn("10 sh", mr["basis"])

        # Simulated PnL with K1 marker & negative move & missing live price
        sim_pos = compute_signal_simulated_pnl(sig_sh, default_jdb_1r_usd=100.0, max_return=mr)
        self.assertTrue(sim_pos["available"])
        self.assertIsNotNone(sim_pos["viz"]["k1_pos_pct"])

        sig_neg = dict(sig_sh, last_price=195.0, k1_price=0.0)
        sim_neg = compute_signal_simulated_pnl(sig_neg, default_jdb_1r_usd=100.0)
        self.assertLess(sim_neg["sim_pnl_usd"] or 0.0, 0.0)

        sig_no_px = dict(sig_sh, trigger_price=0.0, last_price=0.0)
        sim_none = compute_signal_simulated_pnl(sig_no_px)
        self.assertFalse(sim_none["available"])

        # Fallback track when stop/target missing
        sig_no_lvl = dict(sig_sh, stop_price=0.0, target_price=0.0)
        sim_flat = compute_signal_simulated_pnl(sig_no_lvl)
        self.assertEqual(sim_flat["viz"]["entry_pos_pct"], 18.0)

        # _days_since edge cases (None + invalid ISO)
        self.assertEqual(_days_since(None, dt.date(2026, 12, 25)), 0)
        self.assertEqual(_days_since("not-a-date", dt.date(2026, 12, 25)), 0)

    def test_valuation_open_positions_futures_options_dte_and_quick_tp(self) -> None:
        today = dt.date(2026, 12, 25)

        # Missing quote / entry price -> No live mark
        p_no_ep = Position("JDB-1", "jdb", "open", "SPY", "US_Indices", "option_spread", "long", 1, "2026-12-01", 500.0, 500.0, entry_price=None)
        self.assertIsNone(_estimate_open_unrealized(p_no_ep, None, today=today)["unrealized_pnl_usd"])

        # Unknown instrument fallback ("Spot +x% (mark in broker)")
        p_unk = Position("JDB-2", "jdb", "open", "XYZ", "Other", "custom_exotic", "long", 1, "2026-12-01", 500.0, 500.0, entry_price=100.0)
        mk_unk = _estimate_open_unrealized(p_unk, _q("XYZ", 105.0), today=today)
        self.assertIsNone(mk_unk["unrealized_pnl_usd"])
        self.assertIn("mark in broker", mk_unk["mark_note"])

        # Inverted target_price on option_spread triggers default k_short guard
        p_inv = Position("JDB-3", "jdb", "open", "SPY", "US_Indices", "option_spread", "long", 1, "2026-12-01", 500.0, 500.0, entry_price=500.0, target_price=450.0)
        mk_inv = _estimate_open_unrealized(p_inv, _q("SPY", 520.0), today=today)
        self.assertTrue(mk_inv["is_estimate"])

        # Option spread max potential: target width fallback when notes have no strikes
        p_sp_tgt = Position("JDB-4", "jdb", "open", "SPY", "US_Indices", "option_spread", "long", 1, "2026-12-01", 500.0, 500.0, entry_price=500.0, target_price=530.0, notes="no strikes")
        mp_sp = _estimate_open_max_potential(p_sp_tgt)
        self.assertEqual(mp_sp["max_potential_note"], "Target width est.")
        self.assertGreater(mp_sp["max_profit_usd"] or 0.0, 0.0)

        # CME Micro & E-Mini futures max potential + unrealized
        p_fut = Position("JDB-5", "jdb", "open", "SPY", "US_Indices", "cme_emini_future", "long", 1, "2026-12-01", 12_000.0, 1000.0, entry_price=500.0, target_price=520.0)
        mp_fut = _estimate_open_max_potential(p_fut)
        self.assertGreater(mp_fut["max_profit_usd"] or 0.0, 0.0)
        self.assertIn("To target", mp_fut["max_potential_note"])

        # Linear shares max potential & missing targets fallback
        p_lin = Position("JDB-6", "jdb", "open", "AAPL", "MegaCap_Growth", "linear_shares", "long", 10, "2026-12-01", 2000.0, 200.0, entry_price=200.0, target_price=250.0)
        self.assertEqual(_estimate_open_max_potential(p_lin)["max_profit_usd"], 500.0)
        p_notgt = Position("JDB-7", "jdb", "open", "AAPL", "MegaCap_Growth", "linear_shares", "long", 10, "2026-12-01", 2000.0, 200.0, entry_price=200.0)
        self.assertIsNone(_estimate_open_max_potential(p_notgt)["max_profit_usd"])

        # DTE computation: non-option, TimeFlies ISO notes + exit due, TimeFlies fallback, option_spread with exit_by_date + notes fallback
        self.assertIsNone(_compute_open_dte(p_lin, today=today)["dte"])
        p_tf_iso = Position("TF-1", "timeflies", "open", "IWM", "TimeFlies_Income", "option_5leg", "neutral", 1, "2026-12-17", 1000.0, 180.0, notes="Front 2026-12-27", exit_by_date="2026-12-25")
        dte_tf = _compute_open_dte(p_tf_iso, today=today)
        self.assertEqual(dte_tf["dte"], 2)
        self.assertIn("EXIT NOW", dte_tf["dte_label"] or "")

        p_tf_fb = Position("TF-2", "timeflies", "open", "IWM", "TimeFlies_Income", "option_5leg", "neutral", 1, "2026-12-22", 1000.0, 180.0, notes="bad 2026-99-99", exit_by_date="bad-date")
        self.assertEqual(_compute_open_dte(p_tf_fb, today=today)["dte"], 5)

        p_tf_ex = Position("TF-3", "timeflies", "open", "IWM", "TimeFlies_Income", "option_5leg", "neutral", 1, "2026-12-22", 1000.0, 180.0, exit_by_date="2026-12-28")
        self.assertEqual(_compute_open_dte(p_tf_ex, today=today)["dte"], 5)

        p_opt_ex = Position("JDB-8", "jdb", "open", "SPY", "US_Indices", "option_spread", "long", 1, "2026-12-01", 500.0, 500.0, exit_by_date="2027-03-01")
        self.assertGreater(_compute_open_dte(p_opt_ex, today=today)["dte"] or 0, 60)

        p_opt_bad = Position("JDB-9", "jdb", "open", "SPY", "US_Indices", "jdb_original", "long", 1, "2026-12-01", 500.0, 500.0, exit_by_date="invalid")
        self.assertGreater(_compute_open_dte(p_opt_bad, today=today)["dte"] or 0, 300)

        # Quick TP 50%: ineligible (TF & zero BP & non-option without exit_by_date), notes-parsed DTE, invalid exit_by_date
        self.assertFalse(_evaluate_quick_tp_50(p_tf_iso, 100.0, 10.0, today=today)["eligible"])
        self.assertFalse(_evaluate_quick_tp_50(p_lin, 1500.0, 75.0, today=today)["eligible"])
        p_opt_notes = Position("JDB-10", "jdb", "open", "SPY", "US_Indices", "option_spread", "long", 1, "2026-12-15", 500.0, 500.0, notes="Buy 500C/520C (~120d)", exit_by_date="bad")
        qtp = _evaluate_quick_tp_50(p_opt_notes, 300.0, 60.0, today=today)
        self.assertTrue(qtp["eligible"])
        self.assertTrue(qtp["triggered"])

    def test_journal_non_equity_and_breakeven_closed_trade_paths(self) -> None:
        self.assertFalse(_is_equity_beta_category("Treasury_Bonds"))
        self.assertFalse(_is_equity_beta_category(""))

        # Uncorrelated long + short + breakeven closed trade (pnl == 0)
        positions = [
            Position("JDB-L", "jdb", "open", "TLT", "Bonds_Rates", "linear_shares", "long", 10, "2026-12-01", 900.0, 200.0, entry_price=90.0),
            Position("JDB-S", "jdb", "open", "GLD", "Gold_Metals", "linear_shares", "short", 5, "2026-12-01", 1000.0, 200.0, entry_price=200.0),
            Position("JDB-BE", "jdb", "closed", "SPY", "US_Indices", "option_spread", "long", 1, "2026-11-01", 500.0, 500.0, exit_date="2026-11-15", realized_pnl_usd=0.0),
        ]
        exp = compute_directional_exposure(positions, jdb_capital=17_000.0)
        self.assertEqual(exp["uncorrelated_risk_usd"], 400.0)
        self.assertEqual(exp["equity_dominant_side"], "FLAT")

        analytics = compute_portfolio_analytics(positions, {"TLT": _q("TLT", 92.0), "GLD": _q("GLD", 198.0)}, initial_capital=20_000.0)
        self.assertEqual(analytics["closed_count"], 1)
        self.assertEqual(analytics["wins"], 0)
        self.assertEqual(analytics["losses"], 0)

    def test_position_spec_and_web_api_endpoints_coverage(self) -> None:
        from options_lab.app.web import SignalAppController, _make_handler

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            pos_path = tdir / "positions.json"
            pos = add_position_spec(
                pos_path,
                PositionSpec(
                    sleeve="jdb",
                    symbol="SPY",
                    category="US_Indices",
                    instrument="option_spread",
                    direction="long",
                    qty=1,
                    buying_power_usd=450.0,
                    risk_usd=450.0,
                    entry_price=500.0,
                    stop_price=480.0,
                    target_price=560.0,
                ),
            )
            self.assertEqual(pos.symbol, "SPY")

            ctrl = SignalAppController(ROOT, db_path=tdir / "w.db", positions_path=pos_path)
            srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(ctrl))
            port = srv.server_address[1]
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{port}"
            headers = {"Content-Type": "application/json", "X-OptionsLab-Client": "1"}
            try:
                # GET /api/state
                with urllib.request.urlopen(f"{base}/api/state", timeout=5) as r:
                    st = json.loads(r.read().decode("utf-8"))
                    self.assertIn("signals", st)
                    self.assertIn("active_watchlist", st)

                # GET /api/alerts & POST /api/alerts/ack
                req_ack = urllib.request.Request(f"{base}/api/alerts/ack", data=b"{}", headers=headers, method="POST")
                with urllib.request.urlopen(req_ack, timeout=5) as r:
                    self.assertTrue(json.loads(r.read().decode("utf-8"))["ok"])

                # POST /api/positions/close (valid round-trip)
                req_cl = urllib.request.Request(
                    f"{base}/api/positions/close",
                    data=json.dumps({"id": pos.id, "pnl": 125.0}).encode("utf-8"),
                    headers=headers,
                    method="POST",
                )
                with urllib.request.urlopen(req_cl, timeout=5) as r:
                    res = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(res["ok"])

                # GET /api/journal/export.csv
                with urllib.request.urlopen(f"{base}/api/journal/export.csv", timeout=5) as r:
                    csv_body = r.read().decode("utf-8")
                    self.assertIn("SPY", csv_body)

                # POST /api/tools/spread-check (valid + malformed JSON 400)
                req_sp = urllib.request.Request(
                    f"{base}/api/tools/spread-check",
                    data=json.dumps(
                        {
                            "direction": "long",
                            "long_strike": 500,
                            "short_strike": 525,
                            "long_bid": 4.9,
                            "long_ask": 5.1,
                            "short_bid": 0.95,
                            "short_ask": 1.05,
                            "risk_usd": 500,
                        }
                    ).encode("utf-8"),
                    headers=headers,
                    method="POST",
                )
                with urllib.request.urlopen(req_sp, timeout=5) as r:
                    self.assertTrue(json.loads(r.read().decode("utf-8"))["ok"])

                req_bad = urllib.request.Request(f"{base}/api/tools/spread-check", data=b"{bad", headers=headers, method="POST")
                with self.assertRaises(urllib.error.HTTPError) as ctx_400:
                    urllib.request.urlopen(req_bad, timeout=5)
                self.assertEqual(ctx_400.exception.code, 400)

                # Unknown route returns 404 JSON
                with self.assertRaises(urllib.error.HTTPError) as ctx_404:
                    urllib.request.urlopen(f"{base}/api/does-not-exist", timeout=5)
                self.assertEqual(ctx_404.exception.code, 404)

                # Discovery search mocked cleanly
                with mock.patch("options_lab.app.signal_service.search_yahoo_tickers", return_value=[{"symbol": "RR.L"}]):
                    with urllib.request.urlopen(f"{base}/api/discovery/search?q=RR", timeout=5) as r:
                        data = json.loads(r.read().decode("utf-8"))
                        self.assertEqual(data["results"][0]["symbol"], "RR.L")
            finally:
                srv.shutdown()
                srv.server_close()

    def test_inprocess_cli_dispatch_and_jdb_report_rendering(self) -> None:
        import io

        from options_lab.cli import main as cli_main
        from options_lab.strategies.jdb.advisor import AdvisorConfig, run_advisor
        from options_lab.strategies.jdb.portfolio import generate_synthetic_multi_ticker_bars
        from options_lab.strategies.jdb.report import print_terminal_report, render_markdown_report

        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            self.assertEqual(cli_main(["profiles"]), 0)
            self.assertEqual(cli_main(["--help"]), 0)
        self.assertIn("small_20k", buf.getvalue())

        jdb_w = generate_synthetic_multi_ticker_bars()
        cat_map = {k: "Synthetic" for k in jdb_w}
        rep = run_advisor(jdb_w, {}, cat_map, AdvisorConfig(account_size=20_000.0), include_backtest=False)
        md = render_markdown_report(rep)
        self.assertIn("Macro & Leader Regime", md)
        out_buf = io.StringIO()
        with mock.patch("sys.stdout", out_buf):
            print_terminal_report(rep)
        self.assertIn("JDB", out_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
