# Hybrid Asset Allocation (HAA) — Monthly Collateral Action Plan (`2026-12-24`)

*Generated: `2026-12-26T13:24:53` | Preset: **`HAA-Balanced (Canonical Keller 2023, TIP Canary, Top-4)`** | Month: **`2026-12`** | Currency: **`PLN`***

> **Scope Note:** Standalone monthly CLI strategy (not wired into the live Web Desk). Rebalance **once per month** on the final trading day EOD using EU UCITS ETFs — ideal for tax-free wrappers like **IKE (0% Belka tax)** or IBKR base collateral.

---

## 1. Capital & Allocation Budget

| Current Account | Monthly Deposit | Total Capital | HAA Target Basket (`100%`) | Free Cash Buffer | Account Mode |
| :-: | :-: | :-: | :-: | :-: | :-: |
| `190,000 PLN` | `0 PLN` | **`190,000 PLN`** | **`190,000 PLN`** | `0 PLN` | **100% Spot / IKE (No Margin)** |

---

## 2. Canary Regime & Monthly Target Allocation (EU UCITS)

- **Regime Verdict:** **`DEFENSIVE`**
- **Canary Momentum:** `TIP`: **`-0.84%`** (TRIPPED)

| US Signal ETF | **EU UCITS Ticker** | Target Weight | **Target Allocation (PLN)** | Momentum Score | Product Description |
| :---: | :---: | :-: | :-: | :-: | :--- |
| `BIL` | **`IB01 / XEON`** | `100.0%` | **`190,000 PLN`** | `+1.69%` | iShares $ Treasury 0-1yr Acc (TER 0.07%, IE00BGSF1X88; alt Amundi 0.05% / XEON 0.10%) |

### Ranked Offensive & Defensive Scoreboard

- **Offensive:** `VNQ` `+8.1%` · `DBC` `+4.2%` · `SPY` `+2.0%` · `EFA` `+0.7%` · `IEF` `-0.2%` · `IWM` `-1.2%` · `TLT` `-1.7%` · `EEM` `-6.3%`
- **Defensive:** `BIL` `+1.7%` · `IEF` `-0.2%`

---

## 3. Historical Total-Return Backtest (USD Signal Basis, Net of Rebalance Costs)

| Window | CAGR | Max DD | Sharpe | Calmar | Time Defensive | Green Years | `2022` | Final Equity (`190,000 PLN` base) |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| `2008-05 -> 2026-12 (18.6y)` | **`+9.8%`** | **`9.3%`** | `1.07` | `1.06` | `27%` | `18/19` | `+3.6%` | `1,087,588 PLN` |
| `2015-01 -> 2026-12 (11.9y)` | **`+10.2%`** | **`7.8%`** | `1.20` | `1.31` | `29%` | `11/12` | `+3.6%` | `604,062 PLN` |

---

## 4. Monthly Execution Checklist (EU Trader)
1. **Run on Last Trading Day EOD:** Run `python run.py haa --refresh-cache` in the final 30 minutes before U.S. close (or first European morning of the new month).
2. **Buy EU UCITS Twins Only:** Translate US signal tickers using the table above (`TIP` is read as a signal only — never required to buy in HAA).
3. **Deploy Fresh Cash First:** Funnel any monthly contribution (`0 PLN`) into under-weight target ETFs first to minimize turnover.
4. **Wrapper Choice:** Running HAA at `100%` inside a tax-free wrapper (e.g., Polish **IKE**, `0%` Belka tax) eliminates capital-gains tax on monthly rotations.
