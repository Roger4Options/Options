# Data Driven Options (`datadrivenoptions.com`) — Weekly Action Plan (`2026-12-11`)

*Generated: `2026-12-18T13:45:00` | Underlying: **`XSP`** | Account: **`$20,000`** | Tranche Cap: **`$3,000`** (`<= 3` staggered tranches)*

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
| **DDO_CPS** (42-DTE 20/13Δ Credit Put Spread) | **`STAND_DOWN_NEG_VRP`** | `8x` | `2027-01-22` (`42d`) | `2026-12-31` (`21 DTE`) | `$2,947` | `+$ 526` (`+17.9%`) | `-$2,105` | `16.1%` | `SELL 685P / BUY 680P (2027-01-22)` |
| **DDO_BWBF** (21-DTE Broken Wing Put Butterfly) | **`STAND_DOWN_NEG_VRP`** | `7x` | `2026-12-31` (`20d`) | `2026-12-24` (`7 DTE`) | `$2,696` | `+$ 270` (`+10.0%`) | `-$539` | `55.1%` | `+1 700P / -2 695P / +1 685P (2026-12-31)` |
| **DDO_1122** (45-DTE Defined-Risk 1-1-2-2 Put Ratio) | **`STAND_DOWN_NEG_VRP`** | `1x` | `2027-01-22` (`42d`) | `2027-01-08` (`14 DTE`) | `$2,823` | `+$ 282` (`+10.0%`) | `-$565` | `11.3%` | `+1 695P / -1 690P / -2 680P / +2 660P (2027-01-22)` |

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
| **`DDO_CPS`** | `2015-01-09 -> 2026-12-11 (11.9y)` | `379` | `74.7%` | **`1.15`** | `+5.2%` | `38.8%` | `0.52` | `15.8d` |
| **`DDO_BWBF`** | `2015-01-09 -> 2026-12-11 (11.9y)` | `381` | `62.2%` | **`0.62`** | `-8.0%` | `67.5%` | `-0.68` | `10.8d` |
| **`DDO_1122`** | `2015-01-09 -> 2026-12-11 (11.9y)` | `192` | `57.3%` | **`0.56`** | `-3.9%` | `50.5%` | `-0.64` | `25.1d` |
