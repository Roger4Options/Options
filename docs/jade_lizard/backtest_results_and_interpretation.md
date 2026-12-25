# Defined-Risk Jade Lizard — 12-Year Backtest Results & Interpretation

*Period: **`2015-01-09` → `2026-12-11` (`11.9` years)** | Data: cached Yahoo Finance daily `XSP`, `^GSPC`, and `^VIX` | Pricing: skew-adjusted Black-Scholes (`surface_iv`, `r = 4%`) | Costs: IBKR `$1.15/ct` + slippage per leg on all 4 legs, both sides.*

---

## 1. Headline Comparison Matrix (Production `run_jade_lizard_backtest`)

| Variant | Account / Tranche BPR | Slip / Leg | Trades | Win Rate | Profit Factor | Total Return | Net CAGR | **MTM Max DD** | Sharpe | Avg Hold | Total Costs |
| :--- | :---: | :---: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| **`XSP` Baseline (`VRP + MA200`)** | `$20k` / `15%` | `$1.50` | `67` | `86.6%` | **`6.48`** | `+63.9%` | `+4.2%` | **`5.8%`** | **`2.16`** | `16.0d` | `$1,929` |
| **`XSP` Harsh `2x` Slippage** | `$20k` / `15%` | `$3.00` | `66` | `87.9%` | **`6.67`** | `+59.7%` | `+4.0%` | **`6.2%`** | **`2.07`** | `15.9d` | `$2,955` |
| **`XSP` No `MA200` Filter** | `$20k` / `15%` | `$1.50` | `122` | `79.5%` | `2.17` | `+74.1%` | `+4.8%` | `22.4%` | `1.16` | `16.6d` | `$4,028` |
| **`^GSPC` (`SPX`) Baseline** | `$100k` / `25%` | `$1.50` | `70` | `88.6%` | **`9.36`** | `+152.5%` | **`+8.1%`** | **`8.6%`** | **`2.64`** | `16.4d` | `$1,887` |

---

## 2. Exit Distribution & Gate Selectivity (`XSP` `$20k` Baseline)

- **Exit Breakdown (`67` trades):**
  - `TP_50` (`+50%` credit profit target): **`44` trades (`65.7%`)**
  - `TIME_21DTE` (`21 DTE` gamma exit): **`23` trades (`34.3%`)**
  - `SL_2X` (`-2x` credit stop loss): **`0` trades (`0.0%`)** under the `MA200 + VRP + IV <= 35%` guard (vs. `3` stop-outs when `MA200` is turned off)
- **Filter Rejection Counters (out of ~620 Friday checks):**
  - `upside_rule` (`Credit < Call Width`, low-IV weeks): `317` skipped — the zero-upside-risk invariant automatically keeps you in cash during cheap `VIX 11–15` regimes.
  - `neg_vrp` (`ATM IV < 20d RVol`): `159` skipped — refuses to sell underpriced volatility during active selloffs.
  - `below_ma200` (`Spot < SMA200`): `64` skipped — steps aside cleanly during grinding bear markets (`2022`).
  - `iv_cap` (`ATM IV > 35%`): `16` skipped — stands down during acute crash spikes (`2020-03`).
  - `bpr_too_large`: `0` skipped (`1` skipped in harsh `2x` slip).

---

## 3. Key Analytical Takeaways

1. **`MA200` Is Non-Negotiable:** Turning off `require_above_ma200` nearly doubles trade count (`67 → 122`) for only `+0.6%` extra CAGR (`4.2% → 4.8%`), while nearly **quadrupling** MTM Max Drawdown (`5.8% → 22.4%`) and cutting Sharpe in half (`2.16 → 1.16`). Selling short put spreads below `SMA200` in a grinding bear market (`2022`) is where Jade Lizards get hurt.
2. **Robust Under Harsh `2x` Execution Friction:** Doubling slippage from `$1.50/leg` to `$3.00/leg` (`$33.20` round-trip per lot) barely dents performance: CAGR moves from `+4.2%` to `+4.0%`, Sharpe stays `2.07`, and Profit Factor remains `6.67`.
3. **Why `$100k` `^GSPC` Scales Better Than `$20k` `XSP`:** On `$20k` `XSP`, integer lot rounding (`1` lot = `~$2,000–$3,000` BPR) and `$1.15/contract` fees per `1/10th`-size contract cap CAGR around `+4.2%`. On `$100k` `^GSPC`, the exact same strategy pays almost identical total dollar commissions (`$1,887` vs `$1,929`) on `10x` larger notional, lifting net CAGR to **`+8.1%`** with `PF 9.36` and `8.6%` MTM DD.
4. **Complementary Role:** Jade Lizard is best used as an **opportunistic, low-drawdown standalone CLI overlay** when `VIX` is elevated (`~17–32%`), `VRP > 0`, and the S&P 500 is above its `200-day` moving average — not as a high-CAGR primary growth engine on `$20k`.
