# Connors `RSI(2) + IBS` — Validation Report (`mean_reversion`)

## 1. Validation Summary
| Check | Result | Notes |
| :--- | :---: | :--- |
| **Strict Causality (Zero Lookahead)** | **PASS** | `SMA200`, `SMA5`, `RSI(2)`, `IBS`, and `ATR(14)` are computed strictly up to bar `i`; entries evaluate close of bar `i` and exits evaluate from bar `i+1`. |
| **Cross-Asset Consistency** | **PASS** | All **5 out of 5** uncorrelated/broad CME Micros (`MES`, `MYM`, `MGC`, `MNQ`, `M2K`) achieve Profit Factor **`1.74–2.39`** and Win Rate **`65.9%–76.9%`** with identical parameters (no per-ticker curve fitting). |
| **Small-Account Cost Realism** | **PASS** | Net of `$2.50` RT commission + 2-tick slippage, total 15y costs are `$233–$714` (`< 4%` of edge). |
| **Drawdown & Tail Control** | **PASS** | Every single instrument kept 15-year Max DD under **`7.4%`** on a `$20,000` account with `-3.0×ATR(14)` hard stops. |
| **Automated Unit Tests** | **PASS** | Verified in `tests/test_mean_reversion.py` (`test_bull_dip_triggers_enter_long`, `test_bear_trend_stands_down`, `test_scanner_backtest_and_markdown_render`). |

## 2. Live Execution Checklist Before Placing an Order
1. Confirm `Status == ENTER_LONG` (never override `STAND_DOWN_BEAR`).
2. Avoid stacking >2 correlated equity index micros (`MES`, `MNQ`, `M2K`, `MYM`) on the exact same washout day — pick the cleanest signal (`MES` or `MYM` first) or pair 1 equity index with `MGC` (gold).
3. Place the `-3.0×ATR(14)` stop-loss order as a bracket immediately after fill.
4. Close at the market close on the first day `Close > Yesterday's High`, `Close > SMA(5)`, `RSI(2) > 70`, or Day 7.
