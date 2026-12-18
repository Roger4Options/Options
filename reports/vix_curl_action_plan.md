# VIX Panic Spike Mean-Reversion (`VIX Curl`) Plan (`2026-12-18`)

*Generated: `2026-12-18T17:30:40` | Account: **`$20,000`** | Trigger: `^VIX 5d Peak >= 25` + Curl Down (`-5%` B1 / `-6%` B2)*

> **Portfolio Role:** TimeFlies stands down when `^VIX > 25%`. VIX Panic Curl turns **ON** during those exact high-IV post-panic windows to harvest IV crush via defined-risk `XSP` Bull Put Spreads (`B1`) or a `1x MES` relief bounce (`B2`).

---

## 1. Live Regime & VIX Curl Monitor

| Metric | Live Reading | Threshold / Rule |
| :--- | :---: | :--- |
| **SPY / XSP Spot** | `720.83` | Underlying reference for `XSP` / `MES` |
| **`^VIX` Close** | **`20.86`** | Panic handover activates when `>= 25.0` |
| **`^VIX` 5-Day Peak** | **`25.40`** | Must reach `>= 25` within prior 5 sessions |
| **Curl Off 5d Peak** | **`+17.87%`** | Need `>= +5.0%` drop (B1) / `>= +6.0%` drop (B2) |
| **TimeFlies Handover** | **`ACTIVE (High-IV)`** | VIX Curl only fires during post-spike exhaustion |

---

## 2. Live Variant Tickets

| Variant | Status | Execution Ticket / Action |
| :--- | :---: | :--- |
| **`B1` (`XSP` 10pt Put Spread — Primary)** | **`ENTER_B1_XSP`** | SELL 4x XSP 2027-01-15 (28 DTE) -693P / +683P | Est Credit ~$1.73 | BPR ~$3,308 | TP 50% (~$0.86) | SL 2x | Exit 10 DTE |
| **`B2` (`1x MES` Relief Bounce)** | **`ENTER_B2_MES`** | BUY 1x MES @ ~7,208.3 | Hard SL ~6,915.9 (Risk ~$1,462) | Exit when VIX <= 16.69 (-20%) or 15d |

---

## 3. 15-Year Backtest Context (Net of Commissions & Slippage)

| Variant | Trades | Win Rate | Profit Factor | Net CAGR | Total Ret | Max DD | Sharpe | Avg Hold | 15y Costs |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **B1: VIX>=25 Curl -> XSP 10pt Put Spread** | `107` | `81.3%` | **`1.49`** | `+4.1%` | `+82.8%` | `18.5%` | `0.37` | `6.1d` | `$8,908` |
| **B1: VIX>=28 Curl -> XSP 10pt Put Spread** | `64` | `78.1%` | **`1.25`** | `+1.5%` | `+24.2%` | `18.9%` | `0.16` | `6.5d` | `$4,372` |
| **B2: VIX>=25 Curl -> 1x MES Relief Bounce** | `88` | `65.9%` | **`1.39`** | `+2.6%` | `+47.0%` | `16.9%` | `0.33` | `8.2d` | `$308` |
| **B2: VIX>=28 Curl -> 1x MES Relief Bounce** | `56` | `62.5%` | **`1.16`** | `+0.9%` | `+15.2%` | `18.7%` | `0.12` | `7.9d` | `$196` |
