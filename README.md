# Options Lab — Multi-Strategy Research, Backtesting & Signal-to-Entry Suite

A modular, **zero-dependency Python 3.12** quantitative research, backtesting, and real-time **Signal-to-Entry** trading desk combining two complementary, empirically validated strategies:

1. **Sleeve 1 — Simon Black (`Plenitude Trading`) TimeFlies:** Weekly 5-leg delta-neutral theta income (`Put Diagonal` + `Call Broken Wing Butterfly`) on cash-settled European-style index options (`XSP`, `^RUT`, `^GSPC`).
2. **Sleeve 2 — JDB (`@JDB_trading`):** Higher-timeframe (Weekly/Monthly) contrarian trend & bubble-retracement convexity executed via **EU Vertical Option Spreads**, **CME Micro & Full E-Mini Futures** (`MES`/`ES`, `MNQ`/`NQ`, `M2K`/`RTY`, `MYM`, `MGC`), or **Original `@JDB_trading` Cake+Cherry** (`2/3` Linear Shares + `1/3` 3-Strike OTM Option Ladder `K1`/`K2`/`K3`).

> **Core Portfolio Rule:**
> * **Small Accounts (`<= \$35,000`):** Run **Barbell Mode** (fixed TimeFlies cash sleeve deploying `<= 1/3`–`1/2` in Buying Power + remaining capital in JDB).
> * **Larger Accounts (`> \$35,000`):** Run **Pure JDB Mode** (`100%` allocated to JDB, **no TimeFlies barbell** — unless explicitly overridden via `--force-barbell` or Custom Strategy UI).

---

## Table of Contents

1. [Strategy Comparison & Validated Highlights](#1-strategy-comparison--validated-highlights)
   - [JDB Signal Tiers Explained (Tier 1 vs. Tier 2 vs. Possible Setups & Monthly Priority)](#jdb-signal-tiers-explained-tier-1-vs-tier-2-vs-possible-setups--monthly-priority)
2. [JDB Execution Instrument Modes (`options` / `mes` / `both` / `jdb_original`)](#2-jdb-execution-instrument-modes)
3. [Level 1 Signal-to-Entry Web App & Live Watcher](#3-level-1-signal-to-entry-web-app--live-watcher)
4. [Account Profiles (`config/profiles.json`)](#4-account-profiles-configprofilesjson)
5. [Live Open-Position Ledger (`data/positions.json`)](#5-live-open-position-ledger-datapositionjson)
6. [Complete CLI Reference (`run.py`)](#6-complete-cli-reference-runpy)
7. [Weekly Operating Workflow (EU Trader)](#7-weekly-operating-workflow-eu-trader)
8. [Repository Structure](#8-repository-structure)
9. [Documentation Index](#9-documentation-index)
10. [Requirements, Testing & Caveats](#10-requirements-testing--caveats)

---

## 1. Strategy Comparison & Validated Highlights

| Dimension | Sleeve 1: Simon Black **TimeFlies** | Sleeve 2: **JDB (`@JDB_trading`)** |
| :--- | :--- | :--- |
| **Role** | Weekly theta income ("pay the bills" in calm/range-bound markets) | Multi-week directional convexity & crash-tail protection |
| **Timeframe / Cadence** | Weekly (`8/15 DTE` Thu entry → `2 DTE` Wed hard exit; auto-rolls Friday holidays like Christmas/New Year's back to Thursday per OCC/CBOE rules) | Higher-timeframe Weekly (`W`) & Monthly (`M`) closes + intraday limit fills |
| **Core Structure** | 5-leg delta-neutral: Downside Put Diagonal + Upside Call BWB | `C1` Dominant-MA breakout · `C2` `50%` Fib retracement short (`SL @ 69.44%`, target `MA200`) · `C3` Bollinger pullback/top · `C4` RSI divergence |
| **EU Trader Friendly?** | **Yes** — cash-settled European-style index options (`XSP`, `^RUT`, `^GSPC`), zero assignment / zero PRIIPs block | **Yes** — EU Vertical Debit Spreads and/or CME Micro/E-Mini Futures (`MES`/`MNQ`/`M2K`/`MGC`), zero short-stock borrow |
| **Key Risk Guardrails** | Cash sleeve separated from Deployed BP (`\$3k` cash → `<= \$1k` BP on `XSP`, or `~\$1.7k` BP on `^RUT`); `+10%` TP / `-18%` SL / `2 DTE` exit; IV cap (`RVX <= 30%`, `VIX <= 25%`) | `>= 1:5` R/R gate · `Max 2/Category` sector cap · `QQQ < Weekly EMA20` macro short-regime gate · `<= 10%` total open risk · `50%` max notional cap |
| **Validated History** | 12y (`2014–2026`, 607 cycles): `^GSPC` `PF 1.67` (`+16.4%` CAGR), `^RUT` `PF 1.46` (`+11.0%` CAGR) | 15y Weekly (50 tickers, `MaxCat=2`, `QQQ<EMA20`): Linear `+247.8%` (`PF 1.77`, `DD 23.2%`); Stressed Cake+Cherry `+184.8%` (`PF 1.88`, `DD 13.6%`) |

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

## 2. JDB Execution Instrument Modes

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

## 3. Level 1 Signal-to-Entry Web App & Live Watcher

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

### Local Web Desk (`http://127.0.0.1:8080`)
* **4-Tab Matte Charcoal Trading Desk:** Clean, zero-dependency institutional workspace (**Action Desk**, **Watchlist Radar**, **Positions & Journal**, **Signal Feed**) with persistent tab state across 15s auto-refresh and `Escape` modal dismissal.
* **Master–Detail Split Action Desk:** Compact sleeve-grouped left triage queue (**Sleeve 1 · TimeFlies** + **Sleeve 2 · JDB**, `↑`/`↓` keyboard navigation) paired with a sticky right **Trade Inspector** showing humanized setup labels, **Max Possible Return (`% on BP` / `$` / `R` / `% Acct`)**, **★ Most Efficient Vehicle** suggestion, inline piecewise **Mini-Viz + Simulated Strategy PnL**, multi-line **Execution Ticket** with **1-click Copy**, and **1-Click "Mark Filled"** (all 6 instrument types) + **Dismiss**.
* **Hard Risk & Event Guards:** Always-on **`BLOCKED_HELD`** guard on already-open tickers, **Hard `VRP < 0` TimeFlies Guard** (`STAND DOWN — NEG VRP`), **Earnings & Macro Event Blackout Guard** (`FOMC`/`CPI`/`NFP` from `config/macro_events.json` + Yahoo single-stock earnings), and **Custom Strategy Modal** (`Both`, `JDB Only`, `TimeFlies Only` + `auto`/`emini`/`mes`/`options`/`both`/`jdb_original`).
* **Interactive Entry Visualizer & Broker Quote Auditor:** Click **Full Chart & Spread Audit** on any JDB setup for a pure-SVG candlestick chart (`EMA20`, `SMA50/200`, `BB20`, Risk/Reward zones) plus an interactive **Broker Quote Auditor & Spread Narrower** (`Full JDB` / `Medium` / `Tight 1R-Fit` presets + live Bid/Ask R/R & spread `%` audit); click on TimeFlies for the 2-DTE 5-leg **Payoff Tent** with `+10% TP` / `-18% SL` lines and breakevens.
* **Positions, Performance Journal, Net Beta Risk & EU Tax CSV Export:** Live **Current Unrealized Return (`% on BP` / `$` / `R`)** and **Max Potential (`R/R`, `$`, `% on BP`)** across all open positions (exact mark for linear/micros/E-Minis, Black-Scholes/tent estimate for options), **Quick 50% TP** close suggestions, **Portfolio Net Beta & Cross-Sector Correlation Check** (`6.0%` correlated equity directional cap bar + `⚠ Corr Cap` candidate badges), **Open + Realized Sleeve Attribution**, inline **Realized Equity Curve SVG**, and 1-click **Export Tax CSV** (`/api/journal/export.csv`).
* **Automated Weekly Digests & Built-In Scheduler:** Auto-dispatches a **Thursday TimeFlies Digest** (`19:30 CET / 13:30 ET`) and runs a **Friday Post-Close Slow Sync + JDB Digest** (`22:15 CET / 16:15 ET`) while the app is running, plus an on-demand **Send Digest** button (`POST /api/actions/send-digest`) and `python run.py schedule` Windows Task Scheduler helper.
* **Security:** Bound strictly to `127.0.0.1` with JSON-only + `X-OptionsLab-Client` + localhost `Origin` CSRF protection on all `POST /api/*` routes.

### Push Notifications (Optional)
Copy [`config/alerts.example.json`](config/alerts.example.json) to `config/alerts.json` (gitignored) or set environment variables (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `DISCORD_WEBHOOK_URL`) to enable **Telegram**, **Discord**, **Windows Desktop Balloon**, and **Browser Push** alerts. Off-hours/weekend startup polls tag alerts `(Market Closed — Last Session)` and suppress noisy external pushes.

---

## 4. Account Profiles (`config/profiles.json`)

| Profile | Mode | Account | TimeFlies Sleeve (Target BP) | JDB Risk (`1R`) | JDB Instrument |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`small_20k`** *(default)* | `BARBELL` | `\$20,000` | `\$3,000` (`<= \$1,000` → `1x XSP`) | `3.0%` (`\$510`) | `both` |
| **`small_20k_rut`** | `BARBELL` | `\$20,000` | `\$3,000` (`<= \$1,700` → `1x ^RUT`) | `3.0%` (`\$510`) | `both` |
| **`small_20k_original`** | `BARBELL` | `\$20,000` | `\$3,000` (`<= \$1,000` → `1x XSP`) | `3.0%` (`\$510`) | `jdb_original` |
| **`jdb_original_100k`** | `JDB ONLY` | `\$100,000` | None (`\$0`) | `1.0%` (`\$1,000`) | `jdb_original` |
| **`jdb_original_200k`** | `JDB ONLY` | `\$200,000` | None (`\$0`) | `1.5%` (`\$3,000`) | `jdb_original` |
| **`jdb_mes_200k`** | `JDB ONLY` | `\$200,000` | None (`\$0`) | `2.0%` (`\$4,000`) | `mes` |

---

## 5. Live Open-Position Ledger (`data/positions.json`)

Your personal live trades live in `data/positions.json` (gitignored; see [`config/positions.example.json`](config/positions.example.json)). Both the **Barbell Markdown report** (Section `1B`) and the **Live Signal Engine** read this file automatically to:
* Deduct active JDB risk from your `10%` open-risk ceiling and TimeFlies BP from your cash sleeve.
* Flag **`[ALREADY_HELD]`** tickers and **`[SECTOR_FULL(2/2)]`** categories in weekly reports.
* Block duplicate/over-limit `ENTRY_SIGNAL` alerts in the live watcher (`BLOCKED_HELD`, `BLOCKED_SECTOR`, `BLOCKED_RISK`, `BLOCKED_OPEN`).
* Track cumulative realized PnL across closed trades.

---

## 6. Complete CLI Reference (`run.py`)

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
```

### Live Position Tracking & Pre-Trade Option Quote Gate
```powershell
# Manage live trades in data/positions.json
python run.py positions list
python run.py positions add --sleeve jdb --symbol IWM --category US_Indices --instrument cme_micro_future --direction short --qty 1 --bp 900 --risk 467 --notes "1x M2K @ 2804 SL 2897"
python run.py positions close --id JDB-2026-12-13-IWM --pnl 650

# Audit live broker Bid/Ask option quotes against JDB's >= 1:5 intrinsic R/R gate
python run.py options-check --json data/quotes/live_option_quotes_2026_12_11.json --mode spread --fill ask

# Run full unit, integration & E2E test suite (46 tests)
python run.py test
```

---

## 7. Weekly Operating Workflow (EU Trader)

1. **Daily / Intraday (`15:30–22:00 CET`):** Keep `python run.py app --profile small_20k` (or your chosen strategy) running. Act on **`ENTRY_SIGNAL`** cards (e.g., Tier 2 `C2 50%` bounces, `EXIT_SL`, `HANDOFF_K1`), verify live Bid/Ask in IBKR before sending limit orders, and click **Mark Filled** to keep `data/positions.json` synchronized.
2. **Thursday Late Session (`19:30–22:00 CET` / `13:30–16:00 ET`) — TimeFlies Window:** If `^RVX <= 30%` / `^VIX <= 25%` and no TimeFlies trade is currently open, the app fires a TimeFlies `ENTRY_SIGNAL`. Enter **Combo A** (Put Diagonal) + **Combo B** (Call BWB) as mid-price limit orders, set `+10%` BP TP / `-18%` BP SL alerts, and mark filled so Wednesday `2 DTE` exit alerts fire automatically.
3. **Friday After Close / Weekend — Weekly Refresh:** Click **Refresh Yahoo** + **Sync Weekly Setups** in the Web UI (or run `python run.py plan --profile <name> --refresh-cache`) to refresh completed Weekly/Monthly candles and arm next week's levels.

---

## 8. Repository Structure

```text
Options/
├── run.py                                  # Single CLI entry point (app, watch, plan, barbell, jdb, timeflies, positions, options-check, profiles, test)
├── config/
│   ├── profiles.json                       # Named presets: Barbell (<= $35k) vs. Pure JDB (> $35k)
│   ├── macro_events.json                   # 2026-2027 FOMC / CPI / NFP blackout calendar for TimeFlies & Macro ETFs
│   ├── alerts.example.json                 # Template for Telegram / Discord / Windows Balloon alerts (copy -> config/alerts.json, gitignored)
│   ├── positions.example.json              # Template for live open-position tracking (copy -> data/positions.json, gitignored)
│   └── watchlists/
│       └── jdb_50.json                     # 50-ticker JDB watchlist (19 directly observed + 31 macro/sector peers)
├── data/
│   ├── cache/                              # Deduplicated 30y Yahoo Finance daily OHLC cache (auto-sliced in memory; gitignored)
│   ├── quotes/                             # Live Yahoo Finance option-chain snapshots (audit trail)
│   ├── positions.json                      # Personal live trade ledger (gitignored)
│   └── signals.db                          # SQLite state store for armed setups & alert history (gitignored)
├── docs/
│   ├── guides/                             # Operator guides (how_to_read_barbell / jdb / timeflies)
│   ├── jdb/                                # JDB strategy report, quant spec, 15y backtest & 5-point validation report
│   └── timeflies/                          # TimeFlies strategy report, quant spec, 12y backtest & 5-point validation report
├── reports/                                # Generated weekly Markdown action plans (barbell / jdb / jdb_original / timeflies)
├── out/                                    # Generated machine-readable JSON outputs (gitignored)
├── src/
│   └── options_lab/
│       ├── app/                            # Level 1 Signal-to-Entry App: db.py, market_feed.py, signal_engine.py, events.py, visualizer.py, journal.py, scheduler.py, notifier.py, web.py, static/index.html
│       ├── core/                           # Shared: pricing.py (Black-Scholes), data.py (smart cache), instruments.py (spreads + CME futures + JDB original), profiles.py
│       ├── strategies/
│       │   ├── jdb/                        # backtest.py, portfolio.py, advisor.py, options_check.py
│       │   └── timeflies/                  # backtest.py, advisor.py
│       └── portfolio/                      # barbell.py (small-account advisor) + positions.py (live risk/sector capacity ledger)
└── tests/                                  # 46 unit, integration & CLI E2E tests covering core, strategies, barbell, positions & Level 1 app
```

---

## 9. Documentation Index

* **Operator Guides (`docs/guides/`):**
  * [How to Read `barbell_live_action_plan.md`](docs/guides/how_to_read_barbell_action_plan.md)
  * [How to Read `jdb_live_action_plan.md`](docs/guides/how_to_read_jdb_action_plan.md)
  * [How to Read `timeflies_live_action_plan.md`](docs/guides/how_to_read_timeflies_action_plan.md)
* **Generated Live Action Plans (`reports/`):**
  * [Unified Small-Account Barbell Live Action Plan](reports/barbell_live_action_plan.md)
  * [Original JDB (`jdb_original`) Live Action Plan](reports/jdb_original_live_action_plan.md)
  * [JDB Live Action Plan](reports/jdb_live_action_plan.md)
  * [TimeFlies Live Action Plan](reports/timeflies_live_action_plan.md)
* **Research, Specs & Pre-Live Validation Reports:**
  * JDB (`docs/jdb/`): [Strategy Report](docs/jdb/strategy_report.md) · [Quant Spec](docs/jdb/quantitative_spec.md) · [Backtest Results](docs/jdb/backtest_results_and_interpretation.md) · [Validation Report](docs/jdb/validation_report.md)
  * TimeFlies (`docs/timeflies/`): [Strategy Report](docs/timeflies/strategy_report.md) · [Quant Spec](docs/timeflies/quantitative_spec.md) · [Backtest Results](docs/timeflies/backtest_results_and_interpretation.md) · [Validation Report](docs/timeflies/validation_report.md)

---

## 10. Requirements, Testing & Caveats

* **Runtime:** Python **3.12+** standard library only — **zero `pip install` packages required**.
* **Testing:** Run `python run.py test` (all **46** unit, integration, and CLI E2E tests execute offline).
* **Operational Caveats (Level 1):**
  * Intraday quotes use Yahoo Finance's public chart endpoint (fine for 5-minute signal monitoring; not a guaranteed institutional feed).
  * Option prices in automated scans are conservative Black-Scholes estimates with skew/spread haircuts — always verify live broker Bid/Ask spreads (`< 5%` half-spread) before transmitting limit orders (broker API integration is planned for Level 2/3).
  * This software is for quantitative research, education, and disciplined decision support — **not financial advice**.
