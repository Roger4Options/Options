# How to Read `timeflies_live_action_plan.md` (Weekly Operator's Guide)

This guide explains how to read and execute [`reports/timeflies_live_action_plan.md`](../../reports/timeflies_live_action_plan.md) every Thursday before the U.S. close in ~5 minutes.

---

## Quick Weekly Routine (Every Thursday Afternoon / Evening CET)

> **Profile Note:** TimeFlies is **disabled by default on `small_20k`** (`jdb_only`). Use an opt-in Barbell profile (`small_20k_rut` or `small_20k_original`) or pass `--account 3000 --max-util 1.0` directly to run TimeFlies.

1. **Refresh & generate this week's plan:**
   ```powershell
   # Standalone TimeFlies plan via opt-in Barbell profile (writes reports/timeflies_live_action_plan.md)
   python run.py timeflies --profile small_20k_rut --refresh-cache

   # Or generate the unified opt-in Barbell plan (TimeFlies + JDB together)
   python run.py barbell --profile small_20k_rut --refresh-cache
   ```
2. **Check Section 1 (Dashboard):** Look for **`ENTER_PRIMARY`** with positive **`VRP`** (`IV > 20d RVol`) and low **`Cost Drag`** (`<= 20%`). If all candidates show `STAND_DOWN_HIGH_IV`, skip the week.
3. **Inspect Section 2 (Ticket #1):** Verify the **5 legs** and **2-DTE Payoff Curve** in **OptionStrat** or **IBKR Risk Navigator**.
4. **Submit as 2 Combo Limit Orders near Midpoint** (Combo A: Put Diagonal + Combo B: Call BWB) — never leg in with market orders.
5. **Set Exits Immediately:** `+10%` profit target, `-18%` stop alert, and a calendar alarm for **Wednesday close (`2 DTE`)** hard gamma exit.

---

## Section 1 — Volatility, VRP & Underlying Ranking Dashboard

| Column | What to Look For |
| :--- | :--- |
| **`Score` & `Verdict`** | **`ENTER_PRIMARY` (`75+`)** = ready to trade; **`ENTER_ALTERNATIVE` (`58–74`)** = backup; **`CAUTION_WATCH`** = elevated drag/score below threshold; **`STAND_DOWN_NEG_VRP`** = negative VRP (hard stand-down); **`STAND_DOWN_HIGH_IV`** = IV above safety cap or in `2-pt` cooldown (skip week); **`SKIP_FEE_DRAG`** = commissions/slippage consume `> 35%` of profit target (e.g., `IWM` at `46%` — never trade!); **`TOO_LARGE_FOR_ACCOUNT`** = 1-lot BP exceeds budget. |
| **`ATM IV (Cap)`** | Current 30d volatility index (`^RVX` for `RUT`, `^VIX` for `SPX`/`XSP`/`SPY`, `^VXN` for `QQQ`) vs. validated safety cap (`<= 30%` on `RUT`/`IWM`/`QQQ`, `<= 25%` on `SPX`/`XSP`/`SPY`), with a **`2-pt` IV cooldown hysteresis** (once breached, waits until IV cools `<= Cap - 2 pts`). |
| **`VRP (IV - RV)`** | **Volatility Risk Premium** = `ATM IV - 20d Realized Vol`. **Positive (`+2` to `+6` pts)** means options are priced richer than actual movement (ideal for TimeFlies, e.g., `^RUT +4.6`). **Negative (`< 0` pts)** triggers the **hard `STAND_DOWN_NEG_VRP` guard** (`require_positive_vrp = True`) — do not enter. |
| **`5d Move`** | Flags violent short-term swings (`>= ±3.5%`). After a sharp selloff, watch out for snap-back rallies testing the Call BWB upside breakeven (`+1.5%` to `+2.0%`). |
| **`Cost Drag (% TP)`** | Round-trip commissions + baseline combo slippage as `%` of your `+10%` profit target. Keep **`<= 20%`** (`SPX 10.6%`, `RUT 17.9%`). |
| **`Lots / Alloc (% Acct)`** | Respects the validated **`<= 30%` account utilization guardrail** (e.g., on `$20,000`: max `2x RUT` = `$6,000` or `1x SPX` = `$6,000`; start with **`1x RUT` (`$3,000`, `15%`)** for your first live cycles!). |

---

## Section 2 — Ready-to-Trade 5-Leg IBKR / OptionStrat Tickets

* **OCC Holiday-Safe Expiry Snapping:** The advisor automatically snaps `Front` and `Back = Front + 7d` expirations to valid OCC U.S. trading days via `previous_us_trading_day()` — if a Friday falls on a U.S. market holiday (such as Christmas `2026-12-25` or Good Friday), the ticket automatically outputs the holiday-adjusted **Thursday expiry (`2026-12-24`)**!
* **2-Combo IBKR Execution (Why Split Into Combo A + Combo B):**
  * **Combo A (`Put Diagonal`):** Enter as a 2-leg calendar/diagonal limit order near mid (typically a **Debit**).
  * **Combo B (`Call BWB`):** Enter as a 3-leg butterfly limit order near mid (typically a **Credit** that offsets part of Combo A's debit).
  * Walk each limit order in `$0.05` steps toward mid; **do not exceed `max_combo_slip_budget_per_side`** (`$20` on `RUT`, `$25` on `SPX`).
* **Reading the Initial Greeks:**
  * **`Theta` (`+$128/day` on `RUT`, `+$279/day` on `SPX`):** Daily time decay working in your favor.
  * **`Vega` (`+$42` / `+$94` per `+1%` IV):** Positive vega cushions downside drops when IV spikes.
  * **`Delta` (`~ -8`):** Slight negative delta offsets the asymmetric upside BWB risk.
* **Reading the `2-DTE` "Perfect Curve" Table:**
  * Shows estimated **net PnL and ROC per lot** across `-4%` to `+4%` spot moves by Wednesday close (`2 DTE`), incorporating realistic IV spikes on down moves and IV crush on up moves.
  * Notice the natural asymmetry: wide downside cushion (`-5%` to `-6.3%` breakeven) vs. tighter upside breakeven (`+1.5%` to `+1.8%`). If you expect an upside snap-back rally, shift the Call BWB strikes up by 1 increment (`+5` pts on `RUT`/`SPX`) in OptionStrat before entering.
* **Downside Defense Trigger:** If spot falls below the short put strike (`K_ps`) early in the cycle (`>= 4 DTE` remaining) without hitting your `-18%` hard stop, you may optionally add the matching protective put calendar at `K_pl` to recenter the downside tent.

---

## Running Both Strategies Together (Opt-In `$20,000` EU Barbell Example)

> *Note:* The default `small_20k` profile now runs **`jdb_only`** (`$20,000` JDB, `1R = $600`, TimeFlies OFF). Use one of the opt-in Barbell profiles below if you explicitly want to run TimeFlies alongside JDB:

* **TimeFlies Sleeve (`$3,000` Cash Sleeve → `<= $1,000`–`$1,700` Deployed Buying Power + Cash Buffer):** Do **not** deploy all `$3,000` into Buying Power! Keep a cash buffer for adjustments/drawdowns:
  * **`--profile small_20k_original`** (`<= $1,000` BP): runs **`1x XSP`** (`~$623` BP, `$2,377` cash buffer) alongside `$17k` JDB (`jdb_original`).
  * **`--profile small_20k_rut`** (`<= $1,700` BP): runs **`1x ^RUT`** (`~$1,682` BP, `~$1,318` cash buffer, stronger historical VRP & lower fee drag) alongside `$17k` JDB (`both`, `1R = $510`).
* **JDB Sleeve (Remaining `$17,000`, `1R = $510` at `3%`):** Directional EU Vertical Spreads and/or CME Micro Futures (`M2K`/`MES`/`MNQ`/`MYM`/`MGC` and `cme_futures.json`) capturing multi-week trends and crash tails.
* **Live Trade Tracking:** Log opened cycles with `python run.py positions add --sleeve timeflies ...` and close them at exit with `python run.py positions close --id ... --pnl ...`.
