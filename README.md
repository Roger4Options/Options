# Options Lab — Multi-Strategy Research, Backtesting & Signal-to-Entry Suite

A modular, **zero-dependency Python 3.12** quantitative research, backtesting, and local **Signal-to-Entry** trading desk combining three complementary live Web App sleeves, global multi-lens opportunity discovery (`~193` US/EU/UK leaders), an `@JDB_trading` feed comparator, and four standalone CLI research scanners.

> **Core Portfolio Rule:**
> * **Small Accounts (`<= $35,000`):** Run **Barbell Mode** (fixed TimeFlies cash sleeve deploying `<= 1/3`–`1/2` in Buying Power + remaining capital in JDB + Connors `RSI(2)+IBS` on idle cash).
> * **Larger Accounts (`> $35,000`):** Run **Pure JDB Mode** (`100%` allocated to JDB, **no TimeFlies barbell** — unless overridden via `--force-barbell` or the Web UI Settings modal).

---

## 1. Quick Start (Windows / macOS / Linux)

**Prerequisites:** Python **3.12+** (zero third-party runtime packages; tested on Ubuntu, macOS, and Windows via [`.github/workflows/ci.yml`](.github/workflows/ci.yml)).

### Option A — Zero-Install Direct Run
```bash
# Launch the local Signal-to-Entry Web Desk (http://127.0.0.1:8080) + 5-min background watcher
python run.py app --profile small_20k

# Generate a weekly Markdown action plan in reports/
python run.py plan --profile small_20k --refresh-cache

# Run the full offline test suite (160 Python tests)
python run.py test
```

### Option B — Poetry Packaging & Dev Tooling (Recommended)
Install Poetry (`>= 1.9`) once if not already present:
```bash
python -m pip install --user poetry   # Or: curl -sSL https://install.python-poetry.org | python3 -
poetry install                        # Installs `options-lab` CLI + pytest, ruff, mypy
```
Then run via the installed entry point or module:
```bash
poetry run options-lab app --profile small_20k
poetry run python -m options_lab profiles
poetry run pytest                                           # 160 Python tests (offline)
poetry run ruff check src tests run.py
poetry run mypy src
node --test tests/js/formatters.test.mjs tests/js/modules.test.mjs  # 9 JS unit tests
```

---

## 2. Strategies & Sleeves at a Glance

| Sleeve / Scanner | Role & Cadence | Execution Vehicle (EU-Friendly) | Audited Headline Metrics | Deep Guide |
| :--- | :--- | :--- | :--- | :--- |
| **Sleeve 1 · TimeFlies** *(Web + CLI)* | Weekly delta-neutral theta income (`8/15 DTE` Thu → `2 DTE` Wed; hard `VRP >= 0` & IV cap) | 5-leg `XSP` / `^RUT` / `^GSPC` (Put Diagonal + Call BWB) | 12y (`607` cycles): `^GSPC` `PF 1.67` (`+16.4%` CAGR, `15.7%` DD); `^RUT` (`RVX<=30`) `PF 1.57` | [Strategies Guide](docs/guides/strategies_and_instruments.md#1-strategy-comparison--validated-highlights) · [Docs](docs/timeflies/backtest_results_and_interpretation.md) |
| **Sleeve 2 · JDB** *(Web + CLI)* | Weekly/Monthly convexity (`C1` Dominant MA, `C2` `50%–61.8%` Fib traps, `C3` BB, `C4` RSI div; `>= 5x` R/R, `M > W` priority) | `auto` / EU Vertical Spreads / CME Micros (`MES`/`MNQ`/`M2K`/`MYM`/`MGC`) / E-Minis / `jdb_original` Cake+Cherry | 15y W (`50` tickers, zero look-ahead, full MTM DD): Unfiltered CC `+335.2%` (`PF 1.49`, `36.0%` DD); Regime-filtered (`QQQ<EMA20`, `MaxCat=2`) Linear `PF 1.67` (`20.3%` DD), CC `PF 1.99` (`15.4%` DD) | [JDB Tiers & Modes](docs/guides/strategies_and_instruments.md#2-jdb-signal-tiers-explained-tier-1-vs-tier-2-vs-possible-setups--monthly-priority) · [Docs](docs/jdb/backtest_results_and_interpretation.md) |
| **Sleeve 3 · Connors `RSI(2)+IBS`** *(Web + CLI)* | Daily EOD / Weekly bull-dip overlay (`Close > SMA200`, `RSI(2) < 10`, `IBS < 0.25`, `2.7–3.2d` avg hold) | 1-leg CME Micro Futures (`MES`, `MYM`, `MGC`, `MNQ`, `M2K`) | 15y (`$20k` net): `SPY/MES` `PF 2.36` (`76.7%` WR, `6.8%` DD), `DIA/MYM` `PF 2.27`, `GLD/MGC` `PF 1.95` | [Mean-Reversion Guide](docs/guides/strategies_and_instruments.md#3-connors-rsi2--ibs-mean-reversion-explained-sleeve-3--web-app--cli) · [Docs](docs/mean_reversion/backtest_results_and_interpretation.md) |
| **VIX Panic Curl** *(CLI)* | Post-panic IV-crush handover (`^VIX >= 25` curling `-5%` off 5d peak while TimeFlies is OFF) | `B1` `XSP` 10-pt Put Spread or `B2` `1x MES` bounce | 15y (`$20k` net): `B1` `PF 1.54` (`85.6%` WR, `+5.0%` CAGR); `B2` `PF 1.44` (`$315` 15y fees) | [VIX Curl Guide](docs/guides/strategies_and_instruments.md#4-vix-panic-curl-explained-standalone-cli--high-iv-handover) · [Docs](docs/vix_curl/backtest_results_and_interpretation.md) |
| **DataDrivenOptions (`DDO`)** *(CLI)* | Weekly index options (`DDO_CPS`, `DDO_BWBF`, `DDO_1122`) | European index spreads (`^GSPC` / `XSP`) | 12y research & `$20k` sizing comparison | [How to Read](docs/guides/how_to_read_ddo_action_plan.md) · [Docs](docs/ddo/backtest_results_and_interpretation.md) |
| **Defined-Risk Jade Lizard** *(CLI)* | Selective zero-upside-risk premium (`Credit >= Call Width`, `VRP >= 0`, `Close > SMA200`; presets: `standard`, `mid_28dte`, `fast_21dte`, `high_iv`) | 4-leg `XSP` / `^GSPC` (Short Put Spread + Narrow Call Spread) | 12y (`$20k` `XSP` net): `standard` `PF 6.48` (`+4.2%` CAGR, `5.8%` DD); `mid_28dte` `PF 10.52` (`+6.4%`); `fast_21dte` `PF 6.49` (`+12.9%` CAGR, `7.9%` DD) | [How to Read](docs/guides/how_to_read_jade_lizard_action_plan.md) · [Docs](docs/jade_lizard/backtest_results_and_interpretation.md) |
| **Hybrid Asset Allocation (`HAA` / `BAA-G12`)** *(CLI)* | Monthly `TIP`-canary base-collateral rotation (`1×/month`, Return Stacking underneath options sleeves; presets: `balanced`, `growth`, `baa_g12`) | EU UCITS ETFs (`CSPX`, `EQQQ`, `IWDA`, `EIMI`, `SGLD`, `IDTM`, `IB01` / `XEON`) | 18.6y (`2008–2026` TR net): `balanced` `+9.8%` CAGR (`9.3%` DD, `7.8%` last 12y, `18/19` green, `+3.6%` in `2022`); `growth` `+10.8%` (`19/19` green) | [How to Read](docs/guides/how_to_read_haa_action_plan.md) · [Docs](docs/haa/backtest_results_and_interpretation.md) |

> **Full walkthroughs:** See [Strategies, Signal Tiers & Execution Instruments](docs/guides/strategies_and_instruments.md) for JDB Tier 1/Tier 2/Monthly priority rules, instrument mode selection (`auto`/`options`/`mes`/`emini`/`both`/`jdb_original`), and CME futures contract specs — and [Trading & Strategy Glossary](docs/guides/glossary.md) for every plain-English term (`Secular`, `VRP`, `IBS`, `Golden Pocket`, `1R`, `Cake+Cherry`, `GBp`, exit codes).

---

## 3. Account Profiles (`config/profiles.json`)

| Profile | Mode | Account | TimeFlies Sleeve (Target BP) | JDB Risk (`1R`) | JDB Instrument |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`small_20k`** *(default)* | `BARBELL` | `$20,000` | `$3,000` (`<= $1,000` → `1x XSP`) | `3.0%` (`$510`) | `both` |
| **`small_20k_rut`** | `BARBELL` | `$20,000` | `$3,000` (`<= $1,700` → `1x ^RUT`) | `3.0%` (`$510`) | `both` |
| **`small_20k_original`** | `BARBELL` | `$20,000` | `$3,000` (`<= $1,000` → `1x XSP`) | `3.0%` (`$510`) | `jdb_original` |
| **`jdb_original_100k`** | `JDB ONLY` | `$100,000` | None (`$0`) | `1.0%` (`$1,000`) | `jdb_original` |
| **`jdb_original_200k`** | `JDB ONLY` | `$200,000` | None (`$0`) | `1.5%` (`$3,000`) | `jdb_original` |
| **`jdb_mes_200k`** | `JDB ONLY` | `$200,000` | None (`$0`) | `2.0%` (`$4,000`) | `mes` |

Personal runtime files are gitignored — copy templates when needed:
* Live trade ledger: [`config/positions.example.json`](config/positions.example.json) → `data/positions.json`
* Push alerts (Telegram / Discord / native OS desktop): [`config/alerts.example.json`](config/alerts.example.json) → `config/alerts.json`
* `@JDB_trading` X API v2 / RSS feed: [`config/social.example.json`](config/social.example.json) → `config/social.json`

---

## 4. CLI Reference (`run.py` / `options-lab`)

### Web Desk, Live Watcher, Digests & OS Scheduler
```bash
python run.py app --profile small_20k                              # Web UI (http://127.0.0.1:8080) + 5-min watcher
python run.py app --strategy both --account 20000 --jdb-instrument auto
python run.py watch --profile small_20k --once                     # Single headless poll tick
python run.py digest --profile small_20k --type auto --send        # Send Thursday TF / Friday JDB digest
python run.py schedule show --platform auto                        # Windows Task Scheduler .ps1 or Unix crontab
python run.py schedule export-ps1 --profile small_20k --out out/install_options_lab_tasks.ps1
```

### Weekly Action Plans & Standalone Scanners (`reports/`)
```bash
python run.py profiles                                             # List all account presets
python run.py plan --profile small_20k --refresh-cache             # Smart router (<= $35k Barbell, > $35k Pure JDB)
python run.py jdb --account 100000 --risk 0.01 --instrument jdb_original --md-out reports/jdb_original_live_action_plan.md
python run.py timeflies --profile small_20k_rut --refresh-cache
python run.py mr --account 20000                                   # Connors RSI(2)+IBS -> reports/rsi2_ibs_action_plan.md
python run.py vix-curl --account 20000                             # VIX Panic Curl -> reports/vix_curl_action_plan.md
python run.py ddo --symbol ^GSPC --account 20000                   # DataDrivenOptions -> reports/ddo_weekly_action_plan.md
python run.py jade-lizard --preset all --symbol XSP --account 20000  # Defined-Risk Jade Lizard (presets: standard|mid_28dte|fast_21dte|high_iv|all)
python run.py haa --preset all --account 20000 --deposit 1000        # Monthly HAA / BAA EU UCITS Collateral -> reports/haa_monthly_action_plan.md
```

### Global Discovery, `@JDB_trading` Feed, Positions & Quote Audit
```bash
python run.py discover --universe eu_uk_leaders --account 20000    # Multi-lens EU/UK/US scan -> reports/global_discovery_plan.md
python run.py scan RR.L RHM.DE GEV --account 20000                 # Instant 3-lens inspection of any global tickers
python run.py scan --search "Rolls Royce" --add                    # Search globally & add to data/custom_tickers.json
python run.py jdb-feed add --text '$PLTR 50% fib short @ 165 SL 180 Tgt 110' --auto-add
python run.py jdb-feed sync                                        # Sync X API v2 / RSS -> reports/jdb_feed_comparison.md
python run.py positions list                                       # View live ledger (also: positions add / close)
python run.py options-check --json data/quotes/live_option_quotes_2026_12_11.json --mode spread --fill ask
python run.py test                                                 # Run all 160 offline Python tests
```

---

## 5. Architecture & Repository Map

Options Lab runs a **Two-Clock Architecture** backed by SQLite (`data/signals.db`): the **Slow Clock** arms higher-timeframe setups (dropping incomplete bars, enforcing `M > W` priority and `VRP >= 0`), while the **Fast Clock** polls 5-minute intraday quotes during NYSE hours (`09:30–16:05 ET`, exact DST + holidays) to drive the **3-tab local Web Desk** (`Today`, `Portfolio`, `Explore`), live exit alerts (`EXIT_SL`, `QUICK_TP_50`, `HANDOFF_K1`, `TARGET_HIT`, `EXIT_2DTE`, `EXIT_TIME`), strategy-aware SVG charts, and Tax CSV exports. The HTTP server binds strictly to `127.0.0.1` with `Host` DNS-rebinding, `Origin` + `X-OptionsLab-Client` CSRF, CSP headers, and watchlist path-containment guards. See [Web Desk, Features & Workflow Guide](docs/guides/web_app_and_features.md) for the full 12-feature catalog, state machine, EU operating cadence, and Level 1–4 roadmap.

```text
Options/
├── pyproject.toml                   # Poetry packaging, `options-lab` CLI, pytest / ruff / mypy config
├── run.py                           # Zero-install CLI dispatcher (delegates to `options_lab.cli`)
├── .github/workflows/ci.yml         # 3-OS x Python 3.12/3.13 CI: ruff, mypy, pytest + coverage floor, JS tests, wheel smoke test
├── config/
│   ├── profiles.json                # Account presets (Barbell <= $35k vs. Pure JDB > $35k)
│   ├── macro_events.json            # FOMC / CPI / NFP blackout calendar
│   ├── *.example.json               # Templates for alerts.json, social.json, positions.json
│   └── watchlists/                  # jdb_50.json, eu_uk_leaders.json, us_growth_leaders.json (`global_all` dynamic)
├── data/                            # Local state (gitignored except quotes/): cache/, signals.db, positions.json, custom_tickers.json, jdb_posts.json
├── docs/                            # Guides, glossary, strategy specs, audited backtests & validation reports
├── reports/                         # Generated Markdown action plans
├── src/options_lab/
│   ├── __main__.py & cli.py         # Installable CLI (`options-lab` / `python -m options_lab`)
│   ├── core/                        # paths, calendar, pricing, data, http, indicators, instruments, metrics, profiles, storage, types
│   ├── portfolio/                   # barbell.py (small-account router) + positions.py (PositionSpec & live risk ledger)
│   ├── strategies/
│   │   ├── base.py                  # Uniform StrategyAdapter Protocol & 7-strategy registry
│   │   ├── jdb/                     # backtest, portfolio, advisor, report, options_check
│   │   ├── timeflies/               # backtest, advisor
│   │   ├── mean_reversion/          # backtest, advisor, rsi2_ibs (Sleeve 3)
│   │   ├── vix_curl/                # backtest, advisor (CLI)
│   │   ├── ddo/                     # backtest, advisor (CLI)
│   │   ├── jade_lizard/             # backtest, advisor (CLI — Defined-Risk Jade Lizard)
│   │   └── haa/                     # backtest, advisor (CLI — HAA / BAA-G12 Monthly Collateral)
│   └── app/                         # Level 1 Desk: db, market_feed, sync, watcher, signal_engine, valuation, journal,
│       └── static/                  # discovery, jdb_feed, jdb_feed_parser, events, visualizer, scheduler, notifier, web, http_router
│           ├── index.html & styles.css
│           └── app.js + js/{a11y,api,formatters,charts,action_desk,discovery,jdb_feed,portfolio,modals}.js
└── tests/                           # 160 offline Python tests + 9 Node JS tests (tests/js/*.test.mjs)
```

---

## 6. Documentation Index

* **Core Guides (`docs/guides/`):**
  * [Daily, Weekly & Monthly Operating Cadence (EU / CET)](docs/guides/operating_cadence.md) *(Exact 5-min daily, 15-min weekly, 10-min monthly Return-Stacking routine)*
  * [Strategies, Signal Tiers & Execution Instruments](docs/guides/strategies_and_instruments.md) *(JDB Tiers, `M > W` Priority, Connors `RSI(2)+IBS`, VIX Curl, Instrument Modes & CME Futures)*
  * [Level 1 Web Desk, 12-Feature Catalog, Workflow & Roadmap](docs/guides/web_app_and_features.md)
  * [Trading & Strategy Glossary](docs/guides/glossary.md) *(Plain-English definitions across all 7 strategies & app codes)*
  * Action Plan Readers: [Barbell](docs/guides/how_to_read_barbell_action_plan.md) · [JDB](docs/guides/how_to_read_jdb_action_plan.md) · [TimeFlies](docs/guides/how_to_read_timeflies_action_plan.md) · [Mean Reversion](docs/guides/how_to_read_mean_reversion_action_plan.md) · [VIX Curl](docs/guides/how_to_read_vix_curl_action_plan.md) · [DDO](docs/guides/how_to_read_ddo_action_plan.md) · [Jade Lizard](docs/guides/how_to_read_jade_lizard_action_plan.md) · [HAA](docs/guides/how_to_read_haa_action_plan.md)
* **Research, Quant Specs, Backtests & Validation:**
  * **JDB (`docs/jdb/`):** [Strategy Report](docs/jdb/strategy_report.md) · [Quant Spec](docs/jdb/quantitative_spec.md) · [Backtest Results](docs/jdb/backtest_results_and_interpretation.md) · [Validation](docs/jdb/validation_report.md)
  * **TimeFlies (`docs/timeflies/`):** [Strategy Report](docs/timeflies/strategy_report.md) · [Quant Spec](docs/timeflies/quantitative_spec.md) · [Backtest Results](docs/timeflies/backtest_results_and_interpretation.md) · [Validation](docs/timeflies/validation_report.md)
  * **Connors `RSI(2)+IBS` (`docs/mean_reversion/`):** [Strategy Report](docs/mean_reversion/strategy_report.md) · [Quant Spec](docs/mean_reversion/quantitative_spec.md) · [Backtest Results](docs/mean_reversion/backtest_results_and_interpretation.md) · [Validation](docs/mean_reversion/validation_report.md)
  * **VIX Panic Curl (`docs/vix_curl/`):** [Strategy Report](docs/vix_curl/strategy_report.md) · [Quant Spec](docs/vix_curl/quantitative_spec.md) · [Backtest Results](docs/vix_curl/backtest_results_and_interpretation.md) · [Validation](docs/vix_curl/validation_report.md)
  * **DataDrivenOptions (`docs/ddo/`):** [Strategy Report](docs/ddo/strategy_report.md) · [Quant Spec](docs/ddo/quantitative_spec.md) · [Backtest Results](docs/ddo/backtest_results_and_interpretation.md) · [Validation](docs/ddo/validation_report.md)
  * **Defined-Risk Jade Lizard (`docs/jade_lizard/`):** [Strategy Report](docs/jade_lizard/strategy_report.md) · [Quant Spec](docs/jade_lizard/quantitative_spec.md) · [Backtest Results](docs/jade_lizard/backtest_results_and_interpretation.md) · [Validation](docs/jade_lizard/validation_report.md)
  * **Hybrid Asset Allocation (`docs/haa/`):** [Strategy Report](docs/haa/strategy_report.md) · [Quant Spec](docs/haa/quantitative_spec.md) · [Backtest Results](docs/haa/backtest_results_and_interpretation.md) · [Validation](docs/haa/validation_report.md)
  * **Cross-Strategy Study:** [Small-Account `$20,000` Backtests](docs/research/small_account_20k_backtests.md)
* **Generated Action Plans (`reports/`):** [Barbell](reports/barbell_live_action_plan.md) · [JDB Original](reports/jdb_original_live_action_plan.md) · [JDB](reports/jdb_live_action_plan.md) · [TimeFlies](reports/timeflies_live_action_plan.md) · [Connors RSI(2)+IBS](reports/rsi2_ibs_action_plan.md) · [VIX Curl](reports/vix_curl_action_plan.md) · [DDO](reports/ddo_weekly_action_plan.md) · [Jade Lizard](reports/jade_lizard_action_plan.md) · [HAA](reports/haa_monthly_action_plan.md) · [Global Discovery](reports/global_discovery_plan.md)

---

## 7. Operational Caveats

* **Quotes & Option Pricing (Level 1):** Intraday quotes use Yahoo Finance's public chart endpoint (suitable for 5-minute signal monitoring, not an institutional tick feed). Automated option prices are conservative Black-Scholes estimates — always verify live broker Bid/Ask spreads (`< 5%` half-spread) before transmitting limit orders.
* **Cross-Platform Behavior:** Native desktop alerts use PowerShell Balloon (Windows), `osascript` (macOS), or `notify-send` (Linux); headless Linux safely skips browser auto-open (`--no-browser` also supported).
* **Disclaimer:** Quantitative research, education, and disciplined decision support — **not financial advice**.
