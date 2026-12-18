# Data Driven Options (`datadrivenoptions.com`) — 12-Year Backtest Results (`2014–2026`)

*All backtests run strictly causally on 12 years of daily Yahoo Finance OHLC + `^VIX`/`^RVX` history with skew-adjusted Black-Scholes pricing, realistic IBKR commissions (`$1.15/contract`), and half-spread slippage (`$1.50/leg/side`).*

---

## 1. Full-Size Index (`^GSPC` / `SPX`, `$100,000` Account, `VRP >= 0` + `Close > SMA200`)

### A. Conservative Sizing (`10%` BPR/tranche, max `30%` total sleeve)
| Strategy | Trades | Win Rate | Profit Factor | Net CAGR | Total Return | Max DD | Sharpe | Avg Hold | Verdict |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **`DDO_CPS`** *(42-DTE 20/13Δ Credit Put Spread)* | 379 | **77.3%** | **1.59** | **+10.7%** | **+237.1%** | **17.7%** | **1.15** | 15.8d | **PASS (Top Pick)** |
| **`DDO_BWBF`** *(21-DTE Broken Wing Put Butterfly)* | 381 | **80.1%** | **1.61** | **+10.0%** | **+210.7%** | 26.6% | **1.10** | 7.9d | **PASS** |
| **`DDO_1122`** *(45-DTE 1-1-2-2 Put Ratio)* | 57* | **82.5%** | **1.90** | +1.5%* | +19.5%* | **12.3%** | 0.54 | 22.8d | **PASS (Needs `>= $15k` BPR/lot)** |

*\*At `10%` of `$100k` (`$10k`), a full `SPX` `1-1-2-2` lot (`~$12k–$18k` BPR) only fits in low-vol regimes. At `25%` BPR/tranche (`$25k`), `DDO_1122` executes **296 trades** with **78.4% WR**, **PF 1.40**, **+10.9% Net CAGR**, and **30.7% Max DD**.*

### B. Aggressive Sizing (`25%` BPR/tranche, max `75%` sleeve — Gross vs. Net)
| Strategy | Gross PF | **Net PF** | Gross CAGR | **Net CAGR** | Net Max DD | Net Sharpe |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: |
| **`DDO_BWBF`** *(VRP + MA200)* | 1.93 | **1.69** | +35.3% | **+24.9%** | 62.6% | **1.10** |
| **`DDO_CPS`** *(VRP + MA200)* | 1.41 | **1.38** | +27.1% | **+24.0%** | 46.0% | **1.15** |
| **`DDO_1122`** *(VRP + MA200)* | 1.39 | **1.40** | +11.0% | **+10.9%** | 30.7% | 0.82 |

---

## 2. Critical Finding: Small-Account Fee Trap (`XSP` Narrow Wings)

When running the exact same strategies on `1/10th`-size **`XSP`** (`$20,000` account) with narrow `1–2 pt` wings:
- **`DDO_BWBF` (`1-pt` wing):** `101` of `129` trades hit gross TP (`78%`), **yet Net PF collapsed to `0.01`** because `4 legs × 2 sides × ($1.15 + $1.50) = $21.20` round-trip cost ate `> 200%` of the `$10` profit target!
- **`DDO_CPS` (`2–3 pt` wing):** Net PF `0.95` (fee drag erodes the thin credit on `1-lot` XSP).
- **`DDO_1122` (`XSP`):** Net PF `0.94` (6 legs = `$31.80` RT cost per lot).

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
