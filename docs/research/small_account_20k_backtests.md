# Small-Account (`$20,000` EU Trader) — 15-Year Strategy Backtests (`2011–2026`)

*Strictly causal daily backtests over 15 years of cached Yahoo Finance data, net of realistic IBKR commissions & slippage.*

---

## 1. Connors `RSI(2) < 10` + `IBS < 0.25` Mean Reversion (`Close > SMA200`)

**Rules:**
- **Regime:** `Close > SMA200` (bull-market dip buying only).
- **Entry:** `RSI(2) < 10` AND `IBS = (Close - Low) / (High - Low) < 0.25`.
- **Exit:** First of `Close > Yesterday's High`, `Close > SMA(5)`, `RSI(2) > 70`, hard stop `-3.0 * ATR(14)`, or max hold `7` trading days.
- **Execution (`$20k`):** `1x` CME Micro Future (`MES`, `MYM`, `MGC`, `MNQ`, `M2K`) with `<= 3%` risk & `<= 30%` margin cap (`$2.50` RT commission + 2-tick slippage).

| Underlying (Future) | Trades (15y) | Win Rate | **Profit Factor** | Net CAGR | Total Return | **Max DD** | Sharpe | Avg Hold | **15y Total Costs** |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **`SPY` (`MES`)** | 90 | **76.7%** | **2.36** | +2.7% | +47.0% | **6.8%** | **0.85** | 2.7d | **`$522`** |
| **`DIA` (`MYM`)** | 91 | **75.8%** | **2.27** | +2.5% | +42.0% | **6.3%** | **0.85** | 2.7d | **`$700`** |
| **`GLD` (`MGC`)** | 44 | **65.9%** | **1.95** | +1.0% | +14.6% | **4.9%** | 0.46 | 3.2d | **`$233`** |
| **`IWM` (`M2K`)** | 79 | **73.4%** | **1.71** | +1.1% | +16.8% | **7.8%** | 0.45 | 3.1d | **`$553`** |
| **`QQQ` (`MNQ`)** | 56 | **67.9%** | **1.42** | +0.8% | +11.6% | **8.6%** | 0.24 | 2.9d | **`$364`** |

**Why This Is Exceptional on `$20k`:**
- **Ultra-high efficiency:** `PF 2.36` on `MES` with only **`6.8%` Max DD** and **`$522` total fees over 15 years** (vs. `$38,033` on `XSP` options!).
- **Overlay Synergy:** Each ticker is in the market only **~6% of trading days** (`2.7–3.2` day average hold), meaning it uses the **idle cash** sitting inside your `$20k` JDB + HAA Collateral account (default `small_20k` disables TimeFlies; Barbell is opt-in via `small_20k_rut` / `small_20k_original`) to add extra low-DD CAGR across `MES + MYM + MGC` with near-zero fee drag.

---

## 2. VIX Panic Spike Mean-Reversion (High-IV Crisis Event Sleeve)

**Rules:**
- **Entry:** `^VIX` spiked `>= 25` (or `>= 28`) within the last 5 trading days AND closes down `>= 5%` (`B1`) / `>= 6%` (`B2`) off its 5-day peak (first sign of panic exhaustion).
- **Prolonged-Bear Guard (Default ON in `VixCurlConfig`):** When `SPY` has gone `>= 63` trading days without hitting a 126-day high, `B1` halves BPR (`0.5×`) and `B2` stands down (`STAND_DOWN_PROLONGED_BEAR`).
- **Execution (`$20k`):**
  - **`B1` (`XSP` `10-pt` 30-DTE `25Δ` Bull Put Spread):** `50%` credit TP, `2×` credit SL, `10 DTE` exit (`<= 20%` BPR; `<= 10%` in prolonged bear).
  - **`B2` (`1x MES` Relief Bounce):** `-2.5 * ATR(14)` stop, exit when `^VIX` drops `-20%` from entry or `15` trading days.

| Variant *(With Default Prolonged-Bear Guard)* | Trades (15y) | Win Rate | **Profit Factor** | Net CAGR | Total Return | Max DD | Sharpe | Avg Hold | 15y Total Costs |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **`B1`: `VIX >= 25` Curl → `XSP` 10pt Put Spread** | 103 | **85.4%** | **1.65** | **+4.6%** | **+97.6%** | 21.7% | **0.46** | 6.5d | `$13,944` |
| **`B1`: `VIX >= 28` Curl → `XSP` 10pt Put Spread** | 60 | **81.7%** | 1.12 | +0.7% | +11.2% | 21.4% | 0.08 | 7.0d | `$5,695` |
| **`B2`: `VIX >= 25` Curl → `MES` Relief Bounce** | 67 | 67.2% | **1.60** | +2.8% | +51.4% | **21.2%** | **0.40** | 7.3d | **`$234`** |
| **`B2`: `VIX >= 28` Curl → `MES` Relief Bounce** | 42 | 61.9% | 1.22 | +1.0% | +15.9% | 23.7% | 0.14 | 7.3d | **`$147`** |

> *Pre-guard historical baseline (without Prolonged-Bear Guard): `B1 VIX>=25` `104` trades / `PF 1.54` / `+5.0%` CAGR / `$17,357` costs; `B2 VIX>=25` `90` trades / `PF 1.44` / `+2.9%` CAGR / `$315` costs.*

**Why This Complements `$20k` Portfolios:**
- Activates exclusively during acute panic spikes (`^VIX >= 25`), harvesting rapid post-panic IV crush (`B1` `85.4%` WR, `PF 1.65`; `B2` `PF 1.60`, `$234` 15y fees) while standing down in calm markets — and cleanly hands over from opt-in TimeFlies if Barbell is enabled.

---

## 3. Bottom-Line Ranking for a `$20,000` EU Account
1. **#1 Best Addition — Connors `RSI(2) + IBS` on `MES` / `MYM` / `MGC`:** Highest Profit Factor (`1.95–2.36`), lowest drawdown (`4.9%–6.8%`), pennies in fees (`$233–$700` over 15 years), and uses otherwise-idle cash for `~2.7–3.2` days per trade.
2. **#2 Best High-IV Event Sleeve — VIX Panic Curl (`B1`: `VIX >= 25` Curl → `XSP` 10pt Put Spread / `B2`: `1x MES`):** `PF 1.65` (`85.4%` WR) on `B1` and `PF 1.60` (`$234` 15y fees) on `B2` with the default Prolonged-Bear Guard.
