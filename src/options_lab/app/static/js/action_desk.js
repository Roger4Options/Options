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

export function isFuturesSignal(s) {
  if (!s) return false;
  const sym = String(s.symbol || "").toUpperCase();
  const cat = String(s.category || "").toLowerCase();
  const pl = s.payload || {};
  const inst = String(pl.recommended_instrument || "").toLowerCase();
  return sym.endsWith("=F") || cat.startsWith("futures_") || inst === "cme_micro_future" || inst === "cme_emini_future";
}

export function shortVehicleFlag(label) {
  if (!label) return "";
  const txt = String(label);
  const cme = txt.match(/^CME\s+(?:Micro|E-Mini)?\s*([A-Z0-9]+)\s*\((\d+x)/i);
  if (cme) return `${cme[1]} ${cme[2]}`.slice(0, 10);
  const paren = txt.match(/\(([^)]+)\)/);
  if (paren && paren[1]) return paren[1].trim().slice(0, 10);
  const low = txt.toLowerCase();
  if (low.includes("spread")) return "Spread";
  if (low.includes("original")) return "JDB";
  return txt.split(/\s+/)[0].slice(0, 10);
}

export function shortSimPct(sim) {
  if (!sim || !sim.available || sim.sim_pnl_usd == null) return null;
  if (sim.sim_bp_pct != null) return `${sim.sim_bp_pct >= 0 ? "+" : ""}${sim.sim_bp_pct}%`;
  const m = String(sim.label || "").match(/[+-]?\d+(?:\.\d+)?%/);
  if (m) return m[0];
  return `${sim.sim_pnl_usd >= 0 ? "+" : ""}${fmtUsd(sim.sim_pnl_usd)}`;
}

export function compactOrderChip(part) {
  const txt = String(part || "").trim();
  if (!txt) return "—";
  const optM = txt.match(/Opts?:\s*(?:Buy|Sell)?\s*([0-9.]+[CP])\s*\/\s*(?:Buy|Sell)?\s*([0-9.]+[CP])/i);
  if (optM) {
    const rrM = txt.match(/R\/R\s*([0-9.]+x)/i);
    const costM = txt.match(/(?:costs|max loss)\s*(\$[0-9]+(?:,[0-9]{3})*)/i);
    const bits = [`Opts ${optM[1]}/${optM[2]}`];
    if (rrM) bits.push(rrM[1]);
    if (costM) bits.push(costM[1]);
    return bits.join(" · ");
  }
  const futM = txt.match(/Fut:\s*(BUY|SELL)\s+(\d+x\s+[A-Z0-9]+)/i);
  if (futM) {
    const riskM = txt.match(/risk\s*(\$[0-9]+(?:,[0-9]{3})*)/i);
    const rrM = txt.match(/\(([0-9.]+x)\)/i);
    const bits = [`Fut ${futM[1].toUpperCase()} ${futM[2]}`];
    if (riskM) bits.push(`Risk ${riskM[1]}`);
    if (rrM) bits.push(rrM[1]);
    return bits.join(" · ");
  }
  return txt.length > 52 ? `${txt.slice(0, 49)}…` : txt;
}

export function buildPortfolioGuardBannerHtml({ riskBudgetRemaining, directionalExposure, blockedCount = 0 }) {
  const atBudgetCap = riskBudgetRemaining != null && Number(riskBudgetRemaining) <= 0;
  const exp = directionalExposure || {};
  const corrBreached = Boolean(exp.cap_breached);
  if (!atBudgetCap && !corrBreached) return "";
  const parts = [];
  if (atBudgetCap) parts.push("Risk Budget $0 (At Cap)");
  if (corrBreached) {
    const side = esc(exp.equity_dominant_side || "EQUITY");
    const pct = exp.equity_dominant_pct != null ? `${esc(exp.equity_dominant_pct)}%` : "";
    const capPct = exp.cap_pct != null ? `${esc(exp.cap_pct)}%` : "6%";
    const capUsd = exp.cap_usd != null ? ` (${fmtUsd(exp.cap_usd)})` : "";
    parts.push(`Correlated Equity ${side} ${pct} &gt; ${capPct} cap${capUsd}`);
  }
  const note = blockedCount > 0
    ? `${blockedCount} affected setup${blockedCount === 1 ? "" : "s"} dimmed — wait for an open position to close before adding correlated risk.`
    : "Watch-only mode for correlated equity entries until open risk drops below cap.";
  return `
    <div class="desk-guard-banner ${atBudgetCap ? "is-hard" : ""}" role="status">
      <div>
        <span class="guard-title">&#9888; Watch-Only &middot; ${parts.join(" &middot; ")}</span>
        <div class="guard-note">${esc(note)}</div>
      </div>
      <button type="button" class="ghost sm" data-action="switch-tab" data-tab="portfolio">Review Open Risk &rarr;</button>
    </div>`;
}

export function renderActionDeskView({
  queue,
  armedCount,
  selectedKey,
  scrollSelected = false,
  restoreFocus = false,
  riskBudgetRemaining = null,
  directionalExposure = null,
}) {
  const items = queue || [];
  const armed = armedCount || 0;

  const guardHost = document.getElementById("actionGuardBannerHost");
  const emptyHost = document.getElementById("actionEmptyHost");
  const splitDesk = document.getElementById("actionSplitDesk");
  const listEl = document.getElementById("actionQueueList");
  const inspEl = document.getElementById("actionInspector");

  const atBudgetCap = riskBudgetRemaining != null && Number(riskBudgetRemaining) <= 0;
  const corrBreached = Boolean(directionalExposure && directionalExposure.cap_breached);
  const bannerActive = Boolean(guardHost && (atBudgetCap || corrBreached));
  const blockedCnt = items.filter(s =>
    (s.sleeve === "jdb" && atBudgetCap) || Boolean(s.correlation_risk && s.correlation_risk.would_breach)
  ).length;
  if (guardHost) {
    guardHost.innerHTML = buildPortfolioGuardBannerHtml({
      riskBudgetRemaining,
      directionalExposure,
      blockedCount: blockedCnt,
    });
  }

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
    const corrHit = Boolean(s.correlation_risk && s.correlation_risk.would_breach);
    if (corrHit && !bannerActive) {
      flags.push(`<span class="q-flag risk" title="${esc(s.correlation_risk.warning)}">&#9888; Cap</span>`);
    }
    const isRowCapBlocked = (s.sleeve === "jdb" && atBudgetCap) || corrHit;
    const liveFutOver = Boolean(mr.live_fut_exceeds_1r && s.tier !== "TIER2");
    if (liveFutOver) {
      flags.push(`<span class="q-flag risk" title="Live 1x ${esc(mr.live_fut_micro || "Future")} stop risk ${fmtUsd(mr.live_fut_risk_1x_usd)} (${esc(mr.live_fut_risk_in_1r)}R) exceeds 1R (${fmtUsd(mr.account_1r_usd)})">&#9888; ${esc(mr.live_fut_risk_in_1r)}R</span>`);
    } else if (mr.exceeds_1r && mr.risk_in_1r != null) {
      flags.push(`<span class="q-flag warn" title="1x minimum contract risk ${fmtUsd(mr.risk_usd)} (${esc(mr.risk_in_1r)}R) exceeds 1R (${fmtUsd(mr.account_1r_usd)})">&#9888; ${esc(mr.risk_in_1r)}R</span>`);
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
      <div class="q-row ${isEntry ? "entry" : "approaching"} ${isSel ? "selected" : ""} ${isRowCapBlocked ? "is-cap-blocked" : ""}"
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
  const riskRTag = mr.risk_in_1r != null
    ? (mr.exceeds_1r
      ? `<span style="color:var(--amber);font-weight:600;">(-${esc(mr.risk_in_1r)}R &gt; 1R=${fmtUsd(mr.account_1r_usd)})</span>`
      : `(-${esc(mr.risk_in_1r)}R)`)
    : "";
  const tradeRrTag = (mr.trade_rr != null && Number(mr.trade_rr) > 0 && s.sleeve !== "timeflies")
    ? ` &middot; Trade R/R <b>${esc(mr.trade_rr)}x</b>`
    : "";
  const liveFutLine = (mr.live_fut_risk_1x_usd != null)
    ? (() => {
        const micro = esc(mr.live_fut_micro || "Future");
        const rTxt = mr.live_fut_risk_in_1r != null ? ` (-${esc(mr.live_fut_risk_in_1r)}R${mr.live_fut_exceeds_1r ? " &gt; 1R" : ""})` : "";
        const notTxt = mr.live_fut_notional_usd ? ` &middot; Notional ${fmtUsd(mr.live_fut_notional_usd)}` : "";
        if (s.tier === "TIER2") {
          return `<div class="muted" style="margin-top:2px;">At live: 1x ${micro} stop ${fmtUsd(mr.live_fut_risk_1x_usd)}${rTxt}${notTxt} &middot; wait for limit</div>`;
        }
        const col = mr.live_fut_exceeds_1r ? "var(--red)" : "var(--muted)";
        const pfx = mr.live_fut_exceeds_1r ? "&#9888; " : "";
        return `<div style="margin-top:2px;font-size:11.5px;color:${col};font-weight:${mr.live_fut_exceeds_1r ? "600" : "400"};">${pfx}Live 1x ${micro} stop ${fmtUsd(mr.live_fut_risk_1x_usd)}${rTxt}${notTxt}</div>`;
      })()
    : "";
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
        <div><span>2-DTE Breakevens ${tip("dte", "left")}</span><b style="color:var(--green);">${esc(s.stop_price || "—")} – ${esc(s.target_price || "—")}</b></div>
      ` : (s.sleeve === "mean_reversion" ? `
        <div><span>Live / Micro</span><b>${esc(s.last_price)} <span class="muted">(${esc(pl.micro || "Micro")})</span></b></div>
        <div><span>RSI(2) ${tip("rsi2")} / IBS ${tip("ibs")}</span><b style="color:${Number(pl.rsi2) < 10 && Number(pl.ibs) < 0.25 ? "var(--green)" : "var(--amber)"};">${esc(pl.rsi2 ?? "—")} / ${esc(pl.ibs ?? "—")}</b></div>
        <div><span>Trend Filter</span><b style="color:${pl.above_trend ? "var(--green)" : "var(--red)"};">${pl.above_trend ? "Bullish (> SMA200)" : "Bearish (< SMA200)"}</b></div>
        <div><span>Hard Stop / Exit</span><b style="color:var(--red);">${esc(s.stop_price || "—")}</b> <span style="display:inline;color:var(--green);">/ ${esc(s.target_price || "—")}</span></div>
      ` : `
        <div><span>Live Price</span><b>${esc(s.last_price)}</b></div>
        <div><span>Entry Trigger ${s.tier === "TIER2" ? tip("golden_pocket") : ""}</span><b>${esc(s.trigger_price)}</b> <span style="display:inline;color:${distCol};font-size:11px;">(${s.distance_pct > 0 ? "+" : ""}${esc(s.distance_pct)}%)</span></div>
        <div><span>Hard Stop (-1R) ${tip("r1")}</span><b style="color:var(--red);">${esc(s.stop_price || "—")}</b></div>
        <div><span>K1 ${tip("k1", "left")} / Target</span><b style="color:var(--green);">${esc(s.k1_price || "—")} / ${esc(s.target_price || "—")}</b></div>
      `)}
    </div>

    ${(hasMr || hasBest || showTfGuardCard) ? `
    <div class="highlight-row${hlSingle ? " single" : ""}">
      ${hasMr ? `
      <div class="hl-pill return">
        <span class="hl-k">Max Possible Return ${tip("bp", "right")}</span>
        <div class="num"><b style="color:var(--green);font-size:13.5px;">+${esc(mr.return_on_bp_pct)}% on BP</b> <span class="muted">(+${fmtUsd(mr.max_return_usd)} &middot; +${esc(mr.max_r)}R${esc(acctTag)})</span></div>
        <div class="muted">Risk ${fmtUsd(mr.risk_usd)} ${riskRTag}${tradeRrTag}</div>
        ${liveFutLine}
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

export function renderRadarTableView({
  signals,
  activeFilter,
  radarQuery,
  riskBudgetRemaining = null,
  directionalExposure = null,
}) {
  const sigs = signals || [];
  const q = String(radarQuery || "").trim().toLowerCase();
  const filtered = sigs.filter(s => {
    if (activeFilter === "DONE") {
      if (!["FILLED", "INVALIDATED", "DISMISSED"].includes(s.state)) return false;
    } else if (activeFilter === "MR_DAILY") {
      if (s.sleeve !== "mean_reversion") return false;
    } else if (activeFilter === "FUTURES") {
      if (["FILLED", "INVALIDATED", "DISMISSED"].includes(s.state)) return false;
      if (!isFuturesSignal(s)) return false;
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

  const radarGuardHost = document.getElementById("radarGuardBannerHost");
  const radarBlockedCnt = filtered.filter(s => Boolean(s.correlation_risk && s.correlation_risk.would_breach)).length;
  const radarBannerActive = Boolean(
    radarGuardHost && ((riskBudgetRemaining != null && Number(riskBudgetRemaining) <= 0) || (directionalExposure && directionalExposure.cap_breached))
  );
  if (radarGuardHost) {
    radarGuardHost.innerHTML = buildPortfolioGuardBannerHtml({
      riskBudgetRemaining,
      directionalExposure,
      blockedCount: radarBlockedCnt,
    });
  }

  document.getElementById("radarBody").innerHTML = filtered.map(s => {
    const isTf = s.sleeve === "timeflies";
    const isMr = s.sleeve === "mean_reversion";
    const pl = s.payload || {};
    const trigCell = isTf
      ? `<div><b>${esc(s.last_price)}</b></div><div class="muted">IV ${esc(pl.atm_iv_pct ?? "—")}% / &le;${esc(pl.max_iv_cap_pct ?? "—")}%</div><div class="muted" style="color:${s.distance_pct < 0 ? "var(--red)" : "var(--green)"}">VRP ${s.distance_pct >= 0 ? "+" : ""}${esc(s.distance_pct)} pts</div>`
      : (isMr
        ? `<div><b>${esc(s.last_price)}</b></div><div class="muted">RSI(2) ${esc(pl.rsi2 ?? "—")} · IBS ${esc(pl.ibs ?? "—")}</div><div class="muted" style="color:${pl.above_trend ? "var(--green)" : "var(--red)"}">${pl.above_trend ? "&ge;" : "&lt;"}SMA200 (${esc(pl.trend_ma ?? "—")})</div>`
        : `<div><span class="muted">${esc(s.last_price)} &rarr;</span> <b>${esc(s.trigger_price)}</b></div><div class="muted">${s.distance_pct > 0 ? "+" : ""}${esc(s.distance_pct)}% to trigger</div>`);
    const levelsCell = isTf
      ? `<div><span class="muted">BE</span> ${esc(s.stop_price)}–${esc(s.target_price)}</div><div class="muted">Exit ${esc(pl.hard_exit_date || "2 DTE")}</div>`
      : (isMr
        ? `<div><span class="muted">SL</span> ${esc(s.stop_price)}</div><div><span class="muted">Tgt</span> <b>${esc(s.target_price)}</b></div><div class="muted">${esc(pl.micro || "Micro")}</div>`
        : `<div><span class="muted">SL</span> ${esc(s.stop_price)}</div><div><span class="muted">K1</span> ${esc(s.k1_price || "—")}</div><div><span class="muted">Tgt</span> <b>${esc(s.target_price)}</b></div>`);
    const radarStateTxt = humanState(s.state, s);
    const mr = s.max_return || {};
    const acctLine = mr.return_on_acct_pct != null ? `<div class="muted">+${esc(mr.return_on_acct_pct)}% Acct</div>` : "";
    const rrDiff = mr.trade_rr != null && Math.abs(Number(mr.trade_rr) - Number(mr.max_r || 0)) >= 0.2
      ? ` (${esc(mr.trade_rr)}x R/R)`
      : "";
    const riskWarnLine = (mr.live_fut_exceeds_1r && s.tier !== "TIER2")
      ? `<div style="color:var(--red);font-size:11px;font-weight:600;">Live 1x ${esc(mr.live_fut_micro || "Fut")} -${esc(mr.live_fut_risk_in_1r)}R</div>`
      : (mr.exceeds_1r && mr.risk_in_1r != null
        ? `<div style="color:var(--amber);font-size:11px;">Risk -${esc(mr.risk_in_1r)}R (&gt;1R)</div>`
        : "");
    const mrCell = (mr.max_return_usd > 0)
      ? `<b style="color:var(--green);">+${esc(mr.return_on_bp_pct)}% BP</b><div class="muted">+${fmtUsd(mr.max_return_usd)} · +${esc(mr.max_r)}R${rrDiff}</div>${acctLine}${riskWarnLine}`
      : `<span class="muted">—</span>`;
    const blockedRow = isBlockedSignal(s);
    const fillAction = s.state !== "FILLED"
      ? (blockedRow
        ? `<button type="button" class="warn-override sm" title="Blocked by risk/VRP guard — click only to override intentionally" data-action="open-fill" data-key="${encodeURIComponent(s.signal_key)}">Override</button>`
        : `<button type="button" class="success sm" data-action="open-fill" data-key="${encodeURIComponent(s.signal_key)}">Fill</button>`)
      : "";
    const summaryParts = cleanCopy(s.execution_summary).split(/\s*\|\|\s*/).filter(Boolean);
    const chipsHtml = summaryParts.length
      ? `<div class="radar-order-chips">${summaryParts.map(part => `<span class="radar-order-chip" title="${esc(part)}">${esc(compactOrderChip(part))}</span>`).join("")}</div>`
      : `<div class="radar-order-leg muted">—</div>`;
    const orderLegsHtml = summaryParts.length
      ? summaryParts.map(part => `<div class="radar-order-leg">${esc(part)}</div>`).join("")
      : `<div class="radar-order-leg muted">—</div>`;
    const waitTxt = cleanCopy(s.wait_note);
    const hasDetails = summaryParts.some(p => p.length > 32) || Boolean(waitTxt);
    const orderCellHtml = hasDetails
      ? `${chipsHtml}<details class="radar-order-details"><summary>Full ticket &amp; notes</summary><div class="radar-order-drawer">${orderLegsHtml}${waitTxt ? `<div class="radar-wait-note">${esc(waitTxt)}</div>` : ""}</div></details>`
      : `${chipsHtml}${waitTxt ? `<div class="radar-wait-note">${esc(waitTxt)}</div>` : ""}`;
    const corrBadge = (s.correlation_risk && s.correlation_risk.would_breach)
      ? (radarBannerActive
        ? `<span class="badge b-neutral" title="${esc(s.correlation_risk.warning)}">Cap</span>`
        : `<span class="badge b-invalid" title="${esc(s.correlation_risk.warning)}">&#9888; ${esc(s.correlation_risk.badge)}</span>`)
      : "";
    const flagBadges = [
      (s.event_risk && s.event_risk.has_warning)
        ? `<span class="badge b-approach" title="${esc(s.event_risk.note)}">&#9888; ${esc(s.event_risk.badge)}</span>`
        : "",
      corrBadge,
    ].filter(Boolean).join(" ");
    return `
    <tr>
      <td>
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
          <strong style="font-size:13.5px;color:var(--text);">${esc(s.symbol)}</strong>
          <span class="badge ${badgeClass(s.state)}">${esc(radarStateTxt)}</span>
        </div>
        <div class="muted" style="margin-top:2px;">${esc(humanCategory(s.category))}</div>
        ${flagBadges ? `<div style="display:flex;gap:4px;flex-wrap:wrap;margin-top:4px;">${flagBadges}</div>` : ""}
      </td>
      <td>
        <div style="font-weight:600;line-height:1.3;">${esc(humanSetup(s.setup_type))}</div>
        <div class="muted" style="margin-top:2px;">${esc(humanTf(s.timeframe))} · ${esc(humanTier(s.tier))}</div>
        <div class="muted">${esc((s.direction || "").toUpperCase())}</div>
      </td>
      <td class="mono right">${trigCell}</td>
      <td class="mono right">${levelsCell}</td>
      <td class="mono right">${mrCell}</td>
      <td class="mono">${orderCellHtml}</td>
      <td class="right">
        <div class="radar-actions">
          <button type="button" class="primary sm" data-action="open-viz" data-key="${encodeURIComponent(s.signal_key)}">Chart</button>
          ${fillAction}
        </div>
      </td>
    </tr>`;
  }).join("") || `<tr><td colspan="7" class="muted" style="text-align:center;padding:28px;">No signals match this filter${q ? ` and search "${esc(radarQuery)}"` : ""}.</td></tr>`;
}
