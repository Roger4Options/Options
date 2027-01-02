# VIX Panic Curl — Quantitative Specification (`vix_curl`)

*Source of truth: `src/options_lab/strategies/vix_curl/backtest.py` and `advisor.py`.*

## 1. Signal & Regime Equations (Strictly Causal)
Given aligned daily `SPY` bars and `^VIX` closes up to day $t$:
- **5-Day Rolling VIX Peak:**
  $$V_{\text{peak}}(t) = \max_{k \in [1, 5]} \text{VIX}_{t-k}$$
- **Curl-Down Drop Fraction:**
  $$d(t) = \frac{V_{\text{peak}}(t) - \text{VIX}_t}{V_{\text{peak}}(t)}$$
- **Entry Condition (flat):**
  - `B1`: $V_{\text{peak}}(t) \ge \theta_{\text{VIX}} \;\land\; d(t) \ge 0.05$
  - `B2`: $V_{\text{peak}}(t) \ge \theta_{\text{VIX}} \;\land\; d(t) \ge 0.06$
  where $\theta_{\text{VIX}} = 25.0$ (primary) or $28.0$ (strict).

- **Prolonged-Bear Guard (Default ON in `VixCurlConfig`):**
  - Tracks trading sessions since the rolling `prolonged_bear_high_window = 126`-day `SPY` high.
  - When `days_since_high >= prolonged_bear_days_threshold` (`63` trading days):
    - **`B1`:** Halves maximum BPR allocation (`b1_prolonged_bear_bpr_mult = 0.50` → `<= 10%` BPR instead of `20%`).
    - **`B2`:** Skips entry entirely (`b2_skip_prolonged_bear = True` → `STAND_DOWN_PROLONGED_BEAR`).
- **Minimum Account Floor (`app/strategy_board.py`):** `MIN_VIX_CURL_ACCOUNT_USD = $5,000`.

## 2. Option Pricing, Strike Selection & Exits (`B1`)
- **Short Put Strike (`~25Δ`):** Solved via exact **28-step Black-Scholes delta bisection** (`_solve_put_strike_by_delta` calling `options_lab.core.pricing.bs_price_and_greeks`, rounded to `$1` `XSP` increments), with $K_{\text{long}} = K_{\text{short}} - 10$. (`backtest.py` uses `iv + 0.02` and trading-day maturity `T = round(30 * 252 / 365) / 252`; `advisor.py` uses `iv` and `T = actual_dte / 365.0`.)
- **Spread Valuation, Credit Floor & Sizing:** Priced via Black-Scholes (`options_lab.core.pricing.black_scholes_price`) with `+2.0%` put skew on the short strike and `+3.0%` on the long wing, minus `$0.10` entry slippage and `$0.10` exit slippage plus `$2.60/contract` round-trip commission. Requires minimum net credit **`>= $0.80`** (`$80/spread`) and allows a `1.15×` single-lot BPR tolerance check (`bpr <= max_bpr * 1.15`).
- **OCC Holiday-Safe Expiry:** Snaps `as_of + 30d` to the nearest Friday and rolls back off US market holidays (`is_us_market_holiday`).
- **Exits:** Close on the first of `spread_val <= 0.50 * credit` (50% TP), `spread_val - credit >= 2.0 * credit` (2x SL), `DTE <= 10`, or end-of-series force close.

## 3. Futures Sizing & Exits (`B2`)
- **Hard Stop:** $S_{\text{stop}} = C_t - 2.5 \times \text{ATR}_{14}(t)$, filled gap-safely at $\min(S_{\text{stop}}, O_d)$ when $L_d \le S_{\text{stop}}$.
- **Exits:** First of `Low <= S_stop`, `VIX_t <= 0.80 * VIX_entry`, `hold_days >= 15`, or end-of-series force close.
- **Cost Model:** `$2.50` round-trip commission + `2 ticks` slippage per `MES`.
