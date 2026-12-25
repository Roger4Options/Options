# Defined-Risk Jade Lizard — Quantitative Specification

*Canonical mathematical & algorithmic specification for `src/options_lab/strategies/jade_lizard/{backtest,advisor}.py`.*

---

## 1. Underlying & Pricing Model

- **Supported Instruments:**
  - `XSP` (Mini-SPX Index, `$100` multiplier, `$1.00` strike increments) — default for `$20,000` accounts.
  - `^GSPC` (`SPX`, `$100` multiplier, `$5.00` strike increments) — recommended for `>= $100,000` accounts.
- **Volatility Series:** CBOE `^VIX` daily close divided by `100` as ATM implied volatility anchor (fallback: `1.15 * 20d realized vol` when `^VIX` is missing on a date).
- **Skew-Adjusted Black-Scholes Surface (`surface_iv`):**
  - Every leg is priced using `options_lab.core.pricing.bs_price` with `surface_iv(atm_iv, strike, spot, dte)` and risk-free rate `r = 0.04` (same European skew surface used by TimeFlies and DDO).
  - Reverse equity index skew naturally makes OTM puts (`25Δ`/`10Δ`) richer than equidistant OTM calls (`25Δ`), which is the exact structural edge that allows `Total Net Credit >= Call Spread Width`.

---

## 2. 4-Leg Structure Construction (`build_jade_lizard_structure`)

Given entry date `d`, spot price `S`, ATM IV `σ`, and strike step `ΔK`:

1. **Expiration (`T`):** Target `42 DTE` snapped to a valid OCC U.S. trading Friday via `core.calendar.snap_occ_friday_expiry(d, 42)` (automatically shifts Good Friday / holiday Fridays to the preceding Thursday).
2. **Put Credit Spread (Downside Financing Engine):**
   - Short Put `K_sp`: closest multiple of `ΔK` to `strike_for_put_delta(S, T, r, σ, 0.25)`.
   - Long Put `K_lp`: closest multiple of `ΔK` to `strike_for_put_delta(S, T, r, σ, 0.10)`, clamped strictly below `K_sp` (`K_lp <= K_sp - 2 * ΔK`).
   - Put Width: `W_p = (K_sp - K_lp) * 100`.
3. **Call Credit Spread (Narrow Upside Wing):**
   - Short Call `K_sc`: closest multiple of `ΔK` to `strike_for_call_delta(S, T, r, σ, 0.25)` (clamped strictly above `S + ΔK`).
   - Call Width Target: `w_c_pts = max(2 * ΔK, round_to_step(S * call_width_pct, ΔK))` with default `call_width_pct = 0.010` (`~1.0%` of spot).
   - Long Call `K_lc = K_sc + w_c_pts`.
   - Call Width: `W_c = (K_lc - K_sc) * 100`.
4. **Net Credit, Zero-Upside-Risk Invariant & BPR:**
   - `Net Credit ($) = ((P(K_sp) - P(K_lp)) + (C(K_sc) - C(K_lc))) * 100`
   - **Zero-Upside-Risk Check:** `no_upside_risk = (Net Credit >= W_c)`
   - **Upside Profit Cushion:** `Net Credit - W_c` (guaranteed profit at expiry if `S_T >= K_lc` when `>= 0`).
   - **Max Risk / Buying Power (`BPR`):** `max(W_p, W_c) - Net Credit` (floored at `$100` safety floor).
   - **Downside Breakeven:** `K_sp - Net Credit / 100`.

---

## 3. Strictly Causal Entry Filters

Evaluated on **Friday EOD** (`weekday == 4`, with causal history `bars[:i+1]` only):

| # | Filter | Default Threshold | Rationale |
| :-: | :--- | :---: | :--- |
| 1 | **Concurrency Cap** | `open_trades < 3` | Maximum `3` staggered tranches (`<= 45%` peak BPR on `$20k`). |
| 2 | **IV Ceiling** | `ATM IV <= 35.0%` | Avoids acute panic crashes (`2020-03`, `VIX > 35`) where gap-downs pierce `10Δ` puts before stop fills. |
| 3 | **Variance Risk Premium (`VRP`)** | `ATM IV - 20d RVol >= 0.0 pts` | Only sell options when implied volatility exceeds realized volatility. |
| 4 | **Macro Trend (`SMA200`)** | `Close >= SMA(200)` | Eliminates grinding bear-market short-put drawdowns (e.g., `2022`). |
| 5 | **Zero-Upside-Risk Rule** | `Net Credit >= Call Width` | Signature Jade Lizard invariant; skips low-IV regimes (`IV < ~16%`) automatically. |
| 6 | **Tranche Budget** | `1-lot BPR <= 15% * Equity` | Ensures every lot fits inside strict risk budgeting (`$3,000` per tranche on `$20k`). |
| 7 | **Fee-Drag Guard** *(Advisor)* | `RT Cost <= 25% of TP Target` | Blocks micro-credit setups where IBKR commissions + slippage eat the profit target. |

---

## 4. Position Sizing, Costs & Exit Rules

- **Position Sizing:** `lots = floor((Equity * max_bpr_allocation_pct) / bpr_per_lot_usd)`, capped by remaining available equity (`free_equity = Equity - sum(open_bpr)`).
- **Transaction Costs (Round-Trip, 4 Legs per Lot):**
  - Commission: `$1.15 / contract` (`$4.60` open + `$4.60` close = `$9.20/lot`).
  - Bid/Ask Slippage: `$1.50 / leg` baseline (`$6.00` open + `$6.00` close = `$12.00/lot`; harsh stress test uses `$3.00 / leg`).
  - Total Round-Trip Friction: `$21.20 / lot` baseline (`$33.20 / lot` harsh `2x` slippage).
- **Daily Mark-to-Market Exit Hierarchy** (checked once per trading day on EOD close):
  1. **Take Profit (`TP_50`):** Close when `unrealized_net_pnl >= +50% of entry credit` (i.e., combo buyback cost drops to `<= 50%` of credit).
  2. **Stop Loss (`SL_2X`):** Close when `unrealized_net_pnl <= -2.0 * entry credit` (combo cost reaches `3.0x` entry credit).
  3. **Time Exit (`TIME_21DTE`):** Close cleanly when `remaining_dte <= 21` (cuts late-cycle gamma exposure in half).
  4. **End-of-Series (`END_OF_DATA`):** Force-close any open positions on the final bar of the backtest window so no unrealized PnL is stranded.
- **Full MTM Drawdown:** Daily equity curve is marked to market (`cash + sum(open_unrealized_pnl)`) every single trading day — drawdown is never hidden between closed trades.
