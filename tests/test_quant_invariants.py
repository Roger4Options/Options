"""Deterministic randomized property-based invariant tests for Options Lab quant & money math (stdlib only)."""

from __future__ import annotations

import datetime as dt
import math
import random
import sys
import unittest
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from options_lab.app.valuation import compute_signal_max_return, compute_signal_simulated_pnl  # noqa: E402
from options_lab.core.data import Bar  # noqa: E402
from options_lab.core.indicators import compute_ibs, compute_rsi  # noqa: E402
from options_lab.core.instruments import (  # noqa: E402
    CME_FUTURES_SPECS,
    build_futures_proposal,
    build_vertical_spread_proposal,
)
from options_lab.core.pricing import bs_price_and_greeks, round_exchange_strike  # noqa: E402


class _PricingCfg:
    min_rr = 5.0
    spread_maturity_years = 0.5
    spread_half_spread_pct = 0.05
    risk_free_rate = 0.04
    futures_max_margin_pct = 0.30


class TestQuantPropertyInvariants(unittest.TestCase):
    def test_black_scholes_put_call_parity_and_greeks_invariants_1000_trials(self) -> None:
        rng = random.Random(20261225)
        for _ in range(1000):
            spot = rng.uniform(5.0, 5000.0)
            strike = spot * rng.uniform(0.5, 1.5)
            t_yr = rng.uniform(1.0 / 365.0, 2.5)
            rate = rng.uniform(0.0, 0.10)
            vol = rng.uniform(0.05, 1.50)

            c, dc, gc, thc, vc = bs_price_and_greeks(spot, strike, t_yr, rate, vol, "call")
            p, dp, gp, thp, vp = bs_price_and_greeks(spot, strike, t_yr, rate, vol, "put")

            for val in (c, dc, gc, thc, vc, p, dp, gp, thp, vp):
                self.assertTrue(math.isfinite(val))

            disc_k = strike * math.exp(-rate * t_yr)
            # Exact European Put-Call Parity: C - P = S - K*e^(-rT)
            self.assertAlmostEqual(c - p, spot - disc_k, delta=1e-6 * max(1.0, spot))
            # No-arbitrage price bounds
            self.assertGreaterEqual(c, max(0.0, spot - disc_k) - 1e-7)
            self.assertLessEqual(c, spot + 1e-7)
            self.assertGreaterEqual(p, max(0.0, disc_k - spot) - 1e-7)
            self.assertLessEqual(p, disc_k + 1e-7)
            # Delta / Gamma / Vega monotonicity & parity
            self.assertGreaterEqual(dc, -1e-9)
            self.assertLessEqual(dc, 1.0 + 1e-9)
            self.assertGreaterEqual(dp, -1.0 - 1e-9)
            self.assertLessEqual(dp, 1e-9)
            self.assertAlmostEqual(dc - dp, 1.0, delta=1e-7)
            self.assertGreaterEqual(gc, -1e-9)
            self.assertAlmostEqual(gc, gp, delta=1e-7)
            self.assertGreaterEqual(vc, -1e-9)
            self.assertAlmostEqual(vc, vp, delta=1e-7)

        # Exchange strike rounding never returns <= 0 or NaN
        for _ in range(200):
            px = rng.uniform(0.01, 2000.0)
            k = round_exchange_strike(px)
            self.assertTrue(math.isfinite(k) and k > 0.0)

    def test_spread_and_futures_sizing_never_exceeds_risk_or_margin_caps(self) -> None:
        rng = random.Random(20261226)
        cfg = _PricingCfg()
        cme_syms = sorted(CME_FUTURES_SPECS.keys())

        for _ in range(250):
            direction: Literal["long", "short"] = "long" if rng.random() < 0.5 else "short"
            spot = rng.uniform(25.0, 700.0)
            move = rng.uniform(0.15, 0.60)
            stop_pct = rng.uniform(0.02, 0.12)
            if direction == "long":
                stop = spot * (1.0 - stop_pct)
                target = spot * (1.0 + move)
            else:
                stop = spot * (1.0 + stop_pct)
                target = spot * (1.0 - min(0.55, move))
            rvol = rng.uniform(0.15, 0.85)
            account = rng.uniform(10_000.0, 250_000.0)
            risk_1r = account * rng.uniform(0.01, 0.03)

            sp = build_vertical_spread_proposal(direction, spot, target, rvol, risk_1r, cfg, symbol="SPY")
            self.assertGreater(sp["width"], 0.0)
            self.assertTrue(math.isfinite(sp["est_spread_rr"]))
            if sp["contracts_for_1R"] >= 1:
                self.assertLessEqual(sp["total_max_risk_usd"], risk_1r + 1.0)

            sym = rng.choice(cme_syms)
            fp = build_futures_proposal(sym, direction, spot, stop, target, account, risk_1r, cfg)
            self.assertTrue(fp["supported"])
            if fp["fits_1r"]:
                # Floor sizing must stay within 1R budget and margin cap
                self.assertLessEqual(fp["actual_risk_usd"], risk_1r + 1.5)
                self.assertLessEqual(fp["actual_margin_usd"], account * 0.30 + 1.0)

    def test_signal_max_return_sim_pnl_and_indicator_bounds_invariants(self) -> None:
        rng = random.Random(20261227)
        for _ in range(300):
            direction = "long" if rng.random() < 0.5 else "short"
            entry = rng.uniform(10.0, 1000.0)
            stop_d = entry * rng.uniform(0.02, 0.15)
            tgt_d = stop_d * rng.uniform(2.0, 12.0)
            if direction == "long":
                stop = max(0.5, entry - stop_d)
                target = entry + tgt_d
            else:
                stop = entry + stop_d
                target = max(0.5, entry - min(entry * 0.7, tgt_d))
            live = entry * rng.uniform(0.85, 1.15)
            risk = rng.uniform(100.0, 2500.0)
            bp = rng.uniform(risk, risk * 4.0)
            sig = {
                "sleeve": "jdb",
                "symbol": rng.choice(["SPY", "AAPL", "RR.L", "NVDA"]),
                "direction": direction,
                "trigger_price": entry,
                "last_price": live,
                "stop_price": stop,
                "k1_price": 0.5 * (entry + target),
                "target_price": target,
                "payload": {
                    "recommended_instrument": rng.choice(["option_spread", "cme_micro_future", "linear_shares"]),
                    "recommended_qty": rng.randint(1, 5),
                    "recommended_risk_usd": risk,
                    "recommended_bp_usd": bp,
                },
            }
            mr = compute_signal_max_return(sig, default_jdb_1r_usd=risk, account_usd=20_000.0)
            self.assertTrue(math.isfinite(mr["max_return_usd"]) and mr["max_return_usd"] >= 0.0)
            self.assertTrue(math.isfinite(mr["max_r"]) and mr["max_r"] >= 0.0)
            self.assertTrue(math.isfinite(mr["return_on_bp_pct"]) and mr["return_on_bp_pct"] >= 0.0)

            sim = compute_signal_simulated_pnl(sig, default_jdb_1r_usd=risk, max_return=mr)
            if sim["sim_pnl_usd"] is not None:
                self.assertTrue(math.isfinite(sim["sim_pnl_usd"]))

        # Indicator invariants across 500 randomized OHLC bars
        closes: list[float] = []
        px = 100.0
        for i in range(500):
            px = max(1.0, px * (1.0 + rng.uniform(-0.08, 0.08)))
            hi = px * (1.0 + rng.uniform(0.0, 0.04))
            lo = px * (1.0 - rng.uniform(0.0, 0.04))
            cl = rng.uniform(lo, hi)
            closes.append(cl)
            ibs = compute_ibs(Bar(dt.date(2024, 1, 1) + dt.timedelta(days=i), px, hi, lo, cl))
            self.assertGreaterEqual(ibs, 0.0)
            self.assertLessEqual(ibs, 1.0)
        for val in compute_rsi(closes, period=2) + compute_rsi(closes, period=14):
            if val is not None:
                self.assertGreaterEqual(val, 0.0)
                self.assertLessEqual(val, 100.0)


if __name__ == "__main__":
    unittest.main()
