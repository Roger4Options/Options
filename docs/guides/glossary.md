# Trading & Strategy Glossary (All Strategies & App Terms)

A plain-English reference for every trading, options, risk, quantitative, and signal term used across **Options Lab** — covering all 6 strategies (**HAA / BAA-G12**, **JDB (`@JDB_trading`)**, **TimeFlies**, **Connors `RSI(2) + IBS`**, **Defined-Risk Jade Lizard**, and **VIX Panic Curl**) plus the **Global Discovery Engine** and **Unified Today Board**.

---

## Table of Contents

1. [General Market & Trend Terms](#1-general-market--trend-terms)
2. [Risk, Sizing & Performance Metrics](#2-risk-sizing--performance-metrics)
3. [Options, Greeks & Volatility Terms](#3-options-greeks--volatility-terms)
4. [Sleeve 1 — TimeFlies Terms](#4-sleeve-1--timeflies-terms)
5. [Sleeve 2 — JDB (`@JDB_trading`) Terms](#5-sleeve-2--jdb-jdb_trading-terms)
6. [Sleeve 3 — Connors `RSI(2) + IBS` Mean-Reversion Terms](#6-sleeve-3--connors-rsi2--ibs-mean-reversion-terms)
7. [HAA Collateral, Jade Lizard & VIX Panic Curl Terms](#7-haa-collateral-jade-lizard--vix-panic-curl-terms)
8. [Global Discovery & International Exchange Terms](#8-global-discovery--international-exchange-terms)
9. [Live App Signal States & Exit Alert Codes](#9-live-app-signal-states--exit-alert-codes)

---

## 1. General Market & Trend Terms

| Term | Plain-English Meaning | How Options Lab Uses It |
| :--- | :--- | :--- |
| **Secular (Trend / Breakout)** | A **long-term, multi-year structural trend** (3–10+ years) driven by lasting business or industry shifts (e.g., European defense rearmament in `RHM.DE`, AI grid power in `GEV`, or multi-year corporate turnaround in Rolls-Royce `RR.L`). | The **Global Discovery** engine uses a "Secular" lens to spot multi-year leaders breaking out or pulling back calmly — rather than short 2-day bounces. |
| **Cyclical** | Short- to medium-term ups and downs tied to the regular economic/interest-rate cycle (contrast with *Secular*). | Cyclical reversals often produce JDB `C2`/`C3` mean-reversion setups back toward `MA200`. |
| **Mean Reversion** | The statistical tendency of an overextended price or volatility spike to snap back toward its recent average (`SMA5`, `MA200`, or normal IV). | Core edge behind **Connors `RSI(2)+IBS`** (2–4 day dips), **VIX Panic Curl** (IV crush), and **JDB `C2` shorts** (bubble return to `MA200`). |
| **Convexity (Asymmetric Payoff)** | A payoff profile where your **maximum loss is tightly capped (`-1R`)** while your **upside is much larger (`+5R` to `+15R+`)**. | Core goal of **JDB** trades (`>= 1:5` R/R via tight stops, vertical spreads, or OTM option ladders). |
| **Barbell Portfolio** | Combining two opposite return profiles in one account: a steady, conservative income sleeve (**TimeFlies**) paired with an asymmetric big-trend/crash-protection sleeve (**JDB**), plus a short-term cash overlay (**Connors `RSI(2)+IBS`**). | Opt-in small-account (`<= $35,000`) mode via `small_20k_rut` / `small_20k_original`. The default `small_20k` profile now runs **`jdb_only`** (TimeFlies OFF) backed by HAA Collateral + event sleeves. |
| **Regime / Macro Filter** | A top-down market condition check that decides whether a strategy is allowed to trade or must stand down. | Examples: `QQQ < W-EMA20` enables JDB macro shorts; `Close > SMA200` enables Connors `RSI(2)+IBS` longs; `^VIX <= 25%` / `^RVX <= 30%` enables TimeFlies. |
| **Breadth** | The percentage of watchlist stocks currently trading above a key trend average (e.g., `24% > W-EMA20`). | Displayed in the Web Desk header to confirm whether market participation is healthy or defensive. |
| **Parabolic / Extended** | A stock whose price has accelerated far above its long-term moving average (`> 1.7× W-SMA200`), making fresh entries vulnerable to sharp pullbacks. | Flagged as `PARABOLIC_EXTENDED_WATCH` (e.g., `RR.L` at `1.93×`) so you wait for a pullback instead of chasing. |
| **Turnaround / Base Reclaim** | A previously beaten-down stock that stops making new lows, builds a multi-month base, and crosses back above its `W-SMA200` with rising short-term MAs. | Detected as `TURNAROUND_RECLAIM_LONG` — the early inflection zone where multi-year turnarounds like Rolls-Royce start. |

---

## 2. Risk, Sizing & Performance Metrics

| Term | Plain-English Meaning | How Options Lab Uses It |
| :--- | :--- | :--- |
| **`1R` (Risk Unit / R-Multiple)** | The exact dollar amount you agree to lose if a trade hits its stop-loss (e.g., `1%–3%` of your JDB capital: **`$600`** on default `small_20k` `jdb_only`, or `$510` on opt-in `$17k` Barbell profiles). Profits/losses are expressed as multiples of `1R` (`+5R` = 5× your initial risk). | Every position across JDB, Discovery, and `RSI(2)+IBS` is sized strictly so a stop-out costs `<= 1R`. |
| **`R/R` (Reward-to-Risk Ratio)** | `Potential Profit to Target ÷ Potential Loss to Stop`. A `5.0x` R/R means you risk `$1` to potentially make `$5`. | JDB enforces a strict **`>= 5.0x`** gate on both signal generation and live entry. |
| **Live R/R Drift Gate** | Recalculating `R/R` from the *current live market price* instead of Friday's close. | If price moves before you enter and drops Live R/R below `5.0x`, the Web App blocks the entry so you never chase a degraded trade. |
| **Buying Power (`BP` / `BPR`)** | The exact cash or margin your broker locks up while a trade is open (Buying Power Reduction). | Used as the denominator for **`Return % on BP`**, TimeFlies `+10%` TP / `-18%` SL targets, and small-account capital limits. |
| **Max Possible Return (`% on BP` / `% Acct`)** | Maximum projected payoff at target expressed both as `%` of deployed Buying Power and `%` of total account equity (alongside `$` and `R`). | Shown on every Action Queue card and Open Position row so you immediately see capital efficiency. |
| **Notional Value** | Total underlying market exposure controlled by a stock or futures position (`Price × Quantity × Point Value`). | JDB caps single-trade linear notional at `50%` of sleeve equity; `RSI(2)+IBS` caps margin at `30%`. |
| **Net Beta Risk** | Total open long risk minus total open short risk across equity positions. | Shown in the **Open Risk & Beta Snapshot** so you know whether your book is net bullish, bearish, or balanced. |
| **Correlated Equity Cap (`6%`)** | Maximum combined directional risk allowed across same-direction stocks/ETFs with `>= 0.35` rolling 252-day `SPY` correlation (or `>= 0.45` pairwise correlation with another open same-direction position; falls back to sector rules if uncached). | Prevents stacking correlated tech/index bets while tracking low-correlation equities (e.g., `MCD`, `XLE`) separately as **Uncorrelated**. |
| **Sector Cap (`Max 2/Category`)** | Hard limit of at most **2 concurrent positions** in the same industry sector (e.g., Semiconductors, Energy, US Indices). | Blocks new entries with `BLOCKED_SECTOR` once a category is at `2/2`. |
| **Profit Factor (`PF`)** | `Gross Winning Dollars ÷ Gross Losing Dollars`. `PF > 1.0` is profitable; `PF >= 1.5` is strong; `PF >= 2.0` is exceptional. | Reported across all 12–15 year strategy backtests in `docs/`. |
| **CAGR** | Compound Annual Growth Rate — the smoothed annual percentage return over the backtest period. | Used to compare strategies on an apples-to-apples annualized basis. |
| **Max Drawdown (`Max DD`)** | The largest peak-to-trough percentage drop in account equity during a backtest. | Key survival metric; small accounts prioritize low `Max DD` alongside solid `PF`. |
| **Sharpe Ratio** | Risk-adjusted return: excess return divided by return volatility. Higher means smoother equity growth. | Summarized in every strategy backtest table. |
| **Half-Spread & Slippage** | Half the distance between Broker Bid and Ask (`(Ask - Bid) / (2 × Mid)`), plus realistic fill friction. | JDB's `options-check` rejects illiquid options whose half-spread exceeds **`5%`**. |

---

## 3. Options, Greeks & Volatility Terms

| Term | Plain-English Meaning | How Options Lab Uses It |
| :--- | :--- | :--- |
| **`ATM` / `ITM` / `OTM`** | **At-The-Money** (strike ≈ current price), **In-The-Money** (has intrinsic value), **Out-Of-The-Money** (pure time value; cheaper, higher leverage). | TimeFlies centers around ATM/OTM strikes; JDB Cherry ladders buy OTM strikes (`K1`/`K2`/`K3`). |
| **`DTE` (Days to Expiration)** | Calendar days remaining until an option contract expires. | Tracked live on every open option position; drives TimeFlies `2 DTE` exit and the **Quick 50% TP** rule. |
| **Delta (`Δ`)** | How much an option's price moves for a `$1` move in the underlying (also roughly approximates probability of expiring ITM, e.g., `25Δ` ≈ 25% chance). | TimeFlies aims near `0 Δ` (delta-neutral); `VIX Panic Curl` sells `25Δ` put spreads. |
| **Theta (`Θ`)** | Daily time decay — how much value an option loses each day as expiration approaches. | **Positive Theta** (TimeFlies, Jade Lizard, VIX Curl) earns money as time passes; **Negative Theta** (long JDB debit spreads) pays for convexity. |
| **Gamma (`Γ`)** | How fast Delta accelerates as price moves — explodes sharply in the final 2 days before expiration ("gamma risk"). | Why TimeFlies enforces a strict **`2 DTE` exit** on Wednesday instead of holding into Friday expiration. |
| **Vega (`ν`)** | Sensitivity of an option's price to a `1%` change in Implied Volatility (`IV`). | Short-vol trades (`VIX Panic Curl`, `Jade Lizard`) profit when IV drops (positive IV crush). |
| **`IV` (Implied Volatility)** | The market's forward-looking forecast of annualized volatility priced into option premiums (e.g., `^VIX` for S&P 500, `^RVX` for Russell 2000). | Determines option richness and triggers TimeFlies / Jade Lizard / VIX Panic Curl entry gates. |
| **`RV` (Realized Volatility)** | Actual historical price volatility that occurred over recent sessions (typically 20-day annualized). | Compared against `IV` to compute `VRP`. |
| **`VRP` (Volatility Risk Premium)** | **`IV - RV`** (Implied minus Realized Volatility). Positive `VRP` means options are priced richer than actual movement (tailwind for option sellers). Negative `VRP` means actual swings exceed option pricing (danger for sellers). | TimeFlies and Jade Lizard enforce a **Hard `VRP < 0` Stand-Down Guard** (`STAND DOWN — NEG VRP`). |
| **IV Crush** | Rapid drop in Implied Volatility after a panic or macro event passes, causing option premiums to deflate quickly. | Primary profit driver of **VIX Panic Curl** (`B1`). |
| **Put Skew** | Downside puts costing significantly more IV than equidistant upside calls because institutions buy crash protection. | Modeled in our Black-Scholes surface (`timeflies/backtest.py`) and explains why JDB verifies put ladders don't ruin `>= 5x` R/R. |
| **Term Structure** | How IV compares across near-term vs. longer-term expirations (**Contango** = normal, back month higher; **Backwardation** = panic, front month higher). | Modeled in TimeFlies calendar/diagonal pricing. |
| **Cash-Settled European-Style Options** | Index options (`XSP`, `^RUT`, `^GSPC`) that **cannot be assigned early** and settle cleanly to cash at expiry (no shares delivered). | Essential for EU retail traders to avoid early-assignment surprises and US ETF PRIIPs blocks. |
| **`PRIIPs`** | EU regulation preventing EU retail investors from directly buying US-domiciled ETFs (like `SPY`, `QQQ`, `IWM`) without a KID document. | Why Options Lab routes EU accounts into **cash-settled index options**, **EU vertical option spreads**, **CME Micro/E-Mini futures**, or **EU/UK linear shares**. |
| **OCC Holiday-Safe Expiry Snapping** | Automatically rolling option expiration dates backward to the prior open U.S. trading day whenever a Friday falls on a U.S. market holiday (e.g., Good Friday, Christmas, New Year's). | Prevents generating invalid expiration tickets like Dec 25 across TimeFlies, Jade Lizard, and VIX Panic Curl. |
| **Vertical Debit Spread** | Buying one option and selling a further-OTM option of the same type/expiry to cut cost and cap risk (**Bull Call Spread** for longs; **Bear Put Spread** for shorts). | Primary JDB options vehicle for small accounts (`$10k–$35k`) and single stocks. |
| **Vertical Credit Spread** | Selling a closer option and buying a further-OTM protective wing to collect upfront credit with strictly defined max loss (e.g., **Bull Put Credit Spread**). | Used in **VIX Panic Curl (`B1`)** and the downside/upside wings of **Defined-Risk Jade Lizard**. |

---

## 4. Sleeve 1 — TimeFlies Terms

| Term | Plain-English Meaning |
| :--- | :--- |
| **Put Diagonal (`Combo A`)** | Selling a front-week (`~8 DTE`) OTM put and buying a back-week (`~15 DTE`) slightly lower put — generates downside theta while hedging sudden drops. |
| **Call Broken Wing Butterfly / `BWB` (`Combo B`)** | A 3-strike call butterfly (`+1` lower / `-2` middle / `+1` wider upper wing) with unequal wing widths so it creates a wide flat profit zone ("tent") on the upside. |
| **5-Leg Delta-Neutral Payoff Tent** | Combining `Combo A` (2 legs) + `Combo B` (3 legs) into a tent-shaped P&L curve centered near current price, earning positive theta between its lower and upper **2-DTE Breakevens**. |
| **`^VIX` & `^RVX` IV Cap (+ `2-pt` Cooldown Hysteresis)** | Volatility ceiling (`^VIX <= 25%` for `XSP`/`^GSPC`; `^RVX <= 30%` for `^RUT`). Once breached, TimeFlies stays stood down until IV cools at least `2.0` points below the cap (`<= 23%` / `<= 28%`) to prevent whipsaw re-entry. |
| **Cash Sleeve vs. Deployed BP** | Keeping a dedicated cash reserve (e.g., `$3,000`) while deploying only `<= 1/3` to `1/2` (`<= $1,000`–`$1,700`) in live Buying Power so drawdowns stay tiny. |
| **`+10%` TP / `-18%` SL / `2 DTE` Exit** | TimeFlies mechanical exit rules: close at `+10%` gain on BP, cut at `-18%` loss on BP, or exit unconditionally at `2 DTE` (Wednesday) to avoid expiration gamma. |
| **Macro Event Blackout (`FOMC`/`CPI`/`NFP`)** | Automatic warning banner from `config/macro_events.json` flagging high-impact Fed/inflation/jobs dates falling inside the current cycle. |

---

## 5. Sleeve 2 — JDB (`@JDB_trading`) Terms

| Term | Plain-English Meaning |
| :--- | :--- |
| **Tier 1 / Tier 2 / Possible Setups** | **Tier 1:** Completed `W`/`M` candle already confirmed (`C1`/`C3`/`C4`, enter now if Live R/R `>= 5x`). **Tier 2:** Breakdown confirmed, waiting for bounce into `C2` `55%` Golden Pocket Fib trap. **Possible:** Still forming — wait for candle close. |
| **Dominant MA** | The moving average (`EMA20`, `SMA20`, `EMA50`, or `SMA50` — 20-period tested first) that price respected for the longest unbroken streak during a trend. |
| **1 Bad Candle Rule** | JDB's tolerance allowing at most **1 isolated minor close breach (`<= 3%`)** without breaking a Dominant MA trend streak. |
| **Monthly (`M`) Priority over Weekly (`W`)** | When both Monthly and Weekly show a setup on the same `(ticker, direction)`, the authoritative **Monthly (`M`)** setup strictly outranks `W` (and notes `W` as confluence) to prevent jumping early or double-sizing (`2R`). |
| **`C1` — Dominant-MA Breakout** | Confirmed Weekly/Monthly close breaking across a stock's Dominant MA with structural target giving `>= 5x` R/R (`+2.5%` pre-sized stop buffer). |
| **`C2` — `55%` Golden Pocket Fib Trap** | After an extended bull trend breaks its Dominant MA, you wait for a dead-cat bounce deeper into the `50%–61.8%` Fibonacci Golden Pocket (**`55%` default entry**, `L + 0.55 × (H - L)`), shorting with target `MA200`. |
| **`78%` Hysteresis Fib Hard Stop** | Pre-sized invalidation level (`L + 0.78 × (H - L)`, widened from classic `69.44%`) placed above the `61.8%–70%` stop-hunt zone while keeping `1R` exact. Paired with `±1.5%` `QQQ < W-EMA20` regime hysteresis and `1.0%` live watcher entry deadband (`ENTRY_HYSTERESIS_EXIT_PCT`). |
| **`C3` — Bollinger Band (`BB(20,2)`) Pullback / Top** | Trend pullback touching the lower `BB(20,2)` band (long) or blow-off rejection at the upper band (short). |
| **`C4` — RSI(14) Divergence** | Price makes a new high while `RSI(14)` makes a lower high (bearish divergence) — or new price low with higher `RSI(14)` (bullish divergence) — signaling trend exhaustion. |
| **Cake + Cherry (`jdb_original`)** | Original `@JDB_trading` split: **`2/3` of `1R`** in linear shares ("Cake", hard stop, closed at `K1`) + **`1/3` of `1R`** in a 3-strike OTM option ladder (`K1`/`K2`/`K3`, `~365 DTE`, "Cherry") for explosive tail convexity. |
| **`K1` / `K2` / `K3` & Handoff at `K1`** | Three staggered profit/strike milestones along the move to Target. At **`K1`**, you take profit on the linear Cake (`HANDOFF_K1`) and let the Cherry options ride risk-free toward `K2`/`K3`. |
| **5x Ladder Fail Gate** | If expensive option skew drags a Cake+Cherry setup below `5.0x` staged R/R while pure linear shares still offer `>= 5.0x`, the engine outputs `LADDER FAIL -> USE 100% LINEAR`. |
| **CME Micro, Mini & Full Futures** | Standardized exchange-traded futures across 5 ETF-mapped Micros (`MES`, `MNQ`, `M2K`, `MYM`, `MGC` → Full E-Minis `ES`, `NQ`, `RTY`, `YM`, `GC`) plus **17 direct continuous CME futures (`config/watchlists/cme_futures.json`)** spanning Equity Indices, Metals, Energy, FX, Rates, Agriculture, and Crypto. |

---

## 6. Sleeve 3 — Connors `RSI(2) + IBS` Mean-Reversion Terms

| Term | Plain-English Meaning |
| :--- | :--- |
| **`RSI(2)` (2-Period Relative Strength Index)** | Ultra-fast 2-day momentum oscillator (`0–100`). Readings **`< 10`** indicate severe 2-day panic selling inside an uptrend; **`> 70`** signals bounce completion. |
| **`IBS` (Internal Bar Strength)** | **`(Close - Low) / (High - Low)`** (`0.0` to `1.0`). An `IBS < 0.25` means the candle closed in the bottom 25% of its daily range — confirming capitulation at the close. |
| **`SMA(200)` Bear Stand-Down** | Hard regime filter: only buy dips when `Close > SMA(200)`. Below `SMA(200)`, the scanner outputs `STAND_DOWN_BEAR` to avoid catching falling knives. |
| **`SMA(5)` / Prev-High Exit** | Mechanical profit exit as soon as daily `Close > Previous Day's High`, `Close > SMA(5)`, or `RSI(2) > 70` (average hold `2.7–3.2` days). |
| **`ATR(14)` & `-3.0×ATR` Hard Stop** | **Average True Range** over 14 days (typical daily price swing). Placing the protective stop `3.0 × ATR(14)` below entry absorbs normal noise while preventing catastrophic tail losses. |
| **`ENTER_LONG_USE_SPREAD`** | Small-account safety flag emitted when 1 CME Micro's `-3.0×ATR` stop exceeds `1.5 × 1R`, recommending a capped-risk 21-DTE ATM Bull Call Spread instead. |

---

## 7. HAA Collateral, Jade Lizard & VIX Panic Curl Terms

| Term | Plain-English Meaning |
| :--- | :--- |
| **HAA (`Hybrid Asset Allocation`) & `BAA-G12`** | Dr. Wouter Keller's monthly Tactical Asset Allocation models rebalanced once per month EOD into TCO-optimized EU UCITS ETFs (`SPXS/SPYL`, `EXUS`, `IS3N/EIMI`, `SGLD/EGLN`, `SXRM/CBU7`, `IB01/XEON`), providing low-drawdown base collateral (`~70%` IBKR loan value) and external `PLN` IKE allocation. |
| **`TIP` Canary (`13612U` / `13612W`)** | Inflation-linked Treasury bond (`TIP`) momentum gate (`MS_U = (r_1 + r_3 + r_6 + r_12) / 4`). When `TIP > 0%`, HAA stays **Offensive** in the Top-4 ETFs (`balanced`); when `TIP <= 0%`, HAA rotates `100%` into **Safe Harbor** (`max(IEF, BIL)` → `SXRM/CBU7` or `IB01/XEON`). |
| **EU UCITS TCO (Tracking Difference + TER + Liquidity)** | Total Cost of Ownership for EU UCITS ETFs: combines headline expense ratio (`TER`), real index **Tracking Difference** (including 0% US dividend withholding tax on synthetic S&P 500 swaps like `SPXS`), and AUM/bid-ask liquidity. |
| **Defined-Risk Jade Lizard (`option_4leg`)** | 4-leg cash-settled index credit structure (`-25Δ / +10Δ` Put Credit Spread + narrow `-25Δ` Call Credit Spread on `XSP`/`^GSPC`), with presets `fast_21dte` (`21→7 DTE`), `mid_28dte` (`28→10 DTE`), `standard` (`42→21 DTE`), and `high_iv`. |
| **Zero-Upside-Risk Rule** | Signature Jade Lizard invariant: **`Total Net Credit >= Call Spread Width`**. Even if the index rallies sharply past the short call wing, the trade still closes at a small net profit (`$0` upside risk). |
| **VIX Panic Spike & Curl** | Waiting for `^VIX` to first spike above panic levels (`>= 25.0` or `>= 28.0`) within the past 5 sessions and then **curl down** (`>= 5%` for `B1`, `>= 6%` for `B2`) off its 5-day peak — confirming panic exhaustion before entering. |
| **`B1` (`XSP` Put Spread) & `B2` (`1x MES`)** | The two VIX Panic Curl vehicles: `B1` sells a 30-DTE `25Δ` 10-pt `XSP` Bull Put Credit Spread (`50%` TP / `2×` SL / `10 DTE` exit); `B2` buys `1x MES` for a relief bounce (exits at `-20%` VIX drop or `15` trading days). |
| **TimeFlies Handover** | Because TimeFlies turns OFF when `^VIX > 25%`, VIX Panic Curl steps in during those exact high-IV windows (`67.5%` of its active days happen while TimeFlies is standing down). |
| **Today's Playbook** | Calendar- and regime-aware strip at the top of the **Today** tab that highlights what matters right now (Month-End HAA rebalance, Thursday TimeFlies window, Friday JDB review, Daily `RSI(2)+IBS`, or `VIX >= 25` handover). |

---

## 8. Global Discovery & International Exchange Terms

| Term | Plain-English Meaning |
| :--- | :--- |
| **`SECULAR_BREAKOUT_LONG`** | Global leader in a confirmed multi-year uptrend (`Close > W-EMA20 > W-EMA50 > W-SMA200`) breaking out within `3.5%` of its 52-week high. |
| **`SECULAR_PULLBACK_LONG`** | Confirmed multi-year leader pulling back calmly toward its Weekly `EMA20`/`EMA50` support zone (higher R/R entry into an established winner). |
| **`TURNAROUND_RECLAIM_LONG`** | Stock emerging from a long downtrend/base and reclaiming its `W-SMA200` with improving weekly structure. |
| **`PARABOLIC_EXTENDED_WATCH`** | Strong secular winner currently stretched `>= 1.75×` above its `W-SMA200` (e.g., `RR.L` at `1.93×`) — displayed as **Watch / Wait for Pullback** instead of an immediate BUY ticket. |
| **`MONITOR ONLY`** | Downtrending or choppy stock with no valid setup across Secular, JDB, or `RSI(2)+IBS` lenses — intentionally emits no BUY ticket. |
| **`GBp` vs. `GBP` (LSE Pence Conversion)** | London Stock Exchange quotes (`.L` tickers like `RR.L`, `SHEL.L`, `AZN.L`) are quoted by Yahoo Finance in **British Pence (`GBp`)**. Options Lab divides by `100` to display exact **Pounds (`GBP`)** and calculate accurate share counts (e.g., `1425.8 GBp` → `14.26 GBP`). |
| **Exchange Suffixes** | Yahoo Finance suffixes identifying international exchanges: `.L` (London LSE), `.DE` (XETRA Frankfurt), `.PA` (Euronext Paris), `.AS` (Amsterdam), `.MI` (Milan), `.MC` (Madrid), `.SW` (SIX Swiss), `.CO` (Copenhagen), `.ST` (Stockholm), `.OL` (Oslo). |
| **Linear Shares (Non-US)** | Direct stock shares sized to `1R` in local currency (`GBP`/`EUR`/`CHF`), automatically proposed on non-US exchanges where liquid US-style vertical option spreads are unavailable. |

---

## 9. Live App Signal States & Exit Alert Codes

### Entry State Machine
| Code | Meaning |
| :--- | :--- |
| **`ARMED`** | Setup is valid and actively watched every 5 minutes, but price has not yet reached the entry zone. |
| **`APPROACHING`** | Live price is within **`1.5%`** of the trigger/entry level — prepare your broker order ticket. |
| **`ENTRY_SIGNAL`** | Trigger hit, live `R/R >= 5.0x` (for JDB), and portfolio/sector/risk capacity is open — ready to execute. |
| **`FILLED`** | You clicked **Mark Filled**; the trade now lives in `data/positions.json` and is monitored for exit alerts. |
| **`INVALIDATED`** | Setup broke its stop-loss or IV ceiling before entry and was automatically retired. |
| **`BLOCKED_HELD` / `BLOCKED_SECTOR` / `BLOCKED_RISK` / `BLOCKED_OPEN`** | Signal triggered, but automatically blocked because you already hold that ticker, its sector is at `2/2`, your `10%` open risk budget is full, or a TimeFlies cycle is already open. |
| **`STAND DOWN — NEG VRP`** / **`STAND_DOWN_BEAR`** | Hard regime guard active (negative Volatility Risk Premium for TimeFlies/Jade Lizard, or price `< SMA200` for Connors `RSI(2)+IBS`). |

### Open-Position Exit Alerts
| Alert Code | Strategy | Trigger & Recommended Action |
| :--- | :--- | :--- |
| **`EXIT_SL`** | All | Instrument-aware stop alert: for **EU Debit Option Spreads (`option_spread`)**, max loss is capped at debit paid so the alert advises confirming on **weekly close** before selling an intra-week wick; for **CME Futures / Linear Shares**, **close immediately** to enforce `-1R`. |
| **`QUICK_TP_50`** | Options / All | Unrealized profit reached **`>= +50%` of Buying Power** while **`> 50%` of time to expiration** remains → **consider closing early** to lock fast gains. |
| **`HANDOFF_K1`** | JDB | Price reached milestone **`K1`** → take profit on linear Cake shares and let Cherry options run. |
| **`TARGET_HIT`** | JDB | Primary structural target (`MA200` / band target) reached → **take profit**. |
| **`EXIT_2DTE`** | TimeFlies | Holiday-adjusted **`2 DTE`** exit date reached (typically Wednesday) → **close all 5 legs** to avoid gamma risk. |
| **`EXIT_TIME`** | Connors `RSI(2)+IBS` | Maximum **`7` trading-day** hold reached (or daily `Close > Prev High` / `SMA5` / `RSI(2) > 70`) → **exit at close**. |

### Broker Sync, Calibration & Risk Analytics Terms
| Term | Plain-English Meaning |
| :--- | :--- |
| **IBKR Flex (Read-Only Sync)** | Official read-only IBKR Flex Web Service XML import reconciling open/closed option combos, multi-currency cash (`USD`/`EUR`/`PLN`), deposits, and daily NAV into Options Lab without order-placement permissions. |
| **Paper TWS / IB Gateway (`ib_async`)** | Local loopback (`127.0.0.1:4002` / `7497`) read-only connection pulling live/delayed option chains, Bid/Ask spreads, Greeks, OI, and live spread MTM (no `transmit=True` anywhere in the codebase). |
| **Real IBKR NLV Equity Curve** | Portfolio equity chart plotting actual daily IBKR Net Liquidation Value alongside a cumulative **Deposits** baseline, separating **Deposits** from **Value Change** (with **YTD** filter). |
| **Polish PIT-38 / 19% Belka Tax Summary** | Calendar-year realized taxable P&L rollup (excluding tax-exempt IKE holdings) paired with the Tax CSV export. |
| **4-Scenario SPY/VIX Stress Preview** | Instant Black-Scholes repricing of all open positions under four market shocks (`SPY -10%/VIX +12`, `-5%/+5`, `+5%/-3`, `+10%/-5`), capping defined-risk spreads at their exact debit/max loss. |
| **Model-vs-Live Calibration (`90%` Wilson CI)** | Live feedback loop comparing your realized win rate and profit factor (with 90% Wilson confidence intervals, split by In-Policy vs. Overrides) and real IBKR Bid/Ask fills against historical backtest assumptions. |
| **Hysteresis (Entry / Stop / Regime)** | Asymmetric threshold design that prevents stop-hunt wicks and badge flapping: JDB `55%` entry / `78%` stop / `2.5%` stop buffer, `±1.5%` `QQQ < W-EMA20` regime deadband, `1.0%` watcher `ENTRY_SIGNAL` hold deadband, and TimeFlies `2-pt` IV cooldown. |
