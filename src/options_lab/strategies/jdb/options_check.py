"""
JDB (@JDB_trading) Live Option-Chain Cake-vs-Cherry Intrinsic-Value R/R Validator.

Implements JDB's exact "mental math" pre-trade check (Nov 16, 2023 thread):
  - Splits total trade risk budget (1R) into:
      * 2/3 Linear Cake (shares/futures, risk = |Entry - Stop|)
      * 1/3 Cherry (3-strike OTM option ladder K1, K2, K3; risk = 100% of Ask premium paid)
  - Computes staged intrinsic-value hand-off payoff:
      * Cake closes at K1
      * K1 option closes at K2 (intrinsic = |K2 - K1|)
      * K2 option closes at K3 (intrinsic = |K3 - K2|)
      * K3 deepest OTM option is a free/uncapped runner beyond K3 (0 intrinsic assumed at K3;
        optional tail scenario evaluates an extra +15% / +25% overshoot beyond Target)
  - Verifies JDB's hard gate: Combined R/R >= 5.0x (and checks bid-ask half-spread & IV skew).

Usage:
  python run.py options-check --sample-live
  python run.py options-check --json data/quotes/live_option_quotes_2026_12_11.json --fill ask
"""

from __future__ import annotations

import argparse
import dataclasses
import json
from pathlib import Path
from typing import Any, Literal


@dataclasses.dataclass(frozen=True)
class LiveOptionQuote:
    strike: float
    bid: float
    ask: float
    iv_pct: float
    open_interest: int = 0

    @property
    def mid(self) -> float:
        return 0.5 * (self.bid + self.ask)

    @property
    def half_spread_pct(self) -> float:
        return ((self.ask - self.bid) / (2.0 * self.mid) * 100.0) if self.mid > 0 else 0.0


@dataclasses.dataclass(frozen=True)
class LiveSetupCheck:
    ticker: str
    direction: Literal["long", "short"]
    spot: float
    entry: float
    stop: float
    target: float
    expiry: str
    quotes: tuple[LiveOptionQuote, LiveOptionQuote, LiveOptionQuote]  # K1, K2, K3 in ladder order
    notes: str = ""


def evaluate_live_cake_cherry(
    setup: LiveSetupCheck,
    risk_budget: float = 1000.0,
    min_rr: float = 5.0,
    fill_at: Literal["ask", "mid"] = "ask",
    allocation: Literal["equal_contracts", "equal_dollars"] = "equal_contracts",
) -> dict[str, Any]:
    """Run JDB's intrinsic-value R/R check using real market bid/ask option quotes."""
    stop_dist = abs(setup.entry - setup.stop)
    if stop_dist <= 0:
        raise ValueError("Entry and stop must differ.")

    cake_risk = risk_budget * (2.0 / 3.0)
    cherry_risk = risk_budget * (1.0 / 3.0)
    cake_units = cake_risk / stop_dist

    if risk_budget <= 0:
        raise ValueError("risk_budget must be > 0.")
    q1, q2, q3 = setup.quotes
    p1 = q1.ask if fill_at == "ask" else q1.mid
    p2 = q2.ask if fill_at == "ask" else q2.mid
    p3 = q3.ask if fill_at == "ask" else q3.mid
    if min(p1, p2, p3) <= 0.0:
        raise ValueError("All 3 option quote prices must be > 0.")

    if allocation == "equal_contracts":
        # JDB's Nov 16, 2023 example: equal contract count across K1, K2, K3 (constant hand-off exposure)
        bundle_cost = p1 + p2 + p3
        u1 = u2 = u3 = cherry_risk / bundle_cost
        c1, c2, c3 = u1 * p1, u2 * p2, u3 * p3
    else:
        per_leg = cherry_risk / 3.0
        u1, u2, u3 = per_leg / p1, per_leg / p2, per_leg / p3
        c1 = c2 = c3 = per_leg

    is_long = setup.direction == "long"
    cake_profit_at_k1 = cake_units * ((q1.strike - setup.entry) if is_long else (setup.entry - q1.strike))
    k1_intrinsic_at_k2 = max(0.0, (q2.strike - q1.strike) if is_long else (q1.strike - q2.strike))
    k2_intrinsic_at_k3 = max(0.0, (q3.strike - q2.strike) if is_long else (q2.strike - q3.strike))

    # Net profits per leg when price reaches K3 (Target)
    k1_net = u1 * k1_intrinsic_at_k2 - c1
    k2_net = u2 * k2_intrinsic_at_k3 - c2
    k3_cost = c3  # 0 intrinsic right at K3; uncapped beyond K3

    # Combined intrinsic profit at Target (K3)
    combined_profit_at_k3 = cake_profit_at_k1 + k1_net + k2_net - k3_cost
    combined_rr_at_k3 = combined_profit_at_k3 / risk_budget

    # Pure linear R/R (100% risk in Cake held to Target)
    linear_rr = abs(setup.target - setup.entry) / stop_dist

    # Bonus tail scenario: underlying overshoots K3 by an extra 20% of the Entry->Target move
    overshoot = 0.20 * abs(setup.target - setup.entry)
    tail_profit_with_k3 = combined_profit_at_k3 + u3 * overshoot
    tail_rr = tail_profit_with_k3 / risk_budget

    iv_skew_pts = q3.iv_pct - q1.iv_pct
    iv_skew_rel_pct = ((q3.iv_pct / q1.iv_pct) - 1.0) * 100.0 if q1.iv_pct > 0 else 0.0
    max_half_spread_pct = max(q1.half_spread_pct, q2.half_spread_pct, q3.half_spread_pct)

    return {
        "ticker": setup.ticker,
        "direction": setup.direction,
        "expiry": setup.expiry,
        "spot": setup.spot,
        "entry": setup.entry,
        "stop": setup.stop,
        "target": setup.target,
        "fill_basis": fill_at,
        "strikes": [q1.strike, q2.strike, q3.strike],
        "option_prices": [round(p1, 2), round(p2, 2), round(p3, 2)],
        "half_spreads_pct": [round(q1.half_spread_pct, 2), round(q2.half_spread_pct, 2), round(q3.half_spread_pct, 2)],
        "max_half_spread_pct": round(max_half_spread_pct, 2),
        "iv_pct": [q1.iv_pct, q2.iv_pct, q3.iv_pct],
        "iv_skew_pts": round(iv_skew_pts, 2),
        "iv_skew_rel_pct": round(iv_skew_rel_pct, 1),
        "linear_rr": round(linear_rr, 2),
        "cake_cherry_intrinsic_rr_at_K3": round(combined_rr_at_k3, 2),
        "cake_cherry_rr_with_20pct_tail": round(tail_rr, 2),
        "k1_multiple_at_K2": round(k1_intrinsic_at_k2 / p1, 2),
        "k2_multiple_at_K3": round(k2_intrinsic_at_k3 / p2, 2),
        "passes_jdb_5x_linear": linear_rr >= min_rr,
        "passes_jdb_5x_cake_cherry": combined_rr_at_k3 >= min_rr,
        "notes": setup.notes,
    }


def load_setups_from_json(path: Path) -> list[LiveSetupCheck]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    out: list[LiveSetupCheck] = []
    for item in payload["setups"]:
        qs = tuple(LiveOptionQuote(**q) for q in item["quotes"])
        if len(qs) != 3:
            raise ValueError(f"Setup '{item.get('ticker', '?')}' must provide exactly 3 option quotes, got {len(qs)}.")
        out.append(
            LiveSetupCheck(
                ticker=item["ticker"],
                direction=item["direction"],
                spot=item["spot"],
                entry=item["entry"],
                stop=item["stop"],
                target=item["target"],
                expiry=item["expiry"],
                quotes=qs,
                notes=item.get("notes", ""),
            )
        )
    return out


def print_results(results: list[dict[str, Any]]) -> None:
    print("\n=== JDB Live Option-Chain Cake-vs-Cherry Intrinsic-Value R/R Check ===")
    for r in results:
        status_lin = "PASS" if r["passes_jdb_5x_linear"] else "FAIL"
        status_cc = "PASS" if r["passes_jdb_5x_cake_cherry"] else "FAIL"
        print(
            f"\n{r['ticker']} ({r['direction'].upper()}, {r['expiry']}, fill={r['fill_basis'].upper()}) | "
            f"Spot={r['spot']} Entry={r['entry']} SL={r['stop']} Target(MA200)={r['target']}"
        )
        print(f"  Strikes K1/K2/K3 : {r['strikes']} | Prices: {r['option_prices']}")
        print(f"  Half-Spreads (%) : {r['half_spreads_pct']} (max {r['max_half_spread_pct']}%)")
        print(f"  IV Skew (%)      : {r['iv_pct']} (+{r['iv_skew_pts']} vol pts / +{r['iv_skew_rel_pct']}% rel)")
        print(f"  Option Multiples : K1@K2={r['k1_multiple_at_K2']}x | K2@K3={r['k2_multiple_at_K3']}x")
        print(
            f"  R/R Verdict      : Linear={r['linear_rr']}x [{status_lin}] | "
            f"Cake+Cherry Intrinsic@K3={r['cake_cherry_intrinsic_rr_at_K3']}x [{status_cc}] | "
            f"With +20% Tail={r['cake_cherry_rr_with_20pct_tail']}x"
        )
        if r["notes"]:
            print(f"  Note             : {r['notes']}")


def evaluate_live_vertical_spread(
    setup: LiveSetupCheck,
    risk_budget: float = 1000.0,
    min_rr: float = 3.0,
    fill_at: Literal["ask", "mid"] = "ask",
) -> dict[str, Any]:
    """
    Evaluate an EU-trader Defined-Risk Vertical Debit Spread using real broker quotes:
      - SHORT -> Buy K1 Put / Sell K3 Put (Bear Put Debit Spread; zero short stock needed!)
      - LONG  -> Buy K1 Call / Sell K3 Call (Bull Call Debit Spread; avoids EU PRIIPs US-ETF share block!)
    In 'ask' mode: conservative worst-case fill = Buy K1 at Ask - Sell K3 at Bid.
    In 'mid' mode: midpoint limit fill = Buy K1 at Mid - Sell K3 at Mid.
    """
    q_long, _, q_short = setup.quotes
    is_long = setup.direction == "long"
    width = (q_short.strike - q_long.strike) if is_long else (q_long.strike - q_short.strike)
    if width <= 0:
        raise ValueError("Invalid strike ordering for vertical debit spread.")

    if fill_at == "ask":
        net_debit = q_long.ask - q_short.bid
    else:
        net_debit = q_long.mid - q_short.mid

    net_debit = max(0.01, net_debit)
    max_profit = max(0.0, width - net_debit)
    spread_rr = max_profit / net_debit
    cost_per_contract = net_debit * 100.0
    contracts = int(risk_budget // cost_per_contract)
    breakeven = (q_long.strike + net_debit) if is_long else (q_long.strike - net_debit)
    leg_tag = "C" if is_long else "P"
    strategy = "Bull Call Spread" if is_long else "Bear Put Spread"

    return {
        "ticker": setup.ticker,
        "strategy": strategy,
        "direction": setup.direction,
        "expiry": setup.expiry,
        "spot": setup.spot,
        "fill_basis": fill_at,
        "legs": f"Buy {q_long.strike:g}{leg_tag} / Sell {q_short.strike:g}{leg_tag}",
        "width": round(width, 2),
        "net_debit": round(net_debit, 2),
        "max_profit_per_sh": round(max_profit, 2),
        "spread_rr": round(spread_rr, 2),
        "breakeven": round(breakeven, 2),
        "cost_per_contract_usd": round(cost_per_contract, 0),
        "contracts_for_1R": contracts,
        "max_loss_usd": round(contracts * cost_per_contract, 0) if contracts > 0 else round(cost_per_contract, 0),
        "max_gain_usd": round((contracts or 1) * max_profit * 100.0, 0),
        "iv_skew_credit_pts": round(q_short.iv_pct - q_long.iv_pct, 2),
        "passes_rr": spread_rr >= min_rr,
        "notes": setup.notes,
    }


def print_spread_results(results: list[dict[str, Any]]) -> None:
    print("\n=== JDB EU Defined-Risk Vertical Option Spread Check (No Short Stock) ===")
    for r in results:
        verdict = "PASS" if r["passes_rr"] else "FAIL"
        print(
            f"\n{r['ticker']} — {r['strategy']} ({r['expiry']}, fill={r['fill_basis'].upper()}) | Spot={r['spot']}"
        )
        print(f"  Legs             : {r['legs']} (width ${r['width']})")
        print(f"  Net Debit / Max  : ${r['net_debit']} debit -> ${r['max_profit_per_sh']} max profit | Breakeven={r['breakeven']}")
        print(f"  IV Skew Benefit  : Short leg carries {r['iv_skew_credit_pts']:+.2f} vol pts skew (finances long leg)")
        print(
            f"  R/R & Sizing     : Spread R/R={r['spread_rr']}x [{verdict}] | "
            f"${r['cost_per_contract_usd']:,.0f}/contract -> {r['contracts_for_1R']}x for 1R "
            f"(max loss ${r['max_loss_usd']:,.0f} -> max gain ${r['max_gain_usd']:,.0f})"
        )
        if r["notes"]:
            print(f"  Note             : {r['notes']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="JDB Live Option-Chain Intrinsic-Value & EU Vertical Spread Validator")
    parser.add_argument("--json", type=Path, default=Path("data/quotes/live_option_quotes_2026_12_11.json"), help="JSON file of live quotes")
    parser.add_argument("--mode", choices=["cake_cherry", "spread", "both"], default="both", help="Evaluation mode (default: both)")
    parser.add_argument("--fill", choices=["ask", "mid"], default="ask", help="Price quotes at Ask/Bid (conservative) or Mid")
    parser.add_argument("--allocation", choices=["equal_contracts", "equal_dollars"], default="equal_contracts", help="Cherry leg allocation mode")
    parser.add_argument("--risk-usd", type=float, default=1000.0, help="1R dollar risk budget for sizing (default: 1000)")
    parser.add_argument("--min-rr", type=float, default=5.0, help="JDB minimum R/R threshold for Cake+Cherry (default: 5.0)")
    parser.add_argument("--min-spread-rr", type=float, default=3.0, help="Minimum R/R threshold for vertical spread (default: 3.0)")
    args = parser.parse_args(argv)

    setups = load_setups_from_json(args.json)
    if args.mode in ("cake_cherry", "both"):
        results = [
            evaluate_live_cake_cherry(s, risk_budget=args.risk_usd, min_rr=args.min_rr, fill_at=args.fill, allocation=args.allocation)
            for s in setups
        ]
        print_results(results)
    if args.mode in ("spread", "both"):
        sp_results = [
            evaluate_live_vertical_spread(s, risk_budget=args.risk_usd, min_rr=args.min_spread_rr, fill_at=args.fill)
            for s in setups
        ]
        print_spread_results(sp_results)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
