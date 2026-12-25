# Data Driven Options (`datadrivenoptions.com`) — Weekly Action Plan (`2026-12-11`)

*Generated: `2026-12-25T13:52:52` | Underlying: **`^GSPC`** | Account: **`$20,000`** | Tranche Cap: **`$3,000`** (`<= 3` staggered tranches)*

> **Scope Note:** Standalone weekly plan only — not yet integrated into the live Web App.

---

## 1. Current Market & Volatility Regime

| Underlying | Spot | `SMA200` Trend | ATM IV | 20d RVol | **VRP (`IV − RV`)** | IV Cap |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`^GSPC`** | `7,066.17` | `BELOW` (`7374.05`) | `23.2%` | `27.8%` | **`-4.6 pts`** | `<= 30%` |

---

## 2. Weekly Proposals — Top 3 Validated Strategies

| Strategy | Verdict | Lots | Expiry (`DTE`) | Hard Exit | BPR | Target (`TP`) | Stop (`SL`) | Fee Drag | Order Ticket |
| :--- | :---: | :-: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **DDO_CPS** (42-DTE 20/13Δ Credit Put Spread) | **`STAND_DOWN_NEG_VRP`** | `0x` | `2027-01-22` (`42d`) | `2026-12-31` (`21 DTE`) | `$17,658` | `+$ 1,421` (`+8.0%`) | `-$5,684` | `0.7%` | `SELL 6615P / BUY 6410P (2027-01-22)` |
| **DDO_BWBF** (21-DTE Broken Wing Put Butterfly) | **`STAND_DOWN_NEG_VRP`** | `0x` | `2026-12-31` (`20d`) | `2026-12-24` (`7 DTE`) | `$14,336` | `+$ 1,434` (`+10.0%`) | `-$2,867` | `1.5%` | `+1 6875P / -2 6730P / +1 6440P (2026-12-31)` |
| **DDO_1122** (45-DTE Defined-Risk 1-1-2-2 Put Ratio) | **`STAND_DOWN_NEG_VRP`** | `0x` | `2027-01-22` (`42d`) | `2027-01-08` (`14 DTE`) | `$84,707` | `+$ 8,471` (`+10.0%`) | `-$16,941` | `0.4%` | `+1 6815P / -1 6715P / -2 6455P / +2 5955P (2027-01-22)` |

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
| **`DDO_CPS`** | `2015-01-09 -> 2026-12-11 (11.9y)` | `26` | `61.5%` | **`0.72`** | `-0.6%` | `21.9%` | `-0.18` | `17.2d` |
| **`DDO_BWBF`** | `2015-01-09 -> 2026-12-11 (11.9y)` | `101` | `85.1%` | **`1.23`** | `+0.8%` | `15.5%` | `0.22` | `13.8d` |
| **`DDO_1122`** | `2015-01-09 -> 2026-12-11 (11.9y)` | `0` | `0.0%` | **`0.0`** | `+0.0%` | `0.0%` | `0.0` | `0.0d` |
