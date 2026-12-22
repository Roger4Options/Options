# VIX Panic Curl — 15-Year Backtest Results & Interpretation (`2011–2026`)

*Executed via `python run.py vix-curl --account 20000` on 15 years of aligned `SPY` + `^VIX` daily Yahoo Finance data, net of IBKR commissions & slippage.*

## 1. 15-Year Backtest Comparison (`\$20,000` Account — BS Delta Bisection, Gap-Safe Stops & MTM DD)

| Variant | Trades | Win Rate | **Profit Factor** | Net CAGR | Total Return | Max DD | Sharpe | Avg Hold | 15y Costs |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **`B1`: `VIX >= 25` Curl → `XSP` 10pt Put Spread** | 104 | **85.6%** | **`1.54`** | **`+5.0%`** | **`+107.2%`** | `22.0%` | **`0.40`** | `6.4d` | `\$17,357` |
| **`B1`: `VIX >= 28` Curl → `XSP` 10pt Put Spread** | 60 | **81.7%** | `1.18` | `+1.2%` | `+20.3%` | `20.9%` | `0.12` | `7.0d` | `\$7,390` |
| **`B2`: `VIX >= 25` Curl → `1x MES` Relief Bounce** | 90 | `66.7%` | **`1.44`** | `+2.9%` | `+53.1%` | **`20.6%`** | `0.36` | `8.1d` | **`\$315`** |
| **`B2`: `VIX >= 28` Curl → `1x MES` Relief Bounce** | 56 | `62.5%` | `1.12` | `+0.8%` | `+12.3%` | `22.8%` | `0.10` | `7.9d` | **`\$196`** |

## 2. How to Interpret These Results
- **`VIX >= 25` dominates `VIX >= 28`:** Lowering the panic gate to `25` captures ~73% more tradable post-panic mean-reversion events (`104` vs `60`) while lifting Profit Factor from `1.18` to **`1.54`** and Sharpe from `0.12` to **`0.40`**.
- **Short Average Hold (`6.4` trading days on `B1`):** Because post-panic IV crush is rapid, most `B1` spreads hit their `50%` profit target in ~1 week rather than sitting until `10 DTE`.
- **`B1` vs. `B2` Trade-Off:**
  - Choose **`B1` (`XSP` 10pt Put Spread)** if you want the highest win rate (`85.6%`), defined overnight max loss, and direct IV-crush harvesting (`+5.0%` CAGR, `22.0%` MTM DD).
  - Choose **`B2` (`1x MES`)** if you prefer near-zero transaction drag (`\$315` over 15 years) and simpler single-leg execution (`PF 1.44`, `+2.9%` CAGR, `20.6%` MTM DD).
