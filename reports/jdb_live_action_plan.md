# JDB (`@JDB_trading`) Live Strategy Action Plan — `2026-12-18`

*Generated: `2026-12-22T12:02:54` | Account: `$200,000` | Risk/Trade: `2.0%` (`$4,000`) | Instrument Mode: **`MES`** | Sector Cap: `Max 2/Category` | Short Gate: `QQQ < Weekly EMA20`*

## 1. Macro & Leader Regime Dashboard

- **Regime Verdict:** **DEFENSIVE / SHORTS ACTIVE (Leader/Index below weekly regime MA — C2/C3-C4 shorts & selective C1/C3 longs active)**
- **Watchlist Breadth:** `28.0%` above Weekly `EMA20` | `82.0%` above Weekly `MA200` | Semiconductors below Weekly `EMA20`: `9/11`

| Benchmark | Close | Weekly EMA20 | Weekly EMA50 | Weekly SMA200 | Below EMA20? | Realized Vol |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`GLD`** | `333.99` | `365.61` | `377.2` | `283.39` | YES | `28.7%` |
| **`IWM`** | `266.81` | `275.18` | `270.18` | `219.49` | YES | `21.9%` |
| **`QQQ`** | `676.72` | `680.17` | `665.17` | `509.64` | YES | `29.9%` |
| **`SOXX`** | `148.74` | `154.74` | `148.41` | `90.22` | YES | `57.0%` |
| **`SPY`** | `727.39` | `736.35` | `718.12` | `571.66` | YES | `21.4%` |
| **`TLT`** | `80.34` | `80.46` | `81.41` | `83.03` | YES | `12.0%` |

## 2. Validated Strategy Context (15y Weekly, Same Config)

| Mode | Final Equity | Total Return | CAGR | Max DD | Trades | WR | PF | Avg R | Worst R |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Linear Only (`Cat<=2`, `QQQ < Weekly EMA20`)** | `$1,060,416` | `+430.2%` | `+11.76%` | `41.1%` | 193 | `43.0%` | `1.6` | `+0.60R` | `-2.08R` |
| **Stressed Cake+Cherry (`15%` spread, `1.15x` IV)** | `$1,007,834` | `+403.9%` | `+11.38%` | `24.8%` | 210 | `48.1%` | `1.67` | `+0.52R` | `-2.14R` |

## 3. Tier 1 — Actionable Now (Triggered Recently & Valid)

| Score | Ticker | Category | TF | Setup | Signal Date | Close (vs Entry) | Stop | Target | Live R/R | CME Micro Futures (MES/MNQ/M2K/MGC -> Opts Fallback) | Est R/R & Sizing (`1R`) | History |
| :---: | :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- | :--- |
| **100** | **`NVDA`** | Semiconductors_AI | `M` | `C3_BB_BULL_LONG` (LONG) | `2026-11-30` | `152.31` (`+0.0%`) | `123.68` | `431.99` | **`9.77x`** | Opts fallback: `Buy 157.5C / Sell 360C (~180d)` | No CME Micro -> **`11.05x`** (debit `~$16.81`, 2x contracts (max loss $3,361)) | 5 trades, AvgR=+1.14R |
| **99** | **`FXI`** | EU_Global_Indices | `M` | `C3_BB_BULL_LONG` (LONG) | `2026-11-30` | `31.19` (`+0.0%`) | `29.73` | `55.69` | **`16.84x`** | Opts fallback: `Buy 32C / Sell 50C (~180d)` | No CME Micro -> **`9.74x`** (debit `~$1.68`, 23x contracts (max loss $3,855)) | 1 trades, AvgR=+1.15R |
| **93** | **`XLE`** | Sectors_Macro | `W` | `C3_BB_BULL_LONG` (LONG) | `2026-12-18` | `59.65` (`+0.0%`) | `56.05` | `91.23` | **`8.77x`** | Opts fallback: `Buy 61C / Sell 83C (~180d)` | No CME Micro -> **`3.12x`** (debit `~$5.34`, 7x contracts (max loss $3,737)) | 8 trades, AvgR=+0.39R |
| **91** | **`MSFT`** | MegaCap_Growth | `W` | `C3_BB_BULL_LONG` (LONG) | `2026-12-18` | `452.15` (`+0.0%`) | `416.58` | `717.75` | **`7.47x`** | Opts fallback: `Buy 465C / Sell 650C (~180d)` | No CME Micro -> **`4.32x`** (debit `~$34.78`, 1x contracts (max loss $3,478)) | 10 trades, AvgR=+0.44R |
| **89** | **`FXI`** | EU_Global_Indices | `W` | `C3_BB_BULL_LONG` (LONG) | `2026-11-27` | `30.6` (`-2.5%`) | `29.73` | `44.92` | **`16.54x`** | Opts fallback: `Buy 32C / Sell 41C (~180d)` | No CME Micro -> **`4.62x`** (debit `~$1.6`, 24x contracts (max loss $3,841)) | 1 trades, AvgR=+1.15R |
| **81** | **`SPY`** | US_Indices | `W` | `C2_FIB50_SHORT` (SHORT) | `2026-12-04` | `727.39` (`-0.6%`) | `750.18` | `568.39` | **`6.98x`** | **CME `MES`** (`SELL`) | SELL 3x MES (risk $3,419, margin $4,500 = 2.2% sleeve) · E~7,274 SL~7,502 T~5,684 (7.0x) · *Cake+Cherry option: 2x MES + $1,721 in OTM option spread/ladder* | 6 trades, AvgR=-0.19R |
| **80** | **`AMD`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `2026-12-18` | `512.84` (`-0.3%`) | `570.47` | `208.55` | **`5.28x`** | Opts fallback: `Buy 495P / Sell 285P (~180d)` | No CME Micro -> **`1.61x`** (debit `~$80.54`, 1x min contract costs $8,054 (>1R=$4,000; narrow width or use 1x)) | 5 trades, AvgR=-0.89R |
| **77** | **`DIA`** | US_Indices | `W` | `C2_FIB50_SHORT` (SHORT) | `2026-12-04` | `495.34` (`-3.0%`) | `523.26` | `412.18` | **`2.98x`** | **CME `MYM`** (`SELL`) | SELL 2x MYM (risk $2,792, margin $2,200 = 1.1% sleeve) · E~49,534 SL~52,326 T~41,218 (3.0x) · *Cake+Cherry option: 1x MYM + $2,604 in OTM option spread/ladder* | 1 trades, AvgR=+0.16R |
| **75** | **`XLI`** | Sectors_Macro | `W` | `C2_FIB50_SHORT` (SHORT) | `2026-12-04` | `165.43` (`-3.3%`) | `177.33` | `133.58` | **`2.68x`** | Opts fallback: `Buy 160P / Sell 142.5P (~180d)` | No CME Micro -> **`2.98x`** (debit `~$4.4`, 9x contracts (max loss $3,961)) | 4 trades, AvgR=+1.11R |

- **`NVDA` execution note:** EU Options: Bull Call Debit Spread (defined risk, avoids US ETF PRIIPs block) or UCITS ETF / direct stock | Tags: `['C3_lower_BB_bull_pullback']`
- **`FXI` execution note:** EU Options: Bull Call Debit Spread (defined risk, avoids US ETF PRIIPs block) or UCITS ETF / direct stock | Tags: `['C3_lower_BB_bull_pullback']`
- **`XLE` execution note:** EU Options: Bull Call Debit Spread (defined risk, avoids US ETF PRIIPs block) or UCITS ETF / direct stock | Tags: `['C3_lower_BB_bull_pullback']`
- **`MSFT` execution note:** EU Options: Bull Call Debit Spread (defined risk, avoids US ETF PRIIPs block) or UCITS ETF / direct stock | Tags: `['C3_lower_BB_bull_pullback']`
- **`FXI` execution note:** EU Options: Bull Call Debit Spread (defined risk, avoids US ETF PRIIPs block) or UCITS ETF / direct stock | Tags: `['C3_lower_BB_bull_pullback']`
- **`SPY` execution note:** EU Bear Put Debit Spread (no short stock needed; short leg finances put skew & caps loss at debit; verify via jdb_options_check.py) | Tags: `['post_EMA50_break', 'low_IV_retracement']`
- **`AMD` execution note:** EU Bear Put Debit Spread (no short stock needed; short leg finances put skew & caps loss at debit; verify via jdb_options_check.py) | Tags: `['pointed_roof_blowoff', 'low_IV_retracement', 'C4_neg_RSI_div']`
- **`DIA` execution note:** EU Bear Put Debit Spread (no short stock needed; short leg finances put skew & caps loss at debit; verify via jdb_options_check.py) | Tags: `['post_SMA50_break', 'low_IV_retracement', 'C4_neg_RSI_div']`
- **`XLI` execution note:** EU Bear Put Debit Spread (no short stock needed; short leg finances put skew & caps loss at debit; verify via jdb_options_check.py) | Tags: `['post_EMA50_break', 'low_IV_retracement']`

## 4. Tier 2 — Top Armed C2 Limit Setups (Waiting for 50% Retracement Bounce)

| Score | Ticker | Category | Trigger | Close | 50% Limit Entry (Bounce) | SL @ 69.44% | Target MA200 | Exp R/R | CME Micro Futures (MES/MNQ/M2K/MGC -> Opts Fallback) | Est R/R & Sizing (`1R`) |
| :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- |
| **90** | **`CRWD`** | HighBeta_Momentum | `pointed_roof_blowoff` | `255.14` | **`254.52`** (`+-0.2%`) | `267.14` | `102.78` | **`12.69x`** | Opts fallback: `Buy 245P / Sell 140P (~180d)` | No CME Micro -> **`1.57x`** (debit `~$40.86`, 1x min contract costs $4,086 (>1R=$4,000; narrow width or use 1x)) |
| **89** | **`IWM`** | US_Indices | `post_EMA50_break` | `266.81` | **`279.22`** (`+4.7%`) | `288.53` | `219.49` | **`6.42x`** | **CME `M2K`** (`SELL`) | SELL 8x M2K (risk $3,722, margin $7,200 = 3.6% sleeve) · E~2,792 SL~2,885 T~2,195 (6.4x) · *Cake+Cherry option: 5x M2K + $1,673 in OTM option spread/ladder* |
| **88** | **`EWN`** | EU_Global_Indices | `post_EMA50_break` | `61.21` | **`65.06`** (`+6.3%`) | `67.7` | `49.44` | **`5.92x`** | Opts fallback: `Buy 63P / Sell 53P (~180d)` | No CME Micro -> **`3.24x`** (debit `~$2.36`, 16x contracts (max loss $3,778)) |
| **83** | **`QQQ`** | US_Indices | `post_EMA50_break` | `676.72` | **`683.35`** (`+1.0%`) | `713.75` | `509.64` | **`5.71x`** | **CME `MNQ`** (`SELL`) | SELL 1x MNQ (risk $2,492, margin $2,100 = 1.1% sleeve) · E~28,017 SL~29,264 T~20,895 (5.7x) · *Pure linear 1x MNQ (100% risk in futures; add options once 1R allows >=2 micros)* |
| **73** | **`TSM`** | Semiconductors_AI | `post_EMA50_break` | `355.06` | **`401.63`** (`+13.1%`) | `434.42` | `217.86` | **`5.61x`** | Opts fallback: `Buy 390P / Sell 265P (~180d)` | No CME Micro -> **`1.99x`** (debit `~$41.85`, 1x min contract costs $4,185 (>1R=$4,000; narrow width or use 1x)) |

## 5. Possible Setups Right Now (Developing / Near-R/R / EU Option Spreads & CME Micro Futures)

*Not strict Tier 1/2 entries yet — emerging setups formatted for **`MES`** execution (CME Micro Futures `MES`/`MNQ`/`M2K`/`MGC` auto-upgrade to `ES`/`NQ`/`RTY` at `>=10` micros for larger accounts, and safely fall back to EU Vertical Option Spreads when `1x` micro risk exceeds `1R` on small accounts or no direct CME micro exists).*

| Status | Ticker | Category | TF | Setup | Close | Trigger (Dist) | Stop | Target | Linear R/R | CME Micro Futures (MES/MNQ/M2K/MGC -> Opts Fallback) | Est R/R & Sizing | What to Wait For |
| :--- | :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- | :--- |
| `NEAR_LOWER_BB_LONG` | **`EWG`** | EU_Global_Indices | `M` | `C3_BB_BULL_LONG` (LONG) | `40.22` | `38.35` (`+4.9%`) | `38.16` | `54.57` | `6.96x` | Opts fallback: `Buy 41C / Sell 51C (~180d)` | No CME Micro -> **`4.49x`** (debit `~$1.82`, 21x contracts (max loss $3,824)) | Wick touch of 38.35 closing above band -> Bull Call Spread |
| `NEAR_FLAT_UPPER_BB_SHORT` | **`UUP`** | Bonds_Commodities_FX | `W` | `C3_C4_TOP_SHORT` (SHORT) | `30.49` | `30.46` (`-0.1%`) | `30.68` | `26.74` | `19.47x` | Opts fallback: `Buy 30P / Sell 28P (~180d)` | No CME Micro -> **`3.01x`** (debit `~$0.5`, 80x contracts (max loss $3,992)) | Rejection wick at 30.46 closing below band -> Bear Put Spread or CME Micro |
| `NEAR_FLAT_UPPER_BB_SHORT` | **`AMZN`** | MegaCap_Growth | `W` | `C3_C4_TOP_SHORT` (SHORT) | `264.38` | `272.39` (`+3.0%`) | `273.75` | `195.28` | `7.38x` | Opts fallback: `Buy 255P / Sell 215P (~180d)` | No CME Micro -> **`2.91x`** (debit `~$10.23`, 3x contracts (max loss $3,070)) | Rejection wick at 272.39 closing below band -> Bear Put Spread or CME Micro |
| `APPROACHING_C1_LONG` | **`TLT`** | Bonds_Commodities_FX | `W` | `C1_MA_BREAK_LONG` (LONG) | `80.34` | `81.41` (`-1.3%`) | `79.8` | `83.03` | `1.01x` | Opts fallback: `Buy 83C / Sell 95C (~180d)` | No CME Micro -> **`3.29x`** (debit `~$2.79`, 14x contracts (max loss $3,912)) | W close above 81.41 -> Bull Call Spread |
| `APPROACHING_C1_LONG` | **`ORCL`** | MegaCap_Growth | `W` | `C1_MA_BREAK_LONG` (LONG) | `120.46` | `126.76` (`-5.0%`) | `96.95` | `149.32` | `0.76x` | Opts fallback: `Buy 125C / Sell 142.5C (~180d)` | No CME Micro -> **`0.99x`** (debit `~$8.77`, 4x contracts (max loss $3,510)) | W close above 126.76 -> Bull Call Spread |
| `DEFERRED_BY_SECTOR_CAP` | **`EWJ`** | EU_Global_Indices | `W` | `C2_FIB50_SHORT` (SHORT) | `88.63` | `91.26` (`-2.9%`) | `94.49` | `70.26` | `3.13x` | Opts fallback: `Buy 89P / Sell 76P (~180d)` | No CME Micro -> **`2.28x`** (debit `~$3.96`, 10x contracts (max loss $3,961)) | Take if you prefer this ticker over a higher-scored pick in the same sector |
| `NEAR_RR_ARMED_C2` | **`EEM`** | EU_Global_Indices | `W` | `C2_FIB50_SHORT` (SHORT) | `57.05` | `61.74` (`+8.2%`) | `65.18` | `46.21` | `4.52x` | Opts fallback: `Buy 60P / Sell 50P (~180d)` | No CME Micro -> **`2.59x`** (debit `~$2.78`, 14x contracts (max loss $3,897)) | Bounce to 61.74 (+8.2%) -> Bear Put Spread or CME Micro Future |
| `NEAR_RR_ARMED_C2` | **`MU`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `806.37` | `901.37` (`+11.8%`) | `1038.71` | `261.56` | `4.66x` | Opts fallback: `Buy 875P / Sell 420P (~180d)` | No CME Micro -> **`1.69x`** (debit `~$169.06`, 1x min contract costs $16,906 (>1R=$4,000; narrow width or use 1x)) | Bounce to 901.37 (+11.8%) -> Bear Put Spread or CME Micro Future |
| `NEAR_RR_ARMED_C2` | **`ASML`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `1434.43` | `1614.92` (`+12.6%`) | `1762.6` | `969.65` | `4.37x` | Opts fallback: `Buy 1565P / Sell 1130P (~180d)` | No CME Micro -> **`2.12x`** (debit `~$139.6`, 1x min contract costs $13,960 (>1R=$4,000; narrow width or use 1x)) | Bounce to 1614.92 (+12.6%) -> Bear Put Spread or CME Micro Future |
| `NEAR_RR_ARMED_C2` | **`SOXX`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `148.74` | `168.09` (`+13.0%`) | `187.56` | `90.22` | `4.0x` | Opts fallback: `Buy 162.5P / Sell 110P (~180d)` | No CME Micro -> **`1.85x`** (debit `~$18.45`, 2x contracts (max loss $3,690)) | Bounce to 168.09 (+13.0%) -> Bear Put Spread or CME Micro Future |
| `NEAR_RR_ARMED_C2` | **`GOOGL`** | MegaCap_Growth | `W` | `C2_FIB50_SHORT` (SHORT) | `282.49` | `333.39` (`+18.0%`) | `362.32` | `208.04` | `4.33x` | Opts fallback: `Buy 325P / Sell 240P (~180d)` | No CME Micro -> **`2.61x`** (debit `~$23.56`, 1x contracts (max loss $2,356)) | Bounce to 333.39 (+18.0%) -> Bear Put Spread or CME Micro Future |
| `NEAR_RR_ARMED_C2` | **`GLD`** | Bonds_Commodities_FX | `W` | `C2_FIB50_SHORT` (SHORT) | `333.99` | `411.83` (`+23.3%`) | `449.88` | `283.39` | `3.38x` | `MGC` *(>1R -> Opts)* | SELL 0x MGC (1x stop risk $4,109 > 1R=$4,000 -> use EU Option Spread instead) · E~4,448 SL~4,859 T~3,061 (3.4x) · Fallback: `Buy 400P / Sell 315P (~180d)` (**`2.95x`** (debit `~$21.52`, 1x contracts (max loss $2,152))) | Bounce to 411.83 (+23.3%) -> Bear Put Spread or CME Micro Future |
| `NEAR_RR_ARMED_C2` | **`KLAC`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `152.82` | `214.47` (`+40.3%`) | `250.28` | `95.56` | `3.32x` | Opts fallback: `Buy 210P / Sell 125P (~180d)` | No CME Micro -> **`1.69x`** (debit `~$31.65`, 1x contracts (max loss $3,165)) | Bounce to 214.47 (+40.3%) -> Bear Put Spread or CME Micro Future |
| `NEAR_RR_ARMED_C2` | **`LRCX`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `197.18` | `304.27` (`+54.3%`) | `356.01` | `130.52` | `3.36x` | Opts fallback: `Buy 295P / Sell 175P (~180d)` | No CME Micro -> **`1.61x`** (debit `~$46.06`, 1x min contract costs $4,606 (>1R=$4,000; narrow width or use 1x)) | Bounce to 304.27 (+54.3%) -> Bear Put Spread or CME Micro Future |
| `NEAR_RR_ARMED_C2` | **`AMAT`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `328.26` | `513.62` (`+56.5%`) | `600.77` | `234.61` | `3.2x` | Opts fallback: `Buy 500P / Sell 305P (~180d)` | No CME Micro -> **`1.68x`** (debit `~$72.85`, 1x min contract costs $7,285 (>1R=$4,000; narrow width or use 1x)) | Bounce to 513.62 (+56.5%) -> Bear Put Spread or CME Micro Future |

## 6. Tier 3 — Early Crossroads Radar (Watch Closely Next 1–3 Bars)

| Ticker | Category | TF | Radar Type | Close | Key Level | Distance | Detail |
| :--- | :--- | :---: | :--- | :---: | :---: | :---: | :--- |
| **`MSFT`** | MegaCap_Growth | `W` | `APPROACHING_C3_BB_BULL_LONG` | `452.15` | `446.02` (W_Lower_BB) | `+1.38%` | Within 1.4% of rising lower W Bollinger Band (watch for wick bounce) |
| **`FXI`** | EU_Global_Indices | `M` | `APPROACHING_C3_BB_BULL_LONG` | `31.19` | `30.41` (M_Lower_BB) | `+2.57%` | Within 2.6% of rising lower M Bollinger Band (watch for wick bounce) |
