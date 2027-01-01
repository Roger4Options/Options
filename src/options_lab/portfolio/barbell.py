"""
Unified Barbell Portfolio Advisor — Simon Black TimeFlies + JDB (@JDB_trading) EU Spreads.

Combines both validated strategies into a single grouped weekly advisor with explicit capital sleeves:
  - Sleeve 1 (Income / Theta): Simon Black TimeFlies — fixed allocation (default $3,000 -> 1x RUT lot)
  - Sleeve 2 (Convexity / Trend): JDB EU Vertical Option Spreads — remaining capital (default $17,000)

Produces:
  1. Unified Capital Split & Portfolio Risk Budget table
  2. Combined Macro Trend + Volatility/VRP Posture
  3. Combined 12-Year Historical Barbell Backtest (exact $3k TimeFlies + $17k JDB split, yearly correlation)
  4. Sleeve 1 Ready-to-Trade TimeFlies Ticket (2-combo IBKR EU order + 2-DTE payoff curve)
  5. Sleeve 2 Ready-to-Trade JDB EU Vertical Option Spreads (Tier 1, Tier 2, Possible Setups Right Now)
  6. Single Combined Weekly Execution Checklist

Usage:
  python run.py plan --profile small_20k --refresh-cache
  options-lab plan --profile small_20k --refresh-cache
"""

from __future__ import annotations

import argparse
import collections
import dataclasses
import datetime as dt
import json
import math
import statistics
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from options_lab.core.data import Bar
from options_lab.core.instruments import format_execution_cell
from options_lab.portfolio.positions import Position, load_positions, summarize_open_positions
from options_lab.strategies.jdb.advisor import AdvisorConfig, run_advisor
from options_lab.strategies.jdb.backtest import StrategyConfig
from options_lab.strategies.jdb.portfolio import (
    JDBPortfolioBacktester,
    PortfolioConfig,
    fetch_watchlist_bars,
    generate_synthetic_multi_ticker_bars,
    load_watchlist_metadata,
)
from options_lab.strategies.timeflies.advisor import (
    DEFAULT_CANDIDATES,
    TimeFliesAdvisorConfig,
    run_timeflies_advisor,
)
from options_lab.strategies.timeflies.backtest import (
    SYMBOL_PROFILES,
    TimeFliesBacktester,
    TimeFliesConfig,
    generate_synthetic_rut_daily_bars,
    load_symbol_and_vol_series,
)


@dataclasses.dataclass
class BarbellConfig:
    total_account: float = 20_000.0
    timeflies_capital: float = 3_000.0          # Total cash sleeve reserved for TimeFlies (default $3,000)
    timeflies_target_bp: float = 1_000.0        # Target deployed Buying Power per TimeFlies position (~$1,000 inside $3k sleeve)
    jdb_risk_pct_of_sleeve: float = 0.03        # 3% of JDB sleeve ($510 on $17k = 2.55% of total $20k)
    jdb_instrument: Literal["auto", "options", "mes", "emini", "both", "jdb_original"] = "both"
    max_barbell_account_usd: float = 35_000.0   # Barbell (TimeFlies + JDB) is reserved for small accounts <= $35k
    allow_large_barbell: bool = False           # Must explicitly pass --force-barbell to run Barbell above $35k
    jdb_min_rr: float = 5.0
    jdb_max_per_category: int = 2
    jdb_short_regime_ticker: str = "QQQ"
    jdb_short_regime_ma: Literal["EMA20", "SMA20", "EMA50", "SMA50"] = "EMA20"
    jdb_spread_dte: int = 180
    tf_exit_dte: int = 2
    tf_profit_target_pct: float = 0.10          # +10% of deployed Buying Power (~+$100-$120/wk on ~$1k BP)
    tf_stop_loss_pct: float = 0.18              # -18% hard stop of deployed Buying Power (~-$180-$215)
    tf_preferred_symbol: str = "^RUT"           # Fits ~$1k BP inside $3k cash sleeve with tightened wings
    years_weekly: int = 15
    years_monthly: int = 30
    years_timeflies: int = 12

    @property
    def jdb_capital(self) -> float:
        return max(0.0, self.total_account - self.timeflies_capital)


def _pearson(xs: list[float], ys: list[float]) -> float:
    if len(xs) < 2 or len(xs) != len(ys):
        return 0.0
    mx, my = statistics.mean(xs), statistics.mean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=False))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    return num / den if den > 0 else 0.0


def run_combined_barbell_backtest(
    bars_weekly: dict[str, list[Bar]],
    cat_map: dict[str, str],
    tf_bars: list[Bar],
    tf_ivs: dict[dt.date, float],
    tf_profile: Mapping[str, Any],
    tf_symbol: str,
    bcfg: BarbellConfig,
) -> dict[str, Any]:
    """Run exact split historical simulation: $timeflies_capital in TimeFlies + $jdb_capital in JDB."""
    jdb_cap = bcfg.jdb_capital
    # 1. TimeFlies sleeve backtest: ~$1,000 Buying Power position backed by $3,000 cash sleeve
    tf_cap = bcfg.timeflies_capital
    tf_bp_target = min(bcfg.timeflies_target_bp, tf_cap)
    denom_lot = min(tf_profile["allocated_capital_per_lot"], tf_bp_target)
    tf_lots = max(1, int(tf_bp_target // denom_lot)) if denom_lot > 0 else 1
    # Calibrate wing widths so 1-lot structural BPR matches ~$1k BP (5-pt Put Diag + 10/15-pt BWB on RUT)
    tf_max_iv = 30.0 if tf_symbol in ("^RUT", "IWM", "QQQ") else 25.0
    tf_cfg = TimeFliesConfig(
        initial_capital=tf_cap,
        allocated_capital_per_lot=tf_bp_target / tf_lots,
        fixed_lots=tf_lots,
        max_vix=tf_max_iv,
        exit_dte=bcfg.tf_exit_dte,
        profit_target_pct=bcfg.tf_profit_target_pct,
        stop_loss_pct=bcfg.tf_stop_loss_pct,
        put_diag_width_pct=0.0020,              # ~5-pt Put Diagonal on RUT (~$500 downside excess)
        bwb_inner_width_pct=0.0040,             # ~10-pt inner Call BWB wing on RUT
        bwb_outer_mult=1.5,                     # ~15-pt outer wing -> 5-pt excess (~$500 upside excess -> ~$1k BPR!)
        strike_step=tf_profile["strike_step"],
        combo_slip_per_side_usd=tf_profile["combo_slip_per_side_usd"],
        commission_per_contract=tf_profile["commission_per_contract"],
    )
    tf_res = TimeFliesBacktester(tf_bars, tf_ivs, tf_cfg, tf_symbol).run()

    # 2. JDB sleeve backtest (funded strictly by jdb_cap, validated MaxCat=2 + ShortRegime)
    jdb_pcfg = PortfolioConfig(
        strategy=StrategyConfig(
            initial_capital=jdb_cap,
            risk_per_trade=bcfg.jdb_risk_pct_of_sleeve,
            min_rr=bcfg.jdb_min_rr,
            use_cake_cherry=False,
        ),
        max_per_category=bcfg.jdb_max_per_category,
        short_regime_ticker=bcfg.jdb_short_regime_ticker,
        short_regime_ma=bcfg.jdb_short_regime_ma,
    )
    jdb_lin = JDBPortfolioBacktester(bars_weekly, "W", jdb_pcfg, cat_map).run()

    jdb_cc_pcfg = PortfolioConfig(
        strategy=StrategyConfig(
            initial_capital=jdb_cap,
            risk_per_trade=bcfg.jdb_risk_pct_of_sleeve,
            min_rr=bcfg.jdb_min_rr,
            use_cake_cherry=True,
            option_spread_pct=0.15,
            low_iv_discount=1.15,
        ),
        max_per_category=bcfg.jdb_max_per_category,
        short_regime_ticker=bcfg.jdb_short_regime_ticker,
        short_regime_ma=bcfg.jdb_short_regime_ma,
    )
    jdb_cc = JDBPortfolioBacktester(bars_weekly, "W", jdb_cc_pcfg, cat_map).run()

    # Align yearly PnL across common years
    jdb_yr: dict[str, float] = collections.defaultdict(float)
    for t in jdb_lin["trades"]:
        jdb_yr[t["entry_date"][:4]] += t["pnl"]
    tf_yr = {yr: st["net_pnl"] for yr, st in tf_res["by_year"].items()}
    common_years = sorted(set(jdb_yr.keys()) | set(tf_yr.keys()))
    common_years = [y for y in common_years if y >= "2015"]

    jdb_vec = [jdb_yr.get(y, 0.0) for y in common_years]
    tf_vec = [tf_yr.get(y, 0.0) for y in common_years]
    comb_vec = [j + t for j, t in zip(jdb_vec, tf_vec, strict=False)]

    # Compute combined equity progression by year & yearly max drawdown
    eq = bcfg.total_account
    peak = eq
    max_yr_dd = 0.0
    yearly_table: list[dict[str, object]] = []
    green_years = 0
    for y, j_pnl, t_pnl, c_pnl in zip(common_years, jdb_vec, tf_vec, comb_vec, strict=False):
        eq += c_pnl
        peak = max(peak, eq)
        dd = (peak - eq) / peak * 100.0 if peak > 0 else 0.0
        max_yr_dd = max(max_yr_dd, dd)
        if c_pnl > 0:
            green_years += 1
        yearly_table.append(
            {
                "year": y,
                "tf_pnl": round(t_pnl, 2),
                "jdb_lin_pnl": round(j_pnl, 2),
                "combined_pnl": round(c_pnl, 2),
                "combined_end_equity": round(eq, 2),
            }
        )

    years_span = max(1.0, len(common_years))
    comb_final = bcfg.total_account + sum(comb_vec)
    comb_cagr = ((comb_final / bcfg.total_account) ** (1.0 / years_span) - 1.0) * 100.0 if comb_final > 0 else -100.0

    return {
        "tf_symbol": tf_symbol,
        "tf_lots": tf_lots,
        "tf_sleeve_capital": round(tf_cap, 2),
        "jdb_sleeve_capital": round(jdb_cap, 2),
        "tf_summary": {
            "net_pnl": round(tf_res["final_equity"] - tf_cap, 2),
            "win_rate_pct": tf_res["win_rate_pct"],
            "profit_factor": tf_res["profit_factor"],
            "trades": tf_res["trades"],
            "avg_roc_pct": tf_res["avg_roc_pct"],
        },
        "jdb_linear_summary": {
            "net_pnl": round(jdb_lin["final_equity"] - jdb_cap, 2),
            "win_rate_pct": jdb_lin["win_rate_pct"],
            "profit_factor": jdb_lin["profit_factor"],
            "max_drawdown_pct": jdb_lin["max_drawdown_pct"],
            "trades": jdb_lin["trades_executed"],
            "avg_r": jdb_lin["avg_r_multiple"],
        },
        "jdb_stressed_cc_summary": {
            "net_pnl": round(jdb_cc["final_equity"] - jdb_cap, 2),
            "win_rate_pct": jdb_cc["win_rate_pct"],
            "profit_factor": jdb_cc["profit_factor"],
            "max_drawdown_pct": jdb_cc["max_drawdown_pct"],
            "trades": jdb_cc["trades_executed"],
        },
        "combined_linear_barbell": {
            "initial_capital": round(bcfg.total_account, 2),
            "final_equity": round(comb_final, 2),
            "total_return_pct": round(((comb_final / bcfg.total_account) - 1.0) * 100.0, 2),
            "cagr_pct": round(comb_cagr, 2),
            "yearly_max_drawdown_pct": round(max_yr_dd, 2),
            "yearly_correlation": round(_pearson(jdb_vec, tf_vec), 2),
            "green_years": f"{green_years}/{len(common_years)}",
        },
        "yearly_table": yearly_table,
    }


def run_barbell_advisor(
    jdb_bars_w: dict[str, list[Bar]],
    jdb_bars_m: dict[str, list[Bar]],
    cat_map: dict[str, str],
    tf_data_map: Mapping[str, tuple[list[Bar], dict[dt.date, float], Mapping[str, Any]]],
    bcfg: BarbellConfig | None = None,
    include_backtest: bool = True,
    positions: list[Position] | None = None,
) -> dict[str, Any]:
    bcfg = bcfg or BarbellConfig()
    if not bcfg.allow_large_barbell and bcfg.total_account > bcfg.max_barbell_account_usd:
        raise ValueError(
            f"Barbell (TimeFlies + JDB) is restricted to small accounts (<= ${bcfg.max_barbell_account_usd:,.0f}). "
            f"For a ${bcfg.total_account:,.0f} account, run pure JDB (`python run.py plan --profile jdb_original_200k` or "
            f"`python run.py jdb --account {int(bcfg.total_account)} --instrument jdb_original`), or pass --force-barbell to override."
        )
    if bcfg.timeflies_capital >= bcfg.total_account:
        raise ValueError("timeflies_capital must be strictly less than total_account.")

    # 1. Run TimeFlies Advisor: $timeflies_capital cash sleeve deploying ~$timeflies_target_bp Buying Power
    tf_acfg = TimeFliesAdvisorConfig(
        account_size=bcfg.timeflies_capital,
        max_utilization_pct=1.0,
        target_buying_power_usd=bcfg.timeflies_target_bp,
        profit_target_pct=bcfg.tf_profit_target_pct,
        stop_loss_pct=bcfg.tf_stop_loss_pct,
        exit_dte=bcfg.tf_exit_dte,
        years_backtest=bcfg.years_timeflies,
    )
    tf_report = run_timeflies_advisor(tf_data_map, tf_acfg, include_backtest=include_backtest)

    # Pick highest-scoring TimeFlies candidate fitting BOTH the $3k cash sleeve AND ~$1k target Buying Power
    tf_fitting = [c for c in tf_report["candidates"] if c["ticket"]["fits_30pct_guardrail"]]
    tf_selected = next(
        (c for c in tf_fitting if c["verdict"] in ("ENTER_PRIMARY", "ENTER_ALTERNATIVE")),
        tf_fitting[0] if tf_fitting else (tf_report["candidates"][0] if tf_report["candidates"] else None),
    )

    # 2. Run JDB Advisor strictly sized to the REMAINING capital (bcfg.jdb_capital)
    jdb_acfg = AdvisorConfig(
        account_size=bcfg.jdb_capital,
        risk_per_trade=bcfg.jdb_risk_pct_of_sleeve,
        min_rr=bcfg.jdb_min_rr,
        max_per_category=bcfg.jdb_max_per_category,
        short_regime_ticker=bcfg.jdb_short_regime_ticker,
        short_regime_ma=bcfg.jdb_short_regime_ma,
        instrument_mode=bcfg.jdb_instrument,
        eu_options_only=(bcfg.jdb_instrument != "jdb_original"),
        spread_maturity_years=max(30, bcfg.jdb_spread_dte) / 365.0,
    )
    jdb_report = run_advisor(jdb_bars_w, jdb_bars_m, cat_map, jdb_acfg, include_backtest=include_backtest)

    # 3. Combined Barbell Historical Backtest (exact $tf_cap + $jdb_cap split)
    barbell_bt: dict[str, Any] | None = None
    if include_backtest and tf_selected is not None:
        bt_sym = tf_selected["symbol"]
        if bt_sym in tf_data_map:
            tb, tiv, tprof = tf_data_map[bt_sym]
            barbell_bt = run_combined_barbell_backtest(jdb_bars_w, cat_map, tb, tiv, tprof, bt_sym, bcfg)

    # 4. Unified Risk Budget Summary (explicit Cash Sleeve vs Deployed Buying Power)
    tf_alloc_usd = bcfg.timeflies_capital
    tf_deployed_bp_usd = tf_selected["ticket"]["deployed_buying_power_usd"] if tf_selected else 0.0
    tf_cash_buffer_usd = max(0.0, tf_alloc_usd - tf_deployed_bp_usd)
    tf_stop_usd = abs(tf_selected["ticket"]["stop_loss_usd"]) if tf_selected else 0.0
    tf_tp_usd = tf_selected["ticket"]["profit_target_usd"] if tf_selected else 0.0
    jdb_1r_usd = bcfg.jdb_capital * bcfg.jdb_risk_pct_of_sleeve
    jdb_max_open_risk_usd = bcfg.jdb_capital * 0.10
    combined_max_weekly_risk_usd = tf_stop_usd + jdb_max_open_risk_usd

    # 5. Live Open-Position Ledger Integration (deduct used risk & flag held tickers / saturated sectors)
    pos_summary = summarize_open_positions(
        positions or [],
        tf_sleeve_usd=bcfg.timeflies_capital,
        tf_target_bp_usd=bcfg.timeflies_target_bp,
        jdb_max_open_risk_usd=jdb_max_open_risk_usd,
        jdb_max_per_category=bcfg.jdb_max_per_category,
    )
    open_syms = set(pos_summary["jdb_open_symbols"])
    sat_cats = set(pos_summary["jdb_saturated_categories"])
    for bucket in ("tier1_actionable_picks", "tier2_armed_limit_picks", "possible_setups_now"):
        for item in jdb_report.get(bucket, []):
            flags: list[str] = []
            if item["ticker"].upper() in open_syms:
                flags.append("ALREADY_HELD")
            if item.get("category") in sat_cats:
                flags.append(f"SECTOR_FULL({pos_summary['jdb_category_counts'][item['category']]}/{bcfg.jdb_max_per_category})")
            item["portfolio_flags"] = flags

    as_of = jdb_report["macro_regime"]["as_of"] or tf_report["as_of"]
    macro = jdb_report["macro_regime"]
    tf_posture = (
        f"ACTIVE on `{tf_selected['symbol']}` ({tf_selected['verdict']}, IV `{tf_selected['atm_iv_pct']:.1f}%`, VRP `{tf_selected['vrp_pts']:+.1f}`, BP `~${tf_deployed_bp_usd:,.0f}` inside `${tf_alloc_usd:,.0f}` cash sleeve)"
        if tf_selected and tf_selected["verdict"] in ("ENTER_PRIMARY", "ENTER_ALTERNATIVE")
        else (
            f"STAND DOWN on `{tf_selected['symbol']}` ({tf_selected['verdict']}, VRP `{tf_selected['vrp_pts']:+.1f}` < 0 — Hard Guard: DO NOT ENTER)"
            if tf_selected and tf_selected["verdict"] == "STAND_DOWN_NEG_VRP"
            else "STAND DOWN / CAUTION on TimeFlies"
        )
    )

    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "as_of": as_of,
        "capital_allocation": {
            "total_account_usd": round(bcfg.total_account, 2),
            "account_tier": (
                "SMALL ($10k-$35k: prioritize EU vertical spreads; use MES/M2K only when 1x stop <= 1R)"
                if bcfg.total_account < 35_000
                else (
                    "MEDIUM ($35k-$150k: 1-5x MES/MNQ/M2K futures on indices + EU spreads on single stocks)"
                    if bcfg.total_account < 150_000
                    else "LARGE ($150k+: Full ES/NQ + Micro remainder + 2/3 Cake Futures & 1/3 Cherry Options)"
                )
            ),
            "jdb_instrument_mode": bcfg.jdb_instrument,
            "timeflies_sleeve_usd": round(bcfg.timeflies_capital, 2),
            "timeflies_sleeve_pct": round(bcfg.timeflies_capital / bcfg.total_account * 100.0, 1),
            "timeflies_target_bp_usd": round(bcfg.timeflies_target_bp, 2),
            "tf_deployed_bp_usd": round(tf_deployed_bp_usd, 2),
            "tf_cash_buffer_usd": round(tf_cash_buffer_usd, 2),
            "jdb_sleeve_usd": round(bcfg.jdb_capital, 2),
            "jdb_sleeve_pct": round(bcfg.jdb_capital / bcfg.total_account * 100.0, 1),
            "tf_selected_symbol": tf_selected["symbol"] if tf_selected else None,
            "tf_active_alloc_usd": round(tf_alloc_usd, 2),
            "tf_weekly_target_usd": round(tf_tp_usd, 2),
            "tf_weekly_hard_stop_usd": round(tf_stop_usd, 2),
            "jdb_1r_usd": round(jdb_1r_usd, 2),
            "jdb_1r_pct_of_total": round(jdb_1r_usd / bcfg.total_account * 100.0, 2),
            "jdb_max_open_risk_usd": round(jdb_max_open_risk_usd, 2),
            "combined_max_risk_usd": round(combined_max_weekly_risk_usd, 2),
            "combined_max_risk_pct_of_total": round(combined_max_weekly_risk_usd / bcfg.total_account * 100.0, 1),
        },
        "combined_posture": {
            "jdb_macro_verdict": macro["regime_verdict"],
            "timeflies_vol_verdict": tf_posture,
            "breadth_above_ema20_pct": macro["pct_above_weekly_ema20"],
            "breadth_above_ma200_pct": macro["pct_above_weekly_ma200"],
            "semis_below_ema20": macro["semis_below_weekly_ema20"],
        },
        "active_positions": pos_summary,
        "barbell_backtest": barbell_bt,
        "sleeve1_timeflies": {
            "selected_candidate": tf_selected,
            "all_candidates": tf_report["candidates"],
        },
        "sleeve2_jdb": {
            "macro_regime": macro,
            "tier1_actionable_picks": jdb_report["tier1_actionable_picks"],
            "tier2_armed_limit_picks": jdb_report["tier2_armed_limit_picks"],
            "possible_setups_now": jdb_report["possible_setups_now"],
            "tier3_early_radar": jdb_report["tier3_early_radar"],
        },
    }


def _render_allocation_and_posture_section(
    report: Mapping[str, Any],
    inst_mode: Literal["auto", "options", "mes", "emini", "both", "jdb_original"],
) -> list[str]:
    cap = report["capital_allocation"]
    pos = report["combined_posture"]
    bt = report["barbell_backtest"]
    jdb_role_label = {
        "auto": "Auto-Selected Best Vehicle (CME Futures / EU Spreads / Cake+Cherry)",
        "options": "EU Vertical Option Spreads",
        "mes": "CME Micro Futures (`MES`/`MNQ`/`M2K` -> Opts Fallback)",
        "emini": "CME E-Mini Futures (`ES`/`NQ`/`RTY` -> Micro/Opts Fallback)",
        "both": "EU Options Spreads + CME Micro Futures (`MES`/`MNQ`/`M2K`)",
        "jdb_original": "Original JDB Cake (2/3 Shares) + Cherry (1/3 K1/K2/K3 Ladder)",
    }.get(inst_mode, "EU Options Spreads + CME Futures")

    lines: list[str] = [
        f"# Unified EU Options Barbell Action Plan — `{report['as_of']}`",
        "",
        f"*Generated: `{report['generated_at']}` | Total Account: `${cap['total_account_usd']:,.0f}` = **`${cap['timeflies_sleeve_usd']:,.0f}` (`{cap['timeflies_sleeve_pct']:.0f}%`) Simon Black TimeFlies Cash Sleeve** (`~${cap['tf_deployed_bp_usd']:,.0f}` deployed Buying Power + `~${cap['tf_cash_buffer_usd']:,.0f}` cash buffer) + **`${cap['jdb_sleeve_usd']:,.0f}` (`{cap['jdb_sleeve_pct']:.0f}%`) JDB Sleeve (`{inst_mode.upper()}` mode)***",
        "",
        f"> **Account-Tier Execution Guidance:** {cap['account_tier']}",
        "",
        "## 1. Capital Split & Unified Risk Budget",
        "",
        "| Sleeve | Strategy Role | Cash Sleeve Reserved | Deployed Buying Power | Cash Buffer | Risk / Stop | Target / Payoff | Max Sleeve Risk |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        f"| **Sleeve 1** | **Simon Black TimeFlies (`{cap['tf_selected_symbol']}`)** — Weekly Theta | **`${cap['timeflies_sleeve_usd']:,.0f}`** (`{cap['timeflies_sleeve_pct']:.0f}%`) | **`~${cap['tf_deployed_bp_usd']:,.0f}`** (`{cap['tf_deployed_bp_usd']/cap['total_account_usd']*100:.1f}%` acct) | `${cap['tf_cash_buffer_usd']:,.0f}` | `-${cap['tf_weekly_hard_stop_usd']:,.0f}` (`-18%` BP) | `+${cap['tf_weekly_target_usd']:,.0f}` (`+10%` BP/wk) | `${cap['tf_weekly_hard_stop_usd']:,.0f}` (`{cap['tf_weekly_hard_stop_usd']/cap['total_account_usd']*100:.1f}%` acct) |",
        f"| **Sleeve 2** | **JDB (`@JDB_trading`)** — {jdb_role_label} | **`${cap['jdb_sleeve_usd']:,.0f}`** (`{cap['jdb_sleeve_pct']:.0f}%`) | up to `${cap['jdb_max_open_risk_usd']:,.0f}` | `${cap['jdb_sleeve_usd'] - cap['jdb_max_open_risk_usd']:,.0f}` | `1R = ${cap['jdb_1r_usd']:,.0f}` (`{cap['jdb_1r_pct_of_total']:.2f}%` acct) | `>=5x` Linear / `3x–9x` Spreads | `${cap['jdb_max_open_risk_usd']:,.0f}` (`10%` sleeve) |",
        f"| **TOTAL** | **Combined EU Barbell (No Short Stock)** | **`${cap['total_account_usd']:,.0f}`** (`100%`) | `~${cap['tf_deployed_bp_usd'] + cap['jdb_max_open_risk_usd']:,.0f}` max | `~${cap['total_account_usd'] - cap['tf_deployed_bp_usd'] - cap['jdb_max_open_risk_usd']:,.0f}` | — | Uncorrelated | **`${cap['combined_max_risk_usd']:,.0f}`** (`{cap['combined_max_risk_pct_of_total']:.1f}%` acct) |",
    ]

    act = report.get("active_positions") or {}
    if act.get("open_count", 0) > 0:
        sat_str = ", ".join(act["jdb_saturated_categories"]) if act["jdb_saturated_categories"] else "None"
        lines.extend([
            "",
            f"### 1B. Live Open Positions & Remaining Capacity (`{act['open_count']}` open | JDB Status: **`{act['jdb_capacity_status']}`**)",
            "",
            f"- **TimeFlies Open:** `{act['tf_open_count']}` position(s) using **`${act['tf_used_bp_usd']:,.0f}` BP** (Remaining BP target: `${act['tf_remaining_bp_usd']:,.0f}`, Remaining cash sleeve: `${act['tf_remaining_cash_usd']:,.0f}`)",
            f"- **JDB Open:** `{act['jdb_open_count']}` position(s) using **`${act['jdb_used_risk_usd']:,.0f}` risk** (Remaining JDB open-risk capacity: **`${act['jdb_remaining_risk_usd']:,.0f}`** | Saturated categories: `{sat_str}`)",
            "",
            "| ID | Sleeve | Symbol | Category | Instrument | Dir | Qty | Buying Power | Risk | Entry Date | Notes |",
            "| :--- | :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |",
        ])
        for op in act["open_positions"]:
            lines.append(
                f"| `{op['id']}` | `{op['sleeve'].upper()}` | **`{op['symbol']}`** | {op['category']} | `{op['instrument']}` | "
                f"`{op['direction'].upper()}` | `{op['qty']}` | `${op['buying_power_usd']:,.0f}` | `${op['risk_usd']:,.0f}` | `{op['entry_date']}` | {op['notes']} |"
            )

    lines.extend([
        "",
        "## 2. Combined Macro Trend & Volatility Posture",
        "",
        f"- **Sleeve 1 (TimeFlies Vol Posture):** {pos['timeflies_vol_verdict']}",
        f"- **Sleeve 2 (JDB Trend Posture):** {pos['jdb_macro_verdict']}",
        f"- **50-Ticker Breadth:** `{pos['breadth_above_ema20_pct']}%` > Weekly `EMA20` | `{pos['breadth_above_ma200_pct']}%` > Weekly `MA200` | Semiconductors < Weekly `EMA20`: `{pos['semis_below_ema20']}`",
    ])

    if bt:
        cb = bt["combined_linear_barbell"]
        tfs = bt["tf_summary"]
        jdbl = bt["jdb_linear_summary"]
        lines.extend([
            "",
            f"## 3. Historical Barbell Context (`2015–2026`, Exact `${cap['timeflies_sleeve_usd']:,.0f}` `{bt['tf_symbol']}` + `${cap['jdb_sleeve_usd']:,.0f}` JDB)",
            "",
            "| Component | Start Capital | 12y Net PnL | Win Rate | Profit Factor | Notes |",
            "| :--- | :---: | :---: | :---: | :---: | :--- |",
            f"| **Sleeve 1: `{bt['tf_symbol']}` TimeFlies (`{bt['tf_lots']}x` lot, IV-capped)** | `${bt['tf_sleeve_capital']:,.0f}` | `${tfs['net_pnl']:+,.0f}` | `{tfs['win_rate_pct']:.1f}%` | `{tfs['profit_factor']}` | `{tfs['trades']}` weekly cycles, AvgROC `{tfs['avg_roc_pct']:+.2f}%` |",
            f"| **Sleeve 2: JDB Linear (`MaxCat=2`, `QQQ<EMA20`)** | `${bt['jdb_sleeve_capital']:,.0f}` | `${jdbl['net_pnl']:+,.0f}` | `{jdbl['win_rate_pct']:.1f}%` | `{jdbl['profit_factor']}` | `{jdbl['trades']}` trades, AvgR `{jdbl['avg_r']:+.2f}R`, DD `{jdbl['max_drawdown_pct']:.1f}%` |",
            f"| **COMBINED BARBELL** | **`${cb['initial_capital']:,.0f}`** | **`${cb['final_equity']-cb['initial_capital']:+,.0f}`** (`{cb['total_return_pct']:+.1f}%`) | — | — | **CAGR `{cb['cagr_pct']:+.2f}%`** · **Yearly Corr `{cb['yearly_correlation']:+.2f}`** · **Green Years `{cb['green_years']}`** · Yearly Max DD `{cb['yearly_max_drawdown_pct']:.1f}%` |",
        ])
    return lines


def _render_timeflies_sleeve_section(cap: Mapping[str, Any], s1: Mapping[str, Any]) -> list[str]:
    lines: list[str] = [
        "",
        f"## 4. Sleeve 1 (`${cap['timeflies_sleeve_usd']:,.0f}` Cash Sleeve → `~${cap['timeflies_target_bp_usd']:,.0f}` Target Buying Power) — Simon Black TimeFlies",
        "",
        f"| Score | Verdict | Symbol | Fits `~${cap['timeflies_target_bp_usd']:,.0f}` BP / `${cap['timeflies_sleeve_usd']:,.0f}` Sleeve? | Spot | ATM IV (Cap) | VRP | Lots / Deployed BP | Cash Buffer |",
        "| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for c in s1["all_candidates"]:
        t = c["ticket"]
        fits = "YES" if t["fits_30pct_guardrail"] else f"NO (1-lot BP `${t['bpr_per_lot_usd']:,.0f}`)"
        lines.append(
            f"| **{c['score']}** | `{c['verdict']}` | **`{c['symbol']}`** | {fits} | `{c['spot']}` | "
            f"`{c['atm_iv_pct']:.1f}%` (`<={c['max_iv_cap_pct']:.0f}%`) | `{c['vrp_pts']:+.1f}` | "
            f"`{t['recommended_lots']}x` (`~${t['deployed_buying_power_usd']:,.0f}` BP) | `${t['cash_buffer_usd']:,.0f}` |"
        )

    sel = s1["selected_candidate"]
    if not sel:
        return lines

    t = sel["ticket"]
    g = t["initial_greeks_per_lot"]
    be = t["est_2dte_breakevens"]
    ca = t["combo_a_put_diagonal"]
    cb = t["combo_b_call_bwb"]
    if sel["symbol"] == "^RUT":
        eu_note = "On `^RUT`, prefer `10`-pt round strikes (`2570`/`2580`) and uniform PM-settled `RUTW` contracts on 3rd-Friday OPEX; walk mid-price combo limit orders during U.S. regular hours (`15:30–22:00 CET`)."
    elif sel["symbol"] == "XSP":
        eu_note = "`XSP` (Mini-SPX) is cash-settled European-style (no assignment, no PRIIPs block) and keeps BP strictly `<= $1,000` inside your `$3,000` cash sleeve (`$2,377` buffer); use tight mid-price combo limits (`<= $4`/side) or pass `--timeflies-bp 1700` to run `1x ^RUT` inside the same `$3,000` cash sleeve."
    else:
        eu_note = f"Enter `{sel['symbol']}` via mid-price combo limit orders during U.S. regular hours (`15:30–22:00 CET`) and verify all legs share uniform PM-settled weekly expirations."

    tp_sleeve_pct = (t["profit_target_usd"] / cap["timeflies_sleeve_usd"] * 100.0) if cap["timeflies_sleeve_usd"] > 0 else 0.0
    sl_acct_pct = (abs(t["stop_loss_usd"]) / cap["total_account_usd"] * 100.0) if cap["total_account_usd"] > 0 else 0.0
    lines.extend([
        "",
        f"### Active TimeFlies Ticket: **`{sel['symbol']}`** (`{sel['verdict']}`, `{t['recommended_lots']}x` lot → `~${t['deployed_buying_power_usd']:,.0f}` Buying Power backed by `${cap['timeflies_sleeve_usd']:,.0f}` cash sleeve)",
        "",
        f"- **Expirations:** Front **`{t['front_expiry']}`** (`{t['front_dte']} DTE`) | Back **`{t['back_expiry']}`** (`{t['back_dte']} DTE`; use holiday-adjusted Thursday `Dec 24` if Friday is a holiday!) | **Hard Exit:** **`{t['hard_exit_date']}`** (`2 DTE`)",
        f"- **Buying Power & Targets:** Deployed BP **`~${t['deployed_buying_power_usd']:,.0f}`** (`${t['cash_buffer_usd']:,.0f}` cash buffer held for adjustments) | Profit Target **`+${t['profit_target_usd']:,.0f}`** (`+10%` of BP / `+{tp_sleeve_pct:.1f}%` of `${cap['timeflies_sleeve_usd']:,.0f}` sleeve) | Hard Stop **`-${abs(t['stop_loss_usd']):,.0f}`** (`-18%` of BP / `-{sl_acct_pct:.2f}%` of total account)",
        f"- **Combo A (Put Diagonal):** `{ca['legs']}` — Est Mid `~${ca['est_mid_per_share']}` **{ca['side']}**",
        f"- **Combo B (Call BWB):** `{cb['legs']}` — Est Mid `~${cb['est_mid_per_share']}` **{cb['side']}**",
        f"- **Net Entry & Greeks:** `~${t['net_debit_per_lot_usd']:+,.0f}`/lot | `Delta {g['delta']:+.1f}` · `Theta +${g['theta_per_day_usd']:.1f}/day` · `Vega +${g['vega_per_1pct_iv_usd']:.1f}/1%IV` | **2-DTE Breakevens:** `{be['downside']}` (`{be['downside_pct']}%`) to `{be['upside']}` (`+{be['upside_pct']}%`)",
        f"- **EU Execution Note (Validation 5):** {eu_note}",
        "",
        "| Spot Move | Spot @ 2 DTE | Assumed IV | Est Net PnL / Lot | Est ROC |",
        "| :---: | :---: | :---: | :---: | :---: |",
    ])
    for row in t["payoff_curve_2dte"]:
        lines.append(
            f"| `{row['move_pct']:+.1f}%` | `{row['spot_at_2dte']}` | `{row['assumed_iv_pct']:.1f}%` | `${row['est_pnl_per_lot_usd']:+,.0f}` | `{row['est_roc_pct']:+.1f}%` |"
        )
    return lines


def _render_jdb_sleeve_section(
    cap: Mapping[str, Any],
    s2: Mapping[str, Any],
    inst_mode: Literal["auto", "options", "mes", "emini", "both", "jdb_original"],
) -> list[str]:
    inst_col_name = {
        "auto": "Auto-Selected Best Vehicle",
        "options": "EU Vertical Spread (`~180d`)",
        "mes": "CME Micro Futures (`MES`/`MNQ`/`M2K` -> Opts Fallback)",
        "emini": "CME E-Mini Futures (`ES`/`NQ`/`RTY` -> Micro/Opts Fallback)",
        "both": "EU Options Spread / CME Micro Futures (`MES`/`MNQ`/`M2K`)",
        "jdb_original": "Original JDB Cake (2/3 Shares) + Cherry (1/3 K1/K2/K3 Ladder)",
    }.get(inst_mode, "EU Options Spread / CME Futures")

    lines: list[str] = [
        "",
        f"## 5. Sleeve 2 (`${cap['jdb_sleeve_usd']:,.0f}`, `1R = ${cap['jdb_1r_usd']:,.0f}`, Mode: `{inst_mode.upper()}`) — JDB Execution Plan",
        "",
        "### 5A. Tier 1 — Actionable Now",
        "",
    ]
    t1 = s2["tier1_actionable_picks"]
    if not t1:
        lines.append("_No freshly triggered JDB setups right now._")
    else:
        lines.extend([
            f"| Score | Ticker | TF | Setup | Close (vs Entry) | Stop | Target | Live R/R | {inst_col_name} | Est R/R & Sizing (`1R`) |",
            "| :---: | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :--- | :--- |",
        ])
        for p in t1:
            col_inst, col_sz = format_execution_cell(p, inst_mode)
            flag_str = (" " + " ".join(f"**`[{fl}]`**" for fl in p.get("portfolio_flags", []))) if p.get("portfolio_flags") else ""
            lines.append(
                f"| **{p['score']}** | **`{p['ticker']}`**{flag_str} | `{p['timeframe']}` | `{p['component']}` ({p['direction'].upper()}) | "
                f"`{p['last_close']}` (`{p['pct_from_entry']:+.1f}%`) | `{p['stop']}` | `{p['target']}` | **`{p['live_rr_at_close']}x`** | {col_inst} | {col_sz} |"
            )

    lines.extend(["", "### 5B. Tier 2 — Top Armed C2 50% Limit Shorts (Trigger on Bounce)", ""])
    t2 = s2["tier2_armed_limit_picks"]
    if not t2:
        lines.append("_No armed C2 setups pass >=5x R/R right now._")
    else:
        lines.extend([
            f"| Score | Ticker | Category | Close → 50% Limit (Bounce) | SL @ 69.44% | Target MA200 | Exp R/R | {inst_col_name} | Est R/R & Sizing (`1R`) |",
            "| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :--- | :--- |",
        ])
        for p in t2:
            col_inst, col_sz = format_execution_cell(p, inst_mode)
            flag_str = (" " + " ".join(f"**`[{fl}]`**" for fl in p.get("portfolio_flags", []))) if p.get("portfolio_flags") else ""
            lines.append(
                f"| **{p['score']}** | **`{p['ticker']}`**{flag_str} | {p['category']} | `{p['last_close']}` → **`{p['limit_entry_50']}`** (`+{p['bounce_needed_pct']:.1f}%`) | "
                f"`{p['stop_70']}` | `{p['target_ma200']}` | **`{p['expected_rr']}x`** | {col_inst} | {col_sz} |"
            )

    lines.extend(["", "### 5C. Possible Setups Right Now (Developing / Near-Trigger)", ""])
    poss = s2["possible_setups_now"]
    if not poss:
        lines.append("_No developing setups right now._")
    else:
        lines.extend([
            f"| Status | Ticker | TF | Setup | Close | Trigger (Dist) | Linear R/R | {inst_col_name} | Est R/R & Sizing | What to Wait For |",
            "| :--- | :--- | :---: | :--- | :---: | :---: | :---: | :--- | :--- | :--- |",
        ])
        for p in poss[:16]:
            col_inst, col_sz = format_execution_cell(p, inst_mode)
            lines.append(
                f"| `{p['status']}` | **`{p['ticker']}`** | `{p['timeframe']}` | `{p['setup_type']}` ({p['direction'].upper()}) | "
                f"`{p['last_close']}` | `{p['trigger_level']}` (`{p['distance_pct']:+.1f}%`) | `{p['est_rr']}x` | {col_inst} | {col_sz} | {p['what_to_wait_for']} |"
            )
    return lines


def _render_barbell_cadence_section(cap: Mapping[str, Any], inst_mode: str) -> list[str]:
    return [
        "",
        "## 6. Unified Weekly Execution Cadence (EU Trader)",
        "",
        f"1. **Thursday Late Session (`20:00–21:45 CET`) — Sleeve 1 (TimeFlies):** Check `RVX <= 30%`, verify the 5-leg curve in OptionStrat/IBKR, and enter Combo A + Combo B as mid-price limit orders (`~${cap['tf_deployed_bp_usd']:,.0f}` BP inside `${cap['timeflies_sleeve_usd']:,.0f}` cash sleeve). Set `+10%` TP, `-18%` SL alert, and Wednesday `2 DTE` exit alarm.",
        f"2. **Friday Close / Monday Open — Sleeve 2 (JDB `{inst_mode.upper()}` mode):** Refresh via `python run.py barbell --refresh-cache`, execute any clean Tier 1 setups fitting `1R = ${cap['jdb_1r_usd']:,.0f}` (use CME Micro Futures `MES`/`MNQ`/`M2K`/`MGC` only when `1x` micro stop `<= 1R` and margin `<= 30%` sleeve; otherwise use EU Vertical Option Spreads), and place resting alerts/limits at Tier 2 `50% Limit` levels.",
        "3. **Before Every JDB Order:** For options, verify live broker Bid/Ask with `python run.py options-check --mode spread --fill ask` (never pay >5% half-spread). For CME Micro/E-Mini futures (`MES`/`ES`, `MNQ`/`NQ`, `M2K`/`RTY`, `MGC`), always attach a hard GTC stop-loss order at the `69.44%` invalidation level.",
        f"4. **Portfolio Risk Guardrails:** Never exceed `Max 2/Category` on JDB, keep JDB open risk `<= ${cap['jdb_max_open_risk_usd']:,.0f}` (`10%` of JDB sleeve), and keep TimeFlies cash sleeve strictly capped at `${cap['timeflies_sleeve_usd']:,.0f}`.",
    ]


def render_markdown_report(report: Mapping[str, Any]) -> str:
    cap = report["capital_allocation"]
    inst_mode: Literal["auto", "options", "mes", "emini", "both", "jdb_original"] = cap.get("jdb_instrument_mode", "both")
    lines: list[str] = []
    lines.extend(_render_allocation_and_posture_section(report, inst_mode))
    lines.extend(_render_timeflies_sleeve_section(cap, report["sleeve1_timeflies"]))
    lines.extend(_render_jdb_sleeve_section(cap, report["sleeve2_jdb"], inst_mode))
    lines.extend(_render_barbell_cadence_section(cap, inst_mode))
    return "\n".join(lines) + "\n"


def print_terminal_summary(report: Mapping[str, Any]) -> None:
    cap = report["capital_allocation"]
    pos = report["combined_posture"]
    bt = report["barbell_backtest"]
    s1 = report["sleeve1_timeflies"]
    s2 = report["sleeve2_jdb"]

    print(f"\n==================== UNIFIED EU BARBELL ADVISOR ({report['as_of']}) ====================")
    print(f"Capital Split : Total=${cap['total_account_usd']:,.0f} -> TimeFlies Cash Sleeve=${cap['timeflies_sleeve_usd']:,.0f} (Deployed BP~${cap['tf_deployed_bp_usd']:,.0f} + Buffer=${cap['tf_cash_buffer_usd']:,.0f}) | JDB=${cap['jdb_sleeve_usd']:,.0f} (1R=${cap['jdb_1r_usd']:,.0f})")
    print(f"Risk Budget   : TF Stop=-${cap['tf_weekly_hard_stop_usd']:,.0f} (-18% BP) | JDB Max Open=${cap['jdb_max_open_risk_usd']:,.0f} | Combined Max=${cap['combined_max_risk_usd']:,.0f} ({cap['combined_max_risk_pct_of_total']:.1f}%)")
    act = report.get("active_positions") or {}
    if act.get("open_count", 0) > 0:
        print(
            f"Live Positions: {act['open_count']} open -> TF Used BP=${act['tf_used_bp_usd']:,.0f} (Rem BP=${act['tf_remaining_bp_usd']:,.0f}) | "
            f"JDB Used Risk=${act['jdb_used_risk_usd']:,.0f} (Rem=${act['jdb_remaining_risk_usd']:,.0f}, {act['jdb_capacity_status']})"
        )
    print(f"Posture       : TF -> {pos['timeflies_vol_verdict']}")
    print(f"              : JDB -> {pos['jdb_macro_verdict']}")

    if bt:
        cb = bt["combined_linear_barbell"]
        print(
            f"\n12y Combined Barbell ({bt['tf_symbol']} ${bt['tf_sleeve_capital']:,.0f} + JDB ${bt['jdb_sleeve_capital']:,.0f}): "
            f"${cb['initial_capital']:,.0f} -> ${cb['final_equity']:,.0f} ({cb['total_return_pct']:+.1f}% | CAGR {cb['cagr_pct']:+.2f}% | "
            f"Corr {cb['yearly_correlation']:+.2f} | Green {cb['green_years']})"
        )

    sel = s1["selected_candidate"]
    if sel:
        t = sel["ticket"]
        print(f"\n[SLEEVE 1 — TIMEFLIES ${cap['timeflies_sleeve_usd']:,.0f} CASH -> ~${t['deployed_buying_power_usd']:,.0f} BP] {sel['symbol']} ({sel['verdict']}, {t['recommended_lots']}x lot, Front={t['front_expiry']} / Back={t['back_expiry']})")
        print(f"  Combo A: {t['combo_a_put_diagonal']['legs']} (~${t['combo_a_put_diagonal']['est_mid_per_share']} {t['combo_a_put_diagonal']['side']})")
        print(f"  Combo B: {t['combo_b_call_bwb']['legs']} (~${t['combo_b_call_bwb']['est_mid_per_share']} {t['combo_b_call_bwb']['side']})")
        print(f"  Targets: TP=+${t['profit_target_usd']:,.0f} (+10% BP) | SL=${t['stop_loss_usd']:,.0f} (-18% BP) | Buffer=${t['cash_buffer_usd']:,.0f} | Hard Exit={t['hard_exit_date']} (2 DTE)")

    inst_mode = cap.get("jdb_instrument_mode", "both")
    print(f"\n[SLEEVE 2 — JDB ${cap['jdb_sleeve_usd']:,.0f}, 1R=${cap['jdb_1r_usd']:,.0f}, Mode={inst_mode.upper()}]")
    print(f"  Account Tier: {cap['account_tier']}")
    def _fmt_term_exec(p: Mapping[str, Any]) -> str:
        if inst_mode == "jdb_original":
            return p.get("jdb_original_proposal", {}).get("summary", "N/A")
        sp = p.get("option_spread", {})
        fp = p.get("futures_proposal", {})
        if inst_mode == "mes" and fp.get("supported"):
            return fp["summary"]
        if inst_mode == "both" and fp.get("supported"):
            return f"Opts: {sp.get('legs_label','')} ({sp.get('est_spread_rr')}x) | Fut: {fp['summary']}"
        return f"Opts: {sp.get('legs_label','')} ({sp.get('est_spread_rr')}x, {sp.get('sizing_note','')})"

    print(f"  Tier 1 Actionable ({len(s2['tier1_actionable_picks'])}):")
    for p in s2["tier1_actionable_picks"]:
        print(f"    [S{p['score']:2d}] {p['ticker']:<5} {p['timeframe']} {p['component']:<16} | {_fmt_term_exec(p)}")
    print(f"  Tier 2 Armed Limits ({len(s2['tier2_armed_limit_picks'])}):")
    for p in s2["tier2_armed_limit_picks"]:
        print(f"    [S{p['score']:2d}] {p['ticker']:<5} Limit50={p['limit_entry_50']:<6} (+{p['bounce_needed_pct']:.1f}%) | {_fmt_term_exec(p)}")
    print(f"  Possible Setups Right Now ({len(s2['possible_setups_now'])} total; top 6 shown):")
    for p in s2["possible_setups_now"][:6]:
        print(f"    [{p['status']:<24}] {p['ticker']:<5} {p['timeframe']} {p['setup_type']:<16} ({p['distance_pct']:+.1f}%) | {_fmt_term_exec(p)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Unified EU Barbell Advisor (Simon Black TimeFlies + JDB EU Spreads)")
    parser.add_argument("--demo", action="store_true", help="Run offline synthetic demo")
    parser.add_argument("--account", type=float, default=20_000.0, help="Total portfolio equity in USD (default: 20000)")
    parser.add_argument("--timeflies-capital", type=float, default=3_000.0, help="Cash sleeve reserved for Simon Black TimeFlies (default: 3000)")
    parser.add_argument("--timeflies-bp", type=float, default=1_000.0, help="Target deployed Buying Power per TimeFlies position inside cash sleeve (default: 1000)")
    parser.add_argument("--jdb-risk", type=float, default=0.03, help="JDB risk per trade as fraction of JDB sleeve (default: 0.03)")
    parser.add_argument("--jdb-instrument", choices=["auto", "options", "mes", "emini", "both", "jdb_original"], default="both", help="JDB execution instrument: auto, options, mes, emini, both, or jdb_original (2/3 Shares Cake + 1/3 K1/K2/K3 Ladder)")
    parser.add_argument("--force-barbell", action="store_true", help="Override small-account Barbell guardrail (> $35k accounts default to pure JDB)")
    parser.add_argument("--jdb-watchlist", type=Path, default=Path("config/watchlists/jdb_50.json"))
    parser.add_argument("--positions", type=Path, default=Path("data/positions.json"), help="Optional JSON ledger of live open positions")
    parser.add_argument("--tf-symbols", type=str, default=",".join(DEFAULT_CANDIDATES))
    parser.add_argument("--cache-dir", type=Path, default=Path("data/cache"))
    parser.add_argument("--refresh-cache", action="store_true")
    parser.add_argument("--skip-backtest", action="store_true")
    parser.add_argument("--md-out", type=Path, help="Optional path to save unified Markdown Action Plan")
    parser.add_argument("--json-out", type=Path, help="Optional path to save unified JSON Action Plan")
    args = parser.parse_args(argv)

    bcfg = BarbellConfig(
        total_account=args.account,
        timeflies_capital=args.timeflies_capital,
        timeflies_target_bp=args.timeflies_bp,
        jdb_risk_pct_of_sleeve=args.jdb_risk,
        jdb_instrument=args.jdb_instrument,
        allow_large_barbell=args.force_barbell,
    )

    if args.demo:
        jdb_w = generate_synthetic_multi_ticker_bars()
        jdb_m: dict[str, list[Bar]] = {}
        cat_map = {k: "Synthetic" for k in jdb_w}
        bcfg.jdb_short_regime_ticker = "LEADER_A"
        tb, tiv = generate_synthetic_rut_daily_bars(320)
        tf_map = {"^RUT": (tb, tiv, SYMBOL_PROFILES["^RUT"])}
    else:
        tickers, cat_map = load_watchlist_metadata(args.jdb_watchlist)
        if bcfg.jdb_short_regime_ticker not in tickers:
            tickers.append(bcfg.jdb_short_regime_ticker)
            cat_map[bcfg.jdb_short_regime_ticker] = "Regime_Ref"
        jdb_w, _ = fetch_watchlist_bars(tickers, "W", bcfg.years_weekly, args.cache_dir, args.refresh_cache, drop_incomplete=True)
        jdb_m, _ = fetch_watchlist_bars(tickers, "M", bcfg.years_monthly, args.cache_dir, args.refresh_cache, drop_incomplete=True)
        tf_map = {}
        for sym in [s.strip().upper() for s in args.tf_symbols.split(",") if s.strip()]:
            try:
                tf_map[sym] = load_symbol_and_vol_series(sym, years=bcfg.years_timeflies, cache_dir=args.cache_dir, refresh_cache=args.refresh_cache)
            except (OSError, ValueError, KeyError, RuntimeError) as exc:
                print(f"Warning: failed to load TF symbol {sym}: {exc}", file=sys.stderr)

    positions = load_positions(args.positions)
    report = run_barbell_advisor(
        jdb_w, jdb_m, cat_map, tf_map, bcfg, include_backtest=not args.skip_backtest, positions=positions
    )
    print_terminal_summary(report)

    if args.md_out:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(render_markdown_report(report), encoding="utf-8")
        print(f"\nSaved Unified Barbell Action Plan to {args.md_out}")
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"Saved Unified Barbell JSON to {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
