# Simon Black TimeFlies — Weekly Live Action Plan (`2026-12-11`)

*Generated: `2026-12-12T19:14:13` | Account: `$3,000` | Max TimeFlies Allocation: `100%` (`$3,000`) | Profit Target: `+10%` | Hard Stop: `-18%` | Hard Exit: `2 DTE`*

> **This Week's Top Recommended Underlying:** **`^RUT`**

## 1. Volatility, VRP & Underlying Ranking Dashboard

| Score | Verdict | Symbol | Spot | ATM IV (Cap) | 20d RVol | VRP (IV-RV) | 5d Move | Cost Drag (% TP) | Lots / Alloc (% Acct) | 12y Validated 1-Lot (PF / WR / DD) |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **100** | `ENTER_PRIMARY` | **`^RUT`** | `2646.16` | `29.1%` (`<=30%`) | `24.4%` | `+4.6` | `-4.6%` | `17.9%` | `1x` / `$3,000` (`100%`) | PF `1.57` / WR `71%` / DD `58.5%` |
| **80** | `ENTER_PRIMARY` | **`XSP`** | `706.62` | `23.2%` (`<=25%`) | `27.8%` | `-4.6` | `-3.2%` | `30.3%` | `5x` / `$3,000` (`100%`) | PF `1.29` / WR `63%` / DD `43.2%` |
| **75** | `TOO_LARGE_FOR_ACCOUNT` | **`^GSPC`** | `7066.17` | `23.2%` (`<=25%`) | `27.8%` | `-4.6` | `-3.2%` | `10.6%` | `1x` / `$6,000` (`200%`) | PF `1.84` / WR `76%` / DD `18.2%` |
| **60** | `ENTER_ALTERNATIVE` | **`SPY`** | `705.29` | `23.2%` (`<=25%`) | `27.6%` | `-4.4` | `-3.1%` | `23.0%` | `5x` / `$3,000` (`100%`) | PF `1.41` / WR `64%` / DD `30.2%` |
| **50** | `SKIP_FEE_DRAG` | **`IWM`** | `263.25` | `29.1%` (`<=30%`) | `24.9%` | `+4.1` | `-4.5%` | `46.0%` | `10x` / `$3,000` (`100%`) | PF `0.93` / WR `61%` / DD `54.8%` |
| **25** | `STAND_DOWN_HIGH_IV` | **`QQQ`** | `640.57` | `31.0%` (`<=30%`) | `41.8%` | `-10.8` | `-2.1%` | `23.0%` | `5x` / `$3,000` (`100%`) | PF `1.19` / WR `60%` / DD `74.2%` |

- **`^RUT` (`ENTER_PRIMARY`):** EU cash-settled index (no assignment/PRIIPs); Efficient cost drag (2.0% of BPR / 18% of TP); Healthy IV 29.1% (<= 30%); Strong positive VRP (+4.6 pts); Elevated 5d move (-4.6% — widen upside/check curve).
- **`XSP` (`ENTER_PRIMARY`):** EU cash-settled index (no assignment/PRIIPs); Efficient cost drag (2.9% of BPR / 30% of TP); Healthy IV 23.2% (<= 25%); Negative VRP (-4.6 pts; realized vol > IV).
- **`^GSPC` (`TOO_LARGE_FOR_ACCOUNT`):** EU cash-settled index (no assignment/PRIIPs); Efficient cost drag (1.0% of BPR / 11% of TP); Healthy IV 23.2% (<= 25%); Negative VRP (-4.6 pts; realized vol > IV); 1 lot ($6,000) exceeds 30% of $3,000 account.
- **`SPY` (`ENTER_ALTERNATIVE`):** US ETF (American-style assignment risk); Efficient cost drag (2.2% of BPR / 23% of TP); Healthy IV 23.2% (<= 25%); Negative VRP (-4.4 pts; realized vol > IV).
- **`IWM` (`SKIP_FEE_DRAG`):** US ETF (American-style assignment risk); Efficient cost drag (5.1% of BPR / 46% of TP); Healthy IV 29.1% (<= 30%); Strong positive VRP (+4.1 pts); Elevated 5d move (-4.6% — widen upside/check curve); Negative historical PF (0.93).
- **`QQQ` (`STAND_DOWN_HIGH_IV`):** US ETF (American-style assignment risk); Efficient cost drag (2.4% of BPR / 23% of TP); IV 31.0% > Max-IV cap 30%; Negative VRP (-10.8 pts; realized vol > IV).

## 2. Ready-to-Trade 5-Leg IBKR / OptionStrat Tickets

### Ticket #1: **`^RUT`** — RUT (Russell 2000 Index) (`ENTER_PRIMARY`, Score `100`)

- **Expirations:** Front **`2026-12-18`** (`7 DTE`) | Back **`2026-12-25`** (`14 DTE`) | **Hard Gamma Exit:** **`2026-12-16`** (`2 DTE` Wednesday close)
- **Sizing & Guardrails:** **`1x` lot(s)** | Allocated Capital: `$3,000` (`100.0%` of account) | **Profit Target:** `+$300` (`+10%`) | **Hard Stop:** `-$540` (`-18%`)
- **Combo Execution Budget:** Enter via **2 combo limit orders near mid** (max slippage `<= $20`/side; never leg in with market orders!):
  - **Combo A (Put Diagonal):** `-1x 2026-12-18 2585P / +1x 2026-12-25 2575P` — Est Mid `~$11.99` **DEBIT** (`$+1,199`/lot)
  - **Combo B (Call BWB):** `+1x 2660C / -2x 2680C / +1x 2720C (2026-12-18)` — Est Mid `~$4.72` **CREDIT** (`$-472`/lot)
  - **Combined Net Entry:** `~$+727`/lot | **Initial Greeks/Lot:** `Delta -7.96`, `Gamma -0.105`, `Theta +$128.23/day`, `Vega +$42.01/1%IV`
- **Est 2-DTE Breakevens:** Downside **`2480.77`** (`-6.3%`) to Upside **`2692.47`** (`+1.8%`)
- **Downside Defense Trigger:** Spot < 2585 with >=4 DTE remaining -> add +1 Back / -1 Front 2575P calendar

**All 5 Legs (Total Quantity):**

| Qty | Expiry | Strike | Type | Role | Est Mid |
| :---: | :---: | :---: | :---: | :--- | :---: |
| `-1x` | `2026-12-18` | `2585` | `PUT` | `PutDiag_Short` | `$23.28` |
| `+1x` | `2026-12-25` | `2575` | `PUT` | `PutDiag_Long` | `$35.28` |
| `+1x` | `2026-12-18` | `2660` | `CALL` | `CallBWB_Lower` | `$40.56` |
| `-2x` | `2026-12-18` | `2680` | `CALL` | `CallBWB_Body` | `$31.88` |
| `+1x` | `2026-12-18` | `2720` | `CALL` | `CallBWB_Upper` | `$18.49` |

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

### Ticket #2: **`XSP`** — XSP (Mini-SPX Index, 1/10th SPX — EU Small-Account Friendly) (`ENTER_PRIMARY`, Score `80`)

- **Expirations:** Front **`2026-12-18`** (`7 DTE`) | Back **`2026-12-25`** (`14 DTE`) | **Hard Gamma Exit:** **`2026-12-16`** (`2 DTE` Wednesday close)
- **Sizing & Guardrails:** **`5x` lot(s)** | Allocated Capital: `$3,000` (`100.0%` of account) | **Profit Target:** `+$300` (`+10%`) | **Hard Stop:** `-$540` (`-18%`)
- **Combo Execution Budget:** Enter via **2 combo limit orders near mid** (max slippage `<= $4`/side; never leg in with market orders!):
  - **Combo A (Put Diagonal):** `-1x 2026-12-18 691P / +1x 2026-12-25 688P` — Est Mid `~$2.21` **DEBIT** (`$+221`/lot)
  - **Combo B (Call BWB):** `+1x 710C / -2x 715C / +1x 725C (2026-12-18)` — Est Mid `~$0.97` **CREDIT** (`$-97`/lot)
  - **Combined Net Entry:** `~$+123`/lot | **Initial Greeks/Lot:** `Delta -8.43`, `Gamma -0.521`, `Theta +$28.28/day`, `Vega +$9.40/1%IV`
- **Est 2-DTE Breakevens:** Downside **`671.29`** (`-5.0%`) to Upside **`717.22`** (`+1.5%`)
- **Downside Defense Trigger:** Spot < 691 with >=4 DTE remaining -> add +1 Back / -1 Front 688P calendar

**All 5 Legs (Total Quantity):**

| Qty | Expiry | Strike | Type | Role | Est Mid |
| :---: | :---: | :---: | :---: | :--- | :---: |
| `-5x` | `2026-12-18` | `691` | `PUT` | `PutDiag_Short` | `$4.2` |
| `+5x` | `2026-12-25` | `688` | `PUT` | `PutDiag_Long` | `$6.41` |
| `+5x` | `2026-12-18` | `710` | `CALL` | `CallBWB_Lower` | `$8.52` |
| `-10x` | `2026-12-18` | `715` | `CALL` | `CallBWB_Body` | `$6.42` |
| `+5x` | `2026-12-18` | `725` | `CALL` | `CallBWB_Upper` | `$3.33` |

**Estimated 'Perfect Curve' P&L Tent at `2026-12-16` (`2 DTE`, per 1-Lot net of combo costs):**

| Spot Move | Spot @ 2 DTE | Assumed IV | Est Net PnL / Lot | Est ROC |
| :---: | :---: | :---: | :---: | :---: |
| `-4.0%` | `678.35` | `25.6%` | `$+105` | `+17.5%` |
| `-3.0%` | `685.42` | `25.0%` | `$+210` | `+35.1%` |
| `-2.0%` | `692.48` | `24.4%` | `$+271` | `+45.2%` |
| `-1.0%` | `699.55` | `23.8%` | `$+262` | `+43.6%` |
| `+0.0%` | `706.62` | `23.2%` | `$+182` | `+30.4%` |
| `+1.0%` | `713.68` | `23.0%` | `$+54` | `+9.0%` |
| `+2.0%` | `720.75` | `22.8%` | `$-124` | `-20.6%` |
| `+3.0%` | `727.82` | `22.6%` | `$-301` | `-50.2%` |
| `+4.0%` | `734.88` | `22.3%` | `$-439` | `-73.2%` |

## 3. Weekly TimeFlies Pre-Trade Checklist

- [ ] **1. Volatility Gate:** Confirm live ATM IV is `<= Max-IV cap` and `VRP >= 0` (avoid chasing ultra-crushed IV or panic spikes).
- [ ] **2. Visual Curve Check:** Paste the 5 legs into **OptionStrat** or **IBKR Risk Navigator** to confirm a smooth flat-topped tent centered near spot (adjust `CallBWB` strikes by 1 step if real skew tilts the tent).
- [ ] **3. Combo Limit Orders Only:** Submit Combo A (Put Diagonal) and Combo B (Call BWB) as **limit orders near midpoint** — walk in `$0.05` steps; never market-order legs individually.
- [ ] **4. Set Bracket / Alerts Immediately:** Profit target GTC combo order at `+10%`, stop-loss alert at `-18%`, and calendar alarm for **Wednesday close (`2 DTE`)** hard gamma exit.
- [ ] **5. Account Guardrail:** Keep total TimeFlies allocated capital `<= 30%` of account equity (pair alongside JDB EU vertical option spreads for right-tail crash protection).
