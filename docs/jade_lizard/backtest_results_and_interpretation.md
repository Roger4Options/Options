# Defined-Risk Jade Lizard — 12-Year Backtest Results & Interpretation

*Period: **`2015-01-09` → `2026-12-11` (`11.9` years)** | Data: cached Yahoo Finance daily `XSP`, `^GSPC`, and `^VIX` | Pricing: skew-adjusted Black-Scholes (`bs_price_and_greeks` + `surface_iv`, `r = 4.5%`) | Costs: IBKR `$1.15/ct` + slippage per leg on all 4 legs, both sides.*

---

## 1. Headline Preset Matrix (`XSP` `$20k` & `^GSPC` `$100k`, Production `run_jade_lizard_backtest`)

| Preset / Variant | Account / Tranche BPR | Slip / Leg | Trades | Win Rate | Profit Factor | Total Return | Net CAGR | **MTM Max DD** | Sharpe | Avg Hold | Total Costs |
| :--- | :---: | :---: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| **`standard` (`42->21`, `1.0%` Call)** | `$20k` / `15%` | `$1.50` | `67` | `86.6%` | **`6.48`** | `+63.9%` | `+4.2%` | **`5.8%`** | `2.16` | `16.0d` | `$1,929` |
| **`standard` Harsh `2x` Slippage** | `$20k` / `15%` | `$3.00` | `66` | `87.9%` | **`6.67`** | `+59.7%` | `+4.0%` | **`6.2%`** | `2.07` | `15.9d` | `$2,955` |
| **`mid_28dte` (`28->10`, `0.8%` Call)** | `$20k` / `15%` | `$1.50` | `73` | `87.7%` | **`10.52`** | `+109.8%` | `+6.4%` | **`7.8%`** | **`3.17`** | `13.4d` | `$3,456` |
| **`mid_28dte` Harsh `2x` Slippage** | `$20k` / `15%` | `$3.00` | `73` | `87.7%` | **`8.74`** | `+95.4%` | `+5.8%` | **`6.6%`** | `2.86` | `13.4d` | `$5,179` |
| **`fast_21dte` (`21->7`, `0.6%` Call)** | `$20k` / `15%` | `$1.50` | `135` | **`91.1%`** | **`6.49`** | **`+324.3%`** | **`+12.9%`** | **`7.9%`** | **`3.31`** | `9.9d` | `$14,670` |
| **`fast_21dte` Harsh `2x` Slippage** | `$20k` / `15%` | `$3.00` | `135` | `88.9%` | **`5.58`** | `+235.1%` | **`+10.7%`** | **`8.2%`** | `2.76` | `9.9d` | `$19,854` |
| **`high_iv` (`42->21`, `IV 18–45%`, no MA200)** | `$20k` / `15%` | `$1.50` | `64` | `82.8%` | `2.50` | `+39.4%` | `+2.8%` | `16.5%` | `0.86` | `16.2d` | `$1,929` |
| **`standard` No `MA200` Filter** | `$20k` / `15%` | `$1.50` | `122` | `79.5%` | `2.17` | `+74.1%` | `+4.8%` | `22.4%` | `1.16` | `16.6d` | `$4,028` |
| **`^GSPC` (`SPX`) `standard`** | `$100k` / `25%` | `$1.50` | `70` | `88.6%` | **`9.36`** | `+152.5%` | **`+8.1%`** | **`8.6%`** | **`2.64`** | `16.4d` | `$1,887` |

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
3. **Shorter-DTE Presets (`fast_21dte` & `mid_28dte`) Unlock `$20k` Capital Velocity:** At `21 DTE`, the `25Δ -> 10Δ` put spread is roughly half as wide as at `42 DTE`, cutting 1-lot BPR from `~$3,500` to `~$1,300–$2,400`. That allows higher lot scaling and faster theta turnover (`9.9d` avg hold, `113/135` hitting `+50%` TP), lifting net CAGR to **`+12.9%`** (`+10.7%` under harsh `2x` slippage) while keeping MTM Max DD at `7.9%–8.2%`. `mid_28dte` (`28 -> 10 DTE`) offers a lower-gamma, lower-fee middle ground (`PF 10.52` base / `8.74` harsh, `+6.4%` CAGR, `7.8%` DD).
4. **Why `$100k` `^GSPC` Scales Better Than `$20k` `XSP` on `standard`:** On `$20k` `XSP`, integer lot rounding (`1` lot = `~$2,000–$3,500` BPR) and `$1.15/contract` fees per `1/10th`-size contract cap `standard` CAGR around `+4.2%`. On `$100k` `^GSPC`, the exact same strategy pays almost identical total dollar commissions (`$1,887` vs `$1,929`) on `10x` larger notional, lifting net CAGR to **`+8.1%`** with `PF 9.36` and `8.6%` MTM DD.
5. **Complementary Role:** Use `--preset all` on Fridays to compare all 4 presets side by side (`standard` for ultra-low drawdown, `mid_28dte` for balanced Sharpe, `fast_21dte` for `$20k` velocity, `high_iv` for elevated-vol handovers).
