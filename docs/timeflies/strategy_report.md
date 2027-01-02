# Simon Black (`Plenitude Trading`) — "TimeFlies" Option Strategy Report

*Compiled from public interviews and strategy breakdowns of Simon Black (Plenitude Trading, Theta Profits, High Noon Trader).*

> **Options Lab Profile Status:** On the default `$20,000` profile (`small_20k` in `config/profiles.json`), **TimeFlies is disabled (`jdb_only`)** due to live small-account fee/spread drag and execution complexity on `XSP`/`^RUT`; it remains available via opt-in Barbell profiles (`small_20k_rut`, `small_20k_original`) or Web UI Settings.

---

## 1. Executive Summary: What the Strategy Is

The **"TimeFlies" (Time Flies) Spread** is a **short-term, delta-neutral, theta-positive weekly options income strategy** created by **Simon Black** (founder of *Plenitude Trading*, based in New Zealand).

Because Simon sleeps during U.S. market hours, he designed TimeFlies to require **minimal intraday screen time** (typically one check-in per day near the U.S. close) while harvesting rapid weekly time decay (`theta`) inside a wide, balanced **"Perfect Curve" profit tent**.

### Operational Profile
| Dimension | Details |
| :--- | :--- |
| **Primary Underlying** | **`RUT` (Russell 2000 Index)** — cash-settled, European-style index options (no early assignment, favorable margin/capital efficiency vs. `SPX`, and **100% accessible to European traders** with zero short-stock or PRIIPs US-ETF restrictions). Also adaptable to `SPX`, `XSP` (Mini-SPX for smaller accounts), and liquid ETFs (`IWM`, `SPY`). |
| **Core Objective** | Generate modest, repeatable weekly income (**~`+10%`** per cycle on allocated capital) by staying delta-neutral and closing early before expiration-day gamma risk. |
| **Entry Cadence** | Weekly — typically opened on **Thursdays** (late session) using staggered **Front (`7–14 DTE`, commonly `8 DTE`)** and **Back (`14–21 DTE`, commonly `15 DTE`)** weekly expirations. |
| **Risk Profile** | **Defined-risk, high win rate (`70%–85%`), negative/left-tail skew** (many steady small/medium wins; risk occurs on sudden multi-sigma crash or melt-up shocks). *Direct complement to JDB's low-win-rate, right-tail convexity system.* |
| **Capital Allocation** | Conservative **`$3,000` cash allocated per 1-lot on `RUT`** (even though broker initial margin may display only `$600–$1,300`) so the account easily absorbs adverse swings without margin calls. |

---

## 2. Exact 5-Leg Hybrid Architecture ("The Perfect Curve")

Rather than relying on rigid mechanical delta numbers, Simon visually shapes a smooth, flat-topped profit tent (using tools like *OptionStrat*) by combining **two complementary multi-leg structures** around current spot price `S`:

### Leg Group A — Downside Put Diagonal Spread (Below Spot)
* **Sell 1 Front-Expiration Put (`K_ps`, `8 DTE` / `7–14 DTE`):** Placed roughly **`2.2%–2.3%` below spot**.
* **Buy 1 Back-Expiration Put (`K_pl`, `15 DTE` / `14–21 DTE`):** Placed **`+7` days further out** in time and at a **lower strike** (e.g., `~10` points below `K_ps` on `RUT`, ≈ `0.45%–0.50%` lower).
* **Role in the Curve:**
  1. Generates steady **positive theta** on the downside/flat side of the tent.
  2. Creates **positive net vega** (the longer-dated `15 DTE` long put has higher vega than the `8 DTE` short put), so if the market drops sharply and implied volatility spikes, the long back-month put expands in value and cushions the drawdown!

### Leg Group B — Upside Call Broken Wing Butterfly / BWB (Above Spot)
* **All 3 Call Strikes on Front Expiration (`8 DTE` / `7–14 DTE`):**
  * **Buy 1 Lower Call (`K_c1`):** Slightly above spot (e.g., `+0.5%` above `S`).
  * **Sell 2 Body Calls (`K_c2`):** Above `K_c1` by narrow inner wing width `w_in` (e.g., `15` points on `RUT`, ≈ `0.65%–0.70%` of spot).
  * **Buy 1 Upper Protective Call (`K_c3`):** Above `K_c2` by wider broken wing width `w_out` (e.g., `30` points on `RUT`, ≈ `1.3%–1.4%` of spot = `2 × w_in`).
* **Role in the Curve:**
  1. Because the upper wing is wider than the inner wing (`w_out > w_in`), the BWB is typically established for a **net credit** (helping finance the Put Diagonal debit!).
  2. Builds an **upside profit peak centered at `K_c2`** while eliminating naked upside risk (max loss above `K_c3` is strictly capped at `(w_out - w_in) - credit`).
  3. Zero downside risk below `K_c1` (the Call BWB expires worthless and retains its full credit if the market falls).

### Combined "Perfect Curve" Result
* **Flat / Mildly Up (`0%` to `+2%`):** Call BWB body decays rapidly toward max profit while Put Diagonal decays favorably.
* **Mildly Down (`0%` to `-2.5%`):** Price moves right into the Put Diagonal's sweet spot (`K_ps`) + IV uptick lifts the back-month long put + Call BWB retains its full credit.
* **Where Risk Lives:** Fast **>3%–4% crash** (breaks below downside breakeven faster than vega can cushion) OR fast **>3%–4% melt-up** (pushes past the Call BWB broken wing `K_c3` where net short calls lose `(w_out - w_in)`).

---

## 3. Entry, Exit & Risk Management Rules

1. **Weekly Entry:** Open late Thursday (`8 DTE` front / `15 DTE` back, or `14 / 21 DTE` slower variant).
2. **Modest Profit Target (`+10%` of Allocated Capital):** Close the entire 5-leg trade as soon as net PnL reaches **`+10%`** of allocated capital (e.g., `+$300` on `$3,000` per lot on `RUT`). Never get greedy holding for the expiration needle.
3. **Hard Anti-Gamma Time Stop:** Close all open positions **no later than Wednesday night (`2 DTE`) or Thursday morning (`1 DTE`)** before expiration Friday. Holding 5-leg short-gamma structures into 0–1 DTE causes violent, unmanageable PnL swings.
4. **Stop-Loss Discipline:** Enforce a hard loss limit (typically **`-15%` to `-20%` of allocated capital**, e.g., `-$450` to `-$600` per `$3,000` lot) so one outlier shock week cannot erase 6+ winning weeks.
5. **Downside Defense Adjustment:** If an early aggressive selloff threatens the downside breakeven well before exit, Simon utilizes defensive adjustments (such as adding a matching protective **put calendar spread** lower down or rolling legs visually to recenter the curve).

---

## 4. Core Underlying Assumptions of TimeFlies

1. **Realized Volatility Usually Trails Implied Volatility (Volatility Risk Premium / VRP):** Index options (`RUT`, `SPX`) structurally overprice typical 1-week realized moves, allowing short-front-DTE theta sellers to earn a positive risk premium over time.
2. **Front-Month Theta Decays Faster Than Back-Month Theta (`8 DTE` vs. `15 DTE`):** The square-root-of-time decay curve accelerates steeply in the final 10 days, creating a favorable calendar/diagonal decay differential.
3. **Downside Moves Trigger IV Expansion (Negative Spot–Vol Correlation):** Equity index selloffs normally lift `RVX`/`VIX`, allowing the back-month long put (`+vega`) to partially offset directional delta losses on the downside.
4. **Markets Spend Most Weeks Inside `±2.5%` Ranges:** In normal regimes, weekly index ranges stay inside the wide Put-Diagonal + Call-BWB tent long enough to hit `+10%` before Wednesday `2 DTE`.
5. **Early Exit Eliminates Tail Gamma Risk:** Taking `+10%` early and enforcing a strict `2 DTE` time stop removes the worst convexity spikes of expiration day.
6. **Conservative Cash Backing Prevents Forced Liquidation:** Backing each lot with `$3,000` (2–4× minimum broker margin) keeps position size small enough to survive inevitable tail shocks without margin calls.

---

## 5. Strategic Contrast: JDB (`@JDB_trading`) vs. Simon Black (`TimeFlies`)

| Dimension | JDB (`@JDB_trading`) | Simon Black (`TimeFlies`) |
| :--- | :--- | :--- |
| **Edge Source** | Structural higher-TF trend breaks & bubble collapses | Short-term theta decay & Volatility Risk Premium (VRP) |
| **Payoff Skew** | **Right-tail positive skew** (`35%–45%` WR, `+5R..+24R` wins) | **Left-tail income skew** (`70%–85%` WR, steady `+10%` wins, rare `-15%..-30%` losses) |
| **Best Regime** | Big trending moves, crash turning points, melt-ups (`2020`, `2022`, `2023`, `2026`) | Quiet/range-bound or mildly trending weeks (`2017`, `2019`, `2024`) |
| **Worst Regime** | Ultra-low-vol grinding range markets (`2017`) | Sudden violent volatility shocks / multi-sigma weekly gaps (`Mar 2020`, `Aug 2024`, `Apr 2025`) |
| **Portfolio Synergy** | **Natural Barbell Pair:** TimeFlies monetizes the quiet weeks when JDB sits flat/bleeds, while JDB's right-tail shorts/longs monetize the crash/melt-up regimes that hurt TimeFlies! |
