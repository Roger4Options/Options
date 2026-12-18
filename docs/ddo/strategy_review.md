# Data Driven Options (`datadrivenoptions.com`) — Strategy Review & Top 3 Selection

*Source reviewed: **Data Driven Options Trading** (`https://datadrivenoptions.com/`, Carl Allen) — statistical, probability-based, mechanical options strategies.*

---

## 1. Full Catalog of Strategies Reviewed

| # | Strategy on `datadrivenoptions.com` | Core Mechanics | EU-Trader Friendly? | Weekly-Plan Compatible? | Overlap w/ JDB + TimeFlies | Verdict |
| :-: | :--- | :--- | :---: | :---: | :---: | :---: |
| **1** | **35–45 DTE `20/13Δ` Credit Put Spread (`CPS`)** | Sell `~20Δ` Put / Buy `~13Δ` Put (`35–45 DTE`), `50%` credit TP, `21 DTE` or `2x` credit SL | **Yes** (`XSP`, `^GSPC`, `^RUT` cash-settled) | **Yes** (1×/week check) | Low (medium-DTE bull/neutral VRP) | **SELECTED (#1)** |
| **2** | **21-DTE Broken Wing Put Butterfly (`BWBF`)** | `+1` upper Put / `-2` body Put / `+1` wider lower Put (`~21 DTE`), `~10%` ROC TP, `7 DTE` exit, zero upside risk | **Yes** (defined risk, cash-settled) | **Yes** (1×/week check) | Low (21-DTE put-skew tent) | **SELECTED (#2)** |
| **3** | **45-DTE Defined-Risk `1-1-2-2` Put Ratio** | `+1/-1` near-OTM Put debit spread financed by `-2/+2` lower-OTM Put credit spread (`45 DTE`), net credit, zero upside risk + big downside trap | **Yes** (defined risk, no naked short) | **Yes** (1×/week check) | Low (45-DTE skew convexity) | **SELECTED (#3)** |
| **4** | **Broken Wing Put Condor (`BWPC`)** | Split-body variant of `BWBF` (wider flat profit zone) | Yes | Yes | High overlap with #2 `BWBF` | Runner-up |
| **5** | **Double Diagonal / Daily Rolling Diagonal** | Short-dated daily/weekly diagonals requiring frequent intraday/daily rolling | Yes | **No** (daily management) | High overlap with TimeFlies | Rejected |
| **6** | **Poor Man's Covered Put (Put Diagonal)** | Long deep-ITM/dated put + continuously rolled short puts | Yes | **No** (daily/active roll) | High overlap with JDB shorts | Rejected |
| **7** | **Rolling Iron Condor** | Short OTM Put Spread + Short OTM Call Spread rolled dynamically | Yes | Partial | Lower skew edge in bull drift | Rejected |
| **8** | **The Wheel / Covered Strangle** | Cash-secured puts → share assignment → covered calls | **No** (EU PRIIPs blocks US ETF assignment) | Yes | High equity beta | Rejected |

---

## 2. Quantitative Specification of the Selected Top 3

All 3 selected strategies are **100% defined-risk**, **EU cash-settled friendly** (`XSP` / `^GSPC` / `^RUT`), require **only a weekly Friday/Thursday review**, and exploit the **equity index Variance Risk Premium (VRP) & reverse put skew**:

### Strategy 1 — `DDO_CPS`: 42-DTE `20/13 Delta` Credit Put Spread
- **Entry Cadence:** Weekly (every Friday close, subject to optional macro trend / VRP / IV regime filters).
- **Legs:** `-1` Put at `~20Δ` (`K_short`), `+1` Put at `~13Δ` (`K_long`, defined width `K_short - K_long`), `~42 DTE`.
- **Buying Power (BPR):** `(K_short - K_long) * 100 - Credit`.
- **Management:**
  - **Take Profit:** `50%` of initial credit received.
  - **Stop Loss:** `2.0x` initial credit loss (i.e., spread value reaches `3.0x` entry credit).
  - **Time Exit:** Close at `21 DTE` to avoid accelerating late-cycle gamma risk.

### Strategy 2 — `DDO_BWBF`: 21-DTE Broken Wing Put Butterfly
- **Entry Cadence:** Weekly (`~21 DTE` expiry).
- **Legs:** `+1` Upper Put (`~30Δ`), `-2` Body Puts (`~20Δ`, inner wing `w_in`), `+1` Lower Protective Put (`K_body - 2 * w_in`, broken outer wing `w_out = 2 * w_in`).
- **Payoff Property:** Entered for a small **net credit** (or near-zero debit) so **upside risk = `$0`** if the market rallies; peak profit sits at the `-2` body strike (`w_in` below entry).
- **Buying Power (BPR):** `(w_out - w_in) * 100 - Net Credit` (or `+ Net Debit`).
- **Management:**
  - **Take Profit:** `+10%` of BPR.
  - **Stop Loss:** `-20%` of BPR.
  - **Time Exit:** Close at `7 DTE` (14-day max hold).

### Strategy 3 — `DDO_1122`: 45-DTE Defined-Risk `1-1-2-2` Put Ratio Spread
- **Entry Cadence:** Weekly (`~45 DTE` expiry).
- **Legs:**
  - **Bear Put Debit Spread (Trap):** `+1` Put at `~30Δ`, `-1` Put at `~25Δ` (width `w_trap`).
  - **Hedged Credit Put Spread (Financing):** `-2` Puts at `~15Δ`, `+2` Protective Puts at `~5Δ` (width `w_hedge`).
- **Payoff Property:** Financed for a **net credit** (zero upside risk if market rallies), while a moderate `-3%` to `-8%` pullback drops spot right into the `+1/-1` debit spread trap for a bonus windfall; `+2` lower puts cap catastrophic crash risk.
- **Buying Power (BPR):** `2 * w_hedge * 100 - w_trap * 100 - Net Credit`.
- **Management:**
  - **Take Profit:** `+10%` of BPR (or `50%` of initial credit if market stays flat/up).
  - **Stop Loss:** `-20%` of BPR.
  - **Time Exit:** Close at `14 DTE`.
