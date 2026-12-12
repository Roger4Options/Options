# Unified EU Options Barbell Action Plan — `2026-12-11`

*Generated: `2026-12-12T19:02:31` | Total Account: `$20,000` = **`$3,000` (`15%`) Simon Black TimeFlies Cash Sleeve** (`~$623` deployed Buying Power + `~$2,377` cash buffer) + **`$17,000` (`85%`) JDB Sleeve (`BOTH` mode)***

> **Account-Tier Execution Guidance:** SMALL ($10k-$35k: prioritize EU vertical spreads; use MES/M2K only when 1x stop <= 1R)

## 1. Capital Split & Unified Risk Budget

| Sleeve | Strategy Role | Cash Sleeve Reserved | Deployed Buying Power | Cash Buffer | Risk / Stop | Target / Payoff | Max Sleeve Risk |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Sleeve 1** | **Simon Black TimeFlies (`XSP`)** — Weekly Theta | **`$3,000`** (`15%`) | **`~$623`** (`3.1%` acct) | `$2,377` | `-$112` (`-18%` BP) | `+$62` (`+10%` BP/wk) | `$112` (`0.6%` acct) |
| **Sleeve 2** | **JDB (`@JDB_trading`)** — EU Options Spreads + CME Micro Futures (`MES`/`MNQ`/`M2K`) | **`$17,000`** (`85%`) | up to `$1,700` | `$15,300` | `1R = $510` (`2.55%` acct) | `>=5x` Linear / `3x–9x` Spreads | `$1,700` (`10%` sleeve) |
| **TOTAL** | **Combined EU Barbell (No Short Stock)** | **`$20,000`** (`100%`) | `~$2,323` max | `~$17,677` | — | Uncorrelated | **`$1,812`** (`9.1%` acct) |

## 2. Combined Macro Trend & Volatility Posture

- **Sleeve 1 (TimeFlies Vol Posture):** ACTIVE on `XSP` (ENTER_PRIMARY, IV `23.2%`, VRP `-4.6`, BP `~$623` inside `$3,000` cash sleeve)
- **Sleeve 2 (JDB Trend Posture):** DEFENSIVE / SHORTS ACTIVE (Leader/Index below weekly regime MA — C2/C3-C4 shorts & selective C1/C3 longs active)
- **50-Ticker Breadth:** `24.0%` > Weekly `EMA20` | `82.0%` > Weekly `MA200` | Semiconductors < Weekly `EMA20`: `10/11`

## 3. Historical Barbell Context (`2015–2026`, Exact `$3,000` `XSP` + `$17,000` JDB)

| Component | Start Capital | 12y Net PnL | Win Rate | Profit Factor | Notes |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Sleeve 1: `XSP` TimeFlies (`1x` lot, IV-capped)** | `$3,000` | `$-2,558` | `38.7%` | `0.5` | `225` weekly cycles, AvgROC `-1.14%` |
| **Sleeve 2: JDB Linear (`MaxCat=2`, `QQQ<EMA20`)** | `$17,000` | `$+79,076` | `41.3%` | `1.66` | `155` trades, AvgR `+0.53R`, DD `44.6%` |
| **COMBINED BARBELL** | **`$20,000`** | **`$+76,470`** (`+382.4%`) | — | — | **CAGR `+14.01%`** · **Yearly Corr `+0.20`** · **Green Years `7/12`** · Yearly Max DD `28.1%` |

## 4. Sleeve 1 (`$3,000` Cash Sleeve → `~$1,000` Target Buying Power) — Simon Black TimeFlies

| Score | Verdict | Symbol | Fits `~$1,000` BP / `$3,000` Sleeve? | Spot | ATM IV (Cap) | VRP | Lots / Deployed BP | Cash Buffer |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **85** | `TOO_LARGE_FOR_ACCOUNT` | **`^RUT`** | NO (1-lot BP `$1,682`) | `2646.16` | `29.1%` (`<=30%`) | `+4.6` | `1x` (`~$1,682` BP) | `$1,318` |
| **80** | `ENTER_PRIMARY` | **`XSP`** | YES | `706.62` | `23.2%` (`<=25%`) | `-4.6` | `1x` (`~$623` BP) | `$2,377` |
| **75** | `TOO_LARGE_FOR_ACCOUNT` | **`^GSPC`** | NO (1-lot BP `$3,163`) | `7066.17` | `23.2%` (`<=25%`) | `-4.6` | `1x` (`~$3,163` BP) | `$2,837` |
| **60** | `ENTER_ALTERNATIVE` | **`SPY`** | YES | `705.29` | `23.2%` (`<=25%`) | `-4.4` | `1x` (`~$618` BP) | `$2,382` |
| **50** | `SKIP_FEE_DRAG` | **`IWM`** | YES | `263.25` | `29.1%` (`<=30%`) | `+4.1` | `3x` (`~$804` BP) | `$2,196` |
| **25** | `STAND_DOWN_HIGH_IV` | **`QQQ`** | YES | `640.57` | `31.0%` (`<=30%`) | `-10.8` | `1x` (`~$582` BP) | `$2,418` |

### Active TimeFlies Ticket: **`XSP`** (`ENTER_PRIMARY`, `1x` lot → `~$623` Buying Power backed by `$3,000` cash sleeve)

- **Expirations:** Front **`2026-12-18`** (`7 DTE`) | Back **`2026-12-25`** (`14 DTE`; use holiday-adjusted Thursday `Dec 24` if Friday is a holiday!) | **Hard Exit:** **`2026-12-16`** (`2 DTE`)
- **Buying Power & Targets:** Deployed BP **`~$623`** (`$2,377` cash buffer held for adjustments) | Profit Target **`+$62`** (`+10%` of BP / `+2.1%` of `$3,000` sleeve) | Hard Stop **`-$112`** (`-18%` of BP / `-0.56%` of total account)
- **Combo A (Put Diagonal):** `-1x 2026-12-18 691P / +1x 2026-12-25 688P` — Est Mid `~$2.21` **DEBIT**
- **Combo B (Call BWB):** `+1x 710C / -2x 715C / +1x 725C (2026-12-18)` — Est Mid `~$0.97` **CREDIT**
- **Net Entry & Greeks:** `~$+123`/lot | `Delta -8.4` · `Theta +$28.3/day` · `Vega +$9.4/1%IV` | **2-DTE Breakevens:** `671.29` (`-5.0%`) to `717.22` (`+1.5%`)
- **EU Execution Note (Validation 5):** `XSP` (Mini-SPX) is cash-settled European-style (no assignment, no PRIIPs block) and keeps BP strictly `<= $1,000` inside your `$3,000` cash sleeve (`$2,377` buffer); use tight mid-price combo limits (`<= $4`/side) or pass `--timeflies-bp 1700` to run `1x ^RUT` inside the same `$3,000` cash sleeve.

| Spot Move | Spot @ 2 DTE | Assumed IV | Est Net PnL / Lot | Est ROC |
| :---: | :---: | :---: | :---: | :---: |
| `-4.0%` | `678.35` | `25.6%` | `$+105` | `+16.9%` |
| `-3.0%` | `685.42` | `25.0%` | `$+210` | `+33.8%` |
| `-2.0%` | `692.48` | `24.4%` | `$+271` | `+43.6%` |
| `-1.0%` | `699.55` | `23.8%` | `$+262` | `+42.0%` |
| `+0.0%` | `706.62` | `23.2%` | `$+182` | `+29.2%` |
| `+1.0%` | `713.68` | `23.0%` | `$+54` | `+8.6%` |
| `+2.0%` | `720.75` | `22.8%` | `$-124` | `-19.9%` |
| `+3.0%` | `727.82` | `22.6%` | `$-301` | `-48.3%` |
| `+4.0%` | `734.88` | `22.3%` | `$-439` | `-70.5%` |

## 5. Sleeve 2 (`$17,000`, `1R = $510`, Mode: `BOTH`) — JDB Execution Plan

### 5A. Tier 1 — Actionable Now

| Score | Ticker | TF | Setup | Close (vs Entry) | Stop | Target | Live R/R | EU Options Spread / CME Micro Futures (`MES`/`MNQ`/`M2K`) | Est R/R & Sizing (`1R`) |
| :---: | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :--- | :--- |
| **99** | **`FXI`** | `M` | `C3_BB_BULL_LONG` (LONG) | `31.46` (`-1.0%`) | `30.3` | `56.75` | **`21.76x`** | `Buy 32C / Sell 50C (~180d)` *(Opts only)* | **`9.1x`** (debit `~$1.78`, 2x contracts (max loss $356)) |
| **89** | **`NVDA`** | `M` | `C3_BB_BULL_LONG` (LONG) | `127.53` (`-16.3%`) | `123.68` | `431.99` | **`79.08x`** | `Buy 132.5C / Sell 355C (~180d)` *(Opts only)* | **`13.99x`** (debit `~$14.84`, 1x min contract costs $1,484 (>1R=$510; narrow width or use 1x)) |
| **89** | **`FXI`** | `W` | `C3_BB_BULL_LONG` (LONG) | `31.46` (`-1.7%`) | `30.3` | `45.77` | **`12.31x`** | `Buy 32C / Sell 42C (~180d)` *(Opts only)* | **`3.55x`** (debit `~$2.2`, 2x contracts (max loss $440)) |
| **69** | **`SPY`** | `W` | `C2_FIB50_SHORT` (SHORT) | `705.29` (`-3.9%`) | `752.63` | `570.24` | **`2.85x`** | `Buy 685P / Sell 605P (~180d)` / CME `MES` | Opts: **`3.11x`** (debit `~$19.47`, 1x min contract costs $1,947 (>1R=$510; narrow width or use 1x)) <br> Fut: **`MES`:** SELL 0x MES (1x stop risk $2,367 > 1R=$510 -> use EU Option Spread instead) · E~7,053 SL~7,526 T~5,702 (2.9x) |

### 5B. Tier 2 — Top Armed C2 50% Limit Shorts (Trigger on Bounce)

| Score | Ticker | Category | Close → 50% Limit (Bounce) | SL @ 69.44% | Target MA200 | Exp R/R | EU Options Spread / CME Micro Futures (`MES`/`MNQ`/`M2K`) | Est R/R & Sizing (`1R`) |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :--- | :--- |
| **89** | **`IWM`** | US_Indices | `263.25` → **`280.35`** (`+6.5%`) | `289.7` | `219.97` | **`6.46x`** | `Buy 270P / Sell 235P (~180d)` / CME `M2K` | Opts: **`3.39x`** (debit `~$7.97`, 1x min contract costs $797 (>1R=$510; narrow width or use 1x)) <br> Fut: **`M2K`:** SELL 1x M2K (risk $467, margin $900 = 5.3% sleeve) · E~2,804 SL~2,897 T~2,200 (6.5x) |
| **83** | **`QQQ`** | US_Indices | `640.57` → **`684.54`** (`+6.9%`) | `714.99` | `508.62` | **`5.78x`** | `Buy 665P / Sell 555P (~180d)` / CME `MNQ` | Opts: **`2.61x`** (debit `~$30.46`, 1x min contract costs $3,046 (>1R=$510; narrow width or use 1x)) <br> Fut: **`MNQ`:** SELL 0x MNQ (1x stop risk $2,497 > 1R=$510 -> use EU Option Spread instead) · E~28,066 SL~29,315 T~20,853 (5.8x) |
| **83** | **`EWN`** | EU_Global_Indices | `59.8` → **`65.06`** (`+8.8%`) | `67.7` | `49.33` | **`5.97x`** | `Buy 63P / Sell 53P (~180d)` *(Opts only)* | **`3.3x`** (debit `~$2.32`, 2x contracts (max loss $465)) |
| **73** | **`TSM`** | Semiconductors_AI | `330.97` → **`401.72`** (`+21.4%`) | `434.47` | `216.51` | **`5.66x`** | `Buy 390P / Sell 265P (~180d)` *(Opts only)* | **`2.06x`** (debit `~$40.9`, 1x min contract costs $4,090 (>1R=$510; narrow width or use 1x)) |
| **73** | **`AMD`** | Semiconductors_AI | `420.28` → **`514.46`** (`+22.4%`) | `570.47` | `206.38` | **`5.5x`** | `Buy 500P / Sell 285P (~180d)` *(Opts only)* | **`1.76x`** (debit `~$78.0`, 1x min contract costs $7,800 (>1R=$510; narrow width or use 1x)) |

### 5C. Possible Setups Right Now (Developing / Near-Trigger)

| Status | Ticker | TF | Setup | Close | Trigger (Dist) | Linear R/R | EU Options Spread / CME Micro Futures (`MES`/`MNQ`/`M2K`) | Est R/R & Sizing | What to Wait For |
| :--- | :--- | :---: | :--- | :---: | :---: | :---: | :--- | :--- | :--- |
| `NEAR_LOWER_BB_LONG` | **`EWG`** | `M` | `C3_BB_BULL_LONG` (LONG) | `39.41` | `38.66` (`+1.9%`) | `13.92x` | `Buy 41C / Sell 49C (~180d)` *(Opts only)* | **`4.99x`** (debit `~$1.34`, 3x contracts (max loss $401)) | Wick touch of 38.66 closing above band -> Bull Call Spread |
| `NEAR_LOWER_BB_LONG` | **`XLE`** | `W` | `C3_BB_BULL_LONG` (LONG) | `58.82` | `56.74` (`+3.7%`) | `13.65x` | `Buy 61C / Sell 83C (~180d)` *(Opts only)* | **`3.46x`** (debit `~$4.94`, 1x contracts (max loss $494)) | Wick touch of 56.74 closing above band -> Bull Call Spread |
| `NEAR_LOWER_BB_LONG` | **`HYG`** | `M` | `C3_BB_BULL_LONG` (LONG) | `76.12` | `73.25` (`+3.9%`) | `4.32x` | `Buy 78C / Sell 87C (~180d)` *(Opts only)* | **`2.34x`** (debit `~$2.69`, 1x contracts (max loss $269)) | Wick touch of 73.25 closing above band -> Bull Call Spread |
| `NEAR_FLAT_UPPER_BB_SHORT` | **`UUP`** | `W` | `C3_C4_TOP_SHORT` (SHORT) | `30.17` | `30.2` (`+0.1%`) | `13.77x` | `Buy 29P / Sell 28P (~180d)` *(Opts only)* | **`4.56x`** (debit `~$0.18`, 28x contracts (max loss $504)) | Rejection wick at 30.20 closing below band -> Bear Put Spread (no short stock) |
| `APPROACHING_C1_LONG` | **`TLT`** | `W` | `C1_MA_BREAK_LONG` (LONG) | `81.78` | `81.79` (`-0.0%`) | `0.85x` | `Buy 84C / Sell 97C (~180d)` *(Opts only)* | **`3.22x`** (debit `~$3.08`, 1x contracts (max loss $308)) | W close above 81.79 -> Bull Call Spread |
| `APPROACHING_C1_LONG` | **`TLT`** | `M` | `C1_MA_BREAK_LONG` (LONG) | `81.78` | `86.56` (`-5.5%`) | `0.55x` | `Buy 84C / Sell 88C (~180d)` *(Opts only)* | **`1.19x`** (debit `~$1.83`, 2x contracts (max loss $366)) | M close above 86.56 -> Bull Call Spread |
| `NEAR_RR_ARMED_C2` | **`EEM`** | `W` | `C2_FIB50_SHORT` (SHORT) | `57.3` | `62.61` (`+9.3%`) | `4.55x` | `Buy 61P / Sell 51P (~180d)` *(Opts only)* | **`2.52x`** (debit `~$2.84`, 1x contracts (max loss $284)) | Bounce to 62.61 (+9.3%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`AVGO`** | `W` | `C2_FIB50_SHORT` (SHORT) | `350.8` | `385.66` (`+9.9%`) | `4.03x` | `Buy 375P / Sell 260P (~180d)` *(Opts only)* | **`1.93x`** (debit `~$39.23`, 1x min contract costs $3,923 (>1R=$510; narrow width or use 1x)) | Bounce to 385.66 (+9.9%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`MU`** | `W` | `C2_FIB50_SHORT` (SHORT) | `756.75` | `901.37` (`+19.1%`) | `4.69x` | `Buy 875P / Sell 420P (~180d)` *(Opts only)* | **`1.66x`** (debit `~$170.94`, 1x min contract costs $17,094 (>1R=$510; narrow width or use 1x)) | Bounce to 901.37 (+19.1%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`GLD`** | `W` | `C2_FIB50_SHORT` (SHORT) | `340.79` | `411.83` (`+20.8%`) | `3.4x` | `Buy 400P / Sell 315P (~180d)` / CME `MGC` | Opts: **`2.96x`** (debit `~$21.45`, 1x min contract costs $2,145 (>1R=$510; narrow width or use 1x)) <br> Fut: **`MGC`:** SELL 0x MGC (1x stop risk $4,109 > 1R=$510 -> use EU Option Spread instead) · E~4,448 SL~4,859 T~3,052 (3.4x) | Bounce to 411.83 (+20.8%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`ASML`** | `W` | `C2_FIB50_SHORT` (SHORT) | `1313.11` | `1614.92` (`+23.0%`) | `4.4x` | `Buy 1565P / Sell 1130P (~180d)` *(Opts only)* | **`2.2x`** (debit `~$135.84`, 1x min contract costs $13,584 (>1R=$510; narrow width or use 1x)) | Bounce to 1614.92 (+23.0%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`GOOGL`** | `W` | `C2_FIB50_SHORT` (SHORT) | `268.85` | `334.93` (`+24.6%`) | `4.51x` | `Buy 325P / Sell 240P (~180d)` *(Opts only)* | **`2.39x`** (debit `~$25.04`, 1x min contract costs $2,504 (>1R=$510; narrow width or use 1x)) | Bounce to 334.93 (+24.6%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`SOXX`** | `W` | `C2_FIB50_SHORT` (SHORT) | `133.75` | `168.34` (`+25.9%`) | `4.03x` | `Buy 162.5P / Sell 110P (~180d)` *(Opts only)* | **`1.97x`** (debit `~$17.67`, 1x min contract costs $1,767 (>1R=$510; narrow width or use 1x)) | Bounce to 168.34 (+25.9%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`KLAC`** | `W` | `C2_FIB50_SHORT` (SHORT) | `142.1` | `214.47` (`+50.9%`) | `3.34x` | `Buy 210P / Sell 125P (~180d)` *(Opts only)* | **`1.64x`** (debit `~$32.2`, 1x min contract costs $3,220 (>1R=$510; narrow width or use 1x)) | Bounce to 214.47 (+50.9%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`AMAT`** | `W` | `C2_FIB50_SHORT` (SHORT) | `309.87` | `513.62` (`+65.8%`) | `3.21x` | `Buy 500P / Sell 305P (~180d)` *(Opts only)* | **`1.71x`** (debit `~$71.97`, 1x min contract costs $7,197 (>1R=$510; narrow width or use 1x)) | Bounce to 513.62 (+65.8%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`LRCX`** | `W` | `C2_FIB50_SHORT` (SHORT) | `182.15` | `304.3` (`+67.1%`) | `3.37x` | `Buy 295P / Sell 172.5P (~180d)` *(Opts only)* | **`1.67x`** (debit `~$45.8`, 1x min contract costs $4,580 (>1R=$510; narrow width or use 1x)) | Bounce to 304.30 (+67.1%) -> enter Bear Put Spread (no short stock) |

## 6. Unified Weekly Execution Cadence (EU Trader)

1. **Thursday Late Session (`20:00–21:45 CET`) — Sleeve 1 (TimeFlies):** Check `RVX <= 30%`, verify the 5-leg curve in OptionStrat/IBKR, and enter Combo A + Combo B as mid-price limit orders (`~$623` BP inside `$3,000` cash sleeve). Set `+10%` TP, `-18%` SL alert, and Wednesday `2 DTE` exit alarm.
2. **Friday Close / Monday Open — Sleeve 2 (JDB `BOTH` mode):** Refresh via `python run.py barbell --refresh-cache`, execute any clean Tier 1 setups fitting `1R = $510` (use CME Micro Futures `MES`/`MNQ`/`M2K`/`MGC` only when `1x` micro stop `<= 1R` and margin `<= 30%` sleeve; otherwise use EU Vertical Option Spreads), and place resting alerts/limits at Tier 2 `50% Limit` levels.
3. **Before Every JDB Order:** For options, verify live broker Bid/Ask with `python run.py options-check --mode spread --fill ask` (never pay >5% half-spread). For CME Micro/E-Mini futures (`MES`/`ES`, `MNQ`/`NQ`, `M2K`/`RTY`, `MGC`), always attach a hard GTC stop-loss order at the `69.44%` invalidation level.
4. **Portfolio Risk Guardrails:** Never exceed `Max 2/Category` on JDB, keep JDB open risk `<= $1,700` (`10%` of JDB sleeve), and keep TimeFlies cash sleeve strictly capped at `$3,000`.
