# Simon Black "TimeFlies" — Backtest Results & Interpretation Guide

This guide interprets the 12-year (`2014-12-03` → `2026-12-11`, **607 weekly cycles**) historical baseline backtest of Simon Black's 5-leg **TimeFlies** strategy (`options_lab.strategies.timeflies.backtest`), driven by **real historical daily `^RVX` / `^VIX` volatility series**, across `^RUT`, `^GSPC` (`SPX`), `XSP`, `IWM`, and `SPY`.

> **Current Defaults & Profile Status Note:** The baseline tables below were captured prior to adding the `2-pt` IV cooldown hysteresis (`vix_hysteresis_pts = 2.0`, with `require_positive_vrp = True` in the live advisor). On the default `$20k` profile (`small_20k`), **TimeFlies is now disabled (`jdb_only`)**; opt-in Barbell profiles (`small_20k_rut`, `small_20k_original`) remain supported.

*Companion documents:*
* Strategy research & assumptions: [strategy_report.md](./strategy_report.md)
* Formal mathematical & IV-surface spec: [quantitative_spec.md](./quantitative_spec.md)
* Code & tests: [`src/options_lab/strategies/timeflies/backtest.py`](../../src/options_lab/strategies/timeflies/backtest.py) | [`tests/test_timeflies_backtest.py`](../../tests/test_timeflies_backtest.py)

---

## 1. Cross-Symbol Comparison (`12y`, Fixed 1-Lot on `$20,000`, `8/15 DTE`, Baseline Combo Slippage, MTM Max DD)

| Underlying | Lot Capital | Combo Slip / Side | Final Equity (`$20k` start) | Total Return | CAGR | MTM Max DD | WR | PF | Avg ROC / Trade | Worst Trade ROC |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`^GSPC` (`SPX`)** | `$6,000` | `$25` | **`$124,543`** | **`+522.7%`** | **`+16.43%`** | **`15.7%`** | **`74.0%`** | **`1.67`** | **`+2.87%`** | `-55.9%` |
| **`^RUT` (`RUT`)** | `$3,000` | `$20` | **`$69,964`** | **`+249.8%`** | **`+10.98%`** | `29.0%` | **`69.9%`** | **`1.46`** | **`+2.74%`** | `-57.9%` |
| **`^RUT` (`RVX <= 30%`)** | `$3,000` | `$20` | **`$66,744`** | **`+233.7%`** | **`+10.54%`** | **`23.7%`** | **`71.3%`** | **`1.57`** | **`+3.04%`** | `-56.7%` |
| **`SPY`** | `$600` | `$3` | `$32,034` | `+60.2%` | `+4.00%` | `16.1%` | `64.2%` | `1.62` | `+3.31%` | `-56.2%` |
| **`XSP` (Mini-SPX)** | `$600` | `$4` | `$30,474` | `+52.4%` | `+3.57%` | `19.7%` | `64.3%` | `1.50` | `+2.88%` | `-62.3%` |
| **`IWM`** | `$300` | `$3` | `$23,872` | `+19.4%` | `+1.48%` | `19.2%` | `58.6%` | `1.19` | `+2.13%` | `-117.3%` |

### Why Index Size (`SPX` / `RUT`) Dominates `IWM` / `XSP`
A TimeFlies trade uses **6 option contracts across 5 legs = 12 contract fills round-trip every week**:
* On **`RUT`** (`$3,000` lot, `+$300` target) and **`SPX`** (`$6,000` lot, `+$600` target), round-trip exchange commissions (`$13.80`) consume only **`2.3%–4.6%`** of your weekly profit target.
* On **`IWM`** (`$300` lot, `+$30` target) and **`XSP`** (`$600` lot, `+$60` target), fixed commissions (`$7.80–$10.20`) + spread eat **`25%–45%`** of your weekly profit target, compressing `IWM` to weak expectancy (`PF 1.19`, `+1.48%` CAGR, worst trade `-117.3%` — and net negative under harsher slippage).
* **EU Trader Takeaway:** Both **`RUT`** and **`SPX`** are **cash-settled, European-style index options** (zero early assignment, zero stock shorting, zero EU PRIIPs US-ETF restrictions!). On a `$20,000` account, trading **1 fixed lot of `RUT` (`$3,000` = `15%` allocation)** or **1 lot of `SPX` (`$6,000` = `30%` allocation)** is vastly superior to trading `IWM`.

---

## 2. Friction, DTE, Adjustment & VIX Filter Sensitivity (`^RUT`, 12 Years)

| `^RUT` Experiment (`$20,000` Start) | Final Equity | Return | CAGR | Max DD | Trades (Skip) | WR | PF | Avg ROC | Worst ROC |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Zero-Friction Theoretical (1-Lot)** | `$96,202` | `+381.0%` | `+13.96%` | `9.7%` | `607 (0)` | `72.7%` | `1.77` | `+4.18%` | `-56.1%` |
| **Baseline Combo (`$20`/side, 1-Lot)** | `$69,883` | `+249.4%` | `+10.97%` | `29.1%` | `607 (0)` | `69.9%` | `1.46` | `+2.74%` | `-57.9%` |
| **Moderate Combo (`$40`/side, 1-Lot)** | `$46,589` | `+132.9%` | `+7.29%` | `58.6%` | `607 (0)` | `65.6%` | `1.22` | `+1.46%` | `-59.2%` |
| **Harsh / Legging In (`$70`/side, 1-Lot)** | `$1,366` | `-93.2%` | `-20.01%` | `94.3%` | `254 (0)` | `48.8%` | `0.58` | `-2.45%` | `-45.4%` |
| **`14/21 DTE` Slower Cycle (1-Lot)** | `$38,848` | `+94.2%` | `+5.68%` | `21.9%` | `397 (0)` | `66.5%` | `1.22` | `+1.58%` | `-53.1%` |
| **Downside Calendar Adjustment (1-Lot)** | `$70,758` | `+253.8%` | `+11.08%` | `30.5%` | `607 (0)` | `69.5%` | `1.46` | `+2.79%` | `-62.7%` |
| **VIX/RVX Cap `<= 25%` (1-Lot)** | `$54,469` | `+172.3%` | `+8.69%` | `22.8%` | `431 (176)` | `71.0%` | `1.51` | `+2.67%` | `-56.7%` |
| **VIX/RVX Cap `<= 30%` (1-Lot)** | **`$66,686`** | **`+233.4%`** | **`+10.54%`** | **`23.2%`** | `512 (95)` | **`71.3%`** | **`1.57`** | **`+3.04%`** | `-56.7%` |
| **Aggressive Compounding (`50%` Util)** | `$6,565,759` | `+32,729%` | `+61.92%` | **`83.4%`** | `607 (0)` | `69.9%` | `1.79` | `+2.74%` | `-57.9%` |

### Four Critical Interpretation Lessons
1. **Never Leg Into TimeFlies (Combo Slippage Cliff):** The strategy survives `$20–$40`/side combo limit fills (`PF 1.46 → 1.22`), but **breaks down completely around `$55–$70`/side (`PF 0.58`)**. If you leg in/out with market orders across 5 strikes, transaction costs will eat 100% of the theta edge. Always submit as a **combo limit order** (or 2 clean combos: Put Diagonal + Call BWB) near mid-price.
2. **`8/15 DTE` Clearly Outperforms `14/21 DTE`:** Front-month `8 DTE` harvests the steepest part of the theta curve (`PF 1.46`, `AvgROC +2.74%` vs. `PF 1.22`, `+1.58%` for `14/21 DTE`).
3. **`Max IV <= 30%` on `RUT` (`<= 25%` on `XSP`/`SPX`) Is a Clean Risk Upgrade:** Skipping panic weeks raises `RUT` Profit Factor (`1.46 → 1.57`), lifts `AvgROC` (`+2.74% → +3.04%`), and lowers `Max DD` (`29.0% → 23.7%` MTM). Live execution also enforces a `2-pt` IV cooldown hysteresis (`<= Cap - 2 pts`) and hard `VRP >= 0` stand-down.
4. **Do NOT Over-Allocate Capital (`50%` Utilization = `83.4%` Drawdown Risk!):** Look closely at the `Worst Trade ROC` column (`-45%` to `-60%` of lot capital on rare overnight gap shocks where daily close jumps past the `-18%` stop!). Allocating `50%` of equity into compounding TimeFlies lots creates an **unacceptable `83.4%` drawdown**. Keep total TimeFlies allocation strictly **`15%–30%` of account equity** (e.g., `1` lot `RUT` or `1` lot `SPX` on `$20,000`).

---

## 3. Yearly Regime Attribution (`2014–2026`, Fixed 1-Lot Baseline)

| Year | `RUT` (1-Lot = `$3k`) WR / AvgROC / PnL | `SPX` (1-Lot = `$6k`) WR / AvgROC / PnL | Market Context |
| :---: | :---: | :---: | :--- |
| **`2015`** | `78.4%` / `+4.89%` / `+$7,480` | `80.4%` / `+1.88%` / `+$5,753` | Choppy range year — ideal for theta. |
| **`2016`** | `64.7%` / `-1.91%` / `-$2,923` | `82.4%` / `+0.66%` / `+$2,023` | Small-cap whipsaws hurt `RUT`; `SPX` stayed green. |
| **`2017`** | `60.8%` / `-1.92%` / `-$2,937` | `72.5%` / `+1.21%` / `+$3,706` | Ultra-low IV compressed `RUT` credits; `SPX` steady green. |
| **`2018`** | `74.5%` / `+2.57%` / `+$3,939` | `74.5%` / `+0.86%` / `+$2,623` | Positive vega put diagonal cushioned Q4 selloff! |
| **`2019`** | `54.0%` / `-1.47%` / `-$2,206` | `72.0%` / `+1.62%` / `+$4,864` | Fast melt-up weeks tested `RUT` Call BWB upside. |
| **`2020`** | `61.5%` / `-0.34%` / `-$530` | `67.3%` / `+2.72%` / `+$8,485` | **Remarkable resilience:** post-COVID elevated VRP recovered March losses! |
| **`2021`** | `80.4%` / `+7.25%` / `+$11,099` | `78.4%` / `+6.64%` / `+$20,320` | Elevated post-2020 IV + orderly ranges = massive VRP harvest. |
| **`2022`** | `80.4%` / `+10.18%` / `+$15,573` | `70.6%` / `+5.57%` / `+$17,058` | Orderly bear grind + high VIX/RVX = **best `RUT` year!** |
| **`2023`** | `64.7%` / `-1.13%` / `-$1,728` | `70.6%` / `+1.12%` / `+$3,441` | Sharp upside small-cap squeezes tested `RUT` BWB. |
| **`2024`** | `62.0%` / `-1.14%` / `-$1,716` | `72.0%` / `+4.31%` / `+$12,922` | `SPX` thrived (`+$12.9k`); `RUT` suffered sharp rotation spikes. |
| **`2025`** | `77.1%` / `+6.15%` / `+$8,855` | `64.6%` / `+1.12%` / `+$3,231` | High-vol chop rewarded `RUT` theta + vega cushion. |
| **`2026`** | `80.9%` / `+9.99%` / `+$14,092` | `80.9%` / `+6.75%` / `+$19,049` | High IV (`23%–29%`) + choppy distribution = banner year for both! |

* **Key Observation:** `SPX` finished **green in 13 out of 13 calendar years (`2014–2026`)**, whereas `RUT` delivered higher percentage returns during elevated-IV years (`2021`, `2022`, `2025`, `2026`) but experienced multi-year flat/bleeding periods during low-IV years (`2016–2019`, `2023–2024`).

---

## 4. Live TimeFlies Tickets (`as of 2026-12-11` Close)

Generated via `poetry run python -m options_lab.strategies.timeflies.backtest --symbol ^RUT --propose-now`:

### Flagship Ticket — `^RUT` (1 Lot, `$3,000` Allocated Capital)
* **Spot / IV:** `2646.16` | `RVX = 29.06%` *(inside `<= 30%` filter, elevated VRP — strong theta `+$111/day` and positive vega `+$39.51/1%IV`)*
* **Targets & Risk:** Profit Target **`+$300`** (`+10%`) | Hard Stop **`-$540`** (`-18%`) | Hard Exit Date: **`2026-12-17`** (`2 DTE`)
* **Est Net Debit / Lot:** `+$621.44` | **Est 2-DTE Breakevens:** Down `2481` (`-6.2%`) / Up `2699` (`+2.0%`)
* **Initial Greeks:** `Delta -7.24` | `Gamma -0.092` | `Theta +$111.24/day` | `Vega +$39.51/1%IV`
* **5 Legs:**
  * `-1x 2026-12-19 2585 PUT` (Short Front Put) | `+1x 2026-12-26 2575 PUT` (Long Back Put)
  * `+1x 2026-12-19 2660 CALL` | `-2x 2026-12-19 2680 CALL` | `+1x 2026-12-19 2720 CALL`

### Small-Account EU Learning Ticket — `XSP` (1 Lot, `$600` Allocated Capital)
* **Spot / IV:** `706.62` | `VIX = 23.25%` *(note: slightly above `22%` tight VIX cap, inside `25%` cap)*
* **Targets & Risk:** Profit Target **`+$60`** | Hard Stop **`-$108`** | Hard Exit Date: **`2026-12-17`**
* **Est Net Debit / Lot:** `+$99.91` | **Est 2-DTE Breakevens:** Down `671` (`-5.0%`) / Up `719` (`+1.8%`)
* **5 Legs:**
  * `-1x 2026-12-19 691 PUT` | `+1x 2026-12-26 688 PUT`
  * `+1x 2026-12-19 710 CALL` | `-2x 2026-12-19 715 CALL` | `+1x 2026-12-19 725 CALL`

---

## 5. Combining JDB (`@JDB_trading`) + Simon Black (`TimeFlies`) in One EU Account *(Opt-In Barbell)*

> **Default `$20k` Note:** The default `small_20k` profile disables TimeFlies (`jdb_only`, `$20k` 100% JDB + HAA Collateral + event sleeves). If you opt into Barbell (`small_20k_rut` / `small_20k_original`), the two sleeves pair as follows:

* **Opt-In Barbell Allocation Example (`small_20k_rut`, `$20,000` EU Account):**
  * **TimeFlies Cash Sleeve (`$3,000` cash → `<= $1,700` BP):** `1` fixed lot of **TimeFlies** on `^RUT` entered Thursdays (`RVX <= 30%`, `VRP >= 0`, `2-pt` cooldown), exiting at `+10%`, `-18%`, or Wednesday `2 DTE`.
  * **JDB Sleeve (Remaining `$17,000`, `1R = $510` at `3%`):** Directional EU Vertical Option Spreads and/or CME Micro Futures capturing multi-week trends and crash tails (`+3x` to `+9x`).

---

## 6. Modeling Caveats Before Going Live

1. **Synthetic IV Surface vs. Historical OPRA Chains:** Real daily `^RVX`/`^VIX` captures real crash volatility expansion, but exact strike-by-strike smile curvature (`K_c3` vs `K_pl`) can differ from Black-Scholes skew assumptions. Always verify the live payoff curve in **OptionStrat** or **IBKR Risk Navigator** before transmitting your combo order.
2. **Upside Gap Vulnerability:** Notice the live ticket's `2-DTE` breakevens are asymmetric (`-6.2%` downside cushion vs. `+2.0%` upside breakeven!). Fast upside short-covering rallies (`+3%` in 2 days) are the #1 threat to the Call BWB broken wing — monitor upside breaches closely or slightly widen `call_lower_otm_pct` when trading in volatile bear-market bounce regimes.
3. **Combo Fill Discipline:** Never chase fills with market orders; walk your combo limit order in `$0.05` increments around mid-price.
