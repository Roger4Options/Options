# Hybrid Asset Allocation (HAA / BAA-G12) — Validation & Audit Report

*Verification status of `src/options_lab/strategies/haa/{backtest,advisor}.py`, `HAAStrategyAdapter`, and CLI command `options-lab haa`.*

---

## 1. Engineering & Quant Audits

| Audit Check | Status | Verification Method |
| :--- | :---: | :--- |
| **Zero Look-Ahead Bias** | **PASS** | Month `t` signals use strictly `months[:t+1]` closes and earn `months[t+1]` returns; zero future data leaks. |
| **Total-Return Dividend/Coupon Basis** | **PASS** | `core.data.fetch_yahoo_bars` scales OHLC by `adjclose`, capturing full T-bill (`BIL`), Treasury (`IEF`/`TLT`), and equity dividends. |
| **Zero Survivorship Bias** | **PASS** | Entire universe consists of broad institutional macro index ETFs (`SPY`, `IWM`, `EFA`, `EEM`, `VNQ`, `DBC`, `GLD`, `IEF`, `TLT`, `BIL`, `TIP`, `AGG`, etc.). |
| **EU PRIIPs Compliance** | **PASS** | Every US signal ticker maps explicitly via `EU_UCITS_MAP` to a liquid UCITS ETF/ETC (`CSPX`, `EQQQ`, `SGLD`, `IDTM`, `IB01` / `XEON`); `TIP` is signal-only. |
| **Uniform `StrategyAdapter` Contract** | **PASS** | `HAAStrategyAdapter` satisfies `isinstance(adapter, StrategyAdapter)` (`desk_integrated=False`, `id="haa"`) and returns `CanonicalBacktestSummaryDict`. |
| **Strict Typing, Linting & Snapshots** | **PASS** | Zero errors under `ruff` and `mypy` (Python `3.12` & `3.13`), unit tests + golden synthetic snapshots locked in `tests/test_haa.py` and `tests/test_backtest_snapshots.py`. |

---

## 2. Live Execution Caveats

1. **Monthly Close Resolution:** Drawdown figures in monthly TAA backtests are **month-end** drawdowns; intra-month equity volatility (e.g. mid-March 2020 before month-end rebalance) can briefly exceed the month-end peak-to-trough figure by `3%–6%`. Always keep the `25%–30%` free cash buffer (`--collateral-pct 0.70`) untouched for active options margin.
2. **FX / Currency Basis (EUR vs USD):** Signal momentum is computed in USD Total Return (canonical Keller specification). When buying USD-denominated UCITS ETFs (`CSPX`, `IB01`, `IDTM`) in a USD-base IBKR account, FX tracking is near-exact; if holding EUR-hedged or `XEON` cash, expect minor EUR/USD drift.
3. **Standalone Boundary:** `desk_integrated=False` guarantees `haa` never modifies `data/signals.db` or Barbell Web Desk budgets.
