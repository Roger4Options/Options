# Simon Black "TimeFlies" — Quantitative & Backtesting Specification

This specification formalizes Simon Black's 5-leg **TimeFlies** spread (documented in [strategy_report.md](./strategy_report.md)) into a causal, daily mark-to-market options backtester implemented in [`src/options_lab/strategies/timeflies/backtest.py`](../../src/options_lab/strategies/timeflies/backtest.py).

---

## 1. Instruments, Data & Real Historical Volatility Surface

* **Underlyings Supported (`SYMBOL_PROFILES`):**
  * **`^RUT`** (Russell 2000 Index — Simon Black's primary vehicle; multiplier `100`, strike increment `5`, allocated capital `$3,000`/lot).
  * **`^GSPC`** (`SPX`, S&P 500 Index — multiplier `100`, strike increment `5`, allocated capital `$6,000`/lot).
  * **`XSP`** (Mini-SPX proxy scaled `0.1 × ^GSPC` — multiplier `100`, strike increment `1`, allocated capital `$600`/lot; smaller EU accounts).
  * **`IWM`** / **`SPY`** / **`QQQ`** (Liquid ETF equivalents — strike increment `1`, allocated capital `$300` / `$600` / `$600` per lot; `QQQ` uses `^VXN`, fallback `^VIX × 1.20`).
* **Profile Status Note (`config/profiles.json`):** TimeFlies is **disabled by default on `small_20k`** (`strategy_mode = "jdb_only"`, `timeflies_capital = 0.0`, Strategy Board card shows `OFF IN PROFILE`), and remains available via opt-in Barbell profiles (`small_20k_rut`, `small_20k_original`) or Web UI Settings.
* **Real Daily Implied Volatility Feed (`^VIX` / `^RVX`):**
  * Instead of flat constant volatility, the engine downloads real daily historical **`^RVX`** (CBOE Russell 2000 Volatility Index, fallback `^VIX × 1.25`) for `^RUT`/`IWM`, and **`^VIX`** for `^GSPC`/`XSP`/`SPY`.
  * **Empirical Skew & Term-Structure Surface `σ(K, T, t)`:**
    * Base 30-day ATM IV on day `t`: `σ_atm(t) = VIX_series[t] / 100`.
    * **Term-Structure Adjustment:** Short-dated (`8–15 DTE`) ATM IV reacts more sensitively during spikes and sits slightly lower in calm contango (`term_factor = (T / (30/365)) ** (-0.06)` when `VIX > 22`, else `(T / (30/365)) ** (+0.04)` in normal contango).
    * **Strike Skew (Smirk):** For moneyness `m = (K - S) / S`:
      * Downside puts (`m < 0`): `σ(K, T) = σ_atm * (1 + skew_put * |m|)` (default `skew_put = 2.5`, i.e., a `2.5%` OTM put trades at `+6.25%` relative IV above ATM).
      * Upside calls (`m > 0`): `σ(K, T) = σ_atm * max(0.75, 1 - skew_call * m)` (default `skew_call = 1.0`, modeling normal equity call skew decay).

---

## 2. Exact 5-Leg Construction Rules (Thursday Close Entry)

At each qualifying entry day `t` (default **Thursday**, `bar.date.weekday() == entry_weekday` = `3`, when no TimeFlies trade is currently open) with spot price `S = close[t]`:

* **Expirations:**
  * `T_front`: **`front_dte`** calendar days (default **`8` DTE** = next Friday; configurable to `14` DTE).
  * `T_back`: **`back_dte`** calendar days (default **`15` DTE** = following Friday; configurable to `21` DTE).
* **Strike Rounding:** Rounded to exchange strike increments (`5` pts for `RUT`/`SPX`, `1` pt for `IWM`/`SPY`/`XSP`).
* **Leg Group A — Put Diagonal (`2` legs):**
  1. **`-1` Short Put (`K_ps`, `T_front`):** `K_ps = round_strike(S * (1 - put_short_otm_pct))` (default `2.25%` OTM — Simon Black's `2.2%–2.3%` rule).
  2. **`+1` Long Put (`K_pl`, `T_back`):** `K_pl = round_strike(K_ps - put_diag_width)` where `put_diag_width = max(step, S * put_diag_width_pct)` (default `0.45%` of spot ≈ `10` pts on `RUT` at `2200`).
* **Leg Group B — Call Broken Wing Butterfly (`3` legs, `4` contracts total, all on `T_front`):**
  3. **`+1` Lower Long Call (`K_c1`, `T_front`):** `K_c1 = round_strike(S * (1 + call_lower_otm_pct))` (default `+0.45%` above spot).
  4. **`-2` Body Short Calls (`K_c2`, `T_front`):** `K_c2 = round_strike(K_c1 + w_in)` where `w_in = max(step, S * bwb_inner_width_pct)` (default `0.70%` of spot ≈ `15` pts on `RUT`).
  5. **`+1` Upper Protective Call (`K_c3`, `T_front`):** `K_c3 = round_strike(K_c2 + w_out)` where `w_out = 2 * w_in` (default `1.40%` of spot ≈ `30` pts on `RUT`).

### Initial Greeks & "Perfect Curve" Verification
At entry, the engine computes analytical Black-Scholes Greeks summed across all 5 legs (`× 100` multiplier):
* **Net Delta (`Δ`):** Near delta-neutral (typically within `[-5, +5]` share-equivalents per lot).
* **Net Theta (`Θ`):** Strictly **positive** (earning daily decay).
* **Net Vega (`ν`):** Typically slightly **positive** (back-month long put cushions downside vol spikes).

---

## 3. Capital Allocation, Entry Filters & Daily Management

* **Allocated Capital per Lot (`C_lot`):**
  * Default `$3,000` for `^RUT`, `$6,000` for `^GSPC`, `$600` for `XSP`/`SPY`/`QQQ`, `$300` for `IWM`.
  * Number of lots traded = `max(1, floor((Equity * capital_utilization) / C_lot))` (`TimeFliesConfig.capital_utilization = 0.50` default in backtest; `TimeFliesAdvisorConfig.max_utilization_pct = 0.30` in live advisor; or fixed `1` lot for per-lot benchmarking).
* **Volatility Regime & VRP Filters:**
  * **Per-Symbol IV Cap (`DEFAULT_MAX_IV_BY_SYMBOL`):** `25%` (`^GSPC`, `XSP`, `SPY`) and `30%` (`^RUT`, `IWM`, `QQQ`), configurable via `--max-vix` / `--min-vix`.
  * **IV Cooldown Hysteresis (`vix_hysteresis_pts = 2.0` / `iv_cooldown_hysteresis_pts = 2.0`):** After IV breaches the cap, stays stood down until IV cools at least `2.0` points below the cap (`<= max_iv - 2.0`).
  * **Positive VRP Guard (`require_positive_vrp`):** Enforced by default in the live advisor (`TimeFliesAdvisorConfig.require_positive_vrp = True` → `STAND_DOWN_NEG_VRP` whenever `ATM IV - 20d RVol < 0`; optional `False` default in backtest for unconstrained sensitivity testing).
* **Daily Mark-to-Market Exit Priority (Evaluated Each Trading Day `d > entry_day`):**
  1. **Profit Target (`profit_target_pct = +10%` of `C_lot`):** Close entire 5-leg structure at market close if `Net_PnL >= +0.10 * C_lot`.
  2. **Hard Stop-Loss (`stop_loss_pct = 0.18`, i.e., `-18%` of `C_lot`):** Close entire structure if `Net_PnL <= -stop_loss_pct * C_lot`.
  3. **Optional Downside Calendar Defense (`--enable-adjustment`):** If enabled and spot falls below `K_ps` before `4 DTE` (once per trade), adds a matching `+1` Back / `-1` Front Put Calendar at `K_pl` (adding `(p_b - p_f) * 100` to `net_entry_debit_per_lot` plus `0.5 × combo_slip + 2 × commission`, without changing `allocated_capital`).
  4. **Hard Anti-Gamma Time Stop (`exit_dte = 2`):** Force-close all remaining legs when remaining front-expiration calendar days `<= 2` (Wednesday close before Friday expiry).

---

## 4. Transaction Cost & Slippage Model (Critical for 5-Leg Strategies!)

A TimeFlies trade consists of **6 option contracts across 5 strikes** (`-1 K_ps`, `+1 K_pl`, `+1 K_c1`, `-2 K_c2`, `+1 K_c3`) = **12 contract fills round-trip**!
* **Flat Per-Lot Combo Slippage (`combo_slip_per_side_usd`):** Per-symbol baseline combo fill friction (`$20`/side `^RUT`, `$25`/side `^GSPC`, `$4`/side `XSP`, `$3`/side `IWM`/`SPY`/`QQQ`), doubled/stressed via `--stress`.
* **Commissions & Exchange Fees (`commission_per_contract`):** **`$1.15`/contract** on index options (`^RUT`, `^GSPC`), **`$0.85`/contract** on `XSP`, and **`$0.65`/contract** on ETFs (`IWM`, `SPY`, `QQQ`).

---

## 5. Known Modeling Limitations

1. **Daily Close vs. Intraday Touch:** Exits are evaluated on daily closing prices and daily `^VIX`/`^RVX` closes. Intraday profit targets hit mid-session (e.g., Tuesday morning) may fill slightly earlier in live trading; conversely, intraday crash stops can slip worse than daily closes.
2. **Synthetic Skew Surface vs. Full OPRA Chains:** Using real historical `^VIX`/`^RVX` captures real crash vol expansion accurately, but exact strike-by-strike wing skew (`K_c3` call wing vs. `K_pl` put diagonal) is parameterized rather than read from paid historical OPRA option chains. Always run `--stress` and verify live broker quotes in OptionStrat / IBKR before trading live.
