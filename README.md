# Options Lab — Multi-Strategy Research, Backtesting & EU Execution Suite

Modular, zero-dependency Python 3.12 research, backtesting, and weekly EU live execution system combining two complementary strategies:
1. **Sleeve 1 — Simon Black (`Plenitude Trading`) TimeFlies:** Weekly 5-leg delta-neutral theta income (Put Diagonal + Call Broken Wing Butterfly on cash-settled European-style index options `XSP`, `^RUT`, `^GSPC`).
2. **Sleeve 2 — JDB (`@JDB_trading`):** Higher-timeframe contrarian trend & bubble-retracement convexity via **EU Vertical Option Spreads** and/or **CME Micro & Full E-Mini Futures** (`MES`/`ES`, `MNQ`/`NQ`, `M2K`/`RTY`, `MYM`/`YM`, `MGC`/`GC`).

---

## Repository Structure

```text
Options/
├── run.py                           # Single 1-line CLI entry point (barbell, jdb, timeflies, positions, test)
├── config/
│   ├── profiles.json                # Presets: Barbell (small <= $35k) vs. Pure JDB Original/MES (> $35k)
│   ├── alerts.example.json          # Optional Telegram / Discord / Windows alert webhook config template
│   ├── positions.example.json       # Template for live open-position risk tracking
│   └── watchlists/
│       └── jdb_50.json              # 50-ticker JDB watchlist (19 directly observed + 31 macro/sector peers)
├── data/
│   ├── cache/                       # Deduplicated Yahoo Finance daily OHLC cache (gitignored)
│   ├── quotes/                      # Live Yahoo Finance option-chain snapshots (audit trail)
│   └── positions.json               # Personal live open-positions ledger (gitignored; managed via `run.py positions`)
├── docs/
│   ├── guides/                      # Step-by-step operator guides (how_to_read_barbell / jdb / timeflies)
│   ├── jdb/                         # JDB strategy report, quant spec, 15y backtest & 5-point validation report
│   └── timeflies/                   # TimeFlies strategy report, quant spec, 12y backtest & 5-point validation report
├── reports/                         # Generated weekly Markdown action plans (barbell / jdb / timeflies)
├── out/                             # Generated machine-readable JSON outputs (gitignored)
├── src/
│   └── options_lab/
│       ├── app/                     # Level 1 Signal-to-Entry App: SQLite db, 5m live feed, state machine, notifier & Web UI
│       ├── core/                    # Shared: pricing.py (Black-Scholes), data.py (smart cache), instruments.py (spreads + CME futures + JDB original)
│       ├── strategies/
│       │   ├── jdb/                 # backtest.py, portfolio.py, advisor.py, options_check.py
│       │   └── timeflies/           # backtest.py, advisor.py
│       └── portfolio/               # barbell.py (small-account advisor) + positions.py (live risk/sector capacity ledger)
└── tests/                           # 36 unit tests across core, strategies, barbell guardrail, positions, CLI & Level 1 app
```

---

## Quick Start (1-Line Commands via `run.py`)

```powershell
# 0. LEVEL 1 SIGNAL-TO-ENTRY WEB APP & LIVE INTRADAY WATCHER (localhost:8080, 5m poller, 1-click Fill -> positions.json)
python run.py app --profile small_20k                          # Small $20k Barbell Desk (Web UI + 5m watcher)
python run.py app --profile jdb_original_100k --port 8080      # Pure Original JDB Desk ($100k, NO Barbell)
python run.py watch --profile small_20k --once                 # Headless single live signal check (CLI / Task Scheduler)

# 1. Inspect available account profiles (Barbell <= $35k vs. Pure JDB > $35k)
python run.py profiles

# 2. Smart 1-Line Plan Runner (`plan` auto-routes Small -> Barbell, Medium/Large -> Pure JDB)
python run.py plan --profile small_20k --refresh-cache         # Small $20k Barbell (EU spreads + CME Micros)
python run.py plan --profile small_20k_original                # Small $20k Barbell (Original JDB Cake+Cherry)
python run.py plan --profile jdb_original_100k --refresh-cache # Pure Original @JDB_trading ($100k, NO Barbell)
python run.py plan --profile jdb_original_200k                 # Pure Original @JDB_trading ($200k, NO Barbell)
python run.py plan --profile jdb_mes_200k                      # Pure JDB CME Micro/E-Mini ($200k, NO Barbell)

# Override JDB instrument on the fly (`options` | `mes` | `both` | `jdb_original`)
python run.py jdb --account 100000 --risk 0.01 --instrument jdb_original --md-out reports/jdb_original_live_action_plan.md

# 3. Track Live Open Positions (auto-deducted from remaining JDB risk & Max 2/Category caps!)
python run.py positions list
python run.py positions add --sleeve jdb --symbol IWM --category US_Indices --instrument cme_micro_future --direction short --qty 1 --bp 900 --risk 467 --notes "1x M2K @ 2804 SL 2897"
python run.py positions close --id JDB-2026-12-12-IWM --pnl 650

# 4. Standalone Strategy Advisors & Live Option-Chain Quote Gate
python run.py timeflies --profile small_20k_rut
python run.py options-check --json data/quotes/live_option_quotes_2026_12_11.json --fill ask

# 5. Run All 36 Unit Tests
python run.py test
```

---

## Documentation Index

* **Operator Guides (`docs/guides/`):**
  * [How to Read `barbell_live_action_plan.md`](docs/guides/how_to_read_barbell_action_plan.md)
  * [How to Read `jdb_live_action_plan.md`](docs/guides/how_to_read_jdb_action_plan.md)
  * [How to Read `timeflies_live_action_plan.md`](docs/guides/how_to_read_timeflies_action_plan.md)
* **Generated Live Action Plans (`reports/`):**
  * [Unified Small-Account Barbell Live Action Plan](reports/barbell_live_action_plan.md)
  * [Original JDB (`jdb_original`) Live Action Plan](reports/jdb_original_live_action_plan.md)
  * [JDB Live Action Plan](reports/jdb_live_action_plan.md)
  * [TimeFlies Live Action Plan](reports/timeflies_live_action_plan.md)
* **Research, Specs & Validation Reports:**
  * JDB (`docs/jdb/`): [Strategy Report](docs/jdb/strategy_report.md) · [Quant Spec](docs/jdb/quantitative_spec.md) · [Backtest Results](docs/jdb/backtest_results_and_interpretation.md) · [Validation Report](docs/jdb/validation_report.md)
  * TimeFlies (`docs/timeflies/`): [Strategy Report](docs/timeflies/strategy_report.md) · [Quant Spec](docs/timeflies/quantitative_spec.md) · [Backtest Results](docs/timeflies/backtest_results_and_interpretation.md) · [Validation Report](docs/timeflies/validation_report.md)
