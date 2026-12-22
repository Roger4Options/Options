# VIX Panic Spike Mean-Reversion (`VIX Curl`) Plan (`2026-12-21`)

*Generated: `2026-12-22T12:02:20` | Account: **`$20,000`** | Trigger: `^VIX 5d Peak >= 25` + Curl Down (`-5%` B1 / `-6%` B2)*

> **Portfolio Role:** TimeFlies stands down when `^VIX > 25%`. VIX Panic Curl turns **ON** during those exact high-IV post-panic windows to harvest IV crush via defined-risk `XSP` Bull Put Spreads (`B1`) or a `1x MES` relief bounce (`B2`).

---

## 1. Live Regime & VIX Curl Monitor

| Metric | Live Reading | Threshold / Rule |
| :--- | :---: | :--- |
| **SPY / XSP Spot** | `731.48` | Underlying reference for `XSP` / `MES` |
| **`^VIX` Close** | **`17.00`** | Panic handover activates when `>= 25.0` |
| **`^VIX` 5-Day Peak** | **`25.40`** | Must reach `>= 25` within prior 5 sessions |
| **Curl Off 5d Peak** | **`+33.07%`** | Need `>= +5.0%` drop (B1) / `>= +6.0%` drop (B2) |
| **TimeFlies Handover** | **`ACTIVE (High-IV)`** | VIX Curl only fires during post-spike exhaustion |

---

## 2. Live Variant Tickets

| Variant | Status | Execution Ticket / Action |
| :--- | :---: | :--- |
| **`B1` (`XSP` 10pt Put Spread — Primary)** | **`ENTER_B1_XSP`** | SELL 4x XSP 2027-01-22 (32 DTE) -710P / +700P | Est Credit ~$1.85 | BPR ~$3,260 | TP 50% (~$0.93) | SL 2x | Exit 10 DTE |
| **`B2` (`1x MES` Relief Bounce)** | **`ENTER_B2_MES`** | BUY 1x MES @ ~7,314.8 | Hard SL ~7,014.7 (Risk ~$1,500) | Exit when VIX <= 13.60 (-20%) or 15d |

---

## 3. 15-Year Backtest Context (Net of Commissions & Slippage)

| Variant | Trades | Win Rate | Profit Factor | Net CAGR | Total Ret | Max DD | Sharpe | Avg Hold | 15y Costs |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **B1: VIX>=25 Curl -> XSP 10pt Put Spread** | `104` | `85.6%` | **`1.54`** | `+5.0%` | `+107.2%` | `22.0%` | `0.4` | `6.4d` | `$17,357` |
| **B1: VIX>=28 Curl -> XSP 10pt Put Spread** | `60` | `81.7%` | **`1.18`** | `+1.2%` | `+20.3%` | `20.9%` | `0.12` | `7.0d` | `$7,390` |
| **B2: VIX>=25 Curl -> 1x MES Relief Bounce** | `90` | `66.7%` | **`1.44`** | `+2.9%` | `+53.1%` | `20.6%` | `0.36` | `8.1d` | `$315` |
| **B2: VIX>=28 Curl -> 1x MES Relief Bounce** | `56` | `62.5%` | **`1.12`** | `+0.8%` | `+12.3%` | `22.8%` | `0.1` | `7.9d` | `$196` |
