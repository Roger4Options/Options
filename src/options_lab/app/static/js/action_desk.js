/**
 * Action Desk (Queue + Trade Inspector) & Watchlist Radar Table renderer.
 */

import {
  badgeClass,
  cleanCopy,
  esc,
  fmtUsd,
  formatTicketHtml,
  humanCategory,
  humanSetup,
  humanState,
  humanTf,
  humanTier,
  isBlockedSignal,
  shortTf,
  tip,
} from "./formatters.js";
import { renderCardMiniViz } from "./charts.js";

export function shortVehicleFlag(label) {
  if (!label) return "";
  const paren = String(label).match(/\(([^)]+)\)/);
  if (paren && paren[1]) return paren[1].trim().slice(0, 10);
  const low = String(label).toLowerCase();
  if (low.includes("spread")) return "Spread";
  if (low.includes("original")) return "JDB";
  return String(label).split(/\s+/)[0].slice(0, 10);
}

export function shortSimPct(sim) {
  if (!sim || !sim.available || sim.sim_pnl_usd == null) return null;
  if (sim.sim_bp_pct != null) return `${sim.sim_bp_pct >= 0 ? "+" : ""}${sim.sim_bp_pct}%`;
  const m = String(sim.label || "").match(/[+-]?\d+(?:\.\d+)?%/);
  if (m) return m[0];
  return `${sim.sim_pnl_usd >= 0 ? "+" : ""}${fmtUsd(sim.sim_pnl_usd)}`;
}

export function renderActionDeskView({ queue, armedCount, selectedKey, scrollSelected = false, restoreFocus = false }) {
  const items = queue || [];
  const armed = armedCount || 0;

  const emptyHost = document.getElementById("actionEmptyHost");
  const splitDesk = document.getElementById("actionSplitDesk");
  const listEl = document.getElementById("actionQueueList");
  const inspEl = document.getElementById("actionInspector");

  if (!items.length) {
    splitDesk.style.display = "none";
    listEl.innerHTML = "";
    inspEl.innerHTML = "";
    emptyHost.innerHTML = `
      <div class="empty-state">
        <div style="font-size:14.5px;font-weight:700;color:var(--text);margin-bottom:5px;">All quiet today — nothing needs an order right now</div>
        <div>Live watcher is monitoring <b>${armed}</b> setups automatically.
          <a href="#" data-action="switch-tab" data-tab="explore" data-sub="radar" style="color:var(--text);text-decoration:underline;font-weight:600;margin-left:4px;">Browse Watchlist &rarr;</a>
          <span class="muted" style="margin:0 6px;">&middot;</span>
          <a href="#" data-action="switch-tab" data-tab="explore" data-sub="discovery" style="color:var(--text);text-decoration:underline;font-weight:600;">Explore Global Stocks &rarr;</a>
        </div>
      </div>`;
    return null;
  }

  emptyHost.innerHTML = "";
  splitDesk.style.display = "";

  const activeKey = (selectedKey && items.some(s => s.signal_key === selectedKey))
    ? selectedKey
    : items[0].signal_key;

  const renderQueueRow = (s) => {
    const isTf = s.sleeve === "timeflies";
    const isMr = s.sleeve === "mean_reversion";
    const pl = s.payload || {};
    const isEntry = s.state === "ENTRY_SIGNAL";
    const isStandDown = isTf && (s.state === "BLOCKED_NEG_VRP" || s.state === "INVALIDATED" || (pl.vrp_pts != null && Number(pl.vrp_pts) < 0));
    const isSel = s.signal_key === activeKey;
    const encKey = encodeURIComponent(s.signal_key);
    const mr = s.max_return || {};
    const sim = s.simulated_pnl || {};
    const simTxt = shortSimPct(sim);
    const simCol = sim.sim_pnl_usd == null ? "var(--muted)" : (sim.sim_pnl_usd >= 0 ? "var(--green)" : "var(--red)");
    const distCol = isTf
      ? ((pl.vrp_pts != null && Number(pl.vrp_pts) < 0) ? "var(--red)" : "var(--green)")
      : (isMr ? (isEntry ? "var(--green)" : "var(--amber)") : (s.distance_pct <= 0 ? "var(--green)" : "var(--amber)"));
    const distTxt = isTf
      ? `VRP ${pl.vrp_pts != null ? (Number(pl.vrp_pts) >= 0 ? "+" : "") + pl.vrp_pts : s.distance_pct}`
      : (isMr ? `RSI ${pl.rsi2 ?? "—"} · IBS ${pl.ibs ?? "—"}` : `${s.distance_pct > 0 ? "+" : ""}${s.distance_pct}%`);
    const vehFlag = (s.payload && s.payload.best_label) ? shortVehicleFlag(s.payload.best_label) : "";

    const flags = [];
    if (s.event_risk && s.event_risk.has_warning) {
      flags.push(`<span class="q-flag warn" title="${esc(s.event_risk.note)}">&#9888; ${esc(s.event_risk.badge)}</span>`);
    }
    if (s.correlation_risk && s.correlation_risk.would_breach) {
      flags.push(`<span class="q-flag risk" title="${esc(s.correlation_risk.warning)}">&#9888; ${esc(s.correlation_risk.badge || "Corr")}</span>`);
    }
    if (vehFlag) {
      flags.push(`<span class="q-flag veh" title="${esc(s.payload.best_label)}">&#9733; ${esc(vehFlag)}</span>`);
    }

    const maxRetHtml = (mr.max_return_usd > 0 && mr.return_on_bp_pct != null)
      ? `<span style="color:var(--green);font-weight:700;">+${esc(mr.return_on_bp_pct)}% BP</span>`
      : `<span class="muted">—</span>`;
    const simHtml = simTxt ? `<span style="color:${simCol};font-weight:600;">Sim ${esc(simTxt)}</span>` : "";

    const pillCls = isEntry ? "entry" : (isStandDown ? "risk" : "appr");
    const pillTxt = isTf
      ? (isEntry ? "ENTER" : (isStandDown ? "WAIT" : "WATCH"))
      : (isEntry ? "READY" : "NEAR");

    return `
      <div class="q-row ${isEntry ? "entry" : "approaching"} ${isSel ? "selected" : ""}"
           role="option" tabindex="${isSel ? "0" : "-1"}" aria-selected="${isSel ? "true" : "false"}"
           data-action="select-signal" data-key="${encKey}">
        <div class="q-left">
          <div class="q-top">
            <span class="q-pill ${pillCls}">${esc(pillTxt)}</span>
            <span class="q-sym">${esc(s.symbol)}</span>
            ${flags.length ? `<span class="q-flags">${flags.join("")}</span>` : ""}
          </div>
          <div class="q-meta">${esc(shortTf(s.timeframe))} &middot; ${esc((s.direction || "").toUpperCase())} &middot; ${esc(humanSetup(s.setup_type))}</div>
        </div>
        <div class="q-right mono">
          <div class="q-price-line">${esc(s.last_price)}<span class="q-dist" style="color:${distCol};">${esc(distTxt)}</span></div>
          <div class="q-ret-line">${maxRetHtml}${simHtml ? `<span style="color:var(--dim);">&middot;</span>${simHtml}` : ""}</div>
        </div>
      </div>`;
  };

  const tfQueue = items.filter(s => s.sleeve === "timeflies");
  const jdbQueue = items.filter(s => s.sleeve === "jdb");
  const mrQueue = items.filter(s => s.sleeve === "mean_reversion");
  let queueHtml = "";
  if (tfQueue.length) {
    queueHtml += `<div class="queue-group-hdr" role="presentation"><span>Weekly Income &middot; TimeFlies</span><span class="mono">${tfQueue.length}</span></div>`;
    queueHtml += tfQueue.map(renderQueueRow).join("");
  }
  if (jdbQueue.length) {
    queueHtml += `<div class="queue-group-hdr" role="presentation"><span>Big Swings &middot; JDB</span><span class="mono">${jdbQueue.length}</span></div>`;
    queueHtml += jdbQueue.map(renderQueueRow).join("");
  }
  if (mrQueue.length) {
    queueHtml += `<div class="queue-group-hdr" role="presentation"><span>2-Day Dips &middot; RSI(2)+IBS</span><span class="mono">${mrQueue.length}</span></div>`;
    queueHtml += mrQueue.map(renderQueueRow).join("");
  }
  listEl.innerHTML = queueHtml;

  const selEl = listEl.querySelector(".q-row.selected");
  if (selEl) {
    if (scrollSelected) selEl.scrollIntoView({ block: "nearest" });
    if (restoreFocus && selEl instanceof HTMLElement) selEl.focus({ preventScroll: true });
  }

  const s = items.find(x => x.signal_key === activeKey) || items[0];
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
        <span class="badge b-neutral">${esc(humanTf(s.timeframe))} &middot; ${esc(humanSetup(s.setup_type))} &middot; ${esc((s.direction || "").toUpperCase())}</span>
        ${(s.event_risk && s.event_risk.has_warning) ? `<span class="badge b-approach" title="${esc(s.event_risk.note)}">&#9888; ${esc(s.event_risk.badge)}</span>` : ""}
        ${(s.correlation_risk && s.correlation_risk.would_breach) ? `<span class="badge b-invalid" title="${esc(s.correlation_risk.warning)}">&#9888; ${esc(s.correlation_risk.badge)}</span>` : ""}
      </div>
      <span class="badge ${badgeClass(s.state)}">${esc(inspStateTxt)}</span>
    </div>

    <div class="levels mono">
      ${s.sleeve === "timeflies" ? `
        <div><span>Spot</span><b>${esc(s.last_price)}</b></div>
        <div><span>ATM IV / Cap</span><b>${esc(pl.atm_iv_pct ?? "—")}% / &le;${esc(pl.max_iv_cap_pct ?? "—")}%</b></div>
        <div><span>VRP ${tip("vrp")}</span><b style="color:${(pl.vrp_pts ?? 0) < 0 ? "var(--red)" : "var(--green)"};">${pl.vrp_pts != null ? (Number(pl.vrp_pts) >= 0 ? "+" : "") + esc(pl.vrp_pts) + " pts" : "—"}</b></div>
        <div><span>2-DTE Breakevens ${tip("dte", "left")}</span><b style="color:#4ade80;">${esc(s.stop_price || "—")} – ${esc(s.target_price || "—")}</b></div>
      ` : (s.sleeve === "mean_reversion" ? `
        <div><span>Live / Micro</span><b>${esc(s.last_price)} <span class="muted">(${esc(pl.micro || "Micro")})</span></b></div>
        <div><span>RSI(2) ${tip("rsi2")} / IBS ${tip("ibs")}</span><b style="color:${Number(pl.rsi2) < 10 && Number(pl.ibs) < 0.25 ? "var(--green)" : "var(--amber)"};">${esc(pl.rsi2 ?? "—")} / ${esc(pl.ibs ?? "—")}</b></div>
        <div><span>Trend Filter</span><b style="color:${pl.above_trend ? "var(--green)" : "var(--red)"};">${pl.above_trend ? "Bullish (> SMA200)" : "Bearish (< SMA200)"}</b></div>
        <div><span>Hard Stop / Exit</span><b style="color:#f87171;">${esc(s.stop_price || "—")}</b> <span style="display:inline;color:#4ade80;">/ ${esc(s.target_price || "—")}</span></div>
      ` : `
        <div><span>Live Price</span><b>${esc(s.last_price)}</b></div>
        <div><span>Entry Trigger ${s.tier === "TIER2" ? tip("golden_pocket") : ""}</span><b>${esc(s.trigger_price)}</b> <span style="display:inline;color:${distCol};font-size:11px;">(${s.distance_pct > 0 ? "+" : ""}${esc(s.distance_pct)}%)</span></div>
        <div><span>Hard Stop (-1R) ${tip("r1")}</span><b style="color:#f87171;">${esc(s.stop_price || "—")}</b></div>
        <div><span>K1 ${tip("k1", "left")} / Target</span><b style="color:#4ade80;">${esc(s.k1_price || "—")} / ${esc(s.target_price || "—")}</b></div>
      `)}
    </div>

    ${(hasMr || hasBest || showTfGuardCard) ? `
    <div class="highlight-row${hlSingle ? " single" : ""}">
      ${hasMr ? `
      <div class="hl-pill return">
        <span class="hl-k">Max Possible Return ${tip("bp", "right")}</span>
        <div class="num"><b style="color:var(--green);font-size:13.5px;">+${esc(mr.return_on_bp_pct)}% on BP</b> <span class="muted">(+${fmtUsd(mr.max_return_usd)} &middot; +${esc(mr.max_r)}R${esc(acctTag)})</span></div>
        <div class="muted">Risk ${fmtUsd(mr.risk_usd)} &middot; ${esc(mr.basis || "")}</div>
      </div>` : ""}
      ${hasBest ? `
      <div class="hl-pill vehicle">
        <span class="hl-k" style="color:${bestMatchesActive ? "var(--amber)" : "var(--muted)"};">${bestMatchesActive ? "&#9733; Best Instrument" : "Alt. Vehicle (Auto Mode)"}</span>
        <div><b>${esc(pl.best_label)}</b></div>
        <div class="muted">${esc(bestMatchesActive ? (pl.best_reason || "") : `${pl.best_reason || ""} · Ticket below uses your active profile mode.`)}</div>
      </div>` : ""}
      ${showTfGuardCard ? `
      <div class="hl-pill vehicle" style="${blocked ? "border-color:var(--red-border);background:var(--red-bg);" : ""}">
        <span class="hl-k" style="color:${blocked ? "var(--red)" : "var(--amber)"};">${blocked ? "&#9888; Entry Guard Active" : "Weekly Entry Window"}</span>
        <div><b>${blocked ? "Do Not Enter This Cycle" : "Thu 19:30–22:00 CET"}</b></div>
        <div class="muted">${esc(pl.front_expiry ? `Front ${pl.front_expiry} / Back ${pl.back_expiry || "—"} · Exit ${pl.hard_exit_date || "2 DTE"}` : "Exit unconditionally at 2 DTE (Wed)")}</div>
      </div>` : ""}
    </div>` : ""}

    ${renderCardMiniViz(s)}

    <div class="ticket-block">
      <div class="ticket-head">
        <span class="ticket-label">Order Ticket</span>
        <button type="button" class="ghost sm" data-action="copy-ticket" title="Copy order ticket to clipboard">Copy</button>
      </div>
      <div class="ticket">${formatTicketHtml(cleanCopy(s.execution_summary))}</div>
      ${s.wait_note ? `<div class="card-wait">${esc(cleanCopy(s.wait_note))}</div>` : ""}
    </div>

    <div class="insp-actions">
      <button type="button" class="primary sm" data-action="open-viz" data-key="${encKey}">Chart &amp; Quote Audit</button>
      <button type="button" class="${fillBtnCls}" title="${esc(fillBtnTip)}" data-action="open-fill" data-key="${encKey}">${fillBtnLbl}</button>
      <button type="button" class="danger sm" data-action="dismiss-sig" data-key="${encKey}">Dismiss</button>
    </div>
  `;

  return activeKey;
}

export function renderRadarTableView({ signals, activeFilter, radarQuery }) {
  const sigs = signals || [];
  const q = String(radarQuery || "").trim().toLowerCase();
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
      const hay = `${s.symbol || ""} ${s.category || ""} ${s.tier || ""} ${s.setup_type || ""} ${s.state || ""} ${s.execution_summary || ""}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  document.getElementById("radarBody").innerHTML = filtered.map(s => {
    const isTf = s.sleeve === "timeflies";
    const isMr = s.sleeve === "mean_reversion";
    const pl = s.payload || {};
    const trigCell = isTf
      ? `<b>IV ${esc(pl.atm_iv_pct ?? "—")}% / &le;${esc(pl.max_iv_cap_pct ?? "—")}%</b><div class="muted" style="color:${s.distance_pct < 0 ? "var(--red)" : "var(--green)"}">VRP: ${s.distance_pct >= 0 ? "+" : ""}${esc(s.distance_pct)} pts (${s.distance_pct < 0 ? "NO ENTRY" : "OK"})</div>`
      : (isMr
        ? `<b>RSI(2) ${esc(pl.rsi2 ?? "—")} · IBS ${esc(pl.ibs ?? "—")}</b><div class="muted" style="color:${pl.above_trend ? "var(--green)" : "var(--red)"}">SMA200: ${pl.above_trend ? "ABOVE" : "BELOW"} (${esc(pl.trend_ma ?? "—")})</div>`
        : `<b>${esc(s.trigger_price)}</b><div class="muted">${s.distance_pct > 0 ? "+" : ""}${esc(s.distance_pct)}%</div>`);
    const levelsCell = isTf
      ? `2-DTE BE: ${esc(s.stop_price)} – ${esc(s.target_price)}<div class="muted">Exit: ${esc(pl.hard_exit_date || "2 DTE")}</div>`
      : (isMr
        ? `SL ${esc(s.stop_price)} / Tgt ${esc(s.target_price)}<div class="muted">${esc(pl.micro || "Micro")} · Exit PrevHi/SMA5/7d</div>`
        : `${esc(s.stop_price)} / ${esc(s.k1_price || "—")} / ${esc(s.target_price)}`);
    const radarStateTxt = humanState(s.state, s);
    const mr = s.max_return || {};
    const acctTag = mr.return_on_acct_pct != null ? ` · +${mr.return_on_acct_pct}% Acct` : "";
    const mrCell = (mr.max_return_usd > 0)
      ? `<b style="color:var(--green);">+${esc(mr.return_on_bp_pct)}% on BP</b><div class="muted">+${fmtUsd(mr.max_return_usd)} · +${esc(mr.max_r)}R${esc(acctTag)}</div>`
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
          ${(s.event_risk && s.event_risk.has_warning) ? `<span class="badge b-approach" title="${esc(s.event_risk.note)}">&#9888; ${esc(s.event_risk.badge)}</span>` : ""}
          ${(s.correlation_risk && s.correlation_risk.would_breach) ? `<span class="badge b-invalid" title="${esc(s.correlation_risk.warning)}">&#9888; ${esc(s.correlation_risk.badge)}</span>` : ""}
        </div>
        <div class="muted">${esc(humanCategory(s.category))}</div>
      </td>
      <td>
        <div><b>${esc(humanSetup(s.setup_type))}</b> <span class="muted">(${esc(humanTf(s.timeframe))})</span></div>
        <div class="muted">${esc(humanTier(s.tier))} · ${esc((s.direction || "").toUpperCase())}</div>
      </td>
      <td class="mono right nowrap"><b>${esc(s.last_price)}</b></td>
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
