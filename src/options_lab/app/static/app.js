import {
  cleanCopy,
  esc,
  fmtUsd,
  humanInstMode,
  isBlockedSignal,
  safeDecode,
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
import {
  renderAlertsFeedList,
  renderPortfolioAndRisk,
  renderTimefliesStatusCard,
} from "./js/portfolio.js";
import { createModalsModule } from "./js/modals.js";
import { renderStrategyBoardView } from "./js/strategy_board.js";

let appState = null;
let lastStateSig = "";
let activeFilter = "ALL";
let selectedStrategyDetail = null;
let activeTodaySleeve = null;
let boardSaveBusy = false;
let radarQuery = "";
let lastSeenAlertId = 0;
let vizSignalKey = null;
let vizChartContext = null;
let selectedActionKey = null;
let currentActionQueue = [];
let lastArmedCount = 0;
let lastProfilesSig = "";
let dismissBusy = false;
let ackBusy = false;
let spreadAuditBusy = false;
const refreshGuard = createLatestGuard();
const chartGuard = createLatestGuard();
const invalidateRefresh = () => { refreshGuard.next(); };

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
    btn.setAttribute("tabindex", on ? "0" : "-1");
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
    btn.setAttribute("tabindex", on ? "0" : "-1");
  });
  document.querySelectorAll(".tab-panel").forEach(panel => {
    panel.classList.toggle("active", panel.id === `panel-${tabName}`);
  });
  if (tabName === "explore" && exploreSub) switchExploreSub(exploreSub);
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
document.getElementById("exploreModeSwitch").addEventListener("keydown", (e) => {
  if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
  const btns = [...document.querySelectorAll("#exploreModeSwitch .seg-btn")];
  const idx = btns.indexOf(document.activeElement);
  if (idx < 0) return;
  e.preventDefault();
  const next = btns[(idx + (e.key === "ArrowRight" ? 1 : btns.length - 1)) % btns.length];
  if (next) {
    next.focus();
    switchExploreSub(next.dataset.sub);
  }
});

if ("Notification" in window && Notification.permission === "granted") {
  document.getElementById("btnNotif").textContent = "Browser Alerts ON";
}

function selectActionSignal(encKey, restoreFocus = false) {
  selectedActionKey = safeDecode(encKey);
  renderActionDesk(currentActionQueue, lastArmedCount, false, restoreFocus);
}

async function copyInspectorTicket(btn) {
  const sig = currentActionQueue.find(s => s.signal_key === selectedActionKey);
  if (!sig || !sig.execution_summary) return;
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(cleanCopy(sig.execution_summary));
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

function renderActionDesk(queue, armedCount, scrollSelected = false, restoreFocus = false) {
  currentActionQueue = queue || [];
  lastArmedCount = armedCount || 0;
  selectedActionKey = renderActionDeskView({
    queue: currentActionQueue,
    armedCount: lastArmedCount,
    selectedKey: selectedActionKey,
    scrollSelected,
    restoreFocus,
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

function renderExecutiveHeader(state, { cap, macro, pos, queue, entries, openPos, jrn, totUnrl, unrlCol, unrlPrimary, shortMode }) {
  const meta = state.meta || {};
  const modePill = document.getElementById("activeModePill");
  const modeText = document.getElementById("activeModeText");
  const hbText = document.getElementById("heartbeatText");
  const hasPoll = Boolean(meta.last_fast_poll_at && meta.last_fast_poll_at !== "—");
  if (modePill) {
    modePill.classList.toggle("idle", !hasPoll);
    modePill.title = `Profile: ${state.active_profile} | Last poll: ${meta.last_fast_poll_at || "—"} (${meta.last_quotes_count || 0} quotes) | Last sync: ${meta.last_slow_sync_at || "—"} — Click to open Settings`;
  }
  if (modeText) modeText.textContent = `${state.active_profile} · ${fmtUsd(cap.total_account_usd)} · ${shortMode}`;
  if (hbText) hbText.textContent = hasPoll ? "· Live" : "· Idle";

  const sel = document.getElementById("profileSelect");
  const profSig = JSON.stringify({ active: state.active_profile, profiles: state.profiles || [] });
  if (sel && (!sel.options.length || profSig !== lastProfilesSig)) {
    lastProfilesSig = profSig;
    sel.innerHTML = (state.profiles || []).map(p => {
      const tag = p.strategy_mode === "barbell"
        ? "BARBELL"
        : (p.strategy_mode === "timeflies_only" ? "TIMEFLIES" : (p.strategy_mode === "mean_reversion_only" ? "2-DAY DIPS" : "JDB ONLY"));
      const instPart = (p.strategy_mode === "timeflies_only" || p.strategy_mode === "mean_reversion_only") ? "" : ` · ${String(p.jdb_instrument || "").toUpperCase()}`;
      return `<option value="${esc(p.name)}" ${p.name === state.active_profile ? "selected" : ""}>${esc(p.name)} [${tag} · ${fmtUsd(p.account)}${esc(instPart)}]</option>`;
    }).join("");
  }

  const jdbUsed = Number(pos.jdb_used_risk_usd || 0);
  const jdbRem = Number(pos.jdb_remaining_risk_usd || 0);
  const jdbUsedPct = Math.min(100, Math.round((jdbUsed / Math.max(1, jdbUsed + jdbRem)) * 100));
  const jdbBarCol = jdbUsedPct >= 90 ? "var(--red)" : (jdbUsedPct >= 65 ? "var(--amber)" : "var(--text-secondary)");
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
    <div class="kpi" style="--accent: ${entries.length ? "var(--green)" : (queue.length ? "var(--amber)" : "var(--border-strong)")};">
      <div class="label">Needs Attention Today</div>
      <div class="value" style="color:${entries.length ? "var(--green)" : "var(--text)"}">${queue.length} <span style="font-size:13px;font-weight:600;color:var(--muted);">(${entries.length} ready)</span></div>
      <div class="sub">Income: <b>${tfKpiTag}</b> · Swings: <b>${jdbQueued.length}</b> (${jdbEntryCnt} ready / ${jdbApprCnt} near)${mrSubTag}</div>
    </div>
    <div class="kpi" style="--accent: ${totUnrl == null ? "var(--border-strong)" : (totUnrl >= 0 ? "var(--green)" : "var(--red)")};">
      <div class="label">Open Return on BP ${tip("bp", "tip-down")}</div>
      <div class="value" style="color:${unrlCol};">${esc(unrlPrimary)} <span style="font-size:13px;font-weight:600;color:${unrlCol};opacity:0.88;">${totUnrl != null ? `(${totUnrl >= 0 ? "+" : ""}${fmtUsd(totUnrl)})` : ""}</span></div>
      <div class="sub">${openPos.length} open · ${jrn.has_estimated_marks ? "Includes option est." : "Live mark-to-market"}</div>
    </div>
    <div class="kpi" style="--accent: ${jdbUsedPct >= 90 ? "var(--red)" : (jdbUsedPct >= 65 ? "var(--amber)" : "var(--border-strong)")};">
      <div class="label">Available Risk Budget ${tip("r1", "tip-down tip-left")}</div>
      <div class="value">${fmtUsd(jdbRem)}</div>
      <div class="mini-bar"><div class="mini-bar-fill" style="width:${jdbUsedPct}%;background:${jdbBarCol};"></div></div>
      <div class="sub">1R = ${fmtUsd(cap.jdb_1r_usd)} · Used ${fmtUsd(jdbUsed)} (${esc(pos.jdb_capacity_status === "OVER_CAP" ? "At Cap" : (pos.jdb_capacity_status || "OK"))})</div>
    </div>
  `;

  const upMac = state.upcoming_macro_events || [];
  const macWarnHtml = upMac.length
    ? `<div class="macro-event-callout">
        <span>&#9888; Upcoming Macro Events (8d):</span>
        <span>${upMac.map(e => `${esc(e.type)} ${esc(e.date)} (${e.days_away === 0 ? "TODAY" : "in " + esc(e.days_away) + "d"})`).join("  ·  ")}</span>
      </div>`
    : "";
  const staleEntries = Object.entries(state.stale_cache_warnings || {});
  const staleWarnHtml = staleEntries.length
    ? `<div class="macro-event-callout" id="staleCacheBanner">
        <span>&#9888; Stale Historical Cache (${staleEntries.length}):</span>
        <span>${staleEntries.slice(0, 6).map(([sym, msg]) => `${esc(sym)} (${esc(msg)})`).join(" · ")}${staleEntries.length > 6 ? ` +${staleEntries.length - 6} more` : ""} — Retry Sync when online.</span>
      </div>`
    : "";
  const vcCard = ((state.strategy_board && state.strategy_board.cards) || []).find(c => c.id === "vix_curl");
  const vcDet = (vcCard && vcCard.details) || {};
  const vixChipHtml = vcDet.vix_close != null
    ? `<div class="macro-chip"><span class="k">^VIX Weather ${tip("vix_curl", "tip-down")}</span><span class="v tabular" style="color:${Number(vcDet.vix_close) >= 25 ? "var(--red)" : "var(--green)"};">${esc(vcDet.vix_close)}</span><span class="muted">&middot; 5d Peak ${esc(vcDet.vix_5d_peak ?? "—")}</span></div>`
    : `<div class="macro-chip"><span class="k">Vol / VRP ${tip("vrp", "tip-down")}</span><span class="v">${esc(cleanCopy(String(macro.timeflies_vol_verdict || "—").replace(/`/g, "")))}</span></div>`;
  document.getElementById("macroBanner").innerHTML = `
    <div class="macro-chips">
      <div class="macro-chip"><span class="k">Market Regime</span><span class="v">${esc(cleanCopy(macro.jdb_macro_verdict || "—"))}</span></div>
      <div class="macro-chip"><span class="k">Breadth ${tip("breadth", "tip-down")}</span><span class="v tabular">${esc(macro.breadth_above_ema20_pct ?? "—")}% &gt; W-EMA20</span><span class="muted">· Semis &lt; EMA20: ${esc(macro.semis_below_ema20 || "—")}</span></div>
      ${vixChipHtml}
    </div>
    ${macWarnHtml}
    ${staleWarnHtml}
  `;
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

  if (alerts.length && lastSeenAlertId > 0) {
    const fresh = alerts.filter(a => a.id > lastSeenAlertId && a.severity === "ACTION");
    if (fresh.length && "Notification" in window && Notification.permission === "granted") {
      fresh.forEach(a => new Notification(a.title, { body: a.message }));
    }
  }
  if (alerts.length) lastSeenAlertId = Math.max(lastSeenAlertId, alerts[0].id);

  const entries = sigs.filter(s => s.state === "ENTRY_SIGNAL");
  const approaching = sigs.filter(s => s.state === "APPROACHING");
  const activeTimeflies = sigs.filter(
    s => s.sleeve === "timeflies" && !["ENTRY_SIGNAL", "APPROACHING", "FILLED", "DISMISSED"].includes(s.state)
  );
  const armedCount = sigs.filter(s => s.state === "ARMED").length;
  const activeRadarCount = sigs.filter(s => !["FILLED", "INVALIDATED", "DISMISSED"].includes(s.state)).length;
  const fullQueue = [...entries, ...approaching, ...activeTimeflies];
  const queue = activeTodaySleeve ? fullQueue.filter(s => s.sleeve === activeTodaySleeve) : fullQueue;
  const board = state.strategy_board || null;
  const boardActionExtra = board
    ? (board.cards || []).filter(c => c.detail_kind !== "filter" && c.action_needed).length
    : 0;
  const openPos = pos.open_positions || [];
  const unackAlerts = alerts.filter(a => !a.acknowledged).length;

  renderCustomWatchlistChips(state.custom_tickers || []);
  if (state.jdb_feed) renderJdbFeed(state.jdb_feed);

  const jrn = state.journal || {};
  const totUnrl = jrn.total_unrealized_pnl_usd;
  const totUnrlPct = jrn.total_unrealized_pct;
  const unrlCol = totUnrl == null ? "var(--text)" : (totUnrl >= 0 ? "var(--green)" : "var(--red)");
  const unrlPrimary = totUnrl != null
    ? (totUnrlPct != null ? `${totUnrlPct >= 0 ? "+" : ""}${totUnrlPct}%` : `${totUnrl >= 0 ? "+" : ""}${fmtUsd(totUnrl)}`)
    : "—";
  const unrlValStr = totUnrl != null
    ? `${totUnrlPct != null ? (totUnrlPct >= 0 ? "+" : "") + totUnrlPct + "% on BP" : ""} (${totUnrl >= 0 ? "+" : ""}${fmtUsd(totUnrl)})`.trim()
    : "—";
  const shortMode = cap.strategy_mode === "barbell"
    ? "Barbell"
    : (cap.strategy_mode === "timeflies_only" ? "TimeFlies" : (cap.strategy_mode === "mean_reversion_only" ? "2-Day Dips" : "JDB Only"));

  renderExecutiveHeader(state, { cap, macro, pos, queue, entries, openPos, jrn, totUnrl, unrlCol, unrlPrimary, shortMode });

  // Update 3-Tab & Bell Badges
  const bToday = document.getElementById("tabBadgeToday");
  if (bToday) {
    const todayBadgeCount = fullQueue.length + boardActionExtra;
    bToday.textContent = todayBadgeCount;
    bToday.className = "tab-pill" + ((entries.length || boardActionExtra) ? " hot-green" : (approaching.length ? " hot-amber" : ""));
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

  renderStrategyBoardView({
    board,
    selectedDetailId: selectedStrategyDetail,
    activeSleeveFilter: activeTodaySleeve,
    jdbFeed: state.jdb_feed || null,
  });
  const filterHost = document.getElementById("todayFilterPillHost");
  if (filterHost) {
    filterHost.innerHTML = activeTodaySleeve
      ? `<button type="button" class="ghost sm" style="margin-left:6px;" data-action="clear-today-filter">Filtered: ${esc(activeTodaySleeve.toUpperCase())} &times;</button>`
      : "";
  }
  renderTimefliesStatusCard({
    cap,
    macro,
    sigs,
    queue: fullQueue,
    upMac: state.upcoming_macro_events || [],
    strategyBoardActive: Boolean(board && Array.isArray(board.cards) && board.cards.length),
  });
  document.getElementById("actionCount").textContent = queue.length;
  document.getElementById("armedSummaryHint").textContent = `Monitoring ${armedCount} armed setups across watchlist`;
  renderActionDesk(queue, armedCount, false);
  renderRadarTable();
  renderPortfolioAndRisk({ state, cap, jrn, openPos, totUnrl, unrlCol, unrlValStr });
  renderAlertsFeedList(alerts);
}

// ── ENTRY & OPEN-POSITION CHART MODAL + BROKER SPREAD AUDITOR ────────────────
async function openVizModal(encKey) {
  const key = safeDecode(encKey);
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
  if (!vizChartContext || spreadAuditBusy) return;
  const fields = {
    long_strike: parseFloat(document.getElementById("saKLong").value),
    short_strike: parseFloat(document.getElementById("saKShort").value),
    long_bid: parseFloat(document.getElementById("saLBid").value),
    long_ask: parseFloat(document.getElementById("saLAsk").value),
    short_bid: parseFloat(document.getElementById("saSBid").value),
    short_ask: parseFloat(document.getElementById("saSAsk").value),
  };
  if (Object.values(fields).some(v => !Number.isFinite(v))) {
    document.getElementById("spreadAuditResult").innerHTML = `<span style="color:var(--red)">Please enter valid numbers for all strikes and Bid/Ask quotes.</span>`;
    return;
  }
  spreadAuditBusy = true;
  const risk1r = (appState && appState.capital && appState.capital.jdb_1r_usd) ? appState.capital.jdb_1r_usd : 500;
  try {
    const res = await api("/api/tools/spread-check", "POST", {
      direction: vizChartContext.direction,
      ...fields,
      risk_usd: risk1r,
    });
    const a = res.audit || {};
    const col = String(a.verdict || "").startsWith("PASS") ? "var(--green)" : "var(--red)";
    document.getElementById("spreadAuditResult").innerHTML =
      `<b style="color:${col}">[${esc(a.verdict)}]</b> Mid Debit $${esc(a.mid_debit)} (Worst $${esc(a.worst_debit)}) · R/R <b>${esc(a.rr_mid)}x</b> (Worst ${esc(a.rr_worst)}x) · Half-Spread ${esc(a.max_half_spread_pct)}% · BE ${esc(a.breakeven_mid)} · <b>${esc(a.contracts_1r)}x</b> for 1R ($${esc(a.total_risk_usd)})`;
  } catch (err) {
    document.getElementById("spreadAuditResult").innerHTML = `<span style="color:var(--red)">${esc(err.message)}</span>`;
  } finally {
    spreadAuditBusy = false;
  }
};

async function dismissSig(encKey) {
  if (dismissBusy) return;
  dismissBusy = true;
  try {
    invalidateRefresh();
    const res = await api("/api/signals/dismiss", "POST", { signal_key: safeDecode(encKey) });
    invalidateRefresh();
    renderAll(res.state, true);
    showToast("Signal dismissed.", "info");
  } catch (err) {
    showToast(err.message || "Failed to dismiss signal.", "error");
  } finally {
    dismissBusy = false;
  }
}

// ── MODALS, DISCOVERY & @JDB_TRADING FEED CONTROLLERS ────────────────────────
const modalsMod = createModalsModule({
  api,
  showToast,
  openDialog,
  closeDialog,
  getState: () => appState,
  renderAll,
  onMutation: invalidateRefresh,
});
modalsMod.bindEvents();
const { closeAllModals, openFillModal, openManualFillModal, closePos } = modalsMod;

document.getElementById("btnCloseViz").onclick = () => {
  chartGuard.next();
  closeDialog(document.getElementById("vizModal"));
};
document.getElementById("btnVizFill").onclick = () => {
  chartGuard.next();
  closeDialog(document.getElementById("vizModal"));
  if (vizSignalKey) openFillModal(encodeURIComponent(vizSignalKey));
};

document.addEventListener("keydown", (e) => {
  handleDialogFocusTrap(e);
  if (e.key === "Escape") {
    chartGuard.next();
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
      const focusInQueue = Boolean(document.activeElement && document.activeElement.closest("#actionQueueList"));
      renderActionDesk(currentActionQueue, lastArmedCount, true, focusInQueue);
    }
  }
});

document.getElementById("btnPoll").onclick = async (e) => {
  const btn = e.currentTarget;
  const orig = btn.innerHTML;
  btn.disabled = true; btn.textContent = "Polling...";
  try {
    invalidateRefresh();
    const res = await api("/api/poll", "POST");
    invalidateRefresh();
    renderAll(res.state, true);
    setOfflineBanner("");
  } catch (err) { showToast(err.message, "error"); }
  finally { btn.disabled = false; btn.innerHTML = orig; }
};

document.getElementById("btnFeedDigest").onclick = async (e) => {
  const btn = e.currentTarget;
  const orig = btn.textContent;
  btn.disabled = true; btn.textContent = "Sending...";
  try {
    invalidateRefresh();
    const res = await api("/api/actions/send-digest", "POST", { digest_type: "auto", force: true });
    invalidateRefresh();
    renderAll(res.state, true);
    showToast(`${res.result.digest.title} sent.`, "success", 6000);
  } catch (err) { showToast(err.message, "error"); }
  finally { btn.disabled = false; btn.textContent = orig; }
};

document.getElementById("btnAckAll").onclick = async () => {
  if (ackBusy) return;
  ackBusy = true;
  try {
    invalidateRefresh();
    const res = await api("/api/alerts/ack", "POST", {});
    invalidateRefresh();
    renderAll(res.state, true);
    showToast("All alerts marked read.", "info");
  } catch (err) { showToast(err.message, "error"); }
  finally { ackBusy = false; }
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
  document.querySelectorAll("#filterTabs .tab").forEach(t => {
    const on = t === e.target;
    t.classList.toggle("active", on);
    t.setAttribute("aria-pressed", on ? "true" : "false");
  });
  activeFilter = e.target.dataset.filter;
  renderRadarTable();
};

document.getElementById("radarSearch").addEventListener("input", (e) => {
  radarQuery = e.target.value || "";
  renderRadarTable();
});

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
  onMutation: invalidateRefresh,
});
discoveryMod.bindEvents();
const { manageCustomTicker, openDiscoveryChart, inspectGlobalSymbol } = discoveryMod;

const jdbFeedMod = createJdbFeedModule({ api, showToast, renderAll, onMutation: invalidateRefresh });
jdbFeedMod.bindEvents();
const { renderJdbFeed, deleteJdbPostItem } = jdbFeedMod;

// ── SINGLE DELEGATED EVENT DISPATCHER (CSP script-src 'self', zero inline onclick) ─
function dispatchDataAction(el, e) {
  const action = el.dataset.action;
  if (!action) return;
  if (el.tagName === "A") e.preventDefault();
  switch (action) {
    case "switch-tab": switchTab(el.dataset.tab || "today", el.dataset.sub || null); break;
    case "select-signal": if (el.dataset.key) selectActionSignal(el.dataset.key, e.type === "keydown"); break;
    case "open-viz": if (el.dataset.key) openVizModal(el.dataset.key); break;
    case "open-pos-viz": if (el.dataset.id) openPositionVizModal(safeDecode(el.dataset.id)); break;
    case "open-fill": if (el.dataset.key) openFillModal(el.dataset.key); break;
    case "dismiss-sig": if (el.dataset.key) dismissSig(el.dataset.key); break;
    case "close-pos": if (el.dataset.id) closePos(safeDecode(el.dataset.id)); break;
    case "copy-ticket": copyInspectorTicket(el); break;
    case "apply-spread-preset": applySpreadPreset(Number(el.dataset.idx || 0)); break;
    case "inspect-symbol": if (el.dataset.sym) inspectGlobalSymbol(safeDecode(el.dataset.sym)); break;
    case "open-disc-chart": if (el.dataset.sym) openDiscoveryChart(safeDecode(el.dataset.sym)); break;
    case "manage-custom":
      if (el.dataset.sym) {
        manageCustomTicker(
          el.dataset.op || "add",
          safeDecode(el.dataset.sym),
          safeDecode(el.dataset.cat || "Custom_Discovery"),
          safeDecode(el.dataset.note || ""),
        );
      }
      break;
    case "delete-jdb-post": if (el.dataset.id) deleteJdbPostItem(safeDecode(el.dataset.id)); break;
    case "select-strategy-card": {
      const cid = el.dataset.id || "";
      const cards = (appState && appState.strategy_board && appState.strategy_board.cards) || [];
      const card = cards.find(c => c.id === cid);
      if (!card) break;
      if (card.detail_kind === "filter") {
        const hasTodayItem = (appState && appState.signals || []).some(
          s => s.sleeve === cid && (s.state === "ENTRY_SIGNAL" || s.state === "APPROACHING" || cid === "timeflies")
        );
        if (!hasTodayItem && Number((card.details && card.details.armed) || 0) > 0) {
          jumpToExploreSleeve(cid);
          break;
        }
        activeTodaySleeve = activeTodaySleeve === cid ? null : cid;
      } else {
        selectedStrategyDetail = selectedStrategyDetail === cid ? null : cid;
      }
      if (appState) renderAll(appState, true);
      break;
    }
    case "jump-explore-sleeve": {
      e.stopPropagation();
      jumpToExploreSleeve(el.dataset.sleeve || "jdb");
      break;
    }
    case "open-viz-card": {
      e.stopPropagation();
      if (el.dataset.key) openVizModal(el.dataset.key);
      break;
    }
    case "open-manual-fill": {
      e.stopPropagation();
      openStrategyBoardManualFill(el.dataset.kind || "");
      break;
    }
    case "close-strategy-detail":
      selectedStrategyDetail = null;
      if (appState) renderAll(appState, true);
      break;
    case "clear-today-filter":
      activeTodaySleeve = null;
      if (appState) renderAll(appState, true);
      break;
    case "set-jl-preset": {
      const preset = el.dataset.preset || "fast_21dte";
      saveStrategyBoardSettings({ jl_preset: preset });
      break;
    }
    case "set-jl-symbol": {
      const sym = el.dataset.symbol || "XSP";
      saveStrategyBoardSettings({ jl_symbol: sym });
      break;
    }
    case "save-haa-settings": {
      const presetEl = document.getElementById("sbHaaPreset");
      const ibkrEl = document.getElementById("sbHaaIbkrUsd");
      const ibkrDepEl = document.getElementById("sbHaaIbkrDep");
      const ikeEl = document.getElementById("sbHaaIkePln");
      const ikeDepEl = document.getElementById("sbHaaIkeDep");
      const fxEl = document.getElementById("sbUsdPlnRate");
      saveStrategyBoardSettings({
        haa_preset: presetEl ? presetEl.value : "balanced",
        haa_ibkr_usd: ibkrEl ? Number(ibkrEl.value) : 20000,
        haa_ibkr_deposit_usd: ibkrDepEl ? Number(ibkrDepEl.value) : 1000,
        haa_ike_pln: ikeEl ? Number(ikeEl.value) : 100000,
        haa_ike_deposit_pln: ikeDepEl ? Number(ikeDepEl.value) : 0,
        usd_pln_rate: fxEl ? Number(fxEl.value) : 4.0,
      });
      break;
    }
    case "sync-all-strategies": {
      const syncBtn = document.getElementById("btnSync");
      if (syncBtn) syncBtn.click();
      break;
    }
    default: break;
  }
}

async function saveStrategyBoardSettings(payload) {
  if (boardSaveBusy) return;
  boardSaveBusy = true;
  try {
    invalidateRefresh();
    const res = await api("/api/strategy-board/settings", "POST", payload);
    invalidateRefresh();
    renderAll(res.state, true);
    showToast("Strategy board updated across all 6 strategies.", "success");
  } catch (err) {
    showToast(err.message || "Could not update strategy settings.", "error");
  } finally {
    boardSaveBusy = false;
  }
}

function openStrategyBoardManualFill(kind) {
  const cards = (appState && appState.strategy_board && appState.strategy_board.cards) || [];
  if (kind === "haa") {
    const haa = cards.find(c => c.id === "haa");
    const d = (haa && haa.details) || {};
    const top = Array.isArray(d.allocations) && d.allocations.length ? d.allocations[0] : null;
    const rawSym = top ? String(top.eu_ucits || top.signal_symbol || "SPXS").split("/")[0].trim() : "SPXS";
    const bp = top ? Number(top.ibkr_target_usd || 0) : Number(d.ibkr_haa_usd || 0);
    openManualFillModal({
      symbol: rawSym || "SPXS",
      sleeve: "haa",
      category: "HAA_Collateral",
      label: `HAA Collateral · ${d.regime || "Balanced"}`,
      instrument: "etf_ucits",
      direction: "long",
      qty: 1,
      buying_power_usd: bp,
      risk_usd: Math.round(bp * 0.15),
      entry_price: 0,
      stop_price: 0,
      notes: `HAA ${d.preset || "balanced"} (${d.regime || ""}): ${top ? `${top.eu_ucits} (${top.weight_pct}%)` : "UCITS ETF"}`,
    });
    return;
  }
  if (kind === "jade_lizard") {
    const jl = cards.find(c => c.id === "jade_lizard");
    const d = (jl && jl.details) || {};
    const tk = d.ticket || {};
    const reg = d.regime || {};
    openManualFillModal({
      symbol: d.symbol || "XSP",
      sleeve: "jade_lizard",
      category: "Jade_Lizard",
      label: `Jade Lizard · ${d.preset || "fast_21dte"}`,
      instrument: "option_4leg",
      direction: "neutral",
      qty: tk.lots || 1,
      buying_power_usd: tk.total_bpr_usd || 0,
      risk_usd: tk.total_sl_usd || tk.total_bpr_usd || 0,
      entry_price: reg.spot || 0,
      stop_price: tk.downside_breakeven || 0,
      exit_by_date: tk.exit_date || "",
      notes: `Jade Lizard (${d.preset || "fast_21dte"}) ${tk.expiry || ""}: -${tk.k_short_put}P/+${tk.k_long_put}P & -${tk.k_short_call}C/+${tk.k_long_call}C | Credit ~$${tk.total_credit_usd || 0}`,
    });
    return;
  }
  const vc = cards.find(c => c.id === "vix_curl");
  const d = (vc && vc.details) || {};
  if (kind === "vix_curl_b1") {
    const b1 = d.b1 || {};
    openManualFillModal({
      symbol: "XSP",
      sleeve: "vix_curl",
      category: "VIX_Panic_Curl",
      label: "VIX Curl B1 Put Spread",
      instrument: "option_spread",
      direction: "long",
      qty: b1.qty || 1,
      buying_power_usd: b1.bpr_total_usd || 0,
      risk_usd: b1.bpr_total_usd || 0,
      entry_price: d.spy_close || 0,
      stop_price: b1.k_long || 0,
      exit_by_date: b1.expiry || "",
      notes: b1.note || "VIX Panic Curl B1 XSP Put Spread",
    });
  } else if (kind === "vix_curl_b2") {
    const b2 = d.b2 || {};
    openManualFillModal({
      symbol: "SPY",
      sleeve: "vix_curl",
      category: "VIX_Panic_Curl",
      label: "VIX Curl B2 1x MES",
      instrument: "cme_micro_future",
      direction: "long",
      qty: 1,
      buying_power_usd: 1500,
      risk_usd: b2.risk_usd || 400,
      entry_price: d.spy_close || 0,
      stop_price: b2.stop_spy || 0,
      notes: b2.note || "VIX Panic Curl B2 1x MES Relief Bounce",
    });
  }
}

function jumpToExploreSleeve(sleeve) {
  const mapFilter = sleeve === "timeflies" ? "TIMEFLIES" : (sleeve === "mean_reversion" ? "MR_DAILY" : "ALL");
  activeFilter = mapFilter;
  document.querySelectorAll("#filterTabs .tab").forEach(t => {
    const on = t.dataset.filter === mapFilter;
    t.classList.toggle("active", on);
    t.setAttribute("aria-pressed", on ? "true" : "false");
  });
  switchTab("explore", "radar");
  renderRadarTable();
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
