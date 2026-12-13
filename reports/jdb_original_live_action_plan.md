# JDB (`@JDB_trading`) Live Strategy Action Plan — `2026-12-11`

*Generated: `2026-12-13T16:56:27` | Account: `$100,000` | Risk/Trade: `1.0%` (`$1,000`) | Instrument Mode: **`JDB_ORIGINAL`** | Sector Cap: `Max 2/Category` | Short Gate: `QQQ < Weekly EMA20`*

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

## 3. Tier 1 — Actionable Now (Triggered Recently & Valid)

| Score | Ticker | Category | TF | Setup | Signal Date | Close (vs Entry) | Stop | Target | Live R/R | Original JDB Cake (2/3 Shares) + Cherry (1/3 K1/K2/K3 Ladder) | Est R/R & Sizing (`1R`) | History |
| :---: | :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- | :--- |
| **99** | **`FXI`** | EU_Global_Indices | `M` | `C3_BB_BULL_LONG` (LONG) | `2026-11-30` | `31.78` (`+0.0%`) | `30.3` | `56.75` | **`16.84x`** | **BUY 449 sh** + `40C/48C/57C (~365d)` | **`PASS 10.71x`** (Tail `12.8x`) · Cake risk `$666` (handoff `40`) · Cherry: 4x sets (4x each strike, cost $287) | no prior trades |
| **98** | **`NVDA`** | Semiconductors_AI | `M` | `C3_BB_BULL_LONG` (LONG) | `2026-11-30` | `152.31` (`+0.0%`) | `123.68` | `431.99` | **`9.77x`** | **BUY 23 sh** + `245C/340C/430C (~365d)` | **`PASS 11.57x`** (Tail `14.52x`) · Cake risk `$658` (handoff `245`) · Cherry: 1x min set costs $637 (>1/3R=$333; use K1/K2 only or larger account) | no prior trades |
| **89** | **`FXI`** | EU_Global_Indices | `W` | `C3_BB_BULL_LONG` (LONG) | `2026-11-27` | `31.46` (`-1.7%`) | `30.3` | `45.77` | **`12.31x`** | **`BUY 860 sh`** *(100% Linear; skip ladder)* | **`Linear 12.31x`** (risk `$1,000`) · Ladder `36C/41C/46C (~365d)` **FAILS 5x (`3.36x`)** | no prior trades |
| **69** | **`SPY`** | US_Indices | `W` | `C2_FIB50_SHORT` (SHORT) | `2026-12-04` | `705.29` (`-3.9%`) | `752.63` | `570.24` | **`2.85x`** | ~~SHORT 14 sh~~ *(FAIL <5x)* | **`FAIL 0.78x`** (Linear `2.85x` < 5x gate) | no prior trades |

- **`FXI` execution note:** Linear Stocks/ETF (or 2/3 Cake + 1/3 6-12M Call Ladder if liquid) | Tags: `['C3_lower_BB_bull_pullback']`
- **`NVDA` execution note:** Linear Stocks/ETF (or 2/3 Cake + 1/3 6-12M Call Ladder if liquid) | Tags: `['C3_lower_BB_bull_pullback']`
- **`FXI` execution note:** Linear Stocks/ETF (or 2/3 Cake + 1/3 6-12M Call Ladder if liquid) | Tags: `['C3_lower_BB_bull_pullback']`
- **`SPY` execution note:** 2/3 Linear Short + 1/3 Put Spread/Ladder (verify <5% half-spread & >=5x R/R via jdb_options_check.py) | Tags: `['post_EMA50_break', 'low_IV_retracement']`

## 4. Tier 2 — Top Armed C2 Limit Setups (Waiting for 50% Retracement Bounce)

| Score | Ticker | Category | Trigger | Close | 50% Limit Entry (Bounce) | SL @ 69.44% | Target MA200 | Exp R/R | Original JDB Cake (2/3 Shares) + Cherry (1/3 K1/K2/K3 Ladder) | Est R/R & Sizing (`1R`) |
| :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- |
| **84** | **`IWM`** | US_Indices | `post_EMA50_break` | `263.25` | **`280.35`** (`+6.5%`) | `289.7` | `219.97` | **`6.46x`** | **`SHORT 107 sh`** *(100% Linear; skip ladder)* | **`Linear 6.46x`** (risk `$1,000`) · Ladder `260P/240P/220P (~365d)` **FAILS 5x (`1.66x`)** |
| **83** | **`QQQ`** | US_Indices | `post_EMA50_break` | `640.57` | **`684.54`** (`+6.9%`) | `714.99` | `508.62` | **`5.78x`** | **`SHORT 32 sh`** *(100% Linear; skip ladder)* | **`Linear 5.78x`** (risk `$974`) · Ladder `625P/565P/510P (~365d)` **FAILS 5x (`1.39x`)** |
| **83** | **`EWN`** | EU_Global_Indices | `post_EMA50_break` | `59.8` | **`65.06`** (`+8.8%`) | `67.7` | `49.33` | **`5.97x`** | **`SHORT 379 sh`** *(100% Linear; skip ladder)* | **`Linear 5.97x`** (risk `$1,000`) · Ladder `60P/55P/49P (~365d)` **FAILS 5x (`1.57x`)** |
| **78** | **`AMD`** | Semiconductors_AI | `pointed_roof_blowoff` | `420.28` | **`514.46`** (`+22.4%`) | `570.47` | `206.38` | **`5.5x`** | **`SHORT 17 sh`** *(100% Linear; skip ladder)* | **`Linear 5.5x`** (risk `$952`) · Ladder `410P/310P/205P (~365d)` **FAILS 5x (`1.38x`)** |
| **73** | **`TSM`** | Semiconductors_AI | `post_EMA50_break` | `330.97` | **`401.72`** (`+21.4%`) | `434.47` | `216.51` | **`5.66x`** | **`SHORT 30 sh`** *(100% Linear; skip ladder)* | **`Linear 5.66x`** (risk `$982`) · Ladder `340P/280P/215P (~365d)` **FAILS 5x (`1.41x`)** |

## 5. Possible Setups Right Now (Developing / Near-R/R / EU Option Spreads & CME Micro Futures)

*Not strict Tier 1/2 entries yet — emerging setups formatted in **Original `@JDB_trading` Cake+Cherry** mode: `2/3` Linear Underlying Shares (hard stop, hand-off at `K1`) + `1/3` 3-Strike OTM Option Ladder (`K1`/`K2`/`K3`, ~12M maturity, uncapped `K3` runner).*

| Status | Ticker | Category | TF | Setup | Close | Trigger (Dist) | Stop | Target | Linear R/R | Original JDB Cake (2/3 Shares) + Cherry (1/3 K1/K2/K3 Ladder) | Est R/R & Sizing | What to Wait For |
| :--- | :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- | :--- |
| `NEAR_LOWER_BB_LONG` | **`XLE`** | Sectors_Macro | `W` | `C3_BB_BULL_LONG` (LONG) | `58.82` | `56.74` (`+3.7%`) | `56.46` | `91.08` | `13.65x` | **`BUY 423 sh`** *(100% Linear; skip ladder)* | **`Linear 13.67x`** (risk `$998`) · Ladder `70C/80C/91C (~365d)` **FAILS 5x (`3.57x`)** | Wick touch of 56.74 closing above band -> Buy 2/3 Cake + 1/3 Call Ladder |
| `NEAR_LOWER_BB_LONG` | **`EWG`** | EU_Global_Indices | `M` | `C3_BB_BULL_LONG` (LONG) | `40.22` | `38.35` (`+4.9%`) | `38.16` | `54.57` | `6.96x` | **`BUY 485 sh`** *(100% Linear; skip ladder)* | **`Linear 6.97x`** (risk `$999`) · Ladder `45C/50C/55C (~365d)` **FAILS 5x (`2.74x`)** | Wick touch of 38.35 closing above band -> Buy 2/3 Cake + 1/3 Call Ladder |
| `NEAR_FLAT_UPPER_BB_SHORT` | **`UUP`** | Bonds_Commodities_FX | `W` | `C3_C4_TOP_SHORT` (SHORT) | `30.17` | `30.2` (`+0.1%`) | `30.42` | `26.71` | `13.77x` | **`SHORT 1,657 sh`** *(100% Linear; skip ladder)* | **`Linear 13.84x`** (risk `$414`) · Ladder `29P/28P/27P (~365d)` **FAILS 5x (`2.98x`)** | Rejection wick at 30.20 closing below band -> Short 2/3 Cake + 1/3 Put Ladder |
| `APPROACHING_C1_LONG` | **`TLT`** | Bonds_Commodities_FX | `W` | `C1_MA_BREAK_LONG` (LONG) | `81.78` | `81.79` (`-0.0%`) | `79.89` | `83.41` | `0.85x` | ~~BUY 352 sh~~ *(FAIL <5x)* | **`FAIL -0.16x`** (Linear `0.86x` < 5x gate) | W close above 81.79 -> Buy 2/3 Cake + 1/3 Call Ladder |
| `NEAR_RR_ARMED_C2` | **`EEM`** | EU_Global_Indices | `W` | `C2_FIB50_SHORT` (SHORT) | `57.3` | `62.61` (`+9.3%`) | `66.09` | `46.76` | `4.55x` | ~~SHORT 191 sh~~ *(FAIL <5x)* | **`FAIL 1.14x`** (Linear `4.55x` < 5x gate) | Bounce to 62.61 (+9.3%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`AVGO`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `350.8` | `385.66` (`+9.9%`) | `427.52` | `216.99` | `4.03x` | ~~SHORT 15 sh~~ *(FAIL <5x)* | **`FAIL 0.95x`** (Linear `4.03x` < 5x gate) | Bounce to 385.66 (+9.9%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`MU`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `756.75` | `901.37` (`+19.1%`) | `1038.71` | `257.81` | `4.69x` | ~~SHORT 4 sh~~ *(FAIL <5x)* | **`FAIL 1.24x`** (Linear `4.69x` < 5x gate) | Bounce to 901.37 (+19.1%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`GLD`** | Bonds_Commodities_FX | `W` | `C2_FIB50_SHORT` (SHORT) | `340.79` | `411.83` (`+20.8%`) | `449.88` | `282.58` | `3.4x` | ~~SHORT 17 sh~~ *(FAIL <5x)* | **`FAIL 1.05x`** (Linear `3.4x` < 5x gate) | Bounce to 411.83 (+20.8%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`ASML`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `1313.11` | `1614.92` (`+23.0%`) | `1762.6` | `965.64` | `4.4x` | ~~SHORT 4 sh~~ *(FAIL <5x)* | **`FAIL 1.08x`** (Linear `4.4x` < 5x gate) | Bounce to 1614.92 (+23.0%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`GOOGL`** | MegaCap_Growth | `W` | `C2_FIB50_SHORT` (SHORT) | `268.85` | `334.93` (`+24.6%`) | `363.26` | `207.1` | `4.51x` | ~~SHORT 23 sh~~ *(FAIL <5x)* | **`FAIL 1.26x`** (Linear `4.51x` < 5x gate) | Bounce to 334.93 (+24.6%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`SOXX`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `133.75` | `168.34` (`+25.9%`) | `187.85` | `89.84` | `4.03x` | ~~SHORT 34 sh~~ *(FAIL <5x)* | **`FAIL 0.99x`** (Linear `4.02x` < 5x gate) | Bounce to 168.34 (+25.9%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`KLAC`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `142.1` | `214.47` (`+50.9%`) | `250.28` | `94.98` | `3.34x` | ~~SHORT 18 sh~~ *(FAIL <5x)* | **`FAIL 0.81x`** (Linear `3.34x` < 5x gate) | Bounce to 214.47 (+50.9%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`AMAT`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `309.87` | `513.62` (`+65.8%`) | `600.77` | `233.53` | `3.21x` | ~~SHORT 7 sh~~ *(FAIL <5x)* | **`FAIL 0.79x`** (Linear `3.21x` < 5x gate) | Bounce to 513.62 (+65.8%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`LRCX`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `182.15` | `304.3` (`+67.1%`) | `356.02` | `129.77` | `3.37x` | ~~SHORT 12 sh~~ *(FAIL <5x)* | **`FAIL 0.84x`** (Linear `3.37x` < 5x gate) | Bounce to 304.30 (+67.1%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |

## 6. Tier 3 — Early Crossroads Radar (Watch Closely Next 1–3 Bars)

| Ticker | Category | TF | Radar Type | Close | Key Level | Distance | Detail |
| :--- | :--- | :---: | :--- | :---: | :---: | :---: | :--- |
| **`FXI`** | EU_Global_Indices | `M` | `APPROACHING_C3_BB_BULL_LONG` | `31.78` | `30.98` (M_Lower_BB) | `+2.57%` | Within 2.6% of rising lower M Bollinger Band (watch for wick bounce) |
