# JDB (`@JDB_trading`) Live Strategy Action Plan — `2026-12-11`

*Generated: `2026-12-12T19:09:23` | Account: `$17,000` | Risk/Trade: `3.0%` (`$510`) | Instrument Mode: **`BOTH`** | Sector Cap: `Max 2/Category` | Short Gate: `QQQ < Weekly EMA20`*

## 1. Macro & Leader Regime Dashboard

- **Regime Verdict:** **DEFENSIVE / SHORTS ACTIVE (Leader/Index below weekly regime MA — C2/C3-C4 shorts & selective C1/C3 longs active)**
- **Watchlist Breadth:** `24.0%` above Weekly `EMA20` | `82.0%` above Weekly `MA200` | Semiconductors below Weekly `EMA20`: `10/11`

| Benchmark | Close | Weekly EMA20 | Weekly EMA50 | Weekly SMA200 | Below EMA20? | Realized Vol |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`GLD`** | `340.79` | `368.94` | `378.96` | `282.58` | YES | `28.6%` |
| **`IWM`** | `263.25` | `277.18` | `271.42` | `219.97` | YES | `21.6%` |
| **`QQQ`** | `640.57` | `681.72` | `665.86` | `508.62` | YES | `28.3%` |
| **`SOXX`** | `133.75` | `155.6` | `148.63` | `89.84` | YES | `53.9%` |
| **`SPY`** | `705.29` | `739.7` | `720.08` | `571.82` | YES | `20.7%` |
| **`TLT`** | `81.78` | `80.8` | `81.79` | `83.41` | NO | `12.0%` |

## 2. Validated Strategy Context (15y Weekly, Same Config)

| Mode | Final Equity | Total Return | CAGR | Max DD | Trades | WR | PF | Avg R | Worst R |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Linear Only (`Cat<=2`, `QQQ < Weekly EMA20`)** | `$96,076` | `+465.2%` | `+12.22%` | `44.6%` | 155 | `41.3%` | `1.66` | `+0.53R` | `-1.51R` |
| **Stressed Cake+Cherry (`15%` spread, `1.15x` IV)** | `$107,134` | `+530.2%` | `+13.03%` | `42.4%` | 166 | `48.2%` | `1.65` | `+0.57R` | `-1.30R` |

## 3. Tier 1 — Actionable Now (Triggered Recently & Valid)

| Score | Ticker | Category | TF | Setup | Signal Date | Close (vs Entry) | Stop | Target | Live R/R | EU Options Spread / CME Micro Futures (MES/MNQ/M2K) | Est R/R & Sizing (`1R`) | History |
| :---: | :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- | :--- |
| **99** | **`FXI`** | EU_Global_Indices | `M` | `C3_BB_BULL_LONG` (LONG) | `2026-11-30` | `31.46` (`-1.0%`) | `30.3` | `56.75` | **`21.76x`** | `Buy 32C / Sell 50C (~180d)` *(Opts only)* | **`9.1x`** (debit `~$1.78`, 2x contracts (max loss $356)) | 1 trades, AvgR=+0.77R |
| **89** | **`NVDA`** | Semiconductors_AI | `M` | `C3_BB_BULL_LONG` (LONG) | `2026-11-30` | `127.53` (`-16.3%`) | `123.68` | `431.99` | **`79.08x`** | `Buy 132.5C / Sell 355C (~180d)` *(Opts only)* | **`13.99x`** (debit `~$14.84`, 1x min contract costs $1,484 (>1R=$510; narrow width or use 1x)) | 3 trades, AvgR=+2.70R |
| **89** | **`FXI`** | EU_Global_Indices | `W` | `C3_BB_BULL_LONG` (LONG) | `2026-11-27` | `31.46` (`-1.7%`) | `30.3` | `45.77` | **`12.31x`** | `Buy 32C / Sell 42C (~180d)` *(Opts only)* | **`3.55x`** (debit `~$2.2`, 2x contracts (max loss $440)) | 1 trades, AvgR=+0.77R |
| **69** | **`SPY`** | US_Indices | `W` | `C2_FIB50_SHORT` (SHORT) | `2026-12-04` | `705.29` (`-3.9%`) | `752.63` | `570.24` | **`2.85x`** | `Buy 685P / Sell 605P (~180d)` / CME `MES` | Opts: **`3.11x`** (debit `~$19.47`, 1x min contract costs $1,947 (>1R=$510; narrow width or use 1x)) <br> Fut: **`MES`:** SELL 0x MES (1x stop risk $2,367 > 1R=$510 -> use EU Option Spread instead) · E~7,053 SL~7,526 T~5,702 (2.9x) | 6 trades, AvgR=-0.06R |

- **`FXI` execution note:** EU Options: Bull Call Debit Spread (defined risk, avoids US ETF PRIIPs block) or UCITS ETF / direct stock | Tags: `['C3_lower_BB_bull_pullback']`
- **`NVDA` execution note:** EU Options: Bull Call Debit Spread (defined risk, avoids US ETF PRIIPs block) or UCITS ETF / direct stock | Tags: `['C3_lower_BB_bull_pullback']`
- **`FXI` execution note:** EU Options: Bull Call Debit Spread (defined risk, avoids US ETF PRIIPs block) or UCITS ETF / direct stock | Tags: `['C3_lower_BB_bull_pullback']`
- **`SPY` execution note:** EU Bear Put Debit Spread (no short stock needed; short leg finances put skew & caps loss at debit; verify via jdb_options_check.py) | Tags: `['post_EMA50_break', 'low_IV_retracement']`

## 4. Tier 2 — Top Armed C2 Limit Setups (Waiting for 50% Retracement Bounce)

| Score | Ticker | Category | Trigger | Close | 50% Limit Entry (Bounce) | SL @ 69.44% | Target MA200 | Exp R/R | EU Options Spread / CME Micro Futures (MES/MNQ/M2K) | Est R/R & Sizing (`1R`) |
| :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- |
| **89** | **`IWM`** | US_Indices | `post_EMA50_break` | `263.25` | **`280.35`** (`+6.5%`) | `289.7` | `219.97` | **`6.46x`** | `Buy 270P / Sell 235P (~180d)` / CME `M2K` | Opts: **`3.39x`** (debit `~$7.97`, 1x min contract costs $797 (>1R=$510; narrow width or use 1x)) <br> Fut: **`M2K`:** SELL 1x M2K (risk $467, margin $900 = 5.3% sleeve) · E~2,804 SL~2,897 T~2,200 (6.5x) |
| **83** | **`QQQ`** | US_Indices | `post_EMA50_break` | `640.57` | **`684.54`** (`+6.9%`) | `714.99` | `508.62` | **`5.78x`** | `Buy 665P / Sell 555P (~180d)` / CME `MNQ` | Opts: **`2.61x`** (debit `~$30.46`, 1x min contract costs $3,046 (>1R=$510; narrow width or use 1x)) <br> Fut: **`MNQ`:** SELL 0x MNQ (1x stop risk $2,497 > 1R=$510 -> use EU Option Spread instead) · E~28,066 SL~29,315 T~20,853 (5.8x) |
| **83** | **`EWN`** | EU_Global_Indices | `post_EMA50_break` | `59.8` | **`65.06`** (`+8.8%`) | `67.7` | `49.33` | **`5.97x`** | `Buy 63P / Sell 53P (~180d)` *(Opts only)* | **`3.3x`** (debit `~$2.32`, 2x contracts (max loss $465)) |
| **73** | **`TSM`** | Semiconductors_AI | `post_EMA50_break` | `330.97` | **`401.72`** (`+21.4%`) | `434.47` | `216.51` | **`5.66x`** | `Buy 390P / Sell 265P (~180d)` *(Opts only)* | **`2.06x`** (debit `~$40.9`, 1x min contract costs $4,090 (>1R=$510; narrow width or use 1x)) |
| **73** | **`AMD`** | Semiconductors_AI | `pointed_roof_blowoff` | `420.28` | **`514.46`** (`+22.4%`) | `570.47` | `206.38` | **`5.5x`** | `Buy 500P / Sell 285P (~180d)` *(Opts only)* | **`1.76x`** (debit `~$78.0`, 1x min contract costs $7,800 (>1R=$510; narrow width or use 1x)) |

## 5. Possible Setups Right Now (Developing / Near-R/R / EU Option Spreads & CME Micro Futures)

*Not strict Tier 1/2 entries yet — emerging setups formatted for **`BOTH`** execution (CME Micro Futures `MES`/`MNQ`/`M2K`/`MGC` auto-upgrade to `ES`/`NQ`/`RTY` at `>=10` micros for larger accounts, and safely fall back to EU Vertical Option Spreads when `1x` micro risk exceeds `1R` on small accounts or no direct CME micro exists).*

| Status | Ticker | Category | TF | Setup | Close | Trigger (Dist) | Stop | Target | Linear R/R | EU Options Spread / CME Micro Futures (MES/MNQ/M2K) | Est R/R & Sizing | What to Wait For |
| :--- | :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- | :--- |
| `NEAR_LOWER_BB_LONG` | **`EWG`** | EU_Global_Indices | `M` | `C3_BB_BULL_LONG` (LONG) | `39.41` | `38.66` (`+1.9%`) | `38.47` | `52.55` | `13.92x` | `Buy 41C / Sell 49C (~180d)` *(Opts only)* | **`4.99x`** (debit `~$1.34`, 3x contracts (max loss $401)) | Wick touch of 38.66 closing above band -> Bull Call Spread |
| `NEAR_LOWER_BB_LONG` | **`XLE`** | Sectors_Macro | `W` | `C3_BB_BULL_LONG` (LONG) | `58.82` | `56.74` (`+3.7%`) | `56.46` | `91.08` | `13.65x` | `Buy 61C / Sell 83C (~180d)` *(Opts only)* | **`3.46x`** (debit `~$4.94`, 1x contracts (max loss $494)) | Wick touch of 56.74 closing above band -> Bull Call Spread |
| `NEAR_LOWER_BB_LONG` | **`HYG`** | Bonds_Commodities_FX | `M` | `C3_BB_BULL_LONG` (LONG) | `76.12` | `73.25` (`+3.9%`) | `72.88` | `90.11` | `4.32x` | `Buy 78C / Sell 87C (~180d)` *(Opts only)* | **`2.34x`** (debit `~$2.69`, 1x contracts (max loss $269)) | Wick touch of 73.25 closing above band -> Bull Call Spread |
| `NEAR_FLAT_UPPER_BB_SHORT` | **`UUP`** | Bonds_Commodities_FX | `W` | `C3_C4_TOP_SHORT` (SHORT) | `30.17` | `30.2` (`+0.1%`) | `30.42` | `26.71` | `13.77x` | `Buy 29P / Sell 28P (~180d)` *(Opts only)* | **`4.56x`** (debit `~$0.18`, 28x contracts (max loss $504)) | Rejection wick at 30.20 closing below band -> Bear Put Spread (no short stock) |
| `APPROACHING_C1_LONG` | **`TLT`** | Bonds_Commodities_FX | `W` | `C1_MA_BREAK_LONG` (LONG) | `81.78` | `81.79` (`-0.0%`) | `79.89` | `83.41` | `0.85x` | `Buy 84C / Sell 97C (~180d)` *(Opts only)* | **`3.22x`** (debit `~$3.08`, 1x contracts (max loss $308)) | W close above 81.79 -> Bull Call Spread |
| `APPROACHING_C1_LONG` | **`TLT`** | Bonds_Commodities_FX | `M` | `C1_MA_BREAK_LONG` (LONG) | `81.78` | `86.56` (`-5.5%`) | `79.22` | `90.6` | `0.55x` | `Buy 84C / Sell 88C (~180d)` *(Opts only)* | **`1.19x`** (debit `~$1.83`, 2x contracts (max loss $366)) | M close above 86.56 -> Bull Call Spread |
| `NEAR_RR_ARMED_C2` | **`EEM`** | EU_Global_Indices | `W` | `C2_FIB50_SHORT` (SHORT) | `57.3` | `62.61` (`+9.3%`) | `66.09` | `46.76` | `4.55x` | `Buy 61P / Sell 51P (~180d)` *(Opts only)* | **`2.52x`** (debit `~$2.84`, 1x contracts (max loss $284)) | Bounce to 62.61 (+9.3%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`AVGO`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `350.8` | `385.66` (`+9.9%`) | `427.52` | `216.99` | `4.03x` | `Buy 375P / Sell 260P (~180d)` *(Opts only)* | **`1.93x`** (debit `~$39.23`, 1x min contract costs $3,923 (>1R=$510; narrow width or use 1x)) | Bounce to 385.66 (+9.9%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`MU`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `756.75` | `901.37` (`+19.1%`) | `1038.71` | `257.81` | `4.69x` | `Buy 875P / Sell 420P (~180d)` *(Opts only)* | **`1.66x`** (debit `~$170.94`, 1x min contract costs $17,094 (>1R=$510; narrow width or use 1x)) | Bounce to 901.37 (+19.1%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`GLD`** | Bonds_Commodities_FX | `W` | `C2_FIB50_SHORT` (SHORT) | `340.79` | `411.83` (`+20.8%`) | `449.88` | `282.58` | `3.4x` | `Buy 400P / Sell 315P (~180d)` / CME `MGC` | Opts: **`2.96x`** (debit `~$21.45`, 1x min contract costs $2,145 (>1R=$510; narrow width or use 1x)) <br> Fut: **`MGC`:** SELL 0x MGC (1x stop risk $4,109 > 1R=$510 -> use EU Option Spread instead) · E~4,448 SL~4,859 T~3,052 (3.4x) | Bounce to 411.83 (+20.8%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`ASML`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `1313.11` | `1614.92` (`+23.0%`) | `1762.6` | `965.64` | `4.4x` | `Buy 1565P / Sell 1130P (~180d)` *(Opts only)* | **`2.2x`** (debit `~$135.84`, 1x min contract costs $13,584 (>1R=$510; narrow width or use 1x)) | Bounce to 1614.92 (+23.0%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`GOOGL`** | MegaCap_Growth | `W` | `C2_FIB50_SHORT` (SHORT) | `268.85` | `334.93` (`+24.6%`) | `363.26` | `207.1` | `4.51x` | `Buy 325P / Sell 240P (~180d)` *(Opts only)* | **`2.39x`** (debit `~$25.04`, 1x min contract costs $2,504 (>1R=$510; narrow width or use 1x)) | Bounce to 334.93 (+24.6%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`SOXX`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `133.75` | `168.34` (`+25.9%`) | `187.85` | `89.84` | `4.03x` | `Buy 162.5P / Sell 110P (~180d)` *(Opts only)* | **`1.97x`** (debit `~$17.67`, 1x min contract costs $1,767 (>1R=$510; narrow width or use 1x)) | Bounce to 168.34 (+25.9%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`KLAC`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `142.1` | `214.47` (`+50.9%`) | `250.28` | `94.98` | `3.34x` | `Buy 210P / Sell 125P (~180d)` *(Opts only)* | **`1.64x`** (debit `~$32.2`, 1x min contract costs $3,220 (>1R=$510; narrow width or use 1x)) | Bounce to 214.47 (+50.9%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`AMAT`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `309.87` | `513.62` (`+65.8%`) | `600.77` | `233.53` | `3.21x` | `Buy 500P / Sell 305P (~180d)` *(Opts only)* | **`1.71x`** (debit `~$71.97`, 1x min contract costs $7,197 (>1R=$510; narrow width or use 1x)) | Bounce to 513.62 (+65.8%) -> enter Bear Put Spread (no short stock) |
| `NEAR_RR_ARMED_C2` | **`LRCX`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `182.15` | `304.3` (`+67.1%`) | `356.02` | `129.77` | `3.37x` | `Buy 295P / Sell 172.5P (~180d)` *(Opts only)* | **`1.67x`** (debit `~$45.8`, 1x min contract costs $4,580 (>1R=$510; narrow width or use 1x)) | Bounce to 304.30 (+67.1%) -> enter Bear Put Spread (no short stock) |

## 6. Tier 3 — Early Crossroads Radar (Watch Closely Next 1–3 Bars)

| Ticker | Category | TF | Radar Type | Close | Key Level | Distance | Detail |
| :--- | :--- | :---: | :--- | :---: | :---: | :---: | :--- |
| **`EWG`** | EU_Global_Indices | `M` | `APPROACHING_C3_BB_BULL_LONG` | `39.41` | `38.66` (M_Lower_BB) | `+1.94%` | Within 1.9% of rising lower M Bollinger Band (watch for wick bounce) |
