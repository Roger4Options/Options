# Hybrid Asset Allocation (HAA / BAA-G12) — Quantitative Specification

*Canonical mathematical specification for `src/options_lab/strategies/haa/{backtest,advisor}.py`.*

---

## 1. Data Basis & Total Return Adjustment

- **Price Series:** Daily OHLC bars from `core.data.load_or_fetch_yahoo_bars` scaled by Yahoo Finance `adjclose` (exact dividend and bond-coupon **Total Return**).
- **Monthly Sampling:** `to_monthly_closes(bars)` extracts the final available trading close of each `(year, month)` calendar bucket. Rebalance signals at month `t` use strictly causal history `months[:t+1]` and earn the next month's total return `P_{t+1} / P_t - 1`.

---

## 2. Momentum Formulas

1. **HAA `13612U` Unweighted Momentum (`score_13612u`):**
   - `MS_U(t) = (r_1 + r_3 + r_6 + r_12) / 4`, where `r_k = P_t / P_{t-k} - 1`.
2. **BAA `13612W` Weighted Canary Momentum (`score_13612w`):**
   - `MS_W(t) = (12 * r_1 + 4 * r_3 + 2 * r_6 + 1 * r_12) / 19` (heavily weights recent 1-month crash velocity).
3. **BAA `SMA13` Relative Trend Ratio (`score_sma13_ratio`):**
   - `R_13(t) = P_t / mean(P_{t-12}, ..., P_t) - 1` (price relative to its 13-month simple moving average).

---

## 3. Allocation Decision Rules (`evaluate_haa_allocation`)

### A. Canonical HAA (`balanced` & `growth`)
1. **Canary Check (`TIP`):** Compute `MS_U(TIP)`.
2. **Safe Harbor Selection:** Pick `safe = argmax(MS_U(IEF), MS_U(BIL))`.
3. **If `MS_U(TIP) <= 0` (`DEFENSIVE`):** Allocate `100%` to `safe`.
4. **If `MS_U(TIP) > 0` (`OFFENSIVE`):**
   - Rank offensive universe by `MS_U`, select top `K` (`K = 4` for `balanced`, `K = 2` for `growth`), equal weight `1/K` per slot.
   - **Hybrid Slot Guard:** For each selected asset `s`, if `MS_U(s) <= 0`, redirect that `1/K` slot into `safe`.

### B. Canonical BAA-G12 (`baa_g12`)
1. **4-Asset Canary Check:** Compute `MS_W` for `SPY, VEA, VWO, AGG`.
2. **If ALL 4 `> 0` (`OFFENSIVE`):** Rank 12 global assets (`SPY, QQQ, IWM, VGK, EWJ, VWO, VNQ, DBC, GLD, TLT, HYG, LQD`) by `R_13` and allocate equally (`1/6` each) to the top `6`.
3. **If ANY 1 `<= 0` (`DEFENSIVE`):** Rank 7 defensive assets (`TIP, DBC, BIL, IEF, TLT, LQD, AGG`) by `R_13`, select top `3` (`1/3` each), and redirect any slot with `R_13(s) < R_13(BIL)` into `BIL`.

---

## 4. Turnover Costs & Capital Stacking Formula

- **Turnover Friction:** `turnover = sum(|w_new - w_old|) / 2`; rebalance cost = `max($1.50, Equity * turnover * 5 bps)` deducted on every month with `turnover > 0.0001`.
- **Monthly Deposit, Currency & Margin Collateral Sizing (`run_haa_advisor`):**
  - Supports `--currency` (`USD | EUR | PLN`) and `--collateral-pct` (`0.70` default for IBKR margin stacking; `1.0` for `100%` Spot / tax-exempt PLN IKE accounts with zero margin leverage).
  - `Total Capital = account_size + monthly_deposit_usd` (default `$20,000 + $1,000 = $21,000`).
  - `HAA Base Collateral = Total Capital * collateral_pct` (default `70%` = `$14,700`).
  - `Free Cash Buffer = Total Capital - HAA Base Collateral` (`30%` = `$6,300`).
  - `Est. IBKR Margin Power = Free Cash Buffer + HAA Base Collateral * 0.70` (`~$16,590` available to back active Options Lab sleeves).
