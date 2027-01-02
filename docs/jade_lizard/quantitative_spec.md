# Defined-Risk Jade Lizard — Quantitative Specification

*Canonical mathematical & algorithmic specification for `src/options_lab/strategies/jade_lizard/{backtest,advisor}.py`.*

---

## 1. Underlying & Pricing Model

- **Supported Instruments & Account-Tier Floors (`app/strategy_board.py`):**
  - `XSP` (Mini-SPX Index, `$100` multiplier, `$1.00` strike increments) — default for `< $100,000` accounts (`MIN_JADE_LIZARD_XSP_USD = $3,500`).
  - `^GSPC` (`SPX`, `$100` multiplier, `$5.00` strike increments) — automatic Web Desk default at `>= $100,000` (`MIN_JADE_LIZARD_SPX_USD = $35,000`).
- **Presets (`JADE_LIZARD_PRESETS`):** `standard` (`42→21 DTE`, `1.0%` call width, CLI default), `mid_28dte` (`28→10 DTE`, `0.8%`), `fast_21dte` (`21→7 DTE`, `0.6%`, Web Desk default), and `high_iv` (`42→21 DTE`, `1.2%`, `IV 18%–45%`, `SMA200` filter off).
- **Volatility Series:** CBOE `^VIX` daily close divided by `100` as ATM implied volatility anchor (fallback: `1.15 * 20d realized vol` when `^VIX` is missing on a date).
- **Skew-Adjusted Black-Scholes Surface (`surface_iv`):**
  - Every leg is priced via `options_lab.core.pricing.bs_price_and_greeks` (called through `_value_legs`) with `surface_iv(spot, strike, t_years, atm_iv_30d, cfg)` and risk-free rate **`r = 0.045`** (`4.5%`, `JadeLizardConfig.risk_free_rate`).
  - Reverse equity index skew naturally makes OTM puts (`25Δ`/`10Δ`) richer than equidistant OTM calls (`25Δ`), which is the exact structural edge that allows `Total Net Credit >= Call Spread Width`.

---

## 2. 4-Leg Structure Construction (`build_jade_lizard_structure`)

Given entry date `d`, spot price `S`, ATM IV `σ`, and strike step `ΔK`:

1. **Expiration (`T`):** Backtest uses `d + timedelta(days=cfg.dte)` (`42` for `standard`/`high_iv`, `28` for `mid_28dte`, `21` for `fast_21dte`); the live advisor (`advisor.py`) snaps to a valid OCC U.S. trading Friday via `core.calendar.snap_occ_friday_expiry(d, cfg.dte)` (passing `expiry_override`, automatically shifting holiday Fridays backward to Thursday).
2. **Put Credit Spread (Downside Financing Engine):**
   - Short Put `K_sp`: closest multiple of `ΔK` to `strike_for_put_delta(S, T, r, σ, 0.25)`.
   - Long Put `K_lp`: closest multiple of `ΔK` to `strike_for_put_delta(S, T, r, σ, 0.10)`, clamped strictly below `K_sp` (`K_lp <= K_sp - ΔK`).
   - Put Width: `W_p = (K_sp - K_lp) * 100`.
3. **Call Credit Spread (Narrow Upside Wing):**
   - Short Call `K_sc`: closest multiple of `ΔK` to `strike_for_call_delta(S, T, r, σ, 0.25)` searched over `[round_to_step(0.99 * S, ΔK), round_to_step(1.25 * S, ΔK)]`.
   - Call Width Target: `w_c_pts = max(ΔK, round_to_step(S * call_width_pct, ΔK))` (`1.0%` for `standard`, `0.8%` for `mid_28dte`, `0.6%` for `fast_21dte`, `1.2%` for `high_iv`).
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

Evaluated on the **final trading day of each week** (`bars[i+1].date.weekday() < b.date.weekday() or b.date.weekday() == 4`, handling holiday-shortened weeks cleanly, with causal history `bars[:i+1]` only):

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

- **Position Sizing:** `lots = floor((Equity * max_bpr_allocation_pct) / bpr_per_lot_usd)`, bounded across concurrent cycles by `max_concurrent_trades = 3` (`<= 45%` peak BPR at `15%` per tranche).
- **Transaction Costs (Round-Trip, 4 Legs per Lot):**
  - Commission: `$1.15 / contract` (`$4.60` open + `$4.60` close = `$9.20/lot`).
  - Bid/Ask Slippage: `$1.50 / leg` baseline (`$6.00` open + `$6.00` close = `$12.00/lot`; harsh stress test uses `$3.00 / leg`).
  - Total Round-Trip Friction: `$21.20 / lot` baseline (`$33.20 / lot` harsh `2x` slippage).
- **Daily Mark-to-Market Exit Hierarchy** (checked once per trading day on EOD close):
  1. **Take Profit (`TP_50`):** Close when `gross_lot >= +50% of entry credit` (i.e., combo buyback cost drops to `<= 50%` of credit), then deduct `rt_cost_usd` when booking `net_pnl`.
  2. **Stop Loss (`SL_2X`):** Close when `gross_lot <= -2.0 * entry credit` (combo cost reaches `3.0x` entry credit), then deduct `rt_cost_usd`.
  3. **Time Exit (`TIME_<exit_dte>DTE`, e.g., `TIME_21DTE` / `TIME_10DTE` / `TIME_7DTE`):** Close cleanly when `remaining_dte <= exit_dte` (cuts late-cycle gamma exposure).
  4. **End-of-Series (`EOD_FORCE_CLOSE`):** Force-close any open positions on the final bar of the backtest window so no unrealized PnL is stranded.
- **Full MTM Drawdown:** Daily equity curve is marked to market (`cash + sum(open_unrealized_pnl)`) every single trading day — drawdown is never hidden between closed trades.
