# Hybrid Asset Allocation (HAA / BAA-G12) — Backtest Results & Interpretation

*Data: Dividend-adjusted Total-Return Yahoo Finance bars (`2007–2026`, `19` broad macro ETFs across `HAA_PRESETS` / `EU_UCITS_MAP`, zero survivorship bias) | Costs: `5 bps` (`min $1.50`) on monthly portfolio turnover | Base capital: `$20,000`.*

---

## 1. Full-Cycle Comparison (`2008-05` → `2026-12`, `18.4–18.6` Years)

Includes the **2008 GFC**, **2011 Euro Debt Crisis**, **2018 Q4 Selloff**, **2020 COVID Crash**, **2022 Inflation/Bond Crash**, and **2023–2026**.

| Preset | Period | **Net CAGR** | **Max Monthly DD** | **Sharpe** | **Calmar** | Time Defensive | Green Years | `2022` | Final Equity (`$20k`) |
| :--- | :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| **`balanced` (HAA Top-4)** | `2008-05 -> 2026-12 (18.6y)` | **`+9.8%`** | **`9.3%`** | **`1.07`** | **`1.06`** | `26.9%` | `18/19` | **`+3.6%`** | `$114,483` |
| **`growth` (HAA `QQQ+GLD` Top-2)** | `2008-05 -> 2026-12 (18.6y)` | **`+10.8%`** | `17.7%` | `0.92` | `0.61` | `26.9%` | **`19/19`** | **`+7.9%`** | `$135,473` |
| **`baa_g12` (BAA-G12 Balanced)** | `2008-07 -> 2026-12 (18.4y)` | `+7.6%` | `10.5%` | `0.98` | `0.72` | `55.2%` | `17/19` | `+1.3%` | `$77,308` |

---

## 2. Recent 12-Year Out-of-Sample Window (`2015-01` → `2026-12`, `11.9` Years)

| Preset | **Net CAGR** | **Max Monthly DD** | **Sharpe** | **Calmar** | Time Defensive | Green Years | Final Equity (`$20k`) |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| **`balanced` (HAA Top-4)** | **`+10.2%`** | **`7.8%`** | **`1.20`** | **`1.31`** | `29.4%` | `11/12` | `$63,585` |
| **`growth` (HAA `QQQ+GLD` Top-2)** | **`+11.7%`** | `14.6%` | **`1.06`** | `0.80` | `29.4%` | `11/12` | `$74,820` |
| **`baa_g12` (BAA-G12 Balanced)** | `+6.0%` | `10.5%` | `0.87` | `0.57` | `58.0%` | `10/12` | `$40,033` |

---

## 3. Key Interpretation for Options Lab Return Stacking

1. **Why `balanced` Is the Default Base Collateral:** A `7.8%–9.3%` max drawdown over nearly two decades with `Sharpe 1.07–1.20` and `Calmar 1.06–1.31` means your collateral stays rock-solid during equity panics (`2008`, `2020`, `2022`), protecting your IBKR margin buffer for `TimeFlies`, `Jade Lizard`, `JDB`, and `Connors RSI(2)+IBS`.
2. **When to Prefer `growth`:** If you allocate a smaller fraction (`50%–60%`) to base collateral and want higher upside (`+11.7%` 12y CAGR, `19/19` green calendar years) via `QQQ` and `GLD` while accepting `~15%–18%` collateral drawdown.
3. **Why `baa_g12` Trails in Modern Regimes:** Its 4-asset canary (`SPY/VEA/VWO/AGG`) trips into defense `55%–58%` of all months whenever bonds or EM lag, sacrificing `~4%` CAGR vs `balanced` for no drawdown improvement (`10.5%` vs `7.8%–9.3%`).
