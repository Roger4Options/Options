"""
Controller service coordinating read-only IBKR Flex status and IB Gateway / TWS live option quotes.

Kept separate from `web.py` so `SignalAppController` stays concise and modular while
gaining live Paper TWS status probing and multi-strategy quote chain resolution.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Mapping
from typing import Any, Literal

from options_lab.broker.ibkr_tws import (
    DEFAULT_TWS_HOST,
    DEFAULT_TWS_PORT,
    IBKRTWSAdapter,
    IBKRTWSConfig,
    validate_loopback_host,
    validate_tws_port,
)
from options_lab.broker.live_mtm import mark_open_positions_tws
from options_lab.broker.quote_calibration import record_quote_calibration
from options_lab.broker.quote_chain import (
    build_jade_lizard_legs,
    build_jdb_spread_legs,
    build_vix_curl_b1_legs,
    parse_timeflies_combo_legs,
    quote_option_chain,
)
from options_lab.broker.types import (
    BrokerStatusDict,
    LiveChainQuoteResultDict,
    LiveOpenMtmResultDict,
    OptionLegRequestDict,
    TWSStatusDict,
)
from options_lab.portfolio.positions import load_positions


def get_flex_broker_status(ctrl: Any) -> BrokerStatusDict:
    """Return read-only IBKR Flex status merged with cached non-secret metadata & staleness."""
    status: BrokerStatusDict = ctrl.broker.get_status()
    raw = ctrl.db.get_meta("broker_status_json") or "{}"
    try:
        saved = json.loads(raw)
    except (ValueError, TypeError):
        saved = {}
    if isinstance(saved, dict):
        if saved.get("masked_account_id"):
            status["masked_account_id"] = str(saved["masked_account_id"])
        if saved.get("last_sync_at"):
            status["last_sync_at"] = str(saved["last_sync_at"])
        if saved.get("base_currency"):
            status["base_currency"] = str(saved["base_currency"])
        if isinstance(saved.get("net_liquidation_base"), int | float):
            status["net_liquidation_base"] = float(saved["net_liquidation_base"])
        if isinstance(saved.get("net_liquidation_usd"), int | float):
            status["net_liquidation_usd"] = float(saved["net_liquidation_usd"])
        if isinstance(saved.get("usd_to_base_fx"), int | float):
            status["usd_to_base_fx"] = float(saved["usd_to_base_fx"])
        if isinstance(saved.get("cash_balances"), list):
            status["cash_balances"] = saved["cash_balances"]
        if status["net_liquidation_usd"] <= 0.0 and status["net_liquidation_base"] > 0.0:
            if status["base_currency"] == "USD":
                status["net_liquidation_usd"] = round(status["net_liquidation_base"], 2)
            elif status["base_currency"] == "PLN":
                fx = status["usd_to_base_fx"] if status["usd_to_base_fx"] > 1.01 else ctrl._configured_usd_pln()
                status["net_liquidation_usd"] = round(status["net_liquidation_base"] / fx, 2)
    age_h: float | None = None
    is_stale = False
    ls = str(status.get("last_sync_at") or "")
    if ls and ls != "never":
        try:
            dt_last = dt.datetime.fromisoformat(ls.replace("Z", "+00:00"))
            if dt_last.tzinfo is None:
                dt_last = dt_last.replace(tzinfo=dt.UTC)
            age_h = round(max(0.0, (dt.datetime.now(dt.UTC) - dt_last).total_seconds() / 3600.0), 1)
            is_stale = age_h >= 24.0
        except ValueError:
            pass
    status["age_hours"] = age_h
    status["is_stale"] = is_stale
    status["pending_changes_count"] = int(ctrl._broker_pending_changes)
    return status


def save_flex_sync_meta(ctrl: Any, snapshot: Mapping[str, Any]) -> None:
    """Persist masked IBKR Flex account metadata and merge real daily NLV history into SQLite meta."""
    now_iso = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    public_meta = {
        "masked_account_id": snapshot["masked_account_id"],
        "last_sync_at": now_iso,
        "base_currency": snapshot["base_currency"],
        "net_liquidation_base": snapshot["net_liquidation_base"],
        "net_liquidation_usd": snapshot["net_liquidation_usd"],
        "usd_to_base_fx": snapshot["usd_to_base_fx"],
        "cash_balances": snapshot["cash_balances"],
    }
    ctrl.db.set_meta("broker_status_json", json.dumps(public_meta, allow_nan=False))

    raw_hist = ctrl.db.get_meta("broker_nav_history_json") or "[]"
    by_date: dict[str, dict[str, object]] = {}
    def _pack_nav_pt(src: Mapping[str, object], fallback_ccy: str) -> dict[str, object] | None:
        raw_d = str(src.get("date") or "")[:10]
        raw_u = src.get("nlv_usd")
        if not raw_d or not isinstance(raw_u, int | float) or isinstance(raw_u, bool) or float(raw_u) <= 0.0:
            return None
        raw_b = src.get("nlv_base")
        nb = float(raw_b) if isinstance(raw_b, int | float) and not isinstance(raw_b, bool) else float(raw_u)
        out_pt: dict[str, object] = {
            "date": raw_d,
            "nlv_base": round(nb, 2),
            "nlv_usd": round(float(raw_u), 2),
            "base_currency": str(src.get("base_currency") or fallback_ccy or "USD").upper(),
        }
        dep_b = src.get("net_deposit_base")
        dep_u = src.get("net_deposit_usd")
        if isinstance(dep_b, int | float) and not isinstance(dep_b, bool) and abs(float(dep_b)) > 1e-6:
            out_pt["net_deposit_base"] = round(float(dep_b), 2)
        if isinstance(dep_u, int | float) and not isinstance(dep_u, bool) and abs(float(dep_u)) > 1e-6:
            out_pt["net_deposit_usd"] = round(float(dep_u), 2)
        return out_pt

    try:
        prev_list = json.loads(raw_hist)
        if isinstance(prev_list, list):
            for item in prev_list:
                if isinstance(item, Mapping):
                    packed = _pack_nav_pt(item, "USD")
                    if packed is not None:
                        by_date[str(packed["date"])] = packed
    except (ValueError, TypeError):
        pass

    incoming = list(snapshot.get("nav_history") or [])
    if not incoming and float(snapshot.get("net_liquidation_usd") or 0.0) > 0 and snapshot.get("as_of"):
        incoming = [
            {
                "date": str(snapshot["as_of"])[:10],
                "nlv_base": float(snapshot.get("net_liquidation_base") or 0.0),
                "nlv_usd": float(snapshot["net_liquidation_usd"]),
                "base_currency": str(snapshot.get("base_currency") or "USD").upper(),
            }
        ]
    snap_ccy = str(snapshot.get("base_currency") or "USD").upper()
    for pt in incoming:
        if isinstance(pt, Mapping):
            packed = _pack_nav_pt(pt, snap_ccy)
            if packed is not None:
                by_date[str(packed["date"])] = packed
    if by_date:
        ordered = [by_date[k] for k in sorted(by_date.keys())[-365:]]
        ctrl.db.set_meta("broker_nav_history_json", json.dumps(ordered, allow_nan=False))
    nav_summary = snapshot.get("nav_summary")
    if isinstance(nav_summary, Mapping):
        ctrl.db.set_meta("broker_nav_summary_json", json.dumps(dict(nav_summary), allow_nan=False))


def _load_saved_tws_meta(ctrl: Any) -> dict[str, Any]:
    raw = ctrl.db.get_meta("tws_status_json") or "{}"
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError):
        return {}


def get_tws_status(ctrl: Any) -> TWSStatusDict:
    """Return cached non-blocking TWS Paper status merged with current adapter config."""
    status = ctrl.tws.get_status()
    saved = _load_saved_tws_meta(ctrl)
    if saved and status["last_check_at"] == "never":
        if saved.get("last_check_at"):
            status["last_check_at"] = str(saved["last_check_at"])
        if saved.get("masked_account_id"):
            status["masked_account_id"] = str(saved["masked_account_id"])
    return status


def probe_tws_connection(ctrl: Any, body: Mapping[str, Any]) -> TWSStatusDict:
    """Validate loopback host/port, update read-only TWS adapter, probe connection, and save safe meta."""
    host = validate_loopback_host(str(body.get("host") or ctrl.tws.host or DEFAULT_TWS_HOST))
    raw_port = body.get("port", ctrl.tws.port or DEFAULT_TWS_PORT)
    port, mode = validate_tws_port(int(raw_port), allow_live_read=ctrl.tws.allow_live_read)
    raw_mdt = body.get("market_data_type", ctrl.tws.market_data_type)
    mdt = int(raw_mdt) if str(raw_mdt) in ("1", "2", "3", "4") else ctrl.tws.market_data_type
    raw_cid = body.get("client_id", ctrl.tws.client_id)
    cid = max(1, min(999, int(raw_cid)))

    prev_offset = int(getattr(ctrl.tws, "_cid_offset", 0) or 0)
    ctrl.tws = IBKRTWSAdapter(
        IBKRTWSConfig(
            host=host,
            port=port,
            client_id=cid,
            timeout_sec=ctrl.tws.timeout_sec,
            market_data_type=mdt,
            allow_live_read=ctrl.tws.allow_live_read,
        ),
        ib_module_loader=ctrl.tws._ib_module_loader,
    )
    ctrl.tws._cid_offset = prev_offset
    ctrl.tws.account_mode = mode
    status = ctrl.tws.probe_connection()
    public_meta = {
        "connected": status["connected"],
        "account_mode": status["account_mode"],
        "masked_account_id": status["masked_account_id"],
        "host": status["host"],
        "port": status["port"],
        "market_data_type": status["market_data_type"],
        "last_check_at": status["last_check_at"],
    }
    ctrl.db.set_meta("tws_status_json", json.dumps(public_meta, allow_nan=False))
    return status


def _load_strategy_board_card(ctrl: Any, card_id: str) -> dict[str, Any]:
    raw = ctrl.db.get_meta("strategy_board_json") or "{}"
    try:
        board = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    cards = board.get("cards") if isinstance(board, dict) else []
    for c in cards or []:
        if isinstance(c, dict) and c.get("id") == card_id:
            det = c.get("details")
            return det if isinstance(det, dict) else {}
    return {}


def _resolve_custom_legs(symbol: str, raw_legs: Any) -> list[OptionLegRequestDict]:
    if not isinstance(raw_legs, list) or not raw_legs:
        raise ValueError("'legs' must be a non-empty array of option leg objects.")
    out: list[OptionLegRequestDict] = []
    for item in raw_legs:
        if not isinstance(item, Mapping):
            raise ValueError("Each item in 'legs' must be an object.")
        right_s = str(item.get("right", "P")).strip().upper()
        action_s = str(item.get("action", "BUY")).strip().upper()
        if right_s not in ("C", "P"):
            raise ValueError(f"Invalid option right '{right_s}': expected 'C' or 'P'.")
        if action_s not in ("BUY", "SELL"):
            raise ValueError(f"Invalid option action '{action_s}': expected 'BUY' or 'SELL'.")
        right_lit: Literal["C", "P"] = "C" if right_s == "C" else "P"
        action_lit: Literal["BUY", "SELL"] = "BUY" if action_s == "BUY" else "SELL"
        out.append(
            {
                "symbol": str(item.get("symbol") or symbol).strip().upper(),
                "expiry": str(item.get("expiry") or "").strip(),
                "strike": float(item["strike"]),
                "right": right_lit,
                "action": action_lit,
                "qty": max(1, int(item.get("qty", 1))),
                "label": str(item.get("label") or f"{action_lit} {float(item['strike']):g}{right_lit}"),
            }
        )
    return out


def _quote_jdb_spread(ctrl: Any, body: Mapping[str, Any]) -> LiveChainQuoteResultDict:
    symbol = str(body.get("symbol") or "").strip().upper()
    if not symbol:
        raise ValueError("Missing 'symbol' for jdb_spread quote.")
    direction = str(body.get("direction") or "short").strip().lower()
    legs = build_jdb_spread_legs(
        symbol=symbol,
        direction=direction,
        long_strike=float(body["long_strike"]),
        short_strike=float(body["short_strike"]),
        expiry=str(body.get("expiry") or "").strip() or None,
        qty=int(body.get("qty", 1)),
    )
    return quote_option_chain(
        ctrl.tws,
        symbol=symbol,
        strategy="jdb_spread",
        legs=legs,
        price_kind="debit",
        fallback_spot=float(body.get("spot") or 0.0) or None,
        fallback_iv_pct=float(body.get("iv_pct") or 28.0),
        strategy_meta={"direction": direction, "risk_usd": float(body.get("risk_usd") or 500.0)},
    )


def _quote_jade_lizard(ctrl: Any, body: Mapping[str, Any]) -> LiveChainQuoteResultDict:
    det = _load_strategy_board_card(ctrl, "jade_lizard")
    raw_tk = det.get("ticket")
    tk: dict[str, Any] = raw_tk if isinstance(raw_tk, dict) else {}
    raw_reg = det.get("regime")
    reg: dict[str, Any] = raw_reg if isinstance(raw_reg, dict) else {}
    symbol = str(body.get("symbol") or det.get("symbol") or "XSP").strip().upper()
    expiry = str(body.get("expiry") or tk.get("expiry") or "").strip()
    if not expiry:
        raise ValueError("No active Jade Lizard expiry found — run Sync All 6 or provide 'expiry' & strikes.")
    lots = max(1, int(body.get("lots") or tk.get("lots") or 1))
    legs = build_jade_lizard_legs(
        symbol=symbol,
        expiry=expiry,
        k_long_put=float(body.get("k_long_put", tk.get("k_long_put", 0.0))),
        k_short_put=float(body.get("k_short_put", tk.get("k_short_put", 0.0))),
        k_short_call=float(body.get("k_short_call", tk.get("k_short_call", 0.0))),
        k_long_call=float(body.get("k_long_call", tk.get("k_long_call", 0.0))),
        lots=lots,
    )
    return quote_option_chain(
        ctrl.tws,
        symbol=symbol,
        strategy="jade_lizard",
        legs=legs,
        price_kind="credit",
        fallback_spot=float(body.get("spot") or reg.get("spot") or 0.0) or None,
        fallback_iv_pct=float(body.get("iv_pct") or reg.get("atm_iv_pct") or 18.0),
        strategy_meta={"lots": lots},
    )


def _quote_vix_curl_b1(ctrl: Any, body: Mapping[str, Any]) -> LiveChainQuoteResultDict:
    det = _load_strategy_board_card(ctrl, "vix_curl")
    raw_b1 = det.get("b1")
    b1: dict[str, Any] = raw_b1 if isinstance(raw_b1, dict) else {}
    symbol = str(body.get("symbol") or b1.get("symbol") or "XSP").strip().upper()
    expiry = str(body.get("expiry") or b1.get("expiry") or "").strip()
    if not expiry:
        raise ValueError("No active VIX Panic Curl B1 expiry found — run Sync All 6 or provide 'expiry' & strikes.")
    qty = max(1, int(body.get("qty") or b1.get("qty") or 1))
    legs = build_vix_curl_b1_legs(
        symbol=symbol,
        expiry=expiry,
        k_short_put=float(body.get("k_short_put", b1.get("k_short", 0.0))),
        k_long_put=float(body.get("k_long_put", b1.get("k_long", 0.0))),
        qty=qty,
    )
    return quote_option_chain(
        ctrl.tws,
        symbol=symbol,
        strategy="vix_curl_b1",
        legs=legs,
        price_kind="credit",
        fallback_spot=float(body.get("spot") or det.get("spy_close") or 0.0) or None,
        fallback_iv_pct=float(body.get("iv_pct") or det.get("vix_close") or 26.0),
        strategy_meta={"qty": qty},
    )


def _quote_timeflies(ctrl: Any, body: Mapping[str, Any]) -> LiveChainQuoteResultDict:
    sig_key = str(body.get("signal_key") or "").strip()
    sig = ctrl.db.get_signal(sig_key) if sig_key else None
    pl = (sig.get("payload") or {}) if isinstance(sig, dict) else {}
    symbol = str(body.get("symbol") or (sig.get("symbol") if sig else "") or "XSP").strip().upper()
    front_exp = str(body.get("front_expiry") or pl.get("front_expiry") or "").strip()
    back_exp = str(body.get("back_expiry") or pl.get("back_expiry") or "").strip()
    combo_a = str(body.get("combo_a") or "")
    combo_b = str(body.get("combo_b") or "")
    if (not combo_a or not combo_b) and sig and "Combo A:" in str(sig.get("execution_summary") or ""):
        after_a = str(sig["execution_summary"]).split("Combo A:", 1)[1]
        if "Combo B:" in after_a:
            part_a, part_b = after_a.split("Combo B:", 1)
            combo_a = combo_a or part_a.strip().rstrip("|").strip()
            combo_b = combo_b or part_b.strip()
    if not front_exp or not back_exp:
        raise ValueError("Missing TimeFlies 'front_expiry' / 'back_expiry' (pass a valid 'signal_key' or explicit fields).")
    lots = max(1, int(body.get("lots") or pl.get("recommended_lots") or 1))
    legs = parse_timeflies_combo_legs(symbol, front_exp, back_exp, combo_a, combo_b, lots=lots)
    return quote_option_chain(
        ctrl.tws,
        symbol=symbol,
        strategy="timeflies",
        legs=legs,
        price_kind="debit",
        fallback_spot=float(body.get("spot") or (sig.get("last_price") if sig else 0.0) or 0.0) or None,
        fallback_iv_pct=float(body.get("iv_pct") or pl.get("atm_iv_pct") or 18.0),
        strategy_meta={"lots": lots},
    )


def _quote_custom(ctrl: Any, body: Mapping[str, Any]) -> LiveChainQuoteResultDict:
    symbol = str(body.get("symbol") or "").strip().upper()
    if not symbol:
        raise ValueError("Missing 'symbol' for custom quote chain.")
    legs = _resolve_custom_legs(symbol, body.get("legs"))
    pk_raw = str(body.get("price_kind") or "debit").strip().lower()
    pk: Literal["debit", "credit"] = "credit" if pk_raw == "credit" else "debit"
    return quote_option_chain(
        ctrl.tws,
        symbol=symbol,
        strategy="custom",
        legs=legs,
        price_kind=pk,
        fallback_spot=float(body.get("spot") or 0.0) or None,
        fallback_iv_pct=float(body.get("iv_pct") or 22.0),
    )


_STRATEGY_QUOTERS = {
    "jdb_spread": _quote_jdb_spread,
    "jade_lizard": _quote_jade_lizard,
    "vix_curl_b1": _quote_vix_curl_b1,
    "timeflies": _quote_timeflies,
    "custom": _quote_custom,
}


def quote_broker_chain(ctrl: Any, body: Mapping[str, Any]) -> LiveChainQuoteResultDict:
    """Resolve strategy legs (JDB / TimeFlies / Jade Lizard / VIX Curl B1 / Custom) and fetch live TWS quotes."""
    strategy = str(body.get("strategy") or "jdb_spread").strip().lower()
    fn = _STRATEGY_QUOTERS.get(strategy)
    if fn is None:
        raise ValueError(f"Unsupported strategy '{strategy}'. Expected {sorted(_STRATEGY_QUOTERS)}.")
    res = fn(ctrl, body)
    pos_path = getattr(ctrl, "positions_path", None)
    if pos_path is not None and str(res.get("pricing_source") or "").startswith("ibkr_"):
        record_quote_calibration(pos_path.parent / "quote_calibration.jsonl", res)
    return res


def refresh_open_positions_mtm(ctrl: Any) -> LiveOpenMtmResultDict:
    """Mark eligible open option spreads intraday via read-only IB Gateway / TWS and cache in SQLite meta."""
    positions = load_positions(ctrl.positions_path)
    res = mark_open_positions_tws(ctrl.tws, positions)
    open_ids = {p.id for p in positions if p.status == "open"}
    raw_prev = ctrl.db.get_meta("tws_open_marks_json") or "{}"
    try:
        prev = json.loads(raw_prev)
        merged = {k: v for k, v in prev.items() if k in open_ids} if isinstance(prev, dict) else {}
    except (ValueError, TypeError):
        merged = {}
    if res["marks"]:
        for pid, entry in res["marks"].items():
            if pid in open_ids:
                merged[pid] = entry
        ctrl.db.set_meta("tws_open_marks_json", json.dumps(merged, allow_nan=False))
    if res["connected"]:
        status = ctrl.tws.get_status()
        public_meta = {
            "connected": status["connected"],
            "account_mode": status["account_mode"],
            "masked_account_id": status["masked_account_id"],
            "host": status["host"],
            "port": status["port"],
            "market_data_type": status["market_data_type"],
            "last_check_at": status["last_check_at"],
        }
        ctrl.db.set_meta("tws_status_json", json.dumps(public_meta, allow_nan=False))
    return res
