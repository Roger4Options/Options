# Connors `RSI(2) + IBS` Daily & Weekly Mean-Reversion Plan (`2026-12-21`)

*Generated: `2026-12-22T12:02:20` | Account: **`$20,000`** | Risk/Trade: **`$600`** (`<= 3%`) | Vehicle: **CME Micro Futures (`MES`/`MNQ`/`M2K`/`MYM`/`MGC`)***

> **Entry Rules (Daily):** `Close > SMA200` AND `RSI(2) < 10` AND `IBS < 0.25`. **Exit:** First of `Close > Prev High`, `Close > SMA5`, `RSI(2) > 70`, hard stop `-3×ATR(14)`, or `7` trading days max.

---

## 1. Daily Scan (Primary — 15y Validated)

| Ticker (Micro) | Status | Close | `SMA200` | `RSI(2)` | `IBS` | Stop (`-3×ATR`) | Ticket / Action |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **GLD** (`MGC`) | **`STAND_DOWN_BEAR`** | `331.29` | `BELOW` (`392.75`) | **`18.0`** | **`0.23`** | `310.31` | Close 331.29 < SMA200 (392.75) — no dip buying in downtrend |
| **IWM** (`M2K`) | **`STAND_DOWN_BEAR`** | `267.59` | `BELOW` (`278.36`) | **`90.8`** | **`0.70`** | `254.20` | Close 267.59 < SMA200 (278.36) — no dip buying in downtrend |
| **DIA** (`MYM`) | **`STAND_DOWN_BEAR`** | `497.38` | `BELOW` (`504.81`) | **`91.1`** | **`0.57`** | `475.39` | Close 497.38 < SMA200 (504.81) — no dip buying in downtrend |
| **SPY** (`MES`) | **`STAND_DOWN_BEAR`** | `731.48` | `BELOW` (`731.88`) | **`94.3`** | **`0.61`** | `695.47` | Close 731.48 < SMA200 (731.88) — no dip buying in downtrend |
| **QQQ** (`MNQ`) | **`STAND_DOWN_BEAR`** | `677.99` | `BELOW` (`685.56`) | **`95.1`** | **`0.58`** | `632.29` | Close 677.99 < SMA200 (685.56) — no dip buying in downtrend |

---

## 2. Weekly Scan (Multi-Week Swing Pullbacks)

| Ticker (Micro) | Status | W-Close | `W-SMA50` | `W-RSI(2)` | `W-IBS` | Stop (`-3×ATR`) | Action |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **SPY** (`MES`) | **`NEUTRAL`** | `727.39` | `ABOVE` (`721.67`) | **`65.3`** | **`0.97`** | `647.48` | Extended / mid-range — wait for sharp 2-day washout |
| **QQQ** (`MNQ`) | **`NEUTRAL`** | `676.72` | `ABOVE` (`670.89`) | **`78.5`** | **`1.00`** | `564.49` | Extended / mid-range — wait for sharp 2-day washout |
| **GLD** (`MGC`) | **`STAND_DOWN_BEAR`** | `333.99` | `BELOW` (`402.83`) | **`27.8`** | **`0.29`** | `279.06` | Close 333.99 < W-SMA50 (402.83) — no dip buying in downtrend |
| **DIA** (`MYM`) | **`STAND_DOWN_BEAR`** | `495.34` | `BELOW` (`500.96`) | **`46.6`** | **`0.90`** | `442.81` | Close 495.34 < W-SMA50 (500.96) — no dip buying in downtrend |
| **IWM** (`M2K`) | **`STAND_DOWN_BEAR`** | `266.81` | `BELOW` (`274.72`) | **`49.2`** | **`0.89`** | `232.85` | Close 266.81 < W-SMA50 (274.72) — no dip buying in downtrend |

---

## 3. 15-Year Daily Backtest Context (Net of IBKR Micro Fees & Slippage)

| Ticker (Micro) | Trades | Win Rate | Profit Factor | Net CAGR | Total Ret | Max DD | Sharpe | Avg Hold | 15y Costs |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **SPY** (`MES`) | `90` | `76.7%` | **`2.36`** | `+2.7%` | `+47.0%` | `6.8%` | `0.85` | `2.7d` | `$522` |
| **QQQ** (`MNQ`) | `56` | `67.9%` | **`1.42`** | `+0.8%` | `+11.6%` | `8.6%` | `0.24` | `2.9d` | `$364` |
| **IWM** (`M2K`) | `79` | `73.4%` | **`1.71`** | `+1.1%` | `+16.8%` | `7.8%` | `0.45` | `3.1d` | `$553` |
| **DIA** (`MYM`) | `91` | `75.8%` | **`2.27`** | `+2.5%` | `+42.0%` | `6.3%` | `0.85` | `2.7d` | `$700` |
| **GLD** (`MGC`) | `44` | `65.9%` | **`1.95`** | `+1.0%` | `+14.6%` | `4.9%` | `0.46` | `3.2d` | `$233` |
