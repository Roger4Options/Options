# Hybrid Asset Allocation (HAA / BAA) — All-Presets Comparison (`2026-12-24`)

*Generated: `2026-12-26T12:15:41` | Month: **`2026-12`** | Capital: **`$20,000` + `$1,000` = `$21,000`** | Base Collateral: **`$14,700`** | Est. Margin Power: **`~$16,590`***

---

## 1. Current Monthly Regime & EU UCITS Target Basket

| Preset | Regime | Canary Status | EU UCITS Target Allocation |
| :--- | :-: | :--- | :--- |
| **`balanced`** | **`DEFENSIVE`** | `TIP` -0.8% | **100% `IB01 / XEON`** (`BIL`, `$14,700`) |
| **`growth`** | **`DEFENSIVE`** | `TIP` -0.8% | **100% `IB01 / XEON`** (`BIL`, `$14,700`) |
| **`baa_g12`** | **`DEFENSIVE`** | `SPY` +0.8%, `VEA` -2.0%, `VWO` -6.6%, `AGG` +0.3% | **100% `IB01 / XEON`** (`BIL`, `$14,700`) |

---

## 2. Full-History Total-Return Backtest Comparison (Net of Rebalance Costs)

| Preset | Period | CAGR | **Max DD** | Sharpe | Calmar | Time Defensive | Green Yrs | `2022` |
| :--- | :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| **`balanced`** | `2008-05 -> 2026-12 (18.6y)` | **`+9.8%`** | **`9.3%`** | `1.07` | `1.06` | `27%` | `18/19` | `+3.6%` |
| **`growth`** | `2008-05 -> 2026-12 (18.6y)` | **`+10.8%`** | **`17.7%`** | `0.92` | `0.61` | `27%` | `19/19` | `+7.9%` |
| **`baa_g12`** | `2008-07 -> 2026-12 (18.4y)` | **`+7.6%`** | **`10.5%`** | `0.98` | `0.72` | `55%` | `17/19` | `+1.3%` |

---

## 3. Preset Guide
- **`--preset balanced`** (*HAA-Balanced (Canonical Keller 2023, TIP Canary, Top-4)*): Lowest drawdown base-collateral engine: 9.8% CAGR (18.6y) / 10.2% (12y), 9.3% / 7.8% Max DD, Sharpe 1.07-1.20, 18/19 green years.
- **`--preset growth`** (*HAA-Growth (TIP Canary, QQQ+GLD, Top-2)*): Higher-growth collateral engine: 10.8% CAGR (18.6y) / 11.7% (12y), 17.7% / 14.6% Max DD, +7.9% in 2022, 19/19 green years.
- **`--preset baa_g12`** (*BAA-G12 Balanced (Keller 2022, 4-Asset Canary, Top-6 / Def Top-3)*): Ultra-cautious Keller 2022 comparison: 7.6% CAGR (18.4y) / 6.0% (12y), 10.5% Max DD, spends ~55% of months defensive.
