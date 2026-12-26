# Unified EU Options Barbell Action Plan — `2026-12-24`

*Generated: `2026-12-25T14:31:35` | Total Account: `$20,000` = **`$3,000` (`15%`) Simon Black TimeFlies Cash Sleeve** (`~$613` deployed Buying Power + `~$2,387` cash buffer) + **`$17,000` (`85%`) JDB Sleeve (`BOTH` mode)***

> **Account-Tier Execution Guidance:** SMALL ($10k-$35k: prioritize EU vertical spreads; use MES/M2K only when 1x stop <= 1R)

## 1. Capital Split & Unified Risk Budget

| Sleeve | Strategy Role | Cash Sleeve Reserved | Deployed Buying Power | Cash Buffer | Risk / Stop | Target / Payoff | Max Sleeve Risk |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Sleeve 1** | **Simon Black TimeFlies (`XSP`)** — Weekly Theta | **`$3,000`** (`15%`) | **`~$613`** (`3.1%` acct) | `$2,387` | `-$110` (`-18%` BP) | `+$61` (`+10%` BP/wk) | `$110` (`0.6%` acct) |
| **Sleeve 2** | **JDB (`@JDB_trading`)** — EU Options Spreads + CME Micro Futures (`MES`/`MNQ`/`M2K`) | **`$17,000`** (`85%`) | up to `$1,700` | `$15,300` | `1R = $510` (`2.55%` acct) | `>=5x` Linear / `3x–9x` Spreads | `$1,700` (`10%` sleeve) |
| **TOTAL** | **Combined EU Barbell (No Short Stock)** | **`$20,000`** (`100%`) | `~$2,313` max | `~$17,687` | — | Uncorrelated | **`$1,810`** (`9.1%` acct) |

### 1B. Live Open Positions & Remaining Capacity (`3` open | JDB Status: **`OVER_CAP`**)

- **TimeFlies Open:** `0` position(s) using **`$0` BP** (Remaining BP target: `$1,000`, Remaining cash sleeve: `$3,000`)
- **JDB Open:** `3` position(s) using **`$2,695` risk** (Remaining JDB open-risk capacity: **`$0`** | Saturated categories: `None`)

| ID | Sleeve | Symbol | Category | Instrument | Dir | Qty | Buying Power | Risk | Entry Date | Notes |
| :--- | :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `JDB-2026-12-09-MCD` | `JDB` | **`MCD`** | Consumer Discretionary | `option_spread` | `SHORT` | `1` | `$412` | `$424` | `2026-12-09` | 1 Bear Put spread 240P/260P ~185d |
| `JDB-2026-12-09-PLTR` | `JDB` | **`PLTR`** | Technology | `option_spread` | `SHORT` | `1` | `$1,000` | `$861` | `2026-12-09` | 1 Bear Put spread 160P/120P ~123d |
| `JDB-2026-12-10-QQQ` | `JDB` | **`QQQ`** | US Nasdaq 100 | `option_spread` | `SHORT` | `1` | `$908` | `$1,410` | `2026-12-10` | 1 Bear Put spread 600P/540P ~123d |

## 2. Combined Macro Trend & Volatility Posture

- **Sleeve 1 (TimeFlies Vol Posture):** STAND DOWN on `XSP` (STAND_DOWN_NEG_VRP, VRP `-6.2` < 0 — Hard Guard: DO NOT ENTER)
- **Sleeve 2 (JDB Trend Posture):** BULL TREND / LONG-ONLY BIAS (Index above weekly regime MA — skip mechanical shorts; focus on C3/C1 longs)
- **50-Ticker Breadth:** `42.0%` > Weekly `EMA20` | `82.0%` > Weekly `MA200` | Semiconductors < Weekly `EMA20`: `10/11`

## 3. Historical Barbell Context (`2015–2026`, Exact `$3,000` `XSP` + `$17,000` JDB)

| Component | Start Capital | 12y Net PnL | Win Rate | Profit Factor | Notes |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Sleeve 1: `XSP` TimeFlies (`1x` lot, IV-capped)** | `$3,000` | `$-2,506` | `37.6%` | `0.47` | `210` weekly cycles, AvgROC `-1.19%` |
| **Sleeve 2: JDB Linear (`MaxCat=2`, `QQQ<EMA20`)** | `$17,000` | `$+73,898` | `40.4%` | `1.61` | `161` trades, AvgR `+0.50R`, DD `44.1%` |
| **COMBINED BARBELL** | **`$20,000`** | **`$+71,426`** (`+357.1%`) | — | — | **CAGR `+13.50%`** · **Yearly Corr `+0.19`** · **Green Years `6/12`** · Yearly Max DD `29.3%` |

## 4. Sleeve 1 (`$3,000` Cash Sleeve → `~$1,000` Target Buying Power) — Simon Black TimeFlies

| Score | Verdict | Symbol | Fits `~$1,000` BP / `$3,000` Sleeve? | Spot | ATM IV (Cap) | VRP | Lots / Deployed BP | Cash Buffer |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **60** | `STAND_DOWN_NEG_VRP` | **`^RUT`** | NO (1-lot BP `$1,272`) | `2701.4` | `18.5%` (`<=30%`) | `-0.3` | `1x` (`~$1,272` BP) | `$1,728` |
| **55** | `STAND_DOWN_NEG_VRP` | **`XSP`** | YES | `743.09` | `14.8%` (`<=25%`) | `-6.2` | `1x` (`~$613` BP) | `$2,387` |
| **50** | `STAND_DOWN_NEG_VRP` | **`^GSPC`** | NO (1-lot BP `$2,093`) | `7430.93` | `14.8%` (`<=25%`) | `-6.2` | `1x` (`~$2,093` BP) | `$3,907` |
| **45** | `STAND_DOWN_NEG_VRP` | **`QQQ`** | YES | `680.84` | `20.1%` (`<=30%`) | `-9.1` | `1x` (`~$664` BP) | `$2,336` |
| **35** | `STAND_DOWN_NEG_VRP` | **`SPY`** | YES | `740.23` | `14.8%` (`<=25%`) | `-6.4` | `1x` (`~$622` BP) | `$2,378` |
| **25** | `SKIP_FEE_DRAG` | **`IWM`** | YES | `268.07` | `18.5%` (`<=30%`) | `-0.6` | `3x` (`~$779` BP) | `$2,221` |

### Active TimeFlies Ticket: **`XSP`** (`STAND_DOWN_NEG_VRP`, `1x` lot → `~$613` Buying Power backed by `$3,000` cash sleeve)

- **Expirations:** Front **`2026-12-31`** (`7 DTE`) | Back **`2027-01-08`** (`15 DTE`; use holiday-adjusted Thursday `Dec 24` if Friday is a holiday!) | **Hard Exit:** **`2026-12-29`** (`2 DTE`)
- **Buying Power & Targets:** Deployed BP **`~$613`** (`$2,387` cash buffer held for adjustments) | Profit Target **`+$61`** (`+10%` of BP / `+2.0%` of `$3,000` sleeve) | Hard Stop **`-$110`** (`-18%` of BP / `-0.55%` of total account)
- **Combo A (Put Diagonal):** `-1x 2026-12-31 726P / +1x 2027-01-08 723P` — Est Mid `~$1.28` **DEBIT**
- **Combo B (Call BWB):** `+1x 746C / -2x 751C / +1x 761C (2026-12-31)` — Est Mid `~$0.15` **CREDIT**
- **Net Entry & Greeks:** `~$+113`/lot | `Delta -11.6` · `Theta +$14.7/day` · `Vega +$6.0/1%IV` | **2-DTE Breakevens:** `717.08` (`-3.5%`) to `750.52` (`+1.0%`)
- **EU Execution Note (Validation 5):** `XSP` (Mini-SPX) is cash-settled European-style (no assignment, no PRIIPs block) and keeps BP strictly `<= $1,000` inside your `$3,000` cash sleeve (`$2,377` buffer); use tight mid-price combo limits (`<= $4`/side) or pass `--timeflies-bp 1700` to run `1x ^RUT` inside the same `$3,000` cash sleeve.

| Spot Move | Spot @ 2 DTE | Assumed IV | Est Net PnL / Lot | Est ROC |
| :---: | :---: | :---: | :---: | :---: |
| `-4.0%` | `713.37` | `16.3%` | `$-140` | `-22.8%` |
| `-3.0%` | `720.8` | `15.9%` | `$+46` | `+7.6%` |
| `-2.0%` | `728.23` | `15.6%` | `$+138` | `+22.5%` |
| `-1.0%` | `735.66` | `15.2%` | `$+98` | `+15.9%` |
| `+0.0%` | `743.09` | `14.8%` | `$+52` | `+8.5%` |
| `+1.0%` | `750.52` | `14.7%` | `$-18` | `-3.0%` |
| `+2.0%` | `757.95` | `14.5%` | `$-269` | `-43.9%` |
| `+3.0%` | `765.39` | `14.4%` | `$-515` | `-84.1%` |
| `+4.0%` | `772.82` | `14.2%` | `$-611` | `-99.7%` |

## 5. Sleeve 2 (`$17,000`, `1R = $510`, Mode: `BOTH`) — JDB Execution Plan

### 5A. Tier 1 — Actionable Now

| Score | Ticker | TF | Setup | Close (vs Entry) | Stop | Target | Live R/R | EU Options Spread / CME Micro Futures (`MES`/`MNQ`/`M2K`) | Est R/R & Sizing (`1R`) |
| :---: | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :--- | :--- |
| **100** | **`NVDA`** | `M` | `C3_BB_BULL_LONG` (LONG) | `152.31` (`+0.0%`) | `123.68` | `431.99` | **`9.77x`** | `Buy 157.5C / Sell 360C (~180d)` *(Opts only)* | **`11.05x`** (debit `~$16.81`, 1x min contract costs $1,681 (>1R=$510; narrow width or use 1x)) |
| **99** | **`FXI`** | `M` | `C3_BB_BULL_LONG` (LONG) | `31.19` (`+0.0%`) | `29.73` | `55.69` | **`16.84x`** | `Buy 32C / Sell 50C (~180d)` *(Opts only)* | **`9.74x`** (debit `~$1.68`, 3x contracts (max loss $503)) |
| **81** | **`MSFT`** | `W` | `C3_BB_BULL_LONG` (LONG) | `466.63` (`+3.2%`) | `416.58` | `717.75` | **`5.02x`** | `Buy 480C / Sell 655C (~180d)` *(Opts only)* | **`4.32x`** (debit `~$32.93`, 1x min contract costs $3,293 (>1R=$510; narrow width or use 1x)) |
| **75** | **`XLE`** | `W` | `C3_BB_BULL_LONG` (LONG) | `62.08` (`+4.1%`) | `56.05` | `91.23` | **`4.84x`** | `Buy 64C / Sell 84C (~180d)` *(Opts only)* | **`2.89x`** (debit `~$5.14`, 1x min contract costs $514 (>1R=$510; narrow width or use 1x)) |

### 5B. Tier 2 — Top Armed C2 50% Limit Shorts (Trigger on Bounce)

_No armed C2 setups pass >=5x R/R right now._

### 5C. Possible Setups Right Now (Developing / Near-Trigger)

| Status | Ticker | TF | Setup | Close | Trigger (Dist) | Linear R/R | EU Options Spread / CME Micro Futures (`MES`/`MNQ`/`M2K`) | Est R/R & Sizing | What to Wait For |
| :--- | :--- | :---: | :--- | :---: | :---: | :---: | :--- | :--- | :--- |
| `NEAR_LOWER_BB_LONG` | **`EWG`** | `M` | `C3_BB_BULL_LONG` (LONG) | `40.22` | `38.35` (`+4.9%`) | `6.96x` | `Buy 41C / Sell 51C (~180d)` *(Opts only)* | **`4.49x`** (debit `~$1.82`, 2x contracts (max loss $364)) | Wick touch of 38.35 closing above band -> Bull Call Spread |
| `APPROACHING_C1_LONG` | **`TLT`** | `W` | `C1_MA_BREAK_LONG` (LONG) | `79.67` | `81.34` (`-2.1%`) | `0.78x` | `Buy 82C / Sell 94C (~180d)` *(Opts only)* | **`3.14x`** (debit `~$2.9`, 1x contracts (max loss $290)) | W close above 81.34 -> Bull Call Spread |
| `APPROACHING_C1_LONG` | **`NFLX`** | `W` | `C1_MA_BREAK_LONG` (LONG) | `65.59` | `67.08` (`-2.2%`) | `1.33x` | `Buy 68C / Sell 73C (~180d)` *(Opts only)* | **`0.87x`** (debit `~$2.67`, 1x contracts (max loss $267)) | W close above 67.08 -> Bull Call Spread |
| `APPROACHING_C1_LONG` | **`ORCL`** | `W` | `C1_MA_BREAK_LONG` (LONG) | `120.04` | `126.12` (`-4.8%`) | `2.11x` | `Buy 122.5C / Sell 142.5C (~180d)` *(Opts only)* | **`1.09x`** (debit `~$9.57`, 1x min contract costs $957 (>1R=$510; narrow width or use 1x)) | W close above 126.12 -> Bull Call Spread |

## 6. Unified Weekly Execution Cadence (EU Trader)

1. **Thursday Late Session (`20:00–21:45 CET`) — Sleeve 1 (TimeFlies):** Check `RVX <= 30%`, verify the 5-leg curve in OptionStrat/IBKR, and enter Combo A + Combo B as mid-price limit orders (`~$613` BP inside `$3,000` cash sleeve). Set `+10%` TP, `-18%` SL alert, and Wednesday `2 DTE` exit alarm.
2. **Friday Close / Monday Open — Sleeve 2 (JDB `BOTH` mode):** Refresh via `python run.py barbell --refresh-cache`, execute any clean Tier 1 setups fitting `1R = $510` (use CME Micro Futures `MES`/`MNQ`/`M2K`/`MGC` only when `1x` micro stop `<= 1R` and margin `<= 30%` sleeve; otherwise use EU Vertical Option Spreads), and place resting alerts/limits at Tier 2 `50% Limit` levels.
3. **Before Every JDB Order:** For options, verify live broker Bid/Ask with `python run.py options-check --mode spread --fill ask` (never pay >5% half-spread). For CME Micro/E-Mini futures (`MES`/`ES`, `MNQ`/`NQ`, `M2K`/`RTY`, `MGC`), always attach a hard GTC stop-loss order at the `69.44%` invalidation level.
4. **Portfolio Risk Guardrails:** Never exceed `Max 2/Category` on JDB, keep JDB open risk `<= $1,700` (`10%` of JDB sleeve), and keep TimeFlies cash sleeve strictly capped at `$3,000`.
