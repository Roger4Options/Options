# Options Lab — Daily, Weekly & Monthly Operating Cadence (EU / CET)

*Practical Return-Stacking playbook for a **`$20,000` starting account + `$1,000/month` contributions** on Interactive Brokers EU (`CET` / Central European Time). Total effort: **~5 min/day + ~15 min/week + ~10 min/month** — zero 0DTE, zero intraday screen-watching.*

---

## 0. Capital Allocation Layout (Return Stacking)

| Layer | Target Share | Example (`$20k + $1k`) | Purpose & Risk Cap |
| :--- | :---: | :---: | :--- |
| **Base Collateral (`HAA-Balanced`)** | **`70%`** | `$14,700` | Productive EU UCITS ETFs (`CSPX`, `IWDA`, `EIMI`, `SGLD`, `IDTM`, `IB01` / `XEON`), rebalanced **1×/month**. Ultra-low `8%–9%` DD protects IBKR margin. |
| **Free Cash Buffer (Active Overlay)** | **`30%`** | `$6,300` | Backs your active Options Lab sleeves (plus `~$10k` conservative IBKR margin value on HAA UCITS collateral). |
| **Combined Short-Vol Cap** *(TimeFlies + Jade Lizard + VIX Curl)* | **`<= 25%` BPR** | `<= $5,250` | **Hard rule:** Never stack `TimeFlies`, `Jade Lizard`, and `VIX Curl` past `25%` combined BPR (`1x` TimeFlies `$1k` + `1x` Jade Lizard `$2.4k–$2.8k` fits comfortably). |
| **Directional Risk Cap (`JDB`)** | **`2%–3%` per `1R`** | `$400–$510` / trade | Max `2` positions per sector; max `6%` correlated net directional exposure. |

---

## 1. Every Day (Mon–Fri — ~5 Minutes at 21:30–21:55 CET)

1. **Check the Web Desk (`Today` + `Portfolio` tabs):**
   ```bash
   python run.py app --profile small_20k
   # Or headless 10-second CLI tick:
   python run.py watch --profile small_20k --once
   ```
2. **Handle Open Position Exit Alerts FIRST (exits always beat new entries):**
   * `EXIT_SL` → Close immediately (never widen a stop).
   * `QUICK_TP_50` / `TARGET_HIT` / `HANDOFF_K1` → Take profit or trail stop as prompted.
   * `EXIT_2DTE` (Wednesdays for TimeFlies) → Close cleanly before late gamma.
3. **Check Daily EOD Signals (21:40–21:55 CET, 10–20 min before U.S. close):**
   * **Connors `RSI(2)+IBS` (`Today` tab or `python run.py mr --account 20000`):** Only acts on sharp bull-market dips (`Close > SMA200`, `RSI(2) < 10`, `IBS < 0.25`; avg hold ~3 days). Most days: nothing to do.
   * **Only when `VIX >= 25` (rare panic regimes):** Run `python run.py vix-curl --account 20000` to check for a post-panic volatility curl (`-5%` off 5d peak) while TimeFlies is standing down.
4. **Log every fill or close** in the Web Desk `Portfolio` tab (or `python run.py positions add / close`) so live BPR and exposure stay accurate.

---

## 2. Every Week (~15 Minutes Total)

### Wednesday (21:00–21:45 CET) — TimeFlies Exit
* Close any open **TimeFlies (`XSP`)** position from last Thursday at **`2 DTE`** regardless of PnL (unless already closed earlier at `+10%` BP profit or `QUICK_TP_50`).

### Thursday (16:00–21:30 CET) — TimeFlies Weekly Entry
* Check the Web Desk **`Today`** tab (or run `python run.py digest --profile small_20k --sync --type thursday_timeflies`):
  * **If `ENTER` (`VRP >= 0`, `VIX <= 28`, no FOMC/CPI blackout):** Enter `1x XSP` 5-leg TimeFlies (`~$1k` BPR) as a single IBKR combo limit order, place a GTC take-profit at `+10%` BP, and log the trade.
  * **If `STAND_DOWN` (`NEG_VRP` or `HIGH_IV`):** Stay in cash.

### Friday (21:00–21:50 CET or Weekend) — JDB + Jade Lizard + Discovery
1. **Refresh Weekly JDB Setups:**
   ```bash
   python run.py plan --profile small_20k --refresh-cache
   ```
   Review newly armed **Tier 1 / Monthly (`M > W`) JDB** breakouts & bubble reversals (`>= 5R`) and prepare Monday limit/alert levels.
2. **Check Opportunistic Defined-Risk Jade Lizard (~6–12 entries/year):**
   ```bash
   python run.py jade-lizard --preset all --symbol XSP --account 20000 --refresh-cache
   ```
   * Choose **`mid_28dte`** *(highest Sharpe, lower gamma)* or **`fast_21dte`** *(higher `$20k` compounding velocity)*.
   * Enter **ONLY** if verdict = `ENTER_JADE_LIZARD`, combined short-vol BPR stays `<= 25%`, and live IBKR combo mid credit `>= Call Spread Width`. Place a GTC closing limit at **`50%` credit** and note `hard_exit_date` (`10 DTE` or `7 DTE`).
3. **Optional Weekend Review (5 min):** Check the Web Desk **`Explore`** tab (or `python run.py discover` / `python run.py jdb-feed sync`) for fresh global secular leaders and `@JDB_trading` ideas.

---

## 3. Every Month (Final Trading Day, 21:15–21:50 CET — ~10 Minutes)

1. **Deposit your recurring `+$1,000`** into IBKR (ideally 1–2 business days early so cash is settled).
2. **Run your Monthly HAA Collateral Plan:**
   ```bash
   python run.py haa --preset balanced --account <CURRENT_EQUITY> --deposit 1000 --refresh-cache
   # Or compare balanced vs growth vs baa_g12 side by side:
   python run.py haa --preset all --account <CURRENT_EQUITY> --deposit 1000 --refresh-cache
   ```
3. **Rebalance EU UCITS ETFs:**
   * Funnel your fresh `+$1,000` deposit into under-weight target UCITS ETFs first to minimize taxable selling turnover.
   * If `TIP` canary flipped `OFFENSIVE <-> DEFENSIVE`, execute the clean switch with limit orders during liquid EU exchange hours.
4. **Scale Profile Equity Every `+$5,000` Milestone:** Update your account size in `config/profiles.json` (or Web Desk Settings) so `JDB` `1R` sizing and `Jade Lizard` tranche caps compound automatically.

---

## 4. Four Non-Negotiable Safety Guardrails

1. **Skip `DDO` in live trading:** `TimeFlies` + `Jade Lizard` already cover index VRP more cleanly — avoid adding a third overlapping short-put engine.
2. **Never override `STAND_DOWN_NEG_VRP` or `DEFENSIVE`:** Stepping into `IB01 / XEON` when `TIP <= 0` or `VRP < 0` is what kept `HAA` (`+3.6%`) and `Jade Lizard` (`0%` DD) green in `2022`.
3. **Limit & Stop-Limit Orders Only:** Never send raw market orders on multi-leg `XSP` combos or thinly traded EU ETFs.
4. **Capital Milestone Roadmap (Toward `$150`/Trading-Day Sustainably):**
   * **`$20k -> $35k`:** Barbell (`TimeFlies` + `JDB` + `Connors RSI(2)+IBS`) + `HAA-Balanced` + `XSP` Jade Lizard.
   * **`$35k -> $100k`:** Scale `JDB` risk cleanly (`1.5%–2%` `1R`), keep `HAA` base collateral compounding, optionally evaluate `HAA-Growth`.
   * **`$100k+`:** Upgrade `XSP` → full-size `SPX` (`^GSPC`) on `TimeFlies` & `Jade Lizard` (cuts commission drag ~10×) and transition `JDB` to `jdb_original` (`Cake + Cherry`) or CME Micro/E-Mini futures.
