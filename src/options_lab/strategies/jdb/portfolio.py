"""
JDB (@JDB_trading) Multi-Ticker Portfolio Backtester & Live Watchlist Scanner.

Synchronizes higher-timeframe bars across JDB's ~50-ticker watchlist with:
  - Unified shared portfolio equity & compounding (no inflated sum-of-independent-accounts)
  - Portfolio-level risk controls (max concurrent active positions, max open portfolio risk %,
    deterministic R/R priority ranking when multiple crossroads trigger on the same bar)
  - Component filtering (e.g. --components C2 to isolate JDB's 50%-61.8% retracement engine)
  - Local CSV disk caching (data/cache/) for fast repeated parameter sweeps
  - Per-component & per-ticker attribution + latest-bar armed/active setups scanner (--scan-latest)

Usage:
  python -m options_lab.strategies.jdb.portfolio --demo --compare
  python -m options_lab.strategies.jdb.portfolio --watchlist config/watchlists/jdb_50.json --timeframe W --years 15 --compare
"""

from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import datetime as dt
import json
import statistics
import sys
import urllib.error
from pathlib import Path
from typing import Any, Literal

from options_lab.core.data import (
    Bar,
    bars_per_year_for_timeframe,
    load_or_fetch_yahoo_bars,
    resample_bars,
)
from options_lab.strategies.jdb.backtest import (
    Component2State,
    JDBBacktester,
    Signal,
    StrategyConfig,
    Trade,
    generate_jdb_synthetic_weekly_bars,
)


@dataclasses.dataclass
class PortfolioConfig:
    strategy: StrategyConfig = dataclasses.field(default_factory=StrategyConfig)
    max_concurrent_positions: int = 10      # Max simultaneous active linear (Cake) positions
    max_open_risk_pct: float = 0.10         # Max simultaneous active risk budget as % of equity (10R)
    max_per_ticker_direction: int = 1       # Max 1 active linear position per (ticker, direction)
    max_per_category: int = 0               # 0 = unlimited; >0 caps concurrent active positions per sector/category
    short_regime_ticker: str | None = None  # If set (e.g. "SOXX" or "QQQ"), only take shorts when below regime MA
    short_regime_ma: str = "EMA20"          # Regime MA ("EMA20", "SMA20", "EMA50", "SMA50")
    scan_lookback_bars: int = 4             # Recent bars to include in latest-setup scanner


VIRTUAL_GLOBAL_ALL_FILES: tuple[str, ...] = (
    "jdb_50.json",
    "eu_uk_leaders.json",
    "us_growth_leaders.json",
)


def load_watchlist_metadata(
    path: Path, observed_only: bool = False, categories: set[str] | None = None
) -> tuple[list[str], dict[str, str]]:
    """Load ticker symbols and category map from a JDB JSON watchlist or plain text file.

    Supports virtual ``global_all.json`` (dynamically composed from the 3 canonical packs
    in ``path.parent`` when no static ``global_all.json`` exists on disk).
    """
    if path.name == "global_all.json" and not path.exists():
        merged_syms: list[str] = []
        merged_cats: dict[str, str] = {}
        seen: set[str] = set()
        found_any = False
        for sub_name in VIRTUAL_GLOBAL_ALL_FILES:
            sub_path = path.parent / sub_name
            if not sub_path.exists():
                continue
            found_any = True
            sub_syms, sub_cats = load_watchlist_metadata(
                sub_path, observed_only=observed_only, categories=categories
            )
            for s in sub_syms:
                su = s.upper()
                if su not in seen:
                    seen.add(su)
                    merged_syms.append(s)
                    merged_cats[s] = sub_cats.get(s, "Uncategorized")
        if not found_any:
            raise FileNotFoundError(f"Virtual watchlist '{path}' has no component packs in {path.parent}")
        return merged_syms, merged_cats

    if path.suffix.lower() == ".json":
        payload = json.loads(path.read_text(encoding="utf-8"))
        entries = payload.get("tickers", [])
        symbols: list[str] = []
        cat_map: dict[str, str] = {}
        for item in entries:
            if isinstance(item, str):
                sym = item.strip()
                if sym:
                    symbols.append(sym)
                    cat_map[sym] = "Uncategorized"
                continue
            if observed_only and not item.get("observed_on_jdb_feed", False):
                continue
            cat = str(item.get("category", "Uncategorized")).strip()
            if categories and cat not in categories:
                continue
            sym = str(item.get("symbol", "")).strip()
            if sym:
                symbols.append(sym)
                cat_map[sym] = cat
        return symbols, cat_map
    symbols = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.strip().startswith("#")]
    return symbols, {s: "Uncategorized" for s in symbols}


def load_watchlist(path: Path, observed_only: bool = False, categories: set[str] | None = None) -> list[str]:
    """Load ticker symbols from a JDB JSON watchlist or plain newline-separated text file."""
    symbols, _ = load_watchlist_metadata(path, observed_only=observed_only, categories=categories)
    return symbols


def fetch_watchlist_bars(
    tickers: list[str],
    timeframe: Literal["D", "W", "M", "Q"],
    years: int = 15,
    cache_dir: Path | None = None,
    refresh_cache: bool = False,
    max_workers: int = 6,
    max_cache_age_hours: float | None = None,
    drop_incomplete: bool = False,
) -> tuple[dict[str, list[Bar]], dict[str, str]]:
    """Fetch/load daily bars for all tickers in parallel and resample to `timeframe`."""
    bars_by_ticker: dict[str, list[Bar]] = {}
    errors: dict[str, str] = {}

    def _load_one(sym: str) -> tuple[str, list[Bar] | None, str | None]:
        try:
            daily = load_or_fetch_yahoo_bars(
                sym, years=years, cache_dir=cache_dir, refresh_cache=refresh_cache, max_cache_age_hours=max_cache_age_hours
            )
            if not daily:
                return sym, None, "no bars returned"
            resampled = resample_bars(daily, timeframe, drop_incomplete=drop_incomplete)
            return sym, resampled, None
        except (urllib.error.URLError, KeyError, IndexError, ValueError, TimeoutError, OSError) as exc:
            return sym, None, str(exc)

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_load_one, sym) for sym in tickers]
        for fut in concurrent.futures.as_completed(futures):
            sym, data, err = fut.result()
            if err is not None or data is None:
                errors[sym] = err or "unknown error"
            else:
                bars_by_ticker[sym] = data

    # Preserve original watchlist ordering
    ordered = {sym: bars_by_ticker[sym] for sym in tickers if sym in bars_by_ticker}
    return ordered, errors


def generate_synthetic_multi_ticker_bars() -> dict[str, list[Bar]]:
    """Create 3 staggered deterministic synthetic tickers for offline portfolio tests & demo."""
    base = generate_jdb_synthetic_weekly_bars()
    out: dict[str, list[Bar]] = {"LEADER_A": base}

    # LEADER_B: lagged by 12 weeks and scaled 1.5x
    shifted_b: list[Bar] = []
    for b in base:
        shifted_b.append(
            Bar(b.date + dt.timedelta(days=7 * 12), b.open * 1.5, b.high * 1.5, b.low * 1.5, b.close * 1.5)
        )
    out["LEADER_B"] = shifted_b

    # LEADER_C: lagged by 26 weeks and scaled 0.8x
    shifted_c: list[Bar] = []
    for b in base:
        shifted_c.append(
            Bar(b.date + dt.timedelta(days=7 * 26), b.open * 0.8, b.high * 0.8, b.low * 0.8, b.close * 0.8)
        )
    out["LEADER_C"] = shifted_c
    return out


class JDBPortfolioBacktester:
    """Unified multi-ticker portfolio simulator sharing equity and risk budgets across tickers."""

    def __init__(
        self,
        bars_by_ticker: dict[str, list[Bar]],
        timeframe: Literal["D", "W", "M", "Q"] = "W",
        pcfg: PortfolioConfig | None = None,
        category_by_ticker: dict[str, str] | None = None,
    ):
        self.bars_by_ticker = {sym: bars for sym, bars in bars_by_ticker.items() if bars}
        self.timeframe = timeframe
        self.pcfg = pcfg or PortfolioConfig()
        self.cfg = self.pcfg.strategy
        self.category_by_ticker = category_by_ticker or {sym: "Uncategorized" for sym in self.bars_by_ticker}
        self.bars_per_year = bars_per_year_for_timeframe(timeframe)

        # Build per-ticker causal indicator engines & date->bar_idx lookup maps
        self.engines: dict[str, JDBBacktester] = {}
        self.date_index: dict[str, dict[dt.date, int]] = {}
        all_dates: set[dt.date] = set()
        for sym, bars in self.bars_by_ticker.items():
            self.engines[sym] = JDBBacktester(bars, timeframe=timeframe, cfg=self.cfg, ticker=sym)
            idx_map: dict[dt.date, int] = {}
            for i, b in enumerate(bars):
                idx_map[b.date] = i
                all_dates.add(b.date)
            self.date_index[sym] = idx_map
        self.timeline: list[dt.date] = sorted(all_dates)

    def _short_regime_allows(self, d: dt.date) -> bool:
        """Strictly causal macro/leader regime check: allow shorts only when regime ticker < regime MA."""
        reg_sym = self.pcfg.short_regime_ticker
        if not reg_sym:
            return True
        eng = self.engines.get(reg_sym)
        if eng is None:
            return True
        # Find latest bar on or before date `d`
        idx = self.date_index[reg_sym].get(d)
        if idx is None:
            prior = [i for i, b in enumerate(eng.bars) if b.date <= d]
            if not prior:
                return False
            idx = prior[-1]
        ma_series = eng.mas.get(self.pcfg.short_regime_ma)
        if ma_series is None or ma_series[idx] is None:
            return False
        ma_val = ma_series[idx]
        assert ma_val is not None
        return eng.closes[idx] < ma_val

    def run(self) -> dict[str, Any]:
        equity = self.cfg.initial_capital
        equity_curve: list[tuple[dt.date, float]] = []
        open_trades: list[Trade] = []
        closed_trades: list[Trade] = []
        all_signals: list[Signal] = []
        skipped_by_risk_cap = 0
        skipped_by_category_cap = 0
        skipped_by_short_regime = 0

        c2_states: dict[str, Component2State] = {sym: Component2State() for sym in self.engines}
        latest_bar_signals: list[dict[str, Any]] = []
        armed_c2_setups: list[dict[str, Any]] = []
        last_known_close: dict[str, float] = {}
        last_known_vol: dict[str, float] = {}
        last_known_idx: dict[str, int] = {}

        for d in self.timeline:
            # Update carried-forward market prices for tickers active on date `d` (N7 fix)
            for sym, eng in self.engines.items():
                bi = self.date_index[sym].get(d)
                if bi is not None:
                    last_known_close[sym] = eng.bars[bi].close
                    last_known_vol[sym] = eng.rvol[bi]
                    last_known_idx[sym] = bi
            # 1. Advance all open trades whose ticker has a bar on date `d`
            still_open: list[Trade] = []
            for tr in open_trades:
                sym = tr.signal.ticker
                bar_idx = self.date_index[sym].get(d)
                if bar_idx is not None:
                    pnl = self.engines[sym]._update_open_trade(tr, bar_idx)
                    if tr.closed:
                        equity += pnl
                        closed_trades.append(tr)
                        continue
                still_open.append(tr)
            open_trades = still_open

            # 2. Evaluate new signals across all tickers active on date `d`
            day_signals: list[Signal] = []
            for sym, eng in self.engines.items():
                bar_idx = self.date_index[sym].get(d)
                if bar_idx is None:
                    continue
                sigs = eng.evaluate_bar_signals(bar_idx, c2_states[sym])
                day_signals.extend(sigs)

            # Prioritize highest expected R/R crossroads first (deterministic tie-break by ticker)
            day_signals.sort(key=lambda s: (-s.rr_ratio, s.ticker, s.component))
            short_ok = self._short_regime_allows(d)

            for sig in day_signals:
                all_signals.append(sig)
                if sig.direction == "short" and not short_ok:
                    skipped_by_short_regime += 1
                    continue

                active_linear = [tr for tr in open_trades if not tr.cake_closed]
                same_ticker_dir = [
                    tr for tr in active_linear
                    if tr.signal.ticker == sig.ticker and tr.signal.direction == sig.direction
                ]
                if len(same_ticker_dir) >= self.pcfg.max_per_ticker_direction:
                    continue

                if self.pcfg.max_per_category > 0:
                    sig_cat = self.category_by_ticker.get(sig.ticker, "Uncategorized")
                    same_cat = [
                        tr for tr in active_linear
                        if self.category_by_ticker.get(tr.signal.ticker, "Uncategorized") == sig_cat
                    ]
                    if len(same_cat) >= self.pcfg.max_per_category:
                        skipped_by_category_cap += 1
                        continue

                if len(active_linear) >= self.pcfg.max_concurrent_positions:
                    skipped_by_risk_cap += 1
                    continue

                active_risk_dollars = sum(tr.risk_budget for tr in active_linear)
                proposed_risk = equity * self.cfg.risk_per_trade
                if equity <= 0 or (active_risk_dollars + proposed_risk) / equity > self.pcfg.max_open_risk_pct + 1e-9:
                    skipped_by_risk_cap += 1
                    continue

                tr = self.engines[sig.ticker]._open_trade(sig, equity)
                sig_bar_idx = self.date_index[sig.ticker].get(d)
                sig_bar = self.engines[sig.ticker].bars[sig_bar_idx] if sig_bar_idx is not None else None
                if sig.component == "C2_FIB50_SHORT" and sig_bar is not None and sig_bar.high >= sig.stop_price:
                    tr.cake_exit_price = sig.stop_price
                    tr.cake_exit_bar = sig_bar_idx
                    tr.cake_exit_reason = "SL_same_bar"
                    tr.cake_closed = True
                    cake_pnl = (tr.cake_entry_price - sig.stop_price) * tr.cake_units
                    for leg in tr.option_legs:
                        leg.exit_price = 0.0
                        leg.exit_bar = sig_bar_idx
                        leg.exit_reason = "SL_same_bar"
                        leg.closed = True
                    opt_pnl = sum(leg.pnl for leg in tr.option_legs)
                    tr.total_pnl = cake_pnl + opt_pnl
                    tr.r_multiple = tr.total_pnl / tr.risk_budget if tr.risk_budget > 0 else 0.0
                    tr.exit_bar = sig_bar_idx
                    tr.exit_date = d
                    tr.closed = True
                    equity += tr.total_pnl
                    closed_trades.append(tr)
                else:
                    open_trades.append(tr)

            # N7 + S13 fix: mark-to-market BOTH open linear Cake AND open Cherry option legs,
            # carrying forward last known prices on dates when a cross-exchange ticker has no bar!
            open_mtm = 0.0
            for tr in open_trades:
                sym = tr.signal.ticker
                px_now = last_known_close.get(sym)
                if px_now is None:
                    continue
                if not tr.cake_closed and tr.cake_units > 0:
                    s_dir = 1.0 if tr.signal.direction == "long" else -1.0
                    open_mtm += s_dir * (px_now - tr.cake_entry_price) * tr.cake_units
                if tr.option_legs:
                    eng_t = self.engines[sym]
                    cur_idx = last_known_idx.get(sym, tr.entry_bar)
                    for leg in tr.option_legs:
                        if not leg.closed and leg.contracts > 0:
                            mtm_opt = eng_t._mark_option(leg, px_now, cur_idx)
                            open_mtm += (mtm_opt - leg.entry_price) * leg.contracts
            equity_curve.append((d, equity + open_mtm))

        # Capture scanner diagnostics (recent signals + currently armed C2 setups) BEFORE end-of-data forced close
        for sym, eng in self.engines.items():
            last_t = len(eng.bars) - 1
            c2 = c2_states[sym]
            if c2.armed and last_t >= 205 and eng.mas["SMA200"][last_t] is not None:
                fib_range = c2.peak_high - c2.trough_low
                ma200 = eng.mas["SMA200"][last_t]
                assert ma200 is not None
                if fib_range > 0:
                    entry_50 = c2.trough_low + self.cfg.retracement_entry_fib * fib_range
                    stop_70 = c2.trough_low + self.cfg.retracement_stop_fib * fib_range
                    if ma200 < entry_50 < stop_70:
                        rr = eng._effective_rr_with_cake_cherry(entry_50, stop_70, ma200, "short", last_t, True)
                        armed_c2_setups.append(
                            {
                                "ticker": sym,
                                "as_of": eng.bars[last_t].date.isoformat(),
                                "last_close": round(eng.bars[last_t].close, 2),
                                "trigger_reason": c2.reason,
                                "peak_100": round(c2.peak_high, 2),
                                "trough_0": round(c2.trough_low, 2),
                                "entry_50": round(entry_50, 2),
                                "stop_70": round(stop_70, 2),
                                "target_ma200": round(ma200, 2),
                                "expected_rr": round(rr, 2),
                            }
                        )

            cutoff_idx = max(0, last_t - self.pcfg.scan_lookback_bars + 1)
            for sig in all_signals:
                if sig.ticker == sym and sig.bar_idx >= cutoff_idx:
                    latest_bar_signals.append(
                        {
                            "ticker": sym,
                            "date": sig.date.isoformat(),
                            "component": sig.component,
                            "direction": sig.direction,
                            "entry": round(sig.entry_price, 2),
                            "stop": round(sig.stop_price, 2),
                            "target": round(sig.target_price, 2),
                            "expected_rr": round(sig.rr_ratio, 2),
                            "tags": sig.confluence_tags,
                        }
                    )

        # Force mark-to-market close remaining open trades at each ticker's last bar
        for tr in open_trades:
            sym = tr.signal.ticker
            last_t = len(self.engines[sym].bars) - 1
            equity += self.engines[sym].force_close_trade(tr, last_t)
            closed_trades.append(tr)
        if equity_curve:
            equity_curve[-1] = (equity_curve[-1][0], equity)

        return self._summarize(
            equity_curve,
            closed_trades,
            all_signals,
            skipped_by_risk_cap,
            skipped_by_category_cap,
            skipped_by_short_regime,
            sorted(armed_c2_setups, key=lambda x: -x["expected_rr"]),
            sorted(latest_bar_signals, key=lambda x: (x["date"], -x["expected_rr"]), reverse=True),
        )

    def _summarize(
        self,
        equity_curve: list[tuple[dt.date, float]],
        trades: list[Trade],
        signals: list[Signal],
        skipped_by_risk_cap: int,
        skipped_by_category_cap: int,
        skipped_by_short_regime: int,
        armed_c2_setups: list[dict[str, Any]],
        recent_signals: list[dict[str, Any]],
    ) -> dict[str, Any]:
        init_eq = self.cfg.initial_capital
        final_eq = equity_curve[-1][1] if equity_curve else init_eq
        peak = init_eq
        max_dd = 0.0
        for _, eq in equity_curve:
            peak = max(peak, eq)
            dd = (peak - eq) / peak if peak > 0 else 0.0
            max_dd = max(max_dd, dd)

        wins = [tr for tr in trades if tr.total_pnl > 0]
        losses = [tr for tr in trades if tr.total_pnl < 0]
        gross_win = sum(tr.total_pnl for tr in wins)
        gross_loss = abs(sum(tr.total_pnl for tr in losses))
        r_multiples = [tr.r_multiple for tr in trades]

        if len(equity_curve) >= 2:
            span_days = max(90, (equity_curve[-1][0] - equity_curve[0][0]).days)
            years = span_days / 365.25
        else:
            years = 1.0
        cagr = (final_eq / init_eq) ** (1.0 / years) - 1.0 if final_eq > 0 else -1.0

        # Per-component breakdown
        by_component: dict[str, dict[str, Any]] = {}
        for comp in sorted({tr.signal.component for tr in trades}):
            ct = [tr for tr in trades if tr.signal.component == comp]
            cw = [tr for tr in ct if tr.total_pnl > 0]
            cgw = sum(tr.total_pnl for tr in cw)
            cgl = abs(sum(tr.total_pnl for tr in ct if tr.total_pnl <= 0))
            cr = [tr.r_multiple for tr in ct]
            by_component[comp] = {
                "trades": len(ct),
                "win_rate_pct": round(len(cw) / len(ct) * 100.0, 1),
                "profit_factor": round(cgw / cgl, 2) if cgl > 0 else (float("inf") if cgw > 0 else 0.0),
                "total_pnl": round(sum(tr.total_pnl for tr in ct), 2),
                "avg_r": round(statistics.mean(cr), 2),
                "max_r": round(max(cr), 2),
                "worst_r": round(min(cr), 2),
            }

        # Per-ticker breakdown
        by_ticker: dict[str, dict[str, Any]] = {}
        for sym in sorted({tr.signal.ticker for tr in trades}):
            tt = [tr for tr in trades if tr.signal.ticker == sym]
            tw = [tr for tr in tt if tr.total_pnl > 0]
            tr_r = [tr.r_multiple for tr in tt]
            by_ticker[sym] = {
                "trades": len(tt),
                "win_rate_pct": round(len(tw) / len(tt) * 100.0, 1),
                "total_pnl": round(sum(tr.total_pnl for tr in tt), 2),
                "avg_r": round(statistics.mean(tr_r), 2),
                "max_r": round(max(tr_r), 2),
            }

        return {
            "tickers_loaded": len(self.engines),
            "timeframe": self.timeframe,
            "date_range": [
                equity_curve[0][0].isoformat() if equity_curve else None,
                equity_curve[-1][0].isoformat() if equity_curve else None,
            ],
            "mode": "Cake+Cherry (2/3 linear + 1/3 3-strike OTM options)" if self.cfg.use_cake_cherry else "Linear Only",
            "initial_capital": round(init_eq, 2),
            "final_equity": round(final_eq, 2),
            "total_return_pct": round(((final_eq / init_eq) - 1.0) * 100.0, 2),
            "cagr_pct": round(cagr * 100.0, 2),
            "max_drawdown_pct": round(max_dd * 100.0, 2),
            "signals_detected": len(signals),
            "trades_executed": len(trades),
            "skipped_by_risk_cap": skipped_by_risk_cap,
            "skipped_by_category_cap": skipped_by_category_cap,
            "skipped_by_short_regime": skipped_by_short_regime,
            "win_rate_pct": round((len(wins) / len(trades) * 100.0) if trades else 0.0, 2),
            "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else (float("inf") if gross_win > 0 else 0.0),
            "avg_r_multiple": round(statistics.mean(r_multiples), 2) if r_multiples else 0.0,
            "max_r_win": round(max(r_multiples), 2) if r_multiples else 0.0,
            "worst_r_loss": round(min(r_multiples), 2) if r_multiples else 0.0,
            "by_component": by_component,
            "by_ticker": by_ticker,
            "armed_c2_setups": armed_c2_setups,
            "recent_signals": recent_signals,
            "trades": [
                {
                    "ticker": tr.signal.ticker,
                    "component": tr.signal.component,
                    "direction": tr.signal.direction,
                    "entry_date": tr.entry_date.isoformat(),
                    "exit_date": tr.exit_date.isoformat() if tr.exit_date else None,
                    "entry_price": round(tr.cake_entry_price, 2),
                    "stop_price": round(tr.signal.stop_price, 2),
                    "target_price": round(tr.signal.target_price, 2),
                    "expected_rr": round(tr.signal.rr_ratio, 2),
                    "cake_reason": tr.cake_exit_reason,
                    "pnl": round(tr.total_pnl, 2),
                    "r_multiple": round(tr.r_multiple, 2),
                }
                for tr in trades
            ],
        }


def parse_components_flag(raw: str) -> tuple[bool, bool, bool]:
    tokens = {t.strip().upper() for t in raw.split(",") if t.strip()}
    if not tokens or "ALL" in tokens:
        return True, True, True
    return ("C1" in tokens), ("C2" in tokens), ("C3" in tokens)


def print_portfolio_summary(label: str, res: dict[str, Any], top_n: int = 10, show_scanner: bool = False) -> None:
    print(f"\n=== {label} ===")
    print(f"Mode           : {res['mode']}")
    print(f"Universe       : {res['tickers_loaded']} tickers | TF={res['timeframe']} | {res['date_range'][0]} -> {res['date_range'][1]}")
    print(f"Equity         : ${res['initial_capital']:,.2f} -> ${res['final_equity']:,.2f} "
          f"({res['total_return_pct']:+.2f}% | CAGR {res['cagr_pct']:+.2f}%)")
    print(f"Max Drawdown   : {res['max_drawdown_pct']:.2f}%")
    print(f"Signals/Trades : {res['signals_detected']} signals -> {res['trades_executed']} trades "
          f"(skipped: risk={res['skipped_by_risk_cap']}, cat={res['skipped_by_category_cap']}, regime={res['skipped_by_short_regime']})")
    print(f"Win Rate / PF  : {res['win_rate_pct']:.1f}% | Profit Factor: {res['profit_factor']}")
    print(f"R-Multiples    : Avg {res['avg_r_multiple']:+.2f}R | Max Win {res['max_r_win']:+.2f}R | "
          f"Worst Loss {res['worst_r_loss']:+.2f}R")

    if res["by_component"]:
        print("\nBy Component:")
        for comp, st in res["by_component"].items():
            print(
                f"  {comp:<18} | trades={st['trades']:<4} | WR={st['win_rate_pct']:5.1f}% | "
                f"PF={str(st['profit_factor']):<5} | AvgR={st['avg_r']:+5.2f}R | "
                f"MaxR={st['max_r']:+6.2f}R | PnL=${st['total_pnl']:+10,.2f}"
            )

    if res["by_ticker"]:
        ranked = sorted(res["by_ticker"].items(), key=lambda kv: kv[1]["total_pnl"], reverse=True)
        print(f"\nTop {min(top_n, len(ranked))} Tickers by PnL:")
        for sym, st in ranked[:top_n]:
            print(
                f"  {sym:<8} | trades={st['trades']:<3} | WR={st['win_rate_pct']:5.1f}% | "
                f"AvgR={st['avg_r']:+5.2f}R | MaxR={st['max_r']:+6.2f}R | PnL=${st['total_pnl']:+10,.2f}"
            )
        if len(ranked) > top_n:
            print("Bottom 5 Tickers by PnL:")
            for sym, st in ranked[-5:]:
                print(
                    f"  {sym:<8} | trades={st['trades']:<3} | WR={st['win_rate_pct']:5.1f}% | "
                    f"AvgR={st['avg_r']:+5.2f}R | MaxR={st['max_r']:+6.2f}R | PnL=${st['total_pnl']:+10,.2f}"
                )

    if show_scanner:
        print(f"\nCurrently Armed C2 (50%-61.8% Retracement) Setups ({len(res['armed_c2_setups'])}):")
        for s in res["armed_c2_setups"][:15]:
            print(
                f"  {s['ticker']:<8} ({s['as_of']}) close={s['last_close']} | {s['trigger_reason']} | "
                f"50% Entry={s['entry_50']} SL@70%={s['stop_70']} MA200={s['target_ma200']} (exp R/R {s['expected_rr']}x)"
            )
        print(f"\nRecent Signals (last {len(res['recent_signals'])} in lookback window):")
        for s in res["recent_signals"][:15]:
            print(
                f"  {s['date']} {s['ticker']:<8} [{s['component']}] {s['direction'].upper()} "
                f"E={s['entry']} SL={s['stop']} T={s['target']} (R/R {s['expected_rr']}x) {s['tags']}"
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="JDB (@JDB_trading) Multi-Ticker Portfolio Backtester & Scanner")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--demo", action="store_true", help="Run offline 3-ticker synthetic portfolio demo")
    src.add_argument("--watchlist", type=Path, help="Path to watchlist JSON or TXT (e.g. config/watchlists/jdb_50.json)")
    src.add_argument("--tickers", type=str, help="Comma-separated ticker list (e.g. SOXX,NVDA,MSFT,TLT,GLD)")

    parser.add_argument("--observed-only", action="store_true", help="Filter JSON watchlist to tickers explicitly seen on @JDB_trading")
    parser.add_argument("--categories", type=str, help="Optional comma-separated watchlist categories to include")
    parser.add_argument("--timeframe", choices=["D", "W", "M", "Q"], default="W", help="Execution timeframe (default: W)")
    parser.add_argument("--years", type=int, default=15, help="Lookback years when fetching Yahoo Finance data (default: 15)")
    parser.add_argument("--cache-dir", type=Path, default=Path("data/cache"), help="Local CSV cache directory (default: data/cache)")
    parser.add_argument("--refresh-cache", action="store_true", help="Force re-download even if cached CSV exists")
    parser.add_argument("--components", type=str, default="ALL", help="Components to enable: ALL or subset of C1,C2,C3 (e.g. C2 or C1,C2)")
    parser.add_argument("--min-rr", type=float, default=5.0, help="Minimum expected R/R ratio (JDB default: 5.0)")
    parser.add_argument("--risk", type=float, default=0.01, help="Risk per trade fraction of equity (default: 0.01)")
    parser.add_argument("--max-positions", type=int, default=10, help="Max concurrent active linear positions (default: 10)")
    parser.add_argument("--max-open-risk", type=float, default=0.10, help="Max simultaneous open risk fraction of equity (default: 0.10)")
    parser.add_argument("--max-per-category", type=int, default=0, help="Max concurrent active positions per sector category (0=unlimited)")
    parser.add_argument("--short-regime-ticker", type=str, default=None, help="Gate shorts on regime ticker < regime MA (e.g. SOXX or QQQ)")
    parser.add_argument("--short-regime-ma", choices=["EMA20", "SMA20", "EMA50", "SMA50"], default="EMA20", help="MA for short regime filter (default: EMA20)")
    parser.add_argument("--opt-years", type=float, default=1.0, help="Option ladder maturity in years (default: 1.0)")
    parser.add_argument("--opt-spread", type=float, default=0.05, help="Half-spread haircut on OTM option fills (default: 0.05)")
    parser.add_argument("--iv-mult", type=float, default=0.85, help="IV multiplier on low-IV setups; use >1.0 (e.g. 1.15) to stress put skew")
    parser.add_argument("--linear-only", action="store_true", help="Disable Cake+Cherry options")
    parser.add_argument("--compare", action="store_true", help="Compare Linear-Only vs Cake+Cherry side-by-side")
    parser.add_argument("--scan-latest", action="store_true", help="Print currently armed C2 setups and recent signals")
    parser.add_argument("--json-out", type=Path, help="Optional path to save full JSON portfolio report")
    args = parser.parse_args(argv)

    en_c1, en_c2, en_c3 = parse_components_flag(args.components)

    if args.demo:
        bars_by_ticker = generate_synthetic_multi_ticker_bars()
        cat_map = {k: "Synthetic" for k in bars_by_ticker}
        tf: Literal["D", "W", "M", "Q"] = "W"
        title = f"Synthetic Multi-Ticker JDB Portfolio ({args.components})"
        errors: dict[str, str] = {}
    else:
        if args.watchlist:
            cats = {c.strip() for c in args.categories.split(",") if c.strip()} if args.categories else None
            tickers, cat_map = load_watchlist_metadata(args.watchlist, observed_only=args.observed_only, categories=cats)
        else:
            tickers = [t.strip() for t in args.tickers.split(",") if t.strip()]
            cat_map = {t: "Custom" for t in tickers}
        if args.short_regime_ticker and args.short_regime_ticker not in tickers:
            tickers.append(args.short_regime_ticker)
            cat_map[args.short_regime_ticker] = "Regime_Ref"
        if not tickers:
            print("No tickers resolved from watchlist/arguments.", file=sys.stderr)
            return 1
        bars_by_ticker, errors = fetch_watchlist_bars(
            tickers, timeframe=args.timeframe, years=args.years, cache_dir=args.cache_dir, refresh_cache=args.refresh_cache
        )
        if errors:
            print(f"Warning: {len(errors)} ticker(s) failed to load: {errors}", file=sys.stderr)
        if not bars_by_ticker:
            print("Failed to load data for any ticker.", file=sys.stderr)
            return 1
        tf = args.timeframe
        title = f"JDB Portfolio ({len(bars_by_ticker)} tickers, {args.components}, {args.years}y)"

    def make_pcfg(use_cc: bool) -> PortfolioConfig:
        scfg = StrategyConfig(
            min_rr=args.min_rr,
            risk_per_trade=args.risk,
            option_maturity_years=args.opt_years,
            option_spread_pct=args.opt_spread,
            low_iv_discount=args.iv_mult,
            use_cake_cherry=use_cc,
            enable_comp1=en_c1,
            enable_comp2=en_c2,
            enable_comp3=en_c3,
        )
        return PortfolioConfig(
            strategy=scfg,
            max_concurrent_positions=args.max_positions,
            max_open_risk_pct=args.max_open_risk,
            max_per_category=args.max_per_category,
            short_regime_ticker=args.short_regime_ticker,
            short_regime_ma=args.short_regime_ma,
        )

    if args.compare:
        res_lin = JDBPortfolioBacktester(bars_by_ticker, tf, make_pcfg(False), cat_map).run()
        res_opt = JDBPortfolioBacktester(bars_by_ticker, tf, make_pcfg(True), cat_map).run()
        print_portfolio_summary(f"{title} — Linear Only", res_lin, show_scanner=args.scan_latest)
        print_portfolio_summary(f"{title} — Cake + Cherry", res_opt, show_scanner=args.scan_latest)
        output: Any = {"linear_only": res_lin, "cake_cherry": res_opt, "fetch_errors": errors}
    else:
        res = JDBPortfolioBacktester(bars_by_ticker, tf, make_pcfg(not args.linear_only), cat_map).run()
        print_portfolio_summary(title, res, show_scanner=args.scan_latest)
        output = {**res, "fetch_errors": errors}

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(output, indent=2), encoding="utf-8")
        print(f"\nSaved portfolio JSON report to {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
