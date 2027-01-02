"""Signal sync, live polling, dashboard state, discovery & JDB feed service extracted from SignalAppController."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from options_lab.app.discovery import (
    UNIVERSE_PACKS,
    add_custom_ticker,
    analyze_single_ticker,
    list_universe_packs,
    load_custom_tickers,
    remove_custom_ticker,
    run_global_discovery,
    search_yahoo_tickers,
    validate_symbol,
)
from options_lab.app.jdb_feed import (
    build_jdb_feed_payload,
    delete_jdb_post,
    ingest_jdb_post,
    save_social_config,
    sync_remote_jdb_feed,
)
from options_lab.app.market_feed import is_us_market_hours
from options_lab.app.portfolio_service import finite_float
from options_lab.app.signal_engine import (
    build_dashboard_snapshot,
    poll_live_and_evaluate,
    sync_armed_setups,
)
from options_lab.app.strategy_board import (
    build_strategy_board,
    normalize_board_settings,
)
from options_lab.app.visualizer import (
    build_position_chart_payload,
    build_signal_chart_payload,
)
from options_lab.core.instruments import VALID_INSTRUMENT_MODES
from options_lab.core.profiles import extract_broker_nlv_usd, resolve_effective_capital
from options_lab.core.types import (
    CustomTickerDict,
    DashboardSnapshotDict,
    DiscoveryItemDict,
    DiscoveryReportDict,
    FastTickResultDict,
    JdbFeedPostDict,
    JdbPostsStoreDict,
    JdbSyncResultDict,
    PublicSocialConfigDict,
    StrategyBoardDict,
    YahooSearchResultDict,
)
from options_lab.portfolio.positions import load_positions

if TYPE_CHECKING:
    from options_lab.app.web import SignalAppController


def validate_watchlist_path(root_dir: Path, raw_watchlist: object) -> str:
    default_rel = "config/watchlists/jdb_50.json"
    raw = str(raw_watchlist or default_rel).strip() or default_rel
    base_dir = (root_dir / "config" / "watchlists").resolve()
    cand = Path(raw)
    resolved = (cand if cand.is_absolute() else (root_dir / cand)).resolve()
    if not resolved.is_relative_to(base_dir) or resolved == base_dir:
        raise ValueError("Invalid watchlist path: must stay inside config/watchlists/")
    if resolved.suffix.lower() not in (".json", ".txt"):
        raise ValueError("Invalid watchlist file type: must be .json or .txt")
    if resolved.name != "global_all.json" and not resolved.is_file():
        raise ValueError(f"Watchlist file does not exist: '{raw}'")
    return str(resolved.relative_to(root_dir.resolve())).replace("\\", "/")


def _load_json_dict(raw: str | None) -> dict[str, object]:
    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError):
        return {}


class SignalService:
    """Handles Slow Clock sync, Fast Clock poll, charts, strategy board, discovery, and JDB feed."""

    def __init__(self, ctrl: SignalAppController) -> None:
        self._ctrl = ctrl

    def sync_now(self, profile_name: str | None = None, refresh_cache: bool = False) -> dict[str, object]:
        c = self._ctrl
        with c._op_lock:
            target = profile_name or c.active_profile
            use_override = c.profile_override if (c.profile_override and target == c.profile_override.get("name")) else None
            res = sync_armed_setups(
                c.db,
                target,
                c.profiles_path,
                c.cache_dir,
                c.positions_path,
                refresh_cache=refresh_cache,
                profile_override=use_override,
            )
            c.active_profile = str(res["profile"])
            return res

    def sync_custom(self, body: Mapping[str, Any]) -> dict[str, object]:
        """Apply an ad-hoc custom strategy setup directly from the Web UI."""
        strat = str(body.get("strategy", "both")).lower()
        mode_map = {
            "both": "barbell",
            "barbell": "barbell",
            "jdb": "jdb_only",
            "jdb_only": "jdb_only",
            "timeflies": "timeflies_only",
            "timeflies_only": "timeflies_only",
            "mean_reversion": "mean_reversion_only",
            "mean_reversion_only": "mean_reversion_only",
            "mr": "mean_reversion_only",
        }
        strategy_mode = mode_map.get(strat, "barbell")
        enable_mr = bool(body.get("enable_mean_reversion", strategy_mode == "mean_reversion_only"))
        account = finite_float(body.get("account", 20000.0), "account", min_val=500.0, max_val=100_000_000.0)
        if strategy_mode == "timeflies_only":
            tf_cap = account
        elif strategy_mode in ("jdb_only", "mean_reversion_only"):
            tf_cap = 0.0
        else:
            tf_cap = finite_float(body.get("timeflies_capital", 3000.0), "timeflies_capital", min_val=0.0)
        tf_bp = 0.0 if strategy_mode in ("jdb_only", "mean_reversion_only") else finite_float(body.get("timeflies_bp", min(1000.0, tf_cap)), "timeflies_bp", min_val=0.0)
        jdb_risk = finite_float(body.get("jdb_risk", 0.02), "jdb_risk", min_val=0.001, max_val=0.25)
        jdb_inst = str(body.get("jdb_instrument", "both")).strip().lower()
        if jdb_inst not in VALID_INSTRUMENT_MODES:
            raise ValueError(f"Unsupported jdb_instrument '{jdb_inst}'. Valid modes: {sorted(VALID_INSTRUMENT_MODES)}")
        refresh = bool(body.get("refresh_cache", False))
        watchlist_rel = validate_watchlist_path(self._ctrl.root_dir, body.get("watchlist"))
        tag_inst = "tf" if strategy_mode == "timeflies_only" else ("mr" if strategy_mode == "mean_reversion_only" else jdb_inst)
        override: dict[str, object] = {
            "name": f"custom_{strategy_mode}_{int(account // 1000)}k_{tag_inst}",
            "strategy_mode": strategy_mode,
            "enable_mean_reversion": enable_mr,
            "account": account,
            "timeflies_capital": tf_cap,
            "timeflies_bp": tf_bp,
            "jdb_risk": jdb_risk,
            "jdb_instrument": jdb_inst,
            "jdb_watchlist": watchlist_rel,
            "allow_large_barbell": True,
            "description": f"Custom UI ({strategy_mode}{' + MR' if enable_mr and strategy_mode != 'mean_reversion_only' else ''}): ${account:,.0f}",
        }
        c = self._ctrl
        with c._op_lock:
            sb_raw = body.get("strategy_board_settings")
            prev = _load_json_dict(c.db.get_meta("strategy_board_settings_json"))
            if isinstance(sb_raw, Mapping):
                norm_sb = normalize_board_settings({**prev, **dict(sb_raw)}, fallback_account_usd=account)
            else:
                merged: dict[str, object] = dict(prev)
                merged["haa_ibkr_usd"] = account
                if account >= 100_000.0 and "jl_symbol" not in prev:
                    merged["jl_symbol"] = "^GSPC"
                norm_sb = normalize_board_settings(merged, fallback_account_usd=account)
            c.db.set_meta("strategy_board_settings_json", json.dumps(norm_sb, allow_nan=False))
            c.profile_override = override
            c.db.set_meta("profile_override_json", json.dumps(override))
            return self.sync_now(profile_name=str(override["name"]), refresh_cache=refresh)

    def poll_now(self, market_closed_tag: bool | None = None) -> FastTickResultDict:
        c = self._ctrl
        with c._op_lock:
            closed = (not is_us_market_hours()) if market_closed_tag is None else market_closed_tag
            return poll_live_and_evaluate(
                c.db,
                c.active_profile,
                c.positions_path,
                notifier=c.notifier,
                market_closed_tag=closed,
            )

    def get_signal_chart(self, signal_key: str) -> dict[str, Any]:
        sig = self._ctrl.db.get_signal(signal_key)
        if sig is None:
            raise KeyError(f"Signal not found: {signal_key}")
        return build_signal_chart_payload(sig, self._ctrl.cache_dir)

    def get_position_chart(self, pos_id: str) -> dict[str, Any]:
        c = self._ctrl
        with c._op_lock:
            positions = load_positions(c.positions_path)
            pos = next((p for p in positions if p.id == pos_id), None)
            if pos is None:
                raise KeyError(f"Position not found: {pos_id}")
            quotes = _load_json_dict(c.db.get_meta("last_live_quotes_json"))
            q = quotes.get(pos.symbol)
            live_px = float(q["price"]) if isinstance(q, dict) and q.get("price") is not None else None
            matched = next(
                (s for s in c.db.list_signals(c.active_profile) if s["symbol"] == pos.symbol and s["sleeve"] == pos.sleeve),
                None,
            )
            return build_position_chart_payload(pos, c.cache_dir, live_price=live_px, matched_signal=matched)

    def get_state(self) -> DashboardSnapshotDict:
        c = self._ctrl
        snap = build_dashboard_snapshot(c.db, c.profiles_path, c.positions_path, cache_dir=c.cache_dir)
        snap["discovery_universes"] = list_universe_packs(c.root_dir)
        snap["custom_tickers"] = load_custom_tickers(c.custom_tickers_path)
        snap["jdb_feed"] = build_jdb_feed_payload(c.root_dir)
        active_wl = "config/watchlists/jdb_50.json"
        if c.profile_override and c.profile_override.get("jdb_watchlist"):
            active_wl = str(c.profile_override["jdb_watchlist"])
        else:
            for p in snap.get("profiles") or []:
                if p.get("name") == snap.get("active_profile") and p.get("jdb_watchlist"):
                    active_wl = str(p["jdb_watchlist"])
                    break
        snap["active_watchlist"] = active_wl
        snap["broker_status"] = c.get_broker_status()
        snap["tws_status"] = c.get_tws_status()
        return snap

    def jdb_feed_ingest(self, body: Mapping[str, Any]) -> JdbFeedPostDict:
        c = self._ctrl
        with c._op_lock:
            active_sigs = c.db.list_signals(c.active_profile)
            rec = ingest_jdb_post(
                c.root_dir,
                str(body.get("text", "")),
                url=str(body.get("url", "") or ""),
                posted_at=str(body.get("posted_at", "") or ""),
                account_usd=c._active_account_usd(),
                active_signals=active_sigs,
                auto_add_watchlist=bool(body.get("auto_add", False)),
                refresh_cache=bool(body.get("refresh_cache", False)),
            )
            for cmp_row in rec.get("comparisons") or []:
                if cmp_row["change_type"] in ("NEW_TICKER", "DIRECTION_FLIP", "EXIT_OR_TRIM"):
                    sev = "ACTION" if cmp_row["verdict"] == "ALIGNED" else "WARN"
                    c.db.add_alert(
                        sev,
                        f"JDB_X:{rec['post_id']}:{cmp_row['symbol']}",
                        cmp_row["symbol"],
                        cmp_row["change_type"],
                        f"@JDB_trading {cmp_row['change_type']}: {cmp_row['symbol']} ({cmp_row['verdict']})",
                        f"JDB {cmp_row['jdb_direction']} ({rec['sentiment']}) vs Engine {cmp_row['engine_primary']} | {cmp_row['verdict_note']}",
                    )
            return rec

    def jdb_feed_sync(self) -> JdbSyncResultDict:
        c = self._ctrl
        with c._op_lock:
            active_sigs = c.db.list_signals(c.active_profile)
            res = sync_remote_jdb_feed(c.root_dir, account_usd=c._active_account_usd(), active_signals=active_sigs)
            for rec in res.get("new_posts") or []:
                for cmp_row in rec.get("comparisons") or []:
                    sev = "ACTION" if cmp_row["verdict"] == "ALIGNED" else "INFO"
                    c.db.add_alert(
                        sev,
                        f"JDB_X:{rec['post_id']}:{cmp_row['symbol']}",
                        cmp_row["symbol"],
                        cmp_row["change_type"],
                        f"@JDB_trading posted {cmp_row['symbol']} ({cmp_row['verdict']})",
                        f"{cmp_row['change_note']} | {cmp_row['verdict_note']}",
                    )
            return res

    def jdb_feed_config(self, body: Mapping[str, Any]) -> PublicSocialConfigDict:
        with self._ctrl._op_lock:
            return save_social_config(self._ctrl.root_dir, body)

    def jdb_feed_delete(self, post_id: str) -> JdbPostsStoreDict:
        with self._ctrl._op_lock:
            return delete_jdb_post(self._ctrl.root_dir, post_id)

    def discovery_search(self, query: str) -> list[YahooSearchResultDict]:
        return search_yahoo_tickers(query, max_results=10)

    def discovery_inspect_symbol(self, symbol: str, refresh_cache: bool = False) -> DiscoveryItemDict:
        from options_lab.core.data import load_or_fetch_yahoo_bars

        sym = validate_symbol(symbol)
        bars = load_or_fetch_yahoo_bars(
            sym, years=15, cache_dir=self._ctrl.cache_dir, refresh_cache=refresh_cache, max_cache_age_hours=20.0
        )
        return analyze_single_ticker(sym, bars, category="OnDemand_Lookup", account_size=self._ctrl._active_account_usd(), risk_pct=0.02)

    def discovery_scan(self, body: Mapping[str, Any]) -> DiscoveryReportDict:
        universe = str(body.get("universe", "eu_uk_leaders")).strip()
        if universe not in UNIVERSE_PACKS:
            universe = "global_all"
        return run_global_discovery(
            self._ctrl.root_dir,
            universe_id=universe,
            include_live_screener=bool(body.get("include_live_screener", False)),
            account_size=self._ctrl._active_account_usd(),
            risk_pct=0.02,
            refresh_cache=bool(body.get("refresh_cache", False)),
            max_results=50,
        )

    def discovery_chart(self, symbol: str) -> dict[str, Any]:
        from options_lab.core.data import load_or_fetch_yahoo_bars

        sym = validate_symbol(symbol)
        bars = load_or_fetch_yahoo_bars(
            sym, years=15, cache_dir=self._ctrl.cache_dir, refresh_cache=False, max_cache_age_hours=20.0
        )
        acct = self._ctrl._active_account_usd()
        item = analyze_single_ticker(sym, bars, category="Discovery", account_size=acct, risk_pct=0.02)
        synth_sig = {
            "signal_key": f"DISC:{sym}",
            "sleeve": "mean_reversion" if item["primary_opportunity"] == "RSI2_IBS_ENTRY" else "jdb",
            "symbol": sym,
            "timeframe": "D" if item["primary_opportunity"] == "RSI2_IBS_ENTRY" else "W",
            "tier": "DISCOVERY",
            "setup_type": item["primary_opportunity"],
            "direction": item["direction"],
            "state": "DISCOVERY",
            "trigger_price": item["entry_price"],
            "stop_price": item["stop_price"],
            "k1_price": 0.0,
            "target_price": item["target_price"],
            "last_price": item["close"],
            "distance_pct": item["dist_52w_pct"],
            "execution_summary": item["execution_ticket"],
            "wait_note": f"{item['exchange']} ({item['display_ccy']}) · 1Y {item['ret_1y_pct']:+.1f}% · {item['summary']}",
            "payload": {
                "rsi2": item["rsi2"],
                "ibs": item["ibs"],
                "above_trend": item["above_daily_sma200"],
                "default_risk_usd": round(acct * 0.02, 2),
            },
        }
        chart = build_signal_chart_payload(synth_sig, self._ctrl.cache_dir)
        chart["is_open_position"] = True
        return chart

    def manage_custom_watchlist(self, action: str, symbol: str, category: str = "Custom_Discovery", notes: str = "") -> list[CustomTickerDict]:
        with self._ctrl._op_lock:
            if action == "remove":
                return remove_custom_ticker(self._ctrl.custom_tickers_path, symbol)
            return add_custom_ticker(self._ctrl.custom_tickers_path, symbol, category=category, notes=notes)

    def update_strategy_board_settings(self, body: Mapping[str, Any]) -> StrategyBoardDict:
        """Persist HAA (USD+PLN) & Jade Lizard preset settings and refresh all 6 strategy cards immediately."""
        c = self._ctrl
        with c._op_lock:
            prev = _load_json_dict(c.db.get_meta("strategy_board_settings_json"))
            merged = {**prev, **dict(body)}
            acct = c._active_account_usd()
            norm = normalize_board_settings(merged, fallback_account_usd=acct)
            c.db.set_meta("strategy_board_settings_json", json.dumps(norm, allow_nan=False))
            macro = _load_json_dict(c.db.get_meta("macro_summary_json"))
            raw_cap = _load_json_dict(c.db.get_meta("capital_summary_json"))
            eff_cap = resolve_effective_capital(raw_cap, extract_broker_nlv_usd(c.db.get_all_meta()))
            board = build_strategy_board(
                c.db.list_signals(c.active_profile),
                macro,
                c.cache_dir,
                acct,
                norm,
                refresh_cache=bool(body.get("refresh_cache", False)),
                capital=eff_cap or None,
            )
            c.db.set_meta("strategy_board_json", json.dumps(board, allow_nan=False))
            return board
