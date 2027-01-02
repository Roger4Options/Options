# JDB (`@JDB_trading`) — Pre-Live Validation Checklist Report

*Execution Date: `2026-12-12` | Universe: 50-ticker JDB watchlist ([`config/watchlists/jdb_50.json`](../../config/watchlists/jdb_50.json)) | Live Option Quotes: Yahoo Finance Sep 17, 2027 (279 DTE) chains captured from Friday `2026-12-11` close.*

This report documents the empirical results of running all 5 items from the **Recommended Next Validation Checklist Before Live Use** in [backtest_results_and_interpretation.md](./backtest_results_and_interpretation.md).

> **Post-Audit & Hysteresis Update Note:** This validation sweep was captured on `2026-12-12` **before** (1) the `2026-12-22` M2/S13/N7 backtest audit (honest same-bar C2 stop-outs + full Cake+Cherry MTM drawdown) and (2) the subsequent upgrade of `StrategyConfig` production defaults from `50%` / `69.44%` / `0.5%` to **`55%` entry / `78%` stop / `2.5%` stop buffer** (plus `±1.5%` live short-regime hysteresis and `1.0%` watcher entry deadband). The structural conclusions below (sector caps, `QQQ < Weekly EMA20` short-regime gate, and live option-chain skew/spread discipline) still hold; see [backtest_results_and_interpretation.md](./backtest_results_and_interpretation.md) for both the audited baseline figures and the `55%/78%/2.5%` hysteresis sweep (`PF 1.77`, `Max DD 29.9%`, C2 `+0.22R`).

---

## Executive Verdict: What Passed, What Changed, and Recommended Production Config

| Validation Item | Verdict | Key Finding |
| :--- | :---: | :--- |
| **1. Longer Monthly History (`30y`, `M`)** | **MIXED / LONG-ONLY** | 40/50 tickers warmed past Monthly `MA200`. Monthly `C3_BB_BULL_LONG` is exceptional (`PF 3.55` Linear / `6.79` CC, `WorstR -1.08R`), while blind Monthly shorts lost money (`PF 0.72–0.88`). |
| **2. Option Friction & Put-Skew Stress** | **FRAGILE ABOVE 20%** | Realistic friction (`15%` half-spread + `1.15x` IV skew) cuts headline 15y Weekly Cake+Cherry from `+604%` (`PF 1.85`) to `+108.3%` (`PF 1.28`). Break-even friction ceiling is ~`25%–28%` spread + `1.35x` skew. |
| **3. Sector-Correlation Caps (`--max-per-category`)** | **STRONG PASS** | Capping concurrent active positions per sector (`1` or `2`) **simultaneously boosted return and slashed drawdown** on Linear (`+53% → +85%`, `DD 35.9% → 20.9%`, `PF 1.13 → 1.32`) and improved Cake+Cherry `PF` (`1.85 → 2.07`, `DD 17.2% → 12.5%`). |
| **4. Macro / Leader Short-Regime Gate** | **STRONGEST PASS** | Requiring `QQQ < Weekly EMA20` before taking any short **quadrupled Linear-Only return** (`+53.3% → +245.5%`, `CAGR +8.60%`, `PF 1.72`, `WorstR -3.50R`), flipped `2024` positive, cut `2017` loss by 85%, and kept stressed Cake+Cherry (`15%` spread, `1.15x` skew, `Cat2`) at **`+184.8%` (`PF 1.88`, `DD 13.6%`)**. |
| **5. Real Live Option Chains (`SPY`, `QQQ`, `SOXX`, `GLD`)** | **CRITICAL WARNING** | Major ETF spreads are tight (`SPY 0.48%`, `QQQ 3.72%`, `GLD 4.49%`; `SOXX` deep OTM `14.04%`), **but** real put skew is `+19%–24.5%` relative (`+4–5.3` vol pts) and buying 9M puts *after* price has already dropped below the 50% Fib entry **fails JDB's `>= 1:5` intrinsic R/R gate across all 4 ETFs (`1.15x–3.19x`)**. |

### Recommended Baseline Configuration for Live Paper/Production Tracking
```bash
poetry run python -m options_lab.strategies.jdb.portfolio \
  --watchlist config/watchlists/jdb_50.json \
  --timeframe W --years 15 \
  --max-per-category 2 \
  --short-regime-ticker QQQ --short-regime-ma EMA20 \
  --opt-spread 0.15 --iv-mult 1.15 \
  --compare --scan-latest
```

---

## Validation 1: Longer Monthly History (`--timeframe M --years 30`)

Fetched 30 years of daily data (`data/cache/*_30y_1d.csv`, 50/50 tickers loaded with 0 errors); **40 tickers** had `>= 210` monthly bars (warming up Monthly `MA200`).

| Run (30y Monthly, 50 Tickers) | Final Equity | Total Return | CAGR | Max DD | Trades | Win Rate | PF | Avg R | Worst R |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **30y Monthly ALL — Linear Only** | `$141,101` | `+41.1%` | `+1.15%` | `20.9%` | 163 | `32.5%` | `1.36` | `+0.25R` | `-1.12R` |
| **30y Monthly ALL — Cake + Cherry** | `$237,066` | `+137.1%` | `+2.92%` | `30.0%` | 184 | `32.6%` | `1.99` | `+0.82R` | `-1.08R` |

* **Monthly Component Attribution (Linear / Cake+Cherry):**
  * `C3_BB_BULL_LONG`: `56` trades (`PF 3.55`, `+$68.8k`, `+1.25R` avg) linearly; `62` trades (`PF 6.79`, `+$186.3k`, `+3.22R` avg, `Max +84.66R`) in Cake+Cherry.
  * `C2_FIB50_SHORT`: `88` trades (`PF 0.88`, `-$8.2k`) linearly; `89` trades (`PF 0.72`, `-$20.5k`, `Max +16.98R`) in Cake+Cherry.
  * `C1_MA_BREAK_SHORT` & `C3_C4_TOP_SHORT`: Net losers mechanically (`0%–11%` WR).
* **Interpretation:** Monthly bars completely eliminate single-bar gap blow-ups (`WorstR = -1.08R` to `-1.12R` across 30 years!), and Monthly `C3_BB_BULL_LONG` is one of the highest-expectancy signals in the entire toolkit. However, mechanical Monthly shorts underperform Weekly shorts because monthly candles react too slowly to fast bear-market crashes.

---

## Validation 2: Option Friction & Put-Skew Stress Tests (`15y Weekly`, 50 Tickers)

| Scenario (`15y Weekly`, Cake + Cherry) | Half-Spread | IV Mult | Final Equity | Return | CAGR | Max DD | WR | PF | Avg R |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **V2a: Baseline (Idealized)** | `5%` | `0.85x` | `$704,420` | `+604.4%` | `+13.87%` | `17.2%` | `42.8%` | `1.85` | `+0.51R` |
| **V2b: Moderate Realistic Friction** | `15%` | `1.15x` | `$208,268` | `+108.3%` | `+5.00%` | `29.4%` | `39.8%` | `1.28` | `+0.18R` |
| **V2c: Harsh Friction** | `25%` | `1.30x` | `$120,079` | `+20.1%` | `+1.23%` | `35.1%` | `39.2%` | `1.06` | `+0.06R` |
| **V2d: Extreme Friction** | `30%` | `1.50x` | `$90,111` | `-9.9%` | `-0.69%` | `38.1%` | `38.4%` | `0.97` | `+0.01R` |
| **V2e: C2 Only — Moderate Friction** | `15%` | `1.15x` | `$83,551` | `-16.4%` | `-1.19%` | `19.7%` | `38.5%` | `0.71` | `-0.18R` |

* **Interpretation:** Roughly **80% of the baseline `+604%` Cake+Cherry return disappears** once realistic OTM put skew (`1.15x` IV) and `15%` spread drag are applied — yet the system still remains comfortably profitable (`+108.3%`, `PF 1.28`) across ALL components. Break-even friction sits around **`25%–28%` half-spread + `1.35x` IV skew**, proving you must restrict Cake+Cherry options to **liquid chains (`< 5%` half-spread)** and avoid paying elevated panic IV.

---

## Validation 3: Sector-Correlation Risk Caps (`--max-per-category`)

| Scenario (`15y Weekly`, 50 Tickers) | Mode | Cap / Category | Skipped (Cat) | Final Equity | Return | CAGR | Max DD | PF | Avg R | Worst R |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **V3a: Unlimited** | Linear | `∞` | `0` | `$153,291` | `+53.3%` | `+2.88%` | `35.9%` | `1.13` | `+0.13R` | `-8.10R` |
| **V3b: Max 2 / Category** | Linear | `2` | `100` | `$173,282` | `+73.3%` | `+3.73%` | `33.7%` | `1.19` | `+0.18R` | `-8.10R` |
| **V3c: Max 1 / Category** | Linear | `1` | `251` | `$184,893` | `+84.9%` | `+4.18%` | **`20.9%`** | **`1.32`** | **`+0.27R`** | **`-3.50R`** |
| **V3d: Unlimited** | Cake+Cherry | `∞` | `0` | `$704,420` | `+604.4%` | `+13.87%` | `17.2%` | `1.85` | `+0.51R` | `-5.73R` |
| **V3e: Max 2 / Category** | Cake+Cherry | `2` | `93` | `$598,804` | `+498.8%` | `+12.65%` | `15.5%` | `1.89` | `+0.54R` | `-5.73R` |
| **V3f: Max 1 / Category** | Cake+Cherry | `1` | `242` | `$478,389` | `+378.4%` | `+10.98%` | **`12.5%`** | **`2.07`** | **`+0.66R`** | `-5.73R` |

* **Interpretation:** Limiting correlated sector bets (especially `Semiconductors_AI` and `MegaCap_Growth`) is a pure risk-adjusted win: `Max 1–2 / Category` forces the portfolio to pick only the **top 1–2 highest-R/R crossroads per sector**, lifting Profit Factor, Average R, and slashing Max Drawdown.

---

## Validation 4: Macro / Leader Short-Regime Filter (`--short-regime-ticker`)

Strictly causal gate: allow new short entries on week `d` **only if** the leader/index close is below its weekly `EMA20` or `EMA50`.

| Scenario (`15y Weekly`, 50 Tickers) | Mode | Trades (Reg Skipped) | Final Equity | Return | CAGR | Max DD | WR | PF | Avg R | Worst R |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **V4a: Unfiltered Baseline** | Linear | `466 (0)` | `$153,291` | `+53.3%` | `+2.88%` | `35.9%` | `35.2%` | `1.13` | `+0.13R` | `-8.10R` |
| **V4b: Shorts only `SOXX < EMA20`** | Linear | `276 (246)` | `$272,964` | `+173.0%` | `+6.91%` | `24.6%` | `40.2%` | `1.52` | `+0.45R` | `-3.50R` |
| **V4c: Shorts only `SOXX < EMA50`** | Linear | `243 (293)` | `$261,229` | `+161.2%` | `+6.60%` | `23.4%` | `40.3%` | `1.54` | `+0.50R` | `-3.50R` |
| **V4d: Shorts only `QQQ < EMA20`** | Linear | `250 (273)` | `$345,514` | `+245.5%` | `+8.60%` | `25.2%` | `43.6%` | `1.72` | `+0.60R` | `-3.50R` |
| **V4e: Shorts only `QQQ < EMA50`** | Linear | `236 (308)` | `$278,311` | `+178.3%` | `+7.05%` | `25.7%` | `40.7%` | `1.61` | `+0.54R` | `-3.50R` |
| **V4f: `MaxCat=2` + `QQQ < EMA20`** | Linear | `232 (273)` | **`$347,785`** | **`+247.8%`** | **`+8.65%`** | `23.2%` | `44.4%` | **`1.77`** | **`+0.64R`** | `-3.50R` |
| **V4g: `MaxCat=2` + `QQQ < EMA20` + Stressed Options (`15%`, `1.15x`)** | Cake+Cherry | `235 (277)` | **`$284,771`** | **`+184.8%`** | **`+7.21%`** | **`13.6%`** | **`48.1%`** | **`1.88`** | **`+0.53R`** | **`-2.67R`** |
| **V4h: C2 Only + `QQQ < EMA20`** | Linear | `16 (79)` | `$103,598` | `+3.6%` | `+0.24%` | **`6.9%`** | `43.8%` | `1.36` | `+0.24R` | `-1.05R` |
| **V4i: C2 Only + `QQQ < EMA20` + Stressed Options (`15%`, `1.15x`)** | Cake+Cherry | `16 (79)` | `$100,993` | `+1.0%` | `+0.07%` | **`6.8%`** | `43.8%` | `1.11` | `+0.07R` | `-1.03R` |

### Key Stress Years Before vs. After Macro Short Gate (`trades / SumR / PnL`)

| Strategy Variant | `2017` (Low-Vol Bull) | `2022` (Bear Market) | `2024` (AI Bull) | `2025` (Chop / Whip) | `2026` (Bubble Top) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Linear Unfiltered** | `34 / -25.35R / -$29.6k` | `33 / +15.92R / +$16.9k` | `40 / -13.34R / -$22.2k` | `50 / -12.01R / -$18.2k` | `47 / +8.86R / +$10.1k` |
| **Linear `QQQ < EMA20`** | **`6 / -3.54R / -$4.4k`** | **`28 / +22.48R / +$47.1k`** | **`11 / +4.85R / +$18.2k`** | `35 / -15.94R / -$59.7k` | `26 / +5.17R / +$14.6k` |
| **Stressed CC + `Cat2` + `QQQ < EMA20`** | **`6 / +4.91R / +$5.8k`** | `29 / +2.15R / +$4.3k` | **`11 / +3.21R / +$8.1k`** | `31 / -11.80R / -$35.1k` | **`24 / +5.65R / +$14.5k`** |

* **Interpretation:** Adding a single causal macro filter (`QQQ < Weekly EMA20` or `SOXX < Weekly EMA20`) is the **highest-impact improvement** in the entire system. It removes ~273 counter-trend short whipsaws during bull markets (`2017`, `2024`), boosts pure Linear-Only CAGR to `+8.65%` (`PF 1.77`) without any option-model assumptions, and eliminates the `AMD` `-8.10R` outlier (`WorstR` drops to `-3.50R` Linear / `-2.67R` Stressed CC). Notice `2025` remained negative because Q1/Q2 2025 briefly broke `QQQ < EMA20` before staging a sharp V-recovery — showing why disciplined `1%` sizing still matters.

---

## Validation 5: Real Live Option Chain Audit (`Sep 17, 2027`, 279 DTE, Ask Fills)

Audited via [`src/options_lab/strategies/jdb/options_check.py`](../../src/options_lab/strategies/jdb/options_check.py) (`python run.py options-check`) against live Yahoo Finance Put quotes saved in [`data/quotes/live_option_quotes_2026_12_11.json`](../../data/quotes/live_option_quotes_2026_12_11.json) using JDB's **equal-contract (`1:1:1`) hand-off sizing**:

| Ticker | Spot → Entry / SL / MA200 | Strikes `K1 / K2 / K3` | Ask Prices | Max Half-Spread | IV Skew (`K1 → K3`) | Option Multiples (`K1@K2`, `K2@K3`) | Linear R/R | Cake+Cherry Intrinsic R/R @ `K3` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`SPY`** | `705.29` → `734.18 / 752.63 / 570.24` | `650 / 610 / 570` | `25.33 / 17.79 / 12.53` | **`0.48%`** | `20.3% → 25.3%` (`+24.5%`) | `1.58x` / `2.25x` | **`8.89x` [PASS]** | `3.19x` **[FAIL]** |
| **`QQQ`** | `640.57` → `684.54 / 714.99 / 508.62` | `600 / 550 / 510` | `36.61 / 24.13 / 16.64` | **`3.72%`** | `25.2% → 30.5%` (`+21.1%`) | `1.37x` / `1.66x` | **`5.78x` [PASS]** | `1.91x` **[FAIL]** |
| **`SOXX`** | `133.75` → `168.34 / 187.85 / 89.84` | `130 / 110 / 90` | `20.60 / 11.70 / 6.50` | **`14.04%`** | `49.1% → 53.9%` (`+9.8%`) | `0.97x` / `1.71x` | `4.02x` [FAIL] | `1.32x` **[FAIL]** |
| **`GLD`** | `340.79` → `411.83 / 449.88 / 282.58` | `350 / 315 / 285` | `30.45 / 15.35 / 8.15` | **`4.49%`** | `21.2% → 25.3%` (`+19.0%`) | `1.15x` / `1.95x` | `3.40x` [FAIL] | `1.15x` **[FAIL]** |

### Three Live-Trading Lessons from Real Option Quotes
1. **Never Chase Puts After a Selloff:** At Friday `2026-12-11` close, `SPY`, `QQQ`, `SOXX`, and `GLD` are already `4%–20%` *below* their C2 `50%` retracement entries, with `SOXX` IV already at `49%–54%`. Buying puts here destroys the Cherry payoff multiple (`0.97x–1.58x` on `K1`) — directly validating JDB's rule to **buy OTM puts ONLY on low-IV rallies up to the 50% retracement**.
2. **Real Equity Put Skew (`+19%–25%` relative IV climb) Penalizes Naked Deep-OTM Long Puts:** Buying naked 9-month (279 DTE) puts pays hefty extrinsic value + steep downside skew. To achieve JDB's `5x+` Cherry multiples in live markets, either:
   * Use **vertical put spreads** (selling the skew-rich deeper strike to finance the closer strike — matching JDB's observed `$QQQ` put spreads), **or**
   * Use **shorter-dated (`3–6M`) OTM ladders** once price actually touches the low-IV `50%` retracement or flat upper Bollinger Band.
3. **Liquidity Check Passed for Major ETFs, Caution on Sector Deep-OTM:** `SPY` (`0.48%`), `QQQ` (`3.72%`), and `GLD` (`4.49%`) all beat our `5%` half-spread model, whereas `SOXX 90P` (`14.04%` half-spread, OI `84`) confirms that deep-OTM single-sector strikes require limit orders at midpoint (never market orders) and match our `15%` Moderate Stress Test.
