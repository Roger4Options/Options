# Defined-Risk Jade Lizard — Strategy Report

*Options income strategy assessed live in the Web Desk **Today** tab (`fast_21dte` default + `mid_28dte` side-by-side comparison, expiration payoff curve SVG, and direct **Log Trade**) and runnable standalone via CLI (`options-lab jade-lizard` / `python run.py jade-lizard`) — European cash-settled, 100% defined-risk, zero-upside-risk index premium harvesting.*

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

| Dimension | TimeFlies *(Web + CLI)* | VIX Panic Curl *(Web + CLI)* | **Defined-Risk Jade Lizard *(Web + CLI)*** |
| :--- | :---: | :---: | :---: |
| **Target DTE / Exit** | `8/15 DTE` → `2 DTE` | `30 DTE` → `10 DTE` (`B1`) | **`21 → 7` (`fast_21dte`) / `28 → 10` (`mid_28dte`) / `42 → 21` (`standard`)** |
| **Legs / Structure** | 5 legs (Put Diag + Call BWB) | 2 legs (`XSP` Put Spread) | **4 legs (Short Put Spread + Narrow Call Spread)** |
| **Upside Risk** | Tail-capped (BWB) | `$0` | **`$0` (guaranteed when `Credit >= Call Width`)** |
| **Regime Gate** | `VRP >= 0`, `IV <= 25–30%` | `^VIX >= 25` + `-5%` curl | **`VRP >= 0`, `Close > SMA200`, `IV <= 35%`, `Credit >= Call Width`** |
| **`$20k` XSP BPR / Lot** | `~$900–$1,000` | `~$700–$900` | **`~$1,600–$3,000`** |
| **12y Net PF (`$20k` XSP)** | `1.57–1.67` (`^RUT`/`^GSPC`) | `1.54` (`85.6%` WR) | **`6.48` (`standard`), `10.52` (`mid_28dte`), `6.49` (`fast_21dte`, `+12.9%` CAGR)** |

### How It Integrates into the Web Desk
1. **Clean Traffic-Light Assessment on `Today`:** `app/strategy_board.py` evaluates `fast_21dte` by default on every Slow Sync (with `mid_28dte` shown side-by-side and 1-click preset switching to `standard` or `high_iv`), keeping quiet wait days out of the main Action Queue.
2. **Visual Payoff Verification & Direct Logging:** Clicking the **Jade Lizard** card opens its inline 4-leg expiration payoff curve SVG (visually confirming the flat/positive Zero-Upside-Risk shelf) and a **Log Trade** button that records `option_4leg` fills straight into `data/positions.json`.
3. **Full CLI Reports Preserved:** `python run.py jade-lizard --preset all --symbol XSP --account 20000` remains available for complete 12-year Markdown & JSON comparison reports.

---

## 3. EU-Trader Compatibility

- **Cash-Settled European Index Options (`XSP` / `^GSPC`):** No PRIIPs KID restrictions, no early assignment risk, and no physical ETF share delivery. Strategy Board account floors enforce `>= $3,500` for `XSP` (`MIN_JADE_LIZARD_XSP_USD`), `>= $35,000` for `^GSPC` (`MIN_JADE_LIZARD_SPX_USD`), and auto-default to `^GSPC` at `>= $100,000`.
- **Defined-Risk Combo Margin:** Adding the `~10Δ` protective long put makes the trade 100% defined-risk under Reg-T and IBKR EU portfolio margin, eliminating margin-call shock risk during flash crashes.
- **Single 4-Leg Combo Limit Order:** Always entered and exited as one unified IBKR OptionTrader combo order so you never get legged into an unhedged short put or call.
