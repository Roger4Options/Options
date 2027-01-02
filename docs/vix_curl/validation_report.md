# VIX Panic Curl — Validation Report (`vix_curl`)

## 1. Validation Summary
| Check | Result | Notes |
| :--- | :---: | :--- |
| **Strict Causality** | **PASS** | 5-day VIX peak uses strictly prior sessions `[i-5 : i]`; entries execute at close of day `i` and mark-to-market starts day `i+1`. |
| **Defined-Risk Tail Guard (`B1`)** | **PASS** | `XSP` spread loss is strictly capped at `(width - credit) × 100`, preventing uncapped crash gaps. |
| **Prolonged-Bear Guard** | **PASS** | When `SPY >= 63` sessions off its 126-day high, `B1` halves BPR (`0.5×`) and `B2` stands down (`STAND_DOWN_PROLONGED_BEAR`), lifting 15y PF (`B1` `1.65`, `B2` `1.60`). |
| **Holiday-Safe Option Expiries** | **PASS** | `_snap_friday_expiry` rolls back off US market holidays (`is_us_market_holiday`), preventing invalid Christmas/New Year's expirations. |
| **Transaction Cost Realism** | **PASS** | Models `$0.10` entry + `$0.10` exit spread slippage + `$2.60/contract` RT fee on `B1`, and `$2.50` RT + 2-tick slip on `B2`. |
| **Automated Unit Tests** | **PASS** | Verified in `tests/test_vix_curl.py` (calm stand-down, armed wait-curl, live curl entry trigger, holiday expiry rollback, backtest & markdown render). |

## 2. Live Execution Checklist Before Placing an Order
1. **Verify Live Credit (`B1`):** On IBKR, confirm the live `XSP` 10-pt `25Δ` credit spread mid-price is at least **`$1.00–$1.20`** (minimum `$0.80` floor) and bid/ask spread is `<= $0.15` before routing a limit order.
2. **Never Double-Up During Multi-Wave Crashes:** Hold at most **1 active VIX Curl cycle** at a time (`<= 20%` BPR on `$20k`). Wait for the active trade to close before taking a second VIX curl signal.
3. **Set GTC Exit Immediately (`B1`):** Immediately submit a GTC closing limit order at **`50%` of filled credit** so IV-crush spikes are captured automatically.
