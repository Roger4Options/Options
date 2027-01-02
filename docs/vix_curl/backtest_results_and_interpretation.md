# VIX Panic Curl — 15-Year Backtest Results & Interpretation (`2011–2026`)

*Executed via `python run.py vix-curl --account 20000` on 15 years of aligned `SPY` + `^VIX` daily Yahoo Finance data, net of IBKR commissions & slippage.*

## 1. 15-Year Backtest Comparison (`$20,000` Account — BS Delta Bisection, Gap-Safe Stops, Prolonged-Bear Guard & MTM DD)

| Variant *(Current Default: Prolonged-Bear Guard ON)* | Trades | Win Rate | **Profit Factor** | Net CAGR | Total Return | Max DD | Sharpe | Avg Hold | 15y Costs |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **`B1`: `VIX >= 25` Curl → `XSP` 10pt Put Spread** | 103 | **85.4%** | **`1.65`** | **`+4.6%`** | **`+97.6%`** | `21.7%` | **`0.46`** | `6.5d` | `$13,944` |
| **`B1`: `VIX >= 28` Curl → `XSP` 10pt Put Spread** | 60 | **81.7%** | `1.12` | `+0.7%` | `+11.2%` | `21.4%` | `0.08` | `7.0d` | `$5,695` |
| **`B2`: `VIX >= 25` Curl → `1x MES` Relief Bounce** | 67 | `67.2%` | **`1.60`** | `+2.8%` | `+51.4%` | **`21.2%`** | **`0.40`** | `7.3d` | **`$234`** |
| **`B2`: `VIX >= 28` Curl → `1x MES` Relief Bounce** | 42 | `61.9%` | `1.22` | `+1.0%` | `+15.9%` | `23.7%` | `0.14` | `7.3d` | **`$147`** |

> *Pre-guard historical baseline (`prolonged_bear_days_threshold=0`, `b2_skip_prolonged_bear=False`): `B1 VIX>=25` `104` trades / `85.6%` WR / `PF 1.54` / `+5.0%` CAGR / `22.0%` DD / `$17,357` costs; `B2 VIX>=25` `90` trades / `66.7%` WR / `PF 1.44` / `+2.9%` CAGR / `20.6%` DD / `$315` costs.*

## 2. How to Interpret These Results
- **Prolonged-Bear Guard Lifts Risk-Adjusted Edge:** Cutting `B1` BPR in half (`0.5×`) and standing down `B2` whenever `SPY` has been `>= 63` sessions off its 126-day high raises Profit Factor (`B1`: `1.54 → 1.65`, `B2`: `1.44 → 1.60`), lifts Sharpe (`B1`: `0.40 → 0.46`, `B2`: `0.36 → 0.40`), and trims 15y friction (`B1`: `-20%`, `B2`: `-26%`).
- **`VIX >= 25` dominates `VIX >= 28`:** Lowering the panic gate to `25` captures ~72% more tradable post-panic mean-reversion events (`103` vs `60`) while lifting Profit Factor from `1.12` to **`1.65`** and Sharpe from `0.08` to **`0.46`**.
- **Short Average Hold (`6.5` trading days on `B1`):** Because post-panic IV crush is rapid, most `B1` spreads hit their `50%` profit target in ~1 week rather than sitting until `10 DTE`.
- **`B1` vs. `B2` Trade-Off:**
  - Choose **`B1` (`XSP` 10pt Put Spread)** if you want the highest win rate (`85.4%`), defined overnight max loss, and direct IV-crush harvesting (`PF 1.65`, `+4.6%` CAGR, `21.7%` MTM DD).
  - Choose **`B2` (`1x MES`)** if you prefer near-zero transaction drag (`$234` over 15 years) and simpler single-leg execution (`PF 1.60`, `+2.8%` CAGR, `21.2%` MTM DD).
