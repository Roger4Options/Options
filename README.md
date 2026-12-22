# Options Lab — Multi-Strategy Research, Backtesting & Signal-to-Entry Suite

A modular, **zero-dependency Python 3.12** quantitative research, backtesting, and real-time **Signal-to-Entry** trading desk combining three complementary, empirically validated live Web App sleeves — plus two standalone CLI research scanners:

1. **Sleeve 1 — Simon Black (`Plenitude Trading`) TimeFlies:** Weekly 5-leg delta-neutral theta income (`Put Diagonal` + `Call Broken Wing Butterfly`) on cash-settled European-style index options (`XSP`, `^RUT`, `^GSPC`).
2. **Sleeve 2 — JDB (`@JDB_trading`):** Higher-timeframe (Weekly/Monthly) contrarian trend & bubble-retracement convexity executed via **EU Vertical Option Spreads**, **CME Micro & Full E-Mini Futures** (`MES`/`ES`, `MNQ`/`NQ`, `M2K`/`RTY`, `MYM`, `MGC`), or **Original `@JDB_trading` Cake+Cherry** (`2/3` Linear Shares + `1/3` 3-Strike OTM Option Ladder `K1`/`K2`/`K3`).
3. **Sleeve 3 — Connors `RSI(2) + IBS` Mean-Reversion:** Short-term bull-regime pullback overlay (`Close > SMA200`, `RSI(2) < 10`, `IBS < 0.25`) executed via 1-leg **CME Micro Futures** (`MES`, `MYM`, `MGC`, `MNQ`, `M2K`) on otherwise-idle cash (`2.7–3.2` day average hold, pennies in IBKR fees).
4. **Standalone CLI Scanners (Research / Optional):** **VIX Panic Curl** (`python run.py vix-curl` — post-panic IV-crush `XSP` put spreads / `MES` relief bounces when TimeFlies stands down) and **Data Driven Options** (`python run.py ddo` — `DDO_CPS`, `DDO_BWBF`, `DDO_1122` weekly index option plans).

> **Core Portfolio Rule:**
> * **Small Accounts (`<= \$35,000`):** Run **Barbell Mode** (fixed TimeFlies cash sleeve deploying `<= 1/3`–`1/2` in Buying Power + remaining capital in JDB).
> * **Larger Accounts (`> \$35,000`):** Run **Pure JDB Mode** (`100%` allocated to JDB, **no TimeFlies barbell** — unless explicitly overridden via `--force-barbell` or Custom Strategy UI).

---

## Table of Contents

1. [Complete Functionality Summary with Examples](#1-complete-functionality-summary-with-examples)
2. [Strategy Comparison & Validated Highlights](#2-strategy-comparison--validated-highlights)
   - [JDB Signal Tiers Explained (Tier 1 vs. Tier 2 vs. Possible Setups & Monthly Priority)](#jdb-signal-tiers-explained-tier-1-vs-tier-2-vs-possible-setups--monthly-priority)
   - [Connors `RSI(2) + IBS` Mean-Reversion Explained (Sleeve 3 — Web App & CLI)](#connors-rsi2--ibs-mean-reversion-explained-sleeve-3--web-app--cli)
   - [VIX Panic Curl Explained (Standalone CLI — High-IV Handover)](#vix-panic-curl-explained-standalone-cli--high-iv-handover)
3. [JDB Execution Instrument Modes (`auto` / `options` / `mes` / `emini` / `both` / `jdb_original`)](#3-jdb-execution-instrument-modes)
4. [Level 1 Signal-to-Entry Web App & Live Watcher](#4-level-1-signal-to-entry-web-app--live-watcher)
5. [Account Profiles (`config/profiles.json`)](#5-account-profiles-configprofilesjson)
6. [Live Open-Position Ledger (`data/positions.json`)](#6-live-open-position-ledger-datapositionsjson)
7. [Complete CLI Reference (`run.py`)](#7-complete-cli-reference-runpy)
8. [Weekly Operating Workflow (EU Trader)](#8-weekly-operating-workflow-eu-trader)
9. [Repository Structure](#9-repository-structure)
10. [Documentation Index](#10-documentation-index)
11. [Cross-Platform Setup (Windows / macOS / Linux), Poetry & SDLC](#11-cross-platform-setup-windows--macos--linux-poetry--sdlc)
12. [Roadmap (Level 1 → Level 4)](#12-roadmap-level-1--level-4)

---

## 1. Complete Functionality Summary with Examples

Everything Options Lab can do — across global discovery, multi-strategy scanning, visual trade auditing, live risk management, and automation — with copy-pasteable examples:

| # | Functionality | What It Does | Concrete Example (CLI / Web UI) |
| :-: | :--- | :--- | :--- |
| **1** | **Global Opportunity Discovery & Secular Breakout Engine** | Scans **`~193` US + EU/UK leaders** (`eu_uk_leaders`, `us_growth_leaders`, `global_all`, `jdb_50`) plus optional **live Yahoo Finance screeners** across **3 lenses** (Secular Breakout / Turnaround & Pullback, JDB `W`/`M`, Daily `RSI(2)+IBS`). Auto-detects exchange/currency, converts LSE pence (`GBp -> GBP`), flags parabolic names instead of chasing, and persists custom tickers in `data/custom_tickers.json`. | `python run.py discover --universe eu_uk_leaders --account 20000` → finds `LONN.SW` (`Score 86`, `SECULAR_BREAKOUT_LONG`, `705.00 CHF`), `TTE.PA` (`Score 80`, `SECULAR_PULLBACK_LONG`, `76.57 EUR`), `AZN.L` (`136.52 GBP`).<br>`python run.py scan --search "Rolls Royce" --add` → resolves `RR.L` (`14.26 GBP` from `1425.8 GBp`), flags `PARABOLIC_WATCH` (`1.93x` W-SMA200), and adds it to your live Radar. |
| **2** | **Live 3-Tab Signal-to-Entry Web Desk & Two-Clock Watcher** | Runs a calm, matte-charcoal desk (`http://127.0.0.1:8080`) with a 3-control topbar (`Refresh`, slide-out `Alerts` Bell drawer, `Settings` modal), plain-English labels + inline `?` tooltips, and 3 focused tabs: **Today**, **Portfolio**, and **Explore** (merging Watchlist Radar + Global Discovery). Slow Clock syncs Weekly/Monthly & Daily EOD signals; Fast Clock polls live quotes every 5 min during NYSE hours. | `python run.py app --profile small_20k`<br>Or custom without editing profiles:<br>`python run.py app --strategy both --account 20000 --jdb-instrument auto`<br>Inside UI: click **Settings** (or the topbar mode pill) to switch profiles, sleeves, instrument mode, or Watchlist Universe Pack. |
| **3** | **Sleeve 1 — TimeFlies Weekly Theta Income** | Generates Thursday 5-leg delta-neutral tickets (`Put Diagonal` + `Call BWB`) on `XSP`, `^RUT`, or `^GSPC` with OCC holiday-safe Friday expirations, `2 DTE` Wed exit, `+10%` TP / `-18%` SL, IV cap (`RVX <= 30%`, `VIX <= 25%`), and **Hard `VRP < 0` Stand-Down Guard**. | `python run.py timeflies --profile small_20k_rut --refresh-cache`<br>*Example output:* `ARMED (IWM/XSP) — IV 24.1% <= 30%, VRP +4.9 pts` → `Combo A: -1x 251P / +1x 250P` + `Combo B: +1x 258C / -2x 260C / +1x 264C` (`BP $994`, `TP +$99`, `SL -$179`, `Exit 2 DTE`). If `VRP < 0`, automatically prints `STAND DOWN — NEG VRP`. |
| **4** | **Sleeve 2 — JDB Higher-Timeframe Convexity (`W`/`M`)** | Scans for `C1` Dominant-MA breakouts (with **Monthly priority over Weekly**), `C2` `50%–61.8%` Golden Pocket Fib retracement traps (`SL @ 69.44%`, target `MA200`), `C3` Bollinger Band setups, and `C4` RSI divergences with a **`>= 5.0x` live R/R drift gate** and `Max 2/Category` sector cap. | `python run.py plan --profile small_20k --refresh-cache`<br>*Example:* `PLTR` breaks W-EMA20 → arms Tier 2 `C2` trap (`50%–61.8%` Golden Pocket limit entry, `69.44%` SL). Watcher alerts `APPROACHING` within `1.5%` and fires `ENTRY_SIGNAL` only if live bounce still offers `>= 5.0x` R/R. |
| **5** | **Sleeve 3 — Connors `RSI(2) + IBS` Mean-Reversion** | Daily EOD (`Mon–Thu`) & Weekly bull-regime pullback scanner (`Close > SMA200`, `RSI(2) < 10`, `IBS < 0.25`) sized for 1-leg CME Micro Futures (`MES`/`MYM`/`MGC`/`MNQ`/`M2K`) with `-3.0×ATR(14)` stop and `7d` max time exit. Integrated directly into the Web App (`Sleeve 3`) and CLI. | `python run.py mr --account 20000`<br>*Example:* `SPY > SMA200`, `RSI(2)=6.4`, `IBS=0.14` → `BUY 1x MES` (`SL -3.0×ATR`, `Exit: Close > Prev High or Close > SMA5 or 7d`). In bear markets (`Close < SMA200`), outputs `STAND_DOWN_BEAR`. |
| **6** | **Standalone Research Scanners (`VIX Panic Curl` & `DDO`)** | Two CLI-only complementary strategies: **VIX Panic Curl** harvests post-panic IV crush (`^VIX >= 25` curling `-5%` off 5d peak → `XSP` put spread / `1x MES` when TimeFlies is OFF); **DataDrivenOptions (`DDO`)** builds `DDO_CPS`, `DDO_BWBF`, and `DDO_1122` weekly index option plans. | `python run.py vix-curl --account 20000` → `reports/vix_curl_action_plan.md`<br>`python run.py ddo --symbol ^GSPC --account 20000` → `reports/ddo_weekly_action_plan.md` |
| **7** | **Multi-Instrument Auto-Efficiency & Return-on-BP Sizing** | Evaluates `EU Vertical Spreads`, `CME Micros`, `Full E-Minis`, `JDB Original (2/3 Cake + 1/3 Cherry)`, and `EU/UK Linear Shares`, automatically suggesting the **★ Most Efficient Vehicle** and displaying **Max Possible Return (`% on BP`, `$`, `R`, `% Acct`)** + **Simulated Strategy PnL**. | `python run.py jdb --account 20000 --instrument auto`<br>*Example:* On `$20k`, `SPY` suggests `1x MES` if stop `<= 1R` (else `EU Vertical Spread`); on `$200k`, `>= 10` micros auto-upgrades to `1x ES` Full E-Mini; on `LONN.SW`, proposes `BUY ~4 shs @ 705.00 CHF (1R ~400)`. |
| **8** | **Strategy-Aware Entry & Open-Position SVG Charts + Broker Quote Auditor** | Interactive pure-SVG charts for both **Entry Signals** and **Open Positions** (with vertical `ENTRY <date>` marker): `C2` draws exact **Fibonacci Retracement** (`0%`, `38.2%`, shaded gold **`50–61.8%` Golden Pocket**, `69.44% SL`, `100%`); `C3` draws `BB(20,2)`; `C4` draws `RSI(14)`; `RSI(2)+IBS` draws `SMA200+SMA5+RSI(2)`; TimeFlies draws the 2-DTE **5-Leg Payoff Tent**. Includes an interactive **Spread Narrower** and Bid/Ask `< 5%` half-spread audit. | Web UI: click **Full Chart & Spread Audit** on any signal or **Chart** on any open position row.<br>CLI quote audit: `python run.py options-check --json data/quotes/live_option_quotes_2026_12_11.json --mode spread --fill ask` |
| **9** | **Live Position Ledger, Exit Alerts, Risk Guardrails & Tax CSV** | Tracks live trades in `data/positions.json` with live **Unrealized Return (`% on BP`, `$`, `R`)**, **Max Potential `R/R`**, option **DTE countdown**, **Quick 50% TP** alert (`>= +50%` BP reached with `> 50%` DTE left), `EXIT_SL`, `HANDOFF_K1`, `TARGET_HIT`, `EXIT_2DTE`, `EXIT_TIME` (`7d` MR), **Net Beta & `6%` Correlated Equity Cap**, **FOMC/CPI/NFP + Earnings Blackout Guards**, 3-sleeve attribution, realized equity curve SVG, and **EU Tax CSV** export. | `python run.py positions list`<br>`python run.py positions add --sleeve jdb --symbol PLTR --category Tech --instrument option_spread --direction short --qty 1 --bp 500 --risk 500`<br>`python run.py positions close --id JDB-2026-12-20-PLTR --pnl 750`<br>Web UI: 1-click **Mark Filled**, **Close (+50% TP)**, and **Export Tax CSV** (`/api/journal/export.csv`). |
| **10** | **Automated Digests, Notifications & Cross-Platform Scheduler** | Dispatches Thursday TimeFlies & Friday Post-Close JDB digests automatically while running, plus on-demand push to **Telegram**, **Discord (`https://`)**, **Browser Push**, and native desktop alerts (**Windows** PowerShell Balloon / **macOS** `osascript` / **Linux** `notify-send`). Exports Windows Task Scheduler `.ps1` or Unix `crontab`. | `python run.py digest --profile small_20k --type auto --send`<br>`python run.py watch --profile small_20k --once`<br>`python run.py schedule show --platform auto`<br>`python run.py schedule export-ps1 --profile small_20k --out out/install_tasks.ps1` |
| **11** | **`@JDB_trading` X/Twitter Monitor & Engine Comparator** | Tracks `@JDB_trading` posts (via Official X API v2, `https://` RSS/Atom feed, or zero-key instant paste), assesses **sentiment (`-100..+100`)**, extracts tickers/setups/levels, tracks **changes over time** (`New Ticker`, `Direction Flip`, `Levels Updated`, `Trim / Exit`), compares JDB's proposal **side-by-side against Options Lab's Engine** (`Aligned`, `Conflict`, `JDB Early`), and adds new tickers to `data/custom_tickers.json` in 1 click. | Web UI: **Explore → `@JDB Feed`** (paste tweet or configure X/RSS sync).<br>CLI: `python run.py jdb-feed add --text "$PLTR broke W-EMA20, 50% fib bounce @ 165, SL 180, target 110" --auto-add`<br>`python run.py jdb-feed sync` → `reports/jdb_feed_comparison.md` |
| **12** | **Zero-Dependency Packaging, Security Hardening & Offline Tests** | Pure Python 3.12 stdlib (`0` third-party runtime packages), Poetry `options-lab` CLI, 3-OS CI matrix (`Windows`/`macOS`/`Linux` with `ruff` & `mypy`), strict `127.0.0.1` binding with `Host` DNS-rebinding & `Origin`/CSRF guards, CSP security headers, path-traversal protection, CSV formula neutralization, and **98 offline tests**. | `poetry install`<br>`poetry run options-lab profiles`<br>`python run.py test` *(runs all 98 unit, integration, security, discovery, JDB-feed, audit & E2E tests offline in ~11s)* |

> **New to any term (`Secular`, `VRP`, `BWB`, `Golden Pocket`, `IBS`, `1R`, `Cake+Cherry`, `GBp`, `EXIT_2DTE`, etc.)?** See the complete plain-English **[Trading & Strategy Glossary (`docs/guides/glossary.md`)](docs/guides/glossary.md)** covering every term across all 5 strategies, Global Discovery, options Greeks, and risk/signal codes.

---

## 2. Strategy Comparison & Validated Highlights

| Dimension | Sleeve 1: Simon Black **TimeFlies** | Sleeve 2: **JDB (`@JDB_trading`)** | Sleeve 3: **Connors `RSI(2) + IBS`** |
| :--- | :--- | :--- | :--- |
| **Role** | Weekly theta income ("pay the bills" in calm/range-bound markets) | Multi-week directional convexity & crash-tail protection | Ultra-low-fee bull-dip overlay on idle cash (`~6.5%` time in market) |
| **Timeframe / Cadence** | Weekly (`8/15 DTE` Thu entry → `2 DTE` Wed hard exit; holiday-safe) | Higher-timeframe Weekly (`W`) & Monthly (`M`) closes + intraday limit fills | Daily EOD (`2.7–3.2d` avg hold, max `7d`) + Weekly swing scan |
| **Core Structure** | 5-leg delta-neutral: Downside Put Diagonal + Upside Call BWB | `C1` Dominant-MA breakout · `C2` `50%` Fib retracement short (`SL @ 69.44%`, target `MA200`) · `C3` Bollinger pullback/top · `C4` RSI divergence | 1-leg Long CME Micro (`MES`/`MYM`/`MGC`/`MNQ`/`M2K`) on `Close > SMA200`, `RSI(2) < 10`, `IBS < 0.25` |
| **EU Trader Friendly?** | **Yes** — cash-settled European-style index options (`XSP`, `^RUT`, `^GSPC`) | **Yes** — EU Vertical Debit Spreads and/or CME Micro/E-Mini Futures | **Yes** — 1-leg CME Micro Futures (zero option bid/ask drag, `\$2.50` RT fee) |
| **Key Risk Guardrails** | Cash sleeve separated from Deployed BP (`\$3k` cash → `<= \$1k` BP on `XSP`); `+10%` TP / `-18%` SL / `2 DTE` exit; IV cap (`RVX <= 30%`, `VIX <= 25%`) & `VRP >= 0` | `>= 1:5` R/R gate · `Max 2/Category` sector cap · `QQQ < Weekly EMA20` macro short-regime gate · `<= 10%` total open risk · `50%` max notional cap | Hard `Close > SMA200` bear stand-down · `-3.0×ATR(14)` hard stop · `<= 3%` risk & `<= 30%` margin cap · `7d` time exit |
| **Validated History** | 12y (`2014–2026`, 607 cycles, MTM DD): `^GSPC` `PF 1.67` (`+16.4%` CAGR, `15.7%` DD), `^RUT` (`RVX<=30`) `PF 1.57` (`+10.5%` CAGR, `23.7%` DD) | 15y Weekly (50 tickers, zero look-ahead, MTM DD): Unfiltered Cake+Cherry `+336.6%` (`+10.3%` CAGR, `PF 1.49`, `24.2%` DD); Regime-filtered (`QQQ<EMA20`, `MaxCat=2`) Barbell JDB Linear `PF 1.58` (`+0.49R`) | 15y Daily (`2011–2026`, `\$20k` net, gap-safe stops): `SPY/MES` `PF 2.36` (`76.7%` WR, `6.8%` DD), `DIA/MYM` `PF 2.27`, `GLD/MGC` `PF 1.95` (`4.9%` DD) |

### JDB Signal Tiers Explained (Tier 1 vs. Tier 2 vs. Possible Setups & Monthly Priority)

Every JDB scan classifies watchlist tickers into **three distinct signal tiers** based on whether the higher-timeframe setup has already closed, is waiting for a `50%` Fib bounce, or is still forming:

| Dimension | **Tier 1 — Actionable Now** | **Tier 2 — Armed Limit Trap (`C2 50%` Fib)** | **Possible Setups (Developing Radar)** |
| :--- | :--- | :--- | :--- |
| **Trigger Status** | **Already confirmed** on a completed Weekly (`W`) or Monthly (`M`) candle close | **Breakdown confirmed**, waiting for a dead-cat bounce **up to the `50%` Fib level** | **Not yet confirmed** — price is approaching a key MA / Bollinger Band or developing a breakout |
| **JDB Components** | `C1` Dominant-MA Breakout (Long/Short) · `C3` Bollinger Pullback/Top · `C4` RSI Divergence | `C2` Parabolic / Extended-Trend Breakdown + `50%` Retracement Short | Developing `C1`, near Lower/Upper BB (`C3`), or near-R/R (`3.0x–4.99x`) setups |
| **When to Enter** | **Now**, provided live price drift still preserves **`Live R/R >= 5.0x`** and sector/risk capacity is open | **Do NOT chase down** — wait until intraday price bounces to **`limit_entry_50`** | **Wait for candle close** (Friday close for `W`, month-end close for `M`) before entering |
| **Stop-Loss Formula** | Structural candle / MA / band stop (`+` stop buffer) | Exact JDB Fib stop: **`69.44%` retracement** (`stop_70`) | Preliminary structural stop (re-anchored on actual candle close) |
| **Primary Target** | Structural mean-reversion (`MA200`) or band expansion | Mean-reversion back to **`MA200`** (`target_ma200`) | `MA200` / structural band target |
| **Live Web App Behavior** | Fires **`ENTRY_SIGNAL`** immediately if `Live R/R >= 5.0x` and portfolio limits allow | Stays **`ARMED`** → turns **`APPROACHING`** within `1.5%` of `50%` Fib → fires **`ENTRY_SIGNAL`** on touch (or **`INVALIDATED`** if `69.44%` stop breaks) | Monitored in the **Possible Setups** tab; turns **`APPROACHING`** near trigger and notes required candle-close confirmation |
| **Order Execution** | Limit order near current market (after verifying live Bid/Ask half-spread `< 5%`) | Resting GTC limit order (or alert-triggered limit) at the exact `50%` Fib bounce level | Watchlist only — no order until promoted or confirmed at bar close |

#### Deep Dive: Tier 1 (Confirmed Higher-Timeframe Entries)
1. **Why it is Tier 1:** A completed Weekly (`W`) or Monthly (`M`) candle already closed past its trigger (`C1` Dominant MA break, `C3` Bollinger Band rejection/pullback, or `C4` negative RSI divergence) with a structural reward-to-risk ratio **`>= 5.0x`**.
2. **Live Drift Protection:** Between Friday close and Monday/intraday execution, price can move. On every 5-minute Fast Clock poll, the engine recalculates **`Live R/R`** from the current spot price to Stop and Target — if price ran away and Live R/R drops below `5.0x`, the signal is automatically held/blocked so you never chase a degraded entry.
3. **Position Sizing & Max Return (`%`):** Sized strictly to `1R` (`1%–3%` of JDB sleeve), displaying both **Max Return (`%`)** on deployed Buying Power and exact `$` / `R` upside directly on the Action Queue card.

#### Deep Dive: Tier 2 (`C2` 50%–61.8% Golden Pocket Retracement Traps)
1. **Step 1 — Trend Exhaustion & Breakdown:** A stock/index rides its Dominant MA (`EMA20`/`SMA20`/`EMA50`/`SMA50`) for an extended bull streak, then closes decisively **below** that Dominant MA.
2. **Step 2 — Fibonacci Anchor (`50%–61.8%` Golden Pocket):** The engine anchors the retracement between the **cycle Swing High (`H`)** and the **Post-Breakdown Low (`L`)**:
   - **Golden Pocket Entry Zone (`50.0%–61.8%` Fib):** `L + 0.50 * (H - L)` through `L + 0.618 * (H - L)` — you wait for trapped bulls to drive a dead-cat bounce right back into resistance.
   - **Hard Stop (`69.44%` Fib):** `L + 0.6944 * (H - L)` — tight invalidation just above the `61.8%` golden pocket, giving asymmetric `>= 1:5` R/R back down to `MA200`. Any weekly **close** `>= 69.44%` strictly invalidates the setup; minor rejected stop-hunt wicks (`<= 2.0%` overshoot closing back inside `50%–61.8%`) stay valid with the stop re-anchored `+0.5%` above the wick.
3. **Step 3 — Discipline:** Never short the initial breakdown low. Let the watcher track the bounce automatically (`ARMED` → `APPROACHING` ≤ `1.5%` → `ENTRY_SIGNAL` on touch). If price rips straight above `69.44%`, the setup auto-transitions to **`INVALIDATED`**.

#### How Dominant MA Selection & Monthly (`M`) Priority Work
* **4-MA Universe (`EMA20`, `SMA20`, `EMA50`, `SMA50`):** On each timeframe, the engine measures the longest contiguous close streak on one side of each MA, tolerating at most **1 isolated minor breach (`<= 3%`)** (*JDB's "1 Bad Candle Rule"*).
* **Golden MA Rule (`20` before `50`):** `EMA20`/`SMA20` are tested first because a shorter dominant MA leaves a wider distance back to `MA200` (higher R/R). `EMA50`/`SMA50` are used only if neither 20-period MA held the trend. Ties between `EMA` and `SMA` are broken by `(longest streak, most near-touches <= 2.5%)`.
* **Strict Monthly (`M`) Priority Over Weekly (`W`):** Whenever **both** Monthly (`M`) and Weekly (`W`) generate a JDB setup on the same `(ticker, direction)` — whether both are Tier 1, both are Possible, or `W` is Tier 1/2 while `M` is an active Dominant MA setup (e.g., `TLT`) — **Monthly (`M`) strictly outranks Weekly (`W`)**. The engine keeps the authoritative Monthly (`M`) signal, annotates Weekly (`W`) as lower-timeframe confluence, and suppresses the lower-timeframe `W` signal so you never jump early on `W` ahead of the dominant `M` structure or accidentally double-size (`2R`).

---

### Connors `RSI(2) + IBS` Mean-Reversion Explained (Sleeve 3 — Web App & CLI)

**Core Edge:** In a confirmed bull market (`Close > SMA200`), sharp 2-day institutional washouts that close near the bottom of the daily range (`RSI(2) < 10` **and** `IBS = (Close - Low) / (High - Low) < 0.25`) overwhelmingly snap back toward the 5-day mean within **`2–4` trading days**.

* **Why 1-Leg CME Micro Futures (`MES`, `MYM`, `MGC`, `MNQ`, `M2K`) Beat Options on `\$20,000`:**
  Multi-leg option spreads on a `\$20k` account lose `40%–65%` of gross edge to bid/ask spread and per-contract IBKR fees. A single CME Micro Future costs `~\$2.50` round-trip plus 1–2 ticks of slippage (`\$233–\$714` total over **15 years**), with zero theta decay or PRIIPs restrictions for EU traders.
* **Exact Entry, Sizing & Exit Rules:**
  1. **Hard Bull Regime Gate:** `Close > SMA200` (Daily) or `W-Close > W-SMA50` (Weekly). Below `SMA200`, the engine outputs **`STAND_DOWN_BEAR`** and refuses to catch falling knives.
  2. **Trigger:** `RSI(2) < 10` AND `IBS < 0.25` (Daily); `W-RSI(2) < 15` AND `W-IBS < 0.30` (Weekly).
  3. **Protective Hard Stop:** `Entry - 3.0 × ATR(14)` placed immediately upon entry.
  4. **Small-Account Sizing:** Capped at **`<= 3%` risk** (`\$600` on `\$20k`) and **`<= 30%` margin**. If 1 Micro's stop exceeds `1.5 × 1R`, it automatically flags **`ENTER_LONG_USE_SPREAD`** (suggesting a capped 21-DTE ATM Bull Call Spread).
  5. **Exit (First Trigger Wins):** `Close > Previous Day's High`, `Close > SMA(5)`, `RSI(2) > 70`, hard stop touched intraday, or **`7` trading days** (`4` weeks on Weekly).
* **15-Year Net Backtest (`2011–2026`, `\$20,000` Account, Net of IBKR Commissions & 2-Tick Slippage):**

| Ticker (CME Micro) | Trades | Win Rate | **Profit Factor** | Net CAGR | Total Return | **Max DD** | Sharpe | Avg Hold | **15y Costs** |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **`SPY` (`MES`)** | 90 | **76.7%** | **`2.36`** | `+2.7%` | `+47.0%` | **`6.8%`** | **`0.85`** | `2.7d` | **`\$522`** |
| **`DIA` (`MYM`)** | 91 | **75.8%** | **`2.27`** | `+2.5%` | `+42.0%` | **`6.3%`** | **`0.85`** | `2.7d` | **`\$700`** |
| **`GLD` (`MGC`)** | 44 | **65.9%** | **`1.95`** | `+1.0%` | `+14.6%` | **`4.9%`** | `0.46` | `3.2d` | **`\$233`** |
| **`IWM` (`M2K`)** | 79 | **73.4%** | **`1.71`** | `+1.1%` | `+16.8%` | **`7.8%`** | `0.45` | `3.1d` | **`\$553`** |
| **`QQQ` (`MNQ`)** | 56 | **67.9%** | **`1.42`** | `+0.8%` | `+11.6%` | **`8.6%`** | `0.24` | `2.9d` | **`\$364`** |

* **Portfolio Complementarity:** Each symbol is in cash **`~93.5%`** of the year (`16%` combined across `MES + MYM + MGC`), has near-zero `SPY` monthly correlation (**`+0.12`**), and deploys idle cash sitting inside your TimeFlies + JDB account. Active in the **Web App (`Sleeve 3`)** by default on `small_20k` and standalone via `python run.py mr --account 20000`.

---

### VIX Panic Curl Explained (Standalone CLI — High-IV Handover)

**Core Edge:** Volatility spikes violently during acute panic selloffs and mean-reverts sharply once forced liquidation exhausts itself. Rather than guessing the exact crash bottom, **VIX Panic Curl** waits for `^VIX` to spike above a panic threshold (`>= 25.0`, or strict `>= 28.0`) within the prior 5 sessions and then **curl down** off its 5-day peak — harvesting rapid post-panic IV crush and relief bounces.

* **TimeFlies Handover Role:** TimeFlies is forced to stand down whenever `^VIX > 25%` (`^RVX > 30%`). Empirically (`2015–2026`), **`67.5%`** of VIX Panic Curl's active days occur specifically while TimeFlies is **OFF**, producing a **`-0.337`** annual P&L correlation to TimeFlies and near-zero active-day overlap (**`1.83%`**) with Connors `RSI(2)+IBS`.
* **Two Execution Variants (`python run.py vix-curl --account 20000`):**
  * **`B1` (Primary — `XSP` 10-pt `30-DTE` `25Δ` Bull Put Credit Spread):** Triggers when 5d `^VIX` peak `>= 25` and `^VIX` closes **`>= 5%` below** that peak. Snaps `~30 DTE` to an OCC holiday-safe Friday, caps BPR at `<= 20%` (recommend `10%–12%` / `1–2x` spreads alongside JDB), and exits at **`50%` credit TP**, **`2×` credit SL**, or **`10 DTE`**.
  * **`B2` (Low-Fee Futures — `1x MES` Relief Bounce):** Triggers on a **`>= 6%` curl** off the 5-day VIX peak; places a hard `-2.5 × ATR(14)` stop and exits when `^VIX` drops **`-20%`** from entry or after **`15` trading days**.
* **15-Year Net Backtest (`2011–2026`, `\$20,000` Account, Net of IBKR Fees & Slippage):**

| Variant | Trades | Win Rate | **Profit Factor** | Net CAGR | Total Return | Max DD | Sharpe | Avg Hold | 15y Costs |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :---: |
| **`B1`: `VIX >= 25` Curl → `XSP` 10pt Put Spread** | 104 | **85.6%** | **`1.54`** | **`+5.0%`** | **`+107.2%`** | `22.0%` | **`0.40`** | `6.4d` | `\$17,357` |
| **`B1`: `VIX >= 28` Curl → `XSP` 10pt Put Spread** | 60 | **81.7%** | `1.18` | `+1.2%` | `+20.3%` | `20.9%` | `0.12` | `7.0d` | `\$7,390` |
| **`B2`: `VIX >= 25` Curl → `1x MES` Relief Bounce** | 90 | `66.7%` | **`1.44`** | `+2.9%` | `+53.1%` | **`20.6%`** | `0.36` | `8.1d` | **`\$315`** |
| **`B2`: `VIX >= 28` Curl → `1x MES` Relief Bounce** | 56 | `62.5%` | `1.12` | `+0.8%` | `+12.3%` | `22.8%` | `0.10` | `7.9d` | **`\$196`** |

* **Risk Caveat & Why It Remains Standalone CLI:** Because selling post-panic puts carries positive equity beta (`+0.49` monthly corr to `SPY`), VIX Panic Curl can take drawdowns during multi-wave bear markets (`2022`, `2026`). Keep at most **1 active cycle** at a time (`1–2x XSP` spreads on `\$20k`) and treat it as a tactical high-IV complement to JDB Shorts rather than an always-on sleeve.

---

## 3. JDB Execution Instrument Modes

Choose your JDB execution vehicle via `--instrument` / `--jdb-instrument` (or inside the Web UI's **Custom Strategy** modal):

| Mode | What It Proposes | Best For | Built-In Safety Guardrails |
| :--- | :--- | :--- | :--- |
| **`auto`** | **All Instruments — Auto-Suggest Most Efficient:** Evaluates Full E-Minis, Micros, EU Spreads, and JDB Original on every ticker and selects the optimal vehicle | Any account size wanting the best capital & fee efficiency automatically | Prefers Full E-Mini (`>= 10` micros), Micros (`1–9` fit), or EU Spreads (when `1x` micro > `1R` or single stocks) |
| **`options`** | Defined-risk EU Vertical Debit Spreads (`Bear Put` for shorts, `Bull Call` for longs, `~180 DTE`) | Small EU accounts (`\$10k–\$35k`), single stocks, zero margin-call risk | Flags when `1x` wide spread costs `> 1R` so you narrow the width; never shorts stock |
| **`mes`** | CME Micro Futures (`MES`/`MNQ`/`M2K`/`MYM`/`MGC`) on supported macro ETFs, with automatic EU options fallback on single stocks | Accounts wanting linear `>= 5x` R/R without theta/put-skew drag | **Small-account lock:** outputs `0x` and redirects to EU spreads whenever `1x` micro stop `> 1R` or margin `> 30%` sleeve |
| **`emini`** | CME Full E-Mini Futures (`ES`/`NQ`/`RTY`/`YM`/`GC`, 10× micro point value & lower fees) with Micro/Spread fallback | Larger accounts (`\$100k+`) trading macro indices/gold | Automatically falls back to Micros or EU Spreads whenever `1x` full E-Mini stop exceeds `1R` |
| **`both`** *(default)* | Displays **EU Vertical Spread** and **CME Micro & E-Mini Future** side-by-side | Comparing exact R/R and `1R` sizing before placing an order | Same `0x` small-account protection & large-account E-Mini scaling |
| **`jdb_original`** | Authentic `@JDB_trading` **`2/3` Linear Cake Shares** (hard stop, hand-off at `K1`) + **`1/3` 3-Strike OTM Option Ladder (`K1`/`K2`/`K3`, `~365 DTE`)** | Larger non-PRIIPs accounts (`\$100k+`) trading the exact original JDB system | **5x Gate:** if an overpriced put ladder drags staged R/R `< 5.0x` while linear shares offer `>= 5.0x`, flags **`LADDER FAIL -> USE 100% LINEAR`** with exact full-`1R` share count |

### Supported CME Micro / E-Mini Futures Mapping
| Watchlist ETF | Micro Contract | Full E-Mini (`>= 10` micros) | Point Value (Micro) | Est. Initial Margin |
| :--- | :---: | :---: | :---: | :---: |
| **`SPY`** | `MES` | `ES` | `\$5.00` | `~\$1,500` |
| **`QQQ`** | `MNQ` | `NQ` | `\$2.00` | `~\$2,100` |
| **`IWM`** | `M2K` | `RTY` | `\$5.00` | `~\$900` |
| **`DIA`** | `MYM` | `YM` | `\$0.50` | `~\$1,100` |
| **`GLD`** | `MGC` | `GC` | `\$10.00` | `~\$1,200` |

---

## 4. Level 1 Signal-to-Entry Web App & Live Watcher

Instead of manually running a static weekly Markdown report and risking missed mid-week `50%` retracement entries, `options_lab.app` runs a **Two-Clock Architecture** backed by SQLite (`data/signals.db`):

1. **Slow Clock (Research / Arming):** Runs Weekly/Monthly scans (automatically refreshing stale cache `> 20h` old, dropping incomplete mid-week candles, deduplicating dual-timeframe `M+W` triggers, and using cycle-scoped keys so old fills never block next week's cycle).
2. **Fast Clock (Live Intraday Watcher):** Polls Yahoo Finance 5-minute intraday quotes every 5 minutes during regular NYSE hours (`09:30–16:05 ET`, exact US Eastern DST + 10 annual NYSE holidays) for only your ~10–25 armed/open tickers + `^VIX`/`^RVX`.

### Signal State Machine (Zero Duplicate Alerts)
```text
ARMED ──(within 1.5%)──▶ APPROACHING ──(level hit + live R/R >= 5x + capacity OK)──▶ ENTRY_SIGNAL ──(1-click Fill)──▶ FILLED (positions.json)
  │                                               │
  ├──(SL or IV cap breached)──▶ INVALIDATED        └──(held / sector 2/2 / risk full / TF open)──▶ BLOCKED_HELD / BLOCKED_SECTOR / BLOCKED_RISK / BLOCKED_OPEN
```

### Open-Position Exit & Management Alerts
Every trade logged in `data/positions.json` is automatically watched on every Fast Clock tick for:
* **`EXIT_SL`** — live price breached hard stop-loss.
* **`QUICK_TP_50`** — **Quick Take-Profit 50% Rule:** unrealized profit reached **`>= +50%` of Buying Power** while **`> 50%` of time to expiration** remains → suggests closing early to lock fast gains (highlights row + green `Close (+50% TP)` button).
* **`HANDOFF_K1`** — price reached `K1` (close linear Cake, let Cherry options run).
* **`TARGET_HIT`** — primary structural target (`MA200` / band expansion) reached.
* **`EXIT_2DTE`** — TimeFlies `2 DTE` hard gamma exit date reached (holiday-adjusted to an open U.S. trading day).
* **`EXIT_TIME`** — Connors `RSI(2)+IBS` `7`-trading-day max hold reached (or daily `Close > Prev High` / `Close > SMA(5)` / `RSI(2) > 70` exit).

### Local Web Desk (`http://127.0.0.1:8080`)
* **Focused 3-Tab Matte Charcoal Desk + Clean Topbar:** Streamlined workspace (**Today**, **Portfolio**, **Explore**) with a 3-control topbar (`Refresh`, slide-out **Alerts Bell Drawer** with unread count & Send Digest / Browser Alerts, and unified **Settings** modal for saved profiles, sync, custom strategy & universe pack), plain-English status/setup labels, inline **`?` hover tooltips** on financial terms (`VRP`, `BP`, `1R`, `K1`, `DTE`, `IBS`, `RSI(2)`, `Net Beta`, `Profit Factor`), persistent tab state across 15s auto-refresh, and `Escape` modal/drawer dismissal.
* **Today Tab (Master–Detail Split Desk):** Compact sleeve-grouped left triage queue (**Weekly Income · TimeFlies**, **Big Swings · JDB**, **2-Day Dips · RSI(2)+IBS**, `↑`/`↓` keyboard navigation) paired with a sticky right **Trade Inspector** showing plain-English setup labels, **Max Possible Return (`% on BP` / `$` / `R` / `% Acct`)**, **★ Best Instrument** suggestion, inline piecewise **Mini-Viz + Simulated Strategy PnL**, multi-line **Order Ticket** with **1-click Copy**, and **1-Click "Mark Filled"** + **Dismiss**.
* **Explore Tab (Unified Watchlist Radar + Global Discovery + `@JDB Feed`):** One workspace with a segmented switcher between **My Watchlist Radar** (live filterable armed setups), **Global Discovery** (search any global company or ticker like `"Rolls Royce"`, `RR.L`, `RHM.DE`, `ASML.AS`, `GEV`, run instant 3-lens inspection, batch-scan any universe pack + live Yahoo screener, open charts, and click **`+ Track`**), and **`@JDB Feed`** (monitor `@JDB_trading` X/Twitter posts via X API v2, RSS, or instant paste; assess sentiment & changes; compare side-by-side against our Engine; and add tickers to Watchlist in 1 click).
* **Hard Risk & Event Guards:** Always-on **`BLOCKED_HELD`** guard on already-open tickers, **Hard `VRP < 0` TimeFlies Guard** (`STAND DOWN — NEG VRP`), **Earnings & Macro Event Blackout Guard** (`FOMC`/`CPI`/`NFP` from `config/macro_events.json` + Yahoo single-stock earnings), and **Custom Strategy Modal** (`Both`, `JDB Only`, `TimeFlies Only` + `auto`/`emini`/`mes`/`options`/`both`/`jdb_original` + Watchlist Universe Pack selector).
* **Strategy-Aware Entry & Open-Position Visualizer + Broker Quote Auditor:** Click **Full Chart & Spread Audit** on any signal or **Chart** on any open position row for a pure-SVG candlestick chart (`C2` exact Fibonacci Retracement with shaded gold `50–61.8%` Golden Pocket & `69.44% SL`, `C3` `BB(20,2)`, `C4` `RSI(14)` sub-panel, `RSI(2)+IBS` `SMA200+SMA5+RSI(2)` sub-panel, and vertical `ENTRY <date>` marker on open positions) plus an interactive **Broker Quote Auditor & Spread Narrower** (`Full JDB` / `Medium` / `Tight 1R-Fit` presets + live Bid/Ask R/R & spread `%` audit); click on TimeFlies for the 2-DTE 5-leg **Payoff Tent** with `+10% TP` / `-18% SL` lines and breakevens.
* **Positions, Performance Journal, Net Beta Risk & EU Tax CSV Export:** Live **Current Unrealized Return (`% on BP` / `$` / `R`)**, **Max Potential (`R/R`, `$`, `% on BP`)**, and **DTE countdown** across all open positions (exact mark for linear/micros/E-Minis, Black-Scholes/tent estimate for options), **Quick 50% TP** close suggestions, **Portfolio Net Beta & Cross-Sector Correlation Check** (`6.0%` correlated equity directional cap bar + `⚠ Corr Cap` candidate badges), **3-Sleeve Open + Realized Attribution**, inline **Realized Equity Curve SVG**, and 1-click **Export Tax CSV** (`/api/journal/export.csv` with formula-injection neutralization).
* **Automated Weekly Digests & Cross-Platform Scheduler:** Auto-dispatches a **Thursday TimeFlies Digest** (`19:30 CET / 13:30 ET`), **Mon–Thu Daily MR EOD sync**, and **Friday Post-Close Slow Sync + JDB Digest** (`22:15 CET / 16:15 ET`) while running, plus an on-demand **Send Digest** button (`POST /api/actions/send-digest`) and `python run.py schedule` Windows `.ps1` / Unix `crontab` helper.
* **Security:** Bound strictly to `127.0.0.1` with exact `Host` DNS-rebinding enforcement, CSP/security headers, strict `config/watchlists/` path containment, `https://`-only webhooks, and JSON-only + `X-OptionsLab-Client` + exact localhost `Origin` CSRF protection on all `POST /api/*` routes.

### Push Notifications (Optional)
Copy [`config/alerts.example.json`](config/alerts.example.json) to `config/alerts.json` (gitignored) or set environment variables (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `DISCORD_WEBHOOK_URL`) to enable **Telegram**, **Discord**, **Windows Desktop Balloon**, and **Browser Push** alerts. Off-hours/weekend startup polls tag alerts `(Market Closed — Last Session)` and suppress noisy external pushes.

---

## 5. Account Profiles (`config/profiles.json`)

| Profile | Mode | Account | TimeFlies Sleeve (Target BP) | JDB Risk (`1R`) | JDB Instrument |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`small_20k`** *(default)* | `BARBELL` | `\$20,000` | `\$3,000` (`<= \$1,000` → `1x XSP`) | `3.0%` (`\$510`) | `both` |
| **`small_20k_rut`** | `BARBELL` | `\$20,000` | `\$3,000` (`<= \$1,700` → `1x ^RUT`) | `3.0%` (`\$510`) | `both` |
| **`small_20k_original`** | `BARBELL` | `\$20,000` | `\$3,000` (`<= \$1,000` → `1x XSP`) | `3.0%` (`\$510`) | `jdb_original` |
| **`jdb_original_100k`** | `JDB ONLY` | `\$100,000` | None (`\$0`) | `1.0%` (`\$1,000`) | `jdb_original` |
| **`jdb_original_200k`** | `JDB ONLY` | `\$200,000` | None (`\$0`) | `1.5%` (`\$3,000`) | `jdb_original` |
| **`jdb_mes_200k`** | `JDB ONLY` | `\$200,000` | None (`\$0`) | `2.0%` (`\$4,000`) | `mes` |

---

## 6. Live Open-Position Ledger (`data/positions.json`)

Your personal live trades live in `data/positions.json` (gitignored; see [`config/positions.example.json`](config/positions.example.json)). Both the **Barbell Markdown report** (Section `1B`) and the **Live Signal Engine** read this file automatically to:
* Deduct active JDB risk from your `10%` open-risk ceiling and TimeFlies BP from your cash sleeve.
* Flag **`[ALREADY_HELD]`** tickers and **`[SECTOR_FULL(2/2)]`** categories in weekly reports.
* Block duplicate/over-limit `ENTRY_SIGNAL` alerts in the live watcher (`BLOCKED_HELD`, `BLOCKED_SECTOR`, `BLOCKED_RISK`, `BLOCKED_OPEN`).
* Track cumulative realized PnL across closed trades.

---

## 7. Complete CLI Reference (`run.py`)

### Signal-to-Entry Web App & Live Watcher
```powershell
# Launch Web UI using a saved profile (opens http://127.0.0.1:8080 + 5-min background watcher)
python run.py app --profile small_20k
python run.py app --profile jdb_original_100k --port 8080

# Launch Web UI with ANY custom strategy (no profile edit required)
python run.py app --strategy timeflies --account 3000 --timeflies-bp 1000
python run.py app --strategy jdb --account 50000 --jdb-risk 0.02 --jdb-instrument options
python run.py app --strategy both --account 20000 --timeflies-capital 3000 --timeflies-bp 1000 --jdb-instrument mes

# Headless CLI Watcher, Weekly Digest & Windows Task Scheduler Helper
python run.py watch --profile small_20k --once
python run.py digest --profile small_20k --type auto --send
python run.py schedule show --profile small_20k
python run.py schedule export-ps1 --profile small_20k --out out/install_options_lab_tasks.ps1
```

### Static Weekly Markdown Action Plans (`reports/`)
```powershell
# Inspect all configured account presets
python run.py profiles

# Smart router (`plan` auto-routes Small <= $35k -> Barbell, Larger > $35k -> Pure JDB)
python run.py plan --profile small_20k --refresh-cache         # -> reports/barbell_live_action_plan.md
python run.py plan --profile small_20k_rut --refresh-cache     # -> reports/barbell_live_action_plan.md (1x ^RUT)
python run.py plan --profile jdb_original_100k --refresh-cache # -> reports/jdb_original_live_action_plan.md
python run.py plan --profile jdb_mes_200k --refresh-cache      # -> reports/jdb_live_action_plan.md

# Explicit standalone advisors
python run.py jdb --account 100000 --risk 0.01 --instrument jdb_original --md-out reports/jdb_original_live_action_plan.md
python run.py timeflies --profile small_20k_rut --refresh-cache
python run.py ddo --symbol ^GSPC --account 20000               # -> reports/ddo_weekly_action_plan.md
python run.py mr --account 20000                               # -> reports/rsi2_ibs_action_plan.md (Connors RSI(2)+IBS)
python run.py vix-curl --account 20000                         # -> reports/vix_curl_action_plan.md (VIX Panic Curl)
python run.py discover --universe eu_uk_leaders --account 20000 # -> reports/global_discovery_plan.md (EU/UK + Global Discovery)
python run.py scan RR.L RHM.DE GEV --account 20000             # Instant 3-lens scan of ANY global ticker(s)
python run.py scan --search "Rolls Royce" --add                # Search company name globally & add to custom watchlist
python run.py jdb-feed add --text "$PLTR 50% fib short @ 165 SL 180 Tgt 110" --auto-add  # Compare @JDB_trading post vs Engine
python run.py jdb-feed sync                                    # Sync configured X API v2 / RSS feed -> reports/jdb_feed_comparison.md
```

### Live Position Tracking & Pre-Trade Option Quote Gate
```powershell
# Manage live trades in data/positions.json
python run.py positions list
python run.py positions add --sleeve jdb --symbol IWM --category US_Indices --instrument cme_micro_future --direction short --qty 1 --bp 900 --risk 467 --notes "1x M2K @ 2804 SL 2897"
python run.py positions close --id JDB-2026-12-13-IWM --pnl 650

# Audit live broker Bid/Ask option quotes against JDB's >= 1:5 intrinsic R/R gate
python run.py options-check --json data/quotes/live_option_quotes_2026_12_11.json --mode spread --fill ask

# Run full unit, integration, security, discovery, JDB-feed, audit & E2E test suite (98 tests)
python run.py test
```

---

## 8. Weekly Operating Workflow (EU Trader)

1. **Daily / Intraday (`15:30–22:00 CET`):** Keep `python run.py app --profile small_20k` (or your chosen strategy) running. Act on **`ENTRY_SIGNAL`** cards (e.g., Tier 2 `C2 50%` bounces, `EXIT_SL`, `HANDOFF_K1`), verify live Bid/Ask in IBKR before sending limit orders, and click **Mark Filled** to keep `data/positions.json` synchronized.
2. **Thursday Late Session (`19:30–22:00 CET` / `13:30–16:00 ET`) — TimeFlies Window:** If `^RVX <= 30%` / `^VIX <= 25%` and no TimeFlies trade is currently open, the app fires a TimeFlies `ENTRY_SIGNAL`. Enter **Combo A** (Put Diagonal) + **Combo B** (Call BWB) as mid-price limit orders, set `+10%` BP TP / `-18%` BP SL alerts, and mark filled so Wednesday `2 DTE` exit alerts fire automatically.
3. **Friday After Close / Weekend — Weekly Refresh:** Click **Refresh Yahoo** + **Sync Weekly Setups** in the Web UI (or run `python run.py plan --profile <name> --refresh-cache`) to refresh completed Weekly/Monthly candles and arm next week's levels.

---

## 9. Repository Structure

```text
Options/
├── pyproject.toml                          # Poetry packaging, console script (`options-lab`), pytest / ruff / mypy config
├── .editorconfig                           # Consistent UTF-8 & LF/CRLF formatting across Windows, macOS & Linux
├── .github/workflows/ci.yml                # 3-OS GitHub Actions CI matrix (ubuntu-latest, macos-latest, windows-latest)
├── run.py                                  # Zero-install CLI entry point (app, watch, digest, schedule, plan, barbell, jdb, timeflies, ddo, mr, vix-curl, discover, scan, positions, options-check, profiles, test)
├── config/
│   ├── profiles.json                       # Named presets: Barbell (<= $35k) vs. Pure JDB (> $35k)
│   ├── macro_events.json                   # 2026-2027 FOMC / CPI / NFP blackout calendar for TimeFlies & Macro ETFs
│   ├── alerts.example.json                 # Template for Telegram / Discord / Desktop alerts (copy -> config/alerts.json, gitignored)
│   ├── social.example.json                 # Template for @JDB_trading X API v2 / RSS feed monitor (copy -> config/social.json, gitignored)
│   ├── positions.example.json              # Template for live open-position tracking (copy -> data/positions.json, gitignored)
│   └── watchlists/
│       ├── jdb_50.json                     # Core 50-ticker JDB watchlist
│       ├── eu_uk_leaders.json              # ~60 EU & UK liquid leaders (RR.L, RHM.DE, ENR.DE, ASML.AS, NOVO-B.CO)
│       ├── us_growth_leaders.json          # ~85 US S&P 500 & mid-cap growth/breakout leaders (GEV, VST, VRT, APP)
│       └── global_all.json                 # ~193 combined global multi-strategy universe pack
├── data/
│   ├── cache/                              # Deduplicated 30y Yahoo Finance daily OHLC cache (auto-sliced in memory; gitignored)
│   ├── quotes/                             # Live Yahoo Finance option-chain snapshots (audit trail)
│   ├── custom_tickers.json                 # User-added global tickers merged automatically into live Radar & syncs (gitignored)
│   ├── jdb_posts.json                      # Tracked @JDB_trading posts, sentiment & Engine comparisons (gitignored)
│   ├── positions.json                      # Personal live trade ledger (gitignored)
│   └── signals.db                          # SQLite state store for armed setups & alert history (gitignored)
├── docs/
│   ├── guides/                             # Trading & Strategy Glossary (glossary.md) + operator guides (how_to_read_barbell / jdb / timeflies / ddo / mean_reversion / vix_curl)
│   ├── jdb/                                # JDB strategy report, quant spec, 15y backtest & 5-point validation report
│   ├── timeflies/                          # TimeFlies strategy report, quant spec, 12y backtest & 5-point validation report
│   ├── ddo/                                # DataDrivenOptions strategy review, quant spec, 12y backtest & validation report
│   ├── mean_reversion/                     # Connors RSI(2)+IBS strategy report, quant spec, 15y backtest & validation report
│   ├── vix_curl/                           # VIX Panic Curl strategy report, quant spec, 15y backtest & validation report
│   └── research/                           # Cross-strategy comparative studies (small_account_20k_backtests.md)
├── reports/                                # Generated Markdown action plans (barbell / jdb / jdb_original / timeflies / ddo / rsi2_ibs / vix_curl / global_discovery_plan)
├── out/                                    # Generated machine-readable JSON outputs (gitignored)
├── src/
│   └── options_lab/
│       ├── cli.py                          # Wheel-safe installable CLI (`options-lab` / delegated by `run.py`)
│       ├── app/                            # Level 1 Signal-to-Entry App: db.py, market_feed.py, signal_engine.py, discovery.py, jdb_feed.py, events.py, visualizer.py, journal.py, scheduler.py, notifier.py, web.py, static/{index.html,styles.css,app.js}
│       ├── core/                           # Shared: pricing.py (Black-Scholes), data.py (smart cache), indicators.py (SMA/ATR/IBS), instruments.py, profiles.py
│       ├── strategies/
│       │   ├── jdb/                        # backtest.py, portfolio.py, advisor.py, options_check.py
│       │   ├── timeflies/                  # backtest.py, advisor.py
│       │   ├── ddo/                        # backtest.py, advisor.py (standalone weekly plan)
│       │   ├── mean_reversion/             # backtest.py, advisor.py, rsi2_ibs.py (Connors RSI(2)+IBS daily/weekly scanner & Sleeve 3)
│       │   └── vix_curl/                   # backtest.py, advisor.py (VIX Panic Curl standalone scanner)
│       └── portfolio/                      # barbell.py (small-account advisor) + positions.py (live risk/sector capacity ledger)
└── tests/                                  # 98 unit, integration, security, discovery, JDB-feed, audit & CLI E2E tests covering core, all 5 strategies, barbell, positions & Level 1 app
```

---

## 10. Documentation Index

* **Operator Guides & Complete Terminology Reference (`docs/guides/`):**
  * **[Trading & Strategy Glossary — All Terms Across All Strategies & App Codes](docs/guides/glossary.md)** *(Secular vs. Cyclical, VRP, Greeks, TimeFlies BWB/Diagonal, JDB C1–C4/Golden Pocket/Cake+Cherry, Connors RSI(2)+IBS, VIX Curl, DDO, Global Discovery & Exit Codes)*
  * [How to Read `barbell_live_action_plan.md`](docs/guides/how_to_read_barbell_action_plan.md)
  * [How to Read `jdb_live_action_plan.md`](docs/guides/how_to_read_jdb_action_plan.md)
  * [How to Read `timeflies_live_action_plan.md`](docs/guides/how_to_read_timeflies_action_plan.md)
  * [How to Read `ddo_weekly_action_plan.md`](docs/guides/how_to_read_ddo_action_plan.md)
  * [How to Read `rsi2_ibs_action_plan.md` (Connors RSI(2)+IBS)](docs/guides/how_to_read_mean_reversion_action_plan.md)
  * [How to Read `vix_curl_action_plan.md` (VIX Panic Curl)](docs/guides/how_to_read_vix_curl_action_plan.md)
* **Generated Live Action Plans (`reports/`):**
  * [Unified Small-Account Barbell Live Action Plan](reports/barbell_live_action_plan.md)
  * [Original JDB (`jdb_original`) Live Action Plan](reports/jdb_original_live_action_plan.md)
  * [JDB Live Action Plan](reports/jdb_live_action_plan.md)
  * [TimeFlies Live Action Plan](reports/timeflies_live_action_plan.md)
  * [DataDrivenOptions Weekly Action Plan](reports/ddo_weekly_action_plan.md)
  * [Connors RSI(2)+IBS Mean-Reversion Action Plan](reports/rsi2_ibs_action_plan.md)
  * [VIX Panic Curl Action Plan](reports/vix_curl_action_plan.md)
  * [Global Multi-Strategy Opportunity Discovery Plan](reports/global_discovery_plan.md)
* **Research, Specs & Pre-Live Validation Reports:**
  * JDB (`docs/jdb/`): [Strategy Report](docs/jdb/strategy_report.md) · [Quant Spec](docs/jdb/quantitative_spec.md) · [Backtest Results](docs/jdb/backtest_results_and_interpretation.md) · [Validation Report](docs/jdb/validation_report.md)
  * TimeFlies (`docs/timeflies/`): [Strategy Report](docs/timeflies/strategy_report.md) · [Quant Spec](docs/timeflies/quantitative_spec.md) · [Backtest Results](docs/timeflies/backtest_results_and_interpretation.md) · [Validation Report](docs/timeflies/validation_report.md)
  * DataDrivenOptions (`docs/ddo/`): [Strategy Review](docs/ddo/strategy_review.md) · [Quant Spec](docs/ddo/quantitative_spec.md) · [Backtest Results](docs/ddo/backtest_results.md) · [Validation Report](docs/ddo/validation_report.md)
  * Connors RSI(2)+IBS Mean Reversion (`docs/mean_reversion/`): [Strategy Report](docs/mean_reversion/strategy_report.md) · [Quant Spec](docs/mean_reversion/quantitative_spec.md) · [Backtest Results](docs/mean_reversion/backtest_results_and_interpretation.md) · [Validation Report](docs/mean_reversion/validation_report.md)
  * VIX Panic Curl (`docs/vix_curl/`): [Strategy Report](docs/vix_curl/strategy_report.md) · [Quant Spec](docs/vix_curl/quantitative_spec.md) · [Backtest Results](docs/vix_curl/backtest_results_and_interpretation.md) · [Validation Report](docs/vix_curl/validation_report.md)

---

## 11. Cross-Platform Setup (Windows / macOS / Linux), Poetry & SDLC

* **Prerequisites:**
  * **Python 3.12+** (zero third-party runtime dependencies — tested across **Windows, macOS, and Linux** via [`.github/workflows/ci.yml`](.github/workflows/ci.yml)).
  * **Poetry (`>= 1.9`)** must be installed in your environment to use `pyproject.toml`, the `options-lab` CLI entry point, and dev tooling (`pytest`, `ruff`, `mypy`):
    ```bash
    # Windows (PowerShell) / macOS / Linux (quickest via pip):
    python -m pip install --user poetry

    # Or official isolated installer (macOS / Linux):
    curl -sSL https://install.python-poetry.org | python3 -

    # Verify installation (restart terminal if `poetry` is not yet on PATH, or use `python -m poetry`):
    poetry --version
    ```
* **Option A — Poetry Packaging & Dev Tooling (`pyproject.toml`, Recommended):**
  ```bash
  poetry install                         # Installs `options-lab` CLI + dev tools (pytest, ruff, mypy)
  poetry run options-lab profiles
  poetry run options-lab app --profile small_20k
  poetry run pytest                      # Or: python run.py test
  poetry run ruff check src tests run.py # Lint check
  ```
* **Option B — Zero-Install Direct Run (No Poetry Required):**
  ```bash
  python run.py test
  python run.py app --profile small_20k
  ```
* **Cross-Platform Automation & Notifications:**
  * **Scheduler:** `python run.py schedule show --platform auto` auto-detects OS (Windows Task Scheduler `.ps1` vs. macOS/Linux `crontab`), or pass `--platform windows` / `--platform unix`.
  * **Desktop Alerts:** `desktop_notifications_enabled: true` in `config/alerts.json` dispatches native notifications via PowerShell Balloon (Windows), `osascript` (macOS), or `notify-send` (Linux).
  * **Headless Linux Safe:** Browser auto-open gracefully no-ops when no GUI display is attached (`--no-browser` also supported).
* **Testing:** Run `python run.py test` (all **98** unit, integration, security, discovery, JDB-feed, audit, cross-platform, and CLI E2E tests execute offline).
* **Operational Caveats (Level 1):**
  * Intraday quotes use Yahoo Finance's public chart endpoint (fine for 5-minute signal monitoring; not a guaranteed institutional feed).
  * Option prices in automated scans are conservative Black-Scholes estimates with skew/spread haircuts — always verify live broker Bid/Ask spreads (`< 5%` half-spread) before transmitting limit orders (broker API integration is planned for Level 2/3).
  * This software is for quantitative research, education, and disciplined decision support — **not financial advice**.

---

## 12. Roadmap (Level 1 → Level 4)

| Level | Milestone | Key Capabilities | Status |
| :---: | :--- | :--- | :---: |
| **Level 1** | **Local Signal-to-Entry Desk** | 3-tab matte-charcoal Web UI (`Today`, `Portfolio`, `Explore`), 5-min Yahoo watcher, 3 live sleeves + Global Discovery (`~193` US/EU/UK) + `@JDB_trading` feed comparator, SVG charts, risk/VRP/event guards, Tax CSV, 79 offline tests | **Complete** |
| **Level 2** | **Broker API Integration (IBKR TWS / Client Portal — Read & Stage)** | Real-time IBKR option chains, exact Bid/Ask spreads & Greeks, live portfolio/margin sync (no manual `Mark Filled`), and untransmitted draft limit orders staged in TWS for 1-click human **Transmit** | Planned |
| **Level 3** | **Guarded Automated Execution (Paper → Live)** | Auto-transmission when live Bid/Ask (`< 5%` half-spread) and `>= 5x` R/R pass, automatic OCO stop/target brackets, automated `2 DTE` / `Quick 50% TP` / `7d` exits, daily max-loss kill switch, and mandatory Paper Account soak testing | Planned |
| **Level 4** | **Mobile Companion App (iOS / Android)** | Mobile-first PWA / native companion connecting securely over encrypted tunnel (`Tailscale` / VPN + token/biometric auth): real-time push alerts for `ENTRY_SIGNAL` & exits, mobile-optimized **Today** / **Portfolio** cards, 1-tap Chart preview, quick `@JDB_trading` share-sheet import, and biometric approval for Level 2/3 staged orders | Planned |
