# Strategies, Signal Tiers & Execution Instruments

Deep walkthrough of all six Options Lab strategies (assessed together in the Web Desk **Today** tab and runnable individually via CLI), JDB's higher-timeframe signal hierarchy, and multi-instrument execution modes.

> **Terminology reference:** New to `VRP`, `BWB`, `Golden Pocket`, `IBS`, `1R`, `Cake+Cherry`, or `EXIT_2DTE`? See the [Trading & Strategy Glossary](./glossary.md).  
> **Back to overview:** [README.md](../../README.md) · **Web Desk & Feature Examples:** [web_app_and_features.md](./web_app_and_features.md)

---

## 1. Strategy Comparison & Validated Highlights

| Dimension | Sleeve 1: Simon Black **TimeFlies** | Sleeve 2: **JDB (`@JDB_trading`)** | Sleeve 3: **Connors `RSI(2) + IBS`** |
| :--- | :--- | :--- | :--- |
| **Role** | Weekly theta income ("pay the bills" in calm/range-bound markets) | Multi-week directional convexity & crash-tail protection | Ultra-low-fee bull-dip overlay on idle cash (`~6.5%` time in market) |
| **Timeframe / Cadence** | Weekly (`8/15 DTE` Thu entry → `2 DTE` Wed hard exit; holiday-safe) | Higher-timeframe Weekly (`W`) & Monthly (`M`) closes + intraday limit fills | Daily EOD (`2.7–3.2d` avg hold, max `7d`) + Weekly swing scan |
| **Core Structure** | 5-leg delta-neutral: Downside Put Diagonal + Upside Call BWB *(opt-in Barbell; OFF on default `small_20k`)* | `C1` Dominant-MA breakout · `C2` **`55%`** Golden Pocket Fib retracement short (**`SL @ 78%`**, target `MA200`) · `C3` Bollinger pullback/top · `C4` RSI divergence · `2.5%` pre-sized stop buffer | 1-leg Long CME Micro (`MES`/`MYM`/`MGC`/`MNQ`/`M2K`) on `Close > SMA200`, `RSI(2) < 10`, `IBS < 0.25` |
| **EU Trader Friendly?** | **Yes** — cash-settled European-style index options (`XSP`, `^RUT`, `^GSPC`) | **Yes** — EU Vertical Debit Spreads and/or 17 direct CME continuous futures (`cme_futures.json`) & ETF Micros | **Yes** — 1-leg CME Micro Futures (zero option bid/ask drag, `$2.50` RT fee) |
| **Key Risk Guardrails** | Cash sleeve separated from Deployed BP (`$3k` cash → `<= $1k–$1.7k` BP in opt-in Barbell); `+10%` TP / `-18%` SL / `2 DTE` exit; IV cap (`RVX <= 30%`, `VIX <= 25%`, **`2-pt` cooldown hysteresis**) & `VRP >= 0` | `>= 1:5` R/R gate · `Max 2/Category` sector cap · `QQQ < Weekly EMA20` macro short-regime gate (**`±1.5%` hysteresis**, bypassed by non-index CME `=F` futures) · `1.0%` live watcher entry hysteresis · `<= 10%` total open risk · `50%` max notional cap | Hard `Close > SMA200` bear stand-down · `-3.0×ATR(14)` hard stop · `<= 3%` risk & `<= 30%` margin cap · `7d` time exit |
| **Validated History** | 12y (`2014–2026`, 607 cycles, MTM DD): `^GSPC` `PF 1.67` (`+16.4%` CAGR, `15.7%` DD), `^RUT` (`RVX<=30`) `PF 1.57` (`+10.5%` CAGR, `23.7%` DD) | 15y Weekly (50 tickers, zero look-ahead, full Cake+Cherry MTM DD): Unfiltered Cake+Cherry `+335.2%` (`+10.3%` CAGR, `PF 1.49`, `36.0%` DD); Regime-filtered (`QQQ<EMA20`, `MaxCat=2`) Linear `PF 1.67` (`20.3%` DD) & Cake+Cherry `PF 1.99` (`15.4%` DD) | 15y Daily (`2011–2026`, `$20k` net, gap-safe stops): `SPY/MES` `PF 2.36` (`76.7%` WR, `6.8%` DD), `DIA/MYM` `PF 2.27`, `GLD/MGC` `PF 1.95` (`4.9%` DD) |

---

## 2. JDB Signal Tiers Explained (Tier 1 vs. Tier 2 vs. Possible Setups & Monthly Priority)

Every JDB scan classifies watchlist tickers into **three distinct signal tiers** based on whether the higher-timeframe setup has already closed, is waiting for a `50%–61.8%` Fib bounce, or is still forming:

| Dimension | **Tier 1 — Actionable Now** | **Tier 2 — Armed Limit Trap (`C2 55%` Fib)** | **Possible Setups (Developing Radar)** |
| :--- | :--- | :--- | :--- |
| **Trigger Status** | **Already confirmed** on a completed Weekly (`W`) or Monthly (`M`) candle close | **Breakdown confirmed**, waiting for a dead-cat bounce **into the `50%–61.8%` Fib zone (`55%` limit)** | **Not yet confirmed** — price is approaching a key MA / Bollinger Band or developing a breakout |
| **JDB Components** | `C1` Dominant-MA Breakout (Long/Short) · `C3` Bollinger Pullback/Top · `C4` RSI Divergence | `C2` Parabolic / Extended-Trend Breakdown + `55%` Retracement Short | Developing `C1`, near Lower/Upper BB (`C3`), or near-R/R (`3.0x–4.99x`) setups |
| **When to Enter** | **Now**, provided live price drift still preserves **`Live R/R >= 5.0x`** and sector/risk capacity is open | **Do NOT chase down** — wait until intraday price bounces to the **`55%` Fib entry (`limit_entry_50`)** | **Wait for candle close** (Friday close for `W`, month-end close for `M`) before entering |
| **Stop-Loss Formula** | Structural candle / MA / band stop (`+2.5%` pre-sized hysteresis buffer) | Pre-sized hysteresis Fib stop: **`78%` retracement** (`stop_70`) | Preliminary structural stop (`+2.5%` buffer, re-anchored on actual candle close) |
| **Primary Target** | Structural mean-reversion (`MA200`) or band expansion | Mean-reversion back to **`MA200`** (`target_ma200`) | `MA200` / structural band target |
| **Live Web App Behavior** | Fires **`ENTRY_SIGNAL`** immediately if `Live R/R >= 5.0x` and portfolio limits allow (holds across `<= 1.0%` pullback deadband) | Stays **`ARMED`** → turns **`APPROACHING`** within `1.5%` of `55%` Fib → fires **`ENTRY_SIGNAL`** on touch (`1.0%` hold deadband) or **`INVALIDATED`** if `78%` stop breaks | Monitored in **Explore → My Watchlist Radar**; turns **`APPROACHING`** near trigger and notes required candle-close confirmation |
| **Order Execution** | Limit order near current market (verify live Bid/Ask via Paper TWS `< 5%` half-spread) | Resting GTC limit order (or alert-triggered limit) at the exact `55%` Fib bounce level | Watchlist only — no order until promoted or confirmed at bar close |

### Deep Dive: Tier 1 (Confirmed Higher-Timeframe Entries)
1. **Why it is Tier 1:** A completed Weekly (`W`) or Monthly (`M`) candle already closed past its trigger (`C1` Dominant MA break, `C3` Bollinger Band rejection/pullback, or `C4` negative RSI divergence) with a structural reward-to-risk ratio **`>= 5.0x`**.
2. **Live Drift Protection:** Between Friday close and Monday/intraday execution, price can move. On every 5-minute Fast Clock poll, the engine recalculates **`Live R/R`** from the current spot price to Stop and Target — if price ran away and Live R/R drops below `5.0x`, the signal is automatically held/blocked so you never chase a degraded entry.
3. **Position Sizing & Max Return (`%`):** Sized strictly to `1R` (`1%–3%` of JDB sleeve), displaying both **Max Return (`%`)** on deployed Buying Power and exact `$` / `R` upside directly on the Action Queue card.

### Deep Dive: Tier 2 (`C2` 55% Golden Pocket Entry / 78% Hysteresis Stop)
1. **Step 1 — Trend Exhaustion & Breakdown:** A stock/index rides its Dominant MA (`EMA20`/`SMA20`/`EMA50`/`SMA50`) for an extended bull streak, then closes decisively **below** that Dominant MA.
2. **Step 2 — Fibonacci Anchor (`50%–61.8%` Golden Pocket with Pre-Sized Hysteresis):** The engine anchors the retracement between the **cycle Swing High (`H`)** and the **Post-Breakdown Low (`L`)**:
   - **Golden Pocket Entry Limit (`55.0%` Fib inside `50%–61.8%`):** `L + 0.55 * (H - L)` — waiting slightly deeper into the pocket avoids premature `50%` fills and lifted 15-year C2 expectancy from `-0.06R` to `+0.22R`.
   - **Pre-Sized Hysteresis Stop (`78.0%` Fib):** `L + 0.78 * (H - L)` — sits above the `61.8%–70%` liquidity-sweep zone while keeping `1R` pre-sized (cutting 15-year portfolio Max DD from `40.5%` to `29.9%` and lifting Profit Factor `1.55 → 1.77`). Classic strict parameters (`0.50` / `0.6944` / `0.005`) remain overridable on `StrategyConfig`.
3. **Step 3 — Discipline & Live Watcher Deadband:** Never short the initial breakdown low. Let the watcher track the bounce automatically (`ARMED` → `APPROACHING` ≤ `1.5%` → `ENTRY_SIGNAL` on touch, holding `ENTRY_SIGNAL` through `<= 1.0%` pullback noise while `Live R/R >= 5.0x`). If price breaches `78%`, the setup auto-transitions to **`INVALIDATED`**. For open positions, `EXIT_SL` alerts are instrument-aware: EU Debit Option Spreads advise weekly-close confirmation (max loss is capped at debit paid), while CME Futures/Linear Shares require immediate hard-stop exit.

### How Dominant MA Selection & Monthly (`M`) Priority Work
* **4-MA Universe (`EMA20`, `SMA20`, `EMA50`, `SMA50`):** On each timeframe, the engine measures the longest contiguous close streak on one side of each MA, tolerating at most **1 isolated minor breach (`<= 3%`)** (*JDB's "1 Bad Candle Rule"*).
* **Golden MA Rule (`20` before `50`):** `EMA20`/`SMA20` are tested first because a shorter dominant MA leaves a wider distance back to `MA200` (higher R/R). `EMA50`/`SMA50` are used only if neither 20-period MA held the trend. Ties between `EMA` and `SMA` are broken by `(longest streak, most near-touches <= 2.5%)`.
* **Strict Monthly (`M`) Priority Over Weekly (`W`):** Whenever **both** Monthly (`M`) and Weekly (`W`) generate a JDB setup on the same `(ticker, direction)` — whether both are Tier 1, both are Possible, or `W` is Tier 1/2 while `M` is an active Dominant MA setup (e.g., `TLT`) — **Monthly (`M`) strictly outranks Weekly (`W`)**. The engine keeps the authoritative Monthly (`M`) signal, annotates Weekly (`W`) as lower-timeframe confluence, and suppresses the lower-timeframe `W` signal so you never jump early on `W` ahead of the dominant `M` structure or accidentally double-size (`2R`).

*Full JDB Research & Backtests:* [Strategy Report](../jdb/strategy_report.md) · [Quant Spec](../jdb/quantitative_spec.md) · [Backtest Results](../jdb/backtest_results_and_interpretation.md) · [Validation Report](../jdb/validation_report.md)

---

## 3. Connors `RSI(2) + IBS` Mean-Reversion Explained (Sleeve 3 — Web App & CLI)

**Core Edge:** In a confirmed bull market (`Close > SMA200`), sharp 2-day institutional washouts that close near the bottom of the daily range (`RSI(2) < 10` **and** `IBS = (Close - Low) / (High - Low) < 0.25`) overwhelmingly snap back toward the 5-day mean within **`2–4` trading days**.

* **Why 1-Leg CME Micro Futures (`MES`, `MYM`, `MGC`, `MNQ`, `M2K`) Beat Options on `$20,000`:**
  Multi-leg option spreads on a `$20k` account lose `40%–65%` of gross edge to bid/ask spread and per-contract IBKR fees. A single CME Micro Future costs `~$2.50` round-trip plus 1–2 ticks of slippage (`$233–$714` total over **15 years**), with zero theta decay or PRIIPs restrictions for EU traders.
* **Exact Entry, Sizing & Exit Rules:**
  1. **Hard Bull Regime Gate:** `Close > SMA200` (Daily) or `W-Close > W-SMA50` (Weekly). Below `SMA200`, the engine outputs **`STAND_DOWN_BEAR`** and refuses to catch falling knives.
  2. **Trigger:** `RSI(2) < 10` AND `IBS < 0.25` (Daily); `W-RSI(2) < 15` AND `W-IBS < 0.30` (Weekly).
  3. **Protective Hard Stop:** `Entry - 3.0 × ATR(14)` placed immediately upon entry.
  4. **Small-Account Sizing:** Capped at **`<= 3%` risk** (`$600` on `$20k`) and **`<= 30%` margin**. If 1 Micro's stop exceeds `1.5 × 1R`, it automatically flags **`ENTER_LONG_USE_SPREAD`** (suggesting a capped 21-DTE ATM Bull Call Spread).
  5. **Exit (First Trigger Wins):** `Close > Previous Day's High`, `Close > SMA(5)`, `RSI(2) > 70`, hard stop touched intraday, or **`7` trading days** (`4` weeks on Weekly).
* **15-Year Net Backtest (`2011–2026`, `$20,000` Account, Net of IBKR Commissions & 2-Tick Slippage):**

| Ticker (CME Micro) | Trades | Win Rate | **Profit Factor** | Net CAGR | Total Return | **Max DD** | Sharpe | Avg Hold | **15y Costs** |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **`SPY` (`MES`)** | 90 | **76.7%** | **`2.36`** | `+2.7%` | `+47.0%` | **`6.8%`** | **`0.85`** | `2.7d` | **`$522`** |
| **`DIA` (`MYM`)** | 91 | **75.8%** | **`2.27`** | `+2.5%` | `+42.0%` | **`6.3%`** | **`0.85`** | `2.7d` | **`$700`** |
| **`GLD` (`MGC`)** | 44 | **65.9%** | **`1.95`** | `+1.0%` | `+14.6%` | **`4.9%`** | `0.46` | `3.2d` | **`$233`** |
| **`IWM` (`M2K`)** | 79 | **73.4%** | **`1.71`** | `+1.1%` | `+16.8%` | **`7.8%`** | `0.45` | `3.1d` | **`$553`** |
| **`QQQ` (`MNQ`)** | 56 | **67.9%** | **`1.42`** | `+0.8%` | `+11.6%` | **`8.6%`** | `0.24` | `2.9d` | **`$364`** |

* **Portfolio Complementarity:** Each symbol is in cash **`~93.5%`** of the year (`16%` combined across `MES + MYM + MGC`), has near-zero `SPY` monthly correlation (**`+0.12`**), and deploys idle cash sitting inside your `$20k` JDB + HAA Collateral account (TimeFlies is OFF on default `small_20k`). Active in the **Web App (`Sleeve 3`)** by default on `small_20k` and standalone via `python run.py mr --account 20000`.

*Full Mean-Reversion Research:* [Strategy Report](../mean_reversion/strategy_report.md) · [Quant Spec](../mean_reversion/quantitative_spec.md) · [Backtest Results](../mean_reversion/backtest_results_and_interpretation.md) · [Validation Report](../mean_reversion/validation_report.md)

---

## 4. VIX Panic Curl Explained (High-IV Handover)

**Core Edge:** Volatility spikes violently during acute panic selloffs and mean-reverts sharply once forced liquidation exhausts itself. Rather than guessing the exact crash bottom, **VIX Panic Curl** waits for `^VIX` to spike above a panic threshold (`>= 25.0`, or strict `>= 28.0`) within the prior 5 sessions and then **curl down** off its 5-day peak — harvesting rapid post-panic IV crush and relief bounces.

* **TimeFlies Handover Role:** TimeFlies is forced to stand down whenever `^VIX > 25%` (`^RVX > 30%`). Empirically (`2015–2026`), **`67.5%`** of VIX Panic Curl's active days occur specifically while TimeFlies is **OFF**, producing a **`-0.337`** annual P&L correlation to TimeFlies and near-zero active-day overlap (**`1.83%`**) with Connors `RSI(2)+IBS`.
* **Two Execution Variants (`python run.py vix-curl --account 20000`):**
  * **`B1` (Primary — `XSP` 10-pt `30-DTE` `25Δ` Bull Put Credit Spread):** Triggers when 5d `^VIX` peak `>= 25` and `^VIX` closes **`>= 5%` below** that peak. Snaps `~30 DTE` to an OCC holiday-safe Friday, caps BPR at `<= 20%` (recommend `10%–12%` / `1–2x` spreads alongside JDB), and exits at **`50%` credit TP**, **`2×` credit SL**, or **`10 DTE`**.
  * **`B2` (Low-Fee Futures — `1x MES` Relief Bounce):** Triggers on a **`>= 6%` curl** off the 5-day VIX peak; places a hard `-2.5 × ATR(14)` stop and exits when `^VIX` drops **`-20%`** from entry or after **`15` trading days**.
  * **Prolonged-Bear Guard (Enabled by Default):** When `SPY` has gone **`>= 63` trading days** without making a 126-day high (distinguishing grinding bear markets like `2022` from acute bull-market panics), **`B1` automatically halves BPR (`0.5×`)** and **`B2` stands down (`STAND_DOWN_PROLONGED_BEAR`)**.
* **15-Year Net Backtest (`2011–2026`, `$20,000` Account, Net of IBKR Fees & Slippage, With Default Prolonged-Bear Guard):**

| Variant | Trades | Win Rate | **Profit Factor** | Net CAGR | Total Return | Max DD | Sharpe | Avg Hold | 15y Costs |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **`B1`: `VIX >= 25` Curl → `XSP` 10pt Put Spread** | 103 | **85.4%** | **`1.65`** | **`+4.6%`** | **`+97.6%`** | `21.7%` | **`0.46`** | `6.5d` | `$13,944` |
| **`B1`: `VIX >= 28` Curl → `XSP` 10pt Put Spread** | 60 | **81.7%** | `1.12` | `+0.7%` | `+11.2%` | `21.4%` | `0.08` | `7.0d` | `$5,695` |
| **`B2`: `VIX >= 25` Curl → `1x MES` Relief Bounce** | 67 | `67.2%` | **`1.60`** | `+2.8%` | `+51.4%` | **`21.2%`** | **`0.40`** | `7.3d` | **`$234`** |
| **`B2`: `VIX >= 28` Curl → `1x MES` Relief Bounce** | 42 | `61.9%` | `1.22` | `+1.0%` | `+15.9%` | `23.7%` | `0.14` | `7.3d` | **`$147`** |

* **Risk Caveat & Portfolio Role:** Because selling post-panic puts carries positive equity beta (`+0.49` monthly corr to `SPY`), VIX Panic Curl can take drawdowns during multi-wave bear markets (`2022`, `2026`). Keep at most **1 active cycle** at a time (`1–2x XSP` spreads on `$20k`) and treat it as a tactical high-IV complement to JDB Shorts rather than an always-on sleeve. Assessed automatically on the Web Desk **Today** tab (with a 30-day `^VIX` panic/curl SVG chart and **Log B1 / B2** buttons) and via `python run.py vix-curl`.

*Full VIX Curl Research:* [VIX Curl Report](../vix_curl/strategy_report.md) · [VIX Curl Backtest](../vix_curl/backtest_results_and_interpretation.md) · [Small-Account $20k Study](../research/small_account_20k_backtests.md)

---

## 5. Defined-Risk Jade Lizard Explained (Zero-Upside-Risk Credit)

**Core Edge:** Combines a defined-risk Short Put Credit Spread (`~25Δ / ~10Δ`) with a narrow Short Call Credit Spread (`~25Δ`) on cash-settled European index options (`XSP` / `^GSPC`) under one signature rule: **`Total Net Credit >= Call Spread Width`**, guaranteeing **`$0` upside risk** (all directional risk sits on the downside, guarded by `Close > SMA200`, `VRP >= 0`, and `IV <= 35%`).

| Preset | Cycle | Call Width | 12y Net CAGR (`$20k` `XSP`, Harsh 2× Slip) | Profit Factor (Harsh) | Max MTM DD | Role |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **`fast_21dte`** *(Web default)* | `21 → 7 DTE` | `0.6%` | **`+12.9%`** (`+10.7%`) | `6.49` (`5.58`) | `7.9%` | Highest return & velocity |
| **`mid_28dte`** *(Web side-by-side)* | `28 → 10 DTE` | `0.8%` | `+6.4%` | **`10.52`** (`8.74`) | `7.8%` | Highest PF & calmest execution |
| **`standard`** *(CLI default)* | `42 → 21 DTE` | `1.0%` | `+4.2%` | `6.48` | **`5.8%`** | Ultra-low drawdown baseline |
| **`high_iv`** | `42 → 21 DTE` | `1.2%` | `+2.8%` | `2.50` | `16.5%` | Elevated-vol overlay (`IV 18–45%`, no `MA200`) |

*Full Jade Lizard Research:* [Strategy Report](../jade_lizard/strategy_report.md) · [Quant Spec](../jade_lizard/quantitative_spec.md) · [Backtest Results](../jade_lizard/backtest_results_and_interpretation.md) · [How to Read](./how_to_read_jade_lizard_action_plan.md)

---

## 6. Hybrid Asset Allocation (`HAA` / `BAA-G12`) Explained (Monthly Collateral Base)

**Core Edge:** Rebalanced **once per month** (final trading day EOD) using Dr. Wouter Keller's `13612U` Total-Return momentum and `TIP` inflation-bond canary. Holds TCO-optimized **EU UCITS ETFs** (`SPXS / SPYL`, `XNAS / SXRV`, `ZPRR`, `EXUS`, `IS3N / EIMI`, `CMOD`, `SGLD / EGLN`, `SXRM / CBU7`, `DTLA`, `IB01 / XEON`) so idle cash earns `+9.8%–10.8%` historical CAGR with only `7.8%–9.3%` max monthly drawdown (`+3.6%` in `2022`), serving as low-drawdown IBKR margin collateral (`~70%` loan value) and/or external `PLN` IKE allocation.

* Assessed live in the Web Desk **Today** tab (with dual **IBKR `USD` + External IKE `PLN`** sizing, editable deposits/FX, and an inline `13612U` Momentum SVG bar chart) and via `python run.py haa --preset all --currency PLN`.

*Full HAA Research:* [Strategy Report](../haa/strategy_report.md) · [Quant Spec](../haa/quantitative_spec.md) · [Backtest Results](../haa/backtest_results_and_interpretation.md) · [How to Read](./how_to_read_haa_action_plan.md)

---

## 7. JDB Execution Instrument Modes

Choose your JDB execution vehicle via `--jdb-instrument` on `app` / `watch` / `digest` / `barbell` (or inside Web UI **Settings → Custom Strategy**). Standalone `python run.py jdb --instrument` accepts `options`, `mes`, `both`, or `jdb_original`:

| Mode | What It Proposes | Best For | Built-In Safety Guardrails |
| :--- | :--- | :--- | :--- |
| **`auto`** | **All Instruments — Auto-Suggest Most Efficient:** Evaluates Full E-Minis, Micros, EU Spreads, and JDB Original on every ticker and selects the optimal vehicle | Any account size wanting the best capital & fee efficiency automatically | Prefers Full E-Mini (`>= 10` micros), Micros (`1–9` fit), or EU Spreads (when `1x` micro > `1R` or single stocks) |
| **`options`** | Defined-risk EU Vertical Debit Spreads (`Bear Put` for shorts, `Bull Call` for longs, `~180 DTE`) | Small EU accounts (`$10k–$35k`), single stocks, zero margin-call risk | Flags when `1x` wide spread costs `> 1R` so you narrow the width; never shorts stock |
| **`mes`** | CME Micro Futures (`MES`/`MNQ`/`M2K`/`MYM`/`MGC`) on supported macro ETFs, with automatic EU options fallback on single stocks | Accounts wanting linear `>= 5x` R/R without theta/put-skew drag | **Small-account lock:** outputs `0x` and redirects to EU spreads whenever `1x` micro stop `> 1R` or margin `> 30%` sleeve |
| **`emini`** | CME Full E-Mini Futures (`ES`/`NQ`/`RTY`/`YM`/`GC`, 10× micro point value & lower fees) with Micro/Spread fallback | Larger accounts (`$100k+`) trading macro indices/gold | Automatically falls back to Micros or EU Spreads whenever `1x` full E-Mini stop exceeds `1R` |
| **`both`** *(default)* | Displays **EU Vertical Spread** and **CME Micro & E-Mini Future** side-by-side | Comparing exact R/R and `1R` sizing before placing an order | Same `0x` small-account protection & large-account E-Mini scaling |
| **`jdb_original`** | Authentic `@JDB_trading` **`2/3` Linear Cake Shares** (hard stop, hand-off at `K1`) + **`1/3` 3-Strike OTM Option Ladder (`K1`/`K2`/`K3`, `~365 DTE`)** | Larger non-PRIIPs accounts (`$100k+`) trading the exact original JDB system | **5x Gate:** if an overpriced put ladder drags staged R/R `< 5.0x` while linear shares offer `>= 5.0x`, flags **`LADDER FAIL -> USE 100% LINEAR`** with exact full-`1R` share count |

### Supported CME Micro / E-Mini Futures Mapping

| Watchlist ETF | Micro Contract | Full E-Mini (`>= 10` micros) | Point Value (Micro) | Est. Initial Margin |
| :--- | :---: | :---: | :---: | :---: |
| **`SPY`** | `MES` | `ES` | `$5.00` | `~$1,500` |
| **`QQQ`** | `MNQ` | `NQ` | `$2.00` | `~$2,100` |
| **`IWM`** | `M2K` | `RTY` | `$5.00` | `~$900` |
| **`DIA`** | `MYM` | `YM` | `$0.50` | `~$1,100` |
| **`GLD`** | `MGC` | `GC` | `$10.00` | `~$1,200` |

### Direct CME Continuous Futures Watchlist (`config/watchlists/cme_futures.json`, 17 Contracts)
Slow Sync automatically merges `config/watchlists/cme_futures.json` into JDB scans (`include_futures_watchlist=True`), enabling direct Long & Short entries (with non-index macro futures exempt from the `QQQ < EMA20` equity short gate):
* **Equity Indices:** `ES=F` (`MES`/`ES`), `NQ=F` (`MNQ`/`NQ`), `RTY=F` (`M2K`/`RTY`), `YM=F` (`MYM`/`YM`)
* **Metals & Energy:** `GC=F` (`MGC`/`GC`), `SI=F` (`SIL`/`SI`), `HG=F` (`MHG`/`HG`), `CL=F` (`MCL`/`CL`), `NG=F` (`MNG`/`NG`)
* **FX, Rates, Agriculture & Crypto:** `6E=F` (`M6E`/`6E`), `6B=F` (`M6B`/`6B`), `ZN=F`, `ZB=F`, `ZC=F` (`XC`/`ZC`), `ZW=F` (`XW`/`ZW`), `ZS=F` (`XK`/`ZS`), `BTC=F` (`MBT`/`BTC`)
