# Data Driven Options (`ddo`) — Quantitative Specification

*Source of truth: `src/options_lab/strategies/ddo/backtest.py` and `advisor.py`.*

## 1. Universe & Structures
All three validated DataDrivenOptions strategies are evaluated on European-style cash-settled index options (`XSP` for `$20k` small accounts with `5-pt` minimum wing step, or `^GSPC`/`SPX` for `$100k+`):
- **`DDO_CPS` (Credit Put Spread — 45 DTE):** Sell `~25Δ` put, buy protective put `1×` wing below (`5pt` min on `XSP`, `25pt` on `SPX`). TP `50%` credit, SL `2.0×` credit, Time Exit `14 DTE`.
- **`DDO_BWBF` (Broken-Wing Put Butterfly — 45 DTE):** `+1` higher put, `-2` middle puts, `+1` wider lower put (`1:2:1` asymmetric wing ratio). Harvests theta + mild directional pin with zero upside risk.
- **`DDO_1122` (1-1-22 Put Ratio / Hedge — 45–60 DTE):** Long put debit spread financed by 2 OTM short puts, capped by a deep protective wing so BPR remains strictly defined on EU accounts.

## 2. Regime & Risk Guards (Strictly Causal)
- **VRP Hard Guard:** Stand down whenever $\text{VRP} = \text{IV}_{\text{ATM}} - \text{RVol}_{20} < 0$.
- **Macro Regime Filter:** Checks `Close > SMA200` and `IV <= iv_cap` (`30%` default).
- **Fee-to-Target Drag Guard:** Computes round-trip IBKR commission + multi-leg slippage as a percentage of target profit; automatically flags small-lot `XSP` fee traps (`> 15%` fee drag) on `4-leg` structures (`DDO_BWBF`, `DDO_1122`).
- **OCC Holiday Expiry Snapping:** Rolls target Friday expirations back off US market holidays (`is_us_market_holiday`).
