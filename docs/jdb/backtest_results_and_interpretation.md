# JDB (`@JDB_trading`) — Backtest Results & Interpretation Guide

This document explains **what the backtest numbers actually mean**, **why each component behaves the way it does across market regimes**, **how to read every metric and live scanner output**, and **which modeling caveats and biases you must account for** before risking real capital.

*Companion documents:*
* Strategy research & 10 assumptions: [strategy_report.md](./strategy_report.md)
* Formal mathematical rules & state machines: [quantitative_spec.md](./quantitative_spec.md)
* Code: [`src/options_lab/strategies/jdb/backtest.py`](../../src/options_lab/strategies/jdb/backtest.py) | [`src/options_lab/strategies/jdb/portfolio.py`](../../src/options_lab/strategies/jdb/portfolio.py)

---

## 1. Headline Backtest Summary (`2011–2026`, `\$100,000` Start, `1%` Risk/Trade — Audited Zero Look-Ahead & MTM DD)

All runs below use identical portfolio caps (`max_positions=10`, `max_open_risk=10%`, `min_stop_dist=2%`, `max_notional=50%`, `10 bps` linear slippage, `5%` option spread haircut, `12M` option ladder maturity), **same-bar C2 stop-outs honestly booked as `-1R` (`SL_same_bar`)**, and **mark-to-market intra-trade Max Drawdown**:

| Experiment | Universe / TF | Final Equity | Total Return | CAGR | MTM Max DD | Trades | Win Rate | Profit Factor |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **ALL Components — Linear Only (No Regime Filter)** | 50 tickers / W | `\$103,999` | `+4.0%` | `+0.26%` | `42.9%` | 506 | `32.4%` | `1.01` |
| **ALL Components — Cake + Cherry (No Regime Filter)** | 50 tickers / W | **`\$436,577`** | **`+336.6%`** | **`+10.32%`** | **`24.2%`** | 526 | `39.2%` | **`1.49`** |
| **C2 Only (50% Fib Shorts, Blind — No Regime Filter)** — Linear | 50 tickers / W | `\$68,907` | `-31.1%` | `-2.45%` | `38.2%` | 122 | `28.7%` | `0.63` |
| **C2 Only (50% Fib Shorts, Blind — No Regime Filter)** — Cake+Cherry | 50 tickers / W | `\$76,148` | `-23.9%` | `-1.80%` | `28.8%` | 122 | `30.3%` | `0.71` |
| **C3 + C4 Only (Bollinger/RSI)** — Linear | 50 tickers / W | `\$135,775` | `+35.8%` | `+2.06%` | `30.3%` | 276 | `34.1%` | `1.14` |
| **C3 + C4 Only (Bollinger/RSI)** — Cake + Cherry | 50 tickers / W | **`\$342,271`** | **`+242.3%`** | **`+8.55%`** | **`18.4%`** | 281 | `43.4%` | **`1.92`** |
| **Barbell JDB Linear Sleeve (`MaxCat=2`, `QQQ < EMA20`, `\$17k` start)** | 50 tickers / W | **`\$87,935`** | **`+417.3%`** | **`+14.6%`** | `44.8%` | 161 | `39.8%` | **`1.58`** |
| **Monthly Timeframe (`--years 15`)** | 50 tickers / M | `\$100,000` | `0.0%` | `0.00%` | `0.0%` | **0** | — | — |

> **Audit Note (2026-12-22):** Removing same-bar C2 look-ahead (`M2`) exposed `31` previously skipped same-bar stop-outs (`91 → 122` C2 trades), confirming that **blind C2 shorting during a 15-year bull market has negative expectancy (`PF 0.63–0.71`)** — whereas adding JDB's **`QQQ < Weekly EMA20` macro short-regime gate + `MaxCat=2`** restores strong linear expectancy (**`PF 1.58`**, `+\$70,935` net on `\$17k`, combined `$20k` Barbell **`+13.18%` CAGR**). Meanwhile, **`C3+C4 Cake+Cherry`** remains elite (`PF 1.92`, `18.4%` MTM DD).

> **Why Monthly (`M`) shows `0` trades with `--years 15`:**
> `15 years × 12 months = 180` monthly bars, which is **below the `200`-bar warm-up required for Monthly `MA200`** (`t >= 205`). This does **not** mean monthly setups do not exist — to backtest Monthly `MA200`, pass `--years 25` or `--years 30` (providing `300+` monthly bars).

---

## 2. How to Interpret Each Key Finding

### 2.1 Expectancy Profile: "Wrong More Often Than Right" (`35%–43%` Win Rate)
Every run confirms JDB's foundational assumption (*"Vaker fout dan goed"*): **you will lose on more than half of your trades**. The system makes money strictly through **right-tail skewness** (positive payoff asymmetry).

Look at the empirical R-multiple distribution across all **484 trades** (`50T Weekly ALL Cake + Cherry`):

| R-Multiple Bucket | Trade Count | Share of Trades | JDB's "4 Allowed Outcomes" Mapping |
| :--- | :---: | :---: | :--- |
| **`< -2.0R`** | `2` | `0.4%` | **Gap-Risk Exceptions** (overnight/weekly gaps past linear stop) |
| **`-2.0R` to `-0.5R`** | `242` | `50.0%` | **Small Loss** (normal stop-loss hits) |
| **`-0.5R` to `+0.5R`** | `77` | `15.9%` | **Break-Even** (trailed stop or Cake/Cherry offset) |
| **`+0.5R` to `+3.0R`** | `111` | `22.9%` | **Small Win** (partial move / K1 hand-off) |
| **`+3.0R` to `+10.0R`** | `47` | `9.7%` | **Big Win** (K2/K3 hand-offs) |
| **`>= +10.0R`** | `5` | `1.0%` | **Super-Tail Win** (up to `+24.49R`, uncapped K3 runner) |

**How to read this:**
* A **low win rate (`35%–43%`) is normal, not a broken system**. Do not optimize for `60%+` win rate — tightening targets destroys the `10.7%` of trades (`>= +3R`) that generate virtually all net profits.
* **Watch `Profit Factor` (`>= 1.5`) and `Avg R` (`>= +0.25R`)**, not win rate.
* **Watch the `< -2.0R` bucket carefully.** Even with strict stop-losses, `2` linear trades gapped violently past their weekly stop: `AMD` short (`2025-10-03 → 2025-10-10`, `-8.10R` linear / `-5.73R` Cake+Cherry) and `HYG` long during the March 2020 COVID crash (`-3.50R`). This empirically validates JDB's rule to **use 100% options (zero linear gap exposure)** whenever event/volatility gap risk is elevated.

---

### 2.2 Component-by-Component Attribution: What Actually Drives Returns?

From the 50-ticker 15-year weekly `ALL` run:

| Component | Linear Trades / WR / PF / PnL | Cake + Cherry Trades / WR / PF / PnL | Interpretation |
| :--- | :--- | :--- | :--- |
| **`C3_BB_BULL_LONG`** | `164` / `42.1%` / `PF 1.84` / `+\$104.3k` | `170` / `52.4%` / `PF 2.46` / `+\$289.6k` | **Workhorse of a secular bull market.** Captures lower-Bollinger pullbacks into final melt-ups (e.g., `$NVDA`, `$LLY`, `$KLAC`). |
| **`C1_MA_BREAK_LONG`** | `11` / `45.5%` / `PF 5.63` / `+\$30.4k` | `12` / `50.0%` / `PF 5.89` / `+\$64.3k` | **Rare but ultra-clean.** Post-bear-market breakouts above a long-held dominant MA (`≥40` bear bars, like `$TLT` or commodity bottoms). |
| **`C2_FIB50_SHORT`** | `152` / `40.8%` / `PF 1.05` / `+\$6.0k` | `152` / `44.7%` / `PF 1.55` / `+\$150.9k` | **Primary bear/bubble-bust engine.** Nearly flat linearly over a 15-year secular bull era, but turns strongly profitable (`Max +20.34R`, `100%` WR on `ARKK` & `SOXX`) with Cake+Cherry convexity during true bubble bursts (`2022`, `2026`, `WKL.AS`). |
| **`C3_C4_TOP_SHORT`** | `96` / `25.0%` / `PF 0.49` / `-\$49.1k` | `102` / `31.4%` / `PF 1.67` / `+\$105.6k` | **Options-dependent top-picking.** Too early/noisy for linear shorts (`PF 0.49`), which is why JDB explicitly warns beginners off Component 4 and uses low-IV options rather than tight linear stops at flat-Bollinger tops. |
| **`C1_MA_BREAK_SHORT`** | `43` / `9.3%` / `PF 0.17` / `-\$38.3k` | `48` / `25.0%` / `PF 0.92` / `-\$6.0k` | **Weakest mechanical signal.** Initial breakdowns below `MA20/MA50` frequently snap back in violent V-recoveries before rolling over. Use C1 breakdowns primarily as the **precondition that arms C2** rather than chasing the breakdown candle itself. |

**Key Strategic Takeaway:**
Notice why **C2 Only (`PF 0.90` Linear / `1.17` Cake+Cherry)** looks modest when run blindly across all 50 tickers over 2011–2026: **2011–2026 was overwhelmingly a secular bull market**, and a blind mechanical rule shorts routine mid-cycle dips in secular winners (`AMD`, `PLTR`, `MU`). In real life, JDB overlays **macro/margin-debt peaks + leader-first bubble identification** to avoid shorting early-cycle bull markets — which concentrates C2 activity in years like `2022` and `2026` where C2 shines.

---

### 2.3 Yearly Regime Behavior (`2015–2026`): When the Strategy Thrives vs. Bleeds

Entry-year attribution on the 50-ticker Weekly `ALL` run:

| Entry Year | Market Regime | Linear Sum R / PnL | Cake + Cherry Sum R / PnL | Takeaway |
| :--- | :--- | :---: | :---: | :--- |
| **`2016`** | Post-correction breakout | `+39.61R` (`+\$41.5k`) | `+23.87R` (`+\$23.8k`) | Clean higher-TF trend launches reward both modes. |
| **`2017`** | Ultra-low-vol grinding bull | `-25.35R` (`-\$29.6k`) | `-15.15R` (`-\$17.4k`) | **Worst regime.** Relentless low-vol grinds chop up contrarian top/retracement shorts (`WR 14.7%–22.9%`). |
| **`2018`** | Q4 vol shock / rate selloff | `-13.33R` (`-\$14.3k`) | `+10.01R` (`+\$12.7k`) | Sharp V-whipsaws stopped linear legs; unstopped options captured the Q4 drop. |
| **`2020`** | COVID crash → V-melt-up | `+26.40R` (`+\$21.6k`) | `+39.19R` (`+\$47.8k`) | Large directional displacement pays off big despite March gap losses. |
| **`2021`** | Late-cycle bubble tops → 2022 bust | `-2.95R` (`-\$4.1k`) | `+97.22R` (`+\$176.2k`) | **Massive Cake+Cherry divergence:** choppy 2021 tops stopped out linear Cakes, while 12M OTM put ladders survived into the 2022 crash (`ARKK`, `NFLX`, `META`, `SHOP`). |
| **`2022`** | Broad bear market | `+15.92R` (`+\$16.9k`) | `+11.52R` (`+\$18.7k`) | Consistent profits across both modes (aligns with JDB calling 2022 his best year). |
| **`2023`** | AI/semis melt-up launch | `+36.90R` (`+\$49.8k`) | `+45.96R` (`+\$170.7k`) | Lower-Bollinger bull continuation longs (`C3_BB_BULL_LONG`) captured massive upside. |
| **`2024–2025`** | Narrow mega-cap melt-up + whipsaws | `-25.35R` (`-\$40.4k`) | `+9.76R` (`+\$59.4k`) | Linear shorts suffered from premature top calls and `AMD` gap; options buffered drawdowns. |
| **`2026`** | Bubble-leader peak & broad breakdown | `+8.86R` (`+\$10.1k`) | `+16.69R` (`+\$102.7k`) | Armed C2 shorts (`SOXX`, `WKL.AS`, `SPY`, `DIA`, `PLTR`, `CRWD`) monetizing as leaders roll over. |

**How to interpret regime drawdowns:**
* Expect **multi-quarter or 1-year flat/bleeding periods during low-volatility grinding bull markets** (e.g., `2017`, `2024–2025` linear). That is the exact cost of waiting for major cyclical crossroads — and explains JDB's **Assumption #10** (you cannot rely on this strategy for monthly living expenses).

---

### 2.4 Why Linear-Only vs. Cake + Cherry Diverge So Sharply (`+53%` vs. `+604%`)

Always treat **`Linear Only` as a conservative lower bound** and **`Cake + Cherry` as an idealized upper bound**:

1. **Real structural edge of Cake + Cherry (genuine):**
   * **Bounded downside (`-1/3 R` max on Cherry):** Eliminates being shaken out by mid-trend noise before the main move arrives (clearly visible in `2018` and `2021`).
   * **Non-linear convexity (`K1 → K2 → K3` hand-offs):** Turns `+6R` linear trends into `+15R..+24R` payoffs while simultaneously **cutting Max Drawdown in half** (`35.9% → 17.2%` across 50 tickers; `18.1% → 8.3%` across the 19 observed tickers).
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

## 5. Recommended Next Validation Checklist Before Live Use

1. **Test Longer Monthly History:** Run `$env:PYTHONPATH="src"; python -m options_lab.strategies.jdb.portfolio --watchlist config/watchlists/jdb_50.json --timeframe M --years 25 --compare` so Monthly `MA200` warms up and you can compare Monthly vs. Weekly signal quality.
2. **Stress-Test Option Friction:** Re-run with harsher option haircuts (e.g., increase `option_spread_pct` from `0.05` to `0.15` and remove `low_iv_discount` by setting it to `1.15` for put skew) to see how much of the Cake + Cherry edge survives real-world OTM put pricing.
3. **Add Sector-Correlation Risk Caps:** Limit simultaneous active risk per category (e.g., max `2` concurrent `Semiconductors_AI` positions) so correlated sector gaps cannot multiply losses.
4. **Add a Macro / Regime Filter for Shorts:** Gate `C1_MA_BREAK_SHORT`, `C2_FIB50_SHORT`, and `C3_C4_TOP_SHORT` on a broad-market leader or margin-debt regime filter (e.g., only take short signals when `SOXX` or `QQQ` is below its weekly `EMA20`/`EMA50`, or after a FINRA Margin Debt YoY peak) and re-compare `2017` and `2024–2025` drawdowns.
5. **Validate Against Real Option Chains:** Before trading Cake + Cherry live, plug actual historical or broker option quotes for `K1`, `K2`, and `K3` into JDB's intrinsic-value mental math check (`>= 1:5` R/R) on your top 5–10 liquid tickers (`SPY`, `QQQ`, `SOXX`, `NVDA`, `TLT`, `GLD`).
