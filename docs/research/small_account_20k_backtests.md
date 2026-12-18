# Small-Account (`$20,000` EU Trader) — 15-Year Strategy Backtests (`2011–2026`)

*Strictly causal daily backtests over 15 years of cached Yahoo Finance data, net of realistic IBKR commissions & slippage.*

---

## 1. Connors `RSI(2) < 10` + `IBS < 0.25` Mean Reversion (`Close > SMA200`)

**Rules:**
- **Regime:** `Close > SMA200` (bull-market dip buying only).
- **Entry:** `RSI(2) < 10` AND `IBS = (Close - Low) / (High - Low) < 0.25`.
- **Exit:** First of `Close > Yesterday's High`, `Close > SMA(5)`, `RSI(2) > 70`, hard stop `-3.0 * ATR(14)`, or max hold `7` trading days.
- **Execution (`$20k`):** `1x` CME Micro Future (`MES`, `MNQ`, `M2K`) with `<= 3%` risk & `<= 30%` margin cap (`$2.50` RT commission + 2-tick slippage).

| Underlying (Future) | Trades (15y) | Win Rate | **Profit Factor** | Net CAGR | Total Return | **Max DD** | Sharpe | Avg Hold | **15y Total Costs** |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **`SPY` (`MES`)** | 91 | **76.9%** | **2.39** | +2.8% | +47.8% | **6.8%** | **0.86** | 2.7d | **`$532`** |
| **`QQQ` (`MNQ`)** | 58 | **69.0%** | **1.89** | +1.3% | +20.2% | **5.8%** | 0.46 | 2.9d | **`$377`** |
| **`IWM` (`M2K`)** | 80 | **73.8%** | **1.74** | +1.1% | +17.4% | **7.4%** | 0.47 | 3.0d | **`$570`** |

**Why This Is Exceptional on `$20k`:**
- **Ultra-high efficiency:** `PF 2.39` on `MES` with only **`6.8%` Max DD** and **`$532` total fees over 15 years** (vs. `$38,033` on `XSP` options!).
- **Overlay Synergy:** Each ticker is in the market only **~6% of trading days** (`2.7–3.0` day average hold), meaning it uses the **idle cash** sitting inside your existing JDB + TimeFlies account to add **`~+5%` extra low-DD CAGR** across `MES + MNQ + M2K` with near-zero fee drag.

---

## 2. VIX Panic Spike Mean-Reversion (Turns ON When TimeFlies Stands Down)

**Rules:**
- **Entry:** `^VIX` spiked `>= 25` (or `>= 28`) within the last 5 trading days AND closes down `>= 5%` (`B1`) / `>= 6%` (`B2`) off its 5-day peak (first sign of panic exhaustion).
- **Execution (`$20k`):**
  - **`B1` (`XSP` `10-pt` 30-DTE `25Δ` Bull Put Spread):** `50%` credit TP, `2×` credit SL, `10 DTE` exit (`<= 20%` BPR).
  - **`B2` (`1x MES` Relief Bounce):** `-2.5 * ATR(14)` stop, exit when `^VIX` drops `-20%` from entry or `15` trading days.

| Variant | Trades (15y) | Win Rate | **Profit Factor** | Net CAGR | Total Return | Max DD | Sharpe | Avg Hold | 15y Total Costs |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **`B1`: `VIX >= 25` Curl → `XSP` 10pt Put Spread** | 74 | **81.1%** | **1.45** | **+5.2%** | **+114.9%** | 36.0% | 0.32 | 13.1d | `$6,816` |
| **`B1`: `VIX >= 28` Curl → `XSP` 10pt Put Spread** | 44 | **79.5%** | **1.32** | +2.1% | +37.2% | 17.7% | 0.18 | 14.2d | `$3,042` |
| **`B2`: `VIX >= 25` Curl → `MES` Relief Bounce** | 60 | 65.0% | 1.23 | +1.1% | +17.2% | 14.1% | 0.18 | 8.4d | **`$228`** |
| **`B2`: `VIX >= 28` Curl → `MES` Relief Bounce** | 40 | 67.5% | 1.30 | +1.0% | +15.6% | **13.2%** | 0.19 | 8.5d | **`$140`** |

**Why This Pairs with TimeFlies:**
- TimeFlies **stands down** whenever `^VIX > 25%` (`^RVX > 30%`). `B1` (`VIX >= 25` Curl → `XSP` `10-pt` Put Spread) turns **ON** during those exact high-IV windows (`81.1%` WR, `PF 1.45`, `+114.9%` net return) — harvesting elevated post-panic IV crush when TimeFlies is idle.

---

## 3. Bottom-Line Ranking for a `$20,000` EU Account
1. **#1 Best Addition — Connors `RSI(2) + IBS` on `MES` / `MNQ` / `M2K`:** Highest Profit Factor (`1.74–2.39`), lowest drawdown (`5.8%–7.4%`), pennies in fees (`$377–$570` over 15 years), and uses otherwise-idle cash for `~2.8` days per trade.
2. **#2 Best Complement to TimeFlies — VIX Panic Curl (`B1`: `VIX >= 25` Curl → `XSP` 10pt Put Spread):** `81.1%` WR, `PF 1.45`, activates specifically when TimeFlies is forced to stand down (`VIX > 25`).
