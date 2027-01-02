# JDB (`@JDB_trading`) — Backtest Results & Interpretation Guide

This document explains **what the backtest numbers actually mean**, **why each component behaves the way it does across market regimes**, **how to read every metric and live scanner output**, and **which modeling caveats and biases you must account for** before risking real capital.

*Companion documents:*
* Strategy research & 10 assumptions: [strategy_report.md](./strategy_report.md)
* Formal mathematical rules & state machines: [quantitative_spec.md](./quantitative_spec.md)
* Code: [`src/options_lab/strategies/jdb/backtest.py`](../../src/options_lab/strategies/jdb/backtest.py) | [`src/options_lab/strategies/jdb/portfolio.py`](../../src/options_lab/strategies/jdb/portfolio.py)

---

## 1. Headline Backtest Summary (`2011–2026`, `$100,000` Start, `1%` Risk/Trade — Historical Baseline `50%/69.44%/0.5%` & Hysteresis Update)

> **Parameter Update Note (Pre-Sized Entry + Stop Hysteresis):** The detailed tables below document the **audited `2026-12-22` historical baseline** (`retracement_entry_fib = 0.50`, `retracement_stop_fib = 0.6944`, `stop_buffer_pct = 0.005`). Production defaults in `StrategyConfig` (`strategies/jdb/models.py`) were subsequently upgraded to **`retracement_entry_fib = 0.55`**, **`retracement_stop_fib = 0.78`**, and **`stop_buffer_pct = 0.025`** based on a 15-year 50-ticker empirical sweep (`2%` risk, `MaxCat=2`, `QQQ < EMA20`): Max DD dropped **`40.5% → 29.9%`**, CAGR rose **`+8.7% → +9.3%`**, Profit Factor rose **`1.55 → 1.77`** (`WR 41.1% → 45.8%`), and C2 Retracement Shorts flipped from **`-0.06R` (`40.5%` WR)** to **`+0.22R` (`51.7%` WR)**.

All baseline runs below use identical portfolio caps (`max_positions=10`, `max_open_risk=10%`, `min_stop_dist=2%`, `max_notional=50%`, `10 bps` linear slippage, `5%` option spread haircut, `12M` option ladder maturity), **same-bar C2 stop-outs honestly booked as `-1R` (`SL_same_bar`)**, **cross-exchange missing-bar carry-forward**, and **full mark-to-market intra-trade Max Drawdown across both linear Cake and Black-Scholes Cherry option legs**:

| Experiment | Universe / TF | Final Equity | Total Return | CAGR | MTM Max DD | Trades | Win Rate | Profit Factor |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **ALL Components — Linear Only (No Regime Filter)** | 50 tickers / W | `$104,286` | `+4.3%` | `+0.28%` | `42.6%` | 507 | `32.7%` | `1.01` |
| **ALL Components — Cake + Cherry (No Regime Filter)** | 50 tickers / W | **`$435,172`** | **`+335.2%`** | **`+10.29%`** | `36.0%` | 527 | `39.9%` | **`1.49`** |
| **ALL Components — Linear (`MaxCat=2`, `QQQ < EMA20` short gate; legacy `$17k` sleeve run)** | 50 tickers / W | **`$54,418`** | **`+220.1%`** | **`+8.06%`** | **`20.3%`** | 243 | `44.0%` | **`1.67`** |
| **ALL Components — Cake + Cherry (`MaxCat=2`, `QQQ < EMA20` short gate)** | 50 tickers / W | **`$350,306`** | **`+250.3%`** | **`+8.71%`** | **`15.4%`** | 248 | `49.6%` | **`1.99`** |
| **C2 Only (50% Fib Shorts, Blind — No Regime Filter)** — Linear | 50 tickers / W | `$69,154` | `-30.9%` | `-2.43%` | `38.2%` | 123 | `29.3%` | `0.63` |
| **C2 Only (50% Fib Shorts, Blind — No Regime Filter)** — Cake+Cherry | 50 tickers / W | `$76,301` | `-23.7%` | `-1.79%` | `30.3%` | 123 | `31.7%` | `0.71` |
| **C2 Only (`MaxCat=2`, `QQQ < EMA20` short gate)** — Linear | 50 tickers / W | `$101,761` | `+1.8%` | `+0.12%` | `10.5%` | 20 | `45.0%` | `1.15` |
| **C2 Only (`MaxCat=2`, `QQQ < EMA20` short gate)** — Cake+Cherry | 50 tickers / W | `$99,535` | `-0.5%` | `-0.03%` | `7.9%` | 20 | `45.0%` | `0.96` |
| **C3 + C4 Only (Bollinger/RSI)** — Linear | 50 tickers / W | `$136,498` | `+36.5%` | `+2.09%` | `29.2%` | 276 | `34.8%` | `1.14` |
| **C3 + C4 Only (Bollinger/RSI)** — Cake + Cherry | 50 tickers / W | **`$343,054`** | **`+243.1%`** | **`+8.56%`** | **`17.2%`** | 281 | `44.1%` | **`1.93`** |
| **Monthly Timeframe (`--years 15`)** | 50 tickers / M | `$100,000` | `0.0%` | `0.00%` | `0.0%` | **0** | — | — |

> **Audit Note (2026-12-22):** Removing same-bar C2 look-ahead (`M2`) and marking both Cake linear legs and Cherry Black-Scholes option legs (`S13`, `N7`) reveals two distinct facts:
> 1. **C2 Alone:** Blind C2 shorting during a 15-year secular bull market has negative expectancy (`PF 0.63` Linear / `0.71` Cake+Cherry). Adding `QQQ < Weekly EMA20` + `MaxCat=2` eliminates the bulk of bull-market whipsaws and trims C2 drawdown from `38.2% → 10.5%`, bringing **standalone C2 roughly to breakeven** (`PF 1.15` Linear / `0.96` Cake+Cherry across `20` trades) rather than a standalone profit engine.
> 2. **Full Regime-Filtered Portfolio (`C1+C2+C3+C4`):** Combining the `QQQ < Weekly EMA20` short gate + `MaxCat=2` across the **full portfolio** lets `C3_BB_BULL_LONG` and `C1_MA_BREAK_LONG` compound in bull regimes while keeping short bleeding capped — lifting the full portfolio to **`PF 1.67` (`20.3%` DD) Linear** and **`PF 1.99` (`15.4%` DD) Cake+Cherry**. Meanwhile, **`C3+C4 Cake+Cherry`** remains strong (`PF 1.93`, `17.2%` MTM DD).

> **Why Monthly (`M`) shows `0` trades with `--years 15`:**
> `15 years × 12 months = 180` monthly bars, which is **below the `200`-bar warm-up required for Monthly `MA200`** (`t >= 205`). This does **not** mean monthly setups do not exist — to backtest Monthly `MA200`, pass `--years 25` or `--years 30` (providing `300+` monthly bars).

---

## 2. How to Interpret Each Key Finding

### 2.1 Expectancy Profile: "Wrong More Often Than Right" (`35%–43%` Win Rate)
Every run confirms JDB's foundational assumption (*"Vaker fout dan goed"*): **you will lose on more than half of your trades**. The system makes money strictly through **right-tail skewness** (positive payoff asymmetry).

Look at the empirical R-multiple distribution across all **527 trades** (`50T Weekly ALL Cake + Cherry`, audited zero look-ahead):

| R-Multiple Bucket | Trade Count | Share of Trades | JDB's "4 Allowed Outcomes" Mapping |
| :--- | :---: | :---: | :--- |
| **`< -2.0R`** | `2` | `0.4%` | **Gap-Risk Exceptions** (overnight/weekly gaps past linear stop) |
| **`-2.0R` to `-0.5R`** | `282` | `53.5%` | **Small Loss** (normal stop-loss hits, incl. same-bar C2 stops) |
| **`-0.5R` to `+0.5R`** | `85` | `16.1%` | **Break-Even** (trailed stop or Cake/Cherry offset) |
| **`+0.5R` to `+3.0R`** | `107` | `20.3%` | **Small Win** (partial move / K1 hand-off) |
| **`+3.0R` to `+10.0R`** | `46` | `8.7%` | **Big Win** (K2/K3 hand-offs) |
| **`>= +10.0R`** | `5` | `0.9%` | **Super-Tail Win** (up to `+24.49R`, uncapped K3 runner) |

**How to read this:**
* A **low win rate (`33%–44%`) is normal, not a broken system**. Do not optimize for `60%+` win rate — tightening targets destroys the `9.6%` of trades (`>= +3R`) that generate virtually all net profits.
* **Watch `Profit Factor` (`>= 1.5`) and `Avg R` (`>= +0.25R`)**, not win rate.
* **Watch the `< -2.0R` bucket carefully.** Even with strict stop-losses, `2` linear trades gapped violently past their weekly stop: `AMD` short (`2025-10-03 → 2025-10-10`, `-8.10R` linear / `-5.73R` Cake+Cherry) and `HYG` long during the March 2020 COVID crash (`-3.50R`). This empirically validates JDB's rule to **use 100% options (zero linear gap exposure)** whenever event/volatility gap risk is elevated.

---

### 2.2 Component-by-Component Attribution: What Actually Drives Returns?

From the audited 50-ticker 15-year weekly `ALL` run (no regime filter):

| Component | Linear Trades / WR / PF / PnL | Cake + Cherry Trades / WR / PF / PnL | Interpretation |
| :--- | :--- | :--- | :--- |
| **`C3_BB_BULL_LONG`** | `165` / `42.4%` / `PF 1.92` / `+$97.2k` | `171` / `52.6%` / `PF 2.53` / `+$238.9k` | **Workhorse of a secular bull market.** Captures lower-Bollinger pullbacks into final melt-ups (e.g., `$NVDA`, `$LLY`, `$KLAC`). |
| **`C1_MA_BREAK_LONG`** | `11` / `45.5%` / `PF 5.31` / `+$25.4k` | `12` / `50.0%` / `PF 5.50` / `+$49.9k` | **Rare but ultra-clean.** Post-bear-market breakouts above a long-held dominant MA (`≥40` bear bars, like `$TLT` or commodity bottoms). |
| **`C2_FIB50_SHORT`** | `190` / `33.2%` / `PF 0.74` / `-$37.5k` | `193` / `36.3%` / `PF 0.97` / `-$8.5k` | **Regime-dependent bear/bubble-bust engine.** Loses money linearly when fired blindly in a 15-year bull era (`PF 0.74`), reaches roughly breakeven with Cake+Cherry (`PF 0.97`, `Max +20.32R`) or under the `QQQ < EMA20` gate (`PF 1.15` Lin / `0.96` CC), and only shines during confirmed bubble busts (`2022`). |
| **`C3_C4_TOP_SHORT`** | `98` / `24.5%` / `PF 0.46` / `-$46.8k` | `103` / `31.1%` / `PF 1.47` / `+$63.2k` | **Options-dependent top-picking.** Too early/noisy for linear shorts (`PF 0.46`), which is why JDB explicitly warns beginners off Component 4 and uses low-IV options rather than tight linear stops at flat-Bollinger tops. |
| **`C1_MA_BREAK_SHORT`** | `43` / `9.3%` / `PF 0.15` / `-$34.0k` | `48` / `25.0%` / `PF 0.86` / `-$8.4k` | **Weakest mechanical signal.** Initial breakdowns below `MA20/MA50` frequently snap back in violent V-recoveries before rolling over. Use C1 breakdowns primarily as the **precondition that arms C2** rather than chasing the breakdown candle itself. |

**Key Strategic Takeaway:**
Notice why **C2 Only (`PF 0.63` Linear / `0.71` Cake+Cherry blind; `PF 1.15` Linear / `0.96` Cake+Cherry with `QQQ < EMA20`)** is negative blind and roughly breakeven even with a simple index-MA gate across 2011–2026: **2011–2026 was overwhelmingly a secular bull market**, and a mechanical rule shorts routine mid-cycle dips in secular winners (`AMD`, `PLTR`, `MU`). In live trading, JDB overlays **macro/margin-debt peaks + leader-first bubble identification** to avoid shorting early-cycle bull markets — and in the portfolio backtest, the main benefit of `QQQ < EMA20` + `MaxCat=2` is **stopping short bleed so the long trend components (`C3_BB_BULL_LONG`, `C1_MA_BREAK_LONG`) compound cleanly (`PF 1.67` Lin / `1.99` CC)**.

---

### 2.3 Yearly Regime Behavior (`2015–2026`): When the Strategy Thrives vs. Bleeds

Entry-year attribution on the audited 50-ticker Weekly `ALL` run (no regime filter):

| Entry Year | Market Regime | Linear Sum R / PnL | Cake + Cherry Sum R / PnL | Takeaway |
| :--- | :--- | :---: | :---: | :--- |
| **`2016`** | Post-correction breakout | `+37.57R` (`+$39.1k`) | `+21.85R` (`+$21.6k`) | Clean higher-TF trend launches reward both modes. |
| **`2017`** | Ultra-low-vol grinding bull | `-29.44R` (`-$32.8k`) | `-19.21R` (`-$21.2k`) | **Worst regime.** Relentless low-vol grinds chop up contrarian top/retracement shorts. |
| **`2018`** | Q4 vol shock / rate selloff | `-18.49R` (`-$17.9k`) | `+2.57R` (`+$3.8k`) | Sharp V-whipsaws stopped linear legs; unstopped options captured the Q4 drop. |
| **`2020`** | COVID crash → V-melt-up | `+22.33R` (`+$15.8k`) | `+35.15R` (`+$37.4k`) | Large directional displacement pays off big despite March gap losses. |
| **`2021`** | Late-cycle bubble tops → 2022 bust | `-6.09R` (`-$6.5k`) | `+92.16R` (`+$140.0k`) | **Massive Cake+Cherry divergence:** choppy 2021 tops stopped out linear Cakes, while 12M OTM put ladders survived into the 2022 crash (`ARKK`, `NFLX`, `META`, `SHOP`). |
| **`2022`** | Broad bear market | `+15.92R` (`+$14.2k`) | `+11.03R` (`+$15.0k`) | Consistent profits across both modes (aligns with JDB calling 2022 his best year). |
| **`2023`** | AI/semis melt-up launch | `+35.87R` (`+$40.7k`) | `+44.94R` (`+$136.9k`) | Lower-Bollinger bull continuation longs (`C3_BB_BULL_LONG`) captured massive upside. |
| **`2024–2025`** | Narrow mega-cap melt-up + whipsaws | `-33.48R` (`-$42.5k`) | `-3.15R` (`-$5.0k`) | Linear shorts suffered from premature top calls and `AMD` gap; options buffered drawdowns. |
| **`2026`** | Late-cycle volatility & whipsaws | `-5.17R` (`-$6.4k`) | `+0.53R` (`-$1.6k`) | Same-bar C2 stop-outs offset open winners without macro short gating. |

**How to interpret regime drawdowns:**
* Expect **multi-quarter or 1-year flat/bleeding periods during low-volatility grinding bull markets** (e.g., `2017`, `2024–2025` linear). That is the exact cost of waiting for major cyclical crossroads — and explains JDB's **Assumption #10** (you cannot rely on this strategy for monthly living expenses).

---

### 2.4 Why Linear-Only vs. Cake + Cherry Diverge So Sharply (`+4.3%` vs. `+335.2%` Unfiltered)

Always treat **`Linear Only` as a conservative lower bound** and **`Cake + Cherry` as an idealized upper bound**:

1. **Real structural edge of Cake + Cherry (genuine):**
   * **Bounded downside (`-1/3 R` max on Cherry):** Eliminates being shaken out by mid-trend noise before the main move arrives (clearly visible in `2018` and `2021`).
   * **Non-linear convexity (`K1 → K2 → K3` hand-offs):** Turns `+6R` linear trends into `+15R..+24R` payoffs while reducing MTM Max Drawdown (`42.6% → 36.0%` unfiltered; `20.3% → 15.4%` with `QQQ < EMA20` + `MaxCat=2`).
2. **Modeling optimism in Cake + Cherry (must be discounted!):**
   * **No IV Skew / Smile:** Our stdlib Black-Scholes model prices deep-OTM puts (`K2`, `K3`) using the same flat volatility as ATM (`trailing realized vol × 0.85` on low-IV setups). In real equity markets, **deep-OTM puts carry steep upside skew** (often `+10` to `+25` vol points higher than ATM), meaning real Cherry put ladders buy fewer contracts per dollar of risk budget.
   * **Liquidity & Bid-Ask Haircut:** Our `5%` half-spread haircut is realistic for liquid ETFs (`SPY`, `QQQ`, `SOXX`, `TLT`, `GLD`, `NVDA`) but **too optimistic for 12-month deep-OTM options on smaller/European tickers** (`WKL.AS`, `BESI.AS`).
   * **Dynamic IV Crush vs. Vol Expansion:** In real crashes, OTM put IV *expands* (helping Cherry exits at `K2/K3`), whereas in slow grinds, IV *crushes* (hurting Cherry). Constant-vol Black-Scholes averages both effects out.

> **Practical Rule of Thumb:** If a strategy setup is **negative in Linear Only (`PF < 0.8`)** and only looks good in Black-Scholes Cake + Cherry (like `C3_C4_TOP_SHORT`), treat it as **unverified until tested on real historical option chains**. Prioritize setups where **Linear Only is already positive (`PF >= 1.05`)** and Cake + Cherry amplifies an already-valid underlying edge (`C3_BB_BULL_LONG`, `C1_MA_BREAK_LONG`, `C2_FIB50_SHORT`).

---

## 3. Critical Backtesting Biases to Watch Out For

1. **Watchlist Survivorship & Hindsight Selection Bias:**
   * `config/watchlists/jdb_50.json` was constructed in December 2026 using today's prominent leaders (`NVDA`, `SOXX`, `PLTR`, `LLY`, `MSTR`, `WKL.AS`). Backtesting long setups (`C3_BB_BULL_LONG`) on stocks we *already know* became 10-baggers inflates historical long returns. Conversely, `ARKK` or `WKL.AS` are famous bubble busts that flatter short stats.
   * **Mitigation:** Test on an objective, historical index-constituent universe (e.g., top-50 Nasdaq-100 / S&P 500 names *as of 2012*) or run walk-forward out-of-sample tests.
2. **Missing Macro & Margin-Debt Overlay:**
   * JDB does not fire shorts mechanically in every year; he scales short conviction when **Margin Debt peaks** and **bull-market leaders (`$SOXX`, tech, banks) peak first**. Our pure-price backtester omits that macro gate — which is why mechanical shorts bled in `2017` and `2024–2025`.
3. **Weekly Bar Intra-Bar Ordering:**
   * On weekly OHLC bars, we do not know whether `high` or `low` printed first within the same week. Our engine uses a **conservative tie-break** (if both stop-loss and target are touched inside the same bar, stop-loss wins). Still, daily-bar execution inside weekly signals would give tighter fill precision.
4. **Short Borrow & Dividend Costs:**
   * Linear short trades (`Cake`) do not currently deduct hard-to-borrow fees (material on high-beta names like `MSTR`, `COIN`, `ARKK`, `PLTR`) or short dividend obligations.

---

## 4. How to Read the CLI Output & Live Scanner (`--scan-latest`)

### Portfolio Summary Fields
* **`Signals/Trades (skipped by risk cap: N)`:** Shows how often your portfolio was already at `max_positions` (`10`) or `max_open_risk` (`10%`). If `skipped` is very high during crash years, signals are clustered in correlated sectors (e.g., 8 semiconductor stocks firing the same week — **watch sector concentration**, since 8 semis at `1%` each is really one `8%` bet on semiconductors!).
* **`Worst Loss (R)`:** Your primary stress gauge for JDB's **"No Big Loss"** rule. Anything worse than `-1.5R` signals a gap-through-stop event and tells you that ticker/regime requires **options-only sizing** rather than linear stops.
* **`By Component` Table:** Use this to decide which components to enable (`--components C1,C2,C3`) and which ones need stricter filters.

### Live Scanner Output (`--scan-latest`)
1. **`Currently Armed C2 (50%-61.8% Retracement) Setups`:**
   * These are **NOT active market-order entries yet** — they are **watchlist limit alerts**.
   * `trigger_reason` tells you whether the setup was armed by a confirmed dominant-MA break (`post_EMA50_break` / `post_SMA50_break`) or a parabolic `pointed_roof_blowoff`.
   * Wait for price (`last_close`) to rally up to `50% Entry`, place hard invalidation at `SL@70%`, and verify `MA200` target still yields **`exp R/R >= 5.0x`** (skip setups below `5.0x` unless you have high-conviction confluence).
   * Example from `2026-12-11` scan: `IWM` (`close=263.25`, `50% Entry=280.35`, `SL@70%=289.70`, `MA200=219.97`, `exp R/R 6.46x`) and `QQQ` (`close=640.57`, `50% Entry=684.54`, `SL@70%=714.99`, `MA200=508.62`, `exp R/R 5.78x`).
2. **`Recent Signals (last 4 bars)`:**
   * Setups that **already triggered** within the past 4 bars. Check whether current price is still near `E` (valid entry) or has already moved halfway to `T` or breached `SL`.
   * Look for **Double Intersection tags** like `['post_SMA50_break', 'low_IV_retracement', 'C4_neg_RSI_div']` (e.g., `DIA` on `2026-12-04`) — stacked confluence carries higher probability than single-component signals.

---

## 5. Validation Checklist Status (Completed in `validation_report.md`)

All 5 pre-live validation items originally proposed here have been implemented and audited (see full empirical results in [validation_report.md](./validation_report.md)):
1. **30-Year Monthly History (`Completed`):** Re-run via `poetry run python -m options_lab.strategies.jdb.portfolio --watchlist config/watchlists/jdb_50.json --timeframe M --years 30 --compare`.
2. **Option Friction & Put-Skew Stress (`Completed`):** Parameterized via `--opt-spread 0.15 --iv-mult 1.15`.
3. **Sector-Correlation Risk Caps (`Completed`):** Enforced via `--max-per-category 2` (plus live empirical 252d SPY correlation cap in `portfolio/exposure.py`).
4. **Macro Short-Regime Gate (`Completed`):** Enforced via `QQQ < Weekly EMA20` (`±1.5%` hysteresis in live `advisor.py`).
5. **Real Option Chain Verification (`Completed`):** Live Paper TWS chain pulls in the Web Desk + `python run.py options-check --mode spread --fill ask`.
