# Options Lab — Multi-Strategy Research, Backtesting & Signal-to-Entry Suite

A modular, **zero-dependency Python 3.12** quantitative research, backtesting, and local **Signal-to-Entry** trading desk where a single launch (`python run.py app`) assesses **all 6 strategies** (`HAA`, `JDB`, `TimeFlies`, `Connors RSI(2)+IBS`, `Jade Lizard`, and `VIX Panic Curl`) in one unified **Today** dashboard alongside **read-only IBKR Flex + Paper TWS live chains/MTM**, global opportunity discovery (`~210` US/EU/UK leaders & 17 CME futures), and an `@JDB_trading` feed comparator.

> **Core Portfolio Rule:**
> * **Default `$20,000` Core (`small_20k`):** Runs **`JDB ONLY`** (`100%` allocated to JDB — EU Spreads & CME Micros — backed by monthly **HAA Collateral** plus **Connors `RSI(2)+IBS`** and **VIX Panic Curl** event sleeves; **TimeFlies disabled** by default).
> * **Opt-In Small-Account Barbell (`<= $35,000`):** Available via `small_20k_rut` / `small_20k_original` or the Web UI Settings modal (fixed TimeFlies cash sleeve + JDB + Connors `RSI(2)+IBS`).
> * **Larger Accounts (`> $35,000`):** Run **Pure JDB Mode** (`100%` allocated to JDB, **no TimeFlies barbell** — unless overridden via `--force-barbell` or Web UI Settings).

---

## 1. Quick Start (Windows / macOS / Linux)

**Prerequisites:** Python **3.12+** (zero third-party runtime packages; tested on Ubuntu, macOS, and Windows via [`.github/workflows/ci.yml`](.github/workflows/ci.yml)).

### Option A — Zero-Install Direct Run
```bash
# Launch the local Signal-to-Entry Web Desk (http://127.0.0.1:8080) + 5-min background watcher
python run.py app --profile small_20k

# Generate a weekly Markdown action plan in reports/
python run.py plan --profile small_20k --refresh-cache

# Run the full offline test suite (217 Python tests)
python run.py test
```

### Option B — Poetry Packaging & Dev Tooling (Recommended)
Install Poetry (`>= 1.9`) once if not already present:
```bash
python -m pip install --user poetry   # Or: curl -sSL https://install.python-poetry.org | python3 -
poetry install                        # Installs `options-lab` CLI + pytest, ruff, mypy
# Optional: poetry install --with ibkr  (adds `ib-async` for read-only Paper TWS live option chains & MTM)
```
Then run via the installed entry point or module:
```bash
poetry run options-lab app --profile small_20k
poetry run python -m options_lab profiles
poetry run pytest                                           # 217 Python tests (offline)
poetry run ruff check src tests run.py
poetry run mypy src
node --test tests/js/formatters.test.mjs tests/js/modules.test.mjs  # 13 JS unit tests
```

---

## 2. Strategies & Sleeves at a Glance

| Sleeve / Scanner | Role & Cadence | Execution Vehicle (EU-Friendly) | Audited Headline Metrics | Deep Guide |
| :--- | :--- | :--- | :--- | :--- |
| **Sleeve 1 · TimeFlies** *(Opt-in Barbell · Web + CLI)* | Weekly delta-neutral theta income (`8/15 DTE` Thu → `2 DTE` Wed; hard `VRP >= 0`, IV cap + `2-pt` cooldown hysteresis; OFF on default `small_20k`) | 5-leg `XSP` / `^RUT` / `^GSPC` (Put Diagonal + Call BWB) | 12y (`607` cycles): `^GSPC` `PF 1.67` (`+16.4%` CAGR, `15.7%` DD); `^RUT` (`RVX<=30`) `PF 1.57` | [Strategies Guide](docs/guides/strategies_and_instruments.md#1-strategy-comparison--validated-highlights) · [Docs](docs/timeflies/backtest_results_and_interpretation.md) |
| **Sleeve 2 · JDB** *(Core · Web + CLI)* | Weekly/Monthly convexity (`C1` Dominant MA, `C2` `55%` Golden Pocket Fib traps / `78%` SL / `2.5%` stop buffer, `C3` BB, `C4` RSI div; `>= 5x` R/R, `M > W` priority, `±1.5%` short-regime & `1.0%` live entry hysteresis) | `auto` / EU Vertical Spreads / 17 CME Continuous Futures (`cme_futures.json`) & ETF Micros (`MES`/`MNQ`/`M2K`/`MYM`/`MGC`) / E-Minis / `jdb_original` Cake+Cherry | 15y W (`50` tickers, zero look-ahead): `55%/78%/2.5%` hysteresis (`2%` risk, `QQQ<EMA20`, `MaxCat=2`) Linear `PF 1.77` (`+9.3%` CAGR, `29.9%` DD, C2 `+0.22R`); prior baseline (`50%/69.4%/0.5%`, `1%` risk) Linear `PF 1.67` (`20.3%` DD), CC `PF 1.99` (`15.4%` DD) | [JDB Tiers & Modes](docs/guides/strategies_and_instruments.md#2-jdb-signal-tiers-explained-tier-1-vs-tier-2-vs-possible-setups--monthly-priority) · [Docs](docs/jdb/backtest_results_and_interpretation.md) |
| **Sleeve 3 · Connors `RSI(2)+IBS`** *(Web + CLI)* | Daily EOD / Weekly bull-dip overlay (`Close > SMA200`, `RSI(2) < 10`, `IBS < 0.25`, `2.7–3.2d` avg hold) | 1-leg CME Micro Futures (`MES`, `MYM`, `MGC`, `MNQ`, `M2K`) | 15y (`$20k` net): `SPY/MES` `PF 2.36` (`76.7%` WR, `6.8%` DD), `DIA/MYM` `PF 2.27`, `GLD/MGC` `PF 1.95` | [Mean-Reversion Guide](docs/guides/strategies_and_instruments.md#3-connors-rsi2--ibs-mean-reversion-explained-sleeve-3--web-app--cli) · [Docs](docs/mean_reversion/backtest_results_and_interpretation.md) |
| **VIX Panic Curl** *(Web + CLI)* | Post-panic IV-crush handover (`^VIX >= 25` curling `-5%`/`-6%` off 5d peak; Prolonged-Bear Guard `>= 63d` off 126d high → `0.5x` B1 BPR, skip B2) | `B1` `XSP` 10-pt Put Spread or `B2` `1x MES` bounce | 15y (`$20k` net, with Prolonged-Bear Guard): `B1` `PF 1.65` (`85.4%` WR, `+4.6%` CAGR, `21.7%` DD); `B2` `PF 1.60` (`67.2%` WR, `$234` 15y fees) | [VIX Curl Guide](docs/guides/strategies_and_instruments.md#4-vix-panic-curl-explained-high-iv-handover) · [Docs](docs/vix_curl/backtest_results_and_interpretation.md) |
| **Defined-Risk Jade Lizard** *(Web + CLI)* | Selective zero-upside-risk premium (`Credit >= Call Width`, `VRP >= 0`, `Close > SMA200`; presets: `fast_21dte`, `mid_28dte`, `standard`, `high_iv`) | 4-leg `XSP` / `^GSPC` (Short Put Spread + Narrow Call Spread) | 12y (`$20k` `XSP` net): `standard` `PF 6.48` (`+4.2%` CAGR, `5.8%` DD); `mid_28dte` `PF 10.52` (`+6.4%`); `fast_21dte` `PF 6.49` (`+12.9%` CAGR, `7.9%` DD) | [How to Read](docs/guides/how_to_read_jade_lizard_action_plan.md) · [Docs](docs/jade_lizard/backtest_results_and_interpretation.md) |
| **Hybrid Asset Allocation (`HAA` / `BAA-G12`)** *(Web + CLI)* | Monthly `TIP`-canary base-collateral rotation (`1×/month`, dual `USD` IBKR + `PLN` IKE sizing; presets: `balanced`, `growth`, `baa_g12`) | TCO-optimized EU UCITS ETFs (`SPXS/SPYL`, `XNAS/SXRV`, `EXUS`, `IS3N/EIMI`, `SGLD/EGLN`, `SXRM/CBU7`, `IB01/XEON`) | 18.6y (`2008–2026` TR net): `balanced` `+9.8%` CAGR (`9.3%` DD, `7.8%` last 12y, `18/19` green, `+3.6%` in `2022`); `growth` `+10.8%` (`19/19` green) | [How to Read](docs/guides/how_to_read_haa_action_plan.md) · [Docs](docs/haa/backtest_results_and_interpretation.md) |

> **Full walkthroughs:** See [Strategies, Signal Tiers & Execution Instruments](docs/guides/strategies_and_instruments.md) for JDB Tier 1/Tier 2/Monthly priority rules, instrument mode selection (`auto`/`options`/`mes`/`emini`/`both`/`jdb_original`), and CME futures contract specs — and [Trading & Strategy Glossary](docs/guides/glossary.md) for every plain-English term (`Secular`, `VRP`, `IBS`, `Golden Pocket`, `1R`, `Cake+Cherry`, `GBp`, exit codes).

---

## 3. Account Profiles (`config/profiles.json`)

| Profile | Mode | Account | TimeFlies Sleeve (Target BP) | JDB Risk (`1R`) | JDB Instrument |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`small_20k`** *(default)* | `JDB ONLY` | `$20,000` | None (`$0` — TimeFlies OFF; MR ON) | `3.0%` (`$600`) | `both` |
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
python run.py plan --profile small_20k --refresh-cache             # Smart router by profile strategy_mode (small_20k -> Pure JDB; small_20k_rut -> Barbell)
python run.py jdb --account 100000 --risk 0.01 --instrument jdb_original --md-out reports/jdb_original_live_action_plan.md
python run.py timeflies --profile small_20k_rut --refresh-cache
python run.py mr --account 20000                                   # Connors RSI(2)+IBS -> reports/rsi2_ibs_action_plan.md
python run.py vix-curl --account 20000                             # VIX Panic Curl -> reports/vix_curl_action_plan.md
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
python run.py test                                                 # Run all 217 offline Python tests
```

---

## 5. Architecture & Repository Map

Options Lab runs a **Two-Clock Architecture** backed by SQLite (`data/signals.db`): the **Slow Clock** assesses all 6 strategies in one pass (arming Weekly/Monthly JDB including 17 continuous CME futures, optional TimeFlies, and Daily `RSI(2)+IBS` setups alongside the unified **Today's Playbook** & 6 traffic-light verdict cards for `HAA`, `Jade Lizard`, and `VIX Panic Curl`), while the **Fast Clock** polls 5-minute intraday quotes during NYSE hours (`09:25–16:05 ET`, half-days `09:25–13:05 ET`, exact DST + holidays) with a `1.0%` entry-state hysteresis deadband (`ENTRY_HYSTERESIS_EXIT_PCT`) to drive the **3-tab local Web Desk** (`Today`, `Portfolio`, `Explore`), live exit alerts (instrument-aware `EXIT_SL`, `QUICK_TP_50`, `HANDOFF_K1`, `TARGET_HIT`, `EXIT_2DTE`, `EXIT_TIME`), strategy-aware SVG charts, **strictly read-only IBKR Flex portfolio/cash/NAV sync (auto-anchoring `1R`, `10%` Risk Budget, `6%` Correlated Equity Cap, Strategy Board, and sizing to live IBKR NLV)** & **Paper TWS (`ib_async`) live option chains/Greeks/MTM**, **Real IBKR NLV Equity Curve (Deposits vs. Value Change + YTD)**, **Polish PIT-38 / 19% Belka tax summary**, **4-scenario SPY/VIX stress preview**, **empirical 252d SPY correlation cap (`>= 0.35` / pairwise `>= 0.45`)**, **Model-vs-Live calibration (90% Wilson CI)**, direct drawer trade logging, and Tax CSV exports. The HTTP server binds strictly to `127.0.0.1` with `Host` DNS-rebinding, `Origin` + `X-OptionsLab-Client` CSRF, CSP headers, and watchlist path-containment guards. CI enforces `ruff`, `mypy` (`3.12`/`3.13`), `--fail-under=80` line coverage, and an AST quality ratchet. See [Web Desk, Features & Workflow Guide](docs/guides/web_app_and_features.md) for the full feature catalog, state machine, EU operating cadence, and roadmap.

```text
Options/
├── AGENTS.md                        # Mandatory CI mirror, safe editing, read-only IBKR safety, quality & docs rules
├── pyproject.toml                   # Poetry packaging, `options-lab` CLI, optional `[ibkr]` (`ib-async`), pytest / ruff / mypy
├── run.py                           # Zero-install CLI dispatcher (delegates to `options_lab.cli`)
├── .github/workflows/ci.yml         # 3-OS x Python 3.12/3.13 CI: ruff, mypy, pytest + coverage floor, JS tests, wheel smoke test
├── config/
│   ├── profiles.json                # Account presets (default small_20k = JDB Only; small_20k_rut/original = Barbell; Pure JDB > $35k)
│   ├── macro_events.json            # FOMC / CPI / NFP blackout calendar
│   ├── *.example.json               # Templates for alerts.json, social.json, positions.json
│   └── watchlists/                  # jdb_50.json, cme_futures.json (17 CME =F), eu_uk_leaders.json, us_growth_leaders.json (`global_all` ~210)
├── data/                            # Local state (gitignored except quotes/): cache/, signals.db, positions.json, custom_tickers.json, jdb_posts.json, quote_calibration.jsonl
├── docs/                            # Guides, glossary, strategy specs, audited backtests & validation reports
├── reports/                         # Generated Markdown action plans
├── src/options_lab/
│   ├── __main__.py & cli.py         # Installable CLI (`options-lab` / `python -m options_lab`)
│   ├── core/                        # paths, calendar, pricing, data, http, indicators, instruments, metrics, profiles, storage, types, board_types, calibration_types
│   ├── broker/                      # Read-only IBKR Flex & Paper TWS (`ib_async`): protocol, types, ibkr_flex, ibkr_flex_parser, combo_grouper, reconcile, ibkr_tws, quote_chain, quote_calibration, live_mtm, tws_controller
│   ├── portfolio/                   # barbell, positions, lifecycle, exposure (252d SPY corr + 4-scenario stress), calibration (Wilson CI), model_snapshot
│   ├── strategies/
│   │   ├── base.py & classifier.py  # Uniform StrategyAdapter Protocol, 6-strategy registry & IBKR trade classifier
│   │   ├── jdb/                     # models, backtest, portfolio, scanner, advisor, report, options_check
│   │   ├── timeflies/               # backtest, advisor
│   │   ├── mean_reversion/          # backtest, advisor, rsi2_ibs (Sleeve 3)
│   │   ├── vix_curl/                # backtest, advisor (Web Today Board + CLI)
│   │   ├── jade_lizard/             # backtest, advisor (Web Today Board + CLI — Defined-Risk Jade Lizard)
│   │   └── haa/                     # backtest, advisor (Web Today Board + CLI — HAA / BAA-G12 Monthly Collateral)
│   └── app/                         # Signal Desk: db, market_feed, sync, watcher, strategy_board, signal_engine, valuation, journal,
│       │                            # signal_service, portfolio_service, broker_service, discovery, jdb_feed, jdb_feed_parser,
│       │                            # events, visualizer, scheduler, notifier, web, http_router
│       └── static/
│           ├── index.html & styles.css
│           └── app.js + js/{a11y,api,formatters,charts,strategy_board,action_desk,discovery,jdb_feed,portfolio,broker,tws_quotes,viz_modal,modals}.js
└── tests/                           # 217 offline Python tests (incl. AST quality ratchet & Flex golden XML) + 13 Node JS tests (tests/js/*.test.mjs)
```

---

## 6. Documentation Index

* **Core Guides (`docs/guides/`):**
  * [Strategies, Signal Tiers & Execution Instruments](docs/guides/strategies_and_instruments.md) *(JDB Tiers, `M > W` Priority, Connors `RSI(2)+IBS`, VIX Curl, Instrument Modes & CME Futures)*
  * [Level 1 Web Desk, 12-Feature Catalog, Workflow & Roadmap](docs/guides/web_app_and_features.md)
  * [Trading & Strategy Glossary](docs/guides/glossary.md) *(Plain-English definitions across all 6 strategies & app codes)*
  * Action Plan Readers: [Barbell](docs/guides/how_to_read_barbell_action_plan.md) · [JDB](docs/guides/how_to_read_jdb_action_plan.md) · [TimeFlies](docs/guides/how_to_read_timeflies_action_plan.md) · [Mean Reversion](docs/guides/how_to_read_mean_reversion_action_plan.md) · [VIX Curl](docs/guides/how_to_read_vix_curl_action_plan.md) · [Jade Lizard](docs/guides/how_to_read_jade_lizard_action_plan.md) · [HAA](docs/guides/how_to_read_haa_action_plan.md)
* **Research, Quant Specs, Backtests & Validation:**
  * **JDB (`docs/jdb/`):** [Strategy Report](docs/jdb/strategy_report.md) · [Quant Spec](docs/jdb/quantitative_spec.md) · [Backtest Results](docs/jdb/backtest_results_and_interpretation.md) · [Validation](docs/jdb/validation_report.md)
  * **TimeFlies (`docs/timeflies/`):** [Strategy Report](docs/timeflies/strategy_report.md) · [Quant Spec](docs/timeflies/quantitative_spec.md) · [Backtest Results](docs/timeflies/backtest_results_and_interpretation.md) · [Validation](docs/timeflies/validation_report.md)
  * **Connors `RSI(2)+IBS` (`docs/mean_reversion/`):** [Strategy Report](docs/mean_reversion/strategy_report.md) · [Quant Spec](docs/mean_reversion/quantitative_spec.md) · [Backtest Results](docs/mean_reversion/backtest_results_and_interpretation.md) · [Validation](docs/mean_reversion/validation_report.md)
  * **VIX Panic Curl (`docs/vix_curl/`):** [Strategy Report](docs/vix_curl/strategy_report.md) · [Quant Spec](docs/vix_curl/quantitative_spec.md) · [Backtest Results](docs/vix_curl/backtest_results_and_interpretation.md) · [Validation](docs/vix_curl/validation_report.md)
  * **Defined-Risk Jade Lizard (`docs/jade_lizard/`):** [Strategy Report](docs/jade_lizard/strategy_report.md) · [Quant Spec](docs/jade_lizard/quantitative_spec.md) · [Backtest Results](docs/jade_lizard/backtest_results_and_interpretation.md) · [Validation](docs/jade_lizard/validation_report.md)
  * **Hybrid Asset Allocation (`docs/haa/`):** [Strategy Report](docs/haa/strategy_report.md) · [Quant Spec](docs/haa/quantitative_spec.md) · [Backtest Results](docs/haa/backtest_results_and_interpretation.md) · [Validation](docs/haa/validation_report.md)
  * **Cross-Strategy Study:** [Small-Account `$20,000` Backtests](docs/research/small_account_20k_backtests.md)
* **Generated Action Plans (`reports/`):** [Barbell](reports/barbell_live_action_plan.md) · [JDB Original](reports/jdb_original_live_action_plan.md) · [JDB](reports/jdb_live_action_plan.md) · [TimeFlies](reports/timeflies_live_action_plan.md) · [Connors RSI(2)+IBS](reports/rsi2_ibs_action_plan.md) · [VIX Curl](reports/vix_curl_action_plan.md) · [Jade Lizard](reports/jade_lizard_action_plan.md) · [HAA](reports/haa_monthly_action_plan.md) · [Global Discovery](reports/global_discovery_plan.md)

---

## 7. Operational Caveats

* **Quotes, Option Pricing & Read-Only Broker Sync:** Intraday watcher quotes use Yahoo Finance's public chart endpoint (5-minute monitoring). When **IB Gateway / Paper TWS** (`ib_async`, strictly read-only on `127.0.0.1:4002` / `7497`) is connected, the desk pulls live/delayed Bid/Ask quotes, Greeks, OI, and live spread MTM directly from IBKR, alongside **IBKR Flex** read-only EOD account/cash/trade reconciliation; when offline, it falls back to conservative Black-Scholes estimates — always verify live broker Bid/Ask spreads (`< 5%` half-spread) before placing orders manually in IBKR.
* **Cross-Platform Behavior:** Native desktop alerts use PowerShell Balloon (Windows), `osascript` (macOS), or `notify-send` (Linux); headless Linux safely skips browser auto-open (`--no-browser` also supported).
* **Disclaimer:** Quantitative research, education, and disciplined decision support — **not financial advice**.
