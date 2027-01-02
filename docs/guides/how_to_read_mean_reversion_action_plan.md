# How to Read the Connors `RSI(2) + IBS` Action Plan

*Applies to `reports/rsi2_ibs_action_plan.md`, generated via `python run.py mr --account 20000`.*

## 1. Quick Daily Routine (2 Minutes Near US Close — 21:45 CET)
1. Run `python run.py mr --account 20000 --refresh-cache --no-backtest`.
2. Scan **Section 1 (Daily Scan)** from top to bottom (already sorted by priority):
   - **`ENTER_LONG`**: All 3 conditions passed (`Close > SMA200`, `RSI(2) < 10`, `IBS < 0.25`) and `1+` CME Micro fits within your `3%` risk & `30%` margin cap. Execute the exact ticket (`BUY Qx MES/MYM/MGC/...`) and attach the `-3×ATR` stop immediately.
   - **`ENTER_LONG_USE_SPREAD`**: Signal fired, but 1 Micro's `-3×ATR` stop exceeds **`1.5 × 1R`** (`$900` on `$20k`) or its margin exceeds `30%` of equity. Use a 21-DTE ATM Bull Call Spread capped at `1R` (`$600`) debit instead.
   - **`APPROACHING`**: Pullback is building (`RSI(2) < 25` or `IBS < 0.35`). Put it on your radar for tomorrow's close.
   - **`NEUTRAL`**: Market is extended or mid-range — do nothing.
   - **`STAND_DOWN_BEAR`**: Price is below `SMA200`. **Hard guard — do not buy dips.**

## 2. Section 2 (Weekly Scan)
- Run once on Friday close (`W-Close > W-SMA50`, `W-RSI(2) < 15`, `W-IBS < 0.30`). Captures rarer multi-week swing pullbacks with up to a 4-week hold window.

## 3. Managing an Open Position
Exit at market close on the **first** of:
1. `Close > Previous Day's High`
2. `Close > SMA(5)`
3. `RSI(2) > 70`
4. `7` trading days held (`4` weeks for Weekly)
5. Hard stop (`-3.0×ATR(14)`) hit intraday.
