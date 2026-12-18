# VIX Panic Curl — 15-Year Backtest Results & Interpretation (`2011–2026`)

*Executed via `python run.py vix-curl --account 20000` on 15 years of aligned `SPY` + `^VIX` daily Yahoo Finance data, net of IBKR commissions & slippage.*

## 1. 15-Year Backtest Comparison (`$20,000` Account)

| Variant | Trades | Win Rate | **Profit Factor** | Net CAGR | Total Return | Max DD | Sharpe | Avg Hold | 15y Costs |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **`B1`: `VIX >= 25` Curl → `XSP` 10pt Put Spread** | 107 | **81.3%** | **`1.49`** | **`+4.1%`** | **`+82.8%`** | `18.5%` | **`0.37`** | `6.1d` | `$8,908` |
| **`B1`: `VIX >= 28` Curl → `XSP` 10pt Put Spread** | 64 | **78.1%** | `1.25` | `+1.5%` | `+24.2%` | `18.9%` | `0.16` | `6.5d` | `$4,372` |
| **`B2`: `VIX >= 25` Curl → `1x MES` Relief Bounce** | 88 | `65.9%` | **`1.39`** | `+2.6%` | `+47.0%` | **`16.9%`** | `0.33` | `8.2d` | **`$308`** |
| **`B2`: `VIX >= 28` Curl → `1x MES` Relief Bounce** | 56 | `62.5%` | `1.16` | `+0.9%` | `+15.2%` | `18.7%` | `0.12` | `7.9d` | **`$196`** |

## 2. How to Interpret These Results
- **`VIX >= 25` dominates `VIX >= 28`:** Lowering the panic gate to `25` captures ~65% more tradable post-panic mean-reversion events (`107` vs `64`) without increasing drawdown (`18.5%` vs `18.9%`), improving Profit Factor from `1.25` to **`1.49`** and Sharpe from `0.16` to **`0.37`**.
- **Short Average Hold (`6.1` trading days on `B1`):** Because post-panic IV crush is rapid, most `B1` spreads hit their `50%` profit target in ~1 week rather than sitting until `10 DTE`.
- **`B1` vs. `B2` Trade-Off:**
  - Choose **`B1` (`XSP` 10pt Put Spread)** if you want the highest win rate (`81.3%`), defined overnight max loss, and direct IV-crush harvesting (at the cost of higher option spread slippage).
  - Choose **`B2` (`1x MES`)** if you prefer near-zero transaction drag (`$308` over 15 years) and simpler single-leg execution.
