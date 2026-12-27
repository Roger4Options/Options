"""
Simon Black ("Plenitude Trading") — TimeFlies Option Strategy Backtester & Live Ticket Builder.

Zero-dependency Python 3.12 implementation of the 5-leg delta-neutral weekly income structure:
  - Downside: Put Diagonal Spread (-1 Front Put ~2.25% OTM / +1 Back Put lower strike)
  - Upside  : Call Broken Wing Butterfly (+1 Lower Call / -2 Body Calls / +1 Wider Upper Call, Front DTE)
  - Driven by REAL historical daily ^RVX / ^VIX volatility series (plus empirical skew & term structure)
  - Models full 5-leg / 6-contract round-trip bid-ask slippage + exchange commissions
  - Supports ^RUT, ^GSPC (SPX), XSP (0.1x SPX for smaller EU accounts), IWM, SPY, QQQ
  - Includes friction stress testing (--stress), VIX regime filters (--max-vix / --min-vix),
    optional downside calendar defense (--enable-adjustment), and Live Trade Ticket Builder (--propose-now).

Usage:
  python -m options_lab.strategies.timeflies.backtest --demo
  python -m options_lab.strategies.timeflies.backtest --symbol XSP --account 20000 --years 12 --max-vix 25 --propose-now
"""

from __future__ import annotations

import argparse
import collections
import dataclasses
import datetime as dt
import json
import math
import statistics
import urllib.error
from pathlib import Path
from typing import Any, Literal

from options_lab.core.data import Bar, load_or_fetch_yahoo_bars
from options_lab.core.indicators import compute_realized_vol
from options_lab.core.metrics import compute_profit_factor
from options_lab.core.pricing import bs_price_and_greeks, round_to_step

# ---------------------------------------------------------------------------
# Symbol Defaults (Tailored for EU Index Options & ETFs)
# ---------------------------------------------------------------------------

SYMBOL_PROFILES: dict[str, dict[str, Any]] = {
    "^RUT": {
        "display": "RUT (Russell 2000 Index)",
        "yahoo_symbol": "^RUT",
        "price_scale": 1.0,
        "vol_symbol": "^RVX",
        "vol_fallback_mult": 1.25,
        "strike_step": 5.0,
        "allocated_capital_per_lot": 3000.0,
        "combo_slip_per_side_usd": 20.0,         # $0.20 combo limit slippage per side on RUT
        "commission_per_contract": 1.15,
    },
    "^GSPC": {
        "display": "SPX (S&P 500 Index)",
        "yahoo_symbol": "^GSPC",
        "price_scale": 1.0,
        "vol_symbol": "^VIX",
        "vol_fallback_mult": 1.0,
        "strike_step": 5.0,
        "allocated_capital_per_lot": 6000.0,
        "combo_slip_per_side_usd": 25.0,         # $0.25 combo limit slippage per side on SPX
        "commission_per_contract": 1.15,
    },
    "XSP": {
        "display": "XSP (Mini-SPX Index, 1/10th SPX — EU Small-Account Friendly)",
        "yahoo_symbol": "^GSPC",
        "price_scale": 0.1,
        "vol_symbol": "^VIX",
        "vol_fallback_mult": 1.0,
        "strike_step": 1.0,
        "allocated_capital_per_lot": 600.0,
        "combo_slip_per_side_usd": 4.0,          # $0.04 combo limit slippage per side on XSP
        "commission_per_contract": 0.85,
    },
    "IWM": {
        "display": "IWM (Russell 2000 ETF)",
        "yahoo_symbol": "IWM",
        "price_scale": 1.0,
        "vol_symbol": "^RVX",
        "vol_fallback_mult": 1.25,
        "strike_step": 1.0,
        "allocated_capital_per_lot": 300.0,
        "combo_slip_per_side_usd": 3.0,          # $0.03 combo limit slippage per side on IWM
        "commission_per_contract": 0.65,
    },
    "SPY": {
        "display": "SPY (S&P 500 ETF)",
        "yahoo_symbol": "SPY",
        "price_scale": 1.0,
        "vol_symbol": "^VIX",
        "vol_fallback_mult": 1.0,
        "strike_step": 1.0,
        "allocated_capital_per_lot": 600.0,
        "combo_slip_per_side_usd": 3.0,          # $0.03 combo limit slippage per side on SPY
        "commission_per_contract": 0.65,
    },
    "QQQ": {
        "display": "QQQ (Nasdaq-100 ETF)",
        "yahoo_symbol": "QQQ",
        "price_scale": 1.0,
        "vol_symbol": "^VXN",
        "vol_fallback_mult": 1.20,
        "strike_step": 1.0,
        "allocated_capital_per_lot": 600.0,
        "combo_slip_per_side_usd": 3.0,
        "commission_per_contract": 0.65,
    },
}


# ---------------------------------------------------------------------------
# Configuration & Data Structures
# ---------------------------------------------------------------------------

@dataclasses.dataclass
class TimeFliesConfig:
    # Account & Capital Allocation
    initial_capital: float = 20_000.0
    allocated_capital_per_lot: float = 3_000.0   # Simon Black: $3,000 per RUT 1-lot
    capital_utilization: float = 0.50            # Max fraction of equity allocated to active TimeFlies lots
    fixed_lots: int | None = None             # If set (e.g. 1), trade constant N lots (no compounding)

    # Expiration & Entry Schedule
    entry_weekday: int = 3                       # 3 = Thursday (Simon Black weekly cycle)
    front_dte: int = 8                           # Front expiry calendar days (Thu -> next Fri = 8 DTE)
    back_dte: int = 15                           # Back expiry calendar days (Thu -> Fri+1w = 15 DTE)
    exit_dte: int = 2                            # Hard gamma time-stop (2 DTE = Wednesday close)

    # Strike Geometry ("The Perfect Curve")
    strike_step: float = 5.0
    put_short_otm_pct: float = 0.0225            # Short put ~2.25% below spot
    put_diag_width_pct: float = 0.0045           # Back long put ~0.45% below short put (~10 pts on RUT)
    call_lower_otm_pct: float = 0.0045           # Lower call wing ~0.45% above spot
    bwb_inner_width_pct: float = 0.0070          # Inner BWB wing ~0.70% (~15 pts on RUT)
    bwb_outer_mult: float = 2.0                  # Outer broken wing = 2x inner wing (~30 pts on RUT)

    # Profit Target, Stop-Loss & Adjustments
    profit_target_pct: float = 0.10              # +10% of allocated capital
    stop_loss_pct: float = 0.18                  # -18% hard stop of allocated capital
    enable_adjustment: bool = False              # Optional downside calendar defense if spot < K_ps early

    # Volatility Regime Filter
    min_vix: float = 0.0                         # 0 = disabled
    max_vix: float = 0.0                         # 0 = disabled (e.g. 25 or 30 to skip panic regimes)
    vix_hysteresis_pts: float = 2.0              # After IV > max_vix, stay stood down until IV <= max_vix - 2 pts
    require_positive_vrp: bool = False           # Hard guard: skip entry whenever VRP (IV - 20d RVol) < 0

    # Pricing, Skew & Combo Transaction Friction
    risk_free_rate: float = 0.04
    skew_put: float = 2.5                        # Put smirk slope per unit OTM moneyness
    skew_call: float = 1.0                       # Call skew slope per unit OTM moneyness
    combo_slip_per_side_usd: float = 20.0        # Combo limit order slippage per lot per side ($20 = $0.20 RUT combo)
    commission_per_contract: float = 1.15        # $1.15 per contract side (index exchange fee + broker)


def compute_iv_cooldown_state(
    bars: list[Bar],
    iv_by_date: dict[dt.date, float],
    max_iv_pct: float,
    hysteresis_pts: float = 2.0,
) -> bool:
    """Return True if IV breached `max_iv_pct` and has not yet cooled to `<= max_iv_pct - hysteresis_pts`."""
    if max_iv_pct <= 0.0:
        return False
    resume_floor = max(0.0, max_iv_pct - max(0.0, hysteresis_pts))
    stood_down = False
    for b in bars:
        iv_pct = iv_by_date.get(b.date, 0.0) * 100.0
        if not stood_down and iv_pct > max_iv_pct:
            stood_down = True
        elif stood_down and iv_pct <= resume_floor:
            stood_down = False
    return stood_down


@dataclasses.dataclass
class OptionContractLeg:
    label: str
    option_type: Literal["call", "put"]
    strike: float
    expiry_date: dt.date
    qty: int                                     # +1 long, -1 short, -2 short body
    entry_price: float
    exit_price: float = 0.0


@dataclasses.dataclass
class TimeFliesTrade:
    trade_id: int
    entry_date: dt.date
    entry_spot: float
    entry_iv_pct: float
    lots: int
    allocated_capital: float
    legs: list[OptionContractLeg]
    net_entry_debit_per_lot: float               # Positive = debit paid; negative = credit received (in $ per lot)
    initial_greeks: dict[str, float]
    adjusted: bool = False
    exit_date: dt.date | None = None
    exit_spot: float = 0.0
    exit_iv_pct: float = 0.0
    exit_reason: str = ""
    gross_pnl: float = 0.0
    fees_and_slip: float = 0.0
    net_pnl: float = 0.0
    roc_pct: float = 0.0                         # Net PnL / allocated_capital (%)


# ---------------------------------------------------------------------------
# Empirical IV Surface (Black-Scholes Greeks & round_to_step imported from options_lab.core.pricing)
# ---------------------------------------------------------------------------


def surface_iv(
    spot: float,
    strike: float,
    t_years: float,
    atm_iv_30d: float,
    cfg: TimeFliesConfig,
) -> float:
    """Empirical IV surface combining real daily 30d ATM IV with term structure & equity skew."""
    base = max(0.08, min(1.50, atm_iv_30d))
    t_clamped = max(1.0 / 365.0, t_years)
    t_ratio = t_clamped / (30.0 / 365.0)
    # Normal contango when calm (VIX <= 22): front < back; backwardation in panic (VIX > 22): front > back
    term_exp = -0.06 if base > 0.22 else 0.04
    term_iv = base * (t_ratio ** term_exp)

    moneyness = (strike - spot) / spot if spot > 0 else 0.0
    if moneyness < 0.0:
        skew_mult = 1.0 + cfg.skew_put * abs(moneyness)
    else:
        skew_mult = max(0.75, 1.0 - cfg.skew_call * moneyness)
    return max(0.08, min(2.00, term_iv * skew_mult))


# ---------------------------------------------------------------------------
# Data Loading (Underlying + Real ^RVX / ^VIX)
# ---------------------------------------------------------------------------

def load_symbol_and_vol_series(
    symbol: str,
    years: int = 12,
    cache_dir: Path | None = Path("data/cache"),
    refresh_cache: bool = False,
    max_cache_age_hours: float | None = None,
) -> tuple[list[Bar], dict[dt.date, float], dict[str, Any]]:
    """Fetch/load daily OHLC for `symbol` and aligned daily 30d ATM IV (as decimal) from ^RVX/^VIX."""
    key = symbol.upper()
    profile = SYMBOL_PROFILES.get(
        key,
        {
            "display": key,
            "yahoo_symbol": key,
            "price_scale": 1.0,
            "vol_symbol": "^VIX",
            "vol_fallback_mult": 1.0,
            "strike_step": 1.0,
            "allocated_capital_per_lot": 1000.0,
            "combo_slip_per_side_usd": 5.0,
            "commission_per_contract": 0.65,
        },
    )

    raw_bars = load_or_fetch_yahoo_bars(
        profile["yahoo_symbol"], years=years, cache_dir=cache_dir, refresh_cache=refresh_cache, max_cache_age_hours=max_cache_age_hours
    )
    scale = profile["price_scale"]
    bars = [
        Bar(b.date, b.open * scale, b.high * scale, b.low * scale, b.close * scale)
        for b in raw_bars
    ]

    # Load real volatility index series (^RVX / ^VIX / ^VXN) with fallback to ^VIX * mult
    iv_map: dict[dt.date, float] = {}
    for vol_sym, mult in ((profile["vol_symbol"], 1.0), ("^VIX", profile["vol_fallback_mult"])):
        try:
            vbars = load_or_fetch_yahoo_bars(
                vol_sym, years=years, cache_dir=cache_dir, refresh_cache=refresh_cache, max_cache_age_hours=max_cache_age_hours
            )
            if vbars:
                for vb in vbars:
                    if vb.date not in iv_map and vb.close > 0:
                        iv_map[vb.date] = (vb.close * mult) / 100.0
                if len(iv_map) >= int(len(bars) * 0.85):
                    break
        except (urllib.error.URLError, KeyError, IndexError, ValueError, OSError):
            continue

    # Fill any remaining missing dates with trailing 20-day realized vol * 1.15 (VRP proxy)
    rvols = compute_realized_vol([b.close for b in bars], bars_per_year=252.0, window=20)
    last_iv = 0.20
    aligned_iv: dict[dt.date, float] = {}
    for i, b in enumerate(bars):
        if b.date in iv_map:
            last_iv = iv_map[b.date]
        elif i >= 20:
            last_iv = max(0.10, min(1.00, rvols[i] * 1.15))
        aligned_iv[b.date] = last_iv

    return bars, aligned_iv, profile


# ---------------------------------------------------------------------------
# TimeFlies 5-Leg Construction & Backtester
# ---------------------------------------------------------------------------

def construct_timeflies_legs(
    entry_date: dt.date,
    spot: float,
    atm_iv_30d: float,
    cfg: TimeFliesConfig,
) -> tuple[list[OptionContractLeg], dict[str, float], float]:
    """
    Construct the 5-leg TimeFlies structure at `entry_date` and return:
      (legs, net_greeks_per_lot, theoretical_net_debit_per_lot_usd)
    """
    step = cfg.strike_step
    front_exp = entry_date + dt.timedelta(days=cfg.front_dte)
    back_exp = entry_date + dt.timedelta(days=cfg.back_dte)

    # Put Diagonal below spot
    k_ps = round_to_step(spot * (1.0 - cfg.put_short_otm_pct), step)
    diag_w = max(step, round_to_step(spot * cfg.put_diag_width_pct, step))
    k_pl = max(step, round_to_step(k_ps - diag_w, step))

    # Call Broken Wing Butterfly above spot
    k_c1 = round_to_step(spot * (1.0 + cfg.call_lower_otm_pct), step)
    w_in = max(step, round_to_step(spot * cfg.bwb_inner_width_pct, step))
    w_out = max(step * 2.0, round_to_step(w_in * cfg.bwb_outer_mult, step))
    k_c2 = round_to_step(k_c1 + w_in, step)
    k_c3 = round_to_step(k_c2 + w_out, step)

    specs: list[tuple[str, Literal["call", "put"], float, dt.date, int]] = [
        ("PutDiag_Short", "put", k_ps, front_exp, -1),
        ("PutDiag_Long", "put", k_pl, back_exp, +1),
        ("CallBWB_Lower", "call", k_c1, front_exp, +1),
        ("CallBWB_Body", "call", k_c2, front_exp, -2),
        ("CallBWB_Upper", "call", k_c3, front_exp, +1),
    ]

    legs: list[OptionContractLeg] = []
    tot_delta = tot_gamma = tot_theta = tot_vega = 0.0
    net_debit_per_sh = 0.0

    for label, opt_type, k, exp_d, qty in specs:
        t_yr = max(1.0, (exp_d - entry_date).days) / 365.0
        iv = surface_iv(spot, k, t_yr, atm_iv_30d, cfg)
        px, d, g, th, vg = bs_price_and_greeks(spot, k, t_yr, cfg.risk_free_rate, iv, opt_type)
        legs.append(OptionContractLeg(label, opt_type, k, exp_d, qty, entry_price=px))
        net_debit_per_sh += qty * px
        tot_delta += qty * d * 100.0
        tot_gamma += qty * g * 100.0
        tot_theta += qty * th * 100.0
        tot_vega += qty * vg * 100.0

    greeks = {
        "delta": round(tot_delta, 2),
        "gamma": round(tot_gamma, 3),
        "theta_per_day_usd": round(tot_theta, 2),
        "vega_per_1pct_iv_usd": round(tot_vega, 2),
    }
    return legs, greeks, net_debit_per_sh * 100.0


def _combo_slippage_dollars(lots: int, cfg: TimeFliesConfig, leg_scale: float = 1.0) -> float:
    return cfg.combo_slip_per_side_usd * lots * leg_scale


def _value_legs(
    legs: list[OptionContractLeg],
    cur_date: dt.date,
    spot: float,
    atm_iv_30d: float,
    cfg: TimeFliesConfig,
) -> tuple[float, list[float]]:
    """Return (net_value_per_lot_usd, list_of_leg_prices_per_sh)."""
    total_per_sh = 0.0
    prices: list[float] = []
    for leg in legs:
        rem_days = max(0, (leg.expiry_date - cur_date).days)
        t_yr = rem_days / 365.0
        iv = surface_iv(spot, leg.strike, max(1.0 / 365.0, t_yr), atm_iv_30d, cfg)
        px, _, _, _, _ = bs_price_and_greeks(spot, leg.strike, t_yr, cfg.risk_free_rate, iv, leg.option_type)
        prices.append(px)
        total_per_sh += leg.qty * px
    return total_per_sh * 100.0, prices


class TimeFliesBacktester:
    def __init__(self, bars: list[Bar], iv_by_date: dict[dt.date, float], cfg: TimeFliesConfig | None = None, symbol: str = "^RUT"):
        self.bars = bars
        self.iv_by_date = iv_by_date
        self.cfg = cfg or TimeFliesConfig()
        self.symbol = symbol

    def _estimate_breakevens(self, legs: list[OptionContractLeg], ref_date: dt.date, spot: float, atm_iv: float, entry_val: float) -> tuple[float | None, float | None]:
        """Estimate downside and upside breakevens at the 2-DTE exit horizon."""
        front_exp = min(leg.expiry_date for leg in legs)
        eval_date = front_exp - dt.timedelta(days=self.cfg.exit_dte)
        if eval_date <= ref_date:
            eval_date = ref_date + dt.timedelta(days=1)

        down_be = up_be = None
        for pct in [i * 0.0025 for i in range(1, 45)]:
            s_dn = spot * (1.0 - pct)
            val_dn, _ = _value_legs(legs, eval_date, s_dn, atm_iv * (1.0 + 2.0 * pct), self.cfg)
            if down_be is None and (val_dn - entry_val) < 0:
                down_be = round(s_dn, 2)
            s_up = spot * (1.0 + pct)
            val_up, _ = _value_legs(legs, eval_date, s_up, max(0.08, atm_iv * (1.0 - 0.8 * pct)), self.cfg)
            if up_be is None and (val_up - entry_val) < 0:
                up_be = round(s_up, 2)
            if down_be is not None and up_be is not None:
                break
        return down_be, up_be

    def propose_live_ticket(self) -> dict[str, Any]:
        """Build today's live TimeFlies trade ticket using the latest bar & IV."""
        if not self.bars:
            raise ValueError("No bars available.")
        b = self.bars[-1]
        atm_iv = self.iv_by_date[b.date]
        legs, greeks, net_debit_lot = construct_timeflies_legs(b.date, b.close, atm_iv, self.cfg)
        down_be, up_be = self._estimate_breakevens(legs, b.date, b.close, atm_iv, net_debit_lot)
        lots = (
            self.cfg.fixed_lots
            if self.cfg.fixed_lots is not None
            else max(1, int((self.cfg.initial_capital * self.cfg.capital_utilization) // self.cfg.allocated_capital_per_lot))
        )
        alloc = lots * self.cfg.allocated_capital_per_lot
        vix_pct = atm_iv * 100.0
        vix_ok = True
        vix_note = "OK (inside normal VIX regime)"
        if self.cfg.max_vix > 0 and vix_pct > self.cfg.max_vix:
            vix_ok = False
            vix_note = f"SKIP / STAND DOWN (IV {vix_pct:.1f}% > max_vix {self.cfg.max_vix:.1f}%)"
        elif self.cfg.min_vix > 0 and vix_pct < self.cfg.min_vix:
            vix_ok = False
            vix_note = f"SKIP (IV {vix_pct:.1f}% < min_vix {self.cfg.min_vix:.1f}%)"

        return {
            "symbol": self.symbol,
            "as_of": b.date.isoformat(),
            "spot": round(b.close, 2),
            "atm_iv_pct": round(vix_pct, 2),
            "vix_filter_pass": vix_ok,
            "vix_note": vix_note,
            "lots": lots,
            "allocated_capital_usd": round(alloc, 2),
            "profit_target_usd": round(alloc * self.cfg.profit_target_pct, 2),
            "stop_loss_usd": round(-alloc * self.cfg.stop_loss_pct, 2),
            "hard_exit_date": (legs[0].expiry_date - dt.timedelta(days=self.cfg.exit_dte)).isoformat(),
            "net_entry_debit_per_lot_usd": round(net_debit_lot, 2),
            "initial_greeks_per_lot": greeks,
            "est_2dte_breakevens": {"downside": down_be, "upside": up_be},
            "legs": [
                {
                    "label": leg.label,
                    "qty_total": leg.qty * lots,
                    "type": leg.option_type.upper(),
                    "strike": leg.strike,
                    "expiry": leg.expiry_date.isoformat(),
                    "est_mid_price": round(leg.entry_price, 2),
                }
                for leg in legs
            ],
        }

    def run(self) -> dict[str, Any]:
        equity = self.cfg.initial_capital
        equity_curve: list[tuple[dt.date, float]] = []
        active: TimeFliesTrade | None = None
        closed: list[TimeFliesTrade] = []
        skipped_by_vix = 0
        skipped_by_neg_vrp = 0
        trade_seq = 0
        iv_cooldown = False
        resume_floor = max(0.0, self.cfg.max_vix - max(0.0, self.cfg.vix_hysteresis_pts)) if self.cfg.max_vix > 0 else 0.0
        rvols = compute_realized_vol([b.close for b in self.bars], bars_per_year=252.0, window=20)

        for i, bar in enumerate(self.bars):
            cur_iv = self.iv_by_date[bar.date]
            cur_iv_pct = cur_iv * 100.0
            if self.cfg.max_vix > 0:
                if not iv_cooldown and cur_iv_pct > self.cfg.max_vix:
                    iv_cooldown = True
                elif iv_cooldown and cur_iv_pct <= resume_floor:
                    iv_cooldown = False

            # 1. Manage existing open TimeFlies position
            if active is not None:
                front_exp = min(leg.expiry_date for leg in active.legs)
                rem_dte = (front_exp - bar.date).days
                cur_val_lot, cur_prices = _value_legs(active.legs, bar.date, bar.close, cur_iv, self.cfg)
                gross_pnl = (cur_val_lot - active.net_entry_debit_per_lot) * active.lots

                # Compute realistic combo-order round-trip fees + slippage to check true net PnL
                exit_slip = _combo_slippage_dollars(active.lots, self.cfg)
                exit_comm = sum(abs(leg.qty) for leg in active.legs) * active.lots * self.cfg.commission_per_contract
                est_net_pnl = gross_pnl - (active.fees_and_slip + exit_slip + exit_comm)

                tp_dollars = active.allocated_capital * self.cfg.profit_target_pct
                sl_dollars = -active.allocated_capital * self.cfg.stop_loss_pct

                # Optional downside calendar defense if spot breaches short put strike early
                if (
                    self.cfg.enable_adjustment
                    and not active.adjusted
                    and rem_dte >= 4
                    and bar.close < active.legs[0].strike
                    and est_net_pnl > sl_dollars
                ):
                    k_def = active.legs[1].strike  # Back long put strike
                    back_exp = max(leg.expiry_date for leg in active.legs)
                    t_f = max(1, (front_exp - bar.date).days) / 365.0
                    t_b = max(1, (back_exp - bar.date).days) / 365.0
                    p_f, *_ = bs_price_and_greeks(bar.close, k_def, t_f, self.cfg.risk_free_rate, surface_iv(bar.close, k_def, t_f, cur_iv, self.cfg), "put")
                    p_b, *_ = bs_price_and_greeks(bar.close, k_def, t_b, self.cfg.risk_free_rate, surface_iv(bar.close, k_def, t_b, cur_iv, self.cfg), "put")
                    adj_legs = [
                        OptionContractLeg("Adj_Cal_Short", "put", k_def, front_exp, -1, entry_price=p_f),
                        OptionContractLeg("Adj_Cal_Long", "put", k_def, back_exp, +1, entry_price=p_b),
                    ]
                    active.legs.extend(adj_legs)
                    active.net_entry_debit_per_lot += (p_b - p_f) * 100.0
                    adj_slip = _combo_slippage_dollars(active.lots, self.cfg, leg_scale=0.5)
                    adj_comm = 2 * active.lots * self.cfg.commission_per_contract
                    active.fees_and_slip += adj_slip + adj_comm
                    active.adjusted = True

                exit_reason = ""
                if est_net_pnl >= tp_dollars:
                    exit_reason = "profit_target"
                elif est_net_pnl <= sl_dollars:
                    exit_reason = "stop_loss"
                elif rem_dte <= self.cfg.exit_dte:
                    exit_reason = "time_stop_2dte"
                elif i == len(self.bars) - 1:
                    exit_reason = "end_of_data"

                if exit_reason:
                    for leg, px in zip(active.legs, cur_prices, strict=False):
                        leg.exit_price = px
                    active.exit_date = bar.date
                    active.exit_spot = bar.close
                    active.exit_iv_pct = cur_iv * 100.0
                    active.exit_reason = exit_reason
                    active.gross_pnl = gross_pnl
                    active.fees_and_slip += exit_slip + exit_comm
                    active.net_pnl = gross_pnl - active.fees_and_slip
                    active.roc_pct = (active.net_pnl / active.allocated_capital) * 100.0
                    equity += active.net_pnl
                    closed.append(active)
                    active = None

            # 2. Check for new weekly Thursday entry (requires >= 15 bars remaining or normal cycle)
            if active is None and i < len(self.bars) - 3 and bar.date.weekday() == self.cfg.entry_weekday:
                vix_pct = cur_iv * 100.0
                rvol_pct = rvols[i] * 100.0
                if (self.cfg.max_vix > 0 and (vix_pct > self.cfg.max_vix or iv_cooldown)) or (
                    self.cfg.min_vix > 0 and vix_pct < self.cfg.min_vix
                ):
                    skipped_by_vix += 1
                elif self.cfg.require_positive_vrp and (vix_pct - rvol_pct) < 0.0:
                    skipped_by_neg_vrp += 1
                else:
                    lots = (
                        self.cfg.fixed_lots
                        if self.cfg.fixed_lots is not None
                        else max(1, int((equity * self.cfg.capital_utilization) // self.cfg.allocated_capital_per_lot))
                    )
                    if equity >= self.cfg.allocated_capital_per_lot * 0.5 and lots >= 1:
                        legs, greeks, net_debit_lot = construct_timeflies_legs(bar.date, bar.close, cur_iv, self.cfg)
                        entry_slip = _combo_slippage_dollars(lots, self.cfg)
                        entry_comm = sum(abs(leg.qty) for leg in legs) * lots * self.cfg.commission_per_contract
                        trade_seq += 1
                        active = TimeFliesTrade(
                            trade_id=trade_seq,
                            entry_date=bar.date,
                            entry_spot=bar.close,
                            entry_iv_pct=vix_pct,
                            lots=lots,
                            allocated_capital=lots * self.cfg.allocated_capital_per_lot,
                            legs=legs,
                            net_entry_debit_per_lot=net_debit_lot,
                            initial_greeks=greeks,
                            fees_and_slip=entry_slip + entry_comm,
                        )

            # Track true daily mark-to-market equity for drawdown (S13)
            mtm_eq = equity
            if active is not None:
                cur_val_mtm, _ = _value_legs(active.legs, bar.date, bar.close, cur_iv, self.cfg)
                mtm_eq = equity + (cur_val_mtm - active.net_entry_debit_per_lot) * active.lots - active.fees_and_slip
            equity_curve.append((bar.date, mtm_eq))

        res = self._summarize(equity_curve, closed, skipped_by_vix)
        res["skipped_by_neg_vrp"] = skipped_by_neg_vrp
        return res

    def _summarize(
        self,
        equity_curve: list[tuple[dt.date, float]],
        trades: list[TimeFliesTrade],
        skipped_by_vix: int,
    ) -> dict[str, Any]:
        init_eq = self.cfg.initial_capital
        final_eq = equity_curve[-1][1] if equity_curve else init_eq
        peak = init_eq
        max_dd = 0.0
        for _, eq in equity_curve:
            peak = max(peak, eq)
            dd = (peak - eq) / peak if peak > 0 else 0.0
            max_dd = max(max_dd, dd)

        wins = [t for t in trades if t.net_pnl > 0]
        losses = [t for t in trades if t.net_pnl < 0]
        rocs = [t.roc_pct for t in trades]
        total_fees = sum(t.fees_and_slip for t in trades)

        span_days = max(90, (equity_curve[-1][0] - equity_curve[0][0]).days) if len(equity_curve) >= 2 else 365
        years = span_days / 365.25
        cagr = (final_eq / init_eq) ** (1.0 / years) - 1.0 if final_eq > 0 else -1.0

        by_exit = collections.Counter(t.exit_reason for t in trades)
        by_year: dict[str, dict[str, Any]] = {}
        yr_groups: dict[str, list[TimeFliesTrade]] = collections.defaultdict(list)
        for t in trades:
            yr_groups[str(t.entry_date.year)].append(t)
        for yr in sorted(yr_groups):
            yt = yr_groups[yr]
            yw = [t for t in yt if t.net_pnl > 0]
            by_year[yr] = {
                "trades": len(yt),
                "win_rate_pct": round(len(yw) / len(yt) * 100.0, 1),
                "net_pnl": round(sum(t.net_pnl for t in yt), 2),
                "avg_roc_pct": round(statistics.mean(t.roc_pct for t in yt), 2),
                "worst_roc_pct": round(min(t.roc_pct for t in yt), 2),
            }

        return {
            "symbol": self.symbol,
            "date_range": [
                equity_curve[0][0].isoformat() if equity_curve else None,
                equity_curve[-1][0].isoformat() if equity_curve else None,
            ],
            "initial_capital": round(init_eq, 2),
            "final_equity": round(final_eq, 2),
            "total_return_pct": round(((final_eq / init_eq) - 1.0) * 100.0, 2),
            "cagr_pct": round(cagr * 100.0, 2),
            "max_drawdown_pct": round(max_dd * 100.0, 2),
            "trades": len(trades),
            "skipped_by_vix": skipped_by_vix,
            "win_rate_pct": round(len(wins) / len(trades) * 100.0, 1) if trades else 0.0,
            "profit_factor": compute_profit_factor([t.net_pnl for t in trades]),
            "avg_roc_pct": round(statistics.mean(rocs), 2) if rocs else 0.0,
            "avg_win_roc_pct": round(statistics.mean(t.roc_pct for t in wins), 2) if wins else 0.0,
            "avg_loss_roc_pct": round(statistics.mean(t.roc_pct for t in losses), 2) if losses else 0.0,
            "worst_trade_roc_pct": round(min(rocs), 2) if rocs else 0.0,
            "total_fees_and_slippage": round(total_fees, 2),
            "exits": dict(by_exit),
            "by_year": by_year,
        }


# ---------------------------------------------------------------------------
# Offline Deterministic Synthetic Benchmark
# ---------------------------------------------------------------------------

def generate_synthetic_rut_daily_bars(n_days: int = 520) -> tuple[list[Bar], dict[dt.date, float]]:
    """Generate ~2 years of deterministic daily index bars + IV series (calm + 1 shock drop)."""
    bars: list[Bar] = []
    ivs: dict[dt.date, float] = {}
    cur_d = dt.date(2024, 1, 2)
    price = 2000.0
    count = 0
    while count < n_days:
        if cur_d.weekday() < 5:
            # Gentle oscillation with a brief 10-day selloff shock around day 260
            if 255 <= count <= 264:
                ret = -0.014
                iv = 0.34
            elif 265 <= count <= 275:
                ret = 0.011
                iv = 0.28
            else:
                ret = 0.0003 + 0.0045 * math.sin(count * 0.35)
                iv = 0.21 + 0.02 * math.cos(count * 0.1)
            nxt = price * (1.0 + ret)
            bars.append(Bar(cur_d, price, max(price, nxt) * 1.004, min(price, nxt) * 0.996, nxt))
            ivs[cur_d] = iv
            price = nxt
            count += 1
        cur_d += dt.timedelta(days=1)
    return bars, ivs


# ---------------------------------------------------------------------------
# CLI Reporting
# ---------------------------------------------------------------------------

def print_backtest_summary(label: str, res: dict[str, Any], show_yearly: bool = True) -> None:
    print(f"\n=== {label} ===")
    print(f"Range          : {res['date_range'][0]} -> {res['date_range'][1]} | Trades: {res['trades']} (VIX skipped: {res['skipped_by_vix']})")
    print(f"Equity         : ${res['initial_capital']:,.2f} -> ${res['final_equity']:,.2f} "
          f"({res['total_return_pct']:+.2f}% | CAGR {res['cagr_pct']:+.2f}%)")
    print(f"Max Drawdown   : {res['max_drawdown_pct']:.2f}%")
    print(f"Win Rate / PF  : {res['win_rate_pct']:.1f}% | Profit Factor: {res['profit_factor']}")
    print(f"ROC per Trade  : Avg {res['avg_roc_pct']:+.2f}% | Avg Win {res['avg_win_roc_pct']:+.2f}% | "
          f"Avg Loss {res['avg_loss_roc_pct']:+.2f}% | Worst {res['worst_trade_roc_pct']:+.2f}%")
    print(f"Costs / Exits  : Total Slip+Comm=${res['total_fees_and_slippage']:,.2f} | Exits={res['exits']}")
    if show_yearly and res["by_year"]:
        print("By Year:")
        for yr, st in res["by_year"].items():
            print(
                f"  {yr}: trades={st['trades']:2d} | WR={st['win_rate_pct']:5.1f}% | "
                f"AvgROC={st['avg_roc_pct']:+6.2f}% | Worst={st['worst_roc_pct']:+6.2f}% | PnL=${st['net_pnl']:+10,.2f}"
            )


def print_live_ticket(ticket: dict[str, Any]) -> None:
    print(f"\n=== LIVE TIMEFLIES TICKET: {ticket['symbol']} ({ticket['as_of']}) ===")
    print(f"Spot / IV      : {ticket['spot']} | ATM IV={ticket['atm_iv_pct']}% -> {ticket['vix_note']}")
    print(f"Sizing         : {ticket['lots']}x lot(s) | Allocated Capital=${ticket['allocated_capital_usd']:,.0f}")
    print(f"Targets / Stop : Profit Target=+${ticket['profit_target_usd']:,.0f} | Hard Stop=${ticket['stop_loss_usd']:,.0f} | Hard Exit Date={ticket['hard_exit_date']} (2 DTE)")
    print(f"Net Debit/Lot  : ${ticket['net_entry_debit_per_lot_usd']:+,.2f} | Est 2-DTE Breakevens: Down={ticket['est_2dte_breakevens']['downside']} / Up={ticket['est_2dte_breakevens']['upside']}")
    g = ticket["initial_greeks_per_lot"]
    print(f"Initial Greeks : Delta={g['delta']:+.2f} | Gamma={g['gamma']:+.3f} | Theta=${g['theta_per_day_usd']:+.2f}/day | Vega=${g['vega_per_1pct_iv_usd']:+.2f}/1%IV")
    print("Legs:")
    for leg in ticket["legs"]:
        print(f"  {leg['qty_total']:+3d}x {leg['expiry']} {leg['strike']:<7} {leg['type']:<4} ({leg['label']:<14}) | Est Mid=${leg['est_mid_price']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Simon Black TimeFlies Option Strategy Backtester & Ticket Builder")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--demo", action="store_true", help="Run offline synthetic RUT benchmark")
    src.add_argument("--symbol", type=str, help="Underlying symbol (^RUT, ^GSPC, XSP, IWM, SPY, QQQ)")

    parser.add_argument("--years", type=int, default=12, help="Lookback years (default: 12)")
    parser.add_argument("--account", type=float, default=20_000.0, help="Starting account capital (default: 20000)")
    parser.add_argument("--utilization", type=float, default=0.50, help="Capital utilization fraction (default: 0.50)")
    parser.add_argument("--fixed-lots", type=int, default=None, help="Override compounding with fixed N lots")
    parser.add_argument("--front-dte", type=int, default=8, help="Front expiration DTE (default: 8)")
    parser.add_argument("--back-dte", type=int, default=15, help="Back expiration DTE (default: 15)")
    parser.add_argument("--tp", type=float, default=0.10, help="Profit target as fraction of allocated capital (default: 0.10)")
    parser.add_argument("--sl", type=float, default=0.18, help="Stop-loss as fraction of allocated capital (default: 0.18)")
    parser.add_argument("--max-vix", type=float, default=0.0, help="Skip entries when IV% > max-vix (0=disabled)")
    parser.add_argument("--min-vix", type=float, default=0.0, help="Skip entries when IV% < min-vix (0=disabled)")
    parser.add_argument("--enable-adjustment", action="store_true", help="Enable downside defensive put calendar adjustment")
    parser.add_argument("--stress", action="store_true", help="Run 4-level slippage/friction stress comparison")
    parser.add_argument("--propose-now", action="store_true", help="Print live TimeFlies trade ticket for latest close")
    parser.add_argument("--cache-dir", type=Path, default=Path("data/cache"))
    parser.add_argument("--refresh-cache", action="store_true")
    parser.add_argument("--json-out", type=Path, help="Optional path to save JSON results")
    args = parser.parse_args(argv)

    if args.demo:
        bars, iv_map = generate_synthetic_rut_daily_bars()
        sym = "SYNTH_RUT"
        profile = SYMBOL_PROFILES["^RUT"]
    else:
        sym = args.symbol.upper()
        bars, iv_map, profile = load_symbol_and_vol_series(sym, years=args.years, cache_dir=args.cache_dir, refresh_cache=args.refresh_cache)

    base_cfg = TimeFliesConfig(
        initial_capital=args.account,
        allocated_capital_per_lot=profile["allocated_capital_per_lot"],
        capital_utilization=args.utilization,
        fixed_lots=args.fixed_lots,
        front_dte=args.front_dte,
        back_dte=args.back_dte,
        profit_target_pct=args.tp,
        stop_loss_pct=args.sl,
        max_vix=args.max_vix,
        min_vix=args.min_vix,
        enable_adjustment=args.enable_adjustment,
        strike_step=profile["strike_step"],
        combo_slip_per_side_usd=profile["combo_slip_per_side_usd"],
        commission_per_contract=profile["commission_per_contract"],
    )

    output: dict[str, Any] = {}
    if args.stress:
        base_slip = profile["combo_slip_per_side_usd"]
        scenarios = [
            ("Zero-Friction Theoretical", 0.0, 0.0),
            (f"Baseline Combo (${base_slip:.0f}/side)", base_slip, profile["commission_per_contract"]),
            (f"Moderate Combo (${base_slip*2:.0f}/side)", base_slip * 2.0, profile["commission_per_contract"]),
            (f"Harsh / Wide (${base_slip*3.5:.0f}/side)", base_slip * 3.5, profile["commission_per_contract"]),
        ]
        for label, slp, comm in scenarios:
            cfg_s = dataclasses.replace(base_cfg, combo_slip_per_side_usd=slp, commission_per_contract=comm)
            res = TimeFliesBacktester(bars, iv_map, cfg_s, sym).run()
            print_backtest_summary(f"{sym} TimeFlies — {label}", res, show_yearly=(label.startswith("Baseline")))
            output[label] = res
    else:
        res = TimeFliesBacktester(bars, iv_map, base_cfg, sym).run()
        print_backtest_summary(f"{sym} TimeFlies ({args.front_dte}/{args.back_dte} DTE)", res, show_yearly=True)
        output["backtest"] = res

    if args.propose_now:
        ticket = TimeFliesBacktester(bars, iv_map, base_cfg, sym).propose_live_ticket()
        print_live_ticket(ticket)
        output["live_ticket"] = ticket

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(output, indent=2), encoding="utf-8")
        print(f"\nSaved JSON report to {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
