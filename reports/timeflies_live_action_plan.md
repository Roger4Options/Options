# Simon Black TimeFlies — Weekly Live Action Plan (`2026-12-11`)

*Generated: `2026-12-25T13:58:02` | Account: `$3,000` | Max TimeFlies Allocation: `100%` (`$3,000`) | Profit Target: `+10%` | Hard Stop: `-18%` | Hard Exit: `2 DTE`*

> **This Week's Top Recommended Underlying:** **`^RUT`**

## 1. Volatility, VRP & Underlying Ranking Dashboard

| Score | Verdict | Symbol | Spot | ATM IV (Cap) | 20d RVol | VRP (IV-RV) | 5d Move | Cost Drag (% TP) | Lots / Alloc (% Acct) | 12y Validated 1-Lot (PF / WR / DD) |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **100** | `ENTER_PRIMARY` | **`^RUT`** | `2646.16` | `29.1%` (`<=30%`) | `24.4%` | `+4.6` | `-4.6%` | `17.9%` | `1x` / `$3,000` (`100%`) | PF `1.57` / WR `71%` / DD `59.5%` |
| **80** | `ENTER_PRIMARY` | **`SPY`** | `740.23` | `24.4%` (`<=25%`) | `21.2%` | `+3.2` | `+3.3%` | `23.0%` | `5x` / `$3,000` (`100%`) | PF `1.42` / WR `65%` / DD `28.9%` |
| **65** | `STAND_DOWN_NEG_VRP` | **`XSP`** | `706.62` | `23.2%` (`<=25%`) | `27.8%` | `-4.6` | `-3.2%` | `30.3%` | `5x` / `$3,000` (`100%`) | PF `1.29` / WR `63%` / DD `43.9%` |
| **60** | `STAND_DOWN_NEG_VRP` | **`^GSPC`** | `7066.17` | `23.2%` (`<=25%`) | `27.8%` | `-4.6` | `-3.2%` | `10.6%` | `1x` / `$6,000` (`200%`) | PF `1.84` / WR `76%` / DD `21.6%` |
| **55** | `SKIP_FEE_DRAG` | **`IWM`** | `268.07` | `22.0%` (`<=30%`) | `19.1%` | `+2.9` | `+1.2%` | `46.0%` | `10x` / `$3,000` (`100%`) | PF `0.94` / WR `60%` / DD `55.7%` |
| **45** | `STAND_DOWN_HIGH_IV` | **`QQQ`** | `680.84` | `33.6%` (`<=30%`) | `29.2%` | `+4.4` | `+2.2%` | `23.0%` | `5x` / `$3,000` (`100%`) | PF `1.2` / WR `60%` / DD `66.5%` |

- **`^RUT` (`ENTER_PRIMARY`):** EU cash-settled index (no assignment/PRIIPs); Efficient cost drag (2.1% of BPR / 18% of TP); Healthy IV 29.1% (<= 30%); Strong positive VRP (+4.6 pts); Elevated 5d move (-4.6% — widen upside/check curve).
- **`SPY` (`ENTER_PRIMARY`):** US ETF (American-style assignment risk); Efficient cost drag (2.0% of BPR / 23% of TP); Healthy IV 24.4% (<= 25%); Strong positive VRP (+3.2 pts).
- **`XSP` (`STAND_DOWN_NEG_VRP`):** EU cash-settled index (no assignment/PRIIPs); Efficient cost drag (3.1% of BPR / 30% of TP); Healthy IV 23.2% (<= 25%); HARD GUARD: Negative VRP (-4.6 pts < 0; realized vol > IV — DO NOT ENTER).
- **`^GSPC` (`STAND_DOWN_NEG_VRP`):** EU cash-settled index (no assignment/PRIIPs); Efficient cost drag (1.1% of BPR / 11% of TP); Healthy IV 23.2% (<= 25%); HARD GUARD: Negative VRP (-4.6 pts < 0; realized vol > IV — DO NOT ENTER); 1 lot ($6,000) exceeds 30% of $3,000 account.
- **`IWM` (`SKIP_FEE_DRAG`):** US ETF (American-style assignment risk); Efficient cost drag (5.4% of BPR / 46% of TP); Healthy IV 22.0% (<= 30%); Positive VRP (+2.9 pts); Negative historical PF (0.94).
- **`QQQ` (`STAND_DOWN_HIGH_IV`):** US ETF (American-style assignment risk); Efficient cost drag (1.8% of BPR / 23% of TP); IV 33.6% > Max-IV cap 30%; Strong positive VRP (+4.4 pts).

## 2. Ready-to-Trade 5-Leg IBKR / OptionStrat Tickets

### Ticket #1: **`^RUT`** — RUT (Russell 2000 Index) (`ENTER_PRIMARY`, Score `100`)

- **Expirations:** Front **`2026-12-18`** (`7 DTE`) | Back **`2026-12-24`** (`13 DTE`) | **Hard Gamma Exit:** **`2026-12-16`** (`2 DTE` Wednesday close)
- **Sizing & Guardrails:** **`1x` lot(s)** | Allocated Capital: `$3,000` (`100.0%` of account) | **Profit Target:** `+$300` (`+10%`) | **Hard Stop:** `-$540` (`-18%`)
- **Combo Execution Budget:** Enter via **2 combo limit orders near mid** (max slippage `<= $20`/side; never leg in with market orders!):
  - **Combo A (Put Diagonal):** `-1x 2026-12-18 2585P / +1x 2026-12-24 2575P` — Est Mid `~$10.18` **DEBIT** (`$+1,018`/lot)
  - **Combo B (Call BWB):** `+1x 2660C / -2x 2680C / +1x 2720C (2026-12-18)` — Est Mid `~$4.72` **CREDIT** (`$-472`/lot)
  - **Combined Net Entry:** `~$+545`/lot | **Initial Greeks/Lot:** `Delta -7.52`, `Gamma -0.099`, `Theta +$120.38/day`, `Vega +$34.27/1%IV`
- **Est 2-DTE Breakevens:** Downside **`2487.39`** (`-6.0%`) to Upside **`2692.47`** (`+1.8%`)
- **Downside Defense Trigger:** Spot < 2585 with >=4 DTE remaining -> add +1 Back / -1 Front 2575P calendar

**All 5 Legs (Total Quantity):**

| Qty | Expiry | Strike | Type | Role | Est Mid |
| :---: | :---: | :---: | :---: | :--- | :---: |
| `-1x` | `2026-12-18` | `2585` | `PUT` | `PutDiag_Short` | `$23.28` |
| `+1x` | `2026-12-24` | `2575` | `PUT` | `PutDiag_Long` | `$33.46` |
| `+1x` | `2026-12-18` | `2660` | `CALL` | `CallBWB_Lower` | `$40.56` |
| `-2x` | `2026-12-18` | `2680` | `CALL` | `CallBWB_Body` | `$31.88` |
| `+1x` | `2026-12-18` | `2720` | `CALL` | `CallBWB_Upper` | `$18.49` |

**Estimated 'Perfect Curve' P&L Tent at `2026-12-16` (`2 DTE`, per 1-Lot net of combo costs):**

| Spot Move | Spot @ 2 DTE | Assumed IV | Est Net PnL / Lot | Est ROC |
| :---: | :---: | :---: | :---: | :---: |
| `-4.0%` | `2540.31` | `32.0%` | `$+818` | `+27.3%` |
| `-3.0%` | `2566.78` | `31.2%` | `$+1,100` | `+36.7%` |
| `-2.0%` | `2593.24` | `30.5%` | `$+1,242` | `+41.4%` |
| `-1.0%` | `2619.7` | `29.8%` | `$+1,156` | `+38.5%` |
| `+0.0%` | `2646.16` | `29.1%` | `$+850` | `+28.3%` |
| `+1.0%` | `2672.62` | `28.8%` | `$+406` | `+13.5%` |
| `+2.0%` | `2699.08` | `28.5%` | `$-197` | `-6.6%` |
| `+3.0%` | `2725.54` | `28.2%` | `$-835` | `-27.8%` |
| `+4.0%` | `2752.01` | `27.9%` | `$-1,372` | `-45.7%` |

### Ticket #2: **`SPY`** — SPY (S&P 500 ETF) (`ENTER_PRIMARY`, Score `80`)

- **Expirations:** Front **`2026-12-31`** (`7 DTE`) | Back **`2027-01-08`** (`15 DTE`) | **Hard Gamma Exit:** **`2026-12-29`** (`2 DTE` Wednesday close)
- **Sizing & Guardrails:** **`5x` lot(s)** | Allocated Capital: `$3,000` (`100.0%` of account) | **Profit Target:** `+$300` (`+10%`) | **Hard Stop:** `-$540` (`-18%`)
- **Combo Execution Budget:** Enter via **2 combo limit orders near mid** (max slippage `<= $3`/side; never leg in with market orders!):
  - **Combo A (Put Diagonal):** `-1x 2026-12-31 724P / +1x 2027-01-08 721P` — Est Mid `~$2.93` **DEBIT** (`$+293`/lot)
  - **Combo B (Call BWB):** `+1x 744C / -2x 749C / +1x 759C (2026-12-31)` — Est Mid `~$1.08` **CREDIT** (`$-108`/lot)
  - **Combined Net Entry:** `~$+185`/lot | **Initial Greeks/Lot:** `Delta -8.51`, `Gamma -0.473`, `Theta +$31.59/day`, `Vega +$12.94/1%IV`
- **Est 2-DTE Breakevens:** Downside **`701.37`** (`-5.2%`) to Upside **`751.33`** (`+1.5%`)
- **Downside Defense Trigger:** Spot < 724 with >=4 DTE remaining -> add +1 Back / -1 Front 721P calendar

**All 5 Legs (Total Quantity):**

| Qty | Expiry | Strike | Type | Role | Est Mid |
| :---: | :---: | :---: | :---: | :--- | :---: |
| `-5x` | `2026-12-31` | `724` | `PUT` | `PutDiag_Short` | `$4.87` |
| `+5x` | `2027-01-08` | `721` | `PUT` | `PutDiag_Long` | `$7.8` |
| `+5x` | `2026-12-31` | `744` | `CALL` | `CallBWB_Lower` | `$9.32` |
| `-10x` | `2026-12-31` | `749` | `CALL` | `CallBWB_Body` | `$7.2` |
| `+5x` | `2026-12-31` | `759` | `CALL` | `CallBWB_Upper` | `$4.0` |

**Estimated 'Perfect Curve' P&L Tent at `2026-12-29` (`2 DTE`, per 1-Lot net of combo costs):**

| Spot Move | Spot @ 2 DTE | Assumed IV | Est Net PnL / Lot | Est ROC |
| :---: | :---: | :---: | :---: | :---: |
| `-4.0%` | `710.62` | `26.8%` | `$+153` | `+25.6%` |
| `-3.0%` | `718.02` | `26.2%` | `$+261` | `+43.4%` |
| `-2.0%` | `725.43` | `25.6%` | `$+319` | `+53.2%` |
| `-1.0%` | `732.83` | `25.0%` | `$+302` | `+50.4%` |
| `+0.0%` | `740.23` | `24.4%` | `$+211` | `+35.1%` |
| `+1.0%` | `747.63` | `24.1%` | `$+71` | `+11.9%` |
| `+2.0%` | `755.03` | `23.9%` | `$-116` | `-19.3%` |
| `+3.0%` | `762.44` | `23.6%` | `$-300` | `-50.0%` |
| `+4.0%` | `769.84` | `23.4%` | `$-447` | `-74.4%` |

## 3. Weekly TimeFlies Pre-Trade Checklist

- [ ] **1. Volatility Gate:** Confirm live ATM IV is `<= Max-IV cap` and `VRP >= 0` (avoid chasing ultra-crushed IV or panic spikes).
- [ ] **2. Visual Curve Check:** Paste the 5 legs into **OptionStrat** or **IBKR Risk Navigator** to confirm a smooth flat-topped tent centered near spot (adjust `CallBWB` strikes by 1 step if real skew tilts the tent).
- [ ] **3. Combo Limit Orders Only:** Submit Combo A (Put Diagonal) and Combo B (Call BWB) as **limit orders near midpoint** — walk in `$0.05` steps; never market-order legs individually.
- [ ] **4. Set Bracket / Alerts Immediately:** Profit target GTC combo order at `+10%`, stop-loss alert at `-18%`, and calendar alarm for **Wednesday close (`2 DTE`)** hard gamma exit.
- [ ] **5. Account Guardrail:** Keep total TimeFlies allocated capital `<= 30%` of account equity (pair alongside JDB EU vertical option spreads for right-tail crash protection).
