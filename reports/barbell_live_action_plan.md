# Unified EU Options Barbell Action Plan — `2026-12-18`

*Generated: `2026-12-22T12:02:17` | Total Account: `$20,000` = **`$3,000` (`15%`) Simon Black TimeFlies Cash Sleeve** (`~$587` deployed Buying Power + `~$2,413` cash buffer) + **`$17,000` (`85%`) JDB Sleeve (`BOTH` mode)***

> **Account-Tier Execution Guidance:** SMALL ($10k-$35k: prioritize EU vertical spreads; use MES/M2K only when 1x stop <= 1R)

## 1. Capital Split & Unified Risk Budget

| Sleeve | Strategy Role | Cash Sleeve Reserved | Deployed Buying Power | Cash Buffer | Risk / Stop | Target / Payoff | Max Sleeve Risk |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Sleeve 1** | **Simon Black TimeFlies (`XSP`)** — Weekly Theta | **`$3,000`** (`15%`) | **`~$587`** (`2.9%` acct) | `$2,413` | `-$106` (`-18%` BP) | `+$59` (`+10%` BP/wk) | `$106` (`0.5%` acct) |
| **Sleeve 2** | **JDB (`@JDB_trading`)** — EU Options Spreads + CME Micro Futures (`MES`/`MNQ`/`M2K`) | **`$17,000`** (`85%`) | up to `$1,700` | `$15,300` | `1R = $510` (`2.55%` acct) | `>=5x` Linear / `3x–9x` Spreads | `$1,700` (`10%` sleeve) |
| **TOTAL** | **Combined EU Barbell (No Short Stock)** | **`$20,000`** (`100%`) | `~$2,287` max | `~$17,713` | — | Uncorrelated | **`$1,806`** (`9.0%` acct) |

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

- **Sleeve 1 (TimeFlies Vol Posture):** STAND DOWN on `XSP` (STAND_DOWN_NEG_VRP, VRP `-4.6` < 0 — Hard Guard: DO NOT ENTER)
- **Sleeve 2 (JDB Trend Posture):** DEFENSIVE / SHORTS ACTIVE (Leader/Index below weekly regime MA — C2/C3-C4 shorts & selective C1/C3 longs active)
- **50-Ticker Breadth:** `28.0%` > Weekly `EMA20` | `82.0%` > Weekly `MA200` | Semiconductors < Weekly `EMA20`: `9/11`

## 3. Historical Barbell Context (`2015–2026`, Exact `$3,000` `XSP` + `$17,000` JDB)

| Component | Start Capital | 12y Net PnL | Win Rate | Profit Factor | Notes |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Sleeve 1: `XSP` TimeFlies (`1x` lot, IV-capped)** | `$3,000` | `$-2,558` | `38.7%` | `0.5` | `225` weekly cycles, AvgROC `-1.14%` |
| **Sleeve 2: JDB Linear (`MaxCat=2`, `QQQ<EMA20`)** | `$17,000` | `$+70,935` | `39.8%` | `1.58` | `161` trades, AvgR `+0.49R`, DD `44.8%` |
| **COMBINED BARBELL** | **`$20,000`** | **`$+68,328`** (`+341.6%`) | — | — | **CAGR `+13.18%`** · **Yearly Corr `+0.18`** · **Green Years `6/12`** · Yearly Max DD `29.3%` |

## 4. Sleeve 1 (`$3,000` Cash Sleeve → `~$1,000` Target Buying Power) — Simon Black TimeFlies

| Score | Verdict | Symbol | Fits `~$1,000` BP / `$3,000` Sleeve? | Spot | ATM IV (Cap) | VRP | Lots / Deployed BP | Cash Buffer |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **85** | `TOO_LARGE_FOR_ACCOUNT` | **`^RUT`** | NO (1-lot BP `$1,499`) | `2646.16` | `29.1%` (`<=30%`) | `+4.6` | `1x` (`~$1,499` BP) | `$1,501` |
| **65** | `STAND_DOWN_NEG_VRP` | **`XSP`** | YES | `706.62` | `23.2%` (`<=25%`) | `-4.6` | `1x` (`~$587` BP) | `$2,413` |
| **60** | `STAND_DOWN_NEG_VRP` | **`^GSPC`** | NO (1-lot BP `$2,791`) | `7066.17` | `23.2%` (`<=25%`) | `-4.6` | `1x` (`~$2,791` BP) | `$3,209` |
| **49** | `SKIP_FEE_DRAG` | **`IWM`** | YES | `267.59` | `26.0%` (`<=30%`) | `+3.4` | `4x` (`~$998` BP) | `$2,002` |
| **35** | `STAND_DOWN_HIGH_IV` | **`QQQ`** | YES | `677.99` | `43.5%` (`<=30%`) | `+5.7` | `1x` (`~$814` BP) | `$2,186` |
| **35** | `STAND_DOWN_HIGH_IV` | **`SPY`** | YES | `731.48` | `30.4%` (`<=25%`) | `+4.0` | `1x` (`~$681` BP) | `$2,319` |

### Active TimeFlies Ticket: **`XSP`** (`STAND_DOWN_NEG_VRP`, `1x` lot → `~$587` Buying Power backed by `$3,000` cash sleeve)

- **Expirations:** Front **`2026-12-18`** (`7 DTE`) | Back **`2026-12-24`** (`13 DTE`; use holiday-adjusted Thursday `Dec 24` if Friday is a holiday!) | **Hard Exit:** **`2026-12-16`** (`2 DTE`)
- **Buying Power & Targets:** Deployed BP **`~$587`** (`$2,413` cash buffer held for adjustments) | Profit Target **`+$59`** (`+10%` of BP / `+2.0%` of `$3,000` sleeve) | Hard Stop **`-$106`** (`-18%` of BP / `-0.53%` of total account)
- **Combo A (Put Diagonal):** `-1x 2026-12-18 691P / +1x 2026-12-24 688P` — Est Mid `~$1.84` **DEBIT**
- **Combo B (Call BWB):** `+1x 710C / -2x 715C / +1x 725C (2026-12-18)` — Est Mid `~$0.97` **CREDIT**
- **Net Entry & Greeks:** `~$+87`/lot | `Delta -7.9` · `Theta +$26.8/day` · `Vega +$7.3/1%IV` | **2-DTE Breakevens:** `673.05` (`-4.8%`) to `717.22` (`+1.5%`)
- **EU Execution Note (Validation 5):** `XSP` (Mini-SPX) is cash-settled European-style (no assignment, no PRIIPs block) and keeps BP strictly `<= $1,000` inside your `$3,000` cash sleeve (`$2,377` buffer); use tight mid-price combo limits (`<= $4`/side) or pass `--timeflies-bp 1700` to run `1x ^RUT` inside the same `$3,000` cash sleeve.

| Spot Move | Spot @ 2 DTE | Assumed IV | Est Net PnL / Lot | Est ROC |
| :---: | :---: | :---: | :---: | :---: |
| `-4.0%` | `678.35` | `25.6%` | `$+91` | `+15.4%` |
| `-3.0%` | `685.42` | `25.0%` | `$+193` | `+32.9%` |
| `-2.0%` | `692.48` | `24.4%` | `$+254` | `+43.3%` |
| `-1.0%` | `699.55` | `23.8%` | `$+247` | `+42.2%` |
| `+0.0%` | `706.62` | `23.2%` | `$+174` | `+29.6%` |
| `+1.0%` | `713.68` | `23.0%` | `$+52` | `+8.9%` |
| `+2.0%` | `720.75` | `22.8%` | `$-118` | `-20.1%` |
| `+3.0%` | `727.82` | `22.6%` | `$-289` | `-49.2%` |
| `+4.0%` | `734.88` | `22.3%` | `$-420` | `-71.6%` |

## 5. Sleeve 2 (`$17,000`, `1R = $510`, Mode: `BOTH`) — JDB Execution Plan

### 5A. Tier 1 — Actionable Now

| Score | Ticker | TF | Setup | Close (vs Entry) | Stop | Target | Live R/R | EU Options Spread / CME Micro Futures (`MES`/`MNQ`/`M2K`) | Est R/R & Sizing (`1R`) |
| :---: | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :--- | :--- |
| **100** | **`NVDA`** | `M` | `C3_BB_BULL_LONG` (LONG) | `152.31` (`+0.0%`) | `123.68` | `431.99` | **`9.77x`** | `Buy 157.5C / Sell 360C (~180d)` *(Opts only)* | **`11.05x`** (debit `~$16.81`, 1x min contract costs $1,681 (>1R=$510; narrow width or use 1x)) |
| **99** | **`FXI`** | `M` | `C3_BB_BULL_LONG` (LONG) | `31.19` (`+0.0%`) | `29.73` | `55.69` | **`16.84x`** | `Buy 32C / Sell 50C (~180d)` *(Opts only)* | **`9.74x`** (debit `~$1.68`, 3x contracts (max loss $503)) |
| **91** | **`MSFT`** | `W` | `C3_BB_BULL_LONG` (LONG) | `452.15` (`+0.0%`) | `416.58` | `717.75` | **`7.47x`** | `Buy 465C / Sell 650C (~180d)` *(Opts only)* | **`4.32x`** (debit `~$34.78`, 1x min contract costs $3,478 (>1R=$510; narrow width or use 1x)) |
| **89** | **`FXI`** | `W` | `C3_BB_BULL_LONG` (LONG) | `30.6` (`-2.5%`) | `29.73` | `44.92` | **`16.54x`** | `Buy 32C / Sell 41C (~180d)` *(Opts only)* | **`4.62x`** (debit `~$1.6`, 3x contracts (max loss $480)) |
| **81** | **`XLE`** | `W` | `C3_BB_BULL_LONG` (LONG) | `59.65` (`+0.0%`) | `56.05` | `91.23` | **`8.77x`** | `Buy 61C / Sell 83C (~180d)` *(Opts only)* | **`3.12x`** (debit `~$5.34`, 1x min contract costs $534 (>1R=$510; narrow width or use 1x)) |
| **81** | **`SPY`** | `W` | `C2_FIB50_SHORT` (SHORT) | `727.39` (`-0.6%`) | `750.18` | `568.39` | **`6.98x`** | `Buy 705P / Sell 610P (~180d)` / CME `ES/MES` | Opts: **`3.26x`** (debit `~$22.31`, 1x min contract costs $2,231 (>1R=$510; narrow width or use 1x)) <br> Fut: **`ES/MES`:** SELL 0x MES (1x stop risk $1,140 > 1R=$510 -> use EU Option Spread instead) · E~7,274 SL~7,502 T~5,684 (7.0x) |
| **80** | **`AMD`** | `W` | `C2_FIB50_SHORT` (SHORT) | `512.84` (`-0.3%`) | `570.47` | `208.55` | **`5.28x`** | `Buy 495P / Sell 285P (~180d)` *(Opts only)* | **`1.61x`** (debit `~$80.54`, 1x min contract costs $8,054 (>1R=$510; narrow width or use 1x)) |
| **77** | **`DIA`** | `W` | `C2_FIB50_SHORT` (SHORT) | `495.34` (`-3.0%`) | `523.26` | `412.18` | **`2.98x`** | `Buy 480P / Sell 435P (~180d)` / CME `YM/MYM` | Opts: **`3.21x`** (debit `~$10.69`, 1x min contract costs $1,069 (>1R=$510; narrow width or use 1x)) <br> Fut: **`YM/MYM`:** SELL 0x MYM (1x stop risk $1,396 > 1R=$510 -> use EU Option Spread instead) · E~49,534 SL~52,326 T~41,218 (3.0x) |
| **69** | **`XLI`** | `W` | `C2_FIB50_SHORT` (SHORT) | `165.43` (`-3.3%`) | `177.33` | `133.58` | **`2.68x`** | `Buy 160P / Sell 142.5P (~180d)` *(Opts only)* | **`2.98x`** (debit `~$4.4`, 1x contracts (max loss $440)) |

### 5B. Tier 2 — Top Armed C2 50% Limit Shorts (Trigger on Bounce)

| Score | Ticker | Category | Close → 50% Limit (Bounce) | SL @ 69.44% | Target MA200 | Exp R/R | EU Options Spread / CME Micro Futures (`MES`/`MNQ`/`M2K`) | Est R/R & Sizing (`1R`) |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :--- | :--- |
| **95** | **`CRWD`** | HighBeta_Momentum | `255.14` → **`254.52`** (`+-0.2%`) | `267.14` | `102.78` | **`12.69x`** | `Buy 245P / Sell 140P (~180d)` *(Opts only)* | **`1.57x`** (debit `~$40.86`, 1x min contract costs $4,086 (>1R=$510; narrow width or use 1x)) |
| **89** | **`IWM`** | US_Indices | `266.81` → **`279.22`** (`+4.7%`) | `288.53` | `219.49` | **`6.42x`** | `Buy 270P / Sell 235P (~180d)` / CME `RTY/M2K` | Opts: **`3.2x`** (debit `~$8.33`, 1x min contract costs $833 (>1R=$510; narrow width or use 1x)) <br> Fut: **`RTY/M2K`:** SELL 1x M2K (risk $465, margin $900 = 5.3% sleeve) · E~2,792 SL~2,885 T~2,195 (6.4x) |
| **83** | **`QQQ`** **`[ALREADY_HELD]`** | US_Indices | `676.72` → **`683.35`** (`+1.0%`) | `713.75` | `509.64` | **`5.71x`** | `Buy 665P / Sell 555P (~180d)` / CME `NQ/MNQ` | Opts: **`2.44x`** (debit `~$31.95`, 1x min contract costs $3,195 (>1R=$510; narrow width or use 1x)) <br> Fut: **`NQ/MNQ`:** SELL 0x MNQ (1x stop risk $2,492 > 1R=$510 -> use EU Option Spread instead) · E~28,017 SL~29,264 T~20,895 (5.7x) |
| **83** | **`EWN`** | EU_Global_Indices | `61.21` → **`65.06`** (`+6.3%`) | `67.7` | `49.44` | **`5.92x`** | `Buy 63P / Sell 53P (~180d)` *(Opts only)* | **`3.24x`** (debit `~$2.36`, 2x contracts (max loss $472)) |
| **73** | **`TSM`** | Semiconductors_AI | `355.06` → **`401.63`** (`+13.1%`) | `434.42` | `217.86` | **`5.61x`** | `Buy 390P / Sell 265P (~180d)` *(Opts only)* | **`1.99x`** (debit `~$41.85`, 1x min contract costs $4,185 (>1R=$510; narrow width or use 1x)) |

### 5C. Possible Setups Right Now (Developing / Near-Trigger)

| Status | Ticker | TF | Setup | Close | Trigger (Dist) | Linear R/R | EU Options Spread / CME Micro Futures (`MES`/`MNQ`/`M2K`) | Est R/R & Sizing | What to Wait For |
| :--- | :--- | :---: | :--- | :---: | :---: | :---: | :--- | :--- | :--- |
| `NEAR_LOWER_BB_LONG` | **`EWG`** | `M` | `C3_BB_BULL_LONG` (LONG) | `40.22` | `38.35` (`+4.9%`) | `6.96x` | `Buy 41C / Sell 51C (~180d)` *(Opts only)* | **`4.49x`** (debit `~$1.82`, 2x contracts (max loss $364)) | Wick touch of 38.35 closing above band -> Bull Call Spread |
| `NEAR_FLAT_UPPER_BB_SHORT` | **`UUP`** | `W` | `C3_C4_TOP_SHORT` (SHORT) | `30.49` | `30.46` (`-0.1%`) | `19.47x` | `Buy 30P / Sell 28P (~180d)` *(Opts only)* | **`3.01x`** (debit `~$0.5`, 10x contracts (max loss $499)) | Rejection wick at 30.46 closing below band -> Bear Put Spread or CME Micro |
| `NEAR_FLAT_UPPER_BB_SHORT` | **`AMZN`** | `W` | `C3_C4_TOP_SHORT` (SHORT) | `264.38` | `272.39` (`+3.0%`) | `7.38x` | `Buy 255P / Sell 215P (~180d)` *(Opts only)* | **`2.91x`** (debit `~$10.23`, 1x min contract costs $1,023 (>1R=$510; narrow width or use 1x)) | Rejection wick at 272.39 closing below band -> Bear Put Spread or CME Micro |
| `APPROACHING_C1_LONG` | **`TLT`** | `W` | `C1_MA_BREAK_LONG` (LONG) | `80.34` | `81.41` (`-1.3%`) | `1.01x` | `Buy 83C / Sell 95C (~180d)` *(Opts only)* | **`3.29x`** (debit `~$2.79`, 1x contracts (max loss $279)) | W close above 81.41 -> Bull Call Spread |
| `APPROACHING_C1_LONG` | **`ORCL`** | `W` | `C1_MA_BREAK_LONG` (LONG) | `120.46` | `126.76` (`-5.0%`) | `0.76x` | `Buy 125C / Sell 142.5C (~180d)` *(Opts only)* | **`0.99x`** (debit `~$8.77`, 1x min contract costs $877 (>1R=$510; narrow width or use 1x)) | W close above 126.76 -> Bull Call Spread |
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

1. **Thursday Late Session (`20:00–21:45 CET`) — Sleeve 1 (TimeFlies):** Check `RVX <= 30%`, verify the 5-leg curve in OptionStrat/IBKR, and enter Combo A + Combo B as mid-price limit orders (`~$587` BP inside `$3,000` cash sleeve). Set `+10%` TP, `-18%` SL alert, and Wednesday `2 DTE` exit alarm.
2. **Friday Close / Monday Open — Sleeve 2 (JDB `BOTH` mode):** Refresh via `python run.py barbell --refresh-cache`, execute any clean Tier 1 setups fitting `1R = $510` (use CME Micro Futures `MES`/`MNQ`/`M2K`/`MGC` only when `1x` micro stop `<= 1R` and margin `<= 30%` sleeve; otherwise use EU Vertical Option Spreads), and place resting alerts/limits at Tier 2 `50% Limit` levels.
3. **Before Every JDB Order:** For options, verify live broker Bid/Ask with `python run.py options-check --mode spread --fill ask` (never pay >5% half-spread). For CME Micro/E-Mini futures (`MES`/`ES`, `MNQ`/`NQ`, `M2K`/`RTY`, `MGC`), always attach a hard GTC stop-loss order at the `69.44%` invalidation level.
4. **Portfolio Risk Guardrails:** Never exceed `Max 2/Category` on JDB, keep JDB open risk `<= $1,700` (`10%` of JDB sleeve), and keep TimeFlies cash sleeve strictly capped at `$3,000`.
