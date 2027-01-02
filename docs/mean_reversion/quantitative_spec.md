# Connors `RSI(2) + IBS` — Quantitative Specification (`mean_reversion`)

*Source of truth: `src/options_lab/strategies/mean_reversion/backtest.py` and `advisor.py`.*

## 1. Indicator Definitions (Strictly Causal)
For daily (or weekly) OHLC bar $t$:
- **Trend Filter:**
  $$\text{SMA}_{200}(t) = \frac{1}{200}\sum_{k=0}^{199} C_{t-k} \quad (\text{Weekly: } \text{SMA}_{50})$$
- **Short-Term Mean:**
  $$\text{SMA}_{5}(t) = \frac{1}{5}\sum_{k=0}^{4} C_{t-k}$$
- **2-Period Wilder RSI:** `compute_rsi(closes, 2)` using strictly historical closes up to bar $t$.
- **Internal Bar Strength (IBS):**
  $$\text{IBS}_t = \frac{C_t - L_t}{H_t - L_t} \in [0, 1]$$
- **Average True Range (`ATR(14)`):** 14-bar simple moving average of True Range $\max(H_t - L_t, |H_t - C_{t-1}|, |L_t - C_{t-1}|)$.

## 2. Entry, Exit & Sizing Formulas
- **Entry Condition (Close of bar $t$, flat):**
  $$C_t > \text{SMA}_{\text{trend}}(t) \;\land\; \text{RSI}_2(t) < \theta_{\text{RSI}} \;\land\; \text{IBS}_t < \theta_{\text{IBS}}$$
  where $(\theta_{\text{RSI}}, \theta_{\text{IBS}}) = (10, 0.25)$ on Daily and $(15, 0.30)$ on Weekly.
- **Hard Stop:**
  $$S = C_t - 3.0 \times \text{ATR}_{14}(t)$$
- **Position Sizing (`$20,000` default):**
  - Risk per 1 Micro contract: $R_1 = (C_t - S) \times \text{micro\_pt\_val} \times \text{price\_mult}$.
  - Maximum contracts:
    $$Q = \min\!\left(\left\lfloor \frac{\text{Equity} \times 0.03}{R_1} \right\rfloor,\; \left\lfloor \frac{\text{Equity} \times 0.30}{\text{micro\_margin}} \right\rfloor\right)$$
  - Small-account floor: if $Q = 0$ but $R_1 \le 1.5 \times (0.03 \times \text{Equity})$ and $\text{micro\_margin} \le 0.30 \times \text{Equity}$, allow $Q = 1$; otherwise flag `ENTER_LONG_USE_SPREAD`.
- **Exit Conditions (evaluated from bar $t+1$, first trigger wins):**
  1. **Gap-Safe Hard Stop:** If $L_d \le S$, exit at $\min(S, O_d)$ (honest overnight gap fill).
  2. **Mean-Reversion Profit Exit (Close):** $C_d > H_{d-1}$ (previous bar high), $C_d > \text{SMA}_5(d)$, or $\text{RSI}_2(d) > 70$.
  3. **Time Exit:** `hold_bars >= 7` (Daily) or `4` (Weekly), plus end-of-series force close on the final bar.
- **Universe (`DEFAULT_MR_SYMBOLS`):** `SPY` (`MES`), `DIA` (`MYM`), `GLD` (`MGC`), `QQQ` (`MNQ`), `IWM` (`M2K`).
- **Transaction Cost Model:** `$2.50` IBKR round-trip commission + `2 ticks` (`0.02 × pt_val`) slippage per contract.
