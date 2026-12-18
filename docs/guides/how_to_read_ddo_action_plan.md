# How to Read the Data Driven Options (`DDO`) Weekly Action Plan

*Applies to `reports/ddo_weekly_action_plan.md`, generated via `python run.py ddo --symbol ^GSPC --account 20000`.*

## 1. Weekly Routine (Once Per Week)
1. Run `python run.py ddo --account 20000` (defaults to `XSP` `5-pt` step for `$20k`, or pass `--account 100000` for `SPX`).
2. Check **Regime & VRP Guards** at the top of the report:
   - **`VRP < 0` (Hard Guard):** Stand down for the week — implied volatility is cheaper than 20-day realized volatility.
   - **`Close < SMA200`:** Bearish macro filter active; avoid adding naked directional put-selling risk.
   - **Fee-to-Target Drag Warning:** If flagged (`> 15%`), skip that 4-leg structure on a `$20k` account and stick to **`DDO_CPS`** (2-leg Credit Put Spread).

## 2. Reading the Strategy Tickets
- **`DDO_CPS` (45 DTE Credit Put Spread):** Best fit for `$20k` (`XSP`). Route as a single combo limit order, place GTC take-profit at `50%` credit, stop at `2×` credit, and close by `14 DTE`.
- **`DDO_BWBF` / `DDO_1122`:** Best reserved for larger accounts (`$50k–$100k+`) where multi-leg commissions represent `< 5%` of target profit.
