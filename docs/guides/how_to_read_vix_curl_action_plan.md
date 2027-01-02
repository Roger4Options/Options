# How to Read the VIX Panic Curl (`VIX Curl`) Action Plan

*Applies to `reports/vix_curl_action_plan.md`, generated via `python run.py vix-curl --account 20000` (and the live **VIX Panic Curl** card with 30-day `^VIX` SVG chart and **Log B1 / B2** buttons in the Web Desk **Today** tab).*

## 1. Quick Daily Routine (When `^VIX` Spikes Above 25)
1. Run `python run.py vix-curl --account 20000 --refresh-cache --no-backtest`.
2. Check **Section 1 (Live Regime & VIX Curl Monitor)**:
   - **`STAND_DOWN_CALM`**: `^VIX` 5-day peak is `< 25`. Markets are calm — keep VIX Curl flat (if using an opt-in Barbell profile, TimeFlies handles calm weeks).
   - **`ARMED_WAIT_CURL`**: `^VIX` has spiked `>= 25` (panic is active; opt-in TimeFlies stands down). **Do not enter yet** — wait for `^VIX` to close down at least `-5%` (`B1`) or `-6%` (`B2`) off its 5-day peak.
   - **`ENTER_B1_XSP` / `ENTER_B2_MES`**: Panic exhaustion confirmed! Review the exact ticket in **Section 2 (Live Variant Tickets)**.
   - **Prolonged-Bear Guard (`>= 63` sessions off `SPY` 126-day high):** Distinguishes acute bull-market panics from grinding multi-month bear markets (like `2022`). When `SPY` has gone `>= 63` trading days without hitting a 126-day high, **`B1` automatically scales down to `0.5×` BPR** and **`B2` stands down (`STAND_DOWN_PROLONGED_BEAR`)** — improving 15-year Profit Factor (`B1`: `1.49 → 1.68`, `B2`: `1.43 → 1.64`) and lowering drawdown.

## 2. Reading Section 2 (Live Variant Tickets)
- **`B1` (`XSP` 10-pt Bull Put Spread — Primary):**
  - Example: `SELL 4x XSP 2027-01-15 (28 DTE) -693P / +683P | Est Credit ~$1.73 | BPR ~$3,308 | TP 50% (~$0.86) | SL 2x | Exit 10 DTE`.
  - Route as a single IBKR Combo limit order. Immediately place a GTC closing order at **50% of your filled credit**.
  - Cut the spread if unrealized loss hits **2× initial credit** or if **10 DTE** is reached.
- **`B2` (`1x MES` Relief Bounce — Low-Fee Futures Alternative):**
  - Buy `1x MES`, attach the hard `-2.5×ATR(14)` stop immediately, and exit when `^VIX` drops `-20%` below entry or after `15` trading days.
