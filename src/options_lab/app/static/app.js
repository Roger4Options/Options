import {
  cleanCopy,
  esc,
  fmtUsd,
  humanCategory,
  humanInstMode,
  humanInstrument,
  humanSetup,
  isBlockedSignal,
  tip,
} from "./js/formatters.js";
import { api, createLatestGuard } from "./js/api.js";
import {
  closeDialog,
  handleDialogFocusTrap,
  openDialog,
  setOfflineBanner,
  showToast,
} from "./js/a11y.js";
import {
  renderJdbChart as renderJdbChartView,
  renderJournalCurve,
  renderTimefliesChart,
} from "./js/charts.js";
import {
  renderActionDeskView,
  renderRadarTableView,
} from "./js/action_desk.js";
import {
  createDiscoveryModule,
  renderCustomWatchlistChips,
} from "./js/discovery.js";
import { createJdbFeedModule } from "./js/jdb_feed.js";

let appState = null;
let lastStateSig = "";
let activeFilter = "ALL";
let radarQuery = "";
let lastSeenAlertId = 0;
let fillSignalKey = null;
let closePosIdPending = null;
let vizSignalKey = null;
let vizChartContext = null;
let selectedActionKey = null;
let currentActionQueue = [];
let lastArmedCount = 0;
const refreshGuard = createLatestGuard();
const chartGuard = createLatestGuard();

const TAB_STORAGE_KEY = "options_lab_active_tab";
const EXPLORE_SUB_KEY = "options_lab_explore_sub";
const VALID_TABS = ["today", "portfolio", "explore"];
let activeExploreSub = (function () {
  try {
    const saved = sessionStorage.getItem(EXPLORE_SUB_KEY);
    if (saved === "radar" || saved === "discovery" || saved === "jdbfeed") return saved;
  } catch (_) {}
  return "radar";
})();
let activeTab = (function () {
  try {
    const saved = sessionStorage.getItem(TAB_STORAGE_KEY);
    if (VALID_TABS.includes(saved)) return saved;
    if (saved === "action" || saved === "feed") return "today";
    if (saved === "positions") return "portfolio";
    if (saved === "radar") { activeExploreSub = "radar"; return "explore"; }
    if (saved === "discovery") { activeExploreSub = "discovery"; return "explore"; }
  } catch (_) {}
  return "today";
})();

  function switchExploreSub(sub) {
    activeExploreSub = (sub === "discovery" || sub === "jdbfeed") ? sub : "radar";
    try { sessionStorage.setItem(EXPLORE_SUB_KEY, activeExploreSub); } catch (_) {}
    document.querySelectorAll("#exploreModeSwitch .seg-btn").forEach(btn => {
      const on = btn.dataset.sub === activeExploreSub;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-selected", on ? "true" : "false");
    });
    document.querySelectorAll(".explore-subpanel").forEach(p => {
      p.classList.toggle("active", p.id === `explore-${activeExploreSub}`);
    });
    const hint = document.getElementById("exploreModeHint");
    if (hint) {
      if (activeExploreSub === "discovery") {
        hint.textContent = "Search any global company (like Rolls-Royce) or scan EU/UK & US leaders across all strategies";
      } else if (activeExploreSub === "jdbfeed") {
        hint.textContent = "Track @JDB_trading posts, sentiment & changes — compare every ticker against your Engine and add to Watchlist";
      } else {
        hint.textContent = "Watching armed setups from your active universe + tracked global stocks";
      }
    }
  }

  function switchTab(tabName, exploreSub = null) {
    if (tabName === "action") tabName = "today";
    if (tabName === "positions") tabName = "portfolio";
    if (tabName === "radar") { tabName = "explore"; exploreSub = "radar"; }
    if (tabName === "discovery") { tabName = "explore"; exploreSub = "discovery"; }
    if (!VALID_TABS.includes(tabName)) tabName = "today";
    activeTab = tabName;
    try { sessionStorage.setItem(TAB_STORAGE_KEY, tabName); } catch (_) {}
    document.querySelectorAll(".ws-tab").forEach(btn => {
      const on = btn.dataset.tab === tabName;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-selected", on ? "true" : "false");
    });
    document.querySelectorAll(".tab-panel").forEach(panel => {
      panel.classList.toggle("active", panel.id === `panel-${tabName}`);
    });
    if (tabName === "explore" && exploreSub) switchExploreSub(exploreSub);
  }

  function openBellDrawer() {
    openDialog(document.getElementById("bellDrawerBackdrop"));
  }
  function closeBellDrawer() {
    closeDialog(document.getElementById("bellDrawerBackdrop"));
  }

  // Restore saved tab & explore sub-view immediately on load
  switchTab(activeTab);
  switchExploreSub(activeExploreSub);
  document.getElementById("workspaceTabs").addEventListener("click", (e) => {
    const btn = e.target.closest(".ws-tab");
    if (btn && btn.dataset.tab) switchTab(btn.dataset.tab);
  });
  document.getElementById("workspaceTabs").addEventListener("keydown", (e) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    const tabs = [...document.querySelectorAll("#workspaceTabs .ws-tab")];
    const idx = tabs.indexOf(document.activeElement);
    if (idx < 0) return;
    e.preventDefault();
    const next = tabs[(idx + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
    if (next) {
      next.focus();
      switchTab(next.dataset.tab);
    }
  });
  document.getElementById("exploreModeSwitch").addEventListener("click", (e) => {
    const btn = e.target.closest(".seg-btn");
    if (btn && btn.dataset.sub) switchExploreSub(btn.dataset.sub);
  });
  document.getElementById("btnBell").onclick = openBellDrawer;
  document.getElementById("btnCloseDrawer").onclick = closeBellDrawer;
  document.getElementById("bellDrawerBackdrop").addEventListener("click", (e) => {
    if (e.target.id === "bellDrawerBackdrop") closeBellDrawer();
  });

  // Modal & drawer keyboard / backdrop UX
  function closeAllModals() {
    document.querySelectorAll(".modal-backdrop.open").forEach(m => closeDialog(m));
    closeBellDrawer();
  }
  document.addEventListener("keydown", (e) => {
    handleDialogFocusTrap(e);
    if (e.key === "Escape") {
      closeAllModals();
      return;
    }
    if ((e.key === "ArrowDown" || e.key === "ArrowUp") && activeTab === "today" && currentActionQueue.length > 0) {
      if (document.querySelector(".modal-backdrop.open") || document.getElementById("bellDrawerBackdrop").classList.contains("open")) return;
      const tag = (document.activeElement && document.activeElement.tagName) || "";
      if (["INPUT", "TEXTAREA", "SELECT"].includes(tag) || (document.activeElement && document.activeElement.isContentEditable)) return;
      e.preventDefault();
      const curIdx = Math.max(0, currentActionQueue.findIndex(s => s.signal_key === selectedActionKey));
      const nextIdx = e.key === "ArrowDown"
        ? Math.min(currentActionQueue.length - 1, curIdx + 1)
        : Math.max(0, curIdx - 1);
      if (nextIdx !== curIdx || !selectedActionKey) {
        selectedActionKey = currentActionQueue[nextIdx].signal_key;
        renderActionDesk(currentActionQueue, lastArmedCount, true);
      }
    }
  });
  document.querySelectorAll(".modal-backdrop").forEach(backdrop => {
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) closeDialog(backdrop);
    });
  });

  // Sync initial Notification button label
  if ("Notification" in window && Notification.permission === "granted") {
    document.getElementById("btnNotif").textContent = "Browser Alerts ON";
  }

  function selectActionSignal(encKey) {
    selectedActionKey = decodeURIComponent(encKey);
    renderActionDesk(currentActionQueue, lastArmedCount, false);
  }

  async function copyInspectorTicket(btn) {
    const sig = currentActionQueue.find(s => s.signal_key === selectedActionKey);
    if (!sig || !sig.execution_summary) return;
    const text = sig.execution_summary;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        const orig = btn.textContent;
        btn.textContent = "Copied \u2713";
        setTimeout(() => { btn.textContent = orig; }, 1400);
      } else {
        showToast("Clipboard API unavailable in this browser context — copy from ticket text manually.", "warn");
      }
    } catch (_) {
      showToast("Could not copy to clipboard — copy from ticket text manually.", "warn");
    }
  }

  function renderActionDesk(queue, armedCount, scrollSelected = false) {
    currentActionQueue = queue || [];
    lastArmedCount = armedCount || 0;
    selectedActionKey = renderActionDeskView({
      queue: currentActionQueue,
      armedCount: lastArmedCount,
      selectedKey: selectedActionKey,
      scrollSelected,
    });
  }

  function renderRadarTable() {
    if (!appState) return;
    renderRadarTableView({
      signals: appState.signals || [],
      activeFilter,
      radarQuery,
    });
  }

  function renderAll(state, force = false) {
    const stateSig = JSON.stringify(state);
    if (!force && stateSig === lastStateSig) return;
    lastStateSig = stateSig;
    appState = state;
    const cap = state.capital || {};
    const macro = state.macro || {};
    const pos = state.positions_summary || {};
    const sigs = state.signals || [];
    const alerts = state.alerts || [];
    const meta = state.meta || {};

    // Browser push notification for brand-new ACTION alerts
    if (alerts.length && lastSeenAlertId > 0) {
      const fresh = alerts.filter(a => a.id > lastSeenAlertId && a.severity === "ACTION");
      if (fresh.length && "Notification" in window && Notification.permission === "granted") {
        fresh.forEach(a => new Notification(a.title, { body: a.message }));
      }
    }
    if (alerts.length) lastSeenAlertId = Math.max(lastSeenAlertId, alerts[0].id);

    // Topbar Mode Pill & Live Heartbeat
    const modePill = document.getElementById("activeModePill");
    const modeText = document.getElementById("activeModeText");
    const hbText = document.getElementById("heartbeatText");
    const hasPoll = Boolean(meta.last_fast_poll_at && meta.last_fast_poll_at !== "—");
    const shortMode = cap.strategy_mode === "barbell"
      ? "Barbell"
      : (cap.strategy_mode === "timeflies_only" ? "TimeFlies" : (cap.strategy_mode === "mean_reversion_only" ? "2-Day Dips" : "JDB Only"));
    if (modePill) {
      modePill.classList.toggle("idle", !hasPoll);
      modePill.title = `Profile: ${state.active_profile} | Last poll: ${meta.last_fast_poll_at || '—'} (${meta.last_quotes_count || 0} quotes) | Last sync: ${meta.last_slow_sync_at || '—'} — Click to open Settings`;
    }
    if (modeText) modeText.textContent = `${state.active_profile} · ${fmtUsd(cap.total_account_usd)} · ${shortMode}`;
    if (hbText) hbText.textContent = hasPoll ? `· Live` : `· Idle`;

    // Profile selector (inside Settings modal)
    const sel = document.getElementById("profileSelect");
    if (sel && (!sel.options.length || sel.value !== state.active_profile)) {
      sel.innerHTML = (state.profiles || []).map(p => {
        const tag = p.strategy_mode === "barbell"
          ? "BARBELL"
          : (p.strategy_mode === "timeflies_only" ? "TIMEFLIES" : (p.strategy_mode === "mean_reversion_only" ? "2-DAY DIPS" : "JDB ONLY"));
        const instPart = (p.strategy_mode === "timeflies_only" || p.strategy_mode === "mean_reversion_only") ? "" : ` · ${p.jdb_instrument.toUpperCase()}`;
        return `<option value="${esc(p.name)}" ${p.name === state.active_profile ? "selected" : ""}>${esc(p.name)} [${tag} · ${fmtUsd(p.account)}${esc(instPart)}]</option>`;
      }).join("");
    }

    // Core counts & journal metrics
    const entries = sigs.filter(s => s.state === "ENTRY_SIGNAL");
    const approaching = sigs.filter(s => s.state === "APPROACHING");
    const activeTimeflies = sigs.filter(
      s => s.sleeve === "timeflies" && !["ENTRY_SIGNAL", "APPROACHING", "FILLED", "DISMISSED"].includes(s.state)
    );
    const armedCount = sigs.filter(s => s.state === "ARMED").length;
    const activeRadarCount = sigs.filter(s => !["FILLED", "INVALIDATED", "DISMISSED"].includes(s.state)).length;
    const queue = [...entries, ...approaching, ...activeTimeflies];
    const openPos = pos.open_positions || [];
    const unackAlerts = alerts.filter(a => !a.acknowledged).length;
    if (typeof renderCustomWatchlistChips === "function") {
      renderCustomWatchlistChips(state.custom_tickers || []);
    }
    if (typeof renderJdbFeed === "function" && state.jdb_feed) {
      renderJdbFeed(state.jdb_feed);
    }

    const jrn = state.journal || {};
    const totUnrl = jrn.total_unrealized_pnl_usd;
    const totUnrlPct = jrn.total_unrealized_pct;
    const unrlCol = totUnrl == null ? "var(--text)" : (totUnrl >= 0 ? "var(--green)" : "var(--red)");
    const unrlPrimary = totUnrl != null
      ? (totUnrlPct != null ? `${totUnrlPct >= 0 ? '+' : ''}${totUnrlPct}%` : `${totUnrl >= 0 ? '+' : ''}${fmtUsd(totUnrl)}`)
      : "—";
    const unrlSubAmt = totUnrl != null ? `${totUnrl >= 0 ? '+' : ''}${fmtUsd(totUnrl)} on BP` : "No open marks";
    const unrlValStr = totUnrl != null
      ? `${totUnrlPct != null ? (totUnrlPct >= 0 ? '+' : '') + totUnrlPct + '% on BP' : ''} (${totUnrl >= 0 ? '+' : ''}${fmtUsd(totUnrl)})`.trim()
      : "—";

    const modeLabel = cap.strategy_mode === "barbell"
      ? "BARBELL (TF + JDB)"
      : (cap.strategy_mode === "timeflies_only" ? "TIMEFLIES ONLY" : "JDB ONLY");

    const jdbUsed = Number(pos.jdb_used_risk_usd || 0);
    const jdbRem = Number(pos.jdb_remaining_risk_usd || 0);
    const jdbCapTotal = Math.max(1, jdbUsed + jdbRem);
    const jdbUsedPct = Math.min(100, Math.round((jdbUsed / jdbCapTotal) * 100));
    const jdbBarCol = jdbUsedPct >= 90 ? "var(--red)" : (jdbUsedPct >= 65 ? "var(--amber)" : "var(--text-secondary)");

    // 4 Executive KPI Cards (Heartbeat now lives cleanly in the topbar pill)
    const tfQueued = queue.filter(s => s.sleeve === "timeflies");
    const jdbQueued = queue.filter(s => s.sleeve === "jdb");
    const mrQueued = queue.filter(s => s.sleeve === "mean_reversion");
    const tfKpiTag = tfQueued.length
      ? (tfQueued[0].state === "ENTRY_SIGNAL" ? "Ready" : ((tfQueued[0].state === "BLOCKED_NEG_VRP" || tfQueued[0].state === "INVALIDATED") ? "Stand Down" : "Watching"))
      : (cap.strategy_mode === "jdb_only" || cap.strategy_mode === "mean_reversion_only" ? "Off" : "0");
    const jdbEntryCnt = jdbQueued.filter(s => s.state === "ENTRY_SIGNAL").length;
    const jdbApprCnt = jdbQueued.filter(s => s.state === "APPROACHING").length;
    const mrSubTag = cap.enable_mean_reversion ? ` · Dips: <b>${mrQueued.length}</b>` : "";

    document.getElementById("kpiGrid").innerHTML = `
      <div class="kpi" style="--accent: var(--border-strong);">
        <div class="label">Account &amp; Strategy</div>
        <div class="value">${fmtUsd(cap.total_account_usd)}</div>
        <div class="sub">${shortMode} · <b>${esc(humanInstMode(cap.jdb_instrument_mode))}</b></div>
      </div>
      <div class="kpi" style="--accent: ${entries.length ? 'var(--green)' : (queue.length ? 'var(--amber)' : 'var(--border-strong)')};">
        <div class="label">Needs Attention Today</div>
        <div class="value" style="color:${entries.length ? 'var(--green)' : 'var(--text)'}">${queue.length} <span style="font-size:13px;font-weight:600;color:var(--muted);">(${entries.length} ready)</span></div>
        <div class="sub">Income: <b>${tfKpiTag}</b> · Swings: <b>${jdbQueued.length}</b> (${jdbEntryCnt} ready / ${jdbApprCnt} near)${mrSubTag}</div>
      </div>
      <div class="kpi" style="--accent: ${totUnrl == null ? 'var(--border-strong)' : (totUnrl >= 0 ? 'var(--green)' : 'var(--red)')};">
        <div class="label">Open Return on BP ${tip("bp", "tip-down")}</div>
        <div class="value" style="color:${unrlCol};">${unrlPrimary} <span style="font-size:13px;font-weight:600;color:${unrlCol};opacity:0.88;">${totUnrl != null ? `(${totUnrl >= 0 ? '+' : ''}${fmtUsd(totUnrl)})` : ''}</span></div>
        <div class="sub">${openPos.length} open · ${jrn.has_estimated_marks ? 'Includes option est.' : 'Live mark-to-market'}</div>
      </div>
      <div class="kpi" style="--accent: ${jdbUsedPct >= 90 ? 'var(--red)' : (jdbUsedPct >= 65 ? 'var(--amber)' : 'var(--border-strong)')};">
        <div class="label">Available Risk Budget ${tip("r1", "tip-down tip-left")}</div>
        <div class="value">${fmtUsd(jdbRem)}</div>
        <div class="mini-bar"><div class="mini-bar-fill" style="width:${jdbUsedPct}%;background:${jdbBarCol};"></div></div>
        <div class="sub">1R = ${fmtUsd(cap.jdb_1r_usd)} · Used ${fmtUsd(jdbUsed)} (${pos.jdb_capacity_status === "OVER_CAP" ? "At Cap" : (pos.jdb_capacity_status || "OK")})</div>
      </div>
    `;

    // Compact Market Weather Strip
    const upMac = state.upcoming_macro_events || [];
    const macWarnHtml = upMac.length
      ? `<div class="macro-event-callout">
          <span>&#9888; Upcoming Macro Events (8d):</span>
          <span>${upMac.map(e => `${esc(e.type)} ${esc(e.date)} (${e.days_away === 0 ? 'TODAY' : 'in ' + esc(e.days_away) + 'd'})`).join('  ·  ')}</span>
        </div>`
      : "";
    const staleEntries = Object.entries(state.stale_cache_warnings || {});
    const staleWarnHtml = staleEntries.length
      ? `<div class="macro-event-callout" id="staleCacheBanner">
          <span>&#9888; Stale Historical Cache (${staleEntries.length}):</span>
          <span>${staleEntries.slice(0, 6).map(([sym, msg]) => `${esc(sym)} (${esc(msg)})`).join(' · ')}${staleEntries.length > 6 ? ` +${staleEntries.length - 6} more` : ''} — Retry Sync when online.</span>
        </div>`
      : "";
    document.getElementById("macroBanner").innerHTML = `
      <div class="macro-chips">
        <div class="macro-chip"><span class="k">Market Regime</span><span class="v">${esc(cleanCopy(macro.jdb_macro_verdict || "—"))}</span></div>
        <div class="macro-chip"><span class="k">Breadth ${tip("breadth", "tip-down")}</span><span class="v tabular">${macro.breadth_above_ema20_pct ?? "—"}% &gt; W-EMA20</span><span class="muted">· Semis &lt; EMA20: ${macro.semis_below_ema20 || "—"}</span></div>
        <div class="macro-chip"><span class="k">TimeFlies Vol / VRP ${tip("vrp", "tip-down")}</span><span class="v">${esc(cleanCopy(String(macro.timeflies_vol_verdict || "—").replace(/`/g, "")))}</span></div>
        ${macro.mr_verdict ? `<div class="macro-chip"><span class="k">2-Day Dips</span><span class="v">${esc(macro.mr_verdict)}</span></div>` : ""}
      </div>
      ${macWarnHtml}
      ${staleWarnHtml}
    `;

    // Update 3-Tab & Bell Badges
    const bToday = document.getElementById("tabBadgeToday");
    if (bToday) {
      bToday.textContent = queue.length;
      bToday.className = "tab-pill" + (entries.length ? " hot-green" : (approaching.length ? " hot-amber" : ""));
    }
    const bPort = document.getElementById("tabBadgePortfolio");
    if (bPort) bPort.textContent = openPos.length;
    const bExp = document.getElementById("tabBadgeExplore");
    if (bExp) bExp.textContent = activeRadarCount;
    const bSubR = document.getElementById("subBadgeRadar");
    if (bSubR) bSubR.textContent = activeRadarCount;

    const bellBadge = document.getElementById("bellBadge");
    if (bellBadge) {
      bellBadge.textContent = String(unackAlerts);
      bellBadge.style.display = unackAlerts > 0 ? "inline-flex" : "none";
    }
    document.getElementById("unackCountBadge").textContent = `${unackAlerts} unread`;
    const ackBtn = document.getElementById("btnAckAll");
    if (ackBtn) {
      ackBtn.disabled = unackAlerts === 0;
      ackBtn.className = unackAlerts > 0 ? "primary sm" : "ghost sm";
    }

    // TAB 1: Dedicated TimeFlies Weekly Sleeve Status Panel
    const tfHost = document.getElementById("tfStatusHost");
    if (cap.strategy_mode === "jdb_only" || cap.strategy_mode === "mean_reversion_only") {
      tfHost.innerHTML = "";
    } else {
      const tfSigs = sigs.filter(s => s.sleeve === "timeflies");
      const tfInQueue = queue.some(s => s.sleeve === "timeflies");
      if (tfInQueue) {
        tfHost.innerHTML = "";
      } else if (!tfSigs.length) {
        tfHost.innerHTML = `
          <div class="tf-status-card" style="border-left-color: var(--amber);">
            <div class="tf-status-head">
              <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
                <strong style="font-size:14px;">TimeFlies Weekly Sleeve</strong>
                <span class="badge b-approach">AWAITING SYNC</span>
              </div>
              <span class="muted">${esc(macro.timeflies_vol_verdict || "Sync setups to evaluate weekly TimeFlies VRP & IV regime.")}</span>
            </div>
          </div>`;
      } else {
        tfHost.innerHTML = tfSigs.map(s => {
          const pl = s.payload || {};
          const mr = s.max_return || {};
          const vrpVal = pl.vrp_pts != null ? pl.vrp_pts : s.distance_pct;
          const isNegVrp = s.state === "BLOCKED_NEG_VRP" || (vrpVal != null && Number(vrpVal) < 0);
          let pillText = "ARMED — WAIT THU WINDOW";
          let pillCls = "b-approach";
          let accentCol = "var(--amber)";
          if (isNegVrp) {
            pillText = "STAND DOWN — NEGATIVE VRP";
            pillCls = "b-invalid";
            accentCol = "var(--red)";
          } else if (s.state === "INVALIDATED") {
            pillText = "STAND DOWN — IV CAP BREACHED";
            pillCls = "b-invalid";
            accentCol = "var(--red)";
          } else if (s.state === "ENTRY_SIGNAL") {
            pillText = "ACTIVE / ENTER";
            pillCls = "b-entry";
            accentCol = "var(--green)";
          } else if (s.state === "BLOCKED_OPEN" || s.state === "FILLED") {
            pillText = "OPEN POSITION";
            pillCls = "b-filled";
            accentCol = "var(--purple)";
          }
          const bpUsd = pl.deployed_bp_usd || pl.recommended_bp_usd || cap.timeflies_target_bp_usd || 0;
          const vrpColor = (vrpVal != null && Number(vrpVal) < 0) ? "var(--red)" : "var(--green)";
          const evWarn = (s.event_risk && s.event_risk.has_warning)
            ? `<span class="badge b-approach" title="${esc(s.event_risk.note || '')}">&#9888; ${esc(s.event_risk.badge)}</span>`
            : (upMac.length ? `<span class="badge b-approach">&#9888; ${esc(upMac[0].type)} ${esc(upMac[0].date)}</span>` : "");
          return `
          <div class="tf-status-card" style="border-left-color: ${accentCol};">
            <div class="tf-status-head">
              <div style="display:flex;align-items:center;gap:9px;flex-wrap:wrap;">
                <strong style="font-size:14.5px;letter-spacing:-0.01em;">TimeFlies Weekly Sleeve</strong>
                <span class="badge ${pillCls}">${pillText}</span>
                <span class="badge b-neutral mono">${esc(s.symbol)} · ${esc(s.last_price)}</span>
                ${evWarn}
              </div>
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                <button type="button" class="ghost sm" data-action="open-viz" data-key="${encodeURIComponent(s.signal_key)}">Visualize Payoff Tent</button>
                ${s.state === 'ENTRY_SIGNAL' ? `<button type="button" class="success sm" data-action="open-fill" data-key="${encodeURIComponent(s.signal_key)}">Mark Filled</button>` : ''}
              </div>
            </div>
            <div class="tf-status-metrics mono">
              <div><span>Symbol / Spot</span><b>${esc(s.symbol)} · ${esc(s.last_price)}</b></div>
              <div><span>ATM IV vs Cap</span><b>${esc(pl.atm_iv_pct ?? '—')}% / &le;${esc(pl.max_iv_cap_pct ?? '—')}%</b></div>
              <div><span>VRP ${tip("vrp")}</span><b style="color:${vrpColor};">${vrpVal != null ? (Number(vrpVal) >= 0 ? '+' : '') + esc(vrpVal) + ' pts' : '—'}</b></div>
              <div><span>Deployed BP ${tip("bp")} · Max Return</span><b>${fmtUsd(bpUsd)} · <span style="color:var(--green);">+${esc(mr.return_on_bp_pct ?? 10)}%${mr.max_return_usd ? ' (+' + fmtUsd(mr.max_return_usd) + ')' : ''}</span></b></div>
              <div><span>2-DTE Breakevens ${tip("dte", "left")}</span><b>${esc(s.stop_price || '—')} – ${esc(s.target_price || '—')}</b></div>
            </div>
            <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;font-size:12px;">
              <div style="color:var(--text-secondary);">${esc(s.wait_note || macro.timeflies_vol_verdict || "")}</div>
              ${(s.event_risk && s.event_risk.note) ? `<div style="color:var(--amber);font-weight:600;">&#9888; ${esc(s.event_risk.note)}</div>` : ''}
            </div>
          </div>`;
        }).join("");
      }
    }

    // TAB 1: Action Queue (Master–Detail Split Desk)
    document.getElementById("actionCount").textContent = queue.length;
    document.getElementById("armedSummaryHint").textContent = `Monitoring ${armedCount} armed setups across watchlist`;
    renderActionDesk(queue, armedCount, false);

    // TAB 2: Watchlist Radar
    renderRadarTable();

    // Exposure Data (shared between Action Desk snapshot & Positions tab)
    const exp = state.directional_exposure || {};
    const capCol = exp.cap_breached ? "var(--red)" : (exp.near_cap ? "var(--amber)" : "var(--green)");
    const pctFill = Math.min(100, Math.round(((exp.equity_dominant_pct || 0) / Math.max(exp.cap_pct || 6, 1)) * 100));
    const exposureInnerHtml = `
      <div style="display:flex;justify-content:space-between;width:100%;flex-wrap:wrap;gap:8px;align-items:center;">
        <div><b>Net Beta Risk ${tip("beta", "right")}:</b> <span class="num" style="color:var(--green)">Long ${fmtUsd(exp.long_risk_usd)}</span> vs <span class="num" style="color:var(--red)">Short ${fmtUsd(exp.short_risk_usd)}</span> <span class="muted">(Net: <b style="color:var(--text)">${exp.net_direction || 'FLAT'} ${fmtUsd(Math.abs(exp.net_risk_usd || 0))}</b>)</span></div>
        <div class="num"><b>Correlated Equity ${tip("corr", "left")} (${exp.equity_dominant_side || 'FLAT'}):</b> <b style="color:${capCol}">${exp.equity_dominant_pct ?? 0}%</b> / ${exp.cap_pct ?? 6}% cap (${fmtUsd(exp.cap_usd)})</div>
      </div>
      <div class="exposure-bar"><div class="exposure-bar-fill" style="width:${pctFill}%;background:${capCol};"></div></div>
      ${exp.warning_message ? `<div style="color:${capCol};font-weight:600;font-size:12px;">&#9888; ${esc(exp.warning_message)}</div>` : ''}
    `;

    // Action Desk Quick Open Positions & Exposure Snapshot
    const marks = jrn.open_marks || {};
    document.getElementById("quickBetaStrip").innerHTML = `<div style="display:flex;flex-direction:column;gap:6px;font-size:12px;">${exposureInnerHtml}</div>`;
    document.getElementById("quickPosSummary").innerHTML = openPos.length
      ? `<span class="tabular"><b>${openPos.length}</b> open · Unrealized: <b style="color:${unrlCol}">${unrlValStr}</b></span>`
      : `No open positions logged yet`;
    document.getElementById("quickPosPills").innerHTML = openPos.length
      ? openPos.map(p => {
          const mk = marks[p.id] || {};
          const pCol = mk.unrealized_pnl_usd == null ? "var(--muted)" : (mk.unrealized_pnl_usd >= 0 ? "var(--green)" : "var(--red)");
          const pTxt = mk.unrealized_bp_pct != null
            ? `${mk.unrealized_bp_pct >= 0 ? '+' : ''}${mk.unrealized_bp_pct}%`
            : (mk.unrealized_pnl_usd != null ? `${mk.unrealized_pnl_usd >= 0 ? '+' : ''}${fmtUsd(mk.unrealized_pnl_usd)}` : "—");
          const qtp = mk.quick_tp_50 || {};
          const rrChip = qtp.triggered
            ? `<span class="badge b-entry" title="${esc(qtp.note || '')}">CLOSE · 50% TP</span>`
            : (mk.max_rr != null ? `<span class="muted num">Max ${esc(mk.max_rr)}x</span>` : "");
          const dteChip = mk.dte != null ? `<span class="badge ${mk.dte <= 2 ? 'b-invalid' : (mk.dte <= 14 ? 'b-approach' : 'b-neutral')}">${mk.dte}d DTE</span>` : "";
          return `<div class="qpos-pill" style="${qtp.triggered ? 'border-color:var(--green-border);' : ''}">
            <strong>${esc(p.symbol)}</strong>
            <span class="muted">${esc(p.direction.toUpperCase())} x${esc(p.qty)}</span>
            ${dteChip}
            <span class="num" style="color:${pCol};font-weight:700;">${esc(pTxt)}</span>
            ${rrChip}
          </div>`;
        }).join("")
      : "";

    // TAB 3: Positions & Journal
    const expBox = document.getElementById("betaExposureBox");
    if (expBox) {
      expBox.style.borderLeftColor = capCol;
      expBox.style.borderColor = exp.cap_breached ? "rgba(244,63,94,0.55)" : (exp.near_cap ? "rgba(245,158,11,0.45)" : "var(--border)");
      expBox.style.borderLeftWidth = "4px";
      expBox.innerHTML = exposureInnerHtml;
    }

    document.getElementById("posCount").textContent = openPos.length;
    const hdrEl = document.getElementById("posUnrlHeader");
    if (hdrEl) {
      hdrEl.style.color = unrlCol;
      hdrEl.textContent = totUnrl != null ? `· Unrealized: ${unrlValStr}` : "";
    }
    document.getElementById("posBody").innerHTML = openPos.map(p => {
      const mk = marks[p.id] || {};
      const encPid = encodeURIComponent(p.id);
      let markHtml = `<span class="muted">${esc(mk.mark_note || '—')}</span>`;
      if (mk.unrealized_pnl_usd != null) {
        const col = mk.unrealized_pnl_usd >= 0 ? "var(--green)" : "var(--red)";
        const markBadge = mk.is_estimate
          ? `<span class="badge b-approach" title="${esc(mk.mark_note)}">Est.</span>`
          : `<span class="badge b-entry" title="${esc(mk.mark_note)}">Exact</span>`;
        const pctMain = mk.unrealized_bp_pct != null ? `${mk.unrealized_bp_pct >= 0 ? '+' : ''}${mk.unrealized_bp_pct}% on BP` : `${mk.unrealized_pnl_usd >= 0 ? '+' : ''}${fmtUsd(mk.unrealized_pnl_usd)}`;
        const subDetails = `${mk.unrealized_pnl_usd >= 0 ? '+' : ''}${fmtUsd(mk.unrealized_pnl_usd)}${mk.unrealized_r != null ? ` · ${mk.unrealized_r >= 0 ? '+' : ''}${mk.unrealized_r}R` : ''}`;
        markHtml = `
          <div style="display:flex;align-items:center;justify-content:flex-end;gap:6px;flex-wrap:wrap;">
            <b style="color:${col}">${pctMain}</b>
            ${markBadge}
          </div>
          <div class="muted">${subDetails} · ${p.entry_price ? Number(p.entry_price).toFixed(2) + ' &rarr; ' : 'Live '}${mk.live_price != null ? Number(mk.live_price).toFixed(2) : '—'}</div>`;
      } else if (mk.live_price != null) {
        markHtml = `<b>${mk.live_price}</b><div class="muted">${esc(mk.mark_note)}</div>`;
      }
      const qtp = mk.quick_tp_50 || {};
      const qtpLine = qtp.triggered
        ? `<div style="margin-top:3px;"><span class="badge b-entry" title="${esc(qtp.note)}">&#10003; ${esc(qtp.badge)}</span></div>`
        : (qtp.eligible ? `<div class="muted">${esc(qtp.note)}</div>` : "");
      let maxPotHtml = `<span class="muted">${esc(mk.max_potential_note || '—')}</span>${qtpLine}`;
      if (mk.max_profit_usd != null) {
        const rrTxt = mk.max_rr != null ? `${mk.max_rr}x R/R` : '';
        const bpTxt = mk.max_return_bp_pct != null ? `+${mk.max_return_bp_pct}% BP` : '';
        maxPotHtml = `<b style="color:var(--green);">${rrTxt || bpTxt}</b><div class="muted">+${fmtUsd(mk.max_profit_usd)}${bpTxt && rrTxt ? ' · ' + bpTxt : ''}${mk.max_potential_note ? ' · ' + esc(mk.max_potential_note) : ''}</div>${qtpLine}`;
      }
      const closeBtn = qtp.triggered
        ? `<button type="button" class="success sm" data-action="close-pos" data-id="${encPid}" title="${esc(qtp.note)}">Close (+50% TP)</button>`
        : `<button type="button" class="danger sm" data-action="close-pos" data-id="${encPid}">Close</button>`;
      return `
      <tr style="${qtp.triggered ? 'background:rgba(34,197,94,0.06);' : ''}">
        <td class="mono"><b>${esc(p.id)}</b><div class="muted">${esc(p.sleeve.toUpperCase())} · ${esc(p.entry_date)}</div></td>
        <td><strong style="color:#fff;">${esc(p.symbol)}</strong><div class="muted">${esc(humanCategory(p.category))}</div></td>
        <td class="nowrap">${esc(humanInstrument(p.instrument))} <span class="badge b-neutral">${esc(p.direction.toUpperCase())} x${p.qty}</span>${mk.dte_label ? ` <span class="badge ${mk.dte <= 2 ? 'b-invalid' : (mk.dte <= 14 ? 'b-approach' : 'b-neutral')}">${esc(mk.dte_label)}</span>` : ''}</td>
        <td class="mono right nowrap">${fmtUsd(p.buying_power_usd)} <span class="muted">/ ${fmtUsd(p.risk_usd)}</span></td>
        <td class="mono right nowrap">${markHtml}</td>
        <td class="mono right">${maxPotHtml}</td>
        <td class="mono right nowrap">${p.stop_price ?? '—'} / ${p.k1_price ?? '—'} / ${p.target_price ?? (esc(p.exit_by_date) || '—')}</td>
        <td class="right" style="white-space:nowrap;">
          <button type="button" class="primary sm" style="margin-right:4px;" data-action="open-pos-viz" data-id="${encPid}">Chart</button>${closeBtn}
        </td>
      </tr>`;
    }).join("") || `<tr><td colspan="8" class="muted" style="text-align:center;padding:26px;">No open live positions yet. Click "Mark Filled" on any entry signal to log one.</td></tr>`;

    // Performance Journal KPIs, Realized Equity Curve & Closed Trades
    const tfStat = (jrn.by_sleeve || {}).timeflies || { trades: 0, pnl: 0 };
    const jdbStat = (jrn.by_sleeve || {}).jdb || { trades: 0, pnl: 0 };
    const mrStat = (jrn.by_sleeve || {}).mean_reversion || { trades: 0, pnl: 0 };
    const mrTot = (mrStat.pnl || 0) + (mrStat.unrealized_pnl_usd || 0);
    const showMrAttr = cap.enable_mean_reversion || (mrStat.open_count || 0) > 0 || (mrStat.trades || 0) > 0;
    const closedCnt = jrn.closed_count || 0;
    const realUsd = jrn.total_realized_pnl_usd || 0;
    const rCol = closedCnt === 0 ? "var(--text)" : (realUsd >= 0 ? "var(--green)" : "var(--red)");
    const rAccent = closedCnt === 0 ? "var(--border-strong)" : rCol;
    const rPct = jrn.total_realized_return_pct || 0;
    document.getElementById("journalKpis").innerHTML = `
      <div class="kpi" style="--accent: ${rAccent};">
        <div class="label">Total Realized Return</div>
        <div class="value" style="color:${rCol}">${closedCnt === 0 ? '—' : `${rPct >= 0 ? '+' : ''}${rPct}% <span style="font-size:13.5px;font-weight:600;">(${realUsd >= 0 ? '+' : ''}${fmtUsd(realUsd)})</span>`}</div>
        <div class="sub">${closedCnt === 0 ? 'No closed trades yet' : `${closedCnt} closed (${jrn.wins || 0}W / ${jrn.losses || 0}L)`}</div>
      </div>
      <div class="kpi" style="--accent: var(--border-strong);">
        <div class="label">Win Rate &amp; Profit Factor ${tip("pf")}</div>
        <div class="value">${closedCnt === 0 ? '—' : `${jrn.win_rate_pct || 0}% · PF ${jrn.profit_factor || 0}`}</div>
        <div class="sub">${closedCnt === 0 ? 'Closes after your first completed trade' : `Avg R: ${(jrn.avg_r || 0) >= 0 ? '+' : ''}${jrn.avg_r || 0}R · Max DD: ${fmtUsd(jrn.max_drawdown_usd)}`}</div>
      </div>
      <div class="kpi" style="--accent: var(--border-strong);">
        <div class="label">Sleeve Attribution (Realized + Open)</div>
        <div class="value" style="font-size:14.5px;">TF ${((tfStat.pnl || 0) + (tfStat.unrealized_pnl_usd || 0)) >= 0 ? '+' : ''}${fmtUsd((tfStat.pnl || 0) + (tfStat.unrealized_pnl_usd || 0))} · JDB ${((jdbStat.pnl || 0) + (jdbStat.unrealized_pnl_usd || 0)) >= 0 ? '+' : ''}${fmtUsd((jdbStat.pnl || 0) + (jdbStat.unrealized_pnl_usd || 0))}${showMrAttr ? ` · MR ${mrTot >= 0 ? '+' : ''}${fmtUsd(mrTot)}` : ''}</div>
        <div class="sub">TF: ${tfStat.open_count || 0} open · JDB: ${jdbStat.open_count || 0} open${showMrAttr ? ` · MR: ${mrStat.open_count || 0} open` : ''}</div>
      </div>
      <div class="kpi" style="--accent: ${unrlCol};">
        <div class="label">Current Unrealized (All Open)</div>
        <div class="value" style="color:${unrlCol};font-size:18px;">${unrlValStr}</div>
        <div class="sub">${jrn.has_estimated_marks ? 'Linear/Fut exact · Options BS/tent est.' : 'Live mark-to-market'}</div>
      </div>
    `;
    renderJournalCurve(jrn.equity_curve || []);
    document.getElementById("closedBody").innerHTML = (jrn.closed_trades || []).map(tr => {
      const col = tr.realized_pnl_usd >= 0 ? "var(--green)" : "var(--red)";
      return `<tr>
        <td class="mono">${esc(tr.exit_date)}</td>
        <td><b>${esc(tr.symbol)}</b> <span class="muted">(${esc(tr.sleeve.toUpperCase())})</span></td>
        <td>${esc(humanInstrument(tr.instrument))} x${esc(tr.qty)}</td>
        <td class="mono right">${fmtUsd(tr.risk_usd)}</td>
        <td class="mono right" style="color:${col}"><b>${tr.return_pct >= 0 ? '+' : ''}${tr.return_pct}%</b> <span class="muted">(${tr.realized_pnl_usd >= 0 ? '+' : ''}${fmtUsd(tr.realized_pnl_usd)})</span></td>
      </tr>`;
    }).join("") || `<tr><td colspan="5" class="muted" style="text-align:center;padding:26px;">No closed trades yet. Close an open position to build your live equity curve.</td></tr>`;

    // TAB 4: Alerts Feed
    document.getElementById("alertList").innerHTML = alerts.map(a => `
      <div class="alert-item ${esc(a.severity)} ${a.acknowledged ? 'ack' : ''}">
        <div class="alert-head">
          <div style="display:flex;align-items:center;gap:8px;">
            <span class="badge ${a.severity === 'ACTION' ? 'b-entry' : ((a.severity === 'WARN' || a.severity === 'WARNING') ? 'b-approach' : 'b-armed')}">${esc(a.severity)}</span>
            <strong>${esc(a.title)}</strong>
          </div>
          <span class="muted mono">${esc(a.created_at)}</span>
        </div>
        <div style="color:var(--text-secondary);line-height:1.45;">${esc(a.message)}</div>
      </div>
    `).join("") || `<div class="muted" style="padding:26px;text-align:center;">No signal events logged yet.</div>`;
  }

  async function openVizModal(encKey) {
    const key = decodeURIComponent(encKey);
    const req = chartGuard.next();
    vizSignalKey = key;
    vizChartContext = null;
    const fillBtn = document.getElementById("btnVizFill");
    const sigObj = appState && (appState.signals || []).find(x => x.signal_key === key);
    const blocked = isBlockedSignal(sigObj);
    fillBtn.style.display = "inline-flex";
    fillBtn.className = blocked ? "warn-override" : "success";
    fillBtn.innerHTML = blocked ? "Override &amp; Fill &#9888;" : "Mark Filled &rarr; Log Trade";
    document.getElementById("spreadAuditPanel").style.display = "none";
    document.getElementById("spreadAuditResult").textContent = "";
    document.getElementById("vizTitle").textContent = "Loading Entry Visualization...";
    document.getElementById("vizSubtitle").textContent = "";
    document.getElementById("vizMetrics").innerHTML = "";
    document.getElementById("vizLegend").innerHTML = "";
    document.getElementById("vizSvgHost").innerHTML = `<div class="muted" style="padding:36px;text-align:center;">Fetching OHLC / payoff data...</div>`;
    document.getElementById("vizTicket").textContent = "";
    openDialog(document.getElementById("vizModal"));
    try {
      const res = await api(`/api/signals/chart?key=${encodeURIComponent(key)}`, "GET", null, { signal: req.signal });
      if (!chartGuard.isCurrent(req.id)) return;
      const c = res.chart;
      if (c.chart_type === "timeflies_payoff") renderTimefliesChart(c);
      else renderJdbChart(c);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (!chartGuard.isCurrent(req.id)) return;
      document.getElementById("vizSvgHost").innerHTML = `<div style="color:var(--red);padding:20px;">Error: ${esc(err.message)}</div>`;
    }
  }

  async function openPositionVizModal(posId) {
    const req = chartGuard.next();
    vizSignalKey = null;
    vizChartContext = null;
    document.getElementById("btnVizFill").style.display = "none";
    document.getElementById("spreadAuditPanel").style.display = "none";
    document.getElementById("spreadAuditResult").textContent = "";
    document.getElementById("vizTitle").textContent = `Loading Open Position Chart (${posId})...`;
    document.getElementById("vizSubtitle").textContent = "";
    document.getElementById("vizMetrics").innerHTML = "";
    document.getElementById("vizLegend").innerHTML = "";
    document.getElementById("vizSvgHost").innerHTML = `<div class="muted" style="padding:36px;text-align:center;">Fetching live position chart...</div>`;
    document.getElementById("vizTicket").textContent = "";
    openDialog(document.getElementById("vizModal"));
    try {
      const res = await api(`/api/positions/chart?id=${encodeURIComponent(posId)}`, "GET", null, { signal: req.signal });
      if (!chartGuard.isCurrent(req.id)) return;
      const c = res.chart;
      if (c.chart_type === "timeflies_payoff") renderTimefliesChart(c);
      else renderJdbChart(c);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (!chartGuard.isCurrent(req.id)) return;
      document.getElementById("vizSvgHost").innerHTML = `<div style="color:var(--red);padding:20px;">Error: ${esc(err.message)}</div>`;
    }
  }

  function renderJdbChart(c) {
    renderJdbChartView(c, {
      onContext: (ctx) => { vizChartContext = ctx; },
      onApplyPreset: (idx) => applySpreadPreset(idx),
    });
  }

  function applySpreadPreset(idx) {
    if (!vizChartContext || !vizChartContext.spread_suggestions || !vizChartContext.spread_suggestions[idx]) return;
    const s = vizChartContext.spread_suggestions[idx];
    document.getElementById("saKLong").value = s.long_strike;
    document.getElementById("saKShort").value = s.short_strike;
    const estL = Math.max(0.20, +(s.est_debit * 1.45).toFixed(2));
    const estS = Math.max(0.05, +(estL - s.est_debit).toFixed(2));
    document.getElementById("saLBid").value = +(estL * 0.97).toFixed(2);
    document.getElementById("saLAsk").value = +(estL * 1.03).toFixed(2);
    document.getElementById("saSBid").value = +(estS * 0.96).toFixed(2);
    document.getElementById("saSAsk").value = +(estS * 1.04).toFixed(2);
    document.getElementById("spreadAuditResult").textContent = "Preset loaded — replace Bid/Ask with live broker quotes and click Audit.";
  }

  document.getElementById("btnRunSpreadAudit").onclick = async () => {
    if (!vizChartContext) return;
    const risk1r = (appState && appState.capital && appState.capital.jdb_1r_usd) ? appState.capital.jdb_1r_usd : 500;
    try {
      const res = await api("/api/tools/spread-check", "POST", {
        direction: vizChartContext.direction,
        long_strike: parseFloat(document.getElementById("saKLong").value),
        short_strike: parseFloat(document.getElementById("saKShort").value),
        long_bid: parseFloat(document.getElementById("saLBid").value),
        long_ask: parseFloat(document.getElementById("saLAsk").value),
        short_bid: parseFloat(document.getElementById("saSBid").value),
        short_ask: parseFloat(document.getElementById("saSAsk").value),
        risk_usd: risk1r,
      });
      const a = res.audit;
      const col = a.verdict.startsWith("PASS") ? "var(--green)" : "var(--red)";
      document.getElementById("spreadAuditResult").innerHTML =
        `<b style="color:${col}">[${esc(a.verdict)}]</b> Mid Debit $${esc(a.mid_debit)} (Worst $${esc(a.worst_debit)}) · R/R <b>${esc(a.rr_mid)}x</b> (Worst ${esc(a.rr_worst)}x) · Half-Spread ${esc(a.max_half_spread_pct)}% · BE ${esc(a.breakeven_mid)} · <b>${esc(a.contracts_1r)}x</b> for 1R ($${esc(a.total_risk_usd)})`;
    } catch (err) {
      document.getElementById("spreadAuditResult").innerHTML = `<span style="color:var(--red)">${esc(err.message)}</span>`;
    }
  };

  document.getElementById("btnCloseViz").onclick = () => closeDialog(document.getElementById("vizModal"));
  document.getElementById("btnVizFill").onclick = () => {
    closeDialog(document.getElementById("vizModal"));
    if (vizSignalKey) openFillModal(encodeURIComponent(vizSignalKey));
  };

  function syncFillComboVisibility() {
    const isTf = document.getElementById("fInstrument").value === "option_5leg";
    document.getElementById("tfComboBpBox").style.display = isTf ? "block" : "none";
  }

  function recalcComboBp() {
    const a = parseFloat(document.getElementById("fComboABp").value) || 0;
    const b = parseFloat(document.getElementById("fComboBBp").value) || 0;
    const tot = Math.round((a + b) * 100) / 100;
    if (tot > 0) {
      const tp = Math.round(tot * 0.10);
      const sl = Math.round(tot * 0.18);
      document.getElementById("fBp").value = Math.round(tot);
      document.getElementById("fRisk").value = sl;
      document.getElementById("tfComboSummary").innerHTML =
        `Total BP: <b style="color:var(--text);">${fmtUsd(tot)}</b> · <span style="color:var(--green);">+10% TP: +${fmtUsd(tp)}</span> · <span style="color:var(--red);">-18% SL: -${fmtUsd(sl)}</span>`;
    } else {
      document.getElementById("tfComboSummary").textContent = "Enter Combo A & Combo B BP to auto-sum Total BP & -18% SL";
    }
  }
  document.getElementById("fInstrument").onchange = syncFillComboVisibility;
  document.getElementById("fComboABp").oninput = recalcComboBp;
  document.getElementById("fComboBBp").oninput = recalcComboBp;

  function openFillModal(encKey) {
    const key = decodeURIComponent(encKey);
    const sig = (appState.signals || []).find(s => s.signal_key === key);
    if (!sig) return;
    fillSignalKey = key;
    const pl = sig.payload || {};
    document.getElementById("fillTitle").textContent = `Log Filled Trade: ${sig.symbol} (${humanSetup(sig.setup_type)})`;
    document.getElementById("fillTicketPreview").textContent = sig.execution_summary;
    const instVal = pl.recommended_instrument || (sig.sleeve === "timeflies" ? "option_5leg" : "option_spread");
    document.getElementById("fInstrument").value = instVal;
    const rawRecQty = pl.recommended_qty != null ? Number(pl.recommended_qty) : (pl.recommended_lots != null ? Number(pl.recommended_lots) : 1);
    document.getElementById("fQty").value = Number.isFinite(rawRecQty) ? rawRecQty : 1;
    if (rawRecQty <= 0) {
      document.getElementById("fillTicketPreview").textContent = `⚠ WARNING: Recommended size is 0 (1 share/contract exceeds your 1R risk budget). ${sig.execution_summary}`;
    }
    document.getElementById("fBp").value = Math.round(pl.recommended_bp_usd || pl.deployed_bp_usd || pl.default_risk_usd || 500);
    document.getElementById("fRisk").value = Math.round(pl.recommended_risk_usd || pl.risk_usd || pl.default_risk_usd || 500);
    document.getElementById("fComboABp").value = "";
    document.getElementById("fComboBBp").value = "";
    document.getElementById("fEntry").value = sig.last_price || sig.trigger_price || 0;
    document.getElementById("fStop").value = sig.stop_price || 0;
    document.getElementById("fNotes").value = sig.execution_summary.slice(0, 180);
    syncFillComboVisibility();
    recalcComboBp();
    openDialog(document.getElementById("fillModal"));
  }

  async function dismissSig(encKey) {
    try {
      const key = decodeURIComponent(encKey);
      const res = await api("/api/signals/dismiss", "POST", { signal_key: key });
      renderAll(res.state);
      showToast("Signal dismissed.", "info");
    } catch (err) {
      showToast(err.message || "Failed to dismiss signal.", "error");
    }
  }

  function closePos(id) {
    closePosIdPending = id;
    document.getElementById("closePosTitle").textContent = `Close Position ${id}`;
    document.getElementById("closePosSubtitle").textContent = "Record your realized net PnL (after broker commissions) to log this trade in the Journal.";
    document.getElementById("closePosPnl").value = "0";
    openDialog(document.getElementById("closePosModal"));
  }
  document.getElementById("btnCancelClosePos").onclick = () => {
    closePosIdPending = null;
    closeDialog(document.getElementById("closePosModal"));
  };
  document.getElementById("btnConfirmClosePos").onclick = async (e) => {
    if (!closePosIdPending) return;
    const pnl = parseFloat(document.getElementById("closePosPnl").value);
    if (Number.isNaN(pnl) || !Number.isFinite(pnl)) {
      showToast("Please enter a valid numeric PnL value.", "error");
      return;
    }
    const btn = e.currentTarget;
    const orig = btn.textContent;
    btn.disabled = true; btn.textContent = "Closing...";
    try {
      const res = await api("/api/positions/close", "POST", { id: closePosIdPending, pnl });
      const closedId = closePosIdPending;
      closePosIdPending = null;
      closeDialog(document.getElementById("closePosModal"));
      renderAll(res.state, true);
      showToast(`Closed ${closedId} (${pnl >= 0 ? "+" : ""}${fmtUsd(pnl)}).`, "success");
    } catch (err) {
      showToast(err.message || "Failed to close position.", "error");
    } finally {
      btn.disabled = false; btn.textContent = orig;
    }
  };

  function updateCustomVisibility() {
    const st = document.getElementById("cStrategy").value;
    document.getElementById("rowTfCap").style.display = st === "both" ? "block" : "none";
    document.getElementById("rowTfBp").style.display = (st === "both" || st === "timeflies") ? "block" : "none";
    document.getElementById("rowJdbRisk").style.display = (st === "both" || st === "jdb" || st === "mean_reversion") ? "block" : "none";
    document.getElementById("rowJdbInst").style.display = (st === "both" || st === "jdb") ? "block" : "none";
    document.getElementById("rowEnableMr").style.display = st === "mean_reversion" ? "none" : "block";
  }
  function openSettingsModal() {
    const cap = (appState && appState.capital) || {};
    if (cap.total_account_usd) document.getElementById("cAccount").value = Math.round(cap.total_account_usd);
    if (cap.timeflies_cash_sleeve_usd) document.getElementById("cTfCap").value = Math.round(cap.timeflies_cash_sleeve_usd);
    if (cap.timeflies_target_bp_usd) document.getElementById("cTfBp").value = Math.round(cap.timeflies_target_bp_usd);
    if (cap.jdb_risk_pct != null && Number(cap.jdb_risk_pct) > 0) {
      document.getElementById("cJdbRisk").value = Number(cap.jdb_risk_pct).toFixed(1);
    } else if (cap.jdb_1r_usd && cap.jdb_sleeve_usd) {
      document.getElementById("cJdbRisk").value = ((cap.jdb_1r_usd / cap.jdb_sleeve_usd) * 100).toFixed(1);
    }
    if (cap.jdb_instrument_mode) document.getElementById("cJdbInst").value = cap.jdb_instrument_mode;
    if (cap.strategy_mode) {
      const sm = cap.strategy_mode === "barbell" ? "both" : (cap.strategy_mode === "jdb_only" ? "jdb" : (cap.strategy_mode === "timeflies_only" ? "timeflies" : "mean_reversion"));
      document.getElementById("cStrategy").value = sm;
    }
    if (cap.enable_mean_reversion != null) document.getElementById("cEnableMr").checked = Boolean(cap.enable_mean_reversion);
    const wlSel = document.getElementById("cWatchlist");
    if (wlSel && appState && appState.active_watchlist) {
      const targetWl = String(appState.active_watchlist);
      if ([...wlSel.options].some(o => o.value === targetWl)) wlSel.value = targetWl;
    }
    updateCustomVisibility();
    openDialog(document.getElementById("settingsModal"));
  }
  function closeSettingsModal() {
    closeDialog(document.getElementById("settingsModal"));
  }
  document.getElementById("cStrategy").onchange = updateCustomVisibility;
  document.getElementById("btnSettings").onclick = openSettingsModal;
  document.getElementById("activeModePill").onclick = openSettingsModal;
  document.getElementById("btnCloseSettings").onclick = closeSettingsModal;
  document.getElementById("btnCancelCustom").onclick = closeSettingsModal;
  document.getElementById("btnApplyCustom").onclick = async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true; btn.textContent = "Syncing...";
    try {
      const stVal = document.getElementById("cStrategy").value;
      const res = await api("/api/custom-sync", "POST", {
        strategy: stVal,
        enable_mean_reversion: stVal === "mean_reversion" ? true : document.getElementById("cEnableMr").checked,
        account: parseFloat(document.getElementById("cAccount").value) || 20000,
        timeflies_capital: parseFloat(document.getElementById("cTfCap").value) || 3000,
        timeflies_bp: parseFloat(document.getElementById("cTfBp").value) || 1000,
        jdb_risk: (parseFloat(document.getElementById("cJdbRisk").value) || 2.0) / 100.0,
        jdb_instrument: document.getElementById("cJdbInst").value,
        watchlist: document.getElementById("cWatchlist").value,
        refresh_cache: document.getElementById("chkRefresh").checked,
      });
      closeSettingsModal();
      renderAll(res.state);
      showToast("Custom strategy & watchlist synced.", "success");
    } catch (err) { showToast(err.message, "error"); }
    finally { btn.disabled = false; btn.textContent = "Apply Custom Setup & Sync"; }
  };

  document.getElementById("btnCancelFill").onclick = () => closeDialog(document.getElementById("fillModal"));
  document.getElementById("btnConfirmFill").onclick = async (e) => {
    const btn = e.currentTarget;
    if (btn.disabled) return;
    const origTxt = btn.textContent;
    btn.disabled = true;
    btn.textContent = "Saving...";
    try {
      const comboA = parseFloat(document.getElementById("fComboABp").value) || 0;
      const comboB = parseFloat(document.getElementById("fComboBBp").value) || 0;
      const res = await api("/api/signals/fill", "POST", {
        signal_key: fillSignalKey,
        instrument: document.getElementById("fInstrument").value,
        qty: parseInt(document.getElementById("fQty").value, 10) || 1,
        buying_power_usd: parseFloat(document.getElementById("fBp").value) || 0,
        combo_a_bp_usd: comboA > 0 ? comboA : undefined,
        combo_b_bp_usd: comboB > 0 ? comboB : undefined,
        risk_usd: parseFloat(document.getElementById("fRisk").value) || 0,
        entry_price: parseFloat(document.getElementById("fEntry").value) || 0,
        stop_price: parseFloat(document.getElementById("fStop").value) || 0,
        notes: document.getElementById("fNotes").value,
      });
      closeDialog(document.getElementById("fillModal"));
      renderAll(res.state, true);
      showToast("Trade logged in Portfolio.", "success");
    } catch (err) { showToast(err.message, "error"); }
    finally {
      btn.disabled = false;
      btn.textContent = origTxt;
    }
  };

  document.getElementById("btnPoll").onclick = async (e) => {
    const btn = e.currentTarget;
    const orig = btn.innerHTML;
    btn.disabled = true; btn.textContent = "Polling...";
    try {
      renderAll((await api("/api/poll", "POST")).state);
      setOfflineBanner("");
    } catch (err) { showToast(err.message, "error"); }
    finally { btn.disabled = false; btn.innerHTML = orig; }
  };

  document.getElementById("btnSync").onclick = async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true; btn.textContent = "Syncing...";
    try {
      const profile = document.getElementById("profileSelect").value;
      const refresh_cache = document.getElementById("chkRefresh").checked;
      renderAll((await api("/api/sync", "POST", { profile, refresh_cache })).state);
      closeSettingsModal();
      showToast(`Synced setups for ${profile}.`, "success");
    } catch (err) { showToast(err.message, "error"); }
    finally { btn.disabled = false; btn.textContent = "Sync Setups"; }
  };

  document.getElementById("profileSelect").onchange = async (e) => {
    const profile = e.target.value;
    document.getElementById("btnSync").disabled = true;
    try {
      await api("/api/sync", "POST", { profile, refresh_cache: false });
      renderAll((await api("/api/poll", "POST")).state);
      closeSettingsModal();
      showToast(`Switched active profile to ${profile}.`, "success");
    } catch (err) { showToast(err.message, "error"); }
    finally { document.getElementById("btnSync").disabled = false; }
  };

  async function runSendDigest(btn) {
    const orig = btn.textContent;
    btn.disabled = true; btn.textContent = "Sending...";
    try {
      const res = await api("/api/actions/send-digest", "POST", { digest_type: "auto", force: true });
      renderAll(res.state);
      showToast(`${res.result.digest.title} sent.`, "success", 6000);
    } catch (err) { showToast(err.message, "error"); }
    finally { btn.disabled = false; btn.textContent = orig; }
  }
  document.getElementById("btnFeedDigest").onclick = (e) => runSendDigest(e.currentTarget);

  document.getElementById("btnAckAll").onclick = async () => {
    try {
      renderAll((await api("/api/alerts/ack", "POST", {})).state);
      showToast("All alerts marked read.", "info");
    } catch (err) { showToast(err.message, "error"); }
  };

  document.getElementById("btnNotif").onclick = async () => {
    if (!("Notification" in window)) {
      showToast("Browser notifications are unavailable in this browser.", "warn");
      return;
    }
    const perm = await Notification.requestPermission();
    document.getElementById("btnNotif").textContent = perm === "granted" ? "Browser Alerts ON" : "Browser Alerts Blocked";
  };

  document.getElementById("filterTabs").onclick = (e) => {
    if (!e.target.classList.contains("tab")) return;
    document.querySelectorAll("#filterTabs .tab").forEach(t => t.classList.remove("active"));
    e.target.classList.add("active");
    activeFilter = e.target.dataset.filter;
    renderRadarTable();
  };

  document.getElementById("radarSearch").addEventListener("input", (e) => {
    radarQuery = e.target.value || "";
    renderRadarTable();
  });

  // ── GLOBAL DISCOVERY & @JDB_TRADING FEED MODULES ─────────────────────────────
  const discoveryMod = createDiscoveryModule({
    api,
    showToast,
    openDialog,
    renderAll,
    chartGuard,
    onRenderJdbChart: renderJdbChart,
    onResetViz: () => {
      vizSignalKey = null;
      vizChartContext = null;
    },
  });
  discoveryMod.bindEvents();
  const { manageCustomTicker, openDiscoveryChart, inspectGlobalSymbol } = discoveryMod;

  const jdbFeedMod = createJdbFeedModule({ api, showToast, renderAll });
  jdbFeedMod.bindEvents();
  const { renderJdbFeed, deleteJdbPostItem } = jdbFeedMod;

  // ── SINGLE DELEGATED EVENT DISPATCHER (CSP script-src 'self', zero inline onclick) ─
  function dispatchDataAction(el, e) {
    const action = el.dataset.action;
    if (!action) return;
    if (el.tagName === "A") e.preventDefault();
    switch (action) {
      case "switch-tab":
        switchTab(el.dataset.tab || "today", el.dataset.sub || null);
        break;
      case "select-signal":
        if (el.dataset.key) selectActionSignal(el.dataset.key);
        break;
      case "open-viz":
        if (el.dataset.key) openVizModal(el.dataset.key);
        break;
      case "open-pos-viz":
        if (el.dataset.id) openPositionVizModal(decodeURIComponent(el.dataset.id));
        break;
      case "open-fill":
        if (el.dataset.key) openFillModal(el.dataset.key);
        break;
      case "dismiss-sig":
        if (el.dataset.key) dismissSig(el.dataset.key);
        break;
      case "close-pos":
        if (el.dataset.id) closePos(decodeURIComponent(el.dataset.id));
        break;
      case "copy-ticket":
        copyInspectorTicket(el);
        break;
      case "apply-spread-preset":
        applySpreadPreset(Number(el.dataset.idx || 0));
        break;
      case "inspect-symbol":
        if (el.dataset.sym) inspectGlobalSymbol(decodeURIComponent(el.dataset.sym));
        break;
      case "open-disc-chart":
        if (el.dataset.sym) openDiscoveryChart(decodeURIComponent(el.dataset.sym));
        break;
      case "manage-custom":
        if (el.dataset.sym) {
          manageCustomTicker(
            el.dataset.op || "add",
            decodeURIComponent(el.dataset.sym),
            decodeURIComponent(el.dataset.cat || "Custom_Discovery"),
            decodeURIComponent(el.dataset.note || ""),
          );
        }
        break;
      case "delete-jdb-post":
        if (el.dataset.id) deleteJdbPostItem(decodeURIComponent(el.dataset.id));
        break;
      default:
        break;
    }
  }

  document.addEventListener("click", (e) => {
    const el = e.target.closest("[data-action]");
    if (el) dispatchDataAction(el, e);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    const el = e.target.closest("[data-action]");
    if (!el || el.tagName === "BUTTON" || el.tagName === "A") return;
    e.preventDefault();
    dispatchDataAction(el, e);
  });

  async function refresh() {
    if (document.visibilityState === "hidden") return;
    const req = refreshGuard.next();
    try {
      const state = await api("/api/state", "GET", null, { signal: req.signal, timeoutMs: 20000 });
      if (!refreshGuard.isCurrent(req.id)) return;
      setOfflineBanner("");
      renderAll(state);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (!refreshGuard.isCurrent(req.id)) return;
      setOfflineBanner(`Connection issue — showing last cached view (${err.message || "server unreachable"}).`);
    }
  }
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") refresh();
  });
  refresh();
  setInterval(refresh, 15000);
