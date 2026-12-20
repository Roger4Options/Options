# Unified EU Options Barbell Action Plan — `2026-12-18`

*Generated: `2026-12-20T17:46:58` | Total Account: `$20,000` = **`$3,000` (`15%`) Simon Black TimeFlies Cash Sleeve** (`~$632` deployed Buying Power + `~$2,368` cash buffer) + **`$17,000` (`85%`) JDB Sleeve (`BOTH` mode)***

> **Account-Tier Execution Guidance:** SMALL ($10k-$35k: prioritize EU vertical spreads; use MES/M2K only when 1x stop <= 1R)

## 1. Capital Split & Unified Risk Budget

| Sleeve | Strategy Role | Cash Sleeve Reserved | Deployed Buying Power | Cash Buffer | Risk / Stop | Target / Payoff | Max Sleeve Risk |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Sleeve 1** | **Simon Black TimeFlies (`XSP`)** — Weekly Theta | **`$3,000`** (`15%`) | **`~$632`** (`3.2%` acct) | `$2,368` | `-$114` (`-18%` BP) | `+$63` (`+10%` BP/wk) | `$114` (`0.6%` acct) |
| **Sleeve 2** | **JDB (`@JDB_trading`)** — EU Options Spreads + CME Micro Futures (`MES`/`MNQ`/`M2K`) | **`$17,000`** (`85%`) | up to `$1,700` | `$15,300` | `1R = $510` (`2.55%` acct) | `>=5x` Linear / `3x–9x` Spreads | `$1,700` (`10%` sleeve) |
| **TOTAL** | **Combined EU Barbell (No Short Stock)** | **`$20,000`** (`100%`) | `~$2,332` max | `~$17,668` | — | Uncorrelated | **`$1,814`** (`9.1%` acct) |

### 1B. Live Open Positions & Remaining Capacity (`4` open | JDB Status: **`OVER_CAP`**)

- **TimeFlies Open:** `1` position(s) using **`$272` BP** (Remaining BP target: `$728`, Remaining cash sleeve: `$2,728`)
- **JDB Open:** `3` position(s) using **`$2,695` risk** (Remaining JDB open-risk capacity: **`$0`** | Saturated categories: `None`)

| ID | Sleeve | Symbol | Category | Instrument | Dir | Qty | Buying Power | Risk | Entry Date | Notes |
| :--- | :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `JDB-2026-12-09-MCD` | `JDB` | **`MCD`** | Consumer Discretionary | `option_spread` | `SHORT` | `1` | `$412` | `$424` | `2026-12-09` | 1 Bear Put spread 240P/260P ~185d |
| `JDB-2026-12-09-PLTR` | `JDB` | **`PLTR`** | Technology | `option_spread` | `SHORT` | `1` | `$1,000` | `$861` | `2026-12-09` | 1 Bear Put spread 160P/120P ~123d |
| `JDB-2026-12-10-QQQ` | `JDB` | **`QQQ`** | US Nasdaq 100 | `option_spread` | `SHORT` | `1` | `$908` | `$1,410` | `2026-12-10` | 1 Bear Put spread 600P/540P ~123d |
| `TF-2026-12-17-IWM` | `TIMEFLIES` | **`IWM`** | TimeFlies_Income | `option_5leg` | `NEUTRAL` | `1` | `$272` | `$49` | `2026-12-17` |  | Combo A BP: $66 + Combo B BP: $206 |

## 2. Combined Macro Trend & Volatility Posture

- **Sleeve 1 (TimeFlies Vol Posture):** STAND DOWN on `XSP` (STAND_DOWN_NEG_VRP, VRP `-12.6` < 0 — Hard Guard: DO NOT ENTER)
- **Sleeve 2 (JDB Trend Posture):** DEFENSIVE / SHORTS ACTIVE (Leader/Index below weekly regime MA — C2/C3-C4 shorts & selective C1/C3 longs active)
- **50-Ticker Breadth:** `28.0%` > Weekly `EMA20` | `82.0%` > Weekly `MA200` | Semiconductors < Weekly `EMA20`: `9/11`

## 3. Historical Barbell Context (`2015–2026`, Exact `$3,000` `XSP` + `$17,000` JDB)

| Component | Start Capital | 12y Net PnL | Win Rate | Profit Factor | Notes |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Sleeve 1: `XSP` TimeFlies (`1x` lot, IV-capped)** | `$3,000` | `$-2,501` | `37.6%` | `0.47` | `213` weekly cycles, AvgROC `-1.17%` |
| **Sleeve 2: JDB Linear (`MaxCat=2`, `QQQ<EMA20`)** | `$17,000` | `$+78,516` | `41.0%` | `1.66` | `156` trades, AvgR `+0.52R`, DD `44.6%` |
| **COMBINED BARBELL** | **`$20,000`** | **`$+76,010`** (`+380.1%`) | — | — | **CAGR `+13.97%`** · **Yearly Corr `+0.20`** · **Green Years `7/12`** · Yearly Max DD `28.1%` |

## 4. Sleeve 1 (`$3,000` Cash Sleeve → `~$1,000` Target Buying Power) — Simon Black TimeFlies

| Score | Verdict | Symbol | Fits `~$1,000` BP / `$3,000` Sleeve? | Spot | ATM IV (Cap) | VRP | Lots / Deployed BP | Cash Buffer |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **65** | `STAND_DOWN_NEG_VRP` | **`XSP`** | YES | `730.13` | `17.4%` (`<=25%`) | `-12.6` | `1x` (`~$632` BP) | `$2,368` |
| **60** | `STAND_DOWN_NEG_VRP` | **`^GSPC`** | NO (1-lot BP `$2,368`) | `7301.33` | `17.4%` (`<=25%`) | `-12.6` | `1x` (`~$2,368` BP) | `$3,632` |
| **60** | `STAND_DOWN_NEG_VRP` | **`^RUT`** | NO (1-lot BP `$1,399`) | `2687.17` | `21.7%` (`<=30%`) | `-2.8` | `1x` (`~$1,399` BP) | `$1,601` |
| **45** | `STAND_DOWN_NEG_VRP` | **`SPY`** | YES | `727.39` | `17.4%` (`<=25%`) | `-12.6` | `1x` (`~$635` BP) | `$2,365` |
| **35** | `STAND_DOWN_NEG_VRP` | **`QQQ`** | YES | `677.9` | `23.5%` (`<=30%`) | `-20.6` | `1x` (`~$645` BP) | `$2,355` |
| **25** | `SKIP_FEE_DRAG` | **`IWM`** | YES | `266.81` | `21.7%` (`<=30%`) | `-3.5` | `3x` (`~$815` BP) | `$2,185` |

### Active TimeFlies Ticket: **`XSP`** (`STAND_DOWN_NEG_VRP`, `1x` lot → `~$632` Buying Power backed by `$3,000` cash sleeve)

- **Expirations:** Front **`2026-12-24`** (`6 DTE`) | Back **`2026-12-31`** (`13 DTE`; use holiday-adjusted Thursday `Dec 24` if Friday is a holiday!) | **Hard Exit:** **`2026-12-22`** (`2 DTE`)
- **Buying Power & Targets:** Deployed BP **`~$632`** (`$2,368` cash buffer held for adjustments) | Profit Target **`+$63`** (`+10%` of BP / `+2.1%` of `$3,000` sleeve) | Hard Stop **`-$114`** (`-18%` of BP / `-0.57%` of total account)
- **Combo A (Put Diagonal):** `-1x 2026-12-24 714P / +1x 2026-12-31 711P` — Est Mid `~$1.57` **DEBIT**
- **Combo B (Call BWB):** `+1x 733C / -2x 738C / +1x 748C (2026-12-24)` — Est Mid `~$0.24` **CREDIT**
- **Net Entry & Greeks:** `~$+132`/lot | `Delta -11.9` · `Theta +$19.1/day` · `Vega +$6.8/1%IV` | **2-DTE Breakevens:** `704.58` (`-3.5%`) to `735.61` (`+0.8%`)
- **EU Execution Note (Validation 5):** `XSP` (Mini-SPX) is cash-settled European-style (no assignment, no PRIIPs block) and keeps BP strictly `<= $1,000` inside your `$3,000` cash sleeve (`$2,377` buffer); use tight mid-price combo limits (`<= $4`/side) or pass `--timeflies-bp 1700` to run `1x ^RUT` inside the same `$3,000` cash sleeve.

| Spot Move | Spot @ 2 DTE | Assumed IV | Est Net PnL / Lot | Est ROC |
| :---: | :---: | :---: | :---: | :---: |
| `-4.0%` | `700.93` | `19.1%` | `$-121` | `-19.1%` |
| `-3.0%` | `708.23` | `18.7%` | `$+47` | `+7.4%` |
| `-2.0%` | `715.53` | `18.3%` | `$+140` | `+22.1%` |
| `-1.0%` | `722.83` | `17.8%` | `$+124` | `+19.6%` |
| `+0.0%` | `730.13` | `17.4%` | `$+67` | `+10.6%` |
| `+1.0%` | `737.43` | `17.2%` | `$-37` | `-5.9%` |
| `+2.0%` | `744.74` | `17.0%` | `$-267` | `-42.3%` |
| `+3.0%` | `752.04` | `16.9%` | `$-495` | `-78.4%` |
| `+4.0%` | `759.34` | `16.7%` | `$-609` | `-96.4%` |

## 5. Sleeve 2 (`$17,000`, `1R = $510`, Mode: `BOTH`) — JDB Execution Plan

### 5A. Tier 1 — Actionable Now

| Score | Ticker | TF | Setup | Close (vs Entry) | Stop | Target | Live R/R | EU Options Spread / CME Micro Futures (`MES`/`MNQ`/`M2K`) | Est R/R & Sizing (`1R`) |
| :---: | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :--- | :--- |
| **100** | **`NVDA`** | `M` | `C3_BB_BULL_LONG` (LONG) | `141.22` (`+0.0%`) | `117.66` | `384.11` | **`10.31x`** | `Buy 145C / Sell 325C (~180d)` *(Opts only)* | **`10.04x`** (debit `~$16.3`, 1x min contract costs $1,630 (>1R=$510; narrow width or use 1x)) |
| **99** | **`FXI`** | `M` | `C3_BB_BULL_LONG` (LONG) | `30.6` (`-1.9%`) | `29.73` | `55.69` | **`28.97x`** | `Buy 32C / Sell 49C (~180d)` *(Opts only)* | **`11.69x`** (debit `~$1.34`, 3x contracts (max loss $402)) |
| **99** | **`EWG`** | `M` | `C3_BB_BULL_LONG` (LONG) | `39.36` (`+0.0%`) | `38.17` | `52.53` | **`11.05x`** | `Buy 41C / Sell 49C (~180d)` *(Opts only)* | **`5.09x`** (debit `~$1.31`, 3x contracts (max loss $394)) |
| **91** | **`MSFT`** | `W` | `C3_BB_BULL_LONG` (LONG) | `452.15` (`+0.0%`) | `416.58` | `717.75` | **`7.47x`** | `Buy 465C / Sell 650C (~180d)` *(Opts only)* | **`4.32x`** (debit `~$34.78`, 1x min contract costs $3,478 (>1R=$510; narrow width or use 1x)) |
| **81** | **`XLE`** | `W` | `C3_BB_BULL_LONG` (LONG) | `60.05` (`+0.0%`) | `56.43` | `91.83` | **`8.77x`** | `Buy 62C / Sell 84C (~180d)` *(Opts only)* | **`3.28x`** (debit `~$5.13`, 1x min contract costs $513 (>1R=$510; narrow width or use 1x)) |
| **81** | **`SPY`** | `W` | `C2_FIB50_SHORT` (SHORT) | `727.39` (`-0.6%`) | `750.18` | `568.39` | **`6.98x`** | `Buy 705P / Sell 610P (~180d)` / CME `ES/MES` | Opts: **`3.26x`** (debit `~$22.31`, 1x min contract costs $2,231 (>1R=$510; narrow width or use 1x)) <br> Fut: **`ES/MES`:** SELL 0x MES (1x stop risk $1,140 > 1R=$510 -> use EU Option Spread instead) · E~7,274 SL~7,502 T~5,684 (7.0x) |
| **80** | **`AMD`** | `W` | `C2_FIB50_SHORT` (SHORT) | `512.84` (`-0.3%`) | `570.47` | `208.55` | **`5.28x`** | `Buy 495P / Sell 285P (~180d)` *(Opts only)* | **`1.61x`** (debit `~$80.54`, 1x min contract costs $8,054 (>1R=$510; narrow width or use 1x)) |
| **77** | **`DIA`** | `W` | `C2_FIB50_SHORT` (SHORT) | `495.34` (`-3.0%`) | `523.26` | `412.18` | **`2.98x`** | `Buy 480P / Sell 435P (~180d)` / CME `YM/MYM` | Opts: **`3.21x`** (debit `~$10.69`, 1x min contract costs $1,069 (>1R=$510; narrow width or use 1x)) <br> Fut: **`YM/MYM`:** SELL 0x MYM (1x stop risk $1,396 > 1R=$510 -> use EU Option Spread instead) · E~49,534 SL~52,326 T~41,218 (3.0x) |
| **69** | **`XLI`** | `W` | `C2_FIB50_SHORT` (SHORT) | `165.98` (`-3.3%`) | `177.91` | `134.02` | **`2.68x`** | `Buy 160P / Sell 142.5P (~180d)` *(Opts only)* | **`3.08x`** (debit `~$4.29`, 1x contracts (max loss $429)) |

### 5B. Tier 2 — Top Armed C2 50% Limit Shorts (Trigger on Bounce)

| Score | Ticker | Category | Close → 50% Limit (Bounce) | SL @ 69.44% | Target MA200 | Exp R/R | EU Options Spread / CME Micro Futures (`MES`/`MNQ`/`M2K`) | Est R/R & Sizing (`1R`) |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :--- | :--- |
| **95** | **`CRWD`** | HighBeta_Momentum | `255.14` → **`254.52`** (`+-0.2%`) | `267.14` | `102.78` | **`12.69x`** | `Buy 245P / Sell 140P (~180d)` *(Opts only)* | **`1.57x`** (debit `~$40.86`, 1x min contract costs $4,086 (>1R=$510; narrow width or use 1x)) |
| **89** | **`IWM`** | US_Indices | `266.81` → **`279.22`** (`+4.7%`) | `288.53` | `219.49` | **`6.42x`** | `Buy 270P / Sell 235P (~180d)` / CME `RTY/M2K` | Opts: **`3.2x`** (debit `~$8.33`, 1x min contract costs $833 (>1R=$510; narrow width or use 1x)) <br> Fut: **`RTY/M2K`:** SELL 1x M2K (risk $465, margin $900 = 5.3% sleeve) · E~2,792 SL~2,885 T~2,195 (6.4x) |
| **83** | **`QQQ`** **`[ALREADY_HELD]`** | US_Indices | `677.9` → **`684.54`** (`+1.0%`) | `714.99` | `510.53` | **`5.71x`** | `Buy 665P / Sell 555P (~180d)` / CME `NQ/MNQ` | Opts: **`2.47x`** (debit `~$31.66`, 1x min contract costs $3,166 (>1R=$510; narrow width or use 1x)) <br> Fut: **`NQ/MNQ`:** SELL 0x MNQ (1x stop risk $2,497 > 1R=$510 -> use EU Option Spread instead) · E~28,066 SL~29,315 T~20,932 (5.7x) |
| **83** | **`EWN`** | EU_Global_Indices | `61.21` → **`65.06`** (`+6.3%`) | `67.7` | `49.44` | **`5.92x`** | `Buy 63P / Sell 53P (~180d)` *(Opts only)* | **`3.24x`** (debit `~$2.36`, 2x contracts (max loss $472)) |
| **73** | **`TSM`** | Semiconductors_AI | `355.06` → **`401.63`** (`+13.1%`) | `434.42` | `217.86` | **`5.61x`** | `Buy 390P / Sell 265P (~180d)` *(Opts only)* | **`1.99x`** (debit `~$41.85`, 1x min contract costs $4,185 (>1R=$510; narrow width or use 1x)) |

### 5C. Possible Setups Right Now (Developing / Near-Trigger)

| Status | Ticker | TF | Setup | Close | Trigger (Dist) | Linear R/R | EU Options Spread / CME Micro Futures (`MES`/`MNQ`/`M2K`) | Est R/R & Sizing | What to Wait For |
| :--- | :--- | :---: | :--- | :---: | :---: | :---: | :--- | :--- | :--- |
| `NEAR_LOWER_BB_LONG` | **`HYG`** | `M` | `C3_BB_BULL_LONG` (LONG) | `76.04` | `72.86` (`+4.4%`) | `3.93x` | `Buy 78C / Sell 86C (~180d)` *(Opts only)* | **`2.14x`** (debit `~$2.54`, 2x contracts (max loss $509)) | Wick touch of 72.86 closing above band -> Bull Call Spread |
| `NEAR_FLAT_UPPER_BB_SHORT` | **`UUP`** | `W` | `C3_C4_TOP_SHORT` (SHORT) | `30.49` | `30.46` (`-0.1%`) | `19.47x` | `Buy 30P / Sell 28P (~180d)` *(Opts only)* | **`3.01x`** (debit `~$0.5`, 10x contracts (max loss $499)) | Rejection wick at 30.46 closing below band -> Bear Put Spread or CME Micro |
| `NEAR_FLAT_UPPER_BB_SHORT` | **`AMZN`** | `W` | `C3_C4_TOP_SHORT` (SHORT) | `264.38` | `272.39` (`+3.0%`) | `7.38x` | `Buy 255P / Sell 215P (~180d)` *(Opts only)* | **`2.91x`** (debit `~$10.23`, 1x min contract costs $1,023 (>1R=$510; narrow width or use 1x)) | Rejection wick at 272.39 closing below band -> Bear Put Spread or CME Micro |
| `APPROACHING_C1_LONG` | **`TLT`** | `W` | `C1_MA_BREAK_LONG` (LONG) | `80.34` | `81.41` (`-1.3%`) | `1.01x` | `Buy 83C / Sell 95C (~180d)` *(Opts only)* | **`3.29x`** (debit `~$2.79`, 1x contracts (max loss $279)) | W close above 81.41 -> Bull Call Spread |
| `APPROACHING_C1_LONG` | **`ORCL`** | `W` | `C1_MA_BREAK_LONG` (LONG) | `120.46` | `126.76` (`-5.0%`) | `0.76x` | `Buy 125C / Sell 142.5C (~180d)` *(Opts only)* | **`0.99x`** (debit `~$8.77`, 1x min contract costs $877 (>1R=$510; narrow width or use 1x)) | W close above 126.76 -> Bull Call Spread |
| `DEFERRED_BY_SECTOR_CAP` | **`FXI`** | `W` | `C3_BB_BULL_LONG` (LONG) | `30.6` | `31.39` (`-2.5%`) | `16.54x` | `Buy 32C / Sell 42C (~180d)` *(Opts only)* | **`3.0x`** (debit `~$2.5`, 2x contracts (max loss $499)) | Take if you prefer this ticker over a higher-scored pick in the same sector |
| `DEFERRED_BY_SECTOR_CAP` | **`EWJ`** | `W` | `C2_FIB50_SHORT` (SHORT) | `88.63` | `91.26` (`-2.9%`) | `3.13x` | `Buy 89P / Sell 76P (~180d)` *(Opts only)* | **`2.28x`** (debit `~$3.96`, 1x contracts (max loss $396)) | Take if you prefer this ticker over a higher-scored pick in the same sector |
| `NEAR_RR_ARMED_C2` | **`EEM`** | `W` | `C2_FIB50_SHORT` (SHORT) | `57.05` | `61.74` (`+8.2%`) | `4.52x` | `Buy 60P / Sell 50P (~180d)` *(Opts only)* | **`2.59x`** (debit `~$2.78`, 1x contracts (max loss $278)) | Bounce to 61.74 (+8.2%) -> Bear Put Spread or CME Micro Future |
| `NEAR_RR_ARMED_C2` | **`MU`** | `W` | `C2_FIB50_SHORT` (SHORT) | `806.37` | `901.37` (`+11.8%`) | `4.66x` | `Buy 875P / Sell 420P (~180d)` *(Opts only)* | **`1.69x`** (debit `~$169.06`, 1x min contract costs $16,906 (>1R=$510; narrow width or use 1x)) | Bounce to 901.37 (+11.8%) -> Bear Put Spread or CME Micro Future |
| `NEAR_RR_ARMED_C2` | **`ASML`** | `W` | `C2_FIB50_SHORT` (SHORT) | `1434.43` | `1614.92` (`+12.6%`) | `4.37x` | `Buy 1565P / Sell 1130P (~180d)` *(Opts only)* | **`2.12x`** (debit `~$139.6`, 1x min contract costs $13,960 (>1R=$510; narrow width or use 1x)) | Bounce to 1614.92 (+12.6%) -> Bear Put Spread or CME Micro Future |
| `NEAR_RR_ARMED_C2` | **`SOXX`** | `W` | `C2_FIB50_SHORT` (SHORT) | `148.74` | `168.09` (`+13.0%`) | `4.0x` | `Buy 162.5P / Sell 110P (~180d)` *(Opts only)* | **`1.85x`** (debit `~$18.45`, 1x min contract costs $1,845 (>1R=$510; narrow width or use 1x)) | Bounce to 168.09 (+13.0%) -> Bear Put Spread or CME Micro Future |
| `NEAR_RR_ARMED_C2` | **`GOOGL`** | `W` | `C2_FIB50_SHORT` (SHORT) | `282.49` | `333.39` (`+18.0%`) | `4.33x` | `Buy 325P / Sell 240P (~180d)` *(Opts only)* | **`2.61x`** (debit `~$23.56`, 1x min contract costs $2,356 (>1R=$510; narrow width or use 1x)) | Bounce to 333.39 (+18.0%) -> Bear Put Spread or CME Micro Future |
| `NEAR_RR_ARMED_C2` | **`GLD`** | `W` | `C2_FIB50_SHORT` (SHORT) | `333.99` | `411.83` (`+23.3%`) | `3.38x` | `Buy 400P / Sell 315P (~180d)` / CME `GC/MGC` | Opts: **`2.95x`** (debit `~$21.52`, 1x min contract costs $2,152 (>1R=$510; narrow width or use 1x)) <br> Fut: **`GC/MGC`:** SELL 0x MGC (1x stop risk $4,109 > 1R=$510 -> use EU Option Spread instead) · E~4,448 SL~4,859 T~3,061 (3.4x) | Bounce to 411.83 (+23.3%) -> Bear Put Spread or CME Micro Future |
| `NEAR_RR_ARMED_C2` | **`KLAC`** | `W` | `C2_FIB50_SHORT` (SHORT) | `152.82` | `214.47` (`+40.3%`) | `3.32x` | `Buy 210P / Sell 125P (~180d)` *(Opts only)* | **`1.69x`** (debit `~$31.65`, 1x min contract costs $3,165 (>1R=$510; narrow width or use 1x)) | Bounce to 214.47 (+40.3%) -> Bear Put Spread or CME Micro Future |
| `NEAR_RR_ARMED_C2` | **`LRCX`** | `W` | `C2_FIB50_SHORT` (SHORT) | `197.18` | `304.27` (`+54.3%`) | `3.36x` | `Buy 295P / Sell 175P (~180d)` *(Opts only)* | **`1.61x`** (debit `~$46.06`, 1x min contract costs $4,606 (>1R=$510; narrow width or use 1x)) | Bounce to 304.27 (+54.3%) -> Bear Put Spread or CME Micro Future |
| `NEAR_RR_ARMED_C2` | **`AMAT`** | `W` | `C2_FIB50_SHORT` (SHORT) | `328.26` | `513.62` (`+56.5%`) | `3.2x` | `Buy 500P / Sell 305P (~180d)` *(Opts only)* | **`1.68x`** (debit `~$72.85`, 1x min contract costs $7,285 (>1R=$510; narrow width or use 1x)) | Bounce to 513.62 (+56.5%) -> Bear Put Spread or CME Micro Future |

## 6. Unified Weekly Execution Cadence (EU Trader)

1. **Thursday Late Session (`20:00–21:45 CET`) — Sleeve 1 (TimeFlies):** Check `RVX <= 30%`, verify the 5-leg curve in OptionStrat/IBKR, and enter Combo A + Combo B as mid-price limit orders (`~$632` BP inside `$3,000` cash sleeve). Set `+10%` TP, `-18%` SL alert, and Wednesday `2 DTE` exit alarm.
2. **Friday Close / Monday Open — Sleeve 2 (JDB `BOTH` mode):** Refresh via `python run.py barbell --refresh-cache`, execute any clean Tier 1 setups fitting `1R = $510` (use CME Micro Futures `MES`/`MNQ`/`M2K`/`MGC` only when `1x` micro stop `<= 1R` and margin `<= 30%` sleeve; otherwise use EU Vertical Option Spreads), and place resting alerts/limits at Tier 2 `50% Limit` levels.
3. **Before Every JDB Order:** For options, verify live broker Bid/Ask with `python run.py options-check --mode spread --fill ask` (never pay >5% half-spread). For CME Micro/E-Mini futures (`MES`/`ES`, `MNQ`/`NQ`, `M2K`/`RTY`, `MGC`), always attach a hard GTC stop-loss order at the `69.44%` invalidation level.
4. **Portfolio Risk Guardrails:** Never exceed `Max 2/Category` on JDB, keep JDB open risk `<= $1,700` (`10%` of JDB sleeve), and keep TimeFlies cash sleeve strictly capped at `$3,000`.
