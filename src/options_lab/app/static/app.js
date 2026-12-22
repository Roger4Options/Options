import {
  GLOSSARY_TIPS,
  badgeClass,
  cleanCopy,
  esc,
  fmtUsd,
  formatTicketHtml,
  humanCategory,
  humanInstMode,
  humanInstrument,
  humanSetup,
  humanState,
  humanTf,
  humanTier,
  isBlockedSignal,
  shortTf,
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

  function renderCardMiniViz(s) {
    const sim = s.simulated_pnl || {};
    const mr = s.max_return || {};
    const viz = sim.viz || {};
    const hasSim = sim.available && sim.sim_pnl_usd != null;
    const simCol = !hasSim ? "var(--muted)" : (sim.sim_pnl_usd >= 0 ? "var(--green)" : "var(--red)");
    const simEst = sim.is_estimate ? " <span class='muted'>(Est.)</span>" : "";
    const simHeader = `
      <div style="display:flex;justify-content:space-between;align-items:center;font-size:11.5px;margin-bottom:6px;gap:6px;flex-wrap:wrap;">
        <div><span class="muted">Sim PnL (Entry <b class="num" style="color:var(--text);">${s.trigger_price}</b> &rarr; Live <b class="num" style="color:${simCol};">${s.last_price}</b>):</span> <b class="num" style="color:${simCol};">${sim.label || '—'}</b>${simEst}</div>
        <span class="muted" style="font-size:10.5px;color:var(--text-secondary);">Expand chart &nearr;</span>
      </div>`;

    let svg = "";
    const W = 380, H = 58, L = 14, R = 366, span = R - L;
    if (viz.kind === "timeflies_tent") {
      const xLo = L + (viz.lo_be_pos_pct / 100) * span;
      const xHi = L + (viz.hi_be_pos_pct / 100) * span;
      const xMid = (xLo + xHi) / 2;
      const xSpot = L + (viz.spot_pos_pct / 100) * span;
      const yZero = 36, yPeak = 12, yLoss = 50;
      svg = `
        <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;">
          <line x1="${L}" y1="${yZero}" x2="${R}" y2="${yZero}" stroke="#343842" stroke-dasharray="3,3" stroke-width="1"/>
          <polygon points="${xLo},${yZero} ${xMid},${yPeak} ${xHi},${yZero}" fill="rgba(34,197,94,0.16)" stroke="#22c55e" stroke-width="1.6"/>
          <line x1="${L}" y1="${yLoss}" x2="${xLo}" y2="${yZero}" stroke="#ef4444" stroke-width="1.5"/>
          <line x1="${xHi}" y1="${yZero}" x2="${R}" y2="${yLoss}" stroke="#ef4444" stroke-width="1.5"/>
          <line x1="${xSpot}" y1="8" x2="${xSpot}" y2="52" stroke="${viz.inside_tent ? '#f3f4f6' : '#ef4444'}" stroke-width="1.5" stroke-dasharray="2,2"/>
          <circle cx="${xSpot}" cy="${viz.inside_tent ? 22 : 44}" r="4" fill="${viz.inside_tent ? '#f3f4f6' : '#ef4444'}" stroke="#101114" stroke-width="1.5"/>
          <text x="${xLo}" y="55" fill="#8b909a" font-size="9" text-anchor="middle">BE ${s.stop_price}</text>
          <text x="${xMid}" y="9" fill="#22c55e" font-size="9" text-anchor="middle">+${mr.return_on_bp_pct || 10}% TP</text>
          <text x="${xHi}" y="55" fill="#8b909a" font-size="9" text-anchor="middle">BE ${s.target_price}</text>
        </svg>`;
    } else if (viz.kind === "jdb_payoff_track") {
      const xStop = L;
      const xEntry = L + ((viz.entry_pos_pct ?? 20) / 100) * span;
      const xLive = L + ((viz.live_pos_pct ?? 20) / 100) * span;
      const xTarget = R;
      const xK1 = viz.k1_pos_pct != null ? L + (viz.k1_pos_pct / 100) * span : null;
      const yBar = 26, bh = 10;
      const fillX = Math.min(xEntry, xLive);
      const fillW = Math.max(2, Math.abs(xLive - xEntry));
      const fillCol = xLive >= xEntry ? "rgba(34,197,94,0.55)" : "rgba(239,68,68,0.55)";
      const dotCol = xLive >= xEntry ? "#22c55e" : "#ef4444";
      const entryAnchor = xEntry < 78 ? "start" : "middle";
      const entryTextX = xEntry < 78 ? Math.max(L, xEntry - 2) : xEntry;
      const showK1Text = xK1 != null && (xK1 - entryTextX) > 68 && (R - xK1) > 40;
      const showLiveBottom = xLive > 125 && xLive < 245;
      svg = `
        <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;">
          <rect x="${xStop}" y="${yBar}" width="${Math.max(2, xEntry - xStop)}" height="${bh}" rx="3" fill="rgba(239,68,68,0.20)" stroke="rgba(239,68,68,0.42)" stroke-width="1"/>
          <rect x="${xEntry}" y="${yBar}" width="${Math.max(2, xTarget - xEntry)}" height="${bh}" rx="3" fill="rgba(34,197,94,0.15)" stroke="rgba(34,197,94,0.38)" stroke-width="1"/>
          <rect x="${fillX}" y="${yBar}" width="${fillW}" height="${bh}" rx="2" fill="${fillCol}"/>
          ${xK1 ? `<line x1="${xK1}" y1="${yBar - 4}" x2="${xK1}" y2="${yBar + bh + 4}" stroke="#f59e0b" stroke-width="1.2" stroke-dasharray="2,2"/>${showK1Text ? `<text x="${xK1}" y="12" fill="#f59e0b" font-size="8.5" text-anchor="middle">K1</text>` : ''}` : ''}
          <line x1="${xEntry}" y1="${yBar - 5}" x2="${xEntry}" y2="${yBar + bh + 5}" stroke="#e5e7eb" stroke-width="1.6"/>
          <circle cx="${xLive}" cy="${yBar + bh / 2}" r="4.5" fill="${dotCol}" stroke="#101114" stroke-width="1.5"/>
          <text x="${xStop}" y="52" fill="#f87171" font-size="9" text-anchor="start">SL ${s.stop_price} (-1R)</text>
          <text x="${entryTextX}" y="12" fill="#d1d5db" font-size="9" text-anchor="${entryAnchor}">Entry ${s.trigger_price}</text>
          ${showLiveBottom ? `<text x="${xLive}" y="52" fill="${dotCol}" font-size="9" text-anchor="middle">Live ${s.last_price}</text>` : ''}
          <text x="${xTarget}" y="52" fill="#4ade80" font-size="9" text-anchor="end">Tgt ${s.target_price} (+${mr.return_on_bp_pct || 0}%)</text>
        </svg>`;
    }
    return `
      <div class="mini-viz-box" data-action="open-viz" data-key="${encodeURIComponent(s.signal_key)}" role="button" tabindex="0" title="Click to open full candlestick / payoff visualizer">
        ${simHeader}
        ${svg}
      </div>`;
  }

  function shortVehicleFlag(label) {
    if (!label) return "";
    const paren = String(label).match(/\(([^)]+)\)/);
    if (paren && paren[1]) return paren[1].trim().slice(0, 10);
    const low = String(label).toLowerCase();
    if (low.includes("spread")) return "Spread";
    if (low.includes("original")) return "JDB";
    return String(label).split(/\s+/)[0].slice(0, 10);
  }

  function shortSimPct(sim) {
    if (!sim || !sim.available || sim.sim_pnl_usd == null) return null;
    if (sim.sim_bp_pct != null) return `${sim.sim_bp_pct >= 0 ? "+" : ""}${sim.sim_bp_pct}%`;
    const m = String(sim.label || "").match(/[+-]?\d+(?:\.\d+)?%/);
    if (m) return m[0];
    return `${sim.sim_pnl_usd >= 0 ? "+" : ""}${fmtUsd(sim.sim_pnl_usd)}`;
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

    const emptyHost = document.getElementById("actionEmptyHost");
    const splitDesk = document.getElementById("actionSplitDesk");
    const listEl = document.getElementById("actionQueueList");
    const inspEl = document.getElementById("actionInspector");

    if (!currentActionQueue.length) {
      selectedActionKey = null;
      splitDesk.style.display = "none";
      listEl.innerHTML = "";
      inspEl.innerHTML = "";
      emptyHost.innerHTML = `
        <div class="empty-state">
          <div style="font-size:14.5px;font-weight:700;color:var(--text);margin-bottom:5px;">All quiet today — nothing needs an order right now</div>
          <div>Live watcher is monitoring <b>${lastArmedCount}</b> setups automatically.
            <a href="#" data-action="switch-tab" data-tab="explore" data-sub="radar" style="color:var(--text);text-decoration:underline;font-weight:600;margin-left:4px;">Browse Watchlist &rarr;</a>
            <span class="muted" style="margin:0 6px;">&middot;</span>
            <a href="#" data-action="switch-tab" data-tab="explore" data-sub="discovery" style="color:var(--text);text-decoration:underline;font-weight:600;">Explore Global Stocks &rarr;</a>
          </div>
        </div>`;
      return;
    }

    emptyHost.innerHTML = "";
    splitDesk.style.display = "";

    // Persist selectedActionKey across auto-refresh; default to first item if missing
    if (!selectedActionKey || !currentActionQueue.some(s => s.signal_key === selectedActionKey)) {
      selectedActionKey = currentActionQueue[0].signal_key;
    }

    // LEFT PANE: Compact Action Queue List grouped cleanly by Sleeve (TimeFlies vs JDB)
    const renderQueueRow = (s) => {
      const isTf = s.sleeve === "timeflies";
      const isMr = s.sleeve === "mean_reversion";
      const pl = s.payload || {};
      const isEntry = s.state === "ENTRY_SIGNAL";
      const isStandDown = isTf && (s.state === "BLOCKED_NEG_VRP" || s.state === "INVALIDATED" || (pl.vrp_pts != null && Number(pl.vrp_pts) < 0));
      const isSel = s.signal_key === selectedActionKey;
      const encKey = encodeURIComponent(s.signal_key);
      const mr = s.max_return || {};
      const sim = s.simulated_pnl || {};
      const simTxt = shortSimPct(sim);
      const simCol = sim.sim_pnl_usd == null ? "var(--muted)" : (sim.sim_pnl_usd >= 0 ? "var(--green)" : "var(--red)");
      const distCol = isTf
        ? ((pl.vrp_pts != null && Number(pl.vrp_pts) < 0) ? "var(--red)" : "var(--green)")
        : (isMr ? (isEntry ? "var(--green)" : "var(--amber)") : (s.distance_pct <= 0 ? "var(--green)" : "var(--amber)"));
      const distTxt = isTf
        ? `VRP ${pl.vrp_pts != null ? (Number(pl.vrp_pts) >= 0 ? '+' : '') + pl.vrp_pts : s.distance_pct}`
        : (isMr ? `RSI ${pl.rsi2 ?? "—"} · IBS ${pl.ibs ?? "—"}` : `${s.distance_pct > 0 ? "+" : ""}${s.distance_pct}%`);
      const vehFlag = (s.payload && s.payload.best_label) ? shortVehicleFlag(s.payload.best_label) : "";

      const flags = [];
      if (s.event_risk && s.event_risk.has_warning) {
        flags.push(`<span class="q-flag warn" title="${esc(s.event_risk.note)}">&#9888; ${esc(s.event_risk.badge)}</span>`);
      }
      if (s.correlation_risk && s.correlation_risk.would_breach) {
        flags.push(`<span class="q-flag risk" title="${esc(s.correlation_risk.warning)}">&#9888; ${esc(s.correlation_risk.badge || 'Corr')}</span>`);
      }
      if (vehFlag) {
        flags.push(`<span class="q-flag veh" title="${esc(s.payload.best_label)}">&#9733; ${esc(vehFlag)}</span>`);
      }

      const maxRetHtml = (mr.max_return_usd > 0 && mr.return_on_bp_pct != null)
        ? `<span style="color:var(--green);font-weight:700;">+${mr.return_on_bp_pct}% BP</span>`
        : `<span class="muted">—</span>`;
      const simHtml = simTxt
        ? `<span style="color:${simCol};font-weight:600;">Sim ${simTxt}</span>`
        : "";

      const pillCls = isEntry ? "entry" : (isStandDown ? "risk" : "appr");
      const pillTxt = isTf
        ? (isEntry ? "ENTER" : (isStandDown ? "WAIT" : "WATCH"))
        : (isEntry ? "READY" : "NEAR");

      return `
        <div class="q-row ${isEntry ? 'entry' : 'approaching'} ${isSel ? 'selected' : ''}"
             role="option" tabindex="0" aria-selected="${isSel ? 'true' : 'false'}"
             data-action="select-signal" data-key="${encKey}">
          <div class="q-left">
            <div class="q-top">
              <span class="q-pill ${pillCls}">${esc(pillTxt)}</span>
              <span class="q-sym">${esc(s.symbol)}</span>
              ${flags.length ? `<span class="q-flags">${flags.join("")}</span>` : ''}
            </div>
            <div class="q-meta">${esc(shortTf(s.timeframe))} &middot; ${esc((s.direction || '').toUpperCase())} &middot; ${esc(humanSetup(s.setup_type))}</div>
          </div>
          <div class="q-right mono">
            <div class="q-price-line">${s.last_price}<span class="q-dist" style="color:${distCol};">${distTxt}</span></div>
            <div class="q-ret-line">${maxRetHtml}${simHtml ? `<span style="color:var(--dim);">&middot;</span>${simHtml}` : ''}</div>
          </div>
        </div>`;
    };

    const tfQueue = currentActionQueue.filter(s => s.sleeve === "timeflies");
    const jdbQueue = currentActionQueue.filter(s => s.sleeve === "jdb");
    const mrQueue = currentActionQueue.filter(s => s.sleeve === "mean_reversion");
    let queueHtml = "";
    if (tfQueue.length) {
      queueHtml += `<div class="queue-group-hdr"><span>Weekly Income &middot; TimeFlies</span><span class="mono">${tfQueue.length}</span></div>`;
      queueHtml += tfQueue.map(renderQueueRow).join("");
    }
    if (jdbQueue.length) {
      queueHtml += `<div class="queue-group-hdr"><span>Big Swings &middot; JDB</span><span class="mono">${jdbQueue.length}</span></div>`;
      queueHtml += jdbQueue.map(renderQueueRow).join("");
    }
    if (mrQueue.length) {
      queueHtml += `<div class="queue-group-hdr"><span>2-Day Dips &middot; RSI(2)+IBS</span><span class="mono">${mrQueue.length}</span></div>`;
      queueHtml += mrQueue.map(renderQueueRow).join("");
    }
    listEl.innerHTML = queueHtml;

    if (scrollSelected) {
      const selEl = listEl.querySelector(".q-row.selected");
      if (selEl) selEl.scrollIntoView({ block: "nearest" });
    }

    // RIGHT PANE: Selected Trade Inspector
    const s = currentActionQueue.find(x => x.signal_key === selectedActionKey) || currentActionQueue[0];
    const isEntry = s.state === "ENTRY_SIGNAL";
    const encKey = encodeURIComponent(s.signal_key);
    const mr = s.max_return || {};
    const hasMr = mr.max_return_usd > 0;
    const hasBest = Boolean(s.payload && s.payload.best_label);
    const acctTag = mr.return_on_acct_pct != null ? ` · +${mr.return_on_acct_pct}% Acct` : "";
    const distCol = s.distance_pct <= 0 ? "var(--green)" : "var(--amber)";

    const inspStateTxt = humanState(s.state, s);
    const blocked = isBlockedSignal(s);
    const pl = s.payload || {};
    const bestMatchesActive = hasBest && (!pl.recommended_instrument || pl.best_instrument === pl.recommended_instrument);
    const showTfGuardCard = s.sleeve === "timeflies" && !hasBest;
    const hlSingle = (hasMr && !hasBest && !showTfGuardCard) || (!hasMr && hasBest);
    const fillBtnCls = blocked ? "warn-override sm" : "success sm";
    const fillBtnLbl = blocked ? "Override &amp; Fill &#9888;" : "Mark Filled &rarr; Log Trade";
    const fillBtnTip = blocked ? "This trade is currently blocked by a risk/VRP guardrail. Only override intentionally." : "Log this trade in your live portfolio";

    inspEl.className = `inspector-pane ${isEntry ? "entry" : "approaching"}`;
    inspEl.innerHTML = `
      <div class="insp-head">
        <div class="insp-id">
          <span class="sym">${esc(s.symbol)}</span>
          <span class="badge b-neutral">${esc(humanTier(s.tier))}</span>
          <span class="badge b-neutral">${esc(humanTf(s.timeframe))} &middot; ${esc(humanSetup(s.setup_type))} &middot; ${esc((s.direction || '').toUpperCase())}</span>
          ${(s.event_risk && s.event_risk.has_warning) ? `<span class="badge b-approach" title="${esc(s.event_risk.note)}">&#9888; ${esc(s.event_risk.badge)}</span>` : ''}
          ${(s.correlation_risk && s.correlation_risk.would_breach) ? `<span class="badge b-invalid" title="${esc(s.correlation_risk.warning)}">&#9888; ${esc(s.correlation_risk.badge)}</span>` : ''}
        </div>
        <span class="badge ${badgeClass(s.state)}">${esc(inspStateTxt)}</span>
      </div>

      <div class="levels mono">
        ${s.sleeve === "timeflies" ? `
          <div><span>Spot</span><b>${s.last_price}</b></div>
          <div><span>ATM IV / Cap</span><b>${pl.atm_iv_pct ?? '—'}% / &le;${pl.max_iv_cap_pct ?? '—'}%</b></div>
          <div><span>VRP ${tip("vrp")}</span><b style="color:${(pl.vrp_pts ?? 0) < 0 ? 'var(--red)' : 'var(--green)'};">${pl.vrp_pts != null ? (Number(pl.vrp_pts) >= 0 ? '+' : '') + pl.vrp_pts + ' pts' : '—'}</b></div>
          <div><span>2-DTE Breakevens ${tip("dte", "left")}</span><b style="color:#4ade80;">${s.stop_price || '—'} – ${s.target_price || '—'}</b></div>
        ` : (s.sleeve === "mean_reversion" ? `
          <div><span>Live / Micro</span><b>${s.last_price} <span class="muted">(${pl.micro || 'Micro'})</span></b></div>
          <div><span>RSI(2) ${tip("rsi2")} / IBS ${tip("ibs")}</span><b style="color:${Number(pl.rsi2) < 10 && Number(pl.ibs) < 0.25 ? 'var(--green)' : 'var(--amber)'};">${pl.rsi2 ?? '—'} / ${pl.ibs ?? '—'}</b></div>
          <div><span>Trend Filter</span><b style="color:${pl.above_trend ? 'var(--green)' : 'var(--red)'};">${pl.above_trend ? 'Bullish (> SMA200)' : 'Bearish (< SMA200)'}</b></div>
          <div><span>Hard Stop / Exit</span><b style="color:#f87171;">${s.stop_price || '—'}</b> <span style="display:inline;color:#4ade80;">/ ${s.target_price || '—'}</span></div>
        ` : `
          <div><span>Live Price</span><b>${s.last_price}</b></div>
          <div><span>Entry Trigger ${s.tier === "TIER2" ? tip("golden_pocket") : ""}</span><b>${s.trigger_price}</b> <span style="display:inline;color:${distCol};font-size:11px;">(${s.distance_pct > 0 ? '+' : ''}${s.distance_pct}%)</span></div>
          <div><span>Hard Stop (-1R) ${tip("r1")}</span><b style="color:#f87171;">${s.stop_price || '—'}</b></div>
          <div><span>K1 ${tip("k1", "left")} / Target</span><b style="color:#4ade80;">${s.k1_price || '—'} / ${s.target_price || '—'}</b></div>
        `)}
      </div>

      ${(hasMr || hasBest || showTfGuardCard) ? `
      <div class="highlight-row${hlSingle ? ' single' : ''}">
        ${hasMr ? `
        <div class="hl-pill return">
          <span class="hl-k">Max Possible Return ${tip("bp", "right")}</span>
          <div class="num"><b style="color:var(--green);font-size:13.5px;">+${mr.return_on_bp_pct}% on BP</b> <span class="muted">(+${fmtUsd(mr.max_return_usd)} &middot; +${mr.max_r}R${acctTag})</span></div>
          <div class="muted">Risk ${fmtUsd(mr.risk_usd)} &middot; ${mr.basis || ''}</div>
        </div>` : ''}
        ${hasBest ? `
        <div class="hl-pill vehicle">
          <span class="hl-k" style="color:${bestMatchesActive ? 'var(--amber)' : 'var(--muted)'};">${bestMatchesActive ? '&#9733; Best Instrument' : 'Alt. Vehicle (Auto Mode)'}</span>
          <div><b>${esc(pl.best_label)}</b></div>
          <div class="muted">${esc(bestMatchesActive ? (pl.best_reason || '') : `${pl.best_reason || ''} · Ticket below uses your active profile mode.`)}</div>
        </div>` : ''}
        ${showTfGuardCard ? `
        <div class="hl-pill vehicle" style="${blocked ? 'border-color:var(--red-border);background:var(--red-bg);' : ''}">
          <span class="hl-k" style="color:${blocked ? 'var(--red)' : 'var(--amber)'};">${blocked ? '&#9888; Entry Guard Active' : 'Weekly Entry Window'}</span>
          <div><b>${blocked ? 'Do Not Enter This Cycle' : 'Thu 19:30–22:00 CET'}</b></div>
          <div class="muted">${esc(pl.front_expiry ? `Front ${pl.front_expiry} / Back ${pl.back_expiry || '—'} · Exit ${pl.hard_exit_date || '2 DTE'}` : 'Exit unconditionally at 2 DTE (Wed)')}</div>
        </div>` : ''}
      </div>` : ''}

      ${renderCardMiniViz(s)}

      <div class="ticket-block">
        <div class="ticket-head">
          <span class="ticket-label">Order Ticket</span>
          <button type="button" class="ghost sm" data-action="copy-ticket" title="Copy order ticket to clipboard">Copy</button>
        </div>
        <div class="ticket">${formatTicketHtml(cleanCopy(s.execution_summary))}</div>
        ${s.wait_note ? `<div class="card-wait">${esc(cleanCopy(s.wait_note))}</div>` : ''}
      </div>

      <div class="insp-actions">
        <button type="button" class="primary sm" data-action="open-viz" data-key="${encKey}">Chart &amp; Quote Audit</button>
        <button type="button" class="${fillBtnCls}" title="${esc(fillBtnTip)}" data-action="open-fill" data-key="${encKey}">${fillBtnLbl}</button>
        <button type="button" class="danger sm" data-action="dismiss-sig" data-key="${encKey}">Dismiss</button>
      </div>
    `;
  }

  function renderRadarTable() {
    if (!appState) return;
    const sigs = appState.signals || [];
    const q = radarQuery.trim().toLowerCase();
    const filtered = sigs.filter(s => {
      if (activeFilter === "DONE") {
        if (!["FILLED", "INVALIDATED", "DISMISSED"].includes(s.state)) return false;
      } else if (activeFilter === "MR_DAILY") {
        if (s.sleeve !== "mean_reversion") return false;
      } else {
        if (["FILLED", "INVALIDATED", "DISMISSED"].includes(s.state)) return false;
        if (activeFilter !== "ALL" && s.tier !== activeFilter) return false;
      }
      if (q) {
        const hay = `${s.symbol || ''} ${s.category || ''} ${s.tier || ''} ${s.setup_type || ''} ${s.state || ''} ${s.execution_summary || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    document.getElementById("radarBody").innerHTML = filtered.map(s => {
      const isTf = s.sleeve === "timeflies";
      const isMr = s.sleeve === "mean_reversion";
      const pl = s.payload || {};
      const trigCell = isTf
        ? `<b>IV ${pl.atm_iv_pct ?? '—'}% / &le;${pl.max_iv_cap_pct ?? '—'}%</b><div class="muted" style="color:${s.distance_pct < 0 ? 'var(--red)' : 'var(--green)'}">VRP: ${s.distance_pct >= 0 ? '+' : ''}${s.distance_pct} pts (${s.distance_pct < 0 ? 'NO ENTRY' : 'OK'})</div>`
        : (isMr
          ? `<b>RSI(2) ${pl.rsi2 ?? '—'} · IBS ${pl.ibs ?? '—'}</b><div class="muted" style="color:${pl.above_trend ? 'var(--green)' : 'var(--red)'}">SMA200: ${pl.above_trend ? 'ABOVE' : 'BELOW'} (${pl.trend_ma ?? '—'})</div>`
          : `<b>${s.trigger_price}</b><div class="muted">${s.distance_pct > 0 ? '+' : ''}${s.distance_pct}%</div>`);
      const levelsCell = isTf
        ? `2-DTE BE: ${s.stop_price} – ${s.target_price}<div class="muted">Exit: ${pl.hard_exit_date || '2 DTE'}</div>`
        : (isMr
          ? `SL ${s.stop_price} / Tgt ${s.target_price}<div class="muted">${pl.micro || 'Micro'} · Exit PrevHi/SMA5/7d</div>`
          : `${s.stop_price} / ${s.k1_price || '—'} / ${s.target_price}`);
      const radarStateTxt = humanState(s.state, s);
      const mr = s.max_return || {};
      const acctTag = mr.return_on_acct_pct != null ? ` · +${mr.return_on_acct_pct}% Acct` : '';
      const mrCell = (mr.max_return_usd > 0)
        ? `<b style="color:var(--green);">+${mr.return_on_bp_pct}% on BP</b><div class="muted">+${fmtUsd(mr.max_return_usd)} · +${mr.max_r}R${acctTag}</div>`
        : `<span class="muted">—</span>`;
      const blockedRow = isBlockedSignal(s);
      const fillAction = s.state !== "FILLED"
        ? (blockedRow
          ? `<button type="button" class="warn-override sm" title="Blocked by risk/VRP guard — click only to override intentionally" data-action="open-fill" data-key="${encodeURIComponent(s.signal_key)}">Override</button>`
          : `<button type="button" class="success sm" data-action="open-fill" data-key="${encodeURIComponent(s.signal_key)}">Fill</button>`)
        : "";
      return `
      <tr>
        <td><span class="badge ${badgeClass(s.state)}">${esc(radarStateTxt)}</span></td>
        <td>
          <div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap;">
            <strong style="font-size:13.5px;color:#fff;">${esc(s.symbol)}</strong>
            ${(s.event_risk && s.event_risk.has_warning) ? `<span class="badge b-approach" title="${esc(s.event_risk.note)}">&#9888; ${esc(s.event_risk.badge)}</span>` : ''}
            ${(s.correlation_risk && s.correlation_risk.would_breach) ? `<span class="badge b-invalid" title="${esc(s.correlation_risk.warning)}">&#9888; ${esc(s.correlation_risk.badge)}</span>` : ''}
          </div>
          <div class="muted">${esc(humanCategory(s.category))}</div>
        </td>
        <td>
          <div><b>${esc(humanSetup(s.setup_type))}</b> <span class="muted">(${esc(humanTf(s.timeframe))})</span></div>
          <div class="muted">${esc(humanTier(s.tier))} · ${esc(s.direction.toUpperCase())}</div>
        </td>
        <td class="mono right nowrap"><b>${s.last_price}</b></td>
        <td class="mono right nowrap">${trigCell}</td>
        <td class="mono right nowrap">${levelsCell}</td>
        <td class="mono right nowrap">${mrCell}</td>
        <td class="mono" style="max-width:340px;font-size:11.5px;">
          <div>${esc(cleanCopy(s.execution_summary))}</div>
          <div class="muted" style="font-family:inherit;margin-top:2px;">${esc(cleanCopy(s.wait_note))}</div>
        </td>
        <td class="right" style="white-space:nowrap;">
          <button type="button" class="primary sm" style="margin-right:4px;" data-action="open-viz" data-key="${encodeURIComponent(s.signal_key)}">Chart</button>
          ${fillAction}
        </td>
      </tr>`;
    }).join("") || `<tr><td colspan="9" class="muted" style="text-align:center;padding:28px;">No signals match this filter${q ? ` and search "${esc(radarQuery)}"` : ""}.</td></tr>`;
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

  function renderJournalCurve(curve) {
    const host = document.getElementById("journalCurveHost");
    if (!curve || curve.length < 2) {
      host.innerHTML = `<div class="muted" style="padding:56px 20px;text-align:center;">Close at least 1 live trade to plot your realized portfolio equity curve.</div>`;
      return;
    }
    const W = 580, H = 240, padL = 66, padR = 18, padT = 18, padB = 28;
    const eqs = curve.map(p => p.equity);
    const yMin = Math.min(...eqs) * 0.995, yMax = Math.max(...eqs) * 1.005;
    const xOf = (i) => padL + (i / Math.max(1, curve.length - 1)) * (W - padL - padR);
    const yOf = (v) => padT + ((yMax - v) / Math.max(1, yMax - yMin)) * (H - padT - padB);
    const pts = curve.map((p, i) => `${xOf(i).toFixed(1)},${yOf(p.equity).toFixed(1)}`).join(" ");
    const up = eqs[eqs.length - 1] >= eqs[0];
    const col = up ? "#22c55e" : "#ef4444";
    const fillCol = up ? "rgba(34,197,94,0.12)" : "rgba(239,68,68,0.12)";
    const baseY = H - padB;
    const areaPts = `${xOf(0).toFixed(1)},${baseY} ${pts} ${xOf(curve.length - 1).toFixed(1)},${baseY}`;

    let svg = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`;
    for (let k = 0; k <= 4; k++) {
      const v = yMin + (yMax - yMin) * (k / 4), y = yOf(v);
      svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#23262d" stroke-width="1"/>`;
      svg += `<text x="${padL - 8}" y="${y + 4}" text-anchor="end" fill="#8b909a" font-size="10" font-family="monospace">$${Math.round(v).toLocaleString()}</text>`;
    }
    svg += `<polygon points="${areaPts}" fill="${fillCol}"/>`;
    svg += `<polyline fill="none" stroke="${col}" stroke-width="2.2" points="${pts}"/>`;
    curve.forEach((p, i) => {
      svg += `<circle cx="${xOf(i)}" cy="${yOf(p.equity)}" r="3.5" fill="${col}" stroke="#101114" stroke-width="1.2"><title>${esc(p.date)} ${esc(p.symbol)}: ${p.pnl >= 0 ? '+' : ''}$${esc(p.pnl)} -&gt; $${esc(p.equity)}</title></circle>`;
    });
    svg += `</svg>`;
    host.innerHTML = svg;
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
    vizChartContext = c;
    const lv = c.levels, mt = c.metrics, bars = c.bars || [];
    const ov = c.overlays || { show_fib: false, show_bb: true, show_ema20: true, show_ema50: true, show_sma200: true, show_sma5: false, oscillator: null };
    const fib = c.fib || null;
    const isMr = c.sleeve === "mean_reversion";
    const mrm = c.mr_metrics || {};

    const panel = document.getElementById("spreadAuditPanel");
    const suggs = c.spread_suggestions || [];
    if (isMr || !suggs.length) {
      panel.style.display = "none";
    } else {
      panel.style.display = "block";
      document.getElementById("spreadPresets").innerHTML = suggs.map((s, idx) => `
        <button type="button" class="sm" style="border-color:${s.fits_1r ? 'var(--green-border)' : 'var(--border-strong)'}" data-action="apply-spread-preset" data-idx="${idx}">
          ${esc(s.tier_label)}: <b>${esc(s.legs)}</b> (Est $${esc(s.est_debit)}, ${esc(s.est_rr)}x, ${s.fits_1r ? esc(s.contracts_1r) + 'x fits 1R' : '&gt;1R'})
        </button>
      `).join("");
      applySpreadPreset(suggs.findIndex(x => x.fits_1r) >= 0 ? suggs.findIndex(x => x.fits_1r) : 0);
    }

    document.getElementById("vizTitle").textContent = `${c.symbol} (${humanTf(c.timeframe)}) — ${humanSetup(c.setup_type)} (${c.direction.toUpperCase()}) · ${humanState(c.state)}`;
    document.getElementById("vizSubtitle").textContent = cleanCopy(String(c.wait_note || "").replace(/\boption_spread\b/g, "EU Option Spread").replace(/\bcme_micro_future\b/g, "CME Micro").replace(/\bcme_emini_future\b/g, "CME E-Mini").replace(/\boption_5leg\b/g, "TimeFlies 5-Leg"));
    document.getElementById("vizTicket").textContent = cleanCopy(c.execution_summary || "");

    const fmtPx = (v) => (v != null && Number(v) > 0) ? String(v) : "—";
    const fmtStop = (v, pct) => (v != null && Number(v) > 0) ? `${v}${pct ? ` (${pct}%)` : ""}` : "—";
    const fmtRrPair = (lr, tr) => {
      const a = (lr != null && Number(lr) > 0) ? `${lr}x` : "—";
      const b = (tr != null && Number(tr) > 0) ? `${tr}x` : "—";
      return (a === "—" && b === "—") ? "Defined-Risk Spread" : `${a} / ${b}`;
    };

    if (isMr) {
      document.getElementById("vizMetrics").innerHTML = `
        <div class="viz-stat"><span>Live / Micro</span><b class="mono">${lv.live} (${mrm.micro || 'Micro'})</b></div>
        <div class="viz-stat"><span>RSI(2) (&lt;10 Entry)</span><b class="mono" style="color:${Number(mrm.rsi2) < 10 ? 'var(--green)' : 'var(--amber)'}">${mrm.rsi2 ?? '—'}</b></div>
        <div class="viz-stat"><span>IBS (&lt;0.25 Entry)</span><b class="mono" style="color:${Number(mrm.ibs) < 0.25 ? 'var(--green)' : 'var(--amber)'}">${mrm.ibs ?? '—'}</b></div>
        <div class="viz-stat"><span>SMA200 Regime</span><b class="mono" style="color:${mrm.above_trend ? 'var(--green)' : 'var(--red)'}">${mrm.above_trend ? 'ABOVE' : 'BELOW'} (${mrm.trend_ma ?? '—'})</b></div>
        <div class="viz-stat"><span>SMA5 / Prev High Exit</span><b class="mono" style="color:var(--green)">${mrm.sma5 ?? '—'} / ${mrm.prev_high ?? '—'}</b></div>
        <div class="viz-stat"><span>Hard Stop (-3&times;ATR)</span><b class="mono" style="color:var(--red)">${fmtStop(lv.stop, mt.stop_dist_pct)}</b></div>
      `;
    } else if (fib) {
      document.getElementById("vizMetrics").innerHTML = `
        <div class="viz-stat"><span>Live Price</span><b class="mono">${lv.live}</b></div>
        <div class="viz-stat"><span>Golden Pocket (50–61.8%)</span><b class="mono" style="color:var(--amber)">${fib.golden_pocket_low} – ${fib.golden_pocket_high}</b></div>
        <div class="viz-stat"><span>Fib Hard Stop (69.44%)</span><b class="mono" style="color:var(--red)">${fmtStop(lv.stop, mt.stop_dist_pct)}</b></div>
        <div class="viz-stat"><span>Fib Anchor (0% / 100%)</span><b class="mono">${fib.anchor_low} / ${fib.anchor_high}</b></div>
        <div class="viz-stat"><span>Primary Target (MA200)</span><b class="mono" style="color:var(--green)">${fmtPx(lv.target)}</b></div>
        <div class="viz-stat"><span>Live / Trigger R/R</span><b class="mono">${fmtRrPair(mt.live_rr, mt.trigger_rr)}</b></div>
      `;
    } else {
      const trigLbl = c.is_open_position ? "Entry Fill" : "Entry Trigger";
      const trigSub = (!c.is_open_position && mt.distance_pct != null) ? ` (${mt.distance_pct >= 0 ? '+' : ''}${mt.distance_pct}%)` : "";
      document.getElementById("vizMetrics").innerHTML = `
        <div class="viz-stat"><span>Live Price</span><b class="mono">${lv.live}</b></div>
        <div class="viz-stat"><span>${trigLbl}</span><b class="mono" style="color:var(--amber)">${fmtPx(lv.trigger)}${trigSub}</b></div>
        <div class="viz-stat"><span>Hard Stop (SL)</span><b class="mono" style="color:var(--red)">${fmtStop(lv.stop, mt.stop_dist_pct)}</b></div>
        <div class="viz-stat"><span>K1 Cake Handoff</span><b class="mono" style="color:var(--text)">${fmtPx(lv.k1)}</b></div>
        <div class="viz-stat"><span>Primary Target</span><b class="mono" style="color:var(--green)">${fmtPx(lv.target)}</b></div>
        <div class="viz-stat"><span>${c.is_open_position ? 'Live R/R' : 'Live / Trigger R/R'}</span><b class="mono">${fmtRrPair(mt.live_rr, mt.trigger_rr)}</b></div>
      `;
    }

    const legItems = [];
    if (ov.show_fib && fib) legItems.push(`<span><i class="swatch" style="background:rgba(245,158,11,0.55);border:1px solid #f59e0b"></i>Fib Retracement (50–61.8% Pocket)</span>`);
    if (ov.show_sma5) legItems.push(`<span><i class="swatch" style="background:#38bdf8"></i>SMA5 (Exit)</span>`);
    if (ov.show_ema20) legItems.push(`<span><i class="swatch" style="background:#f59e0b"></i>EMA20</span>`);
    if (ov.show_ema50) legItems.push(`<span><i class="swatch" style="background:#a1a1aa"></i>EMA50</span>`);
    if (ov.show_sma200) legItems.push(`<span><i class="swatch" style="background:#f3f4f6"></i>SMA200</span>`);
    if (ov.show_bb) legItems.push(`<span><i class="swatch" style="background:#a855f7"></i>BB(20,2)</span>`);
    if (ov.oscillator) legItems.push(`<span><i class="swatch" style="background:#38bdf8"></i>${ov.oscillator.toUpperCase()}</span>`);
    legItems.push(`<span id="vizHoverInfo" class="mono" style="margin-left:auto;color:var(--text);">Hover candles to inspect OHLC</span>`);
    document.getElementById("vizLegend").innerHTML = legItems.join("");

    if (!bars.length) {
      document.getElementById("vizSvgHost").innerHTML = `<div class="muted" style="padding:20px;">No historical bars available.</div>`;
      return;
    }

    const hasOsc = Boolean(ov.oscillator);
    const W = 880, oscH = hasOsc ? 84 : 0, H = 370 + oscH;
    const padL = 16, padR = 88, padT = 16, padB = 28;
    const plotW = W - padL - padR, plotH = 370 - padT - padB;
    const vals = [];
    bars.forEach(b => {
      vals.push(b.h, b.l);
      if (ov.show_sma200 && b.sma200) vals.push(b.sma200);
      if (ov.show_bb && b.bbu) vals.push(b.bbu);
      if (ov.show_bb && b.bbl) vals.push(b.bbl);
    });
    [lv.live, lv.trigger, lv.stop, lv.k1, lv.target].forEach(v => { if (v > 0) vals.push(v); });
    if (ov.show_fib && fib) {
      if (fib.anchor_high > 0) vals.push(fib.anchor_high);
      if (fib.anchor_low > 0) vals.push(fib.anchor_low);
    }
    const rawMin = Math.min(...vals), rawMax = Math.max(...vals);
    const pad = Math.max(0.5, (rawMax - rawMin) * 0.06);
    const yMin = rawMin - pad, yMax = rawMax + pad;
    const yOf = (v) => padT + ((yMax - v) / (yMax - yMin)) * plotH;
    const stepX = plotW / Math.max(1, bars.length);
    const xOf = (i) => padL + (i + 0.5) * stepX;

    let svg = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`;
    for (let g = 0; g <= 5; g++) {
      const val = yMin + (yMax - yMin) * (g / 5);
      const y = yOf(val);
      svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#23262d" stroke-width="1"/>`;
      svg += `<text x="${W - padR + 6}" y="${y + 4}" fill="#8b909a" font-size="10.5" font-family="monospace">${val.toFixed(2)}</text>`;
    }

    // Shaded Risk / Reward zones
    const refEntry = lv.trigger > 0 ? lv.trigger : lv.live;
    if (refEntry > 0 && lv.stop > 0) {
      const y1 = Math.min(yOf(refEntry), yOf(lv.stop)), y2 = Math.max(yOf(refEntry), yOf(lv.stop));
      svg += `<rect x="${padL}" y="${y1}" width="${plotW}" height="${Math.max(1, y2 - y1)}" fill="rgba(239,68,68,0.09)"/>`;
    }
    if (refEntry > 0 && lv.target > 0) {
      const y1 = Math.min(yOf(refEntry), yOf(lv.target)), y2 = Math.max(yOf(refEntry), yOf(lv.target));
      svg += `<rect x="${padL}" y="${y1}" width="${plotW}" height="${Math.max(1, y2 - y1)}" fill="rgba(34,197,94,0.07)"/>`;
    }

    // Strategy-specific Fibonacci Retracement overlay (JDB C2)
    if (ov.show_fib && fib) {
      const gpY1 = yOf(fib.golden_pocket_high), gpY2 = yOf(fib.golden_pocket_low);
      svg += `<rect x="${padL}" y="${Math.min(gpY1, gpY2)}" width="${plotW}" height="${Math.max(2, Math.abs(gpY2 - gpY1))}" fill="rgba(245,158,11,0.16)"/>`;
      svg += `<text x="${padL + 6}" y="${Math.min(gpY1, gpY2) + 11}" fill="#fbbf24" font-size="9.5" font-weight="700" font-family="monospace">GOLDEN POCKET 50%–61.8%</text>`;
      (fib.levels || []).forEach(fl => {
        if (fl.ratio === "50.0%" || fl.ratio === "69.44%") return; // Already drawn as ENT & SL axis badges
        const fy = yOf(fl.price);
        const col = fl.role === "golden" ? "#f59e0b" : (fl.role === "anchor" ? "#71717a" : "#525866");
        const dash = fl.role === "golden" ? "4,3" : "2,4";
        svg += `<line x1="${padL}" y1="${fy}" x2="${W - padR}" y2="${fy}" stroke="${col}" stroke-width="1.1" stroke-dasharray="${dash}"/>`;
        svg += `<text x="${padL + 6}" y="${fy - 3}" fill="${col}" font-size="9.5" font-family="monospace">${fl.label} (${fl.price})</text>`;
      });
    }

    const poly = (key, color, width, dash = "") => {
      const pts = bars.map((b, i) => b[key] != null ? `${xOf(i).toFixed(1)},${yOf(b[key]).toFixed(1)}` : null).filter(Boolean);
      if (pts.length < 2) return "";
      return `<polyline fill="none" stroke="${color}" stroke-width="${width}" ${dash ? `stroke-dasharray="${dash}"` : ""} points="${pts.join(" ")}"/>`;
    };
    if (ov.show_bb) {
      svg += poly("bbu", "rgba(168,85,247,0.55)", 1.2, "3,3");
      svg += poly("bbl", "rgba(168,85,247,0.55)", 1.2, "3,3");
    }
    if (ov.show_sma5) svg += poly("sma5", "#38bdf8", 1.4);
    if (ov.show_ema20) svg += poly("ema20", "#f59e0b", 1.3);
    if (ov.show_ema50) svg += poly("ema50", "#a1a1aa", 1.3);
    if (ov.show_sma200) svg += poly("sma200", "#f3f4f6", 1.8);

    const cw = Math.max(2, Math.min(9, stepX * 0.68));
    bars.forEach((b, i) => {
      const x = xOf(i), up = b.c >= b.o, col = up ? "#22c55e" : "#ef4444";
      const yTop = yOf(Math.max(b.o, b.c)), yBot = yOf(Math.min(b.o, b.c));
      svg += `<line x1="${x}" y1="${yOf(b.h)}" x2="${x}" y2="${yOf(b.l)}" stroke="${col}" stroke-width="1.1"/>`;
      svg += `<rect x="${(x - cw / 2).toFixed(1)}" y="${yTop.toFixed(1)}" width="${cw.toFixed(1)}" height="${Math.max(1.5, yBot - yTop).toFixed(1)}" fill="${col}" data-idx="${i}" class="candle-hit"/>`;
    });

    // Vertical Entry Date marker for Open Positions
    if (c.is_open_position && c.entry_date) {
      let entIdx = bars.findIndex(b => b.d >= c.entry_date);
      if (entIdx < 0) entIdx = bars.length - 1;
      const ex = xOf(entIdx);
      svg += `<line x1="${ex}" y1="${padT}" x2="${ex}" y2="${padT + plotH}" stroke="#38bdf8" stroke-width="1.3" stroke-dasharray="3,3"/>`;
      svg += `<text x="${Math.min(W - padR - 96, ex + 4)}" y="${padT + 11}" fill="#38bdf8" font-size="9.5" font-weight="700" font-family="monospace">ENTRY ${c.entry_date}</text>`;
    }

    // Collect horizontal levels and run a vertical label-repulsion pass so right-axis pills NEVER overlap
    const levelDefs = [];
    const queueLevel = (val, label, color, dash = "5,4") => {
      if (!val || val <= 0) return;
      levelDefs.push({ val, label, color, dash, rawY: yOf(val), pillY: yOf(val) });
    };
    queueLevel(lv.target, isMr ? "EXIT" : "TGT", "#22c55e");
    if (!isMr) queueLevel(lv.k1, "K1", "#d1d5db", "2,3");
    queueLevel(lv.stop, fib ? "69% SL" : "SL", "#ef4444");
    if (!isMr || c.is_open_position) queueLevel(lv.trigger, c.is_open_position ? "FILLED" : (fib ? "50% ENT" : "ENT"), "#f59e0b");
    queueLevel(lv.live, "NOW", "#f3f4f6", "1,0");

    // Draw horizontal level lines at exact price Y
    levelDefs.forEach(d => {
      svg += `<line x1="${padL}" y1="${d.rawY.toFixed(1)}" x2="${W - padR}" y2="${d.rawY.toFixed(1)}" stroke="${d.color}" stroke-width="1.4" stroke-dasharray="${d.dash}"/>`;
    });

    // Enforce >= 18px vertical separation between right-side price pills
    const minGap = 18;
    const minY = padT + 9, maxY = padT + plotH - 9;
    levelDefs.sort((a, b) => a.rawY - b.rawY);
    for (let i = 0; i < levelDefs.length; i++) {
      levelDefs[i].pillY = Math.max(minY, Math.min(maxY, levelDefs[i].rawY));
      if (i > 0 && levelDefs[i].pillY - levelDefs[i - 1].pillY < minGap) {
        levelDefs[i].pillY = levelDefs[i - 1].pillY + minGap;
      }
    }
    if (levelDefs.length && levelDefs[levelDefs.length - 1].pillY > maxY) {
      levelDefs[levelDefs.length - 1].pillY = maxY;
      for (let i = levelDefs.length - 2; i >= 0; i--) {
        if (levelDefs[i + 1].pillY - levelDefs[i].pillY < minGap) {
          levelDefs[i].pillY = Math.max(minY, levelDefs[i + 1].pillY - minGap);
        }
      }
    }
    levelDefs.forEach(d => {
      if (Math.abs(d.pillY - d.rawY) > 1.5) {
        svg += `<line x1="${W - padR}" y1="${d.rawY.toFixed(1)}" x2="${W - padR + 4}" y2="${d.pillY.toFixed(1)}" stroke="${d.color}" stroke-width="1.1"/>`;
      }
      svg += `<rect x="${W - padR + 3}" y="${(d.pillY - 8).toFixed(1)}" width="83" height="16" rx="3" fill="${d.color}"/>`;
      svg += `<text x="${W - padR + 7}" y="${(d.pillY + 3.5).toFixed(1)}" fill="#0c0d0f" font-size="9.5" font-weight="700" font-family="monospace">${d.label} ${d.val}</text>`;
    });

    // Date ticks
    const tickCount = 6;
    const dateY = 370 - 8;
    for (let t = 0; t < tickCount; t++) {
      const idx = Math.min(bars.length - 1, Math.round((t / (tickCount - 1)) * (bars.length - 1)));
      svg += `<text x="${xOf(idx)}" y="${dateY}" text-anchor="middle" fill="#8b909a" font-size="10" font-family="monospace">${bars[idx].d}</text>`;
    }

    // Strategy-aware Oscillator Sub-Panel (RSI(2) for Mean-Reversion, RSI(14) for JDB C4)
    if (hasOsc) {
      const oscKey = ov.oscillator;
      const oTop = 374, oBot = H - 10, oH = oBot - oTop;
      const yOsc = (v) => oTop + ((100 - Math.max(0, Math.min(100, v))) / 100) * oH;
      const lowThr = oscKey === "rsi2" ? 10 : 30;
      const hiThr = 70;
      svg += `<rect x="${padL}" y="${oTop}" width="${plotW}" height="${oH}" fill="#111318" stroke="#23262d" stroke-width="1"/>`;
      svg += `<rect x="${padL}" y="${yOsc(lowThr)}" width="${plotW}" height="${oBot - yOsc(lowThr)}" fill="rgba(34,197,94,0.12)"/>`;
      svg += `<line x1="${padL}" y1="${yOsc(lowThr)}" x2="${W - padR}" y2="${yOsc(lowThr)}" stroke="#22c55e" stroke-width="1" stroke-dasharray="3,3"/>`;
      svg += `<line x1="${padL}" y1="${yOsc(hiThr)}" x2="${W - padR}" y2="${yOsc(hiThr)}" stroke="#ef4444" stroke-width="1" stroke-dasharray="3,3"/>`;
      svg += `<text x="${W - padR + 6}" y="${yOsc(hiThr) + 3}" fill="#ef4444" font-size="9.5" font-family="monospace">${hiThr}</text>`;
      svg += `<text x="${W - padR + 6}" y="${yOsc(lowThr) + 3}" fill="#22c55e" font-size="9.5" font-family="monospace">${lowThr}</text>`;
      svg += `<text x="${padL + 6}" y="${oTop + 11}" fill="#38bdf8" font-size="9.5" font-weight="700" font-family="monospace">${oscKey.toUpperCase()} (${oscKey === "rsi2" ? "<10 Entry / >70 Exit" : "Divergence Monitor"})</text>`;
      const oscPts = bars.map((b, i) => b[oscKey] != null ? `${xOf(i).toFixed(1)},${yOsc(b[oscKey]).toFixed(1)}` : null).filter(Boolean);
      if (oscPts.length >= 2) {
        svg += `<polyline fill="none" stroke="#38bdf8" stroke-width="1.4" points="${oscPts.join(" ")}"/>`;
      }
    }

    svg += `</svg>`;
    const host = document.getElementById("vizSvgHost");
    host.innerHTML = svg;
    host.querySelectorAll(".candle-hit").forEach(el => {
      el.addEventListener("mouseenter", () => {
        const b = bars[Number(el.dataset.idx)];
        const extra = isMr
          ? ` | SMA5:${b.sma5 ?? '—'} RSI(2):${b.rsi2 ?? '—'}`
          : (ov.oscillator === "rsi14" ? ` | RSI(14):${b.rsi14 ?? '—'}` : ` | EMA20:${b.ema20 ?? '—'}`);
        document.getElementById("vizHoverInfo").textContent =
          `${b.d} | O:${b.o} H:${b.h} L:${b.l} C:${b.c}${extra} SMA200:${b.sma200 ?? '—'}`;
      });
    });
  }

  function renderTimefliesChart(c) {
    const vm = c.vol_metrics, pts = c.points || [], be = c.breakevens || {};
    const vrpColor = vm.vrp_pass ? "var(--green)" : "var(--red)";
    const isOpen = Boolean(c.is_open_position);
    const entrySpot = c.entry_spot ?? c.spot;
    const curMove = Number(c.current_move_pct ?? 0);
    const hasEstPnl = c.est_live_pnl_usd != null;
    const estPnl = hasEstPnl ? Number(c.est_live_pnl_usd) : null;
    const estBpPct = c.est_live_bp_pct != null ? Number(c.est_live_bp_pct) : null;
    const pnlCol = estPnl == null ? "var(--text)" : (estPnl >= 0 ? "var(--green)" : "var(--red)");
    const exitBanner = c.exit_due_today ? " · ⚠ 2-DTE EXIT DUE TODAY" : "";

    document.getElementById("vizTitle").textContent = isOpen
      ? `${c.symbol} Open TimeFlies Position (${c.lots}x lot) · Entered ${c.entry_date || ""}${exitBanner}`
      : `${c.symbol} TimeFlies 2-DTE Payoff Curve (${c.lots}x lot) · ${humanState(c.state)}`;
    document.getElementById("vizSubtitle").textContent = isOpen
      ? `Entry ${entrySpot} -> Live ${c.spot} (${curMove >= 0 ? "+" : ""}${curMove}%) · Front ${c.front_expiry} / Back ${c.back_expiry} · Hard 2-DTE Exit: ${c.hard_exit_date}${c.exit_due_today ? " (CLOSE BEFORE US CLOSE)" : ""}`
      : `Front ${c.front_expiry} / Back ${c.back_expiry} · Hard 2-DTE Exit: ${c.hard_exit_date}`;
    document.getElementById("vizTicket").textContent = `Combo A: ${c.combo_a}   ||   Combo B: ${c.combo_b}`;

    const openPnlCard = isOpen && hasEstPnl
      ? `<div class="viz-stat" style="border-color:${pnlCol}"><span>Est. Live PnL (Verify in Broker)</span><b class="mono" style="color:${pnlCol}">${estPnl >= 0 ? "+" : ""}${fmtUsd(estPnl)}${estBpPct != null ? ` (${estBpPct >= 0 ? "+" : ""}${estBpPct}% BP)` : ""}</b></div>`
      : `<div class="viz-stat" style="border-color:${vrpColor}"><span>VRP Hard Guard (IV - RV)</span><b class="mono" style="color:${vrpColor}">${vm.vrp_pts >= 0 ? "+" : ""}${vm.vrp_pts} pts (${vm.vrp_pass ? "PASS" : "NO ENTRY"})</b></div>`;

    document.getElementById("vizMetrics").innerHTML = `
      <div class="viz-stat"><span>${isOpen ? "Entry → Live Spot" : "Current Spot"}</span><b class="mono">${isOpen ? `${entrySpot} → ${c.spot} (${curMove >= 0 ? "+" : ""}${curMove}%)` : c.spot}</b></div>
      <div class="viz-stat"><span>Deployed BP</span><b class="mono">${fmtUsd(c.deployed_bp_usd)}</b></div>
      <div class="viz-stat"><span>TP / SL (+10% / -18%)</span><b class="mono nowrap"><span style="color:var(--green)">+${fmtUsd(c.tp_usd)}</span> / <span style="color:var(--red)">${fmtUsd(c.sl_usd)}</span></b></div>
      <div class="viz-stat"><span>2-DTE Breakevens</span><b class="mono">${be.downside ?? "—"} (${be.downside_pct ?? "—"}%) to ${be.upside ?? "—"} (${be.upside_pct != null && be.upside_pct >= 0 ? "+" : ""}${be.upside_pct ?? "—"}%)</b></div>
      <div class="viz-stat"><span>Hard 2-DTE Exit</span><b class="mono" style="color:${c.exit_due_today ? "var(--amber)" : "var(--text)"}">${esc(c.hard_exit_date)}${c.exit_due_today ? " · EXIT TODAY" : ""}</b></div>
      ${openPnlCard}
    `;
    const g = c.greeks || {};
    document.getElementById("vizLegend").innerHTML = `
      <span>Delta: <b>${g.delta}</b></span>
      <span>Theta: <b style="color:var(--green)">+$${g.theta_per_day_usd}/day</b></span>
      <span>Vega: <b>+$${g.vega_per_1pct_iv_usd}/1%IV</b></span>
      ${isOpen ? `<span style="color:#38bdf8;font-weight:700;">● Blue marker = YOU ARE HERE (${c.spot}, ${curMove >= 0 ? "+" : ""}${curMove}%)</span>` : ""}
      <span id="vizHoverInfo" class="mono" style="margin-left:auto;color:var(--text);">Hover curve points for 2-DTE PnL</span>
    `;

    const W = 880, H = 330, padL = 62, padR = 24, padT = 24, padB = 34;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const pnls = pts.map(p => p.pnl).concat([0, c.tp_usd, c.sl_usd]).concat(estPnl != null ? [estPnl] : []);
    const yMin = Math.min(...pnls) * 1.15, yMax = Math.max(...pnls) * 1.18;
    const rawX = pts.map(p => p.move_pct).concat(isOpen ? [curMove] : []);
    const xMin = Math.min(...rawX), xMax = Math.max(...rawX);
    const xOf = (mv) => padL + ((mv - xMin) / Math.max(0.01, xMax - xMin)) * plotW;
    const yOf = (v) => padT + ((yMax - v) / Math.max(1, yMax - yMin)) * plotH;
    const y0 = yOf(0);

    let svg = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`;
    for (let k = 0; k <= 5; k++) {
      const v = yMin + (yMax - yMin) * (k / 5), y = yOf(v);
      svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#23262d" stroke-width="1"/>`;
      svg += `<text x="${padL - 8}" y="${y + 4}" text-anchor="end" fill="#8b909a" font-size="10.5" font-family="monospace">${fmtUsd(Math.round(v))}</text>`;
    }

    // 2-DTE Breakeven shaded zone & vertical guides
    const beLoPct = be.downside_pct != null ? Number(be.downside_pct) : null;
    const beHiPct = be.upside_pct != null ? Number(be.upside_pct) : null;
    if (beLoPct != null && beHiPct != null && beHiPct > beLoPct) {
      const xLo = Math.max(padL, Math.min(W - padR, xOf(beLoPct)));
      const xHi = Math.max(padL, Math.min(W - padR, xOf(beHiPct)));
      if (xHi > xLo) {
        svg += `<rect x="${xLo.toFixed(1)}" y="${padT}" width="${(xHi - xLo).toFixed(1)}" height="${plotH}" fill="rgba(34,197,94,0.05)"/>`;
      }
      if (beLoPct >= xMin && beLoPct <= xMax) {
        svg += `<line x1="${xLo.toFixed(1)}" y1="${padT}" x2="${xLo.toFixed(1)}" y2="${H - padB}" stroke="#f59e0b" stroke-width="1" stroke-dasharray="3,3"/>`;
        svg += `<text x="${(xLo + 3).toFixed(1)}" y="${H - padB - 6}" fill="#f59e0b" font-size="9.5" font-family="monospace">BE ${be.downside}</text>`;
      }
      if (beHiPct >= xMin && beHiPct <= xMax) {
        svg += `<line x1="${xHi.toFixed(1)}" y1="${padT}" x2="${xHi.toFixed(1)}" y2="${H - padB}" stroke="#f59e0b" stroke-width="1" stroke-dasharray="3,3"/>`;
        svg += `<text x="${(xHi + 3).toFixed(1)}" y="${H - padB - 6}" fill="#f59e0b" font-size="9.5" font-family="monospace">BE ${be.upside}</text>`;
      }
    }

    svg += `<line x1="${padL}" y1="${y0}" x2="${W - padR}" y2="${y0}" stroke="#525866" stroke-width="1.3"/>`;
    svg += `<line x1="${padL}" y1="${yOf(c.tp_usd)}" x2="${W - padR}" y2="${yOf(c.tp_usd)}" stroke="#22c55e" stroke-width="1.3" stroke-dasharray="5,4"/>`;
    svg += `<text x="${W - padR - 4}" y="${yOf(c.tp_usd) - 4}" text-anchor="end" fill="#22c55e" font-size="10" font-family="monospace">TP +$${Math.round(c.tp_usd)} (+10% BP)</text>`;
    svg += `<line x1="${padL}" y1="${yOf(c.sl_usd)}" x2="${W - padR}" y2="${yOf(c.sl_usd)}" stroke="#ef4444" stroke-width="1.3" stroke-dasharray="5,4"/>`;
    svg += `<text x="${W - padR - 4}" y="${yOf(c.sl_usd) + 12}" text-anchor="end" fill="#ef4444" font-size="10" font-family="monospace">SL -$${Math.abs(Math.round(c.sl_usd))} (-18% BP)</text>`;
    svg += `<line x1="${xOf(0)}" y1="${padT}" x2="${xOf(0)}" y2="${H - padB}" stroke="#9ca3af" stroke-width="1.2" stroke-dasharray="3,3"/>`;
    svg += `<text x="${xOf(0) - 4}" y="${padT + 12}" text-anchor="end" fill="#9ca3af" font-size="10" font-family="monospace">${isOpen ? `ENTRY ${entrySpot}` : `SPOT ${c.spot}`}</text>`;

    const polyPts = pts.map(p => `${xOf(p.move_pct).toFixed(1)},${yOf(p.pnl).toFixed(1)}`);
    const areaPts = [`${xOf(pts[0].move_pct).toFixed(1)},${y0.toFixed(1)}`, ...polyPts, `${xOf(pts[pts.length - 1].move_pct).toFixed(1)},${y0.toFixed(1)}`];
    svg += `<polygon points="${areaPts.join(" ")}" fill="rgba(243,244,246,0.08)"/>`;
    svg += `<polyline fill="none" stroke="#e5e7eb" stroke-width="2.2" points="${polyPts.join(" ")}"/>`;

    pts.forEach((p, i) => {
      const cx = xOf(p.move_pct), cy = yOf(p.pnl), col = p.pnl >= 0 ? "#22c55e" : "#ef4444";
      svg += `<circle cx="${cx}" cy="${cy}" r="5" fill="${col}" stroke="#101114" stroke-width="1.5" data-idx="${i}" class="tf-dot" style="cursor:pointer;"/>`;
      svg += `<text x="${cx}" y="${H - 12}" text-anchor="middle" fill="#8b909a" font-size="10" font-family="monospace">${p.move_pct > 0 ? "+" : ""}${p.move_pct}%</text>`;
    });

    // Plot unmistakable LIVE "YOU ARE HERE" position marker for open TimeFlies trades
    if (isOpen) {
      const xNow = xOf(curMove);
      // Interpolate curve PnL if est_live_pnl_usd is absent
      let yMarkerVal = estPnl;
      if (yMarkerVal == null && pts.length >= 2) {
        let interp = pts[0].pnl;
        for (let i = 0; i < pts.length - 1; i++) {
          if (curMove >= pts[i].move_pct && curMove <= pts[i + 1].move_pct) {
            const frac = (curMove - pts[i].move_pct) / Math.max(1e-6, pts[i + 1].move_pct - pts[i].move_pct);
            interp = pts[i].pnl + frac * (pts[i + 1].pnl - pts[i].pnl);
            break;
          }
        }
        yMarkerVal = interp;
      }
      const yNow = yOf(yMarkerVal ?? 0);
      const markerCol = (yMarkerVal ?? 0) >= 0 ? "#38bdf8" : "#fb7185";
      const anchorSide = xNow > W - 210 ? "end" : "start";
      const labelDx = anchorSide === "end" ? -10 : 10;
      const pnlLbl = estPnl != null ? ` · Est ${estPnl >= 0 ? "+" : ""}${fmtUsd(estPnl)}` : "";
      svg += `<line x1="${xNow.toFixed(1)}" y1="${padT}" x2="${xNow.toFixed(1)}" y2="${H - padB}" stroke="${markerCol}" stroke-width="2" stroke-dasharray="4,2"/>`;
      svg += `<circle cx="${xNow.toFixed(1)}" cy="${yNow.toFixed(1)}" r="10" fill="${markerCol}" opacity="0.22"/>`;
      svg += `<circle cx="${xNow.toFixed(1)}" cy="${yNow.toFixed(1)}" r="5.5" fill="${markerCol}" stroke="#101114" stroke-width="2"/>`;
      svg += `<text x="${(xNow + labelDx).toFixed(1)}" y="${Math.max(padT + 14, yNow - 10).toFixed(1)}" text-anchor="${anchorSide}" fill="${markerCol}" font-size="11" font-weight="700" font-family="monospace">YOU ARE HERE: ${c.spot} (${curMove >= 0 ? "+" : ""}${curMove}%)${pnlLbl}</text>`;
    }

    svg += `</svg>`;
    const host = document.getElementById("vizSvgHost");
    host.innerHTML = svg;
    host.querySelectorAll(".tf-dot").forEach(el => {
      el.addEventListener("mouseenter", () => {
        const p = pts[Number(el.dataset.idx)];
        document.getElementById("vizHoverInfo").textContent =
          `Move ${p.move_pct > 0 ? "+" : ""}${p.move_pct}% (Spot ${p.spot}) | Assumed IV ${p.iv}% | Est PnL ${p.pnl >= 0 ? "+" : ""}$${p.pnl} (${p.roc >= 0 ? "+" : ""}${p.roc}% ROC)`;
      });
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

  // ── GLOBAL DISCOVERY (Any-Ticker Search, Universe Scanner & Custom Watchlist) ──
  function renderCustomWatchlistChips(tickers) {
    const cntEl = document.getElementById("customWlCount");
    const host = document.getElementById("customWlChips");
    if (cntEl) cntEl.textContent = String(tickers.length);
    if (!host) return;
    if (!tickers.length) {
      host.innerHTML = `<span class="muted">No custom tickers tracked yet — inspect any global symbol (like <b>RR.L</b>) and click <b>+ Track</b>.</span>`;
      return;
    }
    host.innerHTML = tickers.map(t => {
      const enc = encodeURIComponent(t.symbol);
      return `<span class="badge b-neutral" style="display:inline-flex;align-items:center;gap:6px;padding:4px 8px;">
        <button type="button" class="ghost sm" style="padding:0 2px;min-height:18px;font-weight:700;" data-action="inspect-symbol" data-sym="${enc}">${esc(t.symbol)}</button>
        <span class="muted">${esc(t.category)}</span>
        <button type="button" class="ghost sm" style="padding:0 5px;min-height:18px;font-size:11px;" data-action="manage-custom" data-op="remove" data-sym="${enc}" title="Remove from custom watchlist">&times;</button>
      </span>`;
    }).join("");
  }

  async function manageCustomTicker(action, symbol, category = "Custom_Discovery", notes = "") {
    try {
      const res = await api("/api/discovery/watchlist", "POST", { action, symbol, category, notes });
      renderAll(res.state);
      showToast(action === "add" ? `Added ${symbol} to custom watchlist.` : `Removed ${symbol} from custom watchlist.`, "success");
    } catch (err) { showToast(err.message, "error"); }
  }

  async function openDiscoveryChart(symbol) {
    const req = chartGuard.next();
    vizSignalKey = null;
    vizChartContext = null;
    document.getElementById("btnVizFill").style.display = "none";
    document.getElementById("spreadAuditPanel").style.display = "none";
    document.getElementById("vizTitle").textContent = `Loading Chart (${symbol})...`;
    document.getElementById("vizSubtitle").textContent = "";
    document.getElementById("vizMetrics").innerHTML = "";
    document.getElementById("vizLegend").innerHTML = "";
    document.getElementById("vizSvgHost").innerHTML = `<div class="muted" style="padding:36px;text-align:center;">Fetching OHLC bars for ${esc(symbol)}...</div>`;
    document.getElementById("vizTicket").textContent = "";
    openDialog(document.getElementById("vizModal"));
    try {
      const res = await api(`/api/discovery/chart?symbol=${encodeURIComponent(symbol)}`, "GET", null, { signal: req.signal });
      if (!chartGuard.isCurrent(req.id)) return;
      renderJdbChart(res.chart);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (!chartGuard.isCurrent(req.id)) return;
      document.getElementById("vizSvgHost").innerHTML = `<div style="color:var(--red);padding:20px;">Error: ${esc(err.message)}</div>`;
    }
  }

  async function inspectGlobalSymbol(symbol) {
    const sym = String(symbol || "").trim().toUpperCase();
    if (!sym) return;
    const host = document.getElementById("discInspectCard");
    host.innerHTML = `<div class="muted">Analyzing <b>${esc(sym)}</b> across Secular Breakout, JDB (W/M), and Connors RSI(2)+IBS...</div>`;
    try {
      const res = await api("/api/discovery/inspect", "POST", { symbol: sym, refresh_cache: false });
      const it = res.item;
      const enc = encodeURIComponent(it.symbol);
      const badgesHtml = (it.badges || []).map(b => `<span class="badge b-entry">${esc(humanSetup(b))}</span>`).join(" ");
      host.innerHTML = `
        <div style="border:1px solid var(--border-strong);border-radius:10px;padding:12px 14px;background:var(--panel-2);">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <strong style="font-size:16px;color:#fff;">${esc(it.symbol)}</strong>
              <span class="badge b-neutral">${esc(it.exchange)}</span>
              <span class="badge ${it.score >= 70 ? 'b-entry' : 'b-approach'}">Score ${it.score}/100</span>
              ${badgesHtml}
            </div>
            <div style="display:flex;gap:6px;">
              <button type="button" class="primary sm" data-action="open-disc-chart" data-sym="${enc}">Chart</button>
              <button type="button" class="success sm" data-action="manage-custom" data-op="add" data-sym="${enc}" data-cat="Custom_Discovery" data-note="${encodeURIComponent(it.summary || '')}">+ Track in Watchlist</button>
            </div>
          </div>
          <div class="mono" style="font-size:12.5px;margin-bottom:6px;">
            Price: <b>${it.close_display} ${esc(it.display_ccy)}</b> · 1Y: <b style="color:${it.ret_1y_pct >= 0 ? 'var(--green)' : 'var(--red)'}">${it.ret_1y_pct >= 0 ? '+' : ''}${it.ret_1y_pct}%</b> · vs 52wH: <b>${it.dist_52w_pct}%</b> · RSI(2): <b>${it.rsi2}</b> · IBS: <b>${it.ibs}</b>
          </div>
          <div style="font-size:12.5px;color:var(--text-secondary);margin-bottom:6px;">${esc(it.summary)}</div>
          <div class="ticket" style="font-size:12px;">${esc(it.execution_ticket)}</div>
        </div>`;
    } catch (err) {
      host.innerHTML = `<div style="color:var(--red);">Could not inspect ${esc(sym)}: ${esc(err.message)}</div>`;
    }
  }

  document.getElementById("btnDiscSearch").onclick = async () => {
    const q = document.getElementById("discQuery").value.trim();
    if (!q) return;
    const host = document.getElementById("discSearchHits");
    host.innerHTML = `<span class="muted">Searching global exchanges...</span>`;
    try {
      const res = await api(`/api/discovery/search?q=${encodeURIComponent(q)}`);
      const hits = res.results || [];
      if (!hits.length) {
        host.innerHTML = `<span class="muted">No global matches for "${esc(q)}". Try a Yahoo ticker symbol directly (e.g. RR.L, RHM.DE, GEV).</span>`;
        return;
      }
      host.innerHTML = hits.map(h => {
        const enc = encodeURIComponent(h.symbol);
        return `<button type="button" class="ghost sm" data-action="inspect-symbol" data-sym="${enc}">
          <b>${esc(h.symbol)}</b> · ${esc(h.name)} <span class="muted">(${esc(h.exchange)})</span>
        </button>`;
      }).join("");
    } catch (err) {
      host.innerHTML = `<span style="color:var(--red);">${esc(err.message)}</span>`;
    }
  };

  document.getElementById("btnDiscInspect").onclick = () => {
    const q = document.getElementById("discQuery").value.trim();
    if (q) inspectGlobalSymbol(q);
  };
  document.getElementById("discQuery").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      document.getElementById("btnDiscSearch").click();
    }
  });

  document.getElementById("btnRunDiscovery").onclick = async (e) => {
    const btn = e.currentTarget;
    const orig = btn.textContent;
    btn.disabled = true; btn.textContent = "Scanning...";
    const hint = document.getElementById("discStatusHint");
    hint.textContent = "Scanning global universe (parallel Yahoo cache)...";
    try {
      const res = await api("/api/discovery/scan", "POST", {
        universe: document.getElementById("discUniverse").value,
        include_live_screener: document.getElementById("chkDiscScreener").checked,
        refresh_cache: document.getElementById("chkRefresh").checked,
      });
      const rep = res.report;
      const opps = rep.opportunities || [];
      const bSubD = document.getElementById("subBadgeDiscovery");
      if (bSubD) {
        const cnt = rep.counts.opportunities || opps.length;
        bSubD.textContent = String(cnt);
        bSubD.style.display = cnt > 0 ? "inline-flex" : "none";
      }
      hint.textContent = `Scanned ${rep.scanned_count}/${rep.total_candidates} · ${rep.counts.secular_leaders} Multi-Year Leaders · ${rep.counts.jdb_setups} JDB · ${rep.counts.rsi2_ibs_entries} 2-Day Dips`;
      document.getElementById("discBody").innerHTML = opps.map(r => {
        const enc = encodeURIComponent(r.symbol);
        return `<tr>
          <td class="mono"><b>${r.score}</b></td>
          <td><strong style="color:#fff;">${esc(r.symbol)}</strong><div class="muted">${esc(r.exchange)} · ${esc(r.category)}</div></td>
          <td><span class="badge ${r.score >= 75 ? 'b-entry' : 'b-approach'}">${esc(humanSetup(r.primary_opportunity))}</span><div class="muted">${esc(r.summary)}</div></td>
          <td class="mono right"><b>${r.close_display}</b> <span class="muted">${esc(r.display_ccy)}</span></td>
          <td class="mono right"><b style="color:${r.ret_1y_pct >= 0 ? 'var(--green)' : 'var(--red)'}">${r.ret_1y_pct >= 0 ? '+' : ''}${r.ret_1y_pct}%</b><div class="muted">${r.dist_52w_pct}% vs 52wH</div></td>
          <td class="mono right">${r.rsi2}</td>
          <td class="mono" style="font-size:11.5px;max-width:320px;">${esc(r.execution_ticket)}</td>
          <td class="right" style="white-space:nowrap;">
            <button type="button" class="primary sm" style="margin-right:4px;" data-action="open-disc-chart" data-sym="${enc}">Chart</button>
            <button type="button" class="success sm" data-action="manage-custom" data-op="add" data-sym="${enc}" data-cat="${encodeURIComponent(r.category)}" data-note="${encodeURIComponent(r.summary)}">+ Track</button>
          </td>
        </tr>`;
      }).join("") || `<tr><td colspan="8" class="muted" style="text-align:center;padding:24px;">No opportunities matched in this scan.</td></tr>`;
    } catch (err) {
      hint.textContent = `Error: ${err.message}`;
    } finally {
      btn.disabled = false; btn.textContent = orig;
    }
  };

  // ── @JDB_TRADING X/TWITTER MONITOR & ENGINE COMPARISON ──────────────────────
  const humanSentiment = (s) => ({
    BULLISH: "Bullish",
    LEANING_BULLISH: "Leaning Bullish",
    NEUTRAL: "Neutral",
    CAUTIOUS: "Cautious",
    LEANING_BEARISH: "Leaning Bearish",
    BEARISH: "Bearish",
  }[s] || s || "Neutral");
  const sentimentBadgeCls = (s) => ({
    BULLISH: "b-entry",
    LEANING_BULLISH: "b-entry",
    BEARISH: "b-invalid",
    LEANING_BEARISH: "b-invalid",
    CAUTIOUS: "b-approach",
  }[s] || "b-neutral");
  const humanChange = (c) => ({
    NEW_TICKER: "New Ticker",
    DIRECTION_FLIP: "Direction Flip",
    LEVEL_UPDATE: "Levels Updated",
    EXIT_OR_TRIM: "Trim / Exit",
    POSITION_UPDATE: "Update",
    REITERATED: "Reiterated",
  }[c] || c || "Mention");
  const humanVerdict = (v) => ({
    ALIGNED: "Aligned \u2713",
    CONFLICT: "Conflict \u26A0",
    JDB_EARLY: "JDB Early · Monitor",
    MANAGEMENT_UPDATE: "Review Open Trade",
    INFO_WATCH: "Commentary",
    NO_DATA: "No Data",
  }[v] || v);
  const verdictBadgeCls = (v) => ({
    ALIGNED: "b-entry",
    CONFLICT: "b-invalid",
    JDB_EARLY: "b-approach",
    MANAGEMENT_UPDATE: "b-approach",
  }[v] || "b-neutral");

  let jdbCfgPopulated = false;
  function renderJdbFeed(feed) {
    if (!feed) return;
    const cfg = feed.config || {};
    const ov = feed.overall_sentiment || {};
    const posts = feed.posts || [];
    const summary = feed.ticker_summary || [];

    const badge = document.getElementById("subBadgeJdbFeed");
    if (badge) {
      badge.textContent = String(posts.length);
      badge.style.display = posts.length > 0 ? "inline-flex" : "none";
    }

    const sentBadge = document.getElementById("jdbOverallSentBadge");
    if (sentBadge) {
      const sc = Number(ov.avg_score || 0);
      sentBadge.textContent = ov.sample_size
        ? `Sentiment: ${ov.label} (${sc >= 0 ? "+" : ""}${sc})`
        : "No posts tracked yet";
      sentBadge.className = "badge " + (sc >= 10 ? "b-entry" : (sc <= -10 ? "b-invalid" : "b-neutral"));
    }

    const srcBadge = document.getElementById("jdbFeedSourceBadge");
    if (srcBadge) srcBadge.textContent = `Source: ${cfg.active_source || "Manual Paste"}`;

    if (!jdbCfgPopulated) {
      const hEl = document.getElementById("jdbCfgHandle");
      const rEl = document.getElementById("jdbCfgRss");
      const aEl = document.getElementById("jdbCfgAutoAdd");
      if (hEl) hEl.value = cfg.handle || "JDB_trading";
      if (rEl) rEl.value = cfg.rss_feed_url || "";
      if (aEl) aEl.checked = Boolean(cfg.auto_add_to_watchlist);
      jdbCfgPopulated = true;
    }

    const cmpBody = document.getElementById("jdbCompareBody");
    if (cmpBody) {
      cmpBody.innerHTML = summary.map(r => {
        const enc = encodeURIComponent(r.symbol);
        const lv = r.jdb_levels || {};
        const lvBits = [];
        if (lv.entry) lvBits.push(`Entry ${lv.entry}`);
        if (lv.stop) lvBits.push(`SL ${lv.stop}`);
        if (lv.target) lvBits.push(`Tgt ${lv.target}`);
        if (lv.k1) lvBits.push(`K1 ${lv.k1}`);
        if (lv.rr) lvBits.push(`${lv.rr}x R/R`);
        const hints = (r.jdb_setup_hints || []).join(" · ");

        const engLevels = [];
        if (r.engine_trigger) engLevels.push(`Trig ${r.engine_trigger}`);
        if (r.engine_stop) engLevels.push(`SL ${r.engine_stop}`);
        if (r.engine_target) engLevels.push(`Tgt ${r.engine_target}`);
        if (r.engine_rr) engLevels.push(`${r.engine_rr}x`);

        const trackBtn = r.in_watchlist
          ? `<span class="badge b-filled">Tracked &#10003;</span>`
          : `<button type="button" class="success sm" data-action="manage-custom" data-op="add" data-sym="${enc}" data-cat="JDB_X_Feed" data-note="${encodeURIComponent(r.verdict_note || '')}">+ Track</button>`;

        return `<tr>
          <td>
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
              <strong style="font-size:13.5px;color:#fff;">${esc(r.symbol)}</strong>
              <span class="badge ${r.change_type === 'DIRECTION_FLIP' || r.change_type === 'EXIT_OR_TRIM' ? 'b-invalid' : (r.change_type === 'NEW_TICKER' ? 'b-entry' : 'b-approach')}">${esc(humanChange(r.change_type))}</span>
            </div>
            <div class="muted">${esc(r.change_note)}</div>
          </td>
          <td>
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
              <b>${esc(r.jdb_direction)}</b>
              <span class="badge ${sentimentBadgeCls(r.jdb_sentiment)}">${esc(humanSentiment(r.jdb_sentiment))}</span>
            </div>
            ${hints ? `<div class="muted">${esc(hints)}</div>` : ""}
            ${lvBits.length ? `<div class="mono" style="font-size:11.5px;margin-top:2px;">${esc(lvBits.join(" · "))}</div>` : ""}
          </td>
          <td>
            <div><b>${esc(humanSetup(r.engine_primary))}</b> ${r.engine_close != null ? `<span class="mono muted">(${r.engine_close} ${esc(r.engine_ccy || 'USD')})</span>` : ""}</div>
            ${engLevels.length ? `<div class="mono" style="font-size:11.5px;">${esc(engLevels.join(" · "))}</div>` : ""}
            <div class="muted">${esc(r.engine_summary || "")}</div>
          </td>
          <td>
            <span class="badge ${verdictBadgeCls(r.verdict)}">${esc(humanVerdict(r.verdict))}</span>
            <div class="muted" style="margin-top:3px;max-width:240px;">${esc(r.verdict_note || "")}</div>
          </td>
          <td class="right" style="white-space:nowrap;">
            <button type="button" class="primary sm" style="margin-right:4px;" data-action="open-disc-chart" data-sym="${enc}">Chart</button>
            ${trackBtn}
          </td>
        </tr>`;
      }).join("") || `<tr><td colspan="5" class="muted" style="text-align:center;padding:24px;">Paste a @JDB_trading post above (or configure X/RSS sync) to compare JDB's proposal against your Engine side-by-side.</td></tr>`;
    }

    const listEl = document.getElementById("jdbPostList");
    if (listEl) {
      listEl.innerHTML = posts.map(p => {
        const encId = encodeURIComponent(p.post_id);
        const cmps = (p.comparisons || []).map(c =>
          `<span class="badge ${verdictBadgeCls(c.verdict)}">${esc(c.symbol)} · ${esc(humanVerdict(c.verdict))}</span>`
        ).join(" ");
        const linkHtml = (p.url && p.url.startsWith("https://"))
          ? `<a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer" class="muted" style="text-decoration:underline;">Open post &nearr;</a>`
          : "";
        return `
          <div class="jdb-post-card">
            <div class="jdb-post-head">
              <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;">
                <strong>@${esc(p.handle || "JDB_trading")}</strong>
                <span class="badge ${sentimentBadgeCls(p.sentiment)}">${esc(humanSentiment(p.sentiment))} (${p.sentiment_score >= 0 ? "+" : ""}${p.sentiment_score})</span>
                <span class="badge b-neutral">${esc(p.direction || "NEUTRAL")}</span>
                <span class="muted mono">${esc((p.posted_at || "").slice(0, 16))}</span>
                ${linkHtml}
              </div>
              <button type="button" class="ghost sm" data-action="delete-jdb-post" data-id="${encId}" title="Remove post">&times;</button>
            </div>
            <div style="font-size:13px;color:var(--text-secondary);line-height:1.5;">${esc(p.text)}</div>
            ${cmps ? `<div style="display:flex;flex-wrap:wrap;gap:6px;">${cmps}</div>` : ""}
          </div>`;
      }).join("") || `<div class="muted" style="padding:22px;text-align:center;">No @JDB_trading posts stored yet.</div>`;
    }
  }

  async function deleteJdbPostItem(postId) {
    try {
      const res = await api("/api/jdb-feed/delete", "POST", { post_id: postId });
      renderAll(res.state);
      showToast("Post removed.", "info");
    } catch (err) { showToast(err.message, "error"); }
  }

  document.getElementById("btnJdbFeedCfgToggle").onclick = () => {
    const box = document.getElementById("jdbFeedCfgBox");
    box.style.display = box.style.display === "none" ? "block" : "none";
  };

  document.getElementById("btnJdbCfgSave").onclick = async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true; btn.textContent = "Saving...";
    const msg = document.getElementById("jdbFeedStatusMsg");
    try {
      const res = await api("/api/jdb-feed/config", "POST", {
        handle: document.getElementById("jdbCfgHandle").value.trim(),
        rss_feed_url: document.getElementById("jdbCfgRss").value.trim(),
        x_bearer_token: document.getElementById("jdbCfgToken").value.trim(),
        auto_add_to_watchlist: document.getElementById("jdbCfgAutoAdd").checked,
      });
      document.getElementById("jdbCfgToken").value = "";
      document.getElementById("jdbFeedCfgBox").style.display = "none";
      msg.textContent = `Saved feed settings (@${res.config.handle} · ${res.config.active_source}).`;
      jdbCfgPopulated = false;
      renderAll(res.state);
    } catch (err) {
      msg.textContent = `Error: ${err.message}`;
    } finally {
      btn.disabled = false; btn.textContent = "Save Feed Settings";
    }
  };

  document.getElementById("btnJdbIngest").onclick = async (e) => {
    const text = document.getElementById("jdbPostInput").value.trim();
    if (!text) return;
    const btn = e.currentTarget;
    btn.disabled = true; btn.textContent = "Analyzing...";
    const msg = document.getElementById("jdbFeedStatusMsg");
    msg.textContent = "Parsing tickers, sentiment, changes & running live Engine comparison...";
    try {
      const res = await api("/api/jdb-feed/ingest", "POST", {
        text,
        url: document.getElementById("jdbPostUrl").value.trim(),
        auto_add: document.getElementById("jdbPostAutoAdd").checked,
      });
      const p = res.post;
      document.getElementById("jdbPostInput").value = "";
      document.getElementById("jdbPostUrl").value = "";
      const addedTxt = (p.auto_added && p.auto_added.length) ? ` · Added to watchlist: ${p.auto_added.join(", ")}` : "";
      msg.textContent = `Analyzed (${humanSentiment(p.sentiment)} · ${(p.tickers || []).length} ticker(s))${addedTxt}.`;
      renderAll(res.state);
    } catch (err) {
      msg.textContent = `Error: ${err.message}`;
    } finally {
      btn.disabled = false; btn.textContent = "Analyze & Compare vs Engine";
    }
  };

  document.getElementById("btnJdbFeedSync").onclick = async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true; btn.textContent = "Syncing...";
    const msg = document.getElementById("jdbFeedStatusMsg");
    try {
      const res = await api("/api/jdb-feed/sync", "POST", {});
      msg.textContent = `${res.result.note} (new posts: ${res.result.new_count})`;
      renderAll(res.state);
    } catch (err) {
      msg.textContent = `Error: ${err.message}`;
    } finally {
      btn.disabled = false; btn.textContent = "Sync X / RSS";
    }
  };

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
