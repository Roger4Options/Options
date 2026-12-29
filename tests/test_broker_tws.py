"""
Offline mocked unit & HTTP integration tests for read-only IBKR Gateway / TWS
live option chains, Greeks, liquidity/OI guardrails, and Spread Auditor auto-fill.

Uses 100% synthetic dummy identifiers (DU100789 -> DU***789) and zero live sockets.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import threading
import types
import unittest
import urllib.error
import urllib.request
from dataclasses import dataclass
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from options_lab.app.market_feed import LiveQuote  # noqa: E402
from options_lab.app.valuation import _estimate_open_unrealized  # noqa: E402
from options_lab.app.web import SignalAppController, _make_handler  # noqa: E402
from options_lab.broker.ibkr_tws import (  # noqa: E402
    IBKRTWSAdapter,
    IBKRTWSConfig,
    validate_loopback_host,
    validate_tws_port,
)
from options_lab.broker.quote_chain import (  # noqa: E402
    build_jade_lizard_legs,
    build_jdb_spread_legs,
    build_vix_curl_b1_legs,
    default_jdb_expiry,
    parse_timeflies_combo_legs,
    quote_option_chain,
)
from options_lab.portfolio.positions import Position  # noqa: E402


@dataclass
class _FakeContract:
    symbol: str
    lastTradeDateOrContractMonth: str = ""
    strike: float = 0.0
    right: str = ""
    exchange: str = "SMART"
    currency: str = "USD"
    tradingClass: str = ""
    conId: int = 0


@dataclass
class _FakeGreeks:
    impliedVol: float = 0.22
    delta: float = -0.35
    gamma: float = 0.015
    theta: float = -0.04
    vega: float = 0.18
    undPrice: float = 285.0


@dataclass
class _FakeTicker:
    contract: _FakeContract
    bid: float | None = None
    ask: float | None = None
    last: float | None = None
    close: float | None = None
    volume: int | None = 500
    callOpenInterest: int | None = None
    putOpenInterest: int | None = None
    openInterest: int | None = None
    modelGreeks: _FakeGreeks | None = None

    def marketPrice(self) -> float:
        return float(self.last or self.close or 0.0)


def _make_fake_ib_module(
    *,
    spot: float,
    quote_map: dict[tuple[float, str], dict[str, Any]],
    accounts: list[str] | None = None,
    connect_error: Exception | None = None,
    recorder: dict[str, Any] | None = None,
) -> Any:
    """Create a drop-in fake `ib_async` module for 100% offline deterministic testing."""
    rec = recorder if recorder is not None else {}

    class _FakeIB:
        def __init__(self) -> None:
            self.connected = False

        def connect(self, host: str, port: int, *, clientId: int, readonly: bool, timeout: float) -> None:
            rec["connect_args"] = {
                "host": host,
                "port": port,
                "clientId": clientId,
                "readonly": readonly,
                "timeout": timeout,
            }
            if connect_error is not None:
                raise connect_error
            self.connected = True

        def reqMarketDataType(self, mdt: int) -> None:
            rec["market_data_type"] = mdt

        def managedAccounts(self) -> list[str]:
            return list(accounts or ["DU100789"])

        def qualifyContracts(self, *contracts: _FakeContract) -> list[_FakeContract]:
            out = []
            for idx, c in enumerate(contracts, start=1):
                c.conId = 700000 + idx
                out.append(c)
            return out

        def reqTickers(self, *contracts: _FakeContract) -> list[_FakeTicker]:
            tickers: list[_FakeTicker] = []
            for c in contracts:
                if not c.right:
                    tickers.append(_FakeTicker(contract=c, last=spot, close=spot))
                    continue
                q = quote_map.get((round(c.strike, 2), c.right), {})
                g = _FakeGreeks(
                    impliedVol=float(q.get("iv", 0.24)),
                    delta=float(q.get("delta", -0.30 if c.right == "P" else 0.30)),
                    gamma=float(q.get("gamma", 0.012)),
                    theta=float(q.get("theta", -0.05)),
                    vega=float(q.get("vega", 0.14)),
                    undPrice=spot,
                )
                oi = q.get("oi", 450)
                tickers.append(
                    _FakeTicker(
                        contract=c,
                        bid=q.get("bid"),
                        ask=q.get("ask"),
                        last=q.get("last"),
                        volume=q.get("vol", 210),
                        callOpenInterest=oi if c.right == "C" else None,
                        putOpenInterest=oi if c.right == "P" else None,
                        modelGreeks=g,
                    )
                )
            return tickers

        def disconnect(self) -> None:
            self.connected = False
            rec["disconnected"] = True

    mod = types.SimpleNamespace(
        IB=_FakeIB,
        Option=lambda **kw: _FakeContract(**kw),
        Stock=lambda **kw: _FakeContract(**kw),
        Index=lambda **kw: _FakeContract(**kw),
    )
    return mod


class TestIBKRTWSAdapterSecurityAndChains(unittest.TestCase):
    def test_loopback_host_and_paper_port_guards(self) -> None:
        for ok_h in ("127.0.0.1", "localhost", "::1"):
            self.assertEqual(validate_loopback_host(ok_h), ok_h)
        for bad_h in ("0.0.0.0", "192.168.1.10", "evil.example", "127.0.0.1.evil.example", ""):
            with self.assertRaises(ValueError):
                validate_loopback_host(bad_h)

        self.assertEqual(validate_tws_port(7497), (7497, "PAPER"))
        self.assertEqual(validate_tws_port(4002), (4002, "PAPER"))
        for bad_p in (7496, 4001, 6379, 5432, 8080, 22):
            with self.assertRaises(ValueError):
                validate_tws_port(bad_p, allow_live_read=False)
        self.assertEqual(validate_tws_port(7496, allow_live_read=True), (7496, "LIVE"))
        self.assertEqual(validate_tws_port(4001, allow_live_read=True), (4001, "LIVE"))

    def test_probe_connection_enforces_readonly_and_masks_account(self) -> None:
        rec: dict[str, Any] = {}
        fake_mod = _make_fake_ib_module(spot=600.0, quote_map={}, accounts=["DU100789"], recorder=rec)
        adapter = IBKRTWSAdapter(
            IBKRTWSConfig(host="127.0.0.1", port=7497, client_id=41, market_data_type=1),
            ib_module_loader=lambda: fake_mod,
        )
        st = adapter.probe_connection()
        self.assertTrue(st["installed"])
        self.assertTrue(st["connected"])
        self.assertTrue(st["read_only"])
        self.assertEqual(st["account_mode"], "PAPER")
        self.assertEqual(st["masked_account_id"], "DU***789")
        self.assertNotIn("DU100789", json.dumps(st))
        self.assertTrue(rec["connect_args"]["readonly"])
        self.assertEqual(rec["connect_args"]["port"], 7497)
        self.assertTrue(rec.get("disconnected"))

    def test_jdb_spread_live_quotes_and_liquidity_oi_warnings(self) -> None:
        # Liquid spread passes 3x+ R/R and populates Spread Auditor automatically
        fake_ok = _make_fake_ib_module(
            spot=280.0,
            quote_map={
                (260.0, "P"): {"bid": 5.40, "ask": 5.60, "oi": 650, "iv": 0.25, "delta": -0.34, "theta": -0.03},
                (240.0, "P"): {"bid": 2.40, "ask": 2.50, "oi": 420, "iv": 0.27, "delta": -0.17, "theta": -0.02},
            },
        )
        adapter = IBKRTWSAdapter(
            IBKRTWSConfig(port=7497, market_data_type=1),
            ib_module_loader=lambda: fake_ok,
        )
        legs = build_jdb_spread_legs("MCD", "short", 260.0, 240.0, expiry="2027-06-18")
        res = quote_option_chain(
            adapter,
            symbol="MCD",
            strategy="jdb_spread",
            legs=legs,
            price_kind="debit",
            fallback_spot=280.0,
            strategy_meta={"direction": "short", "risk_usd": 400.0},
        )
        self.assertTrue(res["connected"])
        self.assertEqual(res["pricing_source"], "ibkr_live")
        self.assertTrue(res["liquidity_ok"])
        self.assertTrue(res["oi_ok"])
        self.assertAlmostEqual(res["net_mid"], 3.05, places=2)
        audit = res["strategy_checks"]["spread_audit"]
        assert isinstance(audit, dict)
        self.assertEqual(audit["verdict"], "PASS_5X")
        self.assertEqual(audit["contracts_1r"], 1)

        # Illiquid spread (>5% half-spread and OI < 100) must raise explicit warnings
        fake_bad = _make_fake_ib_module(
            spot=280.0,
            quote_map={
                (260.0, "P"): {"bid": 4.00, "ask": 5.20, "oi": 45, "iv": 0.25, "delta": -0.34},
                (240.0, "P"): {"bid": 1.80, "ask": 2.20, "oi": 80, "iv": 0.27, "delta": -0.17},
            },
        )
        bad_adapter = IBKRTWSAdapter(IBKRTWSConfig(port=7497, market_data_type=3), ib_module_loader=lambda: fake_bad)
        bad_res = quote_option_chain(
            bad_adapter,
            symbol="MCD",
            strategy="jdb_spread",
            legs=legs,
            price_kind="debit",
            fallback_spot=280.0,
            strategy_meta={"direction": "short", "risk_usd": 500.0},
        )
        self.assertEqual(bad_res["pricing_source"], "ibkr_delayed")
        self.assertFalse(bad_res["liquidity_ok"])
        self.assertFalse(bad_res["oi_ok"])
        self.assertEqual(bad_res["min_open_interest"], 45)
        self.assertGreater(bad_res["max_half_spread_pct"], 5.0)
        self.assertTrue(any("wide half-spread" in w for w in bad_res["warnings"]))
        self.assertTrue(any("low open interest" in w for w in bad_res["warnings"]))

    def test_jade_lizard_live_upside_risk_pass_and_fail(self) -> None:
        legs = build_jade_lizard_legs("XSP", "2027-01-22", 575.0, 590.0, 610.0, 613.0, lots=1)
        # Net Credit = (5.20 - 2.40) + (1.70 - 0.80) = 3.70 >= Call Width 3.0 -> PASS!
        fake_pass = _make_fake_ib_module(
            spot=600.0,
            quote_map={
                (575.0, "P"): {"bid": 2.35, "ask": 2.45, "oi": 500},
                (590.0, "P"): {"bid": 5.10, "ask": 5.30, "oi": 900},
                (610.0, "C"): {"bid": 1.65, "ask": 1.75, "oi": 700},
                (613.0, "C"): {"bid": 0.78, "ask": 0.82, "oi": 400},
            },
        )
        ad_pass = IBKRTWSAdapter(IBKRTWSConfig(port=4002, market_data_type=1), ib_module_loader=lambda: fake_pass)
        r_pass = quote_option_chain(
            ad_pass, symbol="XSP", strategy="jade_lizard", legs=legs, price_kind="credit", fallback_spot=600.0
        )
        self.assertTrue(r_pass["strategy_checks"]["no_upside_risk"])
        self.assertEqual(r_pass["strategy_checks"]["verdict"], "PASS_ZERO_UPSIDE_RISK")
        self.assertAlmostEqual(float(r_pass["strategy_checks"]["mid_credit_per_lot"]), 3.70, places=2)  # type: ignore[arg-type]

        # Lower credit: (3.20 - 1.90) + (1.20 - 0.70) = 1.80 < Call Width 3.0 -> FAIL!
        fake_fail = _make_fake_ib_module(
            spot=600.0,
            quote_map={
                (575.0, "P"): {"bid": 1.85, "ask": 1.95, "oi": 500},
                (590.0, "P"): {"bid": 3.15, "ask": 3.25, "oi": 900},
                (610.0, "C"): {"bid": 1.18, "ask": 1.22, "oi": 700},
                (613.0, "C"): {"bid": 0.68, "ask": 0.72, "oi": 400},
            },
        )
        ad_fail = IBKRTWSAdapter(IBKRTWSConfig(port=4002, market_data_type=1), ib_module_loader=lambda: fake_fail)
        r_fail = quote_option_chain(
            ad_fail, symbol="XSP", strategy="jade_lizard", legs=legs, price_kind="credit", fallback_spot=600.0
        )
        self.assertFalse(r_fail["strategy_checks"]["no_upside_risk"])
        self.assertEqual(r_fail["strategy_checks"]["verdict"], "FAIL_UPSIDE_RISK")
        self.assertTrue(any("upside risk check FAILED" in w for w in r_fail["warnings"]))

    def test_timeflies_5leg_and_vix_curl_b1_live_chains(self) -> None:
        tf_legs = parse_timeflies_combo_legs(
            "XSP",
            "2027-01-08",
            "2027-01-15",
            "-1x 2027-01-08 595P / +1x 2027-01-15 590P",
            "+1x 605C / -2x 610C / +1x 617C (2027-01-08)",
            lots=1,
        )
        self.assertEqual(len(tf_legs), 5)
        fake_tf = _make_fake_ib_module(
            spot=600.0,
            quote_map={
                (595.0, "P"): {"bid": 3.10, "ask": 3.20, "oi": 800, "theta": -0.35},
                (590.0, "P"): {"bid": 4.40, "ask": 4.50, "oi": 600, "theta": -0.22},
                (605.0, "C"): {"bid": 2.90, "ask": 3.00, "oi": 900, "theta": -0.28},
                (610.0, "C"): {"bid": 1.35, "ask": 1.45, "oi": 1200, "theta": -0.22},
                (617.0, "C"): {"bid": 0.38, "ask": 0.42, "oi": 500, "theta": -0.09},
            },
        )
        ad_tf = IBKRTWSAdapter(IBKRTWSConfig(port=7497, market_data_type=1), ib_module_loader=lambda: fake_tf)
        tf_res = quote_option_chain(
            ad_tf, symbol="XSP", strategy="timeflies", legs=tf_legs, price_kind="debit", fallback_spot=600.0
        )
        self.assertEqual(len(tf_res["legs"]), 5)
        self.assertEqual(tf_res["strategy_checks"]["verdict"], "PASS_LIQUID")
        self.assertIsNotNone(tf_res["net_greeks"]["theta"])

        b1_legs = build_vix_curl_b1_legs("XSP", "2027-01-29", 570.0, 560.0, qty=1)
        fake_b1 = _make_fake_ib_module(
            spot=585.0,
            quote_map={
                (570.0, "P"): {"bid": 6.10, "ask": 6.30, "oi": 1100},
                (560.0, "P"): {"bid": 3.45, "ask": 3.55, "oi": 950},
            },
        )
        ad_b1 = IBKRTWSAdapter(IBKRTWSConfig(port=7497, market_data_type=1), ib_module_loader=lambda: fake_b1)
        b1_res = quote_option_chain(
            ad_b1, symbol="XSP", strategy="vix_curl_b1", legs=b1_legs, price_kind="credit", fallback_spot=585.0
        )
        self.assertAlmostEqual(b1_res["net_mid"], 2.70, places=2)
        self.assertEqual(b1_res["strategy_checks"]["credit_usd"], 270.0)
        self.assertEqual(b1_res["strategy_checks"]["bpr_usd"], 730.0)

    def test_offline_bs_fallback_when_ib_async_missing_or_disconnected(self) -> None:
        legs = build_jdb_spread_legs("QQQ", "short", 480.0, 440.0, expiry=default_jdb_expiry(dt.date(2026, 12, 28)))
        with mock.patch("options_lab.broker.ibkr_tws.is_ib_async_installed", return_value=False):
            ad = IBKRTWSAdapter(IBKRTWSConfig(port=7497))
            st = ad.probe_connection()
            self.assertFalse(st["installed"])
            self.assertFalse(st["connected"])
            res = quote_option_chain(
                ad,
                symbol="QQQ",
                strategy="jdb_spread",
                legs=legs,
                price_kind="debit",
                fallback_spot=500.0,
                fallback_iv_pct=25.0,
                today=dt.date(2026, 12, 28),
            )
            self.assertFalse(res["connected"])
            self.assertEqual(res["pricing_source"], "bs_estimate")
            self.assertEqual(len(res["legs"]), 2)
            self.assertTrue(any("ib_async" in w for w in res["warnings"]))

        # Also test socket refusal fallback when ib_async IS installed
        fake_err = _make_fake_ib_module(spot=500.0, quote_map={}, connect_error=ConnectionRefusedError("TWS closed"))
        ad_off = IBKRTWSAdapter(IBKRTWSConfig(port=7497), ib_module_loader=lambda: fake_err)
        res_off = quote_option_chain(
            ad_off,
            symbol="QQQ",
            strategy="jdb_spread",
            legs=legs,
            price_kind="debit",
            fallback_spot=500.0,
            today=dt.date(2026, 12, 28),
        )
        self.assertFalse(res_off["connected"])
        self.assertEqual(res_off["pricing_source"], "bs_estimate")
        self.assertTrue(any("offline" in w.lower() for w in res_off["warnings"]))

    def test_valuation_prefers_live_tws_mark_over_flex_and_bs(self) -> None:
        pos = Position(
            id="JDB-2026-12-28-MCD",
            sleeve="jdb",
            status="open",
            symbol="MCD",
            category="US_MegaCap",
            instrument="option_spread",
            direction="short",
            qty=1,
            entry_date="2026-12-10",
            buying_power_usd=400.0,
            risk_usd=400.0,
            entry_price=285.0,
            broker_unrealized_pnl_usd=-50.0,
            broker_mark_as_of="2026-12-27",
        )
        q = LiveQuote("MCD", 280.0, 282.0, 279.0, 281.0, -0.36, "REGULAR", "2026-12-28T15:00:00")
        live_mk = _estimate_open_unrealized(pos, q, live_tws_pnl_usd=185.0, live_tws_source="ibkr_live")
        self.assertEqual(live_mk["unrealized_pnl_usd"], 185.0)
        self.assertEqual(live_mk["pricing_source"], "ibkr_live")
        self.assertFalse(live_mk["is_estimate"])
        self.assertIn("LIVE IBKR TWS", live_mk["mark_note"])

        flex_mk = _estimate_open_unrealized(pos, q)
        self.assertEqual(flex_mk["unrealized_pnl_usd"], -50.0)
        self.assertEqual(flex_mk["pricing_source"], "ibkr_flex")

    def test_holiday_expiry_snapping_none_qualify_and_error_10197_diagnostic(self) -> None:
        # Juneteenth 2027 (Fri 2027-06-18 observed) rolls back to Thu 2027-06-17
        self.assertEqual(default_jdb_expiry(dt.date(2026, 12, 28)), "2027-06-17")

        class _FakeEvent:
            def __init__(self) -> None:
                self.handlers: list[Any] = []

            def __iadd__(self, fn: Any) -> _FakeEvent:
                self.handlers.append(fn)
                return self

            def __isub__(self, fn: Any) -> _FakeEvent:
                self.handlers = [h for h in self.handlers if h is not fn]
                return self

            def emit(self, *args: Any) -> None:
                for h in list(self.handlers):
                    h(*args)

        class _SnapIB:
            def __init__(self) -> None:
                self.errorEvent = _FakeEvent()

            def connect(self, *_a: Any, **_kw: Any) -> None:
                pass

            def reqMarketDataType(self, _mdt: int) -> None:
                pass

            def managedAccounts(self) -> list[str]:
                return ["DU100789"]

            def qualifyContracts(self, *contracts: _FakeContract) -> list[_FakeContract | None]:
                out: list[_FakeContract | None] = []
                for c in contracts:
                    if not c.right:
                        c.conId = 756733
                        out.append(c)
                    elif c.lastTradeDateOrContractMonth == "20270617":
                        c.conId = 825900
                        out.append(c)
                    else:
                        out.append(None)  # Holiday expiry 20270618 rejected
                return out

            def reqSecDefOptParams(self, *_a: Any) -> list[Any]:
                return [
                    types.SimpleNamespace(
                        exchange="SMART",
                        tradingClass="SPY",
                        multiplier="100",
                        expirations={"20270617", "20270716"},
                    )
                ]

            def reqTickers(self, *contracts: _FakeContract) -> list[_FakeTicker]:
                self.errorEvent.emit(1, 10197, "No market data during competing live session", None)
                return [_FakeTicker(contract=c) for c in contracts]

            def disconnect(self) -> None:
                pass

        fake_mod = types.SimpleNamespace(
            IB=_SnapIB,
            Option=lambda **kw: _FakeContract(**kw),
            Stock=lambda **kw: _FakeContract(**kw),
            Index=lambda **kw: _FakeContract(**kw),
        )
        ad = IBKRTWSAdapter(IBKRTWSConfig(port=4002, market_data_type=3), ib_module_loader=lambda: fake_mod)
        legs = build_jdb_spread_legs("SPY", "short", 650.0, 620.0, expiry="2027-06-18")
        res = quote_option_chain(
            ad,
            symbol="SPY",
            strategy="jdb_spread",
            legs=legs,
            price_kind="debit",
            fallback_spot=680.0,
            today=dt.date(2026, 12, 28),
        )
        self.assertTrue(res["connected"])
        self.assertEqual(res["pricing_source"], "bs_estimate")
        self.assertGreater(res["net_mid"], 0.0)
        self.assertEqual(res["legs"][0]["expiry"], "2027-06-17")
        self.assertTrue(any("Snapped expiry 2027-06-18 -> 2027-06-17" in w for w in res["warnings"]))
        self.assertTrue(any("Error 10197" in w for w in res["warnings"]))
        self.assertTrue(any("Black-Scholes estimate" in w for w in res["warnings"]))

    def test_connected_empty_ibkr_quotes_without_10197_fall_back_to_bs_estimate(self) -> None:
        # Simulates IBKR Paper connected but returning 0/4 Bid/Ask quotes with no Error 10197
        fake_empty = _make_fake_ib_module(spot=740.0, quote_map={})
        ad = IBKRTWSAdapter(IBKRTWSConfig(port=4002, market_data_type=4), ib_module_loader=lambda: fake_empty)
        legs = build_jade_lizard_legs("XSP", "2027-01-15", 709.0, 726.0, 761.0, 765.0, lots=2)
        res = quote_option_chain(
            ad,
            symbol="XSP",
            strategy="jade_lizard",
            legs=legs,
            price_kind="credit",
            fallback_spot=741.9,
            fallback_iv_pct=18.0,
            strategy_meta={"lots": 2},
            today=dt.date(2026, 12, 29),
        )
        self.assertTrue(res["connected"])
        self.assertEqual(res["account_mode"], "PAPER")
        self.assertEqual(res["pricing_source"], "bs_estimate")
        self.assertGreater(res["net_mid"], 0.0)
        self.assertTrue(res["liquidity_ok"])
        self.assertTrue(any("no Error 10197" in w for w in res["warnings"]))
        self.assertTrue(any("Black-Scholes estimate" in w for w in res["warnings"]))

    def test_client_id_rotation_and_error_326_auto_retry(self) -> None:
        attempted_cids: list[int] = []
        disconnected_count = 0

        class _Busy326IB:
            def connect(self, _host: str, _port: int, *, clientId: int, readonly: bool, timeout: float) -> None:
                assert readonly is True
                attempted_cids.append(clientId)
                if clientId in (41, 42):
                    raise ConnectionError(
                        "Error 326: Unable to connect as the client id is already in use. Retry with a unique client id."
                    )

            def reqMarketDataType(self, _mdt: int) -> None:
                pass

            def managedAccounts(self) -> list[str]:
                return ["DU100789"]

            def disconnect(self) -> None:
                nonlocal disconnected_count
                disconnected_count += 1

        fake_mod = types.SimpleNamespace(IB=_Busy326IB)
        ad = IBKRTWSAdapter(IBKRTWSConfig(port=4002, client_id=41), ib_module_loader=lambda: fake_mod)
        st1 = ad.probe_connection()
        self.assertTrue(st1["connected"])
        self.assertEqual(attempted_cids, [41, 42, 43])
        self.assertEqual(disconnected_count, 3)

        # Next call rotates cleanly to 44 without reusing 43
        st2 = ad.probe_connection()
        self.assertTrue(st2["connected"])
        self.assertEqual(attempted_cids, [41, 42, 43, 44])

    def test_streaming_req_mkt_data_uses_tick_101_cancels_and_clears_has_data(self) -> None:
        calls: dict[str, Any] = {"req": [], "cancel": [], "cleared": False}

        class _HasDataEv:
            def clear(self) -> None:
                calls["cleared"] = True

        class _StreamIB:
            def __init__(self) -> None:
                self.client = types.SimpleNamespace(conn=types.SimpleNamespace(hasData=_HasDataEv()))

            def connect(self, *_a: Any, **_kw: Any) -> None:
                pass

            def reqMarketDataType(self, _mdt: int) -> None:
                pass

            def managedAccounts(self) -> list[str]:
                return ["DU100789"]

            def qualifyContracts(self, *contracts: _FakeContract) -> list[_FakeContract]:
                for i, c in enumerate(contracts, start=1):
                    c.conId = 900000 + i
                return list(contracts)

            def reqMktData(self, contract: _FakeContract, generic_tick_list: str, snapshot: bool, _reg: bool) -> _FakeTicker:
                calls["req"].append((contract.symbol, contract.right, generic_tick_list, snapshot))
                return _FakeTicker(
                    contract=contract,
                    bid=3.80,
                    ask=3.90,
                    putOpenInterest=150 if contract.right == "P" else None,
                    callOpenInterest=180 if contract.right == "C" else None,
                    modelGreeks=_FakeGreeks(impliedVol=0.14, delta=-0.23, theta=-0.09, vega=0.45),
                )

            def cancelMktData(self, contract: _FakeContract) -> None:
                calls["cancel"].append(contract.strike)

            def sleep(self, _sec: float) -> None:
                pass

            def disconnect(self) -> None:
                pass

        fake_mod = types.SimpleNamespace(
            IB=_StreamIB,
            Option=lambda **kw: _FakeContract(**kw),
            Stock=lambda **kw: _FakeContract(**kw),
            Index=lambda **kw: _FakeContract(**kw),
        )
        ad = IBKRTWSAdapter(IBKRTWSConfig(port=4002, market_data_type=4), ib_module_loader=lambda: fake_mod)
        legs = build_jade_lizard_legs("XSP", "2027-01-22", 715.0, 725.0, 765.0, 771.0, lots=1)
        res = quote_option_chain(ad, symbol="XSP", strategy="jade_lizard", legs=legs, price_kind="credit", fallback_spot=739.0)
        self.assertTrue(res["connected"])
        # Index spot XSP is skipped; all 4 option legs requested via streaming snapshot=False with tick '101'
        self.assertEqual(len(calls["req"]), 4)
        self.assertTrue(all(gt == "101" and snap is False for _, _, gt, snap in calls["req"]))
        self.assertEqual(calls["cancel"], [715.0, 725.0, 765.0, 771.0])
        self.assertTrue(calls["cleared"])
        self.assertEqual(res["legs"][0]["open_interest"], 150)


class TestTWSHTTPEndpoints(unittest.TestCase):
    def _post(self, port: int, path: str, body: dict[str, Any], *, with_csrf: bool = True) -> dict[str, Any]:
        headers = {"Content-Type": "application/json"}
        if with_csrf:
            headers["X-OptionsLab-Client"] = "1"
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            data=json.dumps(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_tws_status_connect_and_quote_chain_routes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ctrl = SignalAppController(ROOT, db_path=Path(tmp) / "s.db", positions_path=Path(tmp) / "p.json")
            fake_mod = _make_fake_ib_module(
                spot=280.0,
                quote_map={
                    (260.0, "P"): {"bid": 5.40, "ask": 5.60, "oi": 500},
                    (240.0, "P"): {"bid": 2.40, "ask": 2.50, "oi": 400},
                },
                accounts=["DU200999"],
            )
            ctrl.tws = IBKRTWSAdapter(IBKRTWSConfig(port=7497, market_data_type=1), ib_module_loader=lambda: fake_mod)
            srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(ctrl))
            port = srv.server_address[1]
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/broker/tws/status", timeout=5) as resp:
                    st_data = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(st_data["ok"])
                self.assertTrue(st_data["tws_status"]["read_only"])

                # CSRF block without X-OptionsLab-Client
                with self.assertRaises(urllib.error.HTTPError) as ctx_csrf:
                    self._post(port, "/api/broker/tws/connect", {"host": "127.0.0.1", "port": 7497}, with_csrf=False)
                self.assertEqual(ctx_csrf.exception.code, 403)

                # Reject non-loopback host & live port
                with self.assertRaises(urllib.error.HTTPError) as ctx_host:
                    self._post(port, "/api/broker/tws/connect", {"host": "10.0.0.5", "port": 7497})
                self.assertEqual(ctx_host.exception.code, 400)
                with self.assertRaises(urllib.error.HTTPError) as ctx_live:
                    self._post(port, "/api/broker/tws/connect", {"host": "127.0.0.1", "port": 7496})
                self.assertEqual(ctx_live.exception.code, 400)

                # Valid Paper connect
                conn_res = self._post(port, "/api/broker/tws/connect", {"host": "127.0.0.1", "port": 7497, "market_data_type": 1})
                self.assertTrue(conn_res["ok"])
                self.assertTrue(conn_res["tws_status"]["connected"])
                self.assertEqual(conn_res["tws_status"]["masked_account_id"], "DU***999")
                self.assertEqual(conn_res["state"]["tws_status"]["account_mode"], "PAPER")

                # Live quote chain for JDB spread
                q_res = self._post(
                    port,
                    "/api/broker/quote-chain",
                    {
                        "strategy": "jdb_spread",
                        "symbol": "MCD",
                        "direction": "short",
                        "long_strike": 260,
                        "short_strike": 240,
                        "expiry": "2027-06-18",
                        "spot": 280,
                        "risk_usd": 400,
                    },
                )
                self.assertTrue(q_res["ok"])
                self.assertEqual(q_res["chain"]["pricing_source"], "ibkr_live")
                self.assertEqual(q_res["chain"]["strategy_checks"]["spread_audit"]["verdict"], "PASS_5X")

                # Custom quote chain + invalid strategy error
                cust_res = self._post(
                    port,
                    "/api/broker/quote-chain",
                    {
                        "strategy": "custom",
                        "symbol": "MCD",
                        "price_kind": "debit",
                        "legs": [
                            {"expiry": "2027-06-18", "strike": 260, "right": "P", "action": "BUY", "qty": 1},
                            {"expiry": "2027-06-18", "strike": 240, "right": "P", "action": "SELL", "qty": 1},
                        ],
                    },
                )
                self.assertTrue(cust_res["ok"])
                self.assertEqual(len(cust_res["chain"]["legs"]), 2)

                with self.assertRaises(urllib.error.HTTPError) as ctx_bad:
                    self._post(port, "/api/broker/quote-chain", {"strategy": "unknown_strat"})
                self.assertEqual(ctx_bad.exception.code, 400)

                # Seed strategy board + quote jade_lizard, vix_curl_b1, and timeflies over HTTP
                ctrl.db.set_meta(
                    "strategy_board_json",
                    json.dumps(
                        {
                            "cards": [
                                {
                                    "id": "jade_lizard",
                                    "details": {
                                        "symbol": "XSP",
                                        "regime": {"spot": 600.0, "atm_iv_pct": 19.0},
                                        "ticket": {
                                            "expiry": "2027-01-22",
                                            "lots": 1,
                                            "k_long_put": 575.0,
                                            "k_short_put": 590.0,
                                            "k_short_call": 610.0,
                                            "k_long_call": 613.0,
                                        },
                                    },
                                },
                                {
                                    "id": "vix_curl",
                                    "details": {
                                        "spy_close": 585.0,
                                        "vix_close": 27.0,
                                        "b1": {
                                            "symbol": "XSP",
                                            "expiry": "2027-01-29",
                                            "qty": 1,
                                            "k_short": 570.0,
                                            "k_long": 560.0,
                                        },
                                    },
                                },
                            ]
                        }
                    ),
                )
                ctrl.tws = IBKRTWSAdapter(
                    IBKRTWSConfig(port=7497, market_data_type=1),
                    ib_module_loader=lambda: _make_fake_ib_module(
                        spot=600.0,
                        quote_map={
                            (575.0, "P"): {"bid": 2.35, "ask": 2.45, "oi": 500},
                            (590.0, "P"): {"bid": 5.10, "ask": 5.30, "oi": 900},
                            (610.0, "C"): {"bid": 1.65, "ask": 1.75, "oi": 700},
                            (613.0, "C"): {"bid": 0.78, "ask": 0.82, "oi": 400},
                            (570.0, "P"): {"bid": 6.10, "ask": 6.30, "oi": 1100},
                            (560.0, "P"): {"bid": 3.45, "ask": 3.55, "oi": 950},
                            (595.0, "P"): {"bid": 3.10, "ask": 3.20, "oi": 800},
                            (605.0, "C"): {"bid": 2.90, "ask": 3.00, "oi": 900},
                            (617.0, "C"): {"bid": 0.38, "ask": 0.42, "oi": 500},
                        },
                    ),
                )
                jl_res = self._post(port, "/api/broker/quote-chain", {"strategy": "jade_lizard"})
                self.assertEqual(jl_res["chain"]["strategy_checks"]["verdict"], "PASS_ZERO_UPSIDE_RISK")
                b1_res = self._post(port, "/api/broker/quote-chain", {"strategy": "vix_curl_b1"})
                self.assertEqual(b1_res["chain"]["strategy_checks"]["credit_usd"], 270.0)
                tf_res = self._post(
                    port,
                    "/api/broker/quote-chain",
                    {
                        "strategy": "timeflies",
                        "symbol": "XSP",
                        "front_expiry": "2027-01-08",
                        "back_expiry": "2027-01-15",
                        "combo_a": "-1x 2027-01-08 595P / +1x 2027-01-15 590P",
                        "combo_b": "+1x 605C / -2x 610C / +1x 617C (2027-01-08)",
                    },
                )
                self.assertEqual(len(tf_res["chain"]["legs"]), 5)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_tws_refresh_mtm_http_and_debit_credit_math(self) -> None:
        from options_lab.portfolio.positions import save_positions

        with tempfile.TemporaryDirectory() as tmp:
            ctrl = SignalAppController(ROOT, db_path=Path(tmp) / "s.db", positions_path=Path(tmp) / "p.json")
            save_positions(
                ctrl.positions_path,
                [
                    Position(
                        id="JDB-2026-12-09-MCD-IBKR",
                        sleeve="jdb",
                        status="open",
                        symbol="MCD",
                        category="IBKR_OPT",
                        instrument="option_spread",
                        direction="short",
                        qty=1,
                        entry_date="2026-12-09",
                        buying_power_usd=424.0,
                        risk_usd=424.0,
                        entry_price=282.3,
                        exit_by_date="2027-06-17",
                        notes="IBKR Flex (U***789): MCD 2027-06-17 Bear Put Spread 260P/240P",
                        source="ibkr_flex",
                        broker_unrealized_pnl_usd=-83.55,
                        broker_mark_as_of="2026-12-28",
                    ),
                    Position(
                        id="VIX-2026-12-20-XSP-IBKR",
                        sleeve="vix_curl",
                        status="open",
                        symbol="XSP",
                        category="IBKR_OPT",
                        instrument="option_spread",
                        direction="long",
                        qty=1,
                        entry_date="2026-12-20",
                        buying_power_usd=700.0,  # Width 10 ($1000) - $300 credit
                        risk_usd=700.0,
                        exit_by_date="2027-01-29",
                        notes="IBKR Flex (U***789): XSP 2027-01-29 Bull Put Spread 570P/560P",
                        source="ibkr_flex",
                        broker_unrealized_pnl_usd=10.0,
                        broker_mark_as_of="2026-12-28",
                    ),
                ],
            )
            ctrl.tws = IBKRTWSAdapter(
                IBKRTWSConfig(port=4002, market_data_type=4),
                ib_module_loader=lambda: _make_fake_ib_module(
                    spot=280.0,
                    quote_map={
                        (260.0, "P"): {"bid": 6.40, "ask": 6.60, "oi": 500},
                        (240.0, "P"): {"bid": 2.90, "ask": 3.10, "oi": 400},
                        (570.0, "P"): {"bid": 4.90, "ask": 5.10, "oi": 900},
                        (560.0, "P"): {"bid": 3.40, "ask": 3.60, "oi": 800},
                    },
                ),
            )
            srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(ctrl))
            port = srv.server_address[1]
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                mtm_res = self._post(port, "/api/broker/tws/refresh-mtm", {})
                self.assertTrue(mtm_res["ok"])
                self.assertEqual(mtm_res["mtm"]["marked_count"], 2)
                self.assertEqual(mtm_res["mtm"]["eligible_count"], 2)
                # MCD debit spread: (6.50 - 3.00)*100 = $350 value vs $424 cost => -$74.00
                self.assertAlmostEqual(
                    mtm_res["mtm"]["marks"]["JDB-2026-12-09-MCD-IBKR"]["unrealized_pnl_usd"], -74.0, places=2
                )
                # XSP credit spread: $300 initial credit - (5.00 - 3.50)*100 ($150 close) => +$150.00
                self.assertAlmostEqual(
                    mtm_res["mtm"]["marks"]["VIX-2026-12-20-XSP-IBKR"]["unrealized_pnl_usd"], 150.0, places=2
                )
                j_marks = mtm_res["state"]["journal"]["open_marks"]
                self.assertAlmostEqual(j_marks["JDB-2026-12-09-MCD-IBKR"]["unrealized_pnl_usd"], -74.0, places=2)
                self.assertEqual(j_marks["JDB-2026-12-09-MCD-IBKR"]["pricing_source"], "ibkr_delayed")
                self.assertAlmostEqual(j_marks["VIX-2026-12-20-XSP-IBKR"]["unrealized_pnl_usd"], 150.0, places=2)
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
