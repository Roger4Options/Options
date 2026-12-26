# Defined-Risk Jade Lizard — All-Presets Comparison (`2026-12-11`)

*Generated: `2026-12-26T11:44:15` | Underlying: **`XSP`** | Account: **`$20,000`** | Tranche Cap: **`$3,000`** (`<= 3` staggered tranches)*

**Regime:** Spot `706.62` | `SMA200` `BELOW` (`737.41`) | ATM IV `23.2%` | 20d RVol `27.8%` | **VRP `-4.6 pts`**

---

## 1. Live Weekly Tickets Across Presets

| Preset | DTE -> Exit | Verdict (`Lots`) | Credit / Call W | BPR | Fee Drag | Reference 4-Leg Combo Ticket |
| :--- | :-: | :--- | :-: | :-: | :-: | :--- |
| **`standard`** | `42 -> 21` | `STAND_DOWN_NEG_VRP` (`0x`) | `+$762` / `$700` (OK) | `$3,538` | `5.6%` | `SELL 672P / BUY 629P + SELL 748C / BUY 755C (2027-01-22)` |
| **`mid_28dte`** | `28 -> 10` | `STAND_DOWN_NEG_VRP` (`0x`) | `+$626` / `$600` (OK) | `$2,774` | `6.8%` | `SELL 677P / BUY 643P + SELL 741C / BUY 747C (2027-01-08)` |
| **`fast_21dte`** | `20 -> 7` | `STAND_DOWN_NEG_VRP` (`0x`) | `+$522` / `$400` (OK) | `$2,378` | `8.1%` | `SELL 681P / BUY 652P + SELL 735C / BUY 739C (2026-12-31)` |
| **`high_iv`** | `42 -> 21` | `STAND_DOWN_NEG_VRP` (`0x`) | `+$783` / `$800` (FAIL) | `$3,517` | `5.4%` | `SELL 672P / BUY 629P + SELL 748C / BUY 756C (2027-01-22)` |

---

## 2. 12-Year Backtest Comparison (Net of IBKR Fees & Slippage)

| Preset | Trades | Win Rate | Profit Factor | Net CAGR | Total Return | MTM Max DD | Sharpe | Avg Hold | Total Costs |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| **`standard`** | `67` | `86.6%` | **`6.48`** | `+4.2%` | `+63.9%` | `5.8%` | `2.16` | `16.0d` | `$1,929` |
| **`mid_28dte`** | `73` | `87.7%` | **`10.52`** | `+6.4%` | `+109.8%` | `7.8%` | `3.17` | `13.4d` | `$3,456` |
| **`fast_21dte`** | `135` | `91.1%` | **`6.49`** | `+12.9%` | `+324.3%` | `7.9%` | `3.31` | `9.9d` | `$14,670` |
| **`high_iv`** | `64` | `82.8%` | **`2.5`** | `+2.8%` | `+39.4%` | `16.5%` | `0.86` | `16.2d` | `$1,929` |

---

## 3. Preset Guide
- **`--preset standard`** (*Standard (42->21 DTE, 1.0% Call)*): Conservative 42->21 DTE default: ultra-low 5.8% MTM DD, PF 6.48, +4.2% CAGR on $20k XSP.
- **`--preset mid_28dte`** (*Mid-Cycle (28->10 DTE, 0.8% Call)*): Balanced 28->10 DTE sweet spot: PF 10.52 (8.74 harsh 2x slip), +6.4% CAGR, 7.8% DD.
- **`--preset fast_21dte`** (*Fast-Cycle (21->7 DTE, 0.6% Call)*): High-velocity 21->7 DTE $20k compounder: PF 6.49 (5.58 harsh), +12.9% CAGR (+10.7% harsh), 7.9% DD.
- **`--preset high_iv`** (*High-IV Handover (42->21 DTE, IV 18-45%, No MA200)*): Vol-spike / bear-bounce overlay active when IV is 18-45% & VRP >= 0 (PF 2.50, +2.8% CAGR, 16.5% DD).
