"""Canonical zero-dependency Black-Scholes pricing, analytical Greeks, and strike rounding."""

from __future__ import annotations

import math
from typing import Literal


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def black_scholes_price(
    spot: float,
    strike: float,
    time_years: float,
    rate: float,
    vol: float,
    option_type: Literal["call", "put"],
) -> float:
    """European Black-Scholes option price per 1 underlying unit."""
    intrinsic = max(0.0, spot - strike) if option_type == "call" else max(0.0, strike - spot)
    if time_years <= 1e-6 or vol <= 1e-6 or spot <= 0.0 or strike <= 0.0:
        return intrinsic
    sqrt_t = math.sqrt(time_years)
    d1 = (math.log(spot / strike) + (rate + 0.5 * vol * vol) * time_years) / (vol * sqrt_t)
    d2 = d1 - vol * sqrt_t
    disc = math.exp(-rate * time_years)
    if option_type == "call":
        price = spot * norm_cdf(d1) - strike * disc * norm_cdf(d2)
    else:
        price = strike * disc * norm_cdf(-d2) - spot * norm_cdf(-d1)
    return max(intrinsic, price)


def bs_price_and_greeks(
    spot: float,
    strike: float,
    t_years: float,
    rate: float,
    vol: float,
    option_type: Literal["call", "put"],
) -> tuple[float, float, float, float, float]:
    """
    Return (price, delta, gamma, theta_per_calendar_day, vega_per_1pct_iv) per 1 underlying unit.
    """
    intrinsic = max(0.0, spot - strike) if option_type == "call" else max(0.0, strike - spot)
    if t_years <= 1e-6 or vol <= 1e-6 or spot <= 0.0 or strike <= 0.0:
        delta = (1.0 if spot > strike else 0.0) if option_type == "call" else (-1.0 if spot < strike else 0.0)
        return intrinsic, delta, 0.0, 0.0, 0.0

    sqrt_t = math.sqrt(t_years)
    d1 = (math.log(spot / strike) + (rate + 0.5 * vol * vol) * t_years) / (vol * sqrt_t)
    d2 = d1 - vol * sqrt_t
    pdf_d1 = norm_pdf(d1)
    disc = math.exp(-rate * t_years)

    if option_type == "call":
        price = max(intrinsic, spot * norm_cdf(d1) - strike * disc * norm_cdf(d2))
        delta = norm_cdf(d1)
        theta_yr = -(spot * pdf_d1 * vol) / (2.0 * sqrt_t) - rate * strike * disc * norm_cdf(d2)
    else:
        price = max(intrinsic, strike * disc * norm_cdf(-d2) - spot * norm_cdf(-d1))
        delta = norm_cdf(d1) - 1.0
        theta_yr = -(spot * pdf_d1 * vol) / (2.0 * sqrt_t) + rate * strike * disc * norm_cdf(-d2)

    gamma = pdf_d1 / (spot * vol * sqrt_t)
    theta_day = theta_yr / 365.0
    vega_1pct = (spot * pdf_d1 * sqrt_t) / 100.0
    return price, delta, gamma, theta_day, vega_1pct


def round_to_step(value: float, step: float) -> float:
    if step <= 0:
        return round(value, 2)
    return round(round(value / step) * step, 2)


def round_exchange_strike(price: float) -> float:
    """Round strike to realistic exchange strike increments for equity/ETF options."""
    if price >= 300.0:
        step = 5.0
    elif price >= 100.0:
        step = 2.5 if price < 200.0 else 5.0
    elif price >= 25.0:
        step = 1.0
    else:
        step = 0.5
    return round(round(price / step) * step, 2)
