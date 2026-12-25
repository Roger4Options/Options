# Connors `RSI(2) + IBS` Daily & Weekly Mean-Reversion Plan (`2026-12-24`)

*Generated: `2026-12-25T12:55:16` | Account: **`$20,000`** | Risk/Trade: **`$600`** (`<= 3%`) | Vehicle: **CME Micro Futures (`MES`/`MNQ`/`M2K`/`MYM`/`MGC`)***

> **Entry Rules (Daily):** `Close > SMA200` AND `RSI(2) < 10` AND `IBS < 0.25`. **Exit:** First of `Close > Prev High`, `Close > SMA5`, `RSI(2) > 70`, hard stop `-3×ATR(14)`, or `7` trading days max.

---

## 1. Daily Scan (Primary — 15y Validated)

| Ticker (Micro) | Status | Close | `SMA200` | `RSI(2)` | `IBS` | Stop (`-3×ATR`) | Ticket / Action |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **SPY** (`MES`) | **`NEUTRAL`** | `740.23` | `ABOVE` (`732.85`) | **`92.9`** | **`0.94`** | `705.27` | Extended / mid-range — wait for sharp 2-day washout |
| **GLD** (`MGC`) | **`STAND_DOWN_BEAR`** | `332.44` | `BELOW` (`390.58`) | **`64.5`** | **`0.19`** | `313.98` | Close 332.44 < SMA200 (390.58) — no dip buying in downtrend |
| **QQQ** (`MNQ`) | **`STAND_DOWN_BEAR`** | `680.84` | `BELOW` (`686.63`) | **`80.6`** | **`0.47`** | `636.83` | Close 680.84 < SMA200 (686.63) — no dip buying in downtrend |
| **IWM** (`M2K`) | **`STAND_DOWN_BEAR`** | `268.07` | `BELOW` (`278.61`) | **`81.0`** | **`0.62`** | `255.10` | Close 268.07 < SMA200 (278.61) — no dip buying in downtrend |
| **DIA** (`MYM`) | **`STAND_DOWN_BEAR`** | `504.53` | `BELOW` (`505.26`) | **`97.7`** | **`0.92`** | `483.85` | Close 504.53 < SMA200 (505.26) — no dip buying in downtrend |

---

## 2. Weekly Scan (Multi-Week Swing Pullbacks)

| Ticker (Micro) | Status | W-Close | `W-SMA50` | `W-RSI(2)` | `W-IBS` | Stop (`-3×ATR`) | Action |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **DIA** (`MYM`) | **`NEUTRAL`** | `504.53` | `ABOVE` (`501.3`) | **`71.4`** | **`0.97`** | `453.02` | Extended / mid-range — wait for sharp 2-day washout |
| **SPY** (`MES`) | **`NEUTRAL`** | `740.23` | `ABOVE` (`722.75`) | **`77.8`** | **`0.98`** | `660.04` | Extended / mid-range — wait for sharp 2-day washout |
| **QQQ** (`MNQ`) | **`NEUTRAL`** | `680.84` | `ABOVE` (`672.04`) | **`81.2`** | **`0.87`** | `568.94` | Extended / mid-range — wait for sharp 2-day washout |
| **GLD** (`MGC`) | **`STAND_DOWN_BEAR`** | `332.44` | `BELOW` (`401.19`) | **`23.6`** | **`0.78`** | `279.06` | Close 332.44 < W-SMA50 (401.19) — no dip buying in downtrend |
| **IWM** (`M2K`) | **`STAND_DOWN_BEAR`** | `268.07` | `BELOW` (`274.93`) | **`56.5`** | **`0.81`** | `234.91` | Close 268.07 < W-SMA50 (274.93) — no dip buying in downtrend |

---

## 3. 15-Year Daily Backtest Context (Net of IBKR Micro Fees & Slippage)

| Ticker (Micro) | Trades | Win Rate | Profit Factor | Net CAGR | Total Ret | Max DD | Sharpe | Avg Hold | 15y Costs |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **SPY** (`MES`) | `90` | `76.7%` | **`2.36`** | `+2.7%` | `+47.0%` | `6.8%` | `0.85` | `2.7d` | `$522` |
| **QQQ** (`MNQ`) | `56` | `67.9%` | **`1.42`** | `+0.8%` | `+11.6%` | `8.6%` | `0.24` | `2.9d` | `$364` |
| **IWM** (`M2K`) | `79` | `73.4%` | **`1.71`** | `+1.1%` | `+16.8%` | `7.8%` | `0.45` | `3.1d` | `$553` |
| **DIA** (`MYM`) | `91` | `75.8%` | **`2.27`** | `+2.5%` | `+42.0%` | `6.3%` | `0.85` | `2.7d` | `$700` |
| **GLD** (`MGC`) | `44` | `65.9%` | **`1.95`** | `+1.0%` | `+14.6%` | `4.9%` | `0.46` | `3.2d` | `$233` |
