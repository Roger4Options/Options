"""Security, XML hardening, and non-destructive reconciliation tests for read-only IBKR Flex sync."""

from __future__ import annotations

import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from options_lab.app.web import SignalAppController, _make_handler  # noqa: E402
from options_lab.broker import (  # noqa: E402
    BrokerAdapter,
    IBKRFlexAdapter,
    NullBrokerAdapter,
    apply_flex_reconciliation,
    mask_account_id,
    parse_flex_statement_xml,
    preview_flex_reconciliation,
)
from options_lab.broker.ibkr_flex import _flex_https_get_xml, _validate_pinned_flex_url  # noqa: E402
from options_lab.portfolio.positions import Position, load_positions, save_positions  # noqa: E402

SAMPLE_FLEX_XML = """<?xml version="1.0" encoding="UTF-8"?>
<FlexQueryResponse queryName="OptionsLabReadOnly" type="AF">
  <FlexStatements count="1">
    <FlexStatement accountId="U9876543" fromDate="20261201" toDate="20261226" whenGenerated="20261226;210000">
      <EquitySummaryInBase>
        <EquitySummaryByReportDateInBase currency="USD" reportDate="20261224" total="21100.25" />
        <EquitySummaryByReportDateInBase currency="USD" reportDate="20261226" total="21450.75" />
      </EquitySummaryInBase>
      <ChangeInNAV currency="USD" fromDate="20261224" toDate="20261226" startingValue="21100.25" endingValue="21450.75" depositsWithdrawals="200.00" mtm="150.50" />
      <CashTransactions>
        <CashTransaction type="Deposits/Withdrawals" reportDate="20261226" amount="200.00" currency="USD" fxRateToBase="1" />
      </CashTransactions>
      <CashReport>
        <CashReportCurrency currency="BASE_SUMMARY" endingCash="21450.75" endingSettledCash="21450.75" fxRateToBase="1" />
        <CashReportCurrency currency="USD" endingCash="4200.50" endingSettledCash="4200.50" fxRateToBase="1" />
        <CashReportCurrency currency="EUR" endingCash="100.00" endingSettledCash="100.00" fxRateToBase="1.08" />
        <CashReportCurrency currency="PLN" endingCash="25000.00" endingSettledCash="25000.00" fxRateToBase="0.25" />
      </CashReport>
      <OpenPositions>
        <OpenPosition conid="111001" symbol="SPXS" underlyingSymbol="SPXS" assetCategory="STK"
          description="INVESCO S&amp;P 500 UCITS ETF" currency="USD" listingExchange="LSEETF"
          position="12" markPrice="1050.0" costBasisPrice="1000.0" costBasisMoney="12000.0"
          positionValue="12600.0" fifoPnlUnrealized="600.0" fxRateToBase="1" multiplier="1" />
        <OpenPosition conid="222002" symbol="MESZ6" underlyingSymbol="MES" assetCategory="FUT"
          description="MICRO E-MINI S&amp;P 500" currency="USD" listingExchange="CME"
          position="1" markPrice="6020.0" costBasisPrice="5980.0" costBasisMoney="29900.0"
          positionValue="30100.0" fifoPnlUnrealized="200.0" fxRateToBase="1" multiplier="5" expiry="20261218" />
      </OpenPositions>
      <Trades>
        <Trade tradeID="T90001" symbol="XSP  261224P00580000" underlyingSymbol="XSP" assetCategory="OPT"
          description="XSP 24DEC26 580 P" currency="USD" listingExchange="CBOE"
          tradeDate="20261224" buySell="BUY" openCloseIndicator="C" quantity="1"
          tradePrice="0.50" proceeds="-50.0" ibCommission="-1.15" fifoPnlRealized="145.0" fxRateToBase="1" />
      </Trades>
    </FlexStatement>
  </FlexStatements>
</FlexQueryResponse>
"""


class TestBrokerFlexSync(unittest.TestCase):
    def test_security_host_allowlist_xml_guards_and_token_redaction(self) -> None:
        # 1. Host allowlist blocks HTTP, loopback, private IPs, untrusted hosts, non-443 ports
        for bad_url in [
            "http://ndcdyn.interactivebrokers.com/AccountManagement/FlexWebService/SendRequest",
            "https://127.0.0.1/SendRequest",
            "https://169.254.169.254/latest/meta-data",
            "https://evil.example.com/AccountManagement/FlexWebService/SendRequest",
            "https://ndcdyn.interactivebrokers.com:8443/AccountManagement/FlexWebService/SendRequest",
            "https://user:pass@ndcdyn.interactivebrokers.com/SendRequest",
        ]:
            with self.assertRaises(ValueError, msg=f"Should reject {bad_url}"):
                _validate_pinned_flex_url(bad_url, resolve_dns=False)

        ok = _validate_pinned_flex_url(
            "https://ndcdyn.interactivebrokers.com/AccountManagement/FlexWebService/SendRequest",
            resolve_dns=False,
        )
        self.assertTrue(ok.startswith("https://ndcdyn.interactivebrokers.com/"))

        # 2. Secret token MUST NEVER leak into raised network errors
        secret_tok = "SUPERSECRETTOKEN999999"
        with (
            mock.patch("options_lab.broker.ibkr_flex._validate_pinned_flex_url", return_value="https://ndcdyn.interactivebrokers.com/x"),
            mock.patch(
                "urllib.request.OpenerDirector.open",
                side_effect=urllib.error.URLError("simulated timeout"),
            ),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                _flex_https_get_xml(f"https://ndcdyn.interactivebrokers.com/SendRequest?t={secret_tok}&q=12345")
            self.assertNotIn(secret_tok, str(ctx.exception))

        # 3. XXE / DOCTYPE & excessive XML depth rejected
        xxe = '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><FlexQueryResponse>&xxe;</FlexQueryResponse>'
        with self.assertRaises(ValueError):
            parse_flex_statement_xml(xxe)

        deep = "<a>" * 30 + "</a>" * 30
        with self.assertRaises(ValueError):
            parse_flex_statement_xml(deep)

        # 4. Account masking & protocol contracts
        self.assertEqual(mask_account_id("U9876543"), "U***543")
        self.assertEqual(mask_account_id("DU123456"), "DU***456")
        self.assertEqual(mask_account_id("123"), "***")
        self.assertIsInstance(NullBrokerAdapter(), BrokerAdapter)
        self.assertIsInstance(IBKRFlexAdapter(), BrokerAdapter)
        self.assertTrue(IBKRFlexAdapter().read_only)

    def test_flex_xml_parsing_two_step_polling_and_non_destructive_reconcile(self) -> None:
        snap = parse_flex_statement_xml(SAMPLE_FLEX_XML)
        # Raw account ID is masked immediately
        self.assertEqual(snap["masked_account_id"], "U***543")
        self.assertNotIn("U9876543", json.dumps(snap))
        self.assertEqual(snap["net_liquidation_base"], 21450.75)
        nav_hist = snap.get("nav_history") or []
        self.assertEqual([(p["date"], p["nlv_usd"]) for p in nav_hist], [("2026-12-24", 21100.25), ("2026-12-26", 21450.75)])
        self.assertEqual(nav_hist[1].get("net_deposit_usd"), 200.0)
        nav_sum = snap.get("nav_summary")
        assert nav_sum is not None
        self.assertTrue(nav_sum["has_deposit_data"])
        self.assertTrue(nav_sum["has_daily_deposits"])
        self.assertAlmostEqual(nav_sum["net_deposits_usd"], 200.0, places=2)
        self.assertAlmostEqual(nav_sum["value_change_usd"], 150.5, places=2)

        # Regression: ChangeInNAV depositsWithdrawals="0" must fall back to real CashTransaction deposits
        zero_nav_xml = SAMPLE_FLEX_XML.replace('depositsWithdrawals="200.00"', 'depositsWithdrawals="0"')
        snap_zero_nav = parse_flex_statement_xml(zero_nav_xml)
        z_sum = snap_zero_nav.get("nav_summary")
        assert z_sum is not None
        self.assertAlmostEqual(z_sum["net_deposits_usd"], 200.0, places=2)
        self.assertAlmostEqual(z_sum["value_change_usd"], 150.5, places=2)
        ccys = {c["currency"]: c["ending_cash"] for c in snap["cash_balances"]}
        self.assertEqual(ccys, {"USD": 4200.50, "EUR": 100.0, "PLN": 25000.0})
        self.assertEqual(len(snap["positions"]), 2)
        spxs = next(p for p in snap["positions"] if p["symbol"] == "SPXS")
        self.assertEqual(spxs["inferred_sleeve"], "haa")
        self.assertEqual(spxs["instrument"], "etf_ucits")
        self.assertEqual(len(snap["closed_trades"]), 1)
        self.assertEqual(snap["closed_trades"][0]["realized_pnl_base"], 145.0)
        self.assertEqual(snap["closed_trades"][0]["commission_base"], -1.15)

        # Test two-step SendRequest -> legacy gdcdyn canonicalized to ndcdyn -> 1019 pending -> GetStatement retry flow
        send_resp = (
            "<FlexStatementResponse><Status>Success</Status>"
            "<ReferenceCode>REF123456</ReferenceCode>"
            "<Url>https://gdcdyn.interactivebrokers.com/AccountManagement/FlexWebService/GetStatement</Url>"
            "</FlexStatementResponse>"
        )
        pending_resp = "<FlexStatementResponse><Status>Fail</Status><ErrorCode>1019</ErrorCode><ErrorMessage>Generating</ErrorMessage></FlexStatementResponse>"
        called_urls: list[str] = []
        responses = iter([send_resp, RuntimeError("IBKR Flex connection failed for ndcdyn (transient)"), pending_resp, SAMPLE_FLEX_XML])

        def _fake_get(url: str, *, timeout: float = 15.0) -> str:
            called_urls.append(url)
            nxt = next(responses)
            if isinstance(nxt, Exception):
                raise nxt
            return nxt

        with (
            mock.patch.dict(os.environ, {"IBKR_FLEX_TOKEN": "ValidToken1234567890", "IBKR_FLEX_QUERY_ID": "123456"}),
            mock.patch("options_lab.broker.ibkr_flex._validate_pinned_flex_url", side_effect=lambda u, **kw: u),
            mock.patch("options_lab.broker.ibkr_flex._flex_https_get_xml", side_effect=_fake_get),
        ):
            adapter = IBKRFlexAdapter(poll_attempts=4, poll_delay_sec=0.0)
            self.assertTrue(adapter.is_configured)
            fetched = adapter.fetch_snapshot()
            self.assertEqual(fetched["masked_account_id"], "U***543")
            # Legacy gdcdyn URL returned by SendRequest MUST be canonicalized to ndcdyn
            self.assertTrue(
                all(u.startswith("https://ndcdyn.interactivebrokers.com/") for u in called_urls),
                f"Expected canonical ndcdyn URLs only, got: {called_urls}",
            )

        # Non-destructive reconciliation preserves manual + IKE positions and is strictly idempotent
        with tempfile.TemporaryDirectory() as tmp:
            pos_path = Path(tmp) / "positions.json"
            manual_pos = Position(
                id="JDB-2026-12-10-NVDA",
                sleeve="jdb",
                status="open",
                symbol="NVDA",
                category="Semiconductors_AI",
                instrument="option_spread",
                direction="long",
                qty=1,
                entry_date="2026-12-10",
                buying_power_usd=500.0,
                risk_usd=500.0,
                source="manual",
            )
            ike_pos = Position(
                id="HAA-2026-12-01-EXUS",
                sleeve="haa",
                status="open",
                symbol="EXUS",
                category="IKE_External",
                instrument="etf_ucits",
                direction="long",
                qty=50,
                entry_date="2026-12-01",
                buying_power_usd=10000.0,
                risk_usd=1500.0,
                source="ike_external",
            )
            save_positions(pos_path, [manual_pos, ike_pos])

            # Preview makes zero writes
            prev = preview_flex_reconciliation(snap, load_positions(pos_path))
            self.assertFalse(prev["applied"])
            self.assertEqual(len(prev["new_open_positions"]), 2)
            self.assertEqual(len(prev["new_closed_trades"]), 1)
            self.assertEqual(prev["preserved_manual_or_ike_count"], 2)
            self.assertEqual(len(load_positions(pos_path)), 2)

            # Apply reconciliation
            applied = apply_flex_reconciliation(pos_path, snap)
            self.assertTrue(applied["applied"])
            after1 = load_positions(pos_path)
            self.assertEqual(len(after1), 5)  # 2 preserved + 2 IBKR open + 1 IBKR closed
            ids1 = {p.id for p in after1}
            self.assertIn("JDB-2026-12-10-NVDA", ids1)
            self.assertIn("HAA-2026-12-01-EXUS", ids1)

            # Second apply is 100% idempotent (zero duplicates) and still refreshes broker_mark_as_of
            snap_same_day = dict(snap)
            snap_same_day["as_of"] = "2026-12-28"
            applied2 = apply_flex_reconciliation(pos_path, snap_same_day)  # type: ignore[arg-type]
            self.assertEqual(len(applied2["new_open_positions"]), 0)
            self.assertEqual(len(applied2["new_closed_trades"]), 0)
            self.assertEqual(len(load_positions(pos_path)), 5)
            spxs_after = next(p for p in load_positions(pos_path) if p.symbol == "SPXS")
            self.assertEqual(spxs_after.broker_mark_as_of, "2026-12-28")

            # When MES disappears from next Flex snapshot, ONLY MES closes; manual NVDA & IKE EXUS stay open
            snap_next = dict(snap)
            snap_next["positions"] = [p for p in snap["positions"] if p["symbol"] != "MES"]
            applied3 = apply_flex_reconciliation(pos_path, snap_next)  # type: ignore[arg-type]
            self.assertEqual(len(applied3["closed_open_positions"]), 1)
            by_sym = {p.symbol: p for p in load_positions(pos_path)}
            self.assertEqual(by_sym["NVDA"].status, "open")
            self.assertEqual(by_sym["EXUS"].status, "open")
            self.assertEqual(by_sym["MES"].status, "closed")

    def test_http_broker_preview_sync_and_preserves_ike_pln_settings(self) -> None:
        snap = parse_flex_statement_xml(SAMPLE_FLEX_XML)
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            ctrl = SignalAppController(
                ROOT,
                profile_name="small_20k",
                db_path=tdir / "signals.db",
                positions_path=tdir / "positions.json",
                alerts_cfg_path=tdir / "alerts.json",
                cache_dir=tdir / "cache",
            )
            ctrl.db.set_meta(
                "strategy_board_settings_json",
                json.dumps({"haa_preset": "balanced", "haa_ibkr_usd": 20000.0, "haa_ike_pln": 100000.0}),
            )
            srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(ctrl))
            port = srv.server_address[1]
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                hdrs = {
                    "Host": f"127.0.0.1:{port}",
                    "Origin": f"http://127.0.0.1:{port}",
                    "Content-Type": "application/json",
                    "X-OptionsLab-Client": "1",
                }
                with (
                    mock.patch.object(ctrl.broker, "fetch_snapshot", return_value=snap),
                    mock.patch.object(ctrl, "update_strategy_board_settings", wraps=lambda body: ctrl.db.set_meta("haa_synced_val", str(body["haa_ibkr_usd"]))),
                ):
                    conn.request("GET", "/api/broker/status", headers={"Host": f"127.0.0.1:{port}"})
                    st_resp = conn.getresponse()
                    st_data = json.loads(st_resp.read().decode("utf-8"))
                    self.assertEqual(st_resp.status, 200)
                    self.assertTrue(st_data["ok"])
                    self.assertTrue(st_data["broker_status"]["read_only"])

                    conn.request("POST", "/api/broker/preview", body="{}", headers=hdrs)
                    pr_resp = conn.getresponse()
                    pr_data = json.loads(pr_resp.read().decode("utf-8"))
                    self.assertEqual(pr_resp.status, 200)
                    self.assertFalse(pr_data["diff"]["applied"])
                    self.assertEqual(len(pr_data["diff"]["new_open_positions"]), 2)

                    conn.request("POST", "/api/broker/sync", body=json.dumps({"update_haa_ibkr": True}), headers=hdrs)
                    sy_resp = conn.getresponse()
                    sy_data = json.loads(sy_resp.read().decode("utf-8"))
                    self.assertEqual(sy_resp.status, 200)
                    self.assertTrue(sy_data["diff"]["applied"])
                    self.assertTrue(sy_data["diff"]["updated_haa_ibkr_usd"])
                    self.assertEqual(ctrl.db.get_meta("haa_synced_val"), "21450.75")
                    self.assertEqual(sy_data["state"]["journal"]["equity_curve_source"], "ibkr_nav")
                    self.assertEqual(len(sy_data["state"]["journal"]["equity_curve"]), 2)
                    self.assertEqual(sy_data["state"]["journal"]["equity_curve"][-1]["equity"], 21450.75)
                    self.assertEqual(sy_data["state"]["journal"]["equity_curve"][-1]["deposited_usd"], 21300.25)
                    self.assertEqual(sy_data["state"]["journal"]["equity_curve_summary"]["net_deposits_usd"], 200.0)
                    self.assertEqual(sy_data["state"]["journal"]["equity_curve_summary"]["value_change_usd"], 150.5)
                    # Ensure raw account ID and tokens are never saved in broker_status_json
                    raw_meta = ctrl.db.get_meta("broker_status_json") or ""
                    self.assertIn("U***543", raw_meta)
                    self.assertNotIn("U9876543", raw_meta)

                # Upstream Flex RuntimeError returns clean redacted 502 instead of generic 500
                with mock.patch.object(
                    ctrl.broker,
                    "fetch_snapshot",
                    side_effect=RuntimeError("IBKR Flex connection failed for https://ndcdyn.interactivebrokers.com/AccountManagement/FlexWebService/GetStatement (timeout)"),
                ):
                    conn.request("POST", "/api/broker/preview", body="{}", headers=hdrs)
                    err_resp = conn.getresponse()
                    err_data = json.loads(err_resp.read().decode("utf-8"))
                    self.assertEqual(err_resp.status, 502)
                    self.assertFalse(err_data["ok"])
                    self.assertIn("IBKR Flex connection failed", err_data["error"])
                conn.close()
            finally:
                srv.shutdown()
                srv.server_close()

    def test_pln_base_account_fx_option_spread_grouping_and_ghost_trade_filter(self) -> None:
        pln_xml = """<?xml version="1.0" encoding="UTF-8"?>
<FlexQueryResponse queryName="OptionsLabPLN" type="AF">
  <FlexStatements count="1">
    <FlexStatement accountId="U1122334" fromDate="20260101" toDate="20261225" whenGenerated="20261227;120000">
      <AccountInformation currency="PLN" />
      <ChangeInNAV currency="PLN" endingValue="80000.00" />
      <CashReport>
        <CashReportCurrency currency="PLN" endingCash="25000.00" endingSettledCash="25000.00" fxRateToBase="1" />
        <CashReportCurrency currency="USD" endingCash="10000.00" endingSettledCash="10000.00" fxRateToBase="1" />
        <CashReportCurrency currency="EUR" endingCash="200.00" endingSettledCash="200.00" fxRateToBase="1" />
      </CashReport>
      <OpenPositions>
        <OpenPosition conid="500101" symbol="MCD   270617P00260000" underlyingSymbol="MCD" assetCategory="OPT"
          description="MCD 17JUN27 260 P" currency="USD" listingExchange="CBOE"
          position="1" positionValue="680.00" fxRateToBase="3.70" multiplier="100" expiry="20270617" />
        <OpenPosition conid="500102" symbol="MCD   270617P00240000" underlyingSymbol="MCD" assetCategory="OPT"
          description="MCD 17JUN27 240 P" currency="USD" listingExchange="CBOE"
          position="-1" positionValue="-265.00" fxRateToBase="3.70" multiplier="100" expiry="20270617" />
        <OpenPosition conid="9911001" symbol="XSP   270115P00580000" underlyingSymbol="XSP" assetCategory="OPT"
          description="XSP 15JAN27 580 P" currency="USD" listingExchange="CBOE"
          position="-1" costBasisMoney="-160.0" positionValue="-120.0" fxRateToBase="3.70" multiplier="100" expiry="20270115" />
        <OpenPosition conid="9911002" symbol="XSP   270115P00570000" underlyingSymbol="XSP" assetCategory="OPT"
          description="XSP 15JAN27 570 P" currency="USD" listingExchange="CBOE"
          position="1" costBasisMoney="40.0" positionValue="30.0" fxRateToBase="3.70" multiplier="100" expiry="20270115" />
      </OpenPositions>
      <Trades>
        <Trade tradeID="T80001" symbol="XYZ   260220C00005000" underlyingSymbol="XYZ" assetCategory="OPT"
          description="XYZ 20FEB26 5 C" currency="USD" tradeDate="20260220" buySell="BUY"
          openCloseIndicator="C" quantity="1" tradePrice="0" proceeds="0" ibCommission="0" fifoPnlRealized="0" fxRateToBase="3.80" />
        <Trade tradeID="T80002" symbol="IWM   261222P00250000" underlyingSymbol="IWM" assetCategory="OPT"
          description="IWM 22DEC26 250 P" currency="USD" tradeDate="20261222" buySell="BUY"
          openCloseIndicator="C" quantity="1" tradePrice="1.20" proceeds="-120.0" ibCommission="-1.30" fifoPnlRealized="85.0" fxRateToBase="3.70" />
      </Trades>
    </FlexStatement>
  </FlexStatements>
</FlexQueryResponse>
"""
        snap = parse_flex_statement_xml(pln_xml, fallback_usd_pln=4.0)
        # 1. Exact USD/PLN FX picked up from OpenPosition (3.70), converting 80,000 PLN -> $21,621.62 USD
        self.assertEqual(snap["base_currency"], "PLN")
        self.assertEqual(snap["usd_to_base_fx"], 3.7)
        self.assertAlmostEqual(snap["net_liquidation_usd"], round(80000.0 / 3.7, 2), places=2)

        # 2. Both 2-leg spreads grouped into 2 combos (NOT 4 individual legs!)
        self.assertEqual(len(snap["positions"]), 2)
        mcd = next(p for p in snap["positions"] if p["symbol"] == "MCD")
        self.assertEqual(mcd["direction"], "short")  # Bear Put Spread is bearish ("short")!
        self.assertEqual(mcd["instrument"], "option_spread")
        self.assertIn("Bear Put Spread 260P/240P", mcd["description"])
        # Strictly USD debit ($680.00 - $265.00 = $415.00), NEVER PLN!
        self.assertAlmostEqual(mcd["position_value_usd"], 415.0, places=2)
        self.assertGreater(mcd["cost_basis_price"], 0.0)

        xsp = next(p for p in snap["positions"] if p["symbol"] == "XSP")
        self.assertEqual(xsp["direction"], "long")  # Bull Put Credit Spread is bullish ("long")
        self.assertEqual(xsp["inferred_sleeve"], "vix_curl")
        # Width $1,000 - $120 net credit = $880 max risk USD
        self.assertAlmostEqual(xsp["cost_basis_usd"], 880.0, places=2)

        # 3. $0 ghost expired XYZ trade skipped with warning; genuine IWM trade stays strictly in USD
        self.assertEqual(len(snap["closed_trades"]), 1)
        self.assertEqual(snap["closed_trades"][0]["symbol"], "IWM")
        self.assertAlmostEqual(snap["closed_trades"][0]["realized_pnl_usd"], 85.0, places=2)
        self.assertAlmostEqual(snap["closed_trades"][0]["commission_usd"], -1.30, places=2)
        self.assertAlmostEqual(snap["closed_trades"][0]["proceeds_usd"], -120.0, places=2)
        self.assertTrue(any("Skipped 1 zero-value" in w for w in snap["warnings"]))

        # 4. Existing manual MCD Bear Put Spread matches cleanly without duplicating legs
        manual_mcd = Position(
            id="JDB-2026-12-09-MCD",
            sleeve="jdb",
            status="open",
            symbol="MCD",
            category="Consumer Discretionary",
            instrument="option_spread",
            direction="short",
            qty=1,
            entry_date="2026-12-09",
            buying_power_usd=400.0,
            risk_usd=400.0,
            source="manual",
        )
        diff = preview_flex_reconciliation(snap, [manual_mcd])
        self.assertAlmostEqual(diff["ibkr_usd_total_est"], round(80000.0 / 3.7, 2), places=2)
        self.assertEqual([it["symbol"] for it in diff["new_open_positions"]], ["XSP"])
        self.assertTrue(any("Matched existing manual open position for MCD" in w for w in diff["warnings"]))
        self.assertEqual(diff["new_closed_trades"][0]["pnl_usd"], 83.7)

        # 5. Fallback USD/PLN rate used cleanly when Flex XML omits fxRateToBase everywhere
        no_fx_xml = pln_xml.replace('fxRateToBase="3.70"', 'fxRateToBase="1"').replace('fxRateToBase="3.80"', 'fxRateToBase="1"')
        snap_fb = parse_flex_statement_xml(no_fx_xml, fallback_usd_pln=4.0)
        self.assertEqual(snap_fb["usd_to_base_fx"], 4.0)
        self.assertAlmostEqual(snap_fb["net_liquidation_usd"], round(80000.0 / 4.0, 2), places=2)
        self.assertTrue(any("used fallback 4.00 PLN/USD" in w for w in snap_fb["warnings"]))

    def test_open_date_cost_recovery_underlying_entry_spot_and_exact_broker_pnl(self) -> None:
        from options_lab.app.market_feed import LiveQuote
        from options_lab.app.valuation import _estimate_open_unrealized

        # OpenPositions omits openDateTime, costBasisMoney, and fifoPnlUnrealized —
        # opening <Trade openCloseIndicator="O"> fills supply exact entry date & original cost basis!
        xml_with_open_trades = """<?xml version="1.0" encoding="UTF-8"?>
<FlexQueryResponse queryName="OptionsLabOpenRecovery" type="AF">
  <FlexStatements count="1">
    <FlexStatement accountId="U1122334" fromDate="20261201" toDate="20261225" whenGenerated="20261227;120000">
      <AccountInformation currency="PLN" />
      <ChangeInNAV currency="PLN" endingValue="80000.00" />
      <OpenPositions>
        <OpenPosition conid="500101" symbol="MCD   270617P00260000" underlyingSymbol="MCD" assetCategory="OPT"
          description="MCD 17JUN27 260 P" currency="USD" listingExchange="CBOE"
          position="1" positionValue="620.00" fxRateToBase="4.00" multiplier="100" expiry="20270617" />
        <OpenPosition conid="500102" symbol="MCD   270617P00240000" underlyingSymbol="MCD" assetCategory="OPT"
          description="MCD 17JUN27 240 P" currency="USD" listingExchange="CBOE"
          position="-1" positionValue="-270.00" fxRateToBase="4.00" multiplier="100" expiry="20270617" />
      </OpenPositions>
      <Trades>
        <Trade tradeID="101" conid="500101" symbol="MCD   270617P00260000" underlyingSymbol="MCD" assetCategory="OPT"
          description="MCD 17JUN27 260 P" currency="USD" tradeDate="20261209" buySell="BUY"
          openCloseIndicator="O" quantity="1" tradePrice="6.50" proceeds="-650.00" ibCommission="-1.00" fxRateToBase="4.00" multiplier="100" />
        <Trade tradeID="102" conid="500102" symbol="MCD   270617P00240000" underlyingSymbol="MCD" assetCategory="OPT"
          description="MCD 17JUN27 240 P" currency="USD" tradeDate="20261209" buySell="SELL"
          openCloseIndicator="O" quantity="-1" tradePrice="2.30" proceeds="230.00" ibCommission="-1.00" fxRateToBase="4.00" multiplier="100" />
      </Trades>
    </FlexStatement>
  </FlexStatements>
</FlexQueryResponse>
"""
        snap = parse_flex_statement_xml(xml_with_open_trades)
        self.assertEqual(len(snap["positions"]), 1)
        mcd = snap["positions"][0]
        # Exact entry date recovered from opening <Trade>, NOT Flex report date 2026-12-25!
        self.assertEqual(mcd["open_date"], "2026-12-09")
        self.assertTrue(mcd["has_cost_basis"])
        self.assertTrue(mcd["has_unrealized_pnl"])
        # Original cost paid = (650 + 1.00) - (230 - 1.00) = $422.00 USD
        self.assertAlmostEqual(mcd["cost_basis_usd"], 422.0, places=2)
        # Current mark value = $350.00 -> exact broker unrealized PnL = -$72.00 USD
        self.assertAlmostEqual(mcd["unrealized_pnl_usd"], -72.0, places=2)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            pos_path = tdir / "positions.json"
            cache_dir = tdir / "cache"
            cache_dir.mkdir()
            (cache_dir / "MCD_30y_1d.csv").write_text(
                "date,open,high,low,close\n2026-12-08,280.0,283.0,279.0,281.5\n2026-12-09,281.5,284.0,281.0,282.30\n2026-12-24,294.0,296.0,293.0,295.00\n",
                encoding="utf-8",
            )
            # Pre-seed an old stale synced row (wrong date 2026-12-25, wrong option premium entry_price 3.50)
            save_positions(
                pos_path,
                [
                    Position(
                        id="JDB-2026-12-25-MCD-IBKR",
                        sleeve="jdb",
                        status="open",
                        symbol="MCD",
                        category="IBKR_OPT",
                        instrument="option_spread",
                        direction="short",
                        qty=1,
                        entry_date="2026-12-25",
                        buying_power_usd=350.0,
                        risk_usd=350.0,
                        notes="IBKR Flex (U***334): MCD 2027-06-17 Bear Put Spread 260P/240P",
                        entry_price=3.5,
                        exit_by_date="2027-06-17",
                        source="ibkr_flex",
                        broker_ref="IBKR-COMBO:MCD:2027-06-17:500101+500102",
                    )
                ],
            )
            bad_pos = load_positions(pos_path)[0]
            # Even before re-syncing, valuation.py MUST NOT treat option premium 3.50 vs stock 295.00 as -100% loss!
            q_mcd = LiveQuote("MCD", 295.0, 296.0, 294.0, 294.0, 0.34, "REGULAR", "2026-12-27T13:00:00")
            mk_bad = _estimate_open_unrealized(bad_pos, q_mcd)
            self.assertIsNone(mk_bad["unrealized_pnl_usd"])

            # Verify in-place update heals date, underlying spot, BP, and exact PnL
            diff = apply_flex_reconciliation(pos_path, snap, cache_dir=cache_dir)
            self.assertEqual(len(diff["updated_open_positions"]), 1)
            healed = load_positions(pos_path)[0]
            self.assertEqual(healed.entry_date, "2026-12-09")
            self.assertEqual(healed.entry_price, 282.3)  # Real underlying spot on 2026-12-09, NOT 3.50!
            self.assertAlmostEqual(healed.buying_power_usd, 422.0, places=2)
            self.assertAlmostEqual(healed.broker_unrealized_pnl_usd or 0.0, -72.0, places=2)

            # Valuation now reports exact broker mark (-$72.00, is_estimate=False) with real underlying spot move!
            mk_exact = _estimate_open_unrealized(healed, q_mcd)
            self.assertFalse(mk_exact["is_estimate"])
            self.assertAlmostEqual(mk_exact["unrealized_pnl_usd"] or 0.0, -72.0, places=2)
            self.assertAlmostEqual(mk_exact["underlying_move_pct"] or 0.0, 4.5, places=1)

    def test_zero_fifo_pnl_fallback_summary_lot_dedup_and_latest_open_cycle(self) -> None:
        # Real IBKR Flex quirk: SUMMARY rows carry fifoPnlUnrealized="0" and blank openDateTime while
        # LOT rows carry openDateTime; plus an older Nov 6 trade on QQQ must NOT corrupt Dec 10 open date/cost!
        xml_quirks = """<?xml version="1.0" encoding="UTF-8"?>
<FlexQueryResponse queryName="OptionsLabQuirks" type="AF">
  <FlexStatements count="1">
    <FlexStatement accountId="U1122334" fromDate="20261101" toDate="20261225" whenGenerated="20261227;120000">
      <AccountInformation currency="PLN" />
      <ChangeInNAV currency="PLN" endingValue="80000.00" />
      <OpenPositions>
        <OpenPosition levelOfDetail="SUMMARY" conid="500101" symbol="MCD   270617P00260000" underlyingSymbol="MCD"
          assetCategory="OPT" description="MCD 17JUN27 260 P" currency="USD" position="1"
          positionValue="620.00" costBasisMoney="700.00" fifoPnlUnrealized="0" fxRateToBase="4.00" multiplier="100" expiry="20270617" />
        <OpenPosition levelOfDetail="SUMMARY" conid="500102" symbol="MCD   270617P00240000" underlyingSymbol="MCD"
          assetCategory="OPT" description="MCD 17JUN27 240 P" currency="USD" position="-1"
          positionValue="-270.00" costBasisMoney="-250.00" fifoPnlUnrealized="0" fxRateToBase="4.00" multiplier="100" expiry="20270617" />
        <OpenPosition levelOfDetail="LOT" conid="500101" symbol="MCD   270617P00260000" underlyingSymbol="MCD"
          assetCategory="OPT" description="MCD 17JUN27 260 P" currency="USD" position="1"
          openDateTime="20261209;154512" costBasisMoney="700.00" fifoPnlUnrealized="0" fxRateToBase="4.00" multiplier="100" expiry="20270617" />
        <OpenPosition levelOfDetail="LOT" conid="500102" symbol="MCD   270617P00240000" underlyingSymbol="MCD"
          assetCategory="OPT" description="MCD 17JUN27 240 P" currency="USD" position="-1"
          openDateTime="20261209;154512" costBasisMoney="-250.00" fifoPnlUnrealized="0" fxRateToBase="4.00" multiplier="100" expiry="20270617" />
      </OpenPositions>
      <Trades>
        <Trade levelOfDetail="EXECUTION" tradeID="1" conid="500101" underlyingSymbol="MCD" assetCategory="OPT"
          currency="USD" tradeDate="20261106" buySell="BUY" openCloseIndicator="O" quantity="1" proceeds="-900" ibCommission="-1" fxRateToBase="4.0" />
        <Trade levelOfDetail="EXECUTION" tradeID="2" conid="500101" underlyingSymbol="MCD" assetCategory="OPT"
          currency="USD" tradeDate="20261115" buySell="SELL" openCloseIndicator="" quantity="-1" proceeds="850" ibCommission="-1" fxRateToBase="4.0" />
        <Trade levelOfDetail="ORDER" tradeID="3" conid="500101" underlyingSymbol="MCD" assetCategory="OPT"
          currency="USD" tradeDate="20261209" buySell="BUY" openCloseIndicator="O" quantity="1" proceeds="-700" ibCommission="0" fxRateToBase="4.0" />
      </Trades>
    </FlexStatement>
  </FlexStatements>
</FlexQueryResponse>
"""
        snap = parse_flex_statement_xml(xml_quirks)
        # SUMMARY + LOT must NOT double-count into 4 legs — strictly 1 Bear Put Spread!
        self.assertEqual(len(snap["positions"]), 1)
        mcd = snap["positions"][0]
        self.assertEqual(mcd["instrument"], "option_spread")
        self.assertEqual(mcd["open_date"], "2026-12-09")  # Harvested from LOT row, NOT Nov 6!
        self.assertAlmostEqual(mcd["cost_basis_usd"], 450.0, places=2)
        self.assertAlmostEqual(mcd["position_value_usd"], 350.0, places=2)
        # Placeholder fifoPnlUnrealized="0" overridden by exact Mark - Cost = $350.00 - $450.00 = -$100.00!
        self.assertAlmostEqual(mcd["unrealized_pnl_usd"], -100.0, places=2)
        diff = preview_flex_reconciliation(snap, [])
        self.assertIn("Cost $450.00 -> Mark $350.00", diff["new_open_positions"][0]["detail"])
        self.assertIn("-100.00", diff["new_open_positions"][0]["detail"])

        # Case B: ORDER-only <Trade> rows with blank openCloseIndicator + older Nov 6 round-trip
        # Same-side newest-first matching must recover Dec 10 open date & exact cost ($908), NOT Nov 6!
        xml_order_only = """<?xml version="1.0" encoding="UTF-8"?>
<FlexQueryResponse queryName="OptionsLabOrderOnly" type="AF">
  <FlexStatements count="1">
    <FlexStatement accountId="U1122334" fromDate="20261101" toDate="20261225" whenGenerated="20261227;120000">
      <AccountInformation currency="PLN" />
      <ChangeInNAV currency="PLN" endingValue="80000.00" />
      <OpenPositions>
        <OpenPosition levelOfDetail="SUMMARY" conid="600201" symbol="QQQ   270617P00600000" underlyingSymbol="QQQ"
          assetCategory="OPT" description="QQQ 17JUN27 600 P" currency="USD" position="1"
          positionValue="1500.00" fifoPnlUnrealized="0" fxRateToBase="4.00" multiplier="100" expiry="20270617" />
        <OpenPosition levelOfDetail="SUMMARY" conid="600202" symbol="QQQ   270617P00540000" underlyingSymbol="QQQ"
          assetCategory="OPT" description="QQQ 17JUN27 540 P" currency="USD" position="-1"
          positionValue="-800.00" fifoPnlUnrealized="0" fxRateToBase="4.00" multiplier="100" expiry="20270617" />
      </OpenPositions>
      <Trades>
        <Trade levelOfDetail="ORDER" tradeID="10" conid="600201" underlyingSymbol="QQQ" assetCategory="OPT"
          currency="USD" tradeDate="20261106" buySell="BUY" openCloseIndicator="" quantity="1" proceeds="-1200" ibCommission="-1" fxRateToBase="4.0" />
        <Trade levelOfDetail="ORDER" tradeID="11" conid="600201" underlyingSymbol="QQQ" assetCategory="OPT"
          currency="USD" tradeDate="20261120" buySell="SELL" openCloseIndicator="" quantity="-1" proceeds="1050" ibCommission="-1" fxRateToBase="4.0" />
        <Trade levelOfDetail="ORDER" tradeID="12" conid="600201" underlyingSymbol="QQQ" assetCategory="OPT"
          currency="USD" tradeDate="20261210" buySell="BUY" openCloseIndicator="" quantity="1" proceeds="-1700" ibCommission="-1" fxRateToBase="4.0" />
        <Trade levelOfDetail="ORDER" tradeID="13" conid="600202" underlyingSymbol="QQQ" assetCategory="OPT"
          currency="USD" tradeDate="20261210" buySell="SELL" openCloseIndicator="" quantity="-1" proceeds="794" ibCommission="-1" fxRateToBase="4.0" />
      </Trades>
    </FlexStatement>
  </FlexStatements>
</FlexQueryResponse>
"""
        snap_ord = parse_flex_statement_xml(xml_order_only)
        self.assertEqual(len(snap_ord["positions"]), 1)
        qqq = snap_ord["positions"][0]
        self.assertEqual(qqq["open_date"], "2026-12-10")
        # Dec 10 cost = (1700 + 1) - (794 - 1) = $908.00 USD; Mark = $700.00 -> Unrl = -$208.00 USD!
        self.assertAlmostEqual(qqq["cost_basis_usd"], 908.0, places=2)
        self.assertAlmostEqual(qqq["unrealized_pnl_usd"], -208.0, places=2)

        # Case C: Missing costBasisMoney AND no Trades -> NEVER mark placeholder fifoPnlUnrealized="0" as Exact $0!
        xml_no_cost = xml_order_only.split("<Trades>")[0] + "<Trades></Trades></FlexStatement></FlexStatements></FlexQueryResponse>"
        snap_nc = parse_flex_statement_xml(xml_no_cost)
        self.assertFalse(snap_nc["positions"][0]["has_cost_basis"])
        self.assertFalse(snap_nc["positions"][0]["has_unrealized_pnl"])
        self.assertTrue(any("Flex XML schema check:" in w for w in snap_nc["warnings"]))
        # Verify zero-secret schema check never leaks account ID
        self.assertNotIn("U1122334", " ".join(snap_nc["warnings"]))

    def test_pit38_tax_csv_exports_ibkr_commissions_fx_and_pln_base_pnl(self) -> None:
        from options_lab.app.journal import export_positions_csv

        xml_pln_closed = """<?xml version="1.0" encoding="UTF-8"?>
<FlexQueryResponse queryName="OptionsLabTax" type="AF">
  <FlexStatements count="1">
    <FlexStatement accountId="U1122334" fromDate="20261201" toDate="20261226" whenGenerated="20261227;120000">
      <AccountInformation currency="PLN" />
      <ChangeInNAV currency="PLN" endingValue="80000.00" />
      <Trades>
        <Trade levelOfDetail="EXECUTION" tradeID="T777888" symbol="XSP  261222P00580000" underlyingSymbol="XSP"
          assetCategory="OPT" description="XSP 22DEC26 580 P" currency="USD" tradeDate="20261222"
          buySell="BUY" openCloseIndicator="C" quantity="1" tradePrice="0.50" proceeds="-50.0"
          ibCommission="-1.25" fifoPnlRealized="100.0" fxRateToBase="4.10" />
      </Trades>
    </FlexStatement>
  </FlexStatements>
</FlexQueryResponse>
"""
        snap = parse_flex_statement_xml(xml_pln_closed)
        with tempfile.TemporaryDirectory() as tmp:
            pos_path = Path(tmp) / "positions.json"
            apply_flex_reconciliation(pos_path, snap)
            rows = load_positions(pos_path)
            self.assertEqual(len(rows), 1)
            r = rows[0]
            self.assertEqual(r.source, "ibkr_flex")
            self.assertEqual(r.broker_ref, "IBKR-TRD:T777888")
            self.assertAlmostEqual(r.commission_usd or 0.0, -1.25, places=2)
            self.assertAlmostEqual(r.fx_rate_to_base or 0.0, 4.10, places=2)
            self.assertEqual(r.base_currency, "PLN")
            # Net realized USD = 100.0 - 1.25 = 98.75; Net realized PLN = (100 - 1.25) * 4.10 = 404.88
            self.assertAlmostEqual(r.realized_pnl_usd or 0.0, 98.75, places=2)
            self.assertAlmostEqual(r.realized_pnl_base or 0.0, 404.88, places=2)

            csv_out = export_positions_csv(rows)
            self.assertIn("Source,BrokerRef,CommissionUSD,FxRateToBase,BaseCurrency,RealizedPnLBase,BrokerUnrealizedPnLUSD", csv_out)
            self.assertIn("ibkr_flex,IBKR-TRD:T777888,-1.25,4.1,PLN,404.88,", csv_out)

    def test_position_editing_fx_sync_pit38_tax_chart_mark_and_stale_status(self) -> None:
        from options_lab.app.journal import compute_pit38_summary, export_positions_csv
        from options_lab.app.visualizer import build_position_chart_payload

        pln_xml = """<?xml version="1.0" encoding="UTF-8"?>
<FlexQueryResponse queryName="OptionsLabTaxAndSync" type="AF">
  <FlexStatements count="1">
    <FlexStatement accountId="U5566778" fromDate="20261201" toDate="20261226" whenGenerated="20261227;120000">
      <AccountInformation currency="PLN" />
      <ChangeInNAV currency="PLN" endingValue="80000.00" />
      <OpenPositions>
        <OpenPosition levelOfDetail="SUMMARY" conid="500101" symbol="MCD   270617P00260000" underlyingSymbol="MCD"
          assetCategory="OPT" description="MCD 17JUN27 260 P" currency="USD" position="1"
          positionValue="620.00" costBasisMoney="700.00" fifoPnlUnrealized="0" fxRateToBase="3.95" multiplier="100" expiry="20270617" />
        <OpenPosition levelOfDetail="SUMMARY" conid="500102" symbol="MCD   270617P00240000" underlyingSymbol="MCD"
          assetCategory="OPT" description="MCD 17JUN27 240 P" currency="USD" position="-1"
          positionValue="-270.00" costBasisMoney="-250.00" fifoPnlUnrealized="0" fxRateToBase="3.95" multiplier="100" expiry="20270617" />
      </OpenPositions>
      <Trades>
        <Trade levelOfDetail="EXECUTION" tradeID="T91001" symbol="XSP  261222P00580000" underlyingSymbol="XSP"
          assetCategory="OPT" description="XSP 22DEC26 580 P" currency="USD" tradeDate="20261222"
          buySell="BUY" openCloseIndicator="C" quantity="1" tradePrice="0.50" proceeds="-50.0"
          ibCommission="-1.00" fifoPnlRealized="201.0" fxRateToBase="4.00" />
      </Trades>
    </FlexStatement>
  </FlexStatements>
</FlexQueryResponse>
"""
        snap = parse_flex_statement_xml(pln_xml)
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            cache_dir = tdir / "cache"
            cache_dir.mkdir()
            (cache_dir / "MCD_30y_1d.csv").write_text(
                "date,open,high,low,close\n"
                + "\n".join(f"2026-11-{d:02d},280.0,285.0,278.0,282.0" for d in range(1, 29))
                + "\n2026-12-26,286.0,290.0,285.0,288.0\n",
                encoding="utf-8",
            )
            ctrl = SignalAppController(
                ROOT,
                profile_name="small_20k",
                db_path=tdir / "signals.db",
                positions_path=tdir / "positions.json",
                alerts_cfg_path=tdir / "alerts.json",
                cache_dir=cache_dir,
            )
            # Pre-seed an external IKE tax-free closed trade in 2026 so PIT-38 separates taxable vs 0% IKE
            save_positions(
                ctrl.positions_path,
                [
                    Position(
                        id="HAA-2026-11-30-SPXS",
                        sleeve="haa",
                        status="closed",
                        symbol="SPXS",
                        category="IKE_External",
                        instrument="etf_ucits",
                        direction="long",
                        qty=10,
                        entry_date="2026-06-01",
                        exit_date="2026-11-30",
                        buying_power_usd=5000.0,
                        risk_usd=750.0,
                        realized_pnl_usd=500.0,
                        source="ike_external",
                        base_currency="PLN",
                        realized_pnl_base=2000.0,
                    )
                ],
            )
            srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(ctrl))
            port = srv.server_address[1]
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                hdrs = {
                    "Host": f"127.0.0.1:{port}",
                    "Origin": f"http://127.0.0.1:{port}",
                    "Content-Type": "application/json",
                    "X-OptionsLab-Client": "1",
                }
                captured_board: dict[str, object] = {}
                with (
                    mock.patch.object(ctrl.broker, "fetch_snapshot", return_value=snap),
                    mock.patch.object(ctrl, "update_strategy_board_settings", side_effect=lambda b: captured_board.update(b)),
                ):
                    # 1. Sync with update_usd_pln=True updates FX rate (3.95) in HAA settings
                    conn.request(
                        "POST",
                        "/api/broker/sync",
                        body=json.dumps({"update_haa_ibkr": True, "update_usd_pln": True}),
                        headers=hdrs,
                    )
                    r1 = conn.getresponse()
                    d1 = json.loads(r1.read().decode("utf-8"))
                    self.assertEqual(r1.status, 200)
                    self.assertTrue(d1["diff"]["updated_usd_pln_rate"])
                    self.assertEqual(captured_board["usd_pln_rate"], 3.95)

                    # 2. Edit synced MCD position (change sleeve + set Stop/K1/Target/Notes)
                    open_mcd = next(p for p in load_positions(ctrl.positions_path) if p.symbol == "MCD")
                    conn.request(
                        "POST",
                        "/api/positions/edit",
                        body=json.dumps(
                            {
                                "id": open_mcd.id,
                                "sleeve": "vix_curl",
                                "stop_price": 305.5,
                                "k1_price": 265.0,
                                "target_price": 240.0,
                                "notes": "Custom structural levels",
                            }
                        ),
                        headers=hdrs,
                    )
                    r2 = conn.getresponse()
                    d2 = json.loads(r2.read().decode("utf-8"))
                    self.assertEqual(r2.status, 200)
                    self.assertEqual(d2["result"]["stop_price"], 305.5)

                    # Re-syncing IBKR Flex MUST NEVER overwrite user's edited Sleeve, Stop, K1, Target, or Notes!
                    apply_flex_reconciliation(ctrl.positions_path, snap, cache_dir=cache_dir)
                    after_resync = next(p for p in load_positions(ctrl.positions_path) if p.id == open_mcd.id)
                    self.assertEqual(after_resync.sleeve, "vix_curl")
                    self.assertEqual(after_resync.stop_price, 305.5)
                    self.assertEqual(after_resync.k1_price, 265.0)
                    self.assertEqual(after_resync.target_price, 240.0)
                    self.assertEqual(after_resync.notes, "Custom structural levels")

                    # 3. Position chart payload includes exact IBKR mark (Cost $450 -> Mark $350, -$100)
                    chart = build_position_chart_payload(after_resync, cache_dir, live_price=288.0)
                    pm = chart["position_mark"]
                    self.assertEqual(pm["buying_power_usd"], 450.0)
                    self.assertEqual(pm["broker_unrealized_pnl_usd"], -100.0)
                    self.assertEqual(pm["est_mark_value_usd"], 350.0)

                    # 4. PIT-38 tax summary separates IBKR taxable (+800 PLN -> 152 PLN 19% Belka) vs IKE (2000 PLN 0% tax)
                    all_pos = load_positions(ctrl.positions_path)
                    tax = compute_pit38_summary(all_pos)
                    self.assertIn("2026", tax)
                    self.assertEqual(tax["2026"]["taxable_trades"], 1)
                    self.assertAlmostEqual(tax["2026"]["taxable_pnl_pln"], 800.0, places=2)
                    self.assertAlmostEqual(tax["2026"]["est_belka_tax_pln"], 152.0, places=2)
                    self.assertEqual(tax["2026"]["ike_taxfree_trades"], 1)
                    self.assertAlmostEqual(tax["2026"]["ike_taxfree_pnl_pln"], 2000.0, places=2)

                    # Year-filtered taxable-only CSV excludes open MCD and excludes IKE SPXS!
                    conn.request("GET", "/api/journal/export.csv?year=2026&taxable_only=1", headers={"Host": f"127.0.0.1:{port}"})
                    rcsv = conn.getresponse()
                    csv_body = rcsv.read().decode("utf-8")
                    self.assertEqual(rcsv.status, 200)
                    self.assertIn("XSP", csv_body)
                    self.assertNotIn("SPXS", csv_body)
                    self.assertNotIn("MCD", csv_body)
                    self.assertEqual(export_positions_csv(all_pos, year="2025", taxable_only=True).count("\n"), 1)

                    # 5. Stale sync detection (>24h ago sets is_stale=True)
                    ctrl.db.set_meta(
                        "broker_status_json",
                        json.dumps({"masked_account_id": "U***778", "last_sync_at": "2026-12-20T12:00:00+00:00", "base_currency": "PLN", "net_liquidation_base": 80000.0}),
                    )
                    st = ctrl.get_broker_status()
                    self.assertTrue(st["is_stale"])
                    self.assertGreater(st["age_hours"] or 0.0, 24.0)
                conn.close()
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
