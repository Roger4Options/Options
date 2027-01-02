# How to Read `jdb_live_action_plan.md` (Operator's Guide)

This guide explains every section, column, number, and decision rule in [`reports/jdb_live_action_plan.md`](../../reports/jdb_live_action_plan.md) so you can go from raw scan output to disciplined weekly trade decisions in ~5 minutes.

---

## Quick 5-Minute Weekly Routine

Run the advisor once per week (Friday after market close or Monday before the open) using a preset from [`config/profiles.json`](../../config/profiles.json) or explicit flags:

```powershell
# Pure Original @JDB_trading Strategy ($100k+, NO Barbell): 2/3 Linear Cake Shares + 1/3 K1/K2/K3 OTM Ladder
python run.py plan --profile jdb_original_100k --refresh-cache

# Or customize account size, risk, and execution instrument (options | mes | both | jdb_original)
python run.py jdb --refresh-cache --account 100000 --risk 0.01 --instrument jdb_original --md-out reports/jdb_original_live_action_plan.md
```

Then read `reports/jdb_live_action_plan.md` strictly **top to bottom**:
1. **Header + Section 1 (Macro Regime):** Check whether shorts are allowed (`DEFENSIVE`) or blocked (`BULL TREND`).
2. **Section 2 (Strategy Context):** Confirm your `--risk` setting produces an acceptable historical `Max DD` and `Worst R`.
3. **Section 3 (Tier 1 — Actionable Now):** Evaluate freshly triggered trades that are still near entry and not invalidated.
4. **Section 4 (Tier 2 — Armed Limit Orders):** Set broker price alerts or resting limit orders at the `55% Limit Entry` levels (`SL @ 78%`) — **do not chase below entry**.
5. **Section 5 (Possible Setups Right Now):** Review developing, near-band, near-R/R (`3.0x–4.99x`), and sector-cap deferred setups that are forming right now and may qualify on the next candle or with discretionary review.
6. **Section 6 (Tier 3 — Early Radar):** Add 1–3 approaching charts to your weekend watchlist for next week.

---

## Header Line — Risk & Guardrail Settings

Example line:
> *Generated: `2026-12-12T15:08:33` | Account: `$20,000` | Risk/Trade: `5.0%` (`$1,000`) | Sector Cap: `Max 2/Category` | Short Gate: `QQQ < Weekly EMA20`*

| Field | What It Controls | Important Interaction to Watch |
| :--- | :--- | :--- |
| **`Account` & `Risk/Trade`** | Defines `1R = Account × Risk/Trade` (e.g., `$20,000 × 5% = $1,000`, or `$20,000 × 1% = $200`). | Every position size in Sections 3 & 4 is scaled to this exact dollar risk (`1R`). |
| **Portfolio Open-Risk Cap (`10%` default)** | Limits total simultaneous open risk to `10%` of equity (`PortfolioConfig.max_open_risk_pct = 0.10`). | At **`1%` risk/trade**, you can hold up to **10** concurrent trades. At **`5%` risk/trade**, you can only hold **2** concurrent trades (`2 × 5% = 10%`) — which is why raising `--risk` from `1%` to `5%` cuts backtest trade count and raises `Max DD` (`31%–40%`). |
| **Notional Cap (`50%` per trade)** | Caps any single linear stock/ETF position at `50%` of account equity (`$10,000` on a `$20,000` account) so tight stops never create dangerous margin leverage. | Whenever `Linear Shares` and `Cake Shares` show the **same number** (e.g., `FXI: 317.9 sh` = `$10,000`), the 50% notional cap is active and your actual linear risk is *smaller* than `1R`. |
| **`Instrument Mode` (`options` / `mes` / `both` / `jdb_original`)** | Selects execution vehicle: **`jdb_original`** (authentic `@JDB_trading` **2/3 Linear Cake Shares** + **1/3 3-Strike OTM Option Ladder `K1/K2/K3`**, ~12M DTE, staged hand-off & free `K3` runner), EU **Vertical Option Spreads** (`options`), **CME Micro/E-Mini Futures** (`mes`), or **`both`**. | Both larger accounts (`> $35k`, e.g. `jdb_original_100k` / `jdb_original_200k`) and the default `$20k` profile (`small_20k`, `1R = $600`, TimeFlies OFF) run **pure JDB** (`0x MES` auto-redirects oversized futures to EU spreads). Opt-in Barbell profiles (`small_20k_rut` / `small_20k_original`) remain available for `<= $35k`. |
| **`Sector Cap`** | `Max 2/Category` prevents stacking 6 correlated semiconductor or index bets at once. | Only the top 2 highest-scoring setups per category are promoted; extra setups are deferred. |
| **`Short Gate`** | `QQQ < Weekly EMA20` with **`±1.5%` hysteresis deadband** (`short_regime_hysteresis_pct = 0.015`). | Blocks Tier 1 & Tier 2 equity/index short proposals when `QQQ` is above its Weekly `EMA20` (non-index direct CME futures in `cme_futures.json` such as Metals, Energy, FX, Rates, Agri & Crypto are not gated by `QQQ`). |

> **Sizing Tip for `$20,000` Accounts:** JDB expects losing streaks (*"wrong more often than right"*). Keeping `--risk` around **`1.0%–2.0%`** (`$200–$400` per trade) keeps historical Max Drawdown in the `13%–23%` range and avoids hitting the 2-trade open-risk ceiling.

---

## Section 1 — Macro & Leader Regime Dashboard

Read this first before looking at a single ticker.

* **`Regime Verdict`:**
  * **`DEFENSIVE / SHORTS ACTIVE`:** `QQQ` is below its Weekly `EMA20`. Both **Tier 1/2 Shorts** and selective **Longs** are active.
  * **`BULL TREND / LONG-ONLY BIAS`:** `QQQ` is above its Weekly `EMA20`. Mechanical shorts are **suppressed** (avoiding 2017/2024-style bull-market whipsaws); focus on `C3_BB_BULL_LONG` and `C1_MA_BREAK_LONG`.
* **`Watchlist Breadth`:**
  * **`% above Weekly EMA20`:** Short-to-medium-term health. `< 30%` = broad intermediate downtrend; `> 70%` = strong bull tape.
  * **`% above Weekly MA200`:** Long-term structural trend. When `% > EMA20` is low (`24%`) while `% > MA200` is still high (`82%`), the market is in an **early breakdown phase with big air pockets down to `MA200`** — ideal for Component 2 shorts!
  * **`Semiconductors below Weekly EMA20` (`e.g., 10/11`):** Directly tracks JDB's **Leader-First Assumption** (`$SOXX`/semis roll over before broad indices).
* **Benchmark Table (`Realized Vol` column):**
  * **`< 25%` (`SPY 20.7%`, `IWM 21.6%`, `TLT 12.0%`):** Calm enough for clean linear stops or balanced Cake+Cherry.
  * **`25%–40%` (`QQQ 28.3%`, `GLD 28.6%`):** Normal swing volatility; respect `SL` buffers.
  * **`> 45%` (`SOXX 53.9%`):** **High gap-risk regime.** Linear stop-losses can get gapped past; prefer **options-only or vertical spreads** and never chase expensive high-IV puts.

---

## Section 2 — Validated Strategy Context

Shows how your **exact current settings** (`Account`, `Risk`, `Sector Cap`, `Short Gate`) performed over the past **15 years of Weekly data** across all 50 watchlist tickers:

* **`Linear Only`:** Your **conservative floor** (zero option-pricing assumptions — pure stock/ETF/futures execution with `10 bps` slippage).
* **`Stressed Cake+Cherry (15% spread, 1.15x IV)`:** Realistic option-ladder benchmark incorporating harsh bid-ask friction and OTM put skew.
* **What to check:**
  * **`PF` (Profit Factor):** Aim for `>= 1.50` (audited zero-look-ahead 15y Weekly portfolio is `PF 1.67–1.77` Linear / `PF 1.99` Cake+Cherry).
  * **`Max DD`:** Check if you can psychologically tolerate that drawdown before risking real money. If `Max DD` (`31%–40%` at `5%` risk) feels too steep, lower `--risk` to `0.01` or `0.02`.
  * **`Worst R`:** Should stay near `-1.0R` to `-1.5R` (confirms JDB's **"No Big Loss"** invariant).

---

## Section 3 — Tier 1: Actionable Now (Triggered Recently & Valid)

These setups **already triggered** within the last 4 Weekly bars (`W`) or 2 Monthly bars (`M`), have **not** hit their stop-loss yet, and still offer `Live R/R >= 2.5x`.

### Column-by-Column Reference

| Column | How to Read It |
| :--- | :--- |
| **`Score` (`0–100`)** | Composite conviction ranking combining validated component quality, `Live R/R`, RSI divergence confluence (`C4`), Monthly-long bonus, proximity to entry, and ticker historical JDB record. Prioritize **`80+`**. |
| **`TF` (`W` or `M`)** | Execution chart timeframe. **Dual-timeframe confluence** (same ticker appearing on both `M` and `W`, like `FXI`) is a high-conviction signal — **do NOT size it twice**; take one unified position using the cleaner stop. |
| **`Setup`** | Which JDB component fired: `C3_BB_BULL_LONG` (lower Bollinger bounce in uptrend), `C1_MA_BREAK_LONG` (breakout above long-held bear MA), `C2_FIB50_SHORT` (50% retracement short), or `C3_C4_TOP_SHORT` (flat upper Bollinger + negative RSI divergence). |
| **`Close (vs Entry)`** | Current price and `% drift` from the original signal bar. **Green zone:** within `±3%` of entry (e.g., `FXI -1.0%`). **Caution zone:** `> 4%` past entry in the trade's direction (`SPY -3.9%` short) means part of the move is gone and puts are pricier; **large adverse drift** (`NVDA -16.3%` long) means price dropped close to `Stop` — check sector health before catching a falling knife! |
| **`Stop` & `Target`** | Hard invalidation level (`Stop`) and primary structural target (`Target`, typically `MA200` for shorts or `2.5×` band expansion for longs). |
| **`Live R/R`** | Remaining reward-to-risk **at today's close** (`|Target - Close| / |Close - Stop|`). JDB's rule is **`>= 5.0x`**. If `Live R/R` has shrunk below `5.0x` (like `SPY` dropping from `8.89x` to `2.85x`), wait for a pullback closer to the original entry rather than chasing. |
| **`EU Vertical Option Spread` / `CME Micro Futures` & `Est R/R & Sizing`** | EU-compliant execution requiring **zero short stock borrowing** (and avoiding EU PRIIPs US-ETF share restrictions): **Bear Put Spread** / **Bull Call Spread** (`~180d`, adjustable via `--spread-dte`), ETF-mapped **CME Micro Futures** (`MES`, `MNQ`, `M2K`, `MYM`, `MGC`), and **17 direct CME continuous futures** (`config/watchlists/cme_futures.json`). Automatically blocks oversized futures (`0x MES` when `1x` stop `> 1R`) and scales `>= 10` micros to Full E-Minis on large accounts. |
| **`History`** | This ticker's own historical JDB record under your current config (`trades` and `AvgR`). Positive `AvgR` means the ticker historically respects JDB patterns cleanly; negative `AvgR` warrants extra caution. |
| **`Execution Notes` (bullets below table)** | Specific vehicle recommendation (Linear vs. Cake+Cherry vs. Vertical Put Spread) and confluence `Tags`. |

### Reading the Current Tier 1 Examples
* **`FXI` (`M` + `W` `C3_BB_BULL_LONG`, Score `99`/`89`):** Textbook actionable setup — dual-timeframe bounce right near entry (`-1.0%`), tight clear stop (`30.30`), huge `Live R/R` (`12.3x–21.8x`). Take **one** position (not two).
* **`NVDA` (`M` `C3_BB_BULL_LONG`, Score `83`):** Very tight `3%` stop (`123.68` vs `127.53`), **but** `-16.3%` below its Nov 30 signal close while `10/11` semis are below Weekly `EMA20` → high-risk contrarian knife-catch; only consider with reduced size or wait for weekly stabilization.
* **`SPY` (`W` `C2_FIB50_SHORT`, Score `69`):** Already fell `-3.9%` below its `734.18` entry, compressing `Live R/R` to `2.85x` (below JDB's `5x` bar). Wait for a bounce back toward `720–734` rather than chasing at `705`.

---

## Section 4 — Tier 2: Top Armed C2 Limit Setups (Waiting for 55% Bounce)

**Do NOT enter Tier 2 setups at market today.** These are stocks/ETFs that have broken down (`post_EMA50_break` or `pointed_roof_blowoff`) and are now **armed for JDB's favorite Component 2 short** *if and only if* price bounces back up to the **`55% Limit Entry`** inside the `50%–61.8%` Golden Pocket.

### Column-by-Column Reference

| Column | How to Read It |
| :--- | :--- |
| **`Trigger`** | `post_EMA50_break` / `post_SMA50_break` = confirmed dominant-MA breakdown; `pointed_roof_blowoff` = sharp parabolic bubble top collapse. |
| **`Close` → `55% Limit Entry (Bounce)`** | Where price sits now vs. the default **`55%`** Fibonacci retracement level (`retracement_entry_fib = 0.55`) where you place your resting limit order / alert. Smaller `+Bounce %` (e.g., `IWM +6.5%`, `QQQ +6.9%`, `EWN +8.8%`) = closest to triggering; large `+Bounce %` (`TSM +21.4%`, `AMD +22.4%`) = deeper watchlist alerts. |
| **`SL @ 78%`** | Pre-sized hysteresis stop-loss (`retracement_stop_fib = 0.78`, widened from classic `69.44%`) placed above the `61.8%–70%` liquidity-sweep zone while keeping `1R` exact (cuts 15y Max DD `40.5% → 29.9%` and lifts C2 AvgR `-0.06R → +0.22R`). **Note:** If price makes a *new lower low* before bouncing, re-run `python run.py jdb` next week — the `0%` Fib anchor, `55%` entry, and `78%` stop automatically recalculate. |
| **`Target MA200`** | Weekly `MA200` structural target. |
| **`Exp R/R`** | Guaranteed `>= 5.0x` at the `55% Limit Entry`. |
| **`EU Bear Put Spread (At 55% Trigger)` & `Est Spread R/R & Sizing`** | Ready-to-trade defined-risk Bear Put Debit Spread (`Buy K_long Put / Sell K_short Put`, ~180 DTE) sized for your `1R` budget — **no stock shorting or margin borrow required**. Selling the lower-strike put captures the steep equity put skew (`+4` to `+5` vol pts verified in Validation 5) to finance the long put and caps max loss strictly at the net debit paid. |

### European Trader Note: Handling High-Priced Tickers (`> 1R` for 1 Contract)
Because 1 US equity/ETF option contract controls **100 shares**, wide spreads on high-priced tickers (`SPY`, `QQQ`, `TSM`, `AMD`, `ASML`, `MU`) can exceed `1R` (`$1,000`) for a single contract (flagged in the table as `1x min contract costs $X (>1R=$1,000; narrow width or use 1x)`). Two clean EU fixes:
1. **Narrow the spread width** so 1 contract fits inside your `1R` budget (e.g., on `QQQ`, instead of a `$110`-wide `665P/555P`, use a `$25–$35`-wide OTM spread like `640P/610P` or `600P/570P` costing `$600–$900`).
2. **Focus on lower-priced liquid ETFs** whose full JDB spreads naturally fit inside `1R` (`IWM`, `EWN`, `EEM`, `FXI`, `EWG`, `XLE`, `TLT`, `UUP`).

### Critical Option Check Before Executing Any Trade
Before placing any spread order, plug live broker Bid/Ask quotes into [`src/options_lab/strategies/jdb/options_check.py`](../../src/options_lab/strategies/jdb/options_check.py) via `run.py`:
```powershell
python run.py options-check --json data/quotes/live_option_quotes_2026_12_11.json --mode spread --fill ask --risk-usd 1000
```
* **Real-market proof (`2026-12-11` Yahoo Finance Sep 2027 quotes):** Switching `SPY` from naked Cake+Cherry puts (`3.19x` FAIL) to a **Bear Put Spread (`Buy 650P / Sell 570P`)** harvested `+4.97` vol pts of put skew on the short leg and lifted real-market R/R to **`5.20x` [PASS]** (debit `$12.91` → max profit `$67.09`) with zero short stock.
* Always use **limit orders near the combo midpoint** (never market orders on multi-leg option spreads).

---

## Section 5 — Possible Setups Right Now (Developing / Near-R/R / Deferred Watchlist)

These setups are **forming right now** but do **not** meet every strict Tier 1 / Tier 2 filter yet. Each row tells you **why** via its `Status` badge and **exactly what to wait for**:

| Status Badge | What It Means | How to Use It |
| :--- | :--- | :--- |
| **`DEVELOPING_C1_LONG`** | Just closed above `EMA20`/`SMA20`/`EMA50` after `>= 20` bear bars (e.g., `$TLT`-style reversal), with R/R below `5x` or streak `< 40`. | Watch for a pullback retest of the broken MA to tighten your stop and push R/R `>= 5x`. |
| **`APPROACHING_C1_LONG`** | `>= 20` bear bars below dominant MA and within `6%` of breaking above. | Wait for a Weekly/Monthly candle **close** above `Trigger Level`. |
| **`NEAR_LOWER_BB_LONG`** | Uptrend (`> MA200`, rising BB mid) pulling back within `5%` of the lower Bollinger Band (`Est R/R >= 3x`). | Wait for a rejection wick touching `Trigger Level` and closing back above the band. |
| **`NEAR_FLAT_UPPER_BB_SHORT`** | Within `4%` of a flattening Weekly upper Bollinger Band (notes whether C4 negative RSI divergence is already present). | Wait for a rejection wick closing below the upper band; prefer low-IV put spreads. |
| **`NEAR_RR_ARMED_C2`** | Armed Component 2 retracement (`SOXX`, `MU`, `ASML`, `AVGO`, `GOOGL`, `GLD`, etc.) whose linear R/R at `55%` is `3.0x–4.99x` (just under JDB's `5.0x` gate). | Either skip, wait for a deeper bounce toward `61.8%` to lift R/R `>= 5.0x`, or check if Cake+Cherry options push R/R `>= 5.0x`. |
| **`DEFERRED_BY_SECTOR_CAP`** | Valid Tier 1/2 setup blocked only because another ticker in the same sector scored higher (`Max 2/Category`). | Swap in if you prefer its liquidity/chart over one of the top-2 picks in that category. |

---

## Section 6 — Tier 3: Early Crossroads Radar

Tickers that have **not triggered yet** but are within `2%–5%` of a major structural crossroads:
* **`APPROACHING_C3_BB_BULL_LONG`** (e.g., `EWG` within `+1.94%` of rising Monthly lower Bollinger Band): Watch for a candle wick that touches the lower band and closes back above it.
* **`APPROACHING_C1_LONG_BREAKOUT`:** Ticker has spent `≥30` bars below `EMA20`/`SMA20` and is approaching an upside breakout (like JDB's `$TLT` setup). Wait for the **closing candle** above the MA.
* **`APPROACHING_C1_SHORT_BREAKDOWN`:** Ticker has spent `≥55` bars above `EMA20`/`SMA20` and is testing it from above. Wait for a break below to arm Component 2.

---

## Pre-Trade Execution Checklist (Before Placing Any Order)

- [ ] **1. Regime Match:** If shorting, is Section 1 `DEFENSIVE / SHORTS ACTIVE`?
- [ ] **2. Entry Discipline:** For Tier 1, is `Live R/R >= 5.0x` and drift close to entry? For Tier 2, did price actually reach `55% Limit Entry`?
- [ ] **3. Sector Concentration:** Will you have **`<= 2`** active trades in the same `Category` (and no duplicate W+M sizing on the same ticker)?
- [ ] **4. Total Open Risk:** Including this trade, is total active linear risk `<= 10%` of equity (and is `--risk` sized so you can survive a 5–8 trade losing streak)?
- [ ] **5. Event / Gap Check:** Any earnings announcement within 5 trading days? If yes (or `Realized Vol > 45%`, e.g., `AMD`, `SOXX`), use **options/spreads only** rather than a linear short stop.
- [ ] **6. Real Option Quote Verification:** Before buying any Cherry option ladder or vertical spread, pull live Paper TWS quotes in the Web Desk or run `python run.py options-check --mode spread --fill ask` to confirm `< 5%` half-spread and clean R/R.
- [ ] **7. Hard Stop Placed Immediately:** Linear Cake / CME Futures (`MES`/`MNQ`/`M2K`/`MYM`/`MGC` and direct `cme_futures.json` contracts) stop-loss goes in as GTC at entry (`NO Big Loss`, `2.5%` buffer / `78%` C2 stop); EU Vertical Debit Spreads carry max loss capped at debit paid (confirm breaches on weekly close before selling intra-week wicks).
- [ ] **8. Log Live Trade:** Record opened trades via `python run.py positions add ...` so next week's Barbell advisor automatically deducts open risk and flags held tickers / saturated sectors.
