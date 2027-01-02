# How to Read `barbell_live_action_plan.md` (Unified Operator's Guide)

This guide explains every section, column, risk guardrail, and execution rule in [`reports/barbell_live_action_plan.md`](../../reports/barbell_live_action_plan.md) — your single grouped weekly action plan combining **Sleeve 1 (Simon Black TimeFlies — weekly theta income)** and **Sleeve 2 (JDB `@JDB_trading` — multi-week directional convexity via EU vertical spreads and/or CME Micro/E-Mini futures)**.

---

## Quick 5-Minute Weekly Routine (EU Trader)

### Step 0: Refresh & Generate Your Plan (1-Line Profile Commands)

Pick the preset from [`config/profiles.json`](../../config/profiles.json) matching your account size:

> **Small-Account Profile Rule (`<= $35,000`):** The default `small_20k` profile now runs **`JDB ONLY`** (`$20k` 100% JDB + HAA Collateral + event sleeves; TimeFlies OFF, `1R = $600`, `Max Risk = $2,000`). **Barbell (TimeFlies + JDB)** remains opt-in for small accounts (`<= $35,000`) via `small_20k_rut` or `small_20k_original`. Accounts above `$35,000` automatically route via `python run.py plan --profile ...` to **pure JDB** (`jdb_original_100k`, `jdb_original_200k`, or `jdb_mes_200k`) unless `--force-barbell` is explicitly passed.

```powershell
# Default Small EU Account ($20k): Pure JDB (TimeFlies OFF; writes reports/jdb_20k_live_action_plan.md)
python run.py plan --profile small_20k --refresh-cache

# Opt-In Small EU Account Barbell ($20k) preferring 1x ^RUT inside $3k cash sleeve (~$1,682 BP + $1,318 buffer)
python run.py plan --profile small_20k_rut --refresh-cache

# Opt-In Small Account Barbell ($20k) using Original @JDB_trading instruments ($3k TF <= $1k BP -> 1x XSP + $17k JDB)
python run.py plan --profile small_20k_original --refresh-cache

# Larger Accounts (> $35k) automatically skip Barbell and run Pure JDB:
python run.py plan --profile jdb_original_100k --refresh-cache
python run.py plan --profile jdb_original_200k --refresh-cache
python run.py plan --profile jdb_mes_200k --refresh-cache

# Optional: Log any live trade you open so future runs deduct used risk & flag held tickers / full sectors
python run.py positions add --sleeve jdb --symbol IWM --category US_Indices --instrument cme_micro_future --direction short --qty 1 --bp 900 --risk 467
```

### Weekly Cadence (2 Checkpoints Only)
1. **Thursday Late Session (`20:00–21:45 CET`) — Sleeve 1 (TimeFlies):** Read **Sections 1, 2, and 4**. If a candidate is `ENTER_PRIMARY` and fits your target Buying Power, enter **Combo A + Combo B** via mid-price limit orders and set TP/SL + Wednesday `2 DTE` exit alarms.
2. **Friday Close / Monday Open — Sleeve 2 (JDB):** Read **Sections 2 and 5 (`5A`, `5B`, `5C`)**. Execute valid Tier 1 setups fitting `1R`, place resting alerts/limit orders at Tier 2 `55% Limit` levels (`SL @ 78%`), and monitor Section `5C` developing setups.

---

## Header & Account-Tier Execution Guidance

Example top block:
> *Total Account: `$20,000` = **`$3,000` (`15%`) Simon Black TimeFlies Cash Sleeve** (`~$623` deployed Buying Power + `~$2,377` cash buffer) + **`$17,000` (`85%`) JDB Sleeve (`BOTH` mode)***
>
> **Account-Tier Execution Guidance:** `SMALL ($10k-$35k: prioritize EU vertical spreads; use MES/M2K only when 1x stop <= 1R)`

The advisor automatically classifies your total equity into one of three operational tiers so you know immediately how JDB sizing behaves:

| Account Tier | Total Equity | How Sleeve 1 (TimeFlies) Scales | How Sleeve 2 (JDB) Scales |
| :--- | :---: | :--- | :--- |
| **`SMALL`** | `< $35k` | `1x XSP` (`~$623` BP inside `$3k` cash sleeve) or `1x ^RUT` (`~$1,682` BP if `--timeflies-bp 1700`). | Prioritizes **EU Vertical Option Spreads** (`Bear Put` / `Bull Call`). Only uses CME Micros (`M2K`, `MES`) when `1x` micro stop risk `<= 1R`; blocks oversized futures (`0x MES`) automatically. |
| **`MEDIUM`** | `$35k–$150k` | `1x–2x ^RUT` or `1x ^GSPC` inside `10%–20%` cash sleeve. | Multi-contract **CME Micros** (`MES`, `MNQ`, `M2K`, `MGC`) fit comfortably within `1R` alongside EU vertical spreads for single stocks. |
| **`LARGE`** | `>= $150k` | Multi-lot `^RUT` / `^GSPC` (`2x+` lots with wide cash buffer). | Auto-consolidates `>= 10` micro contracts into **Full E-Minis (`ES`/`NQ`/`RTY`) + micro remainder** and activates JDB's **2/3 Futures ("Cake") + 1/3 Options ("Cherry")** split. |

---

## Section 1 — Capital Split & Unified Risk Budget

This table is your **portfolio risk firewall**. Pay close attention to the distinction between **Cash Sleeve Reserved** and **Deployed Buying Power**:

| Column | What It Means | Why It Matters |
| :--- | :--- | :--- |
| **`Cash Sleeve Reserved`** | Total account cash ring-fenced for each strategy (e.g., `$3,000` for TimeFlies + `$17,000` for JDB). | Prevents losses or margin spikes in one sleeve from stealing capital from the other. |
| **`Deployed Buying Power`** | Actual broker margin / debit deployed in live positions (e.g., `~$623` on `1x XSP` inside the `$3,000` TimeFlies cash sleeve; up to `$1,700` = `10%` of JDB sleeve). | Keeping TimeFlies deployed BP at `~20%–55%` of its cash sleeve ensures you are never forced out by intraday margin expansion. |
| **`Cash Buffer`** | Idle reserve cash inside each sleeve (`$2,377` for TimeFlies; `$15,300` for JDB). | Absorbs consecutive stops, supports optional TimeFlies downside adjustment calendars, and eliminates margin-call risk. |
| **`Risk / Stop`** | Exact dollar risk per unit: `-18%` of deployed BP on TimeFlies (`-$112` on `XSP` = `-0.56%` of total equity) and `1R` per JDB trade (`$510` = `2.55%` of total equity). | Guarantees **JDB's "No Big Loss"** invariant across the entire portfolio. |
| **`Max Sleeve Risk`** | Hard worst-case ceiling if every open trade stopped simultaneously (`$1,812` = `9.1%` of total `$20,000`). | Keep combined max risk **`<= 10%–12%`** of total account equity. |

### Section 1B — Live Open Positions & Remaining Risk Capacity (`data/positions.json`)

Whenever you have live trades recorded in `data/positions.json` (gitignored personal ledger; see [`config/positions.example.json`](../../config/positions.example.json)), the advisor automatically renders **Section 1B** right below the Capital Split table:
* **Deducts used risk & BP:** Shows remaining TimeFlies BP target, remaining cash sleeve, and **Remaining JDB Open-Risk Capacity** (`OK`, `NEAR_OR_AT_CAP`, or `OVER_CAP`).
* **Auto-flags conflicts in Section 5:** Any JDB ticker you already hold is marked **`[ALREADY_HELD]`**, and any setup in a sector already at `2/2` open positions is marked **`[SECTOR_FULL(2/2)]`** so you never accidentally double-size or break sector caps.
* **Manage via 1-line CLI:** `python run.py positions list` · `python run.py positions add ...` · `python run.py positions close --id <ID> --pnl <USD>`.

---

## Section 2 — Combined Macro Trend & Volatility Posture

Shows how the two sleeves complement each other in today's market regime:

| Market Regime | Sleeve 1 (TimeFlies Vol Posture) | Sleeve 2 (JDB Trend Posture) | Combined Barbell Behavior |
| :--- | :--- | :--- | :--- |
| **Calm Bull Trend** (`QQQ > W-EMA20`, `IV < 20%`) | **`ACTIVE`** — harvests steady weekly theta (`+10%` BP/wk). | **`LONG-ONLY BIAS`** — shorts blocked; selective `C3` lower-BB / `C1` breakouts only. | TimeFlies pays the bills while JDB stays patient. |
| **Early Breakdown / Chop** (`QQQ < W-EMA20`, `IV 20%–30%`) | **`ACTIVE` (watch VRP)** — still harvests theta if `IV <= Cap` (`<= 30%` `RUT`, `<= 25%` `XSP`/`SPX`). | **`SHORTS ACTIVE`** — Tier 2 `C2` bounce shorts & `C3`/`C4` tops fire. | **Sweet spot:** both sleeves work simultaneously with low correlation. |
| **Panic Crash / Vol Spike** (`IV > 30%`) | **`STAND_DOWN_HIGH_IV`** — automatically moves to 100% cash. | **Max Convexity** — open JDB shorts / Bear Put Spreads pay `3x–9x`. | TimeFlies dodges crash gamma while JDB prints right-tail profits. |

* **Watchlist Breadth (`% > W-EMA20` vs. `% > W-MA200`, `Semis < W-EMA20`):** When short-term breadth (`> EMA20`) is weak (`< 30%`) while long-term breadth (`> MA200`) is still high (`> 70%`), there is wide "air pocket" room down to `MA200` for JDB shorts.

---

## Section 3 — 12-Year Historical Barbell Context (`2015–2026`)

Simulates your **exact capital split** (`$3k` TimeFlies + `$17k` JDB) over 12 years of real historical data:

* **`Yearly Corr`:** Low correlation (`~0.0` to `+0.25`) confirms the two strategies actually diversify each other across calendar years.
* **Important `XSP` vs. `^RUT` Insight on Small Accounts:**
  * With strict `--timeflies-bp 1000`, the advisor selects **`1x XSP`** (`~$623` BP). Because `XSP` is `1/10th` the size of `SPX`, even small combo slippage (`$4`/side) eats a high percentage of its `+$62` weekly profit target — which is why `XSP` shows negative 12y historical PnL under conservative slippage unless you get ultra-tight fills (`<= $2`/side).
  * If you want the **historically profitable index** (`^RUT`, `PF 1.38+`) while keeping the **exact same `$3,000` cash sleeve**, pass `--timeflies-bp 1700` — that deploys `1x ^RUT` (`~$1,682` BP) with `$1,318` cash buffer still left untouched inside your `$3,000` sleeve.

---

## Section 4 — Sleeve 1: Simon Black TimeFlies Ticket

### Candidate Table
* **`Fits ~$X BP / $Y Sleeve?`:** Marks `YES` only when `1x` lot Buying Power fits within your `--timeflies-bp` budget (with a small tolerance) and leaves cash buffer inside your `--timeflies-capital` sleeve. Symbols exceeding your BP target show `NO (1-lot BP $...)` and `TOO_LARGE_FOR_ACCOUNT`.
* **`Verdict`:** Trade **`ENTER_PRIMARY`** (or `ENTER_ALTERNATIVE`). Never trade **`SKIP_FEE_DRAG`** (e.g., `IWM`, where commissions/slippage consume `> 40%` of profit) or **`STAND_DOWN_HIGH_IV`** (`IV > Cap`).
* **`VRP` (`IV - 20d RVol`):** **Hard stand-down guard (`require_positive_vrp = True`)** — only trade when `VRP >= 0` (prefer `+2` to `+6` pts, e.g., `^RUT +4.6`). Negative VRP triggers **`STAND_DOWN_NEG_VRP`** (DO NOT ENTER).

### Active Ticket & `2-DTE` Payoff Curve
* **Expirations:** `Front` (~7–11 DTE) and `Back` (`Front + 7d`). **OCC holiday-safe snapping:** the advisor automatically rolls Friday holiday expirations (e.g., Good Friday, `Dec 25`) backward to the prior open U.S. trading day (`previous_us_trading_day`).
* **Enter as 2 Separate Combo Limit Orders (never market orders):**
  * **Combo A (`Put Diagonal`):** 2-leg calendar/diagonal debit limit order near mid.
  * **Combo B (`Call BWB`):** 3-leg butterfly credit limit order near mid.
* **Exit Rules:** Close the entire 5-leg structure at **`+10%` of deployed BP** (profit target), **`-18%` of deployed BP** (hard stop), or **Wednesday close (`2 DTE`)** regardless of PnL to avoid Thursday/Friday gamma risk.
* **`2-DTE` Payoff Table:** Verify in **OptionStrat** or **IBKR Risk Navigator** that downside breakeven sits around `-4.5%` to `-6%` and upside breakeven around `+1.5%` to `+2%`.

*(For deeper TimeFlies mechanics and adjustment triggers, see [`docs/guides/how_to_read_timeflies_action_plan.md`](./how_to_read_timeflies_action_plan.md).)*

---

## Section 5 — Sleeve 2: JDB Execution Plan (`5A`, `5B`, `5C`)

Section 5 is organized into three strict action buckets:
* **`5A. Tier 1 — Actionable Now`:** Freshly triggered Weekly/Monthly signals (last 2–4 bars) still valid above/below their stop. Watch `Close (vs Entry)` — avoid chasing moves already drifted `> 4%` toward target (like `SPY -3.9%` whose `Live R/R` compressed to `2.85x`) or adverse knife-catches (`NVDA -16.3%` while `10/11` semis are below `EMA20`). If a ticker triggers on both `M` and `W` (e.g., `FXI`), **take ONE unified position** — never double-size.
* **`5B. Tier 2 — Armed C2 55% Limit Shorts`:** **Do NOT enter at market today.** Place resting price alerts or limit orders at **`55% Limit`** and enter *only* if price bounces up into that zone. If price makes a new lower low before bouncing, re-run the advisor next week so the `55%` and `78% SL` levels recalculate.
* **`5C. Possible Setups Right Now`:** Developing setups (`NEAR_LOWER_BB_LONG`, `NEAR_FLAT_UPPER_BB_SHORT`, `APPROACHING_C1_LONG`, `NEAR_RR_ARMED_C2`, `DEFERRED_BY_SECTOR_CAP`). Read the **`What to Wait For`** column — do not jump early before the stated candle confirmation.

### How to Read the Execution Columns (`options` vs. `mes` vs. `both`)

Depending on `--jdb-instrument`, the right two columns show your exact EU-tradable vehicle and `1R` sizing:

| What You See in the Table | What It Means & What To Do |
| :--- | :--- |
| **`Buy 32C / Sell 50C (~180d)` *(Opts only)* · `9.1x` (`2x contracts, max loss $356`)** | Clean defined-risk EU Vertical Debit Spread fitting inside `1R`. Enter as a 2-leg combo limit order near mid; max loss is strictly capped at debit paid (no short stock, no margin call). |
| **`1x min contract costs $1,947 (>1R=$510; narrow width or use 1x)`** | High-priced ticker where a wide JDB spread exceeds `1R` for 1 contract. Either **narrow the spread width** in your broker (e.g., `$20–$30` wide instead of `$80–$110` wide) so `1x` debit `<= 1R`, or skip it for a lower-priced ETF (`IWM`, `FXI`, `EWN`, `EWG`, `XLE`, `TLT`). |
| **`CME M2K` · `SELL 1x M2K (risk $467, margin $900 = 5.3% sleeve) · E~2,804 SL~2,897 T~2,200 (6.5x)`** | **CME Micro Future fits `1R` cleanly!** 100% EU-tradable long & short with zero theta decay, zero put-skew drag, and full `6.5x` linear R/R. Always place a hard **GTC Stop-Loss** at `SL` immediately on entry. |
| **`CME MES` · `SELL 0x MES (1x stop risk $2,367 > 1R=$510 -> use EU Option Spread instead)`** | **Small-Account Safety Lock triggered!** A single `MES` contract has a `$2,367` weekly stop — `4.6x` larger than your `$510` `1R`. Do **not** override this with `1x MES`; use the listed **EU Vertical Option Spread** (narrowed to `<= $510`) instead. |
| **`SELL 1x ES + 5x MES (...) · Cake+Cherry option: 10x MES + $5,000 in OTM option spread/ladder`** | **Large-Account Auto-Scaling:** Once `>= 10` micros fit `1R`, the advisor upgrades to Full E-Mini (`ES`/`NQ`/`RTY`) + micro remainder for lower commissions, and prints JDB's **2/3 Futures (Cake) + 1/3 Options (Cherry)** split. |

*(For deeper JDB component definitions and live option-quote auditing, see [`docs/guides/how_to_read_jdb_action_plan.md`](./how_to_read_jdb_action_plan.md).)*

---

## Section 6 — Pre-Trade EU Execution Checklist

Before sending any order from `barbell_live_action_plan.md`:

- [ ] **1. TimeFlies IV & BP Check (Thursday):** Is `RVX <= 30%` (or `VIX <= 25%`), is `Deployed BP` inside your target, and did you confirm Friday vs. Thursday holiday expirations in IBKR?
- [ ] **2. TimeFlies Exits Set:** `+10%` BP take-profit, `-18%` BP stop alert, and Wednesday `2 DTE` calendar alarm active?
- [ ] **3. JDB Regime & Sector Cap:** Are shorts allowed in Section 2 (`DEFENSIVE`)? Are you staying `<= 2` active trades per sector category and avoiding duplicate `W` + `M` sizing on the same ticker?
- [ ] **4. JDB Instrument Discipline:**
  - If using **CME Micro/E-Mini Futures (`MES`/`MNQ`/`M2K`/`MYM`/`MGC` or any of the 17 direct `=F` contracts in `cme_futures.json`)**: Does `1x` stop risk fit `<= 1R` (never override a `0x` warning!), is margin `<= 30%` of JDB sleeve, and is your **hard GTC stop-loss** attached immediately?
  - If using **EU Vertical Option Spreads**: Did you check live broker Bid/Ask with `python run.py options-check --mode spread --fill ask` (half-spread `< 5%`, combo limit order near midpoint)?
- [ ] **5. Total Portfolio Cap:** Is combined open risk across Sleeve 1 + Sleeve 2 strictly `<=` the **TOTAL `Max Sleeve Risk`** row in Section 1?
