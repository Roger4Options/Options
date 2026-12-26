# Hybrid Asset Allocation (HAA / BAA-G12) — Strategy Report

*Monthly tactical allocation strategy assessed live in the Web Desk **Today** tab (dual `USD` IBKR + `PLN` IKE sizing & `13612U` Momentum SVG chart) and runnable standalone via CLI (`options-lab haa` / `python run.py haa`), implementing Dr. Wouter Keller's **Hybrid Asset Allocation (HAA, 2023)** and **Bold Asset Allocation (`BAA-G12`, 2022)** as an EU UCITS productive base-collateral engine.*

---

## 1. Executive Summary & Portfolio Role ("Return Stacking")

Active options and short-term swing sleeves (`TimeFlies`, `Jade Lizard`, `JDB`, `Connors RSI(2)+IBS`) leave a large share of account cash sitting idle between trades. **HAA** solves this idle-cash drag without adding intraday stress or 0DTE risk:

1. **Base Collateral Layer (`~70%` of capital):** Held in 100% EU-legal, TCO-optimized **UCITS ETFs** (`SPXS / SPYL`, `XNAS / SXRV`, `ZPRR`, `EXUS`, `IS3N / EIMI`, `IUSP / TRET`, `CMOD`, `SGLD / EGLN`, `SXRM / CBU7`, `DTLA`, `IB01 / XEON`) rebalanced **once per month** on the final trading day EOD.
2. **Ultra-Low Drawdown Protects IBKR Margin:** Because canonical **HAA-Balanced** suffered only **`9.3%` max monthly drawdown over `18.6` years (`2008–2026`, including the 2008 GFC, 2020 COVID, and 2022 inflation crash)** and **`7.8%` over the last 12 years**, it avoids the `-35%` to `-50%` collateral crashes that trigger margin calls when holding buy-and-hold equities underneath short options.
3. **Zero Survivorship Bias & Zero PRIIPs Friction:** Every asset is a broad macro index ETF. US signal tickers (`TIP`, `SPY`, `QQQ`, etc.) compute clean 20-year momentum signals, and the advisor maps every holding directly to its liquid **EU UCITS twin** on IBKR (`TIP` is read as a signal canary only — never required to buy in HAA).

---

## 2. Why HAA Replaced VAA and BAA

| Model (Keller Trilogy) | Canary | Time Defensive | 18.4–18.6y CAGR | Max DD | 12y CAGR (`2015–2026`) | `2022` | Verdict |
| :--- | :--- | :-: | :-: | :-: | :-: | :-: | :---: |
| **VAA-G4** *(2017)* | `SPY, EFA, EEM, AGG` | `56%` | `7.1%` | `19.5%` | `4.8%` | `-12.0%` | Obsolete (bond defense broke in 2022) |
| **BAA-G12 Balanced** *(2022)* | `SPY, VEA, VWO, AGG` | `55%` | `7.6%` | `10.5%` | `6.0%` | `+1.3%` | Included as `--preset baa_g12` comparison |
| **HAA-Balanced Top-4** *(2023)* | **`TIP` only** | **`27%`** | **`+9.8%`** | **`9.3%`** (`7.8%` 12y) | **`+10.2%`** | **`+3.6%`** | **DEFAULT (`--preset balanced`)** |
| **HAA-Growth (`QQQ+GLD`, Top-2)** | **`TIP` only** | **`27%`** | **`+10.8%`** | `17.7%` (`14.6%` 12y) | **`+11.7%`** | **`+7.9%`** | **GROWTH (`--preset growth`, `19/19` green)** |

---

## 3. Preset Lineup (`--preset`)

- **`balanced` *(default)*:** Canonical Keller 2023 HAA-Balanced (`TIP` canary, Top-4 of `SPY, IWM, EFA, EEM, VNQ, DBC, IEF, TLT`, safe harbor `max(IEF, BIL)`). Highest Sharpe (`1.07–1.20`) and lowest drawdown (`7.8%–9.3%`) — best collateral anchor for options sleeves.
- **`growth`:** Modernized HAA Top-2 adding `QQQ` and `GLD` (`QQQ, SPY, IWM, EFA, EEM, GLD, DBC, TLT`, safe harbor `max(IEF, BIL)`). Highest CAGR (`10.8%–11.7%`) and `19/19` positive calendar years (`+7.9%` in `2022`).
- **`baa_g12`:** Canonical Keller 2022 BAA-G12 Balanced (`SPY, VEA, VWO, AGG` 4-asset canary, Top-6 offensive / Top-3 defensive). Useful ultra-cautious reference benchmark.
- **`all`:** Runs all 3 presets side-by-side in one Markdown & JSON report.
