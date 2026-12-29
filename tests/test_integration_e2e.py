import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from options_lab.app.market_feed import LiveQuote  # noqa: E402
from options_lab.app.signal_engine import evaluate_fast_tick  # noqa: E402
from options_lab.app.web import SignalAppController, _make_handler  # noqa: E402
from options_lab.portfolio.positions import load_positions  # noqa: E402


def _http_json(url: str, method: str = "GET", body: dict | None = None, headers: dict | None = None) -> tuple[int, dict]:
    hdrs = {"Content-Type": "application/json", "X-OptionsLab-Client": "1"}
    if headers:
        hdrs.update(headers)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


class TestIntegrationAndE2E(unittest.TestCase):
    def test_http_full_lifecycle_custom_sync_fill_exit_close_and_ack(self) -> None:
        """
        End-to-end integration test across HTTP server + SQLite + positions.json + signal engine:
          1. GET / serves HTML UI and GET /api/state serves valid JSON.
          2. POST /api/custom-sync switches cleanly between TimeFlies-Only and JDB-Only (using local cache).
          3. Fast tick triggers ENTRY_SIGNAL -> POST /api/signals/fill persists trade to positions.json.
          4. Re-poll with K1 price hit emits HANDOFF_K1 once; duplicate tick emits 0 alerts.
          5. POST /api/positions/close logs realized PnL; POST /api/alerts/ack marks alerts acknowledged.
          6. Cross-origin / missing-header POST is rejected with 403 Forbidden.
        """
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            db_path = tdir / "signals.db"
            pos_path = tdir / "positions.json"
            alerts_path = tdir / "alerts.json"
            alerts_path.write_text('{"console_enabled": false, "desktop_notifications_enabled": false}\n', encoding="utf-8")
            ctrl = SignalAppController(
                root_dir=ROOT,
                profile_name="small_20k",
                db_path=db_path,
                positions_path=pos_path,
                alerts_cfg_path=alerts_path,
                cache_dir=tdir / "cache",
            )
            srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(ctrl))
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            threading.Thread(target=srv.serve_forever, daemon=True).start()

            try:
                # 1. Serve split static assets (index.html, styles.css, app.js) & initial state
                with urllib.request.urlopen(f"{base}/", timeout=10) as root_resp:
                    csp = root_resp.headers.get("Content-Security-Policy", "")
                    self.assertIn("script-src 'self';", csp)
                    html = root_resp.read().decode("utf-8")
                self.assertIn("Options Lab — Signal-to-Entry Desk", html)
                self.assertIn("Custom Strategy", html)
                self.assertIn('id="bellDrawer"', html)
                self.assertIn('id="settingsModal"', html)
                self.assertIn('data-tab="today"', html)
                self.assertIn('data-tab="portfolio"', html)
                self.assertIn('data-tab="explore"', html)
                self.assertIn('/styles.css', html)
                self.assertIn('type="module" src="/app.js"', html)
                css = urllib.request.urlopen(f"{base}/styles.css", timeout=10).read().decode("utf-8")
                js = urllib.request.urlopen(f"{base}/app.js", timeout=10).read().decode("utf-8")
                fmt_js = urllib.request.urlopen(f"{base}/js/formatters.js", timeout=10).read().decode("utf-8")
                self.assertIn("--bg:", css)
                self.assertIn(".tip-icon", css)
                self.assertIn("./js/formatters.js", js)
                self.assertIn("export const esc =", fmt_js)
                self.assertIn("GLOSSARY_TIPS", fmt_js)
                st_code, state0 = _http_json(f"{base}/api/state")
                self.assertEqual(st_code, 200)
                self.assertEqual(state0["active_profile"], "small_20k")

                # 2. CSRF protection rejects bad Origin or missing custom header
                bad_req = urllib.request.Request(
                    f"{base}/api/alerts/ack",
                    data=b"{}",
                    headers={"Content-Type": "application/json", "Origin": "https://evil.example"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as err:
                    urllib.request.urlopen(bad_req, timeout=5)
                self.assertEqual(err.exception.code, 403)

                # 3. Custom strategy switch -> TimeFlies Only (100% offline deterministic synthetic series)
                from unittest import mock

                from options_lab.strategies.timeflies.backtest import SYMBOL_PROFILES, generate_synthetic_rut_daily_bars

                synth_bars, synth_vol = generate_synthetic_rut_daily_bars(n_days=260)
                with (
                    mock.patch(
                        "options_lab.app.sync.load_symbol_and_vol_series",
                        return_value=(synth_bars, synth_vol, SYMBOL_PROFILES["XSP"]),
                    ),
                    mock.patch(
                        "options_lab.core.data.fetch_yahoo_bars",
                        return_value=synth_bars,
                    ),
                    mock.patch(
                        "options_lab.app.watcher.fetch_live_quotes",
                        return_value={
                            "XSP": LiveQuote("XSP", 600.0, 602.0, 598.0, 599.0, 0.17, "REGULAR", "2026-12-28T15:00:00+00:00")
                        },
                    ),
                ):
                    code_tf, res_tf = _http_json(
                        f"{base}/api/custom-sync",
                        method="POST",
                        body={"strategy": "timeflies", "account": 3000, "timeflies_bp": 1000, "refresh_cache": False},
                    )
                self.assertEqual(code_tf, 200)
                self.assertTrue(res_tf["ok"])
                self.assertEqual(res_tf["state"]["capital"]["strategy_mode"], "timeflies_only")
                self.assertGreaterEqual(len(res_tf["state"]["signals"]), 1)
                self.assertTrue(all(s["sleeve"] == "timeflies" for s in res_tf["state"]["signals"]))

                # 4. Seed an armed JDB C2 setup under active profile, trigger ENTRY_SIGNAL, then Fill via HTTP
                prof = ctrl.active_profile
                sig_key = f"{prof}:jdb:IWM:W:280.35:T2_C2_FIB50_SHORT"
                ctrl.db.set_meta(
                    "capital_summary_json",
                    json.dumps(
                        {
                            "strategy_mode": "barbell",
                            "total_account_usd": 20000.0,
                            "timeflies_sleeve_usd": 3000.0,
                            "timeflies_target_bp_usd": 1000.0,
                            "jdb_max_open_risk_usd": 1700.0,
                            "jdb_1r_usd": 510.0,
                        }
                    ),
                )
                ctrl.db.upsert_armed_signal(
                    {
                        "signal_key": sig_key,
                        "profile": prof,
                        "sleeve": "jdb",
                        "symbol": "IWM",
                        "category": "US_Indices",
                        "timeframe": "W",
                        "setup_type": "C2_FIB50_SHORT",
                        "direction": "short",
                        "tier": "TIER2",
                        "score": 89,
                        "trigger_price": 280.35,
                        "stop_price": 289.70,
                        "target_price": 219.97,
                        "k1_price": 260.22,
                        "last_price": 263.25,
                        "state": "ARMED",
                        "execution_summary": "SELL 1x M2K",
                        "payload": {
                            "recommended_instrument": "cme_micro_future",
                            "recommended_qty": 1,
                            "recommended_bp_usd": 900.0,
                            "recommended_risk_usd": 467.0,
                        },
                    }
                )
                tick1 = evaluate_fast_tick(
                    ctrl.db,
                    prof,
                    {"IWM": LiveQuote("IWM", 280.40, 280.80, 278.00, 276.00, 1.59, "REGULAR", "2026-12-15T16:00:00+00:00")},
                    pos_path,
                )
                self.assertEqual(ctrl.db.get_signal(sig_key)["state"], "ENTRY_SIGNAL")
                self.assertEqual(len(tick1["alerts_emitted"]), 1)

                # Fill via HTTP API (using exact pre-fill defaults)
                code_fill, res_fill = _http_json(f"{base}/api/signals/fill", method="POST", body={"signal_key": sig_key})
                self.assertEqual(code_fill, 200)
                pos_id = res_fill["result"]["position_id"]
                self.assertEqual(res_fill["state"]["positions_summary"]["open_count"], 1)
                self.assertEqual(res_fill["state"]["positions_summary"]["jdb_used_risk_usd"], 467.0)
                self.assertEqual(res_fill["state"]["positions_summary"]["jdb_remaining_risk_usd"], 1233.0)

                # 5. Live price drops to K1 (260.22) -> HANDOFF_K1 alert fires ONCE
                tick_k1 = evaluate_fast_tick(
                    ctrl.db,
                    prof,
                    {"IWM": LiveQuote("IWM", 259.50, 265.00, 259.00, 266.00, -2.4, "REGULAR", "2026-12-22T16:00:00+00:00")},
                    pos_path,
                )
                self.assertEqual([a["event_type"] for a in tick_k1["alerts_emitted"]], ["HANDOFF_K1"])
                tick_k1_dup = evaluate_fast_tick(
                    ctrl.db,
                    prof,
                    {"IWM": LiveQuote("IWM", 259.10, 265.00, 258.80, 266.00, -2.6, "REGULAR", "2026-12-22T16:05:00+00:00")},
                    pos_path,
                )
                self.assertEqual(len(tick_k1_dup["alerts_emitted"]), 0)

                # 6. Close position via HTTP API + Acknowledge all alerts
                code_cls, res_cls = _http_json(
                    f"{base}/api/positions/close", method="POST", body={"id": pos_id, "pnl": 425.0}
                )
                self.assertEqual(code_cls, 200)
                self.assertEqual(res_cls["state"]["positions_summary"]["open_count"], 0)
                self.assertEqual(res_cls["state"]["positions_summary"]["realized_pnl_usd"], 425.0)
                self.assertEqual(load_positions(pos_path)[0].status, "closed")

                code_ack, res_ack = _http_json(f"{base}/api/alerts/ack", method="POST", body={})
                self.assertEqual(code_ack, 200)
                self.assertTrue(all(a["acknowledged"] == 1 for a in res_ack["state"]["alerts"]))
            finally:
                srv.shutdown()
                srv.server_close()

    def test_cli_subprocess_e2e_commands(self) -> None:
        """End-to-end CLI subprocess tests for run.py subcommands."""
        py = sys.executable

        def _run(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [py, str(ROOT / "run.py"), *args],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                timeout=30,
            )

        # 1. profiles lists both Barbell and JDB-only presets
        r_prof = _run("profiles")
        self.assertEqual(r_prof.returncode, 0, r_prof.stderr)
        self.assertIn("small_20k", r_prof.stdout)
        self.assertIn("jdb_original_100k", r_prof.stdout)

        # 2. barbell guardrail blocks > $35k profile cleanly (exit code 2)
        r_blk = _run("barbell", "--profile", "jdb_original_100k")
        self.assertEqual(r_blk.returncode, 2)
        self.assertIn("reserved for small accounts", r_blk.stderr)

        # 3. options-check audits real live Yahoo Finance quote snapshot
        r_opt = _run("options-check", "--json", "data/quotes/live_option_quotes_2026_12_11.json", "--mode", "spread", "--fill", "ask")
        self.assertEqual(r_opt.returncode, 0, r_opt.stderr)
        self.assertIn("SPY", r_opt.stdout)

        # 4. positions CLI full roundtrip (add -> list -> close -> list) in isolated temp file
        with tempfile.TemporaryDirectory() as tmp:
            pfile = str(Path(tmp) / "pos.json")
            r_add = _run(
                "positions", "--file", pfile, "add",
                "--sleeve", "jdb", "--symbol", "FXI", "--category", "China_EM",
                "--instrument", "option_spread", "--direction", "long",
                "--qty", "2", "--bp", "356", "--risk", "356", "--notes", "E2E test",
            )
            self.assertEqual(r_add.returncode, 0, r_add.stderr)
            self.assertIn("FXI", r_add.stdout)

            r_list = _run("positions", "--file", pfile, "list")
            self.assertEqual(r_list.returncode, 0)
            self.assertIn("Open Positions (1)", r_list.stdout)

            pid = load_positions(Path(pfile))[0].id
            r_cls = _run("positions", "--file", pfile, "close", "--id", pid, "--pnl", "310")
            self.assertEqual(r_cls.returncode, 0, r_cls.stderr)
            self.assertIn("$+310.00", r_cls.stdout)

            # 5. jdb demo in jdb_original mode generates valid Markdown report
            md_path = Path(tmp) / "jdb_orig_demo.md"
            r_jdb = _run("jdb", "--demo", "--instrument", "jdb_original", "--skip-backtest", "--md-out", str(md_path))
            self.assertEqual(r_jdb.returncode, 0, r_jdb.stderr)
            self.assertTrue(md_path.exists())
            self.assertIn("JDB_ORIGINAL", md_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
