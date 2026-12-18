# Connors `RSI(2) + IBS` Daily & Weekly Mean-Reversion Plan (`2026-12-18`)

*Generated: `2026-12-18T17:28:43` | Account: **`$20,000`** | Risk/Trade: **`$600`** (`<= 3%`) | Vehicle: **CME Micro Futures (`MES`/`MNQ`/`M2K`/`MYM`/`MGC`)***

> **Entry Rules (Daily):** `Close > SMA200` AND `RSI(2) < 10` AND `IBS < 0.25`. **Exit:** First of `Close > Prev High`, `Close > SMA5`, `RSI(2) > 70`, hard stop `-3×ATR(14)`, or `7` trading days max.

---

## 1. Daily Scan (Primary — 15y Validated)

| Ticker (Micro) | Status | Close | `SMA200` | `RSI(2)` | `IBS` | Stop (`-3×ATR`) | Ticket / Action |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **GLD** (`MGC`) | **`STAND_DOWN_BEAR`** | `333.01` | `BELOW` (`393.45`) | **`25.6`** | **`0.54`** | `311.58` | Close 333.01 < SMA200 (393.45) — no dip buying in downtrend |
| **DIA** (`MYM`) | **`STAND_DOWN_BEAR`** | `493.74` | `BELOW` (`505.83`) | **`85.6`** | **`0.88`** | `472.41` | Close 493.74 < SMA200 (505.83) — no dip buying in downtrend |
| **IWM** (`M2K`) | **`STAND_DOWN_BEAR`** | `266.67` | `BELOW` (`278.26`) | **`88.2`** | **`0.90`** | `253.14` | Close 266.67 < SMA200 (278.26) — no dip buying in downtrend |
| **SPY** (`MES`) | **`STAND_DOWN_BEAR`** | `720.83` | `BELOW` (`733.89`) | **`88.6`** | **`0.79`** | `685.74` | Close 720.83 < SMA200 (733.89) — no dip buying in downtrend |
| **QQQ** (`MNQ`) | **`STAND_DOWN_BEAR`** | `667.92` | `BELOW` (`686.3`) | **`92.0`** | **`0.66`** | `622.89` | Close 667.92 < SMA200 (686.30) — no dip buying in downtrend |

---

## 2. Weekly Scan (Multi-Week Swing Pullbacks)

| Ticker (Micro) | Status | W-Close | `W-SMA50` | `W-RSI(2)` | `W-IBS` | Stop (`-3×ATR`) | Action |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **GLD** (`MGC`) | **`STAND_DOWN_BEAR`** | `333.01` | `BELOW` (`402.81`) | **`26.3`** | **`0.20`** | `278.08` | Close 333.01 < W-SMA50 (402.81) — no dip buying in downtrend |
| **DIA** (`MYM`) | **`STAND_DOWN_BEAR`** | `493.74` | `BELOW` (`502.08`) | **`38.8`** | **`0.97`** | `442.08` | Close 493.74 < W-SMA50 (502.08) — no dip buying in downtrend |
| **IWM** (`M2K`) | **`STAND_DOWN_BEAR`** | `266.67` | `BELOW` (`274.71`) | **`48.8`** | **`0.97`** | `232.98` | Close 266.67 < W-SMA50 (274.71) — no dip buying in downtrend |
| **SPY** (`MES`) | **`STAND_DOWN_BEAR`** | `720.83` | `BELOW` (`723.85`) | **`56.9`** | **`0.95`** | `642.46` | Close 720.83 < W-SMA50 (723.85) — no dip buying in downtrend |
| **QQQ** (`MNQ`) | **`STAND_DOWN_BEAR`** | `667.92` | `BELOW` (`671.86`) | **`73.9`** | **`0.94`** | `557.14` | Close 667.92 < W-SMA50 (671.86) — no dip buying in downtrend |

---

## 3. 15-Year Daily Backtest Context (Net of IBKR Micro Fees & Slippage)

| Ticker (Micro) | Trades | Win Rate | Profit Factor | Net CAGR | Total Ret | Max DD | Sharpe | Avg Hold | 15y Costs |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **SPY** (`MES`) | `91` | `76.9%` | **`2.39`** | `+2.8%` | `+47.8%` | `6.8%` | `0.86` | `2.7d` | `$532` |
| **QQQ** (`MNQ`) | `58` | `69.0%` | **`1.89`** | `+1.3%` | `+20.2%` | `5.8%` | `0.46` | `2.9d` | `$377` |
| **IWM** (`M2K`) | `80` | `73.8%` | **`1.74`** | `+1.1%` | `+17.4%` | `7.4%` | `0.47` | `3.0d` | `$570` |
| **DIA** (`MYM`) | `92` | `76.1%` | **`2.29`** | `+2.5%` | `+42.4%` | `6.3%` | `0.86` | `2.7d` | `$714` |
| **GLD** (`MGC`) | `44` | `65.9%` | **`1.97`** | `+1.0%` | `+14.7%` | `4.2%` | `0.46` | `3.2d` | `$233` |
