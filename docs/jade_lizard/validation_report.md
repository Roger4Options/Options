# Defined-Risk Jade Lizard — Validation & Audit Report

*Verification status of `src/options_lab/strategies/jade_lizard/{backtest,advisor}.py`, `JadeLizardStrategyAdapter`, and CLI command `options-lab jade-lizard`.*

---

## 1. Anti-Lookahead & Engineering Audits

| Audit Check | Status | Verification Method |
| :--- | :---: | :--- |
| **Zero Look-Ahead Bias** | **PASS** | `SMA200` and `20d RVol` are computed strictly from `closes[:i+1]`; entry pricing uses day-`i` close and day-`i` `^VIX` only. |
| **Zero-Upside-Risk Invariant** | **PASS** | `build_jade_lizard_structure` explicitly computes `no_upside_risk = (net_credit_usd >= call_width_usd)` and `run_jade_lizard_backtest` skips every bar where `not no_upside_risk` when `require_no_upside_risk=True`. |
| **Defined-Risk BPR Bound** | **PASS** | `4` legs enforced (`-1 SP / +1 LP / -1 SC / +1 LC`); `bpr_per_lot_usd = max(put_width_usd, call_width_usd) - net_credit_usd` (strictly capped). |
| **Full Daily MTM Drawdown** | **PASS** | Equity curve marks every open Jade Lizard to market daily via `bs_price_and_greeks` (`_value_legs` + `surface_iv`), never hiding intra-trade adverse excursion. |
| **OCC Holiday-Aware Expiration** | **PASS** | Advisor uses `core.calendar.snap_occ_friday_expiry(as_of, dte)` and rolls `hard_exit_date` back off weekends and NYSE holidays (e.g., Dec 25, Jan 1, Good Friday). |
| **End-of-Series Force-Close** | **PASS** | Open positions remaining on the final bar are force-closed (`EOD_FORCE_CLOSE`) with full closing costs so no unrealized PnL is stranded. |
| **Uniform `StrategyAdapter` Contract** | **PASS** | `JadeLizardStrategyAdapter` satisfies `isinstance(adapter, StrategyAdapter)` (`id="jade_lizard"`, `desk_integrated=False` for intraday `armed_signals`; assessed on Slow Sync via `app/strategy_board.py`) and returns `CanonicalBacktestSummaryDict`. |
| **Strict Static Typing & Linting** | **PASS** | Zero errors under `ruff check src tests run.py` and `mypy src` (Python `3.12` & `3.13`), zero `type: ignore`. |

---

## 2. Stress-Test & Reality Caveats

1. **Synthetic Black-Scholes Surface vs. Live Chain Quotes:** Historical backtests price legs using the `surface_iv` Black-Scholes skew curve anchored on `^VIX`. Live IBKR chains can exhibit sharper intraday call-wing skew compression or wider `XSP` bid/ask spreads during fast markets. **Always verify `Net Combo Mid Credit >= Call Spread Width` in IBKR OptionTrader before sending a live order.**
2. **Sample Size Selectivity:** `67` trades over `11.9` years (`~5.6` trades/year) is statistically clean for a low-frequency regime filter, and `44` of `67` trades hit `+50%` TP with `0` stop-outs under `MA200`, but `0` historical stop-outs in a model does **not** mean a `-2x` credit stop-out is impossible in live trading (e.g., an overnight `-5%` gap down from above `SMA200`). Position size must remain capped at `<= 15%` BPR per tranche.
3. **Web Desk & CLI Boundary:** `app/strategy_board.py` evaluates Jade Lizard on Slow Sync (`fast_21dte` default + `mid_28dte` comparison, expiration payoff SVG, and manual `Log Trade` via `POST /api/positions/add`) without mutating intraday `armed_signals` or Barbell risk budgets.
