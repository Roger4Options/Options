"""
Automated Weekly Digest & Windows Task Scheduler Helper (#5).

Provides:
  1. Thursday TimeFlies (19:30 CET / 13:30 ET) & Friday Close JDB (22:15 CET / 16:15 ET)
     structured digests dispatched via Console / Windows Balloon / Telegram / Discord.
  2. Built-in auto-scheduler hook (`maybe_run_scheduled_jobs`) called by the running
     Web App background loop so Friday post-close Slow Sync + digests run hands-free.
  3. Windows Task Scheduler (`schtasks` / PowerShell `.ps1`) generator for headless
     automation via `python run.py schedule`.
"""

from __future__ import annotations

import contextlib
import json
import logging
import re
import shlex
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from options_lab.core.calendar import is_us_early_close_day, is_us_market_holiday, to_ny_time

logger = logging.getLogger(__name__)

_SAFE_PROFILE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _resolve_digest_type(digest_type: str, now_et: datetime) -> str:
    dt = (digest_type or "auto").strip().lower()
    if dt in ("thursday_timeflies", "friday_jdb", "full"):
        return dt
    if now_et.weekday() == 3:
        return "thursday_timeflies"
    if now_et.weekday() == 4:
        return "friday_jdb"
    return "full"


def build_weekly_digest(
    ctrl: Any,
    digest_type: str = "auto",
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Build a concise operator digest (text + markdown) from the live dashboard snapshot."""
    now = now_utc or datetime.now(UTC)
    now_et = to_ny_time(now)
    date_et = now_et.strftime("%Y-%m-%d")
    resolved = _resolve_digest_type(digest_type, now_et)

    snap = ctrl.get_state()
    macro = snap.get("macro", {})
    cap = snap.get("capital", {})
    signals = snap.get("signals", [])
    pos_summary = snap.get("positions_summary", {})
    open_positions = pos_summary.get("open_positions", [])
    exposure = snap.get("directional_exposure", {})
    upcoming_macro = snap.get("upcoming_macro_events", [])
    journal = snap.get("journal", {})

    tf_sigs = [s for s in signals if s.get("sleeve") == "timeflies"]
    jdb_sigs = [s for s in signals if s.get("sleeve") == "jdb"]
    jdb_actionable = [s for s in jdb_sigs if s.get("state") in ("ENTRY_SIGNAL", "APPROACHING")]
    jdb_armed = [s for s in jdb_sigs if s.get("state") == "ARMED"]

    lines: list[str] = []
    md_lines: list[str] = []

    if resolved == "thursday_timeflies":
        title = f"[TimeFlies Digest] Thursday Entry Check ({date_et})"
    elif resolved == "friday_jdb":
        title = f"[JDB Weekly Digest] Friday Close Scan ({date_et})"
    else:
        title = f"[Options Lab Digest] Portfolio & Signals ({date_et})"

    active_prof = snap.get("active_profile", "custom")
    strat_mode = str(cap.get("strategy_mode", "barbell")).upper()
    acct_usd = float(cap.get("total_account_usd", 0.0) or 0.0)
    md_lines.append(f"# {title}")
    md_lines.append(f"Profile: `{active_prof}` (`{strat_mode}`) | Account: `${acct_usd:,.0f}`")

    # Upcoming macro events
    if upcoming_macro:
        ev_str = ", ".join(
            f"{e.get('type', e.get('event', 'EVENT'))} {e['date']} (in {e['days_away']}d)"
            for e in upcoming_macro[:3]
        )
        lines.append(f"Macro Events (8d): {ev_str}")
        md_lines.append(f"- **Macro Events (8d):** {ev_str}")

    # TimeFlies section
    if resolved in ("thursday_timeflies", "full") and tf_sigs:
        tf = tf_sigs[0]
        p = tf.get("payload") or {}
        vrp = tf.get("distance_pct")
        vrp_str = f"{float(vrp):+.1f} pts" if vrp is not None else "n/a"
        iv_val = p.get("atm_iv_pct")
        iv_s = f"{float(iv_val):.1f}%" if iv_val is not None else "n/a"
        tf_line = (
            f"TimeFlies ({tf['symbol']}): {tf.get('state', 'ARMED')} | "
            f"IV={iv_s} VRP={vrp_str} | {tf.get('execution_summary', '')}"
        )
        lines.append(tf_line)
        md_lines.append(
            f"\n## TimeFlies Sleeve\n- **{tf['symbol']}:** `{tf.get('state', 'ARMED')}` — "
            f"{tf.get('execution_summary', '')} (IV `{iv_s}`, VRP `{vrp_str}`)"
        )
        if tf.get("wait_note"):
            lines.append(f"  Note: {tf['wait_note']}")
            md_lines.append(f"- **Status Note:** {tf['wait_note']}")
        ev_risk = tf.get("event_risk") or {}
        if ev_risk.get("has_warning"):
            ev_note = ev_risk.get("note") or ev_risk.get("badge") or "Macro event risk"
            lines.append(f"  Event Warning: {ev_note}")
            md_lines.append(f"- **Event Warning:** {ev_note}")

    # JDB section
    if resolved in ("friday_jdb", "full"):
        qqq_reg = macro.get("jdb_macro_verdict") or macro.get("qqq_regime") or "UNKNOWN"
        lines.append(
            f"JDB Regime: {qqq_reg} | Actionable: {len(jdb_actionable)} | Armed: {len(jdb_armed)}"
        )
        md_lines.append(f"\n## JDB Sleeve (`{qqq_reg}`)")
        top_list = (jdb_actionable + jdb_armed)[:5]
        if top_list:
            for s in top_list:
                px = s.get("last_price")
                px_s = f"${float(px):.2f}" if px is not None else "n/a"
                trig = float(s.get("trigger_price") or 0.0)
                ev_tag = ""
                if (s.get("event_risk") or {}).get("has_warning"):
                    ev_tag = f" [WARN: {s['event_risk'].get('badge', 'EVENT')}]"
                if (s.get("correlation_risk") or {}).get("would_breach"):
                    ev_tag += f" [{s['correlation_risk']['badge']}]"
                row = (
                    f"  - {s['symbol']} ({s['setup_type']} {s['direction'].upper()}): "
                    f"{s.get('state', 'ARMED')} | Spot {px_s} vs Entry ${trig:.2f}{ev_tag}"
                )
                lines.append(row)
                md_lines.append(row)
        else:
            lines.append("  - No armed JDB setups currently.")
            md_lines.append("- No armed JDB setups currently.")

    # Portfolio & Net Beta Exposure section
    open_cnt = len(open_positions)
    net_dir = exposure.get("net_direction", "FLAT")
    long_r = float(exposure.get("long_risk_usd", 0.0))
    short_r = float(exposure.get("short_risk_usd", 0.0))
    eq_pct = float(exposure.get("equity_dominant_pct", 0.0))
    cap_pct = float(exposure.get("cap_pct", 6.0))
    unrl = journal.get("total_unrealized_pnl_usd")
    unrl_str = (f"-${abs(unrl):,.0f}" if unrl < 0 else f"+${unrl:,.0f}") if unrl is not None else "n/a"
    real_pnl = float(journal.get("total_realized_pnl_usd") or 0.0)
    real_str = f"-${abs(real_pnl):,.0f}" if real_pnl < 0 else f"+${real_pnl:,.0f}"

    lines.append(
        f"Portfolio: {open_cnt} open | Net Beta: {net_dir} (L ${long_r:,.0f} / S ${short_r:,.0f}, "
        f"CorrEq {eq_pct:.1f}%/{cap_pct:.0f}% cap) | Unrealized: {unrl_str} | Realized: {real_str}"
    )
    md_lines.append(
        f"\n## Portfolio & Exposure\n"
        f"- **Open Positions:** {open_cnt} | **Unrealized PnL:** `{unrl_str}` | **Realized PnL:** `{real_str}`\n"
        f"- **Directional Risk:** Long `${long_r:,.0f}` vs Short `${short_r:,.0f}` (`{net_dir}`) | "
        f"Correlated Equity `{eq_pct:.1f}%` (cap `{cap_pct:.1f}%`)"
    )
    if exposure.get("warning_message"):
        lines.append(f"  CORR WARNING: {exposure['warning_message']}")
        md_lines.append(f"- **Correlation Warning:** {exposure['warning_message']}")

    severity = "WARN" if (exposure.get("cap_breached") or bool(upcoming_macro)) else "INFO"
    return {
        "digest_type": resolved,
        "date_et": date_et,
        "title": title,
        "summary_text": "\n".join(lines),
        "markdown": "\n".join(md_lines),
        "severity": severity,
    }


def send_weekly_digest(
    ctrl: Any,
    digest_type: str = "auto",
    force: bool = False,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Build and dispatch a weekly digest once per day per digest type (unless force=True)."""
    digest = build_weekly_digest(ctrl, digest_type=digest_type, now_utc=now_utc)
    meta_key = f"digest_sent_{digest['digest_type']}_{digest['date_et']}"
    already = ctrl.db.get_meta(meta_key)
    if already and not force:
        return {"sent": False, "skipped_reason": "already_sent_today", "digest": digest}

    now_iso = (now_utc or datetime.now(UTC)).isoformat(timespec="seconds")
    deliveries = ctrl.notifier.send(
        title=digest["title"],
        message=digest["summary_text"],
        severity=digest["severity"],
    )
    ctrl.db.set_meta(meta_key, now_iso)
    ctrl.db.set_meta("last_digest_sent_at", now_iso)
    ctrl.db.set_meta("last_digest_type", digest["digest_type"])
    ctrl.db.add_alert(
        "INFO",
        f"DIGEST:{digest['digest_type']}:{digest['date_et']}",
        "PORTFOLIO",
        "WEEKLY_DIGEST",
        digest["title"],
        digest["summary_text"][:500],
    )
    return {"sent": True, "deliveries": deliveries, "digest": digest}


def maybe_run_scheduled_jobs(
    ctrl: Any,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """
    Built-in auto-scheduler called from the running Web App background loop.

    - Thursday 13:30–16:00 ET (19:30–22:00 CET): sends Thursday TimeFlies Digest once.
    - Friday >= 16:15 ET (22:15 CET): runs Slow Clock Weekly Sync (refresh_cache=True)
      and sends Friday Close JDB Digest once.
    """
    now = now_utc or datetime.now(UTC)
    now_et = to_ny_time(now)
    date_et = now_et.strftime("%Y-%m-%d")
    hm = (now_et.hour, now_et.minute)
    actions: list[str] = []
    op_lock = getattr(ctrl, "_op_lock", None)
    lock_ctx = op_lock if op_lock is not None else contextlib.nullcontext()
    with lock_ctx:
        # 1. Thursday TimeFlies Digest window (M6 fix: shift to 11:00-13:00 ET on early-close Thursdays like Dec 24!)
        thu_window = (
            ((11, 0) <= hm <= (13, 0))
            if is_us_early_close_day(now_et.date())
            else ((13, 30) <= hm <= (16, 0))
        )
        if now_et.weekday() == 3 and not is_us_market_holiday(now_et.date()) and thu_window:
            res = send_weekly_digest(ctrl, digest_type="thursday_timeflies", force=False, now_utc=now)
            if res.get("sent"):
                actions.append("sent_thursday_timeflies_digest")

        # 2. Friday post-close Slow Sync + JDB Weekly Digest (skip NYSE holidays like Good Friday / Christmas)
        if now_et.weekday() == 4 and not is_us_market_holiday(now_et.date()) and hm >= (16, 15):
            sync_key = f"auto_friday_sync_{date_et}"
            if not ctrl.db.get_meta(sync_key):
                ctrl.sync_now(refresh_cache=True)
                ctrl.db.set_meta(sync_key, now.isoformat(timespec="seconds"))
                actions.append("ran_friday_slow_sync")
            res = send_weekly_digest(ctrl, digest_type="friday_jdb", force=False, now_utc=now)
            if res.get("sent"):
                actions.append("sent_friday_jdb_digest")

        # 3. Mon-Thu post-close EOD sync when daily Connors RSI(2)+IBS sleeve is enabled (skip NYSE holidays)
        if now_et.weekday() in (0, 1, 2, 3) and not is_us_market_holiday(now_et.date()) and hm >= (16, 15):
            try:
                cap_meta = json.loads(ctrl.db.get_meta("capital_summary_json") or "{}")
            except (ValueError, TypeError):
                cap_meta = {}
            if cap_meta.get("enable_mean_reversion"):
                daily_key = f"auto_daily_mr_sync_{date_et}"
                if not ctrl.db.get_meta(daily_key):
                    ctrl.sync_now(refresh_cache=True)
                    ctrl.db.set_meta(daily_key, now.isoformat(timespec="seconds"))
                    actions.append("ran_daily_mr_sync")

        # 4. Periodic @JDB_trading X/RSS auto-sync (every 30 min when RSS URL or X token is configured)
        if hasattr(ctrl, "jdb_feed_sync") and hasattr(ctrl, "root_dir"):
            try:
                from options_lab.app.jdb_feed import load_social_config

                scfg = load_social_config(ctrl.root_dir)
                has_remote = bool(str(scfg.get("x_bearer_token") or "").strip() or str(scfg.get("rss_feed_url") or "").strip())
                if has_remote:
                    interval_min = max(10, int(scfg.get("poll_interval_minutes", 30) or 30))
                    last_raw = ctrl.db.get_meta("last_jdb_feed_auto_sync_ts") or ""
                    due = True
                    if last_raw:
                        try:
                            last_dt = datetime.fromisoformat(last_raw)
                            due = (now - last_dt).total_seconds() >= interval_min * 60
                        except ValueError:
                            due = True
                    if due:
                        fres = ctrl.jdb_feed_sync()
                        ctrl.db.set_meta("last_jdb_feed_auto_sync_ts", now.isoformat(timespec="seconds"))
                        actions.append(f"synced_jdb_feed(new={fres.get('new_count', 0)})")
            except (OSError, ValueError, KeyError, RuntimeError):
                logger.warning("Scheduled @JDB_trading remote feed sync failed", exc_info=True)

    return {"date_et": date_et, "actions": actions}


def build_windows_scheduler_spec(
    repo_root: Path,
    python_exe: str = "python",
    profile: str = "small_20k",
) -> dict[str, Any]:
    """Generate Windows Task Scheduler (`schtasks`) & Unix cron definitions for headless automation."""
    if not _SAFE_PROFILE_RE.match(profile):
        raise ValueError(f"Unsafe profile name for scheduler generation: '{profile}'")
    root_abs = str(repo_root.resolve())
    py = str(python_exe)
    _UNSAFE_CMD_CHARS = set('&|<>%"\r\n')
    if any(ch in _UNSAFE_CMD_CHARS for ch in root_abs) or any(ch in _UNSAFE_CMD_CHARS for ch in py):
        raise ValueError("Scheduler path or python executable contains unsafe shell metacharacters.")
    run_py_path = (repo_root / "run.py").resolve()
    use_run_py = run_py_path.is_file()
    run_py = str(run_py_path)

    def _win_tr(subcmd: str) -> str:
        # S6 + M10 fix: escape inner double-quotes as \" inside single-quoted PowerShell /TR string
        # so PowerShell 5.1 preserves paths containing spaces (e.g. C:\My Repo) when calling schtasks.exe!
        # Falls back to `-m options_lab` when run.py is absent (wheel install).
        entry = f'\\"{run_py}\\"' if use_run_py else "-m options_lab"
        inner = f'cmd /c cd /d \\"{root_abs}\\" && \\"{py}\\" {entry} {subcmd}'
        if len(inner) > 260 and use_run_py:
            # Keep /TR within Windows schtasks 261-character limit by using relative run.py after cd /d
            inner = f'cmd /c cd /d \\"{root_abs}\\" && \\"{py}\\" run.py {subcmd}'
        return "'" + inner.replace("'", "''") + "'"

    def _unix_cmd(subcmd: str) -> str:
        entry = shlex.quote(run_py) if use_run_py else "-m options_lab"
        return f"cd {shlex.quote(root_abs)} && {shlex.quote(py)} {entry} {subcmd}"

    tasks = [
        {
            "name": "OptionsLab_IntradayWatch",
            "description": "Every 5 minutes Mon-Fri: poll live intraday prices, fire entry/exit alerts, and run 16:15 ET daily MR EOD sync.",
            "schedule_summary": "Mon-Fri every 5 min (15:30-22:30 CET / 09:30-16:30 ET)",
            "command": _unix_cmd(f"watch --profile {profile} --once"),
            "schtasks_create": (
                f'schtasks /Create /F /TN "OptionsLab_IntradayWatch" '
                f'/SC WEEKLY /D MON,TUE,WED,THU,FRI /RI 5 /ST 15:30 /DU 07:00 '
                f'/TR {_win_tr(f"watch --profile {profile} --once")}'
            ),
            "schtasks_delete": 'schtasks /Delete /F /TN "OptionsLab_IntradayWatch"',
            "cron_expr": "*/5 15-22 * * 1-5",
        },
        {
            "name": "OptionsLab_ThuTimeFliesDigest",
            "description": "Thursday 19:30 CET (13:30 ET): TimeFlies VRP/IV/Event readiness digest push.",
            "schedule_summary": "Every Thursday at 19:30 local (CET)",
            "command": _unix_cmd(f"digest --profile {profile} --type thursday_timeflies --send"),
            "schtasks_create": (
                f'schtasks /Create /F /TN "OptionsLab_ThuTimeFliesDigest" '
                f'/SC WEEKLY /D THU /ST 19:30 '
                f'/TR {_win_tr(f"digest --profile {profile} --type thursday_timeflies --send")}'
            ),
            "schtasks_delete": 'schtasks /Delete /F /TN "OptionsLab_ThuTimeFliesDigest"',
            "cron_expr": "30 19 * * 4",
        },
        {
            "name": "OptionsLab_FriJDBSyncDigest",
            "description": "Friday 22:15 CET (16:15 ET): refresh weekly Yahoo bars, arm next week's JDB levels, and push digest.",
            "schedule_summary": "Every Friday at 22:15 local (CET)",
            "command": _unix_cmd(f"digest --profile {profile} --type friday_jdb --sync --send"),
            "schtasks_create": (
                f'schtasks /Create /F /TN "OptionsLab_FriJDBSyncDigest" '
                f'/SC WEEKLY /D FRI /ST 22:15 '
                f'/TR {_win_tr(f"digest --profile {profile} --type friday_jdb --sync --send")}'
            ),
            "schtasks_delete": 'schtasks /Delete /F /TN "OptionsLab_FriJDBSyncDigest"',
            "cron_expr": "15 22 * * 5",
        },
    ]
    return {"profile": profile, "repo_root": root_abs, "tasks": tasks}


def render_windows_tasks_ps1(spec: dict[str, Any], uninstall: bool = False) -> str:
    """Render a self-contained PowerShell script to install (or remove) the 3 Windows Scheduled Tasks."""
    mode = "Uninstall" if uninstall else "Install"
    lines = [
        f"# Options Lab — Windows Task Scheduler {mode} Script",
        f"# Profile: {spec['profile']} | Repo: {spec['repo_root']}",
        f"# Run in PowerShell: .\\{'uninstall' if uninstall else 'install'}_options_lab_tasks.ps1",
        "",
    ]
    for t in spec["tasks"]:
        lines.append(f"# {t['name']}: {t['description']} ({t['schedule_summary']})")
        cmd = t["schtasks_delete"] if uninstall else t["schtasks_create"]
        lines.append(cmd)
        lines.append("")
    return "\n".join(lines)


def render_unix_crontab(spec: dict[str, Any]) -> str:
    """Render portable cron entries for macOS and Linux (`crontab -e`)."""
    lines = [
        "# Options Lab — macOS / Linux Crontab Entries",
        f"# Profile: {spec['profile']} | Repo: {spec['repo_root']}",
        "# Install via: crontab -e  (paste lines below)",
        "",
    ]
    for t in spec["tasks"]:
        lines.append(f"# {t['name']}: {t['description']} ({t['schedule_summary']})")
        lines.append(f"{t['cron_expr']} {t['command']}")
        lines.append("")
    return "\n".join(lines)
