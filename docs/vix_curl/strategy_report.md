# VIX Panic Spike Mean-Reversion (`VIX Curl`) Strategy Report

## 1. Executive Summary
- **Core Edge:** Volatility is violently mean-reverting after acute panic spikes. Rather than trying to catch the exact bottom of a crash, VIX Panic Curl waits for `^VIX` to spike above a panic threshold (`>= 25` or `>= 28`) and then **curl down** (`>= 5%` for `B1` / `>= 6%` for `B2`) off its 5-day peak — signaling initial liquidation exhaustion and opening a high-probability IV-crush + relief-rally window.
- **Crisis Event Sleeve & Opt-In TimeFlies Handover:** Runs as an event-driven sleeve on the `$20,000` Web Desk (`MIN_VIX_CURL_ACCOUNT_USD = $5,000`; stays flat whenever `^VIX < 25`). When an opt-in Barbell profile enables TimeFlies (which stands down at `^VIX > 25%` / `^RVX > 30%`), VIX Panic Curl cleanly takes over during those high-IV windows.
- **Two Execution Variants:**
  - **`B1` (Primary — `XSP` 10-pt 30-DTE `25Δ` Bull Put Credit Spread):** Defined-risk, European-style, cash-settled mini-SPX spread that directly harvests post-panic IV crush + theta + directional stabilization.
  - **`B2` (Low-Fee Futures — `1x MES` Relief Bounce):** Ultra-low-cost (`$234` total 15y fees with Prolonged-Bear Guard; `$315` unguarded) micro-future bounce exited automatically when `^VIX` crushes `-20%` from entry or after 15 trading days.

## 2. Core Rules at a Glance
| Parameter | Variant `B1` (`XSP` Put Spread) | Variant `B2` (`1x MES` Future) |
| :--- | :--- | :--- |
| **Panic Spike Gate** | 5-day `^VIX` Peak `>= 25.0` (strict: `28.0`) | 5-day `^VIX` Peak `>= 25.0` (strict: `28.0`) |
| **Curl Confirmation** | `^VIX` closes `>= 5%` below 5-day peak | `^VIX` closes `>= 6%` below 5-day peak |
| **Prolonged-Bear Guard** | `SPY >= 63d` off 126d high → **`0.5×` BPR (`<= 10%`)** | `SPY >= 63d` off 126d high → **`STAND_DOWN_PROLONGED_BEAR`** |
| **Structure** | Sell `~25Δ` Put / Buy `-10 pt` Put (`~30 DTE`, OCC holiday-safe Friday, min `$0.80` credit) | Long `1x MES` (`$5/pt`) |
| **Sizing Cap** | `<= 20%` of account in Buying Power (`<= $4,000` on `$20k`) | `1x MES` with gap-safe hard `-2.5 × ATR(14)` stop |
| **Profit / Risk Exits** | `50%` of initial credit TP, `2×` credit SL, or `10 DTE` time exit | `^VIX <= 0.80 × Entry_VIX` (`-20%` crush), `-2.5×ATR` SL, or `15` trading days |
