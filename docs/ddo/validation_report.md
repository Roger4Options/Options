# Data Driven Options (`ddo`) — Validation Report

## 1. Validation Summary
| Check | Result | Notes |
| :--- | :---: | :--- |
| **Strict Causality** | **PASS** | `SMA200`, 20-day realized volatility, and VRP are computed strictly from prior bars up to entry date. |
| **Black-Scholes Pricing & Greeks** | **PASS** | Uses shared `options_lab.core.pricing.bs_price_and_greeks` with skew adjustments and defined max-loss caps. |
| **OCC Holiday Expiry Snapping** | **PASS** | Verified via unit test (`test_holiday_expiry_snapping_rolls_back_christmas_and_new_years`). |
| **Negative VRP Hard Guard** | **PASS** | Verified via unit test (`test_synthetic_backtest_advisor_and_neg_vrp_guard`). |
| **Small-Account (`$20k`) Fee Realism** | **PASS (WITH WARNING)** | Explicitly models multi-leg IBKR commissions & slippage; highlights that `DDO_CPS` (`XSP` `5pt` spread, `+5.2%` net CAGR) is the only DDO structure that survives `$20k` fee drag cleanly. |

## 2. Live Execution Checklist
1. Confirm `VRP >= 0` and `Close > SMA200` in `reports/ddo_weekly_action_plan.md`.
2. On a `$20,000` account, prioritize **`DDO_CPS`** (2 legs) and skip `4-leg` structures if the Fee-to-Target Drag warning is triggered.
3. Route as a single IBKR Combo limit order at or better than mid-price; never leg in manually.
