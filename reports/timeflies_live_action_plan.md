# Simon Black TimeFlies — Weekly Live Action Plan (`2026-12-11`)

*Generated: `2026-12-12T17:34:54` | Account: `$20,000` | Max TimeFlies Allocation: `30%` (`$6,000`) | Profit Target: `+10%` | Hard Stop: `-18%` | Hard Exit: `2 DTE`*

> **This Week's Top Recommended Underlying:** **`^RUT`**

## 1. Volatility, VRP & Underlying Ranking Dashboard

| Score | Verdict | Symbol | Spot | ATM IV (Cap) | 20d RVol | VRP (IV-RV) | 5d Move | Cost Drag (% TP) | Lots / Alloc (% Acct) | 12y Validated 1-Lot (PF / WR / DD) |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **100** | `ENTER_PRIMARY` | **`^RUT`** | `2646.16` | `29.1%` (`<=30%`) | `24.4%` | `+4.6` | `-4.6%` | `17.9%` | `2x` / `$6,000` (`30%`) | PF `1.57` / WR `71%` / DD `23.2%` |
| **90** | `ENTER_PRIMARY` | **`^GSPC`** | `7066.17` | `23.2%` (`<=25%`) | `27.8%` | `-4.6` | `-3.2%` | `10.6%` | `1x` / `$6,000` (`30%`) | PF `1.84` / WR `76%` / DD `9.3%` |
| **49** | `CAUTION_WATCH` | **`SPY`** | `705.29` | `23.2%` (`<=25%`) | `27.6%` | `-4.4` | `-3.1%` | `23.0%` | `10x` / `$6,000` (`30%`) | PF `1.41` / WR `64%` / DD `4.7%` |
| **35** | `CAUTION_WATCH` | **`XSP`** | `706.62` | `23.2%` (`<=25%`) | `27.8%` | `-4.6` | `-3.2%` | `30.3%` | `10x` / `$6,000` (`30%`) | PF `1.29` / WR `63%` / DD `6.7%` |
| **14** | `STAND_DOWN_HIGH_IV` | **`QQQ`** | `640.57` | `31.0%` (`<=30%`) | `41.8%` | `-10.8` | `-2.1%` | `23.0%` | `10x` / `$6,000` (`30%`) | PF `1.19` / WR `60%` / DD `11.2%` |
| **5** | `SKIP_FEE_DRAG` | **`IWM`** | `263.25` | `29.1%` (`<=30%`) | `24.9%` | `+4.1` | `-4.5%` | `46.0%` | `20x` / `$6,000` (`30%`) | PF `0.93` / WR `61%` / DD `9.0%` |

- **`^RUT` (`ENTER_PRIMARY`):** EU cash-settled index (no assignment/PRIIPs); Low cost drag (17.9% of target); Healthy IV 29.1% (<= 30%); Strong positive VRP (+4.6 pts); Elevated 5d move (-4.6% — widen upside/check curve).
- **`^GSPC` (`ENTER_PRIMARY`):** EU cash-settled index (no assignment/PRIIPs); Low cost drag (10.6% of target); Healthy IV 23.2% (<= 25%); Negative VRP (-4.6 pts; realized vol > IV).
- **`SPY` (`CAUTION_WATCH`):** US ETF (American-style assignment risk); Moderate cost drag (23.0% of target); Healthy IV 23.2% (<= 25%); Negative VRP (-4.4 pts; realized vol > IV).
- **`XSP` (`CAUTION_WATCH`):** EU cash-settled index (no assignment/PRIIPs); HIGH FEE DRAG (30.3% of target — avoid); Healthy IV 23.2% (<= 25%); Negative VRP (-4.6 pts; realized vol > IV).
- **`QQQ` (`STAND_DOWN_HIGH_IV`):** US ETF (American-style assignment risk); Moderate cost drag (23.0% of target); IV 31.0% > Max-IV cap 30%; Negative VRP (-10.8 pts; realized vol > IV).
- **`IWM` (`SKIP_FEE_DRAG`):** US ETF (American-style assignment risk); HIGH FEE DRAG (46.0% of target — avoid); Healthy IV 29.1% (<= 30%); Strong positive VRP (+4.1 pts); Elevated 5d move (-4.6% — widen upside/check curve); Negative historical PF (0.93).

## 2. Ready-to-Trade 5-Leg IBKR / OptionStrat Tickets

### Ticket #1: **`^RUT`** — RUT (Russell 2000 Index) (`ENTER_PRIMARY`, Score `100`)

- **Expirations:** Front **`2026-12-18`** (`7 DTE`) | Back **`2026-12-25`** (`14 DTE`) | **Hard Gamma Exit:** **`2026-12-16`** (`2 DTE` Wednesday close)
- **Sizing & Guardrails:** **`2x` lot(s)** | Allocated Capital: `$6,000` (`30.0%` of account) | **Profit Target:** `+$600` (`+10%`) | **Hard Stop:** `-$1,080` (`-18%`)
- **Combo Execution Budget:** Enter via **2 combo limit orders near mid** (max slippage `<= $20`/side; never leg in with market orders!):
  - **Combo A (Put Diagonal):** `-1x 2026-12-18 2585P / +1x 2026-12-25 2575P` — Est Mid `~$11.99` **DEBIT** (`$+1,199`/lot)
  - **Combo B (Call BWB):** `+1x 2660C / -2x 2680C / +1x 2720C (2026-12-18)` — Est Mid `~$4.72` **CREDIT** (`$-472`/lot)
  - **Combined Net Entry:** `~$+727`/lot | **Initial Greeks/Lot:** `Delta -7.96`, `Gamma -0.105`, `Theta +$128.23/day`, `Vega +$42.01/1%IV`
- **Est 2-DTE Breakevens:** Downside **`2480.77`** (`-6.3%`) to Upside **`2692.47`** (`+1.8%`)
- **Downside Defense Trigger:** Spot < 2585 with >=4 DTE remaining -> add +1 Back / -1 Front 2575P calendar

**All 5 Legs (Total Quantity):**

| Qty | Expiry | Strike | Type | Role | Est Mid |
| :---: | :---: | :---: | :---: | :--- | :---: |
| `-2x` | `2026-12-18` | `2585` | `PUT` | `PutDiag_Short` | `$23.28` |
| `+2x` | `2026-12-25` | `2575` | `PUT` | `PutDiag_Long` | `$35.28` |
| `+2x` | `2026-12-18` | `2660` | `CALL` | `CallBWB_Lower` | `$40.56` |
| `-4x` | `2026-12-18` | `2680` | `CALL` | `CallBWB_Body` | `$31.88` |
| `+2x` | `2026-12-18` | `2720` | `CALL` | `CallBWB_Upper` | `$18.49` |

**Estimated 'Perfect Curve' P&L Tent at `2026-12-16` (`2 DTE`, per 1-Lot net of combo costs):**

| Spot Move | Spot @ 2 DTE | Assumed IV | Est Net PnL / Lot | Est ROC |
| :---: | :---: | :---: | :---: | :---: |
| `-4.0%` | `2540.31` | `32.0%` | `$+885` | `+29.5%` |
| `-3.0%` | `2566.78` | `31.2%` | `$+1,175` | `+39.2%` |
| `-2.0%` | `2593.24` | `30.5%` | `$+1,317` | `+43.9%` |
| `-1.0%` | `2619.7` | `29.8%` | `$+1,222` | `+40.7%` |
| `+0.0%` | `2646.16` | `29.1%` | `$+896` | `+29.9%` |
| `+1.0%` | `2672.62` | `28.8%` | `$+431` | `+14.4%` |
| `+2.0%` | `2699.08` | `28.5%` | `$-197` | `-6.6%` |
| `+3.0%` | `2725.54` | `28.2%` | `$-862` | `-28.7%` |
| `+4.0%` | `2752.01` | `27.9%` | `$-1,425` | `-47.5%` |

### Ticket #2: **`^GSPC`** — SPX (S&P 500 Index) (`ENTER_PRIMARY`, Score `90`)

- **Expirations:** Front **`2026-12-18`** (`7 DTE`) | Back **`2026-12-25`** (`14 DTE`) | **Hard Gamma Exit:** **`2026-12-16`** (`2 DTE` Wednesday close)
- **Sizing & Guardrails:** **`1x` lot(s)** | Allocated Capital: `$6,000` (`30.0%` of account) | **Profit Target:** `+$600` (`+10%`) | **Hard Stop:** `-$1,080` (`-18%`)
- **Combo Execution Budget:** Enter via **2 combo limit orders near mid** (max slippage `<= $25`/side; never leg in with market orders!):
  - **Combo A (Put Diagonal):** `-1x 2026-12-18 6905P / +1x 2026-12-25 6875P` — Est Mid `~$22.0` **DEBIT** (`$+2,200`/lot)
  - **Combo B (Call BWB):** `+1x 7100C / -2x 7150C / +1x 7250C (2026-12-18)` — Est Mid `~$9.75` **CREDIT** (`$-975`/lot)
  - **Combined Net Entry:** `~$+1,225`/lot | **Initial Greeks/Lot:** `Delta -8.57`, `Gamma -0.051`, `Theta +$279.30/day`, `Vega +$94.15/1%IV`
- **Est 2-DTE Breakevens:** Downside **`6712.86`** (`-5.0%`) to Upside **`7172.16`** (`+1.5%`)
- **Downside Defense Trigger:** Spot < 6905 with >=4 DTE remaining -> add +1 Back / -1 Front 6875P calendar

**All 5 Legs (Total Quantity):**

| Qty | Expiry | Strike | Type | Role | Est Mid |
| :---: | :---: | :---: | :---: | :--- | :---: |
| `-1x` | `2026-12-18` | `6905` | `PUT` | `PutDiag_Short` | `$40.83` |
| `+1x` | `2026-12-25` | `6875` | `PUT` | `PutDiag_Long` | `$62.83` |
| `+1x` | `2026-12-18` | `7100` | `CALL` | `CallBWB_Lower` | `$85.22` |
| `-2x` | `2026-12-18` | `7150` | `CALL` | `CallBWB_Body` | `$64.16` |
| `+1x` | `2026-12-18` | `7250` | `CALL` | `CallBWB_Upper` | `$33.35` |

**Estimated 'Perfect Curve' P&L Tent at `2026-12-16` (`2 DTE`, per 1-Lot net of combo costs):**

| Spot Move | Spot @ 2 DTE | Assumed IV | Est Net PnL / Lot | Est ROC |
| :---: | :---: | :---: | :---: | :---: |
| `-4.0%` | `6783.52` | `25.6%` | `$+1,267` | `+21.1%` |
| `-3.0%` | `6854.18` | `25.0%` | `$+2,288` | `+38.1%` |
| `-2.0%` | `6924.85` | `24.4%` | `$+2,860` | `+47.7%` |
| `-1.0%` | `6995.51` | `23.8%` | `$+2,721` | `+45.3%` |
| `+0.0%` | `7066.17` | `23.2%` | `$+1,901` | `+31.7%` |
| `+1.0%` | `7136.83` | `23.0%` | `$+610` | `+10.2%` |
| `+2.0%` | `7207.49` | `22.8%` | `$-1,159` | `-19.3%` |
| `+3.0%` | `7278.16` | `22.6%` | `$-2,922` | `-48.7%` |
| `+4.0%` | `7348.82` | `22.3%` | `$-4,291` | `-71.5%` |

## 3. Weekly TimeFlies Pre-Trade Checklist

- [ ] **1. Volatility Gate:** Confirm live ATM IV is `<= Max-IV cap` and `VRP >= 0` (avoid chasing ultra-crushed IV or panic spikes).
- [ ] **2. Visual Curve Check:** Paste the 5 legs into **OptionStrat** or **IBKR Risk Navigator** to confirm a smooth flat-topped tent centered near spot (adjust `CallBWB` strikes by 1 step if real skew tilts the tent).
- [ ] **3. Combo Limit Orders Only:** Submit Combo A (Put Diagonal) and Combo B (Call BWB) as **limit orders near midpoint** — walk in `$0.05` steps; never market-order legs individually.
- [ ] **4. Set Bracket / Alerts Immediately:** Profit target GTC combo order at `+10%`, stop-loss alert at `-18%`, and calendar alarm for **Wednesday close (`2 DTE`)** hard gamma exit.
- [ ] **5. Account Guardrail:** Keep total TimeFlies allocated capital `<= 30%` of account equity (pair alongside JDB EU vertical option spreads for right-tail crash protection).
