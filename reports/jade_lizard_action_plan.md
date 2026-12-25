# Defined-Risk Jade Lizard — Weekly Action Plan (`2026-12-11`)

*Generated: `2026-12-25T14:22:44` | Underlying: **`XSP`** | Account: **`$20,000`** | Tranche Cap: **`$3,000`** (`<= 3` staggered tranches)*

> **Scope Note:** Standalone CLI strategy (not wired into the live Web Desk). Always submit as a single **4-leg defined-risk combo limit order** (never naked short put on `$20k`).

---

## 1. Current Market & Volatility Regime

| Underlying | Spot | `SMA200` Trend | ATM IV | 20d RVol | **VRP (`IV − RV`)** | IV Cap | Zero-Upside-Risk Check |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`XSP`** | `706.62` | `BELOW` (`737.41`) | `23.2%` | `27.8%` | **`-4.6 pts`** | `<= 35%` | **ZERO RISK** (`+$62` upside cushion) |

---

## 2. Weekly Proposal & IBKR 4-Leg Combo Ticket

- **Verdict:** **`STAND_DOWN_NEG_VRP`** — Negative VRP (-4.6 pts < 0) — options underpriced vs realized vol
- **Order Ticket (`0x` active / `1x` ref):** `SELL 672P / BUY 629P + SELL 748C / BUY 755C (2027-01-22)`
- **Expiry & Exit:** `2027-01-22` (`42 DTE`) · Hard Exit **`2026-12-31`** (`21 DTE`)
- **Credit, BPR & Targets:** Net Credit **`+$762`** (Call Width `$700`) | BPR **`$3,538`** | Downside BE **`664.38`** | TP (`50%`): **`+$381`** | SL (`2×`): **`-$1,524`** | Fee Drag: `5.6%`
- **Per-Lot Greeks:** Delta `+10.6` · Theta **`+$9.61/day`** · Vega `-41.18/1%IV`

---

## 3. 12-Year Backtest Context (Same Account & Guards, Net of IBKR Fees & Slippage)

| Period | Trades | Win Rate | Profit Factor | Net CAGR | Total Return | MTM Max DD | Sharpe | Avg Hold | Total Costs |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| `2015-01-09 -> 2026-12-11 (11.9y)` | `67` | `86.6%` | **`6.48`** | `+4.2%` | `+63.9%` | `5.8%` | `2.16` | `16.0d` | `$1,929` |

---

## 4. Live Execution Checklist (EU Trader)
1. **Verify Live Zero-Upside-Risk Rule:** In IBKR OptionTrader, confirm `Net Combo Mid Credit >= Call Spread Width` before transmitting (never introduce upside risk).
2. **4-Leg Defined-Risk Only:** Always include the `~10Δ` protective Long Put (`+1 LP`) so BPR is strictly capped inside `<= 15%` of account equity.
3. **Exit Discipline:** Place a GTC closing combo limit at `50%` credit profit, monitor `-2×` credit stop loss, and close cleanly at `21 DTE` (`hard_exit_date`) regardless of PnL.
