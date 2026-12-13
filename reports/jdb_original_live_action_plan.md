# JDB (`@JDB_trading`) Live Strategy Action Plan — `2026-12-11`

*Generated: `2026-12-13T15:53:35` | Account: `$100,000` | Risk/Trade: `1.0%` (`$1,000`) | Instrument Mode: **`JDB_ORIGINAL`** | Sector Cap: `Max 2/Category` | Short Gate: `QQQ < Weekly EMA20`*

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
| **99** | **`FXI`** | EU_Global_Indices | `M` | `C3_BB_BULL_LONG` (LONG) | `2026-11-30` | `31.46` (`-1.0%`) | `30.3` | `56.75` | **`21.76x`** | **BUY 573 sh** + `40C/48C/57C (~365d)` | Staged **`13.53x`** (Tail `16.14x`) · Cake risk `$666` (handoff `40`) · Cherry: 5x sets (5x each strike, cost $302) | no prior trades |
| **89** | **`FXI`** | EU_Global_Indices | `W` | `C3_BB_BULL_LONG` (LONG) | `2026-11-27` | `31.46` (`-1.7%`) | `30.3` | `45.77` | **`12.31x`** | **BUY 573 sh** + `36C/41C/46C (~365d)` | Staged **`3.36x`** (Tail `3.66x`) · Cake risk `$666` (handoff `36`) · Cherry: 1x sets (1x each strike, cost $312) | no prior trades |
| **83** | **`NVDA`** | Semiconductors_AI | `M` | `C3_BB_BULL_LONG` (LONG) | `2026-11-30` | `127.53` (`-16.3%`) | `123.68` | `431.99` | **`79.08x`** | **BUY 173 sh** + `230C/330C/430C (~365d)` | Staged **`34.52x`** (Tail `39.73x`) · Cake risk `$666` (handoff `230`) · Cherry: 1x min set costs $390 (>1/3R=$333; use K1/K2 only or larger account) | no prior trades |
| **69** | **`SPY`** | US_Indices | `W` | `C2_FIB50_SHORT` (SHORT) | `2026-12-04` | `705.29` (`-3.9%`) | `752.63` | `570.24` | **`2.85x`** | **SHORT 14 sh** + `660P/615P/570P (~365d)` | Staged **`0.78x`** (Tail `0.92x`) · Cake risk `$663` (handoff `660`) · Cherry: 1x min set costs $6,346 (>1/3R=$333; use K1/K2 only or larger account) | no prior trades |

- **`FXI` execution note:** Linear Stocks/ETF (or 2/3 Cake + 1/3 6-12M Call Ladder if liquid) | Tags: `['C3_lower_BB_bull_pullback']`
- **`FXI` execution note:** Linear Stocks/ETF (or 2/3 Cake + 1/3 6-12M Call Ladder if liquid) | Tags: `['C3_lower_BB_bull_pullback']`
- **`NVDA` execution note:** Linear Stocks/ETF (or 2/3 Cake + 1/3 6-12M Call Ladder if liquid) | Tags: `['C3_lower_BB_bull_pullback']`
- **`SPY` execution note:** 2/3 Linear Short + 1/3 Put Spread/Ladder (verify <5% half-spread & >=5x R/R via jdb_options_check.py) | Tags: `['post_EMA50_break', 'low_IV_retracement']`

## 4. Tier 2 — Top Armed C2 Limit Setups (Waiting for 50% Retracement Bounce)

| Score | Ticker | Category | Trigger | Close | 50% Limit Entry (Bounce) | SL @ 69.44% | Target MA200 | Exp R/R | Original JDB Cake (2/3 Shares) + Cherry (1/3 K1/K2/K3 Ladder) | Est R/R & Sizing (`1R`) |
| :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- |
| **84** | **`IWM`** | US_Indices | `post_EMA50_break` | `263.25` | **`280.35`** (`+6.5%`) | `289.7` | `219.97` | **`6.46x`** | **SHORT 71 sh** + `260P/240P/220P (~365d)` | Staged **`1.66x`** (Tail `1.83x`) · Cake risk `$663` (handoff `260`) · Cherry: 1x min set costs $2,440 (>1/3R=$333; use K1/K2 only or larger account) |
| **83** | **`QQQ`** | US_Indices | `post_EMA50_break` | `640.57` | **`684.54`** (`+6.9%`) | `714.99` | `508.62` | **`5.78x`** | **SHORT 21 sh** + `625P/565P/510P (~365d)` | Staged **`1.39x`** (Tail `1.53x`) · Cake risk `$639` (handoff `625`) · Cherry: 1x min set costs $8,771 (>1/3R=$333; use K1/K2 only or larger account) |
| **83** | **`EWN`** | EU_Global_Indices | `post_EMA50_break` | `59.8` | **`65.06`** (`+8.8%`) | `67.7` | `49.33` | **`5.97x`** | **SHORT 252 sh** + `60P/55P/49P (~365d)` | Staged **`1.57x`** (Tail `1.75x`) · Cake risk `$665` (handoff `60`) · Cherry: 1x min set costs $584 (>1/3R=$333; use K1/K2 only or larger account) |
| **78** | **`AMD`** | Semiconductors_AI | `pointed_roof_blowoff` | `420.28` | **`514.46`** (`+22.4%`) | `570.47` | `206.38` | **`5.5x`** | **SHORT 11 sh** + `410P/310P/205P (~365d)` | Staged **`1.38x`** (Tail `1.54x`) · Cake risk `$616` (handoff `410`) · Cherry: 1x min set costs $13,805 (>1/3R=$333; use K1/K2 only or larger account) |
| **73** | **`TSM`** | Semiconductors_AI | `post_EMA50_break` | `330.97` | **`401.72`** (`+21.4%`) | `434.47` | `216.51` | **`5.66x`** | **SHORT 20 sh** + `340P/280P/215P (~365d)` | Staged **`1.41x`** (Tail `1.55x`) · Cake risk `$655` (handoff `340`) · Cherry: 1x min set costs $8,538 (>1/3R=$333; use K1/K2 only or larger account) |

## 5. Possible Setups Right Now (Developing / Near-R/R / EU Option Spreads & CME Micro Futures)

*Not strict Tier 1/2 entries yet — emerging setups formatted in **Original `@JDB_trading` Cake+Cherry** mode: `2/3` Linear Underlying Shares (hard stop, hand-off at `K1`) + `1/3` 3-Strike OTM Option Ladder (`K1`/`K2`/`K3`, ~12M maturity, uncapped `K3` runner).*

| Status | Ticker | Category | TF | Setup | Close | Trigger (Dist) | Stop | Target | Linear R/R | Original JDB Cake (2/3 Shares) + Cherry (1/3 K1/K2/K3 Ladder) | Est R/R & Sizing | What to Wait For |
| :--- | :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- | :--- |
| `NEAR_LOWER_BB_LONG` | **`EWG`** | EU_Global_Indices | `M` | `C3_BB_BULL_LONG` (LONG) | `39.41` | `38.66` (`+1.9%`) | `38.47` | `52.55` | `13.92x` | **BUY 709 sh** + `44C/48C/53C (~365d)` | Staged **`4.63x`** (Tail `4.94x`) · Cake risk `$666` (handoff `44`) · Cherry: 1x sets (1x each strike, cost $189) | Wick touch of 38.66 closing above band -> Buy 2/3 Cake + 1/3 Call Ladder |
| `NEAR_LOWER_BB_LONG` | **`XLE`** | Sectors_Macro | `W` | `C3_BB_BULL_LONG` (LONG) | `58.82` | `56.74` (`+3.7%`) | `56.46` | `91.08` | `13.65x` | **BUY 282 sh** + `70C/80C/91C (~365d)` | Staged **`3.57x`** (Tail `3.8x`) · Cake risk `$666` (handoff `70`) · Cherry: 1x min set costs $934 (>1/3R=$333; use K1/K2 only or larger account) | Wick touch of 56.74 closing above band -> Buy 2/3 Cake + 1/3 Call Ladder |
| `NEAR_LOWER_BB_LONG` | **`HYG`** | Bonds_Commodities_FX | `M` | `C3_BB_BULL_LONG` (LONG) | `76.12` | `73.25` (`+3.9%`) | `72.88` | `90.11` | `4.32x` | **BUY 205 sh** + `81C/85C/90C (~365d)` | Staged **`1.06x`** (Tail `1.18x`) · Cake risk `$664` (handoff `81`) · Cherry: 1x min set costs $766 (>1/3R=$333; use K1/K2 only or larger account) | Wick touch of 73.25 closing above band -> Buy 2/3 Cake + 1/3 Call Ladder |
| `NEAR_FLAT_UPPER_BB_SHORT` | **`UUP`** | Bonds_Commodities_FX | `W` | `C3_C4_TOP_SHORT` (SHORT) | `30.17` | `30.2` (`+0.1%`) | `30.42` | `26.71` | `13.77x` | **SHORT 1,657 sh [50% cap]** + `29P/28P/27P (~365d)` | Staged **`2.98x`** (Tail `3.09x`) · Cake risk `$414` (handoff `29`) · Cherry: 1x sets (1x each strike, cost $227) | Rejection wick at 30.20 closing below band -> Short 2/3 Cake + 1/3 Put Ladder |
| `APPROACHING_C1_LONG` | **`TLT`** | Bonds_Commodities_FX | `W` | `C1_MA_BREAK_LONG` (LONG) | `81.78` | `81.79` (`-0.0%`) | `79.89` | `83.41` | `0.85x` | **BUY 352 sh** + `82C/83C/87C (~365d)` | Staged **`-0.16x`** (Tail `-0.15x`) · Cake risk `$665` (handoff `82`) · Cherry: 1x min set costs $1,687 (>1/3R=$333; use K1/K2 only or larger account) | W close above 81.79 -> Buy 2/3 Cake + 1/3 Call Ladder |
| `APPROACHING_C1_LONG` | **`TLT`** | Bonds_Commodities_FX | `M` | `C1_MA_BREAK_LONG` (LONG) | `81.78` | `86.56` (`-5.5%`) | `79.22` | `90.6` | `0.55x` | **BUY 260 sh** + `85C/88C/91C (~365d)` | Staged **`0.68x`** (Tail `0.73x`) · Cake risk `$666` (handoff `85`) · Cherry: 1x min set costs $1,155 (>1/3R=$333; use K1/K2 only or larger account) | M close above 86.56 -> Buy 2/3 Cake + 1/3 Call Ladder |
| `NEAR_RR_ARMED_C2` | **`EEM`** | EU_Global_Indices | `W` | `C2_FIB50_SHORT` (SHORT) | `57.3` | `62.61` (`+9.3%`) | `66.09` | `46.76` | `4.55x` | **SHORT 191 sh** + `57P/52P/47P (~365d)` | Staged **`1.14x`** (Tail `1.27x`) · Cake risk `$665` (handoff `57`) · Cherry: 1x min set costs $828 (>1/3R=$333; use K1/K2 only or larger account) | Bounce to 62.61 (+9.3%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`AVGO`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `350.8` | `385.66` (`+9.9%`) | `427.52` | `216.99` | `4.03x` | **SHORT 15 sh** + `330P/275P/215P (~365d)` | Staged **`0.95x`** (Tail `1.08x`) · Cake risk `$628` (handoff `330`) · Cherry: 1x min set costs $9,268 (>1/3R=$333; use K1/K2 only or larger account) | Bounce to 385.66 (+9.9%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`MU`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `756.75` | `901.37` (`+19.1%`) | `1038.71` | `257.81` | `4.69x` | **SHORT 4 sh** + `685P/470P/260P (~365d)` | Staged **`1.24x`** (Tail `1.43x`) · Cake risk `$549` (handoff `685`) · Cherry: 1x min set costs $25,166 (>1/3R=$333; use K1/K2 only or larger account) | Bounce to 901.37 (+19.1%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`GLD`** | Bonds_Commodities_FX | `W` | `C2_FIB50_SHORT` (SHORT) | `340.79` | `411.83` (`+20.8%`) | `449.88` | `282.58` | `3.4x` | **SHORT 17 sh** + `370P/325P/285P (~365d)` | Staged **`1.05x`** (Tail `1.25x`) · Cake risk `$647` (handoff `370`) · Cherry: 1x min set costs $4,373 (>1/3R=$333; use K1/K2 only or larger account) | Bounce to 411.83 (+20.8%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`ASML`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `1313.11` | `1614.92` (`+23.0%`) | `1762.6` | `965.64` | `4.4x` | **SHORT 4 sh** + `1400P/1180P/965P (~365d)` | Staged **`1.08x`** (Tail `1.23x`) · Cake risk `$591` (handoff `1400`) · Cherry: 1x min set costs $30,956 (>1/3R=$333; use K1/K2 only or larger account) | Bounce to 1614.92 (+23.0%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`GOOGL`** | MegaCap_Growth | `W` | `C2_FIB50_SHORT` (SHORT) | `268.85` | `334.93` (`+24.6%`) | `363.26` | `207.1` | `4.51x` | **SHORT 23 sh** + `290P/250P/205P (~365d)` | Staged **`1.26x`** (Tail `1.42x`) · Cake risk `$652` (handoff `290`) · Cherry: 1x min set costs $5,253 (>1/3R=$333; use K1/K2 only or larger account) | Bounce to 334.93 (+24.6%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`SOXX`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `133.75` | `168.34` (`+25.9%`) | `187.85` | `89.84` | `4.03x` | **SHORT 34 sh** + `142.5P/115P/90P (~365d)` | Staged **`0.99x`** (Tail `1.12x`) · Cake risk `$663` (handoff `142.5`) · Cherry: 1x min set costs $3,982 (>1/3R=$333; use K1/K2 only or larger account) | Bounce to 168.34 (+25.9%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`KLAC`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `142.1` | `214.47` (`+50.9%`) | `250.28` | `94.98` | `3.34x` | **SHORT 18 sh** + `175P/135P/95P (~365d)` | Staged **`0.81x`** (Tail `0.93x`) · Cake risk `$645` (handoff `175`) · Cherry: 1x min set costs $6,494 (>1/3R=$333; use K1/K2 only or larger account) | Bounce to 214.47 (+50.9%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`AMAT`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `309.87` | `513.62` (`+65.8%`) | `600.77` | `233.53` | `3.21x` | **SHORT 7 sh** + `420P/325P/235P (~365d)` | Staged **`0.79x`** (Tail `0.92x`) · Cake risk `$610` (handoff `420`) · Cherry: 1x min set costs $14,696 (>1/3R=$333; use K1/K2 only or larger account) | Bounce to 513.62 (+65.8%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |
| `NEAR_RR_ARMED_C2` | **`LRCX`** | Semiconductors_AI | `W` | `C2_FIB50_SHORT` (SHORT) | `182.15` | `304.3` (`+67.1%`) | `356.02` | `129.77` | `3.37x` | **SHORT 12 sh** + `245P/187.5P/130P (~365d)` | Staged **`0.84x`** (Tail `0.97x`) · Cake risk `$621` (handoff `245`) · Cherry: 1x min set costs $9,135 (>1/3R=$333; use K1/K2 only or larger account) | Bounce to 304.30 (+67.1%) -> Short 2/3 Cake + 1/3 Put Ladder (K1/K2/K3) |

## 6. Tier 3 — Early Crossroads Radar (Watch Closely Next 1–3 Bars)

| Ticker | Category | TF | Radar Type | Close | Key Level | Distance | Detail |
| :--- | :--- | :---: | :--- | :---: | :---: | :---: | :--- |
| **`EWG`** | EU_Global_Indices | `M` | `APPROACHING_C3_BB_BULL_LONG` | `39.41` | `38.66` (M_Lower_BB) | `+1.94%` | Within 1.9% of rising lower M Bollinger Band (watch for wick bounce) |
