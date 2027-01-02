# JDB (`@JDB_trading`) — Trading Strategy & Core Assumptions

*Compiled directly from https://x.com/JDB_trading (profile bio, pinned article, Articles tab, 50+ feed posts, and foundational strategy threads).*

---

## 1. Executive Summary: What the Strategy Is

JDB (`@JDB_trading`) is an independent, contrarian swing/position trader (Netherlands; former ABN AMRO Private Banking; full-time trader for ~6 years as of Nov 2026) trading **stocks, index/equity futures, and options** exclusively on **higher timeframes (daily, weekly, monthly, quarterly)**.

He condenses his entire approach into one sentence (*Jan 2, 2026*):
> **"TA for the crossroads, psychology for estimating probabilities, and money management for eliminating big losses."**
> *(Original: "TA voor de kruispunten, psychologie voor de kansinschatting en money management voor het elimineren van grote verliezen.")*

And reiterates the core objective (*Nov 19, 2026*):
> *"It's not about being right! It's about making money consistently by taking as little risk as possible: (1) use a strategy that spots market crossroads (favorable risk/reward), (2) pair it with a money management system focused extremely hard on limiting losses and getting position sizing right, (3) patience and discipline."*

### Operational Profile
| Dimension | Details |
| :--- | :--- |
| **Instruments** | Stocks (long & short — recommended first for beginners), Futures (`$ES`, `$NQ`/`$MNQ`, `$DAX`), Options (laddered OTM calls/puts, put spreads, asymmetric straddles, small-stake "scratch cards"). |
| **Markets & Focus** | Growth stocks, equity indices, bonds (`$TLT`), commodities (`$GLD`), FX (`$DXY`), and bubble/leader sectors (e.g., semis `$SOXX`, `$NVDA`, `$ASML`, `$BESI`, `$PLTR`). Explicitly avoids sideways/dividend stocks where no dominant moving average forms. |
| **Timeframes** | Higher timeframes only (**daily, weekly, monthly, quarterly** — mostly weekly/monthly). Explicitly rejects day trading due to intraday noise and false moves (e.g., around earnings). |
| **Workflow & Tools** | Fixed watchlist of **~50 tickers** (adjusted occasionally + FinTwit ideas); no automated scanners; discretionary visual pre-selection (*"my naked eye makes that crucial pre-selection"*); charting on **ProRealtime**. |
| **Allowed Indicators** | Strictly 4 tools: **SMA/EMA 20, 50, 200** (never customized), **Fibonacci Retracement (50%–61.8%)**, **Bollinger Bands**, and **RSI** (divergences only). |
| **Explicitly Excluded** | **Volume** (*"I never look at volume for a JDB signal/crossroads"*, Dec 14, 2025) and **DCA** (*"That's an investment strategy, and I'm a trader"*, Dec 8, 2026). |

---

## 2. The Four Technical Components ("Crossroads")

### Component 1: Dominant Moving Average (MA) on Dominant Timeframe *(Beginner-friendly)*
* **Core Setup:** Visually identify BOTH the **dominant MA** (strictly choosing among SMA or EMA `20`, `50`, or `200`) AND the **dominant timeframe** (weekly, monthly, quarterly) where price has respected that MA over a long period with multiple clean touches.
* **Golden JDB MA Rule:** *"The longer a price stays above (bull market) or below (bear market) the shortest MA (`MA20` — closing candle counts), the stronger the trend and the stronger the counter-move once that MA is finally broken."*
  * **Duration threshold:** Preferably **≥ 70 candles** above the dominant MA in a bull market, and **≥ 40 candles** below in a bear market. Fewer candles = lower reliability.
  * **"1 Bad Candle" Tolerance:** One minor false spike/close through the dominant MA is ignored as noise if it is a close call (not a massive outlier).
* **Two Entry Triggers:**
  1. **Breakout (Candle Close):** Enter right before the candle close or after-hours once the candle closes across the dominant MA. **Target = the next MA** (break `MA20` → target `MA50`, then `MA200`). Best when `MA20` is dominant because the gap to `MA200` is wide.
  2. **Pullback / Retest (Intraday):** Enter intraday just above the dominant MA (long in bull trend) or just below (short in bear trend) to join a missed trend or add to winners.
* **Stop-Loss & Trailing:** Start with a wider logical invalidation stop (not a fixed %, since volatility varies), often beyond the breakout candle. Once profitable, **manually trail the stop-loss** behind the dominant MA as it moves (anticipating shifts such as `MA50` → `MA20`, or splitting stops across two MAs).

---

### Component 2: The 50%–61.8% Retracement Short *(JDB's Favorite / Highest Profit Generator — Beginner-friendly)*
* **Role:** Strictly a **short strategy** targeting major bear-market collapses. JDB describes it as *"by far my favorite component"* and the one that has generated the most profit over the years.
* **Win Rate vs. Payoff:** Low hit rate (*"success rate is against you"*), offset by very large asymmetric R/R.
* **Mandatory Precondition (WHEN to apply):** **Never short ordinary bull-market dips.** Apply ONLY after:
  1. A confirmed **breakout below the dominant MA**, **AND/OR**
  2. A **Blow-Off Top ("Pointed-Roof / House Pattern"):** A parabolic surge that breaks down at least as fast as it rose (forming a sharp roof). This is the sole exception to waiting for an MA break, because waiting after a bubble burst is often too late.
* **Exact Trade Mechanics:**
  * **Fib Anchor:** `100%` at the recent top, `0%` at the recent bottom (adjust `0%` lower if price makes new lows).
  * **Entry:** Short at the **50% retracement** *(note: Options Lab's production defaults in `StrategyConfig` apply empirically validated pre-sized hysteresis — **`55%` entry**, **`78%` stop**, and **`2.5%` structural stop buffer** — plus a 17-contract direct CME futures watchlist `config/watchlists/cme_futures.json`; classic `50%` / `69.44%` / `0.5%` parameters remain overridable)*.
  * **Stop-Loss:** Strictly above `61.8%` — specifically **1/5 of the distance from `61.8%` to `100%` (simplified to ~70%)**, because bear-market rallies frequently overshoot/wick above `61.8%` before closing back below (e.g., Nasdaq 2000).
  * **Price Target:** **Always the `MA200`** on the dominant timeframe (weekly/monthly).
  * **Options Edge:** Implied volatility (IV) drops during the `50%–61.8%` counter-trend rally (unlike during a panic MA breakdown), making OTM puts inexpensive.

---

### Component 3: Bollinger Bands *(Advanced)*
Requires experience reading band slope/direction across four setups:
1. **Bull-Market Continuation Long:** First pullback to the **lower Bollinger Band** in a strong bull market — especially after a **4–7 month sideways consolidation** (historically preceded final melt-ups in Dow 1928, Nikkei 1988, Nasdaq 1999; also JDB's Nov 1, 2023 `$NVDA` Strong Buy).
2. **Bear-Market Continuation Short:** Pullback to the **upper Bollinger Band** in an established bear market.
3. **Speculative Bottom Long:** Touch of a **flattening lower Bollinger Band** after a bottoming process (higher margin of error).
4. **Speculative Top Short:** Rejection/wick against a **flattening upper Bollinger Band** after a topping process (especially paired with Component 4 negative RSI divergence).
* **Stop-Loss:** Tight and well-defined — just **below the lower band** (longs) or just **above the upper band** (shorts).

---

### Component 4: RSI Divergences *(Most Speculative — Not Recommended for Beginners)*
* **Never Trade Naive Overbought/Oversold:** *"An overbought RSI is not a sell signal in a bull market, and an oversold RSI is not a buy signal in a bear market. Often, `60` is the upper limit in a bear market and `40` is the lower limit in a bull market."*
* **Signal Quality:** Divergences carry the highest probability only when RSI is **deeply extreme** (e.g., major bottoms with positive divergence well below `30`). Because divergences can persist or vanish, JDB warns beginners away from trading them standalone.
* **Confluence ("Double Intersections"):** Stacking components sharply raises edge — e.g.:
  * *May 2008* combined Component 2 (`50%–61.8%` retracement) + Component 3 (upper Bollinger Band in bear trend) + Component 1 (`MA50`).
  * *Components 3 + 4* (wick at flat upper Bollinger + negative RSI divergence) allow early short/option positioning while IV is cheap, scaling up if Component 1 (dominant MA) breaks.

---

## 3. Money Management & "Cake vs. Cherry" Options System

### Hard Risk Rules
* **Four Allowed Trade Outcomes:** *"Big Win, Small Win, Small Loss, and Break-even. There are no other options! So NO Big Loss!!"*
* **Position Sizing Formula:**
  ```text
  Position Size = Max Dollar Risk Allowed / |Entry Price - Stop-Loss Price|
  ```
  *(Example from JDB: $20 stop distance and $100 max loss = 5 units.)*
* **Minimum Risk/Reward:** Total trade R/R must be **at least 1:5** (*"otherwise I don't find the trade interesting"*, Nov 16, 2023).
* **Stop-Loss Placement:** Always set in advance on stocks/futures; **never** use stop-losses on options (the paid option premium *is* the stop-loss).

### The "Cake vs. Cherry" Options Architecture
Used when JDB has an extreme directional thesis (with historical price/time analogs), during high volatility/gap risk (where futures stops are vulnerable), or when **IV is depressed** (Component 2 retracements or Component 3+4 flat-Bollinger tops):

* **Risk Budget Split:**
  * **2/3 of total trade risk → Stocks / Futures ("The Cake"):** Captures the initial leg; risk = `|entry - stop_loss|`.
  * **1/3 of total trade risk → Laddered OTM Options ("The Cherry on Top"):** Captures the extreme extension leg; risk = 100% of premium paid.
* **Laddered Strike Hand-Off (Staged Exits):**
  * *JDB's Example:* Stock at `100` targeting `200` in 6 months → Buy 100 shares (SL `90`) + buy 6-month calls at strikes `150` ($5), `175` ($2.50), and `200` ($1).
  * When price reaches the **1st strike (`150`)** → close the shares/futures; the `150` call takes over.
  * When price reaches the **2nd strike (`175`)** → sell the `150` call; the `175` call takes over.
  * When price reaches the **3rd strike (`200`)** → sell the `175` call; the deepest OTM strike (`200`) stays on as a dirt-cheap uncapped runner (serving two functions: exit trigger for the prior strike + extreme tail payoff).
* **Simple Valuation:** R/R is calculated using **intrinsic value only** (*"No complicated options models, just mental math"*).
* **Other Option Tactics Observed:**
  * **Asymmetric Crossroads Straddles:** Short-dated puts + long-dated OTM calls at major binary inflection points (e.g., Apr 2025 `$SOXX` Jul puts + Jan26/Jan27 calls, where the Jan27 call reached **75x**).
  * **Put Spreads & "Scratch Cards":** Tiny-stake 0–2 DTE `$ES` puts/spreads targeting ~50x during sudden panic drops.

---

## 4. Core Underlying Assumptions of the Strategy

Every rule in JDB's system rests on 10 explicit assumptions expressed across his posts and pinned article:

1. **Endogenous Market Forces Drive Turns (News Is Post-Hoc Noise):**
   *"We invent triggers in hindsight. I believe more in endogenous market forces"* (Feb 13, 2026). Positioning, leverage, and crowd behavior cause major inflections; news headlines merely rationalize them afterward.
2. **Markets Are Probabilistic Crossroads — You Will Be Wrong More Often Than Right:**
   *"Vaker fout dan goed"* (wrong more often than right). Profitability does not require high accuracy; it requires asymmetric payoffs (`≥ 1:5` up to `50x+`) paired with strict loss capping so losing trades remain small.
3. **Human Psychology Is Invariant → Bubble & Bear Cycles Repeat Fractally:**
   Across eras and assets (Dow 1928–29, Nikkei 1988–90, Nasdaq 1999–2000, S&P 2007–08, `$WKL`, `$NVDA`), speculative cycles follow a repeatable template:
   * `4–7 month` sideways consolidation near lower weekly Bollinger/`EMA20` → `6–12 month` **euphoric final melt-up** (doubling in 9–18 months, cash depleted, experts sidelined/short too early) → **pointed-roof blow-off top** → **`50%–61.8%` retracement ("return to normal" bull trap)** → multi-year bear decline back to **`MA200`** (often `-80%` to `-90%` for bubble leaders).
4. **Bull-Market Leaders Peak First and Lead the Bear Market:**
   Tech topped ~6 months before the broad market in 2000; banks led in 2007. JDB assumes **semiconductors (`$SOXX`)** lead the current cycle (bottoming first in 2008, peaking first in June 2026 while broad indices peaked in Oct 2026): *"What you want to be positioned for is the next bear market of the leaders from the recent bull market!"*
5. **Leverage / Margin Debt Peaks Lead Equity Market Tops:**
   Peaks in Margin Debt (YoY % of GDP, Margin Debt/M2) reliably precede major equity tops by several months (2000, 2007, early 2022 — JDB notes 2022 was his best year ever after combining a short setup with a margin-debt peak).
6. **Passive ETFs & DCA Create Structural Bubble & "Dead Money" Risk:**
   Market-cap-weighted World ETFs force maximum capital into the most overvalued sectors ("ETF bubble"). Equities can experience **10–20 year "dead money" regimes**, and DCA assumes major gains arrive after the pot is full — exposing investors to severe drawdown right at peak accumulation.
7. **Central Banks Cannot/Will Not Always Bail Out Supercycle Busts:**
   Rejects simplistic *"money printer + inflation = stocks only go up"* retail dogma; notes policymakers (e.g., Kevin Warsh) prioritize other mandates over propping up equities, and warns that heavy state intervention ("soft nationalization of AI") merits lower valuation multiples.
8. **Implied Volatility Regimes Dictate Instrument Selection:**
   Buying options makes mathematical sense when IV is compressed (at retracements or flat-Bollinger tops) or when gap speed invalidates linear stop-losses; stocks/futures are better when stops are clean and IV is already elevated.
9. **Simplicity Beats Overfitting and Low-Timeframe Noise:**
   Customizing MA lengths creates confirmation bias and breaks the "next MA = target" logic. Intraday charts generate too many false breaks, and volume adds no edge at structural crossroads.
10. **Zero Daily P&L Pressure Is Essential for Discipline:**
    From his pinned biography: active trading sits razor-close to gambling. Needing daily income forces bad trades; sustainable edge requires the financial and emotional freedom to wait weeks or months for clean higher-timeframe crossroads.

---

## 5. Concrete Feed Examples Illustrating the System

| Ticker | Date Observed | Component(s) | Setup & Outcome / Plan |
| :--- | :--- | :--- | :--- |
| **`$NVDA`** | Nov 1, 2023 (reviewed Dec 2026) & Sep 2025 | Comp 3 → Comp 2 | Lower Bollinger "Strong Buy" (SL `389`) yielded a leveraged Big Win; later cited as a textbook blow-off top + `50%–61.8%` retracement short. |
| **`$SOXX`** | Apr 2025 → Nov/Dec 2026 | Crossroads Straddle → Comp 2 | Entered asymmetric straddle (Jul24 `150P` + Jan26 `250C` + Jan27 `300C`; Jan27 call ran **75x** in melt-up). By Nov–Dec 2026, tracked June blow-off top + `50%–61.8%` short (SL ~`70%` barely held) targeting `-80%` / `MA200`. |
| **`$WKL`** | Oct 2025 → Feb 2026 | Comp 2 | Textbook 3-step bubble burst (blow-off top → `50%–61.8%` retracement → decline from `120+` to `65` / `MA200`). |
| **`$COST`, `$MSFT`, `$PLTR`** | Nov–Dec 2026 | Comp 3 + Comp 4 | Negative RSI divergence + wick against flattened upper Bollinger Band; SL just above upper band; options-friendly due to low IV; scale up if dominant MA breaks. |
| **`$TLT`** | Dec 8, 2026 | Comp 1 | `60` monthly candles below monthly `EMA20` (with 1 tolerated false spike in Feb 2026) → *"next breakout above monthly EMA20 is a BUY!"* |
| **`$MCD`** | Dec 9, 2026 | Comp 2 | Endorsed monthly/quarterly `50%` retracement short setup with SL at `70%`. |
| **`$GLD`** | Feb & Nov 2026 | Comp 1 + Comp 2 | `>70` candles above shortest MA targeting `MA200` on break, plus pointed-roof blow-off top pattern on precious metals. |
| **`$ES` / `$QQQ` / `$DAX`** | Nov–Dec 2026 | Comp 1 + Comp 4 + Options | Watching monthly `MA20` break on `$ES`/`$SPX` as a major short signal, extreme monthly divergence on `$DAX`, holding `$QQQ` put spreads, `$ES` puts, and small-stake short-DTE `$ES` "scratch cards". |
