"""Offline unit & integration tests for the Unified 6-Strategy Assessment Board."""

from __future__ import annotations

import datetime as dt
import http.client
import json
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from options_lab.app.strategy_board import (  # noqa: E402
    build_strategy_board,
    compute_haa_rebalance_window,
    hydrate_board_with_live_signals,
    normalize_board_settings,
)
from options_lab.app.web import SignalAppController, _make_handler  # noqa: E402
from options_lab.core.data import Bar  # noqa: E402
from options_lab.strategies.haa.backtest import generate_synthetic_haa_bars  # noqa: E402
from options_lab.strategies.timeflies.backtest import SYMBOL_PROFILES, generate_synthetic_rut_daily_bars  # noqa: E402


def _make_vix_series(n: int = 40, peak: float = 16.0, end_val: float = 15.2) -> tuple[list[Bar], list[Bar]]:
    spy: list[Bar] = []
    vix: list[Bar] = []
    d = dt.date(2026, 10, 1)
    px = 580.0
    for i in range(n):
        while d.weekday() >= 5:
            d += dt.timedelta(days=1)
        px += 0.4
        v = peak if i == n - 3 else (end_val if i == n - 1 else min(peak, 15.0 + 0.1 * (i % 5)))
        spy.append(Bar(d, px - 1.0, px + 1.5, px - 1.5, px))
        vix.append(Bar(d, v, v + 0.5, max(10.0, v - 0.5), v))
        d += dt.timedelta(days=1)
    return spy, vix


class TestUnifiedStrategyBoard(unittest.TestCase):
    def test_settings_normalization_and_rebalance_window(self) -> None:
        cfg = normalize_board_settings({"haa_preset": "unknown", "jl_preset": "bad", "usd_pln_rate": 0.2})
        self.assertEqual(cfg["haa_preset"], "balanced")
        self.assertEqual(cfg["jl_preset"], "fast_21dte")
        self.assertEqual(cfg["jl_symbol"], "XSP")
        self.assertEqual(cfg["usd_pln_rate"], 4.0)

        # Mid-month vs month-end trading days
        is_mid, days_mid, _ = compute_haa_rebalance_window(dt.date(2026, 6, 10))
        self.assertFalse(is_mid)
        self.assertGreater(days_mid, 5)
        is_end, days_end, _ = compute_haa_rebalance_window(dt.date(2026, 6, 30))
        self.assertTrue(is_end)
        self.assertEqual(days_end, 0)

    def test_build_strategy_board_evaluates_all_six_strategies_with_dual_currency_haa(self) -> None:
        haa_bars = generate_synthetic_haa_bars()
        tf_bars, tf_iv = generate_synthetic_rut_daily_bars(260)
        spy_bars, vix_bars = _make_vix_series(45, peak=32.0, end_val=29.0)  # triggers -9.4% VIX curl

        signals = [
            {"sleeve": "jdb", "symbol": "NVDA", "state": "ENTRY_SIGNAL", "signal_key": "k1"},
            {
                "sleeve": "timeflies",
                "symbol": "XSP",
                "state": "ARMED",
                "signal_key": "k2",
                "payload": {"atm_iv_pct": 18.2, "vrp_pts": 2.4},
                "wait_note": "Wait Thursday",
            },
            {"sleeve": "mean_reversion", "symbol": "SPY", "state": "APPROACHING", "signal_key": "k3"},
        ]

        def _fake_yahoo(sym: str, **_kwargs: object) -> list[Bar]:
            return vix_bars if sym == "^VIX" else spy_bars

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            with mock.patch("options_lab.app.strategy_board.load_haa_universe_bars", return_value=haa_bars), mock.patch(
                "options_lab.app.strategy_board.load_symbol_and_vol_series",
                return_value=(tf_bars, tf_iv, SYMBOL_PROFILES["XSP"]),
            ), mock.patch("options_lab.app.strategy_board.load_or_fetch_yahoo_bars", side_effect=_fake_yahoo):
                board = build_strategy_board(
                    signals,
                    {"regime_verdict": "BULLISH"},
                    cache,
                    20_000.0,
                    {
                        "haa_preset": "balanced",
                        "haa_ibkr_usd": 20_000.0,
                        "haa_ibkr_deposit_usd": 1_000.0,
                        "haa_ike_pln": 100_000.0,
                        "haa_ike_deposit_pln": 4_000.0,
                        "usd_pln_rate": 4.0,
                        "jl_preset": "fast_21dte",
                    },
                    today=dt.date(2026, 6, 30),  # month-end rebalance window
                )

        self.assertEqual([c["id"] for c in board["cards"]], ["haa", "jdb", "timeflies", "mean_reversion", "jade_lizard", "vix_curl"])
        by_id = {c["id"]: c for c in board["cards"]}

        # HAA dual-currency (IBKR USD + IKE PLN) + momentum chart payload verification
        haa_det = by_id["haa"]["details"]
        self.assertTrue(by_id["haa"]["action_needed"])
        self.assertEqual(haa_det["preset"], "balanced")
        self.assertEqual(haa_det["ike_total_pln"], 104_000.0)
        self.assertAlmostEqual(sum(r["ike_target_pln"] for r in haa_det["allocations"]), 104_000.0, delta=10.0)
        self.assertAlmostEqual(sum(r["ibkr_target_usd"] for r in haa_det["allocations"]), haa_det["ibkr_haa_usd"], delta=10.0)
        self.assertGreater(len(haa_det["offensive_scores_pct"]), 0)
        self.assertGreater(len(haa_det["selected_symbols"]), 0)

        # Jade Lizard defaults to fast_21dte + includes mid_28dte comparison + payoff geometry
        jl_det = by_id["jade_lizard"]["details"]
        self.assertEqual(jl_det["preset"], "fast_21dte")
        self.assertEqual(jl_det["comparison"]["preset"], "mid_28dte")
        self.assertIn("downside_breakeven", jl_det["ticket"])
        self.assertIn("call_width_usd", jl_det["ticket"])

        # VIX Curl triggered, includes 30-day history for chart, & surfaced in Today's Playbook
        self.assertTrue(by_id["vix_curl"]["action_needed"])
        self.assertEqual(len(by_id["vix_curl"]["details"]["vix_history"]), 30)
        self.assertTrue(any(st["kind"] == "vix_curl" for st in board["playbook_steps"]))
        self.assertTrue(any(st["kind"] == "haa" for st in board["playbook_steps"]))

    def test_hydrate_live_signals_and_http_settings_endpoint(self) -> None:
        haa_bars = generate_synthetic_haa_bars()
        tf_bars, tf_iv = generate_synthetic_rut_daily_bars(260)
        spy_bars, vix_bars = _make_vix_series(45, peak=16.5, end_val=15.0)

        # Hydrating without prior sync still returns all 6 cards cleanly
        cold = hydrate_board_with_live_signals(
            None,
            [{"sleeve": "timeflies", "symbol": "XSP", "state": "ARMED", "payload": {"atm_iv_pct": 18.0, "vrp_pts": 2.0}}],
            {},
            None,
            20_000.0,
            today=dt.date(2026, 6, 11),
            capital={"strategy_mode": "barbell"},
        )
        self.assertEqual(len(cold["cards"]), 6)
        self.assertTrue(any(st["kind"] == "timeflies" for st in cold["playbook_steps"]))  # Thursday when Barbell active

        # When TimeFlies is disabled (jdb_only on $20k), Thursday playbook omits TimeFlies and card reads OFF IN PROFILE
        cold_jdb = hydrate_board_with_live_signals(
            None,
            [{"sleeve": "timeflies", "symbol": "XSP", "state": "ARMED", "payload": {"atm_iv_pct": 18.0, "vrp_pts": 2.0}}],
            {},
            None,
            20_000.0,
            today=dt.date(2026, 6, 11),
            capital={"strategy_mode": "jdb_only", "enable_mean_reversion": True},
        )
        tf_off = next(c for c in cold_jdb["cards"] if c["id"] == "timeflies")
        self.assertEqual(tf_off["status"], "INACTIVE")
        self.assertEqual(tf_off["badge"], "OFF IN PROFILE")
        self.assertFalse(any(st["kind"] == "timeflies" for st in cold_jdb["playbook_steps"]))

        def _fake_yahoo(sym: str, **_kwargs: object) -> list[Bar]:
            return vix_bars if sym == "^VIX" else spy_bars

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "config" / "watchlists").mkdir(parents=True)
            (t / "config" / "watchlists" / "jdb_50.json").write_text('{"tickers": ["SPY"]}', encoding="utf-8")
            (t / "config" / "profiles.json").write_text(
                (ROOT / "config" / "profiles.json").read_text(encoding="utf-8"), encoding="utf-8"
            )
            (t / "data").mkdir(parents=True)
            ctrl = SignalAppController(root_dir=t, profile_name="small_20k")
            srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(ctrl))
            port = srv.server_address[1]
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                hdrs = {
                    "Host": f"127.0.0.1:{port}",
                    "Origin": f"http://127.0.0.1:{port}",
                    "X-OptionsLab-Client": "1",
                    "Content-Type": "application/json",
                }
                with mock.patch("options_lab.app.strategy_board.load_haa_universe_bars", return_value=haa_bars), mock.patch(
                    "options_lab.app.strategy_board.load_symbol_and_vol_series",
                    return_value=(tf_bars, tf_iv, SYMBOL_PROFILES["XSP"]),
                ), mock.patch("options_lab.app.strategy_board.load_or_fetch_yahoo_bars", side_effect=_fake_yahoo):
                    conn.request(
                        "POST",
                        "/api/strategy-board/settings",
                        body=json.dumps({"jl_preset": "mid_28dte", "haa_ike_pln": 120000}),
                        headers=hdrs,
                    )
                    resp = conn.getresponse()
                    data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(resp.status, 200)
                self.assertTrue(data["ok"])
                sb = data["state"]["strategy_board"]
                self.assertEqual(sb["settings"]["jl_preset"], "mid_28dte")
                self.assertEqual(sb["settings"]["haa_ike_pln"], 120000.0)
                jl_card = next(c for c in sb["cards"] if c["id"] == "jade_lizard")
                self.assertEqual(jl_card["details"]["preset"], "mid_28dte")
                self.assertEqual(jl_card["details"]["comparison"]["preset"], "fast_21dte")

                # Log native jade_lizard, vix_curl, and haa positions via POST /api/positions/add
                for payload, expected_prefix in [
                    (
                        {
                            "symbol": "XSP",
                            "sleeve": "jade_lizard",
                            "category": "Jade_Lizard",
                            "instrument": "option_4leg",
                            "direction": "neutral",
                            "qty": 1,
                            "buying_power_usd": 1200.0,
                            "risk_usd": 500.0,
                            "entry_price": 600.0,
                            "notes": "Jade Lizard fast_21dte",
                        },
                        "JL-",
                    ),
                    (
                        {
                            "symbol": "SPY",
                            "sleeve": "vix_curl",
                            "category": "VIX_Panic_Curl",
                            "instrument": "option_spread",
                            "direction": "long",
                            "qty": 1,
                            "buying_power_usd": 800.0,
                            "risk_usd": 800.0,
                            "entry_price": 550.0,
                            "notes": "VIX Curl B1",
                        },
                        "VIX-",
                    ),
                    (
                        {
                            "symbol": "SPXS",
                            "sleeve": "haa",
                            "category": "HAA_Collateral",
                            "instrument": "etf_ucits",
                            "direction": "long",
                            "qty": 10,
                            "buying_power_usd": 5000.0,
                            "risk_usd": 750.0,
                            "entry_price": 500.0,
                            "notes": "HAA Balanced SPXS",
                        },
                        "HAA-",
                    ),
                ]:
                    conn.request("POST", "/api/positions/add", body=json.dumps(payload), headers=hdrs)
                    resp_add = conn.getresponse()
                    add_data = json.loads(resp_add.read().decode("utf-8"))
                    self.assertEqual(resp_add.status, 200)
                    self.assertTrue(add_data["ok"])
                    self.assertTrue(add_data["result"]["position_id"].startswith(expected_prefix))

                pos_sum = add_data["state"]["positions_summary"]
                by_slv = add_data["state"]["journal"]["by_sleeve"]
                self.assertEqual(pos_sum["open_count"], 3)
                # Jade Lizard must NOT collide with TimeFlies open-trade cap
                self.assertEqual(pos_sum["tf_open_count"], 0)
                self.assertEqual(by_slv["jade_lizard"]["open_count"], 1)
                self.assertEqual(by_slv["vix_curl"]["open_count"], 1)
                self.assertEqual(by_slv["haa"]["open_count"], 1)
                self.assertEqual(set(by_slv.keys()), {"haa", "jdb", "timeflies", "mean_reversion", "jade_lizard", "vix_curl"})

                # Void a mistyped open position: removed cleanly without polluting closed journal
                haa_id = next(p["id"] for p in pos_sum["open_positions"] if p["sleeve"] == "haa")
                conn.request("POST", "/api/positions/delete", body=json.dumps({"id": haa_id}), headers=hdrs)
                resp_del = conn.getresponse()
                del_data = json.loads(resp_del.read().decode("utf-8"))
                self.assertEqual(resp_del.status, 200)
                self.assertTrue(del_data["ok"])
                self.assertEqual(del_data["state"]["positions_summary"]["open_count"], 2)
                self.assertEqual(del_data["state"]["journal"]["closed_count"], 0)

                # Closing a trade and trying to void it must be refused (400) to protect tax/journal history
                jl_id = next(p["id"] for p in del_data["state"]["positions_summary"]["open_positions"] if p["sleeve"] == "jade_lizard")
                conn.request("POST", "/api/positions/close", body=json.dumps({"id": jl_id, "pnl": 150.0}), headers=hdrs)
                resp_cls = conn.getresponse()
                resp_cls.read()
                self.assertEqual(resp_cls.status, 200)
                conn.request("POST", "/api/positions/delete", body=json.dumps({"id": jl_id}), headers=hdrs)
                resp_bad_del = conn.getresponse()
                bad_del_data = json.loads(resp_bad_del.read().decode("utf-8"))
                self.assertEqual(resp_bad_del.status, 400)
                self.assertFalse(bad_del_data["ok"])

                # Unified custom-sync persists HAA & Jade Lizard board settings atomically
                with mock.patch.object(ctrl, "sync_now", return_value={"profile": "custom_jdb_only_20k_both"}):
                    ctrl.sync_custom(
                        {
                            "strategy": "jdb",
                            "account": 25_000.0,
                            "strategy_board_settings": {
                                "haa_preset": "growth",
                                "haa_ike_pln": 180_000.0,
                                "jl_preset": "standard",
                            },
                        }
                    )
                saved_sb = json.loads(ctrl.db.get_meta("strategy_board_settings_json") or "{}")
                self.assertEqual(saved_sb["haa_preset"], "growth")
                self.assertEqual(saved_sb["haa_ike_pln"], 180_000.0)
                self.assertEqual(saved_sb["jl_preset"], "standard")
                conn.close()
            finally:
                srv.shutdown()
                srv.server_close()

    def test_tier_aware_board_large_2m_micro_2k_and_disabled_sleeves(self) -> None:
        # 1. $2,000,000 institutional Pure JDB account (MR disabled)
        norm_2m = normalize_board_settings({}, fallback_account_usd=2_000_000.0)
        self.assertEqual(norm_2m["haa_ibkr_usd"], 2_000_000.0)
        self.assertEqual(norm_2m["jl_symbol"], "^GSPC")

        with tempfile.TemporaryDirectory() as td:
            cache = Path(td)
            haa_bars = generate_synthetic_haa_bars()
            spx_bars, vol_map = generate_synthetic_rut_daily_bars(260)
            spy_bars, vix_bars = _make_vix_series(45, peak=16.5, end_val=15.5)

            with (
                mock.patch("options_lab.app.strategy_board.load_haa_universe_bars", return_value=haa_bars),
                mock.patch(
                    "options_lab.app.strategy_board.load_symbol_and_vol_series",
                    return_value=(spx_bars, vol_map, SYMBOL_PROFILES["^GSPC"]),
                ),
                mock.patch(
                    "options_lab.app.strategy_board.load_or_fetch_yahoo_bars",
                    side_effect=lambda sym, **kw: vix_bars if sym == "^VIX" else spy_bars,
                ),
            ):
                board_2m = build_strategy_board(
                    signals=[],
                    macro={"jdb_macro_verdict": "BULL TREND / LONG-ONLY BIAS"},
                    cache_dir=cache,
                    account_usd=2_000_000.0,
                    settings={},
                    today=dt.date(2026, 12, 15),
                    capital={"strategy_mode": "jdb_only", "enable_mean_reversion": False},
                )
            by_id = {c["id"]: c for c in board_2m["cards"]}
            self.assertIn("BULL TREND", by_id["jdb"]["subline"])
            self.assertEqual(by_id["timeflies"]["status"], "INACTIVE")
            self.assertEqual(by_id["timeflies"]["badge"], "OFF IN PROFILE")
            self.assertIn("> $35k", by_id["timeflies"]["headline"])
            self.assertEqual(by_id["mean_reversion"]["status"], "INACTIVE")
            self.assertEqual(by_id["mean_reversion"]["badge"], "OFF IN PROFILE")
            self.assertEqual(by_id["jade_lizard"]["details"]["symbol"], "^GSPC")
            self.assertIn("4 of 6 strategies active", board_2m["playbook_headline"])

            # 2. $2,000 micro account: HAA fits, options sleeves marked UNDERFUNDED
            with (
                mock.patch("options_lab.app.strategy_board.load_haa_universe_bars", return_value=haa_bars),
                mock.patch(
                    "options_lab.app.strategy_board.load_or_fetch_yahoo_bars",
                    side_effect=lambda sym, **kw: vix_bars if sym == "^VIX" else spy_bars,
                ),
            ):
                board_2k = build_strategy_board(
                    signals=[],
                    macro={"regime_verdict": "BULL"},
                    cache_dir=cache,
                    account_usd=2_000.0,
                    settings={"jl_symbol": "XSP"},
                    today=dt.date(2026, 12, 15),
                    capital={"strategy_mode": "timeflies_only", "enable_mean_reversion": False},
                )
            by_2k = {c["id"]: c for c in board_2k["cards"]}
            self.assertEqual(by_2k["jdb"]["status"], "INACTIVE")
            self.assertEqual(by_2k["timeflies"]["status"], "UNDERFUNDED")
            self.assertEqual(by_2k["timeflies"]["badge"], "MIN $3K")
            self.assertEqual(by_2k["jade_lizard"]["status"], "UNDERFUNDED")
            self.assertEqual(by_2k["jade_lizard"]["badge"], "MIN $3.5K")
            self.assertEqual(by_2k["vix_curl"]["status"], "UNDERFUNDED")
            self.assertEqual(by_2k["vix_curl"]["badge"], "MIN $5K")
            self.assertFalse(by_2k["jade_lizard"]["action_needed"])
            self.assertFalse(by_2k["vix_curl"]["action_needed"])
            self.assertIn(by_2k["haa"]["status"], ("OFFENSIVE", "DEFENSIVE"))


if __name__ == "__main__":
    unittest.main()
