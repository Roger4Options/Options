# Data Driven Options (`datadrivenoptions.com`) — Weekly Action Plan (`2026-12-11`)

*Generated: `2026-12-22T12:02:19` | Underlying: **`XSP`** | Account: **`$20,000`** | Tranche Cap: **`$3,000`** (`<= 3` staggered tranches)*

> **Scope Note:** Standalone weekly plan only — not yet integrated into the live Web App.

---

## 1. Current Market & Volatility Regime

| Underlying | Spot | `SMA200` Trend | ATM IV | 20d RVol | **VRP (`IV − RV`)** | IV Cap |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`XSP`** | `706.62` | `BELOW` (`737.41`) | `23.2%` | `27.8%` | **`-4.6 pts`** | `<= 30%` |

---

## 2. Weekly Proposals — Top 3 Validated Strategies

| Strategy | Verdict | Lots | Expiry (`DTE`) | Hard Exit | BPR | Target (`TP`) | Stop (`SL`) | Fee Drag | Order Ticket |
| :--- | :---: | :-: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **DDO_CPS** (42-DTE 20/13Δ Credit Put Spread) | **`STAND_DOWN_NEG_VRP`** | `1x` | `2027-01-22` (`42d`) | `2026-12-31` (`21 DTE`) | `$1,730` | `+$ 135` (`+7.8%`) | `-$539` | `7.9%` | `SELL 660P / BUY 640P (2027-01-22)` |
| **DDO_BWBF** (21-DTE Broken Wing Put Butterfly) | **`STAND_DOWN_NEG_VRP`** | `3x` | `2026-12-31` (`20d`) | `2026-12-24` (`7 DTE`) | `$2,811` | `+$ 281` (`+10.0%`) | `-$562` | `22.6%` | `+1 685P / -2 675P / +1 655P (2026-12-31)` |
| **DDO_1122** (45-DTE Defined-Risk 1-1-2-2 Put Ratio) | **`STAND_DOWN_NEG_VRP`** | `0x` | `2027-01-22` (`42d`) | `2027-01-08` (`14 DTE`) | `$8,472` | `+$ 847` (`+10.0%`) | `-$1,694` | `3.8%` | `+1 680P / -1 670P / -2 645P / +2 595P (2027-01-22)` |

### Guardrail & Rolling Management Notes
- **`DDO_CPS` (`STAND_DOWN_NEG_VRP`):** Negative VRP (-4.6 pts < 0) — options underpriced vs realized vol
- **`DDO_BWBF` (`STAND_DOWN_NEG_VRP`):** Negative VRP (-4.6 pts < 0) — options underpriced vs realized vol
- **`DDO_1122` (`STAND_DOWN_NEG_VRP`):** Negative VRP (-4.6 pts < 0) — options underpriced vs realized vol
- **Rolling Rule (`DDO_CPS`):** Do **not** roll mechanically every 7 days (12y backtest: `PF 1.17–1.27`, 2×–4× fee drag). Roll out to a fresh `42-DTE` `20/13Δ` spread **at `21 DTE` or `50% TP`** when regime guards pass (`PF 1.61`, `+13.7%` Net CAGR), and cut at `2×` credit loss rather than forcing a deep-ITM debit roll.
- **Exit Discipline (`DDO_BWBF` / `DDO_1122`):** Harvest at `+10%` BPR TP, cut at `-20%` BPR SL, or exit cleanly at `7 DTE` (`BWBF`) / `14 DTE` (`1-1-2-2`).

---

## 3. 12-Year Backtest Context (Same Account & Guards, Net of IBKR Fees & Slippage)

| Strategy | Period | Trades | Win Rate | Profit Factor | Net CAGR | Max DD | Sharpe | Avg Hold |
| :--- | :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| **`DDO_CPS`** | `2015-01-09 -> 2026-12-11 (11.9y)` | `380` | `79.7%` | **`1.26`** | `+4.8%` | `26.3%` | `0.59` | `14.1d` |
| **`DDO_BWBF`** | `2015-01-09 -> 2026-12-11 (11.9y)` | `268` | `43.3%` | **`0.26`** | `-11.7%` | `78.7%` | `-1.8` | `13.6d` |
| **`DDO_1122`** | `2015-01-09 -> 2026-12-11 (11.9y)` | `87` | `41.4%` | **`0.15`** | `-5.9%` | `53.0%` | `-1.46` | `29.7d` |
