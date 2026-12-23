# Data Driven Options (`datadrivenoptions.com`) — 12-Year Backtest Results (`2014–2026`)

*All backtests run strictly causally on 12 years of daily Yahoo Finance OHLC + `^VIX`/`^RVX` history with skew-adjusted Black-Scholes pricing, realistic IBKR commissions (`$1.15/contract`), and half-spread slippage (`$1.50/leg/side`).*

---

## 1. Full-Size Index (`^GSPC` / `SPX`, `$100,000` Account, `VRP >= 0` + `Close > SMA200`)

### A. Conservative Sizing (`10%` BPR/tranche, max `30%` total sleeve — Post-Audit Skew-Adjusted `surface_iv` & MTM DD)
| Strategy | Trades | Win Rate | Profit Factor | Net CAGR | Total Return | Max DD | Sharpe | Avg Hold | Verdict |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **`DDO_CPS`** *(42-DTE 20/13Δ Credit Put Spread)* | 378 | **80.7%** | **1.63** | **+6.7%** | **+115.5%** | **16.5%** | **1.16** | 14.2d | **PASS (Top Pick)** |
| **`DDO_BWBF`** *(21-DTE Broken Wing Put Butterfly)* | 377 | **87.3%** | **1.64** | **+3.7%** | **+53.8%** | **12.1%** | **0.94** | 13.8d | **PASS** |
| **`DDO_1122`** *(45-DTE 1-1-2-2 Put Ratio)* | 0* | — | — | — | — | — | — | — | **FAIL (Skew/BPR Drag)** |

*\*With full put-skew pricing (`surface_iv`) enabled, `SPX` `1-1-2-2` BPR exceeds `\$10k` (`10%` of `\$100k`). At `25%` BPR/tranche (`\$25k`), `DDO_1122` executes **108 trades** with **80.6% WR**, **PF `1.04`**, **+0.4% Net CAGR**, and **25.6% Max DD** — realistic downside put-wing skew eliminates most of `1-1-2-2`'s edge.*

### B. Aggressive Sizing (`25%` BPR/tranche, max `75%` sleeve — Net of Costs & Put Skew)
| Strategy | Trades | Win Rate | **Net PF** | **Net CAGR** | Total Return | Net Max DD | Net Sharpe |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| **`DDO_CPS`** *(VRP + MA200)* | 379 | **80.5%** | **1.56** | **+18.6%** | **+662.3%** | 41.9% | **1.15** |
| **`DDO_BWBF`** *(VRP + MA200)* | 381 | **87.1%** | **1.77** | **+11.4%** | **+261.4%** | 32.2% | **0.95** |
| **`DDO_1122`** *(VRP + MA200)* | 108 | **80.6%** | 1.04 | +0.4% | +4.6% | 25.6% | 0.14 |

---

## 2. Critical Finding: Small-Account Fee Trap (`XSP`, `\$20,000` Account, `15%` BPR)

When running the exact same skew-adjusted strategies on `1/10th`-size **`XSP`** (`\$20,000` account, `15%` BPR/tranche):
- **`DDO_CPS` (`XSP`):** `380` trades, **80.0% WR**, **Net PF `1.20`**, **+3.6% CAGR** (`+53.1%` total, `33.1%` Max DD, Sharpe `0.51`) — only marginally viable DDO structure on `\$20k`.
- **`DDO_BWBF` (`XSP` narrow wing):** `284` trades, **Net PF `0.19`** (`-11.7%` CAGR, `77.6%` DD) — 4-leg round-trip costs eat the entire butterfly edge!
- **`DDO_1122` (`XSP`):** `104` trades, **Net PF `0.85`** (`-0.7%` CAGR, `20.5%` DD) — 6-leg costs + steep put skew keep it net negative.

### Actionable Rule Built Into the Weekly Advisor
1. **Fee-to-Target Guard (`cost_drag_pct <= 25%`):** Every weekly proposal computes exact round-trip IBKR commissions + half-spread slippage as a `%` of the profit target. If `cost_drag_pct > 25%` (e.g., narrow `XSP` 1-lot butterfly), the advisor **explicitly flags `STAND_DOWN_FEE_TRAP`** so you never donate your edge to commissions.
2. **Hard Regime Guards:**
   - **`VRP < 0` (`ATM IV < 20d RVol`)** → `STAND_DOWN_NEG_VRP`
   - **`ATM IV > 30%`** → `STAND_DOWN_HIGH_IV`
   - **`Close < SMA200`** → `CAUTION_BELOW_MA200` (optional hard stand-down; `MA200` cut `DDO_CPS` Max DD from `74.7%` → `46.0%` and lifted PF from `1.27` → `1.38`!)
3. **Recommended Execution Vehicles:**
   - **Accounts `>= $50k–$100k`:** Full-size **`^GSPC` (`SPX`)** (cash-settled European-style, EU-friendly, `< 8%` fee drag!).
   - **Accounts `$20k–$35k`:** **`DDO_CPS`** on **`XSP`** with wider `>= 5 pt` spreads (or multi-lot), or wait until account scale supports `^GSPC` (`SPX`) for `BWBF` / `1-1-2-2`.

---

## 3. Variation Tested: Rolling Credit Put Spreads (`datadrivenoptions.com/rolling-credit-put-spreads/`)

Head-to-head 12-year (`2014–2026`) net-of-cost comparison on `^GSPC` (`SPX`, `\$100k`):

| Variant | Rolls / Trades | Win Rate | Profit Factor | Net CAGR | Max DD | 12y Costs | Verdict |
| :--- | :-: | :-: | :-: | :-: | :-: | :---: | :---: |
| **Roll Every Week (No Guards)** | 585 | 61.5% | `1.17` | `+10.5%` | 44.2% | `\$72,907` | Over-trades; high crash DD |
| **Roll Every Week (`VRP + MA200`)** | 352 | 60.5% | `1.27` | `+8.2%` | 23.8% | `\$33,644` | ~2× fee drag vs. 21-DTE |
| **Roll at `21 DTE` or `50% TP` (`VRP + MA200`)** | 150 | **76.0%** | **1.61** | **+13.7%** | 22.3% | `\$19,695` | **Best CAGR & PF** |
| **Staggered `DDO_CPS` (3 tranches × `10%` BPR)** | 379 | **77.3%** | **1.59** | `+10.7%` | **17.7%** | `\$17,257` | **Lowest DD** |

- **Adopted Rule:** Do **not** mechanically roll every 7 days. Roll out to a fresh `42-DTE` `20/13Δ` spread **only at `21 DTE` or `50% TP`** (subject to `VRP >= 0`, `IV <= 30%`, `Close > SMA200`), and **cut at `2×` credit loss** rather than forcing a deep-ITM debit roll.
