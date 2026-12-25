# Defined-Risk Jade Lizard — Strategy Report (Standalone CLI)

*Standalone CLI options income strategy (`options-lab jade-lizard` / `python run.py jade-lizard`) — European cash-settled, 100% defined-risk, zero-upside-risk index premium harvesting.*

---

## 1. Executive Summary

A classic **Jade Lizard** combines a **Short OTM Put** with a **Short OTM Call Credit Spread** in the same expiration (`~42 DTE`) with one signature structural invariant:

> **Zero-Upside-Risk Rule:** `Total Net Credit >= Call Spread Width`.

When this condition holds, **upside risk is strictly `$0`** — even if the index rips violently higher into expiration, the short call spread max loss is completely paid for by the total credit collected, leaving a positive net profit (`Net Credit - Call Spread Width >= $0`). All directional risk sits exclusively on the downside.

For a **`$20,000` EU/IBKR account**, selling a naked short put on `^GSPC` (`SPX`) is impossible (and on `XSP` still exposes the account to an unhedged tail event). Options Lab therefore implements the **4-Leg Defined-Risk Jade Lizard** (also known as a *skewed Iron Condor with a narrow call wing*):

- **Short Put Credit Spread (downside financing engine):** `-1` Put at `~25Δ` / `+1` Protective Put at `~10Δ`
- **Short Call Credit Spread (narrow upside wing):** `-1` Call at `~25Δ` / `+1` Protective Call at `K_short_call + ~1.0% of spot`

Because the `1.0%` call wing scales naturally with the index level (`~$7` on `XSP ~700`, `~$70` on `^GSPC ~7000`), the zero-upside-risk invariant automatically acts as a **built-in IV selectivity gate**: it refuses to trade when options are too cheap (`IV ~11–14%`) and activates cleanly when implied volatility is rich (`IV ~16–35%`).

---

## 2. Portfolio Role & Fit vs Existing Options Lab Strategies

| Dimension | TimeFlies *(Web Sleeve 1)* | `DDO_CPS` *(Standalone CLI)* | **Defined-Risk Jade Lizard *(Standalone CLI)*** |
| :--- | :---: | :---: | :---: |
| **Scope** | Live Web Desk + CLI | Standalone CLI | **Standalone CLI** *(not in Web Desk)* |
| **Target DTE / Exit** | `8/15 DTE` → `2 DTE` | `42 DTE` → `21 DTE` | **`42 DTE` → `21 DTE`** |
| **Legs / Structure** | 5 legs (Put Diag + Call BWB) | 2 legs (Short Put Spread) | **4 legs (Short Put Spread + Narrow Call Spread)** |
| **Upside Risk** | Tail-capped (BWB) | `$0` | **`$0` (guaranteed when `Credit >= Call Width`)** |
| **Entry Activity (12y)** | `~50/yr` (near-weekly) | `~35/yr` | **`~6/yr` (`67` selective trades in `11.9y`)** |
| **`$20k` XSP BPR / Lot** | `~$900–$1,000` | `~$1,600–$2,400` | **`~$1,600–$3,500`** |
| **12y Net PF (`$20k` XSP)** | `1.57–1.67` (`^RUT`/`^GSPC`) | `~1.3–1.6` | **`6.48` (`86.6%` WR, `5.8%` MTM DD)** |

### Why Standalone CLI (Not Wired into the Live Web Desk)?
1. **Low-Frequency Regime Opportunist:** With `VRP >= 0`, `Close > SMA200`, and `Credit >= Call Width` enforced simultaneously, Jade Lizard enters only `~5–8` times per year — ideal for a calm Friday CLI review rather than 5-minute intraday monitoring.
2. **Low Capital Velocity on `$20k`:** Because `XSP` 1-lot BPR sits around `10–15%` of `$20k`, net 12-year CAGR is a conservative `+4.2%` (vs. `+8.1%` on `$100k` `^GSPC`). It shines as an **ultra-high-Sharpe (`2.16`) opportunistic cash-park**, not as a replacement for TimeFlies (`8 DTE`) or JDB (`>= 5R` trend convexity).
3. **Zero UI Clutter:** Keeping Jade Lizard in the CLI (`python run.py jade-lizard --symbol XSP --account 20000`) preserves the clean 3-tab Web Desk while giving full uniform `StrategyAdapter` compatibility, OCC holiday snapping, fee-drag protection, and reproducible backtesting.

---

## 3. EU-Trader Compatibility

- **Cash-Settled European Index Options (`XSP` / `^GSPC`):** No PRIIPs KID restrictions, no early assignment risk, and no physical ETF share delivery.
- **Defined-Risk Combo Margin:** Adding the `~10Δ` protective long put makes the trade 100% defined-risk under Reg-T and IBKR EU portfolio margin, eliminating margin-call shock risk during flash crashes.
- **Single 4-Leg Combo Limit Order:** Always entered and exited as one unified IBKR OptionTrader combo order so you never get legged into an unhedged short put or call.
