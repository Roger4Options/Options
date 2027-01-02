# Connors `RSI(2) + IBS` Mean-Reversion Strategy Report

## 1. Executive Summary
- **Core Edge:** Short-term equity index mean reversion inside a confirmed primary bull trend (`Close > SMA200`). When institutional flows or headline shocks force 2 consecutive heavy down days that close near the bottom of the daily range (`RSI(2) < 10` AND `IBS < 0.25`), liquidity providers step in and snap price back toward the 5-day mean within `2–4` trading days.
- **Why CME Micro Futures (`MES`, `MNQ`, `M2K`, `MYM`, `MGC`):** For a `$20,000` EU trader, 1-leg CME Micro Futures eliminate the two silent killers of small-account options trading: wide multi-leg bid/ask spreads and per-contract IBKR commission drag (`$2.50` round-trip vs. `$6–$10` per multi-leg spread).
- **Portfolio Synergy:** Each underlying is in the market only **`~6.5%` of trading days** (`2.7–3.2` day average hold). It deploys idle cash sitting inside a `$20k` JDB + HAA Collateral account without tying up long-term buying power.

## 2. Universe & Instrument Mapping
| ETF Signal Source | CME Micro Future | Multiplier | Est. Initial Margin (`CME_FUTURES_SPECS`) | 15y Net Profit Factor *(Gap-Safe Stops)* |
| :--- | :---: | :---: | :---: | :---: |
| **`SPY`** | **`MES`** | `$5 / pt` | **`$1,500`** | **`2.36`** |
| **`DIA`** | **`MYM`** | `$0.50 / pt` | **`$1,100`** | **`2.27`** |
| **`GLD`** | **`MGC`** | `$10 / oz` | **`$1,200`** | **`1.95`** |
| **`IWM`** | **`M2K`** | `$5 / pt` | **`$900`** | **`1.71`** |
| **`QQQ`** | **`MNQ`** | `$2 / pt` | **`$2,100`** | **`1.42`** |

## 3. Core Rules at a Glance
1. **Regime Filter (Hard Guard):** `Close > SMA200` (Daily) or `W-Close > W-SMA50` (Weekly). Never buy dips in a bear market (`STAND_DOWN_BEAR`).
2. **Entry Trigger:** `RSI(2) < 10` AND `IBS < 0.25` (Daily); `W-RSI(2) < 15` AND `W-IBS < 0.30` (Weekly).
3. **Protective Hard Stop:** `Entry - 3.0 × ATR(14)` placed immediately upon entry.
4. **Profit / Time Exit:** Exit on the **first** of:
   - `Close > Previous Day's High`
   - `Close > SMA(5)`
   - `RSI(2) > 70`
   - `7` trading days held (`4` weeks on Weekly)
   - Hard stop touched intrabar (`Low <= Stop`).
