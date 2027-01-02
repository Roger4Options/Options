# JDB (`@JDB_trading`) — Quantitative & Backtesting Specification

This specification translates JDB's higher-timeframe contrarian trading system (documented in [strategy_report.md](./strategy_report.md)) into deterministic, causal rules suitable for algorithmic scanning and historical backtesting across [`src/options_lab/strategies/jdb/models.py`](../../src/options_lab/strategies/jdb/models.py), [`backtest.py`](../../src/options_lab/strategies/jdb/backtest.py), [`portfolio.py`](../../src/options_lab/strategies/jdb/portfolio.py), [`scanner.py`](../../src/options_lab/strategies/jdb/scanner.py), [`advisor.py`](../../src/options_lab/strategies/jdb/advisor.py), [`report.py`](../../src/options_lab/strategies/jdb/report.py), and [`options_check.py`](../../src/options_lab/strategies/jdb/options_check.py).

---

## 1. Data Model & Timeframes

* **Input Data:** Split- and dividend-adjusted OHLC bars `(date, open, high, low, close)` (volume is explicitly ignored per JDB's rules).
* **Execution Timeframes:** Higher timeframes only — **Weekly (`W`)**, **Monthly (`M`)**, or **Quarterly (`Q`)** resampled strictly from daily bars:
  * `open` = first open in period
  * `high` = max high in period
  * `low` = min low in period
  * `close` = last close in period
* **Anti-Lookahead Constraint:** Every indicator, swing pivot, dominant-MA streak, and signal evaluated at bar `t` uses strictly data from bars `0..t`. Entries triggered on bar-close (`Component 1 breakout`, `Component 3/4`) execute at `close[t]` + slippage (matching JDB's *"enter right before candle close or after-hours"*). Intraday limit setups (`Component 2` retracement, default `55%` inside the Golden Pocket) trigger only on bars `t' > t_confirm` where `high[t'] >= entry_price`.

---

## 2. Indicator Definitions (Zero Overfitting Rule)

Only four standard indicators are permitted; moving-average lengths are **never** curve-fitted:

1. **Moving Averages (`SMA` & `EMA` for `N ∈ {20, 50, 200}`):**
   * `SMA_N[t] = (1/N) * sum(close[t-N+1 : t+1])`
   * `EMA_N[t] = α * close[t] + (1 - α) * EMA_N[t-1]`, with `α = 2 / (N + 1)`, seeded with `SMA_N`.
2. **Bollinger Bands (`N = 20`, `k = 2.0`):**
   * `BB_mid[t] = SMA_20[t]`
   * `BB_std[t] = population_stdev(close[t-19 : t+1])`
   * `BB_upper[t] = BB_mid[t] + 2.0 * BB_std[t]`
   * `BB_lower[t] = BB_mid[t] - 2.0 * BB_std[t]`
   * **Band Slope (flattening metric):** `slope_upper[t] = (BB_upper[t] - BB_upper[t-L]) / (L * BB_upper[t-L])` (default `L = 4` bars). A band is **flattening** when `|slope| <= flat_slope_max` (default `0.006` / 0.6% per bar) after a directional move.
3. **Relative Strength Index (`RSI`, Wilder's `N = 14`):**
   * Standard Wilder exponential smoothing of average gains/losses.
   * **Regime Limits (JDB Rule):** Do **not** use 70/30 as standalone buy/sell triggers. In bull markets `40` acts as typical support; in bear markets `60` acts as typical resistance. Deep extremes for high-conviction divergence are `RSI >= 70` (tops) or `RSI <= 30` (bottoms).
4. **Fibonacci Retracement (Component 2 — Pre-Sized Hysteresis Defaults):**
   * Given confirmed swing top `H` (`100%`) and subsequent swing low `L` (`0%`), with `R = H - L > 0`:
     * `Fib(p) = L + p * (H - L)`
     * `Entry = L + retracement_entry_fib * (H - L)` — default **`0.55`** (`55%`, deeper inside the `50%–61.8%` Golden Pocket; classic `0.50` overridable via `StrategyConfig`).
     * `Fib618 = L + 0.618 * (H - L)`
     * `Stop-Loss = L + retracement_stop_fib * (H - L)` — default **`0.78`** (`78%` pre-sized hysteresis stop above `61.8%–70%` stop-hunt wicks; classic `0.6944` overridable via `StrategyConfig`).

---

## 3. Formal Component Specifications

### Component 1: Dominant MA on Dominant Timeframe

#### 3.1 Dominant MA Detection (with "1 Bad Candle" Tolerance)
For each candidate `M ∈ {SMA20, EMA20, SMA50, EMA50}` at bar `t - 1` (immediately prior to a potential breakout on bar `t`):
* Compute the **Bull Streak** `S_bull(M, t-1)`: longest contiguous backward run of bars ending at `t-1` where `close > M`, allowing **at most 1 "bad candle"** (`bad_count <= 1`) provided the bad candle satisfies:
  * It is a single isolated close (`close[j] <= M[j]`) with minor breach `|close[j] - M[j]| / M[j] <= max_bad_breach_pct` (default `3.0%`), and both `j-1` and `j+1` close back on the dominant side.
* Symmetrically compute the **Bear Streak** `S_bear(M, t-1)` where `close < M` (at most 1 minor upward bad candle).
* **Dominance Qualification:**
  * Bullish dominant trend: `S_bull(M, t-1) >= min_bull_candles` (JDB default: **`70`**, configurable down to e.g. `40` for sensitivity testing).
  * Bearish dominant trend: `S_bear(M, t-1) >= min_bear_candles` (JDB default: **`40`**).
* **Selection Priority:** Prefer the **shortest** qualifying MA (`MA20` over `MA50`, because the gap to `MA200` maximizes R/R); between `SMA` and `EMA` of the same period, pick the one with the longer clean streak (tie-break by more near-touches within `±2.5%` without breaking).

#### 3.2 Entry, Stop-Loss, Target & Trailing Rules
* **Breakout Short (Bull Dominant MA Broken):**
  * Trigger at bar `t`: `S_bull(M, t-1) >= min_bull_candles` and `close[t] < M[t]`.
  * Entry: `E = close[t]`.
  * Initial Stop-Loss: `SL_0 = max(high[t], M[t]) * (1 + stop_buffer_pct)` (default `stop_buffer_pct = 0.025` / `2.5%` pre-sized hysteresis buffer; classic `0.005` overridable).
  * Target: `SMA200[t]` directly for R/R check.
  * Trailing Stop: Once unrealized gain `>= 1R`, trail `SL` each closed bar `k` to `min(SL_{k-1}, M[k] * (1 + stop_buffer_pct))` (never widen stop).
* **Breakout Long (Bear Dominant MA Broken):** Symmetric mirror (`close[t] > M[t]`, `SL_0 = min(low[t], M[t]) * (1 - stop_buffer_pct)`, target `SMA200[t]`, trail `SL` upward behind `M[k]`).

---

### Component 2: Golden Pocket Retracement Short (`55%` Entry / `78%` Hysteresis Stop)

#### 3.1 Precondition Gate (Mandatory)
Component 2 is **armed** ONLY when at least one of two structural triggers has occurred within the lookback window:
1. **Dominant MA Breakdown:** A Component 1 bearish breakdown below dominant `MA20`/`MA50` has already fired; **OR**
2. **Blow-Off Top ("Pointed-Roof / House Pattern"):**
   * A parabolic rally where `peak_high / min(lows[rise_start : peak_idx + 1]) - 1 >= blowoff_min_gain` (default `>= +80%` within `blowoff_rise_bars = 26` bars),
   * Followed by a sharp drop `1 - low[t] / peak_high >= blowoff_min_drop` (default `>= 20%` from `H`) with `fall_bars <= max(rise_bars, 4)`.

#### 3.2 Causal Retracement State Machine
1. **ARMED:** Track rolling peak `H` (`100%`) and dynamically update lowest trough `L` (`0%`) whenever a new low prints (`low[t] < L`).
2. **QUALIFIED:** Once a bounce begins after `L` is established (`t > trough_bar`), compute:
   * `Entry = L + retracement_entry_fib * (H - L)` (default `0.55`)
   * `Stop  = L + retracement_stop_fib * (H - L)` (default `0.78`)
   * `Target = MA200[t]` (must satisfy `Target < Entry`)
   * Check R/R gate: `(Entry - Target) / (Stop - Entry) >= min_rr` (default `5.0`, or configurable).
3. **FILL:** On any subsequent bar while armed (and before `open` gaps above `61.8%` / `Stop` or `low` hits `MA200` first), if `high[t] >= Entry`, enter **SHORT** at `max(Entry, open[t])`. If `bar.open <= 61.8%` and `bar.high >= Stop` on the same entry bar, the fill is booked and immediately stopped out for `-1R` (`SL_same_bar`, zero look-ahead).
4. **DISARM:** Cancel pending setup if `open[t] >= Stop` or `open[t] > Fib618` before fill, if `low[t] <= MA200[t]` before fill, or after `max_arm_bars` (default `40` bars).

---

### Component 3: Bollinger Bands (Bull Pullbacks & Flattening Tops)

1. **Bull-Market Continuation Long (`C3_BB_BULL_LONG`):**
   * Trend filter: `close[t] > SMA200[t]` and `BB_mid` rising (`BB_mid[t] > BB_mid[t-4]`).
   * Trigger: `low[t] <= BB_lower[t]` and `close[t] > BB_lower[t]` (rejection wick off lower band).
   * Stop-Loss: `SL = min(low[t], BB_lower[t]) * (1 - stop_buffer_pct)`.
   * Target: `entry + 2.5 * (BB_upper[t] - BB_lower[t])` (trailed behind `EMA20` after `+1R`).
2. **Speculative Top Short (`C3_C4_TOP_SHORT`, Flattening Upper Band):**
   * `|slope_upper[t]| <= flat_slope_max` (`0.006`) after an uptrend (`close[t] > MA200[t]`),
   * Price tests/wicks against `BB_upper[t]` (`high[t] >= BB_upper[t] * 0.99`) and closes below `BB_upper[t]`.
   * Stop-Loss: `SL = max(high[t], BB_upper[t]) * (1 + stop_buffer_pct)`.
   * Target: `MA200[t]`.
   * *Note:* Gated by Component 4 negative RSI divergence (`require_div_for_speculative_top = True`, "Double Intersection"). Bear-market continuation shorts are intentionally not mechanically generated separately (covered by `C2` retracement shorts under the macro regime gate).

---

### Component 4: RSI Divergences & Confluence Scoring

* **Causal Pivot Detection:** A confirmed local pivot high at bar `p` requires `left` bars before and `right` bars after (default `left=3, right=2`), so it is strictly known only at bar `t = p + right` (zero lookahead). The most recent pivot must be recent (`t - p2 <= 6`).
* **Negative (Bearish) Divergence:** Two consecutive confirmed pivot highs `p1 < p2` within `div_max_span` (`30`) bars where:
  * `high[p2] > high[p1]` (higher price high),
  * `RSI[p2] < RSI[p1] - div_min_rsi_delta` (lower RSI high, default `div_min_rsi_delta = 3.0`),
  * Deep-extreme filter: `RSI[p1] >= 70.0` (high-conviction extreme).
* **Positive (Bullish) Divergence:** Mirror with pivot lows (`low[p2] < low[p1]`, `RSI[p2] > RSI[p1] + 3.0`, `RSI[p1] <= 30.0`).
* **Confluence Rule ("Double Intersection"):** Component 4 is **disabled as a standalone entry** by default (matching JDB's explicit warning) and acts as a high-conviction confirmation/confluence tag for Component 3 flattening-band extremes and Component 2 retracements.

---

## 4. Money Management & "Cake vs. Cherry" Options Model

### 4.1 Fixed-Risk Position Sizing
For every qualifying trade with account equity `Eq` and risk fraction `r` (default `1.0%`, i.e., `RiskBudget = Eq * r`):
* **R/R Filter:** Reject any trade where expected R/R `< min_rr` (JDB default **`5.0`**; configurable to test sensitivity).
* **Linear-Only Mode:**
  * `Units = RiskBudget / |Entry - Stop|`
* **Cake vs. Cherry Mode (JDB 2/3 + 1/3 Split):**
  * **Cake Risk (`2/3 * RiskBudget`):** Allocated to stocks/futures (`Units_cake = (2/3 * RiskBudget) / |Entry - Stop|`).
  * **Cherry Risk (`1/3 * RiskBudget`):** Allocated to a **3-strike laddered OTM option structure** (calls for longs, puts for shorts) with maturity `T` (default `6–12 months` depending on timeframe), zero stop-loss on options (max option loss = `1/3 * RiskBudget`).

### 4.2 Laddered Option Strike Hand-Off Mechanics
Given `Entry (E)` and `Target (G)` (with distance `D = |G - E|`, direction `s ∈ {+1, -1}`):
* **3 Strikes (Backtest vs. Live Proposals):**
  * **Backtest (`jdb/backtest.py`):** `K_1 = E + s * 0.50 * D`, `K_2 = E + s * 0.75 * D`, `K_3 = E + s * 1.00 * D` (e.g., `100 → 200` gives `150 / 175 / 200`).
  * **Live `jdb_original` Proposals (`core/instruments.py`):** Places `K_1 / K_2 / K_3` at `1/3`, `2/3`, and `100%` of `Entry → Target` to keep closer strikes liquid.
* **Option Valuation (Backtest Proxy when Live Chains Are Unavailable):**
  * European Black-Scholes closed-form price `BS(S, K, T_rem, r_f, σ)` where implied volatility `σ` is estimated causally from trailing realized volatility (discounted by `low_iv_discount = 0.85` during low-IV retracements/flat-Bollinger tops).
  * **JDB Intrinsic-Value R/R Check:** Verify combined intrinsic payoff at `G` (plus `K_3` extension) divided by `RiskBudget >= min_rr`.
* **Staged Exit Hand-Off Rules (Exact JDB Spec):**
  1. When price reaches `K_1` → **close linear Cake** at `K_1` (locking guaranteed linear profit); hold `K_1, K_2, K_3` options.
  2. When price reaches `K_2` → **close `K_1` option** (collecting intrinsic/mark value); hold `K_2, K_3` options.
  3. When price reaches `K_3` → **close `K_2` option**; keep `K_3` option as an uncapped tail runner until expiry or trend exit.
  4. If linear Stop-Loss hits before `K_1` → close Cake for `-2/3 R`; options remain capped at `-1/3 R` max (total loss strictly `<= 1.0 R`, preserving the **"No Big Loss"** invariant).

---

## 5. Discretionary-to-Quantitative Mapping & Known Limitations

| JDB Discretionary Concept | Quantitative Proxy in `strategies/jdb/backtest.py` | Sensitivity / Caveat |
| :--- | :--- | :--- |
| "Naked eye" pre-selection of ~50 growth/bubble tickers | User-supplied watchlist (`--ticker` / `--csv`) | Avoids survivorship bias only if delisted/failed bubble leaders are included in backtests. |
| Visual fit of SMA vs. EMA & dominant timeframe | Automated streak length (`≥70` bull / `≥40` bear) with 1-bad-candle tolerance & touch count tie-break | Real charts sometimes shift dominance (`MA50 → MA20`) mid-trend; trailing logic approximates this. |
| "Pointed-Roof" blow-off top | `>= +80%` gain in `<= 26` bars followed by `>= 20%` drop in `<= max(rise_bars, 4)` | Parameterized on `StrategyConfig` (`blowoff_min_gain`, `blowoff_min_drop`, `blowoff_rise_bars`) for robustness checks. |
| Macro / Margin-Debt & Leader-First overlays | Not hardcoded into price-only signals; intended as a regime filter / position-sizing overlay | Can be layered on as an external macro CSV filter (`margin_debt_yoy_peak`). |
| Real option chains, bid-ask spread, IV skew | Black-Scholes constant-vol proxy from trailing realized vol + configurable slippage | Real deep-OTM options have wider spreads and skew; treat Cherry returns as idealized upper bounds unless historical option chains are fed in. |

---

## 6. Multi-Ticker Portfolio Engine & Risk Controls (`options_lab.strategies.jdb.portfolio`)

To reflect JDB's ~50-ticker watchlist workflow ([`config/watchlists/jdb_50.json`](../../config/watchlists/jdb_50.json)) without inflating performance via independent per-ticker accounts, [`src/options_lab/strategies/jdb/portfolio.py`](../../src/options_lab/strategies/jdb/portfolio.py) runs a **single synchronized calendar-date portfolio simulation**:

1. **Unified Compounding Equity:** All tickers share one portfolio equity pool `Eq[d]`; position sizes (`RiskBudget = Eq[d] * risk_per_trade`) dynamically scale with live realized portfolio equity.
2. **Deterministic Signal Ranking:** When multiple tickers trigger valid crossroads on the same higher-timeframe bar date `d`, candidates are sorted by **expected R/R descending** (tie-broken deterministically by ticker & component) so the highest-asymmetry setups receive capital first.
3. **Portfolio Risk Caps:**
   * `max_per_ticker_direction = 1` (at most 1 active linear Cake trade per ticker & direction; lingering capped-risk Cherry option runners do not block a fresh signal).
   * `max_concurrent_positions` (default `10` active linear trades).
   * `max_open_risk_pct` (default `10%` simultaneous active risk across open Cake trades).
4. **Component Isolation & Watchlist Scanner:** Supports `--components C2` (or `C1,C2`, `ALL`) for attribution and ablation, plus `--scan-latest` to list currently armed Component 2 (`50%–61.8%` retracement) setups and recent signals across all 50 tickers.
5. **Local CSV Caching:** Downloaded Yahoo Finance daily series are cached under `data/cache/` so repeated parameter/component sweeps across all 50 tickers execute in ~1 second.

---

## 7. Live Production Execution & Hysteresis Controls (`advisor.py`, `app/sync.py`, `app/watcher.py`)

Beyond the pure bar-by-bar backtester, live production scans and intraday monitoring apply five additional operational rules:
1. **Default `$20k` Account Profile (`config/profiles.json`):** `small_20k` defaults to `strategy_mode = "jdb_only"` (`$20,000` 100% JDB, `1R = $600` at `3%`, `Max Open Risk = $2,000`, TimeFlies OFF).
2. **Direct CME Futures Universe (`config/watchlists/cme_futures.json`):** Slow Sync automatically merges `17` continuous CME futures (`ES=F`, `NQ=F`, `RTY=F`, `YM=F`, `GC=F`, `SI=F`, `HG=F`, `CL=F`, `NG=F`, `6E=F`, `6B=F`, `ZN=F`, `ZB=F`, `ZC=F`, `ZW=F`, `ZS=F`, `BTC=F`) into JDB scans; non-index futures are exempt from the `QQQ < W-EMA20` equity short gate.
3. **Macro Short-Regime Hysteresis (`AdvisorConfig.short_regime_hysteresis_pct = 0.015`):** Applies a `±1.5%` deadband around `QQQ` Weekly `EMA20` in live advisor evaluations to avoid weekly regime flip-flopping.
4. **Live Intraday Entry-State Hysteresis (`app/watcher.py::ENTRY_HYSTERESIS_EXIT_PCT = 1.0`):** Once a signal transitions to `ENTRY_SIGNAL`, the 5-minute watcher holds `ENTRY_SIGNAL` across `<= 1.0%` pullback noise as long as `Live R/R >= min_rr`, stop is unhit, and risk/sector guards allow it.
5. **Instrument-Aware Stop Alerts (`app/watcher.py::_check_jdb_open_position`):** For **EU Debit Option Spreads (`option_spread`)**, `EXIT_SL` notes that max loss is capped at debit paid and advises confirming on **weekly close** before selling an intra-week wick; for **CME Futures / Linear Shares**, `EXIT_SL` enforces an immediate hard stop.

