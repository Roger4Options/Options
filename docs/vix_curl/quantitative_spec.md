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

## 2. Option Pricing, Strike Selection & Exits (`B1`)
- **Short Put Strike (`~25Δ`):**
  $$K_{\text{short}} = \text{round}\!\left(S_t \cdot e^{-0.6745 \cdot \sigma_t \sqrt{T}}\right), \qquad K_{\text{long}} = K_{\text{short}} - 10$$
  where $\sigma_t = \max(0.08, \text{VIX}_t / 100)$ and $T = 30/365$.
- **Spread Valuation & Skew:** Priced via Black-Scholes (`options_lab.core.pricing.black_scholes_price`) with `+2.0%` put skew on the short strike and `+3.0%` on the long wing, minus `$0.10` entry slippage and `$0.10` exit slippage plus `$2.60/contract` round-trip commission.
- **OCC Holiday-Safe Expiry:** Snaps `as_of + 30d` to the nearest Friday and rolls back off US market holidays (`is_us_market_holiday`).
- **Exits:** Close on the first of `spread_val <= 0.50 * credit` (50% TP), `spread_val - credit >= 2.0 * credit` (2x SL), or `DTE <= 10`.

## 3. Futures Sizing & Exits (`B2`)
- **Hard Stop:** $S_{\text{stop}} = C_t - 2.5 \times \text{ATR}_{14}(t)$.
- **Exits:** First of `Low <= S_stop`, `VIX_t <= 0.80 * VIX_entry`, or `hold_days >= 15`.
- **Cost Model:** `$2.50` round-trip commission + `2 ticks` slippage per `MES`.
