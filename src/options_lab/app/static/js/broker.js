// Read-only IBKR Flex sync, multi-currency cash popover, and IB Gateway / TWS live chain controller.

import { esc, fmtUsd } from "./formatters.js";
import { renderLiveChainCard, renderTwsStatusCard } from "./tws_quotes.js";

function fmtCcy(ccy, val) {
  const n = Number(val);
  if (!Number.isFinite(n)) return "—";
  const c = String(ccy || "USD").toUpperCase();
  const s = Math.round(n).toLocaleString("en-US");
  if (c === "USD") return `$${s}`;
  if (c === "EUR") return `€${s}`;
  return `${s} ${c}`;
}

function fmtShortUsd(val) {
  const n = Number(val);
  if (!Number.isFinite(n) || n <= 0) return "";
  if (n >= 1000) return `$${(n / 1000).toFixed(1)}k`;
  return fmtUsd(n);
}

export function renderBrokerTopbarPill(status, popoverOpen = false, busy = false, twsStatus = null) {
  const host = document.getElementById("brokerTopbarHost");
  if (!host) return;
  const st = status || {};
  const tws = twsStatus || {};
  const twsConn = Boolean(tws.connected);
  const hasSync = Boolean(st.masked_account_id || Number(st.net_liquidation_base || 0) > 0);
  if (!st.configured && !hasSync && !twsConn) {
    host.innerHTML = "";
    return;
  }

  const baseCcy = String(st.base_currency || "USD").toUpperCase();
  const nlvBase = Number(st.net_liquidation_base || 0);
  const nlvUsd = Number(st.net_liquidation_usd || 0);
  const fx = Number(st.usd_to_base_fx || 1);
  const isStale = Boolean(st.is_stale);
  const ageH = st.age_hours != null && Number.isFinite(Number(st.age_hours)) ? Number(st.age_hours) : null;
  const pendingCnt = Number(st.pending_changes_count || 0);
  const dotCls = st.configured ? ((nlvBase > 0 && !isStale && pendingCnt === 0) ? "dot-ok" : "dot-warn") : "dot-off";
  const acctLbl = st.masked_account_id ? `IBKR ${st.masked_account_id}` : "IBKR Flex";
  let valPart = "";
  if (nlvBase > 0) {
    const usdSub = baseCcy !== "USD" && nlvUsd > 0 ? ` (~${fmtShortUsd(nlvUsd)})` : "";
    valPart = ` · ${fmtCcy(baseCcy, nlvBase)}${usdSub}`;
  } else if (st.configured) {
    valPart = " · Ready";
  } else {
    valPart = " · Local";
  }
  const staleLbl = isStale && ageH != null ? `Stale (${Math.round(ageH / 24)}d ago)` : (isStale ? "Stale (>24h)" : "");
  const pendingChip = pendingCnt > 0
    ? `<span class="badge b-approach" style="margin-left:4px;padding:1px 6px;font-size:10px;">${esc(pendingCnt)} upd</span>`
    : (isStale ? `<span class="badge b-approach" style="margin-left:4px;padding:1px 6px;font-size:10px;">Stale</span>` : "");
  const twsChip = twsConn
    ? `<span class="badge b-entry" style="margin-left:4px;padding:1px 6px;font-size:10px;">TWS ${esc(tws.account_mode || "PAPER")}</span>`
    : "";

  let popHtml = "";
  if (popoverOpen) {
    const cashRows = (st.cash_balances || []).length
      ? (st.cash_balances || []).map(c => `
          <div class="broker-cash-row">
            <span class="mono"><b>${esc(c.currency)}</b></span>
            <span class="mono"><b>${esc(fmtCcy(c.currency, c.ending_cash))}</b> <span class="muted">(Settled ${esc(fmtCcy(c.currency, c.ending_settled_cash))})</span></span>
          </div>`).join("")
      : `<div class="muted" style="padding:4px 0;">No cash snapshot synced yet.</div>`;
    const fxRow = baseCcy !== "USD" && fx > 1.01
      ? `<div class="muted" style="font-size:11px;margin-top:2px;">FX: <span class="mono">${esc(fx.toFixed(4))} ${esc(baseCcy)}/USD</span> &middot; Est. <b class="mono">${esc(fmtUsd(nlvUsd))}</b></div>`
      : "";
    const statusNote = pendingCnt > 0
      ? `<div style="font-size:11.5px;color:var(--amber);margin-top:4px;">${esc(pendingCnt)} Flex update(s) ready to review in Portfolio.</div>`
      : (staleLbl ? `<div style="font-size:11.5px;color:var(--amber);margin-top:4px;">${esc(staleLbl)} — click Preview Sync to refresh.</div>` : "");
    const syncBtn = st.configured
      ? `<button type="button" class="primary sm" data-action="broker-topbar-preview" ${busy ? "disabled" : ""}>${busy ? "Fetching..." : "Preview Sync"}</button>`
      : `<span class="badge b-neutral">Token Not Set</span>`;
    popHtml = `
      <div class="broker-popover" role="dialog" aria-label="IBKR Account Cash Breakdown">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;">
          <strong>${esc(acctLbl)}</strong>
          <span class="badge ${st.configured ? "b-entry" : "b-neutral"}">${st.configured ? "READ-ONLY" : "LOCAL"}</span>
        </div>
        <div class="muted" style="font-size:11.5px;margin-bottom:6px;">
          Last sync: <span class="mono">${esc(st.last_sync_at || "never")}</span>
          ${nlvBase > 0 ? ` &middot; NLV <b class="mono">${esc(fmtCcy(baseCcy, nlvBase))}</b>` : ""}
          ${fxRow}
          ${statusNote}
        </div>
        <div style="border-top:1px solid var(--border);margin:6px 0;padding-top:4px;">
          ${cashRows}
        </div>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-top:8px;">
          ${syncBtn}
          <button type="button" class="ghost sm" data-action="broker-topbar-portfolio">Open Portfolio &rarr;</button>
        </div>
      </div>`;
  }

  const tipTitle = staleLbl
    ? `IBKR Read-Only Broker (${staleLbl}) — click to view cash or refresh`
    : "IBKR Read-Only Broker Cash & Sync";
  host.innerHTML = `
    <button type="button" class="broker-pill" data-action="broker-topbar-toggle" aria-expanded="${popoverOpen ? "true" : "false"}" title="${esc(tipTitle)}">
      <span class="${dotCls}"></span>
      <span class="mono">${esc(acctLbl + valPart)}</span>
      ${pendingChip}${twsChip}
    </button>
    ${popHtml}`;
}

function buildCashDeploymentSection(st, openPositions = []) {
  const nlvBase = Number(st.net_liquidation_base || 0);
  const nlvUsd = Number(st.net_liquidation_usd || 0);
  const baseCcy = String(st.base_currency || "USD").toUpperCase();
  const fx = Number(st.usd_to_base_fx || 1);
  const fxSafe = fx > 1.01 ? fx : 4.0;
  const cashList = st.cash_balances || [];
  if (nlvUsd <= 0 && !cashList.length) return "";

  const toUsd = (ccy, val) => {
    const c = String(ccy || "USD").toUpperCase();
    const n = Number(val) || 0;
    if (c === "USD") return n;
    if (c === "PLN") return n / fxSafe;
    if (c === "EUR") return n * 1.08;
    return n;
  };

  const palette = {
    OPEN: { dot: "#7c9882", fill: "rgba(124, 152, 130, 0.22)", border: "rgba(124, 152, 130, 0.45)" },
    USD: { dot: "#7a93a6", fill: "rgba(122, 147, 166, 0.22)", border: "rgba(122, 147, 166, 0.45)" },
    PLN: { dot: "#9a8ca6", fill: "rgba(154, 140, 166, 0.22)", border: "rgba(154, 140, 166, 0.45)" },
    EUR: { dot: "#b89964", fill: "rgba(184, 153, 100, 0.22)", border: "rgba(184, 153, 100, 0.45)" },
    OTHER: { dot: "#918a80", fill: "rgba(145, 138, 128, 0.20)", border: "rgba(145, 138, 128, 0.40)" },
  };
  const deployedUsd = (openPositions || [])
    .filter(p => p && p.source !== "ike_external")
    .reduce((acc, p) => acc + Math.max(0, Number(p.buying_power_usd || 0)), 0);

  let cashUsdTot = 0;
  const cashRows = [];
  for (const c of cashList) {
    const u = Math.max(0, toUsd(c.currency, c.ending_cash));
    cashUsdTot += u;
    cashRows.push({ c, u, style: palette[String(c.currency || "").toUpperCase()] || palette.OTHER });
  }

  const pctDenom = Math.max(nlvUsd, 1);
  const openValUsd = nlvUsd > 0 ? Math.max(0, nlvUsd - cashUsdTot) : 0;
  const cashPct = nlvUsd > 0 ? Math.min(100, Math.round((cashUsdTot / pctDenom) * 100)) : 0;
  const openPct = nlvUsd > 0 ? Math.max(0, 100 - cashPct) : 0;
  const depPct = nlvUsd > 0 ? Math.min(100, Math.round((deployedUsd / pctDenom) * 100)) : 0;

  const tiles = [];
  if (nlvBase > 0) {
    const usdSub = baseCcy !== "USD" && nlvUsd > 0 ? `(~${fmtUsd(nlvUsd)})` : "";
    const fxSub = baseCcy !== "USD" && fx > 1.01 ? ` · FX ${fx.toFixed(4)}` : "";
    tiles.push(`
      <div class="broker-tile">
        <span class="broker-tile-k">Net Liquidation</span>
        <span class="broker-tile-v mono">${esc(fmtCcy(baseCcy, nlvBase))} ${esc(usdSub)}</span>
        <span class="broker-tile-sub mono">${esc(baseCcy)} Base${esc(fxSub)}</span>
      </div>`);
  }

  if (nlvUsd > 0) {
    const bpSub = openValUsd > 0 && Math.abs(openValUsd - deployedUsd) >= 25
      ? `Cost BP · MTM ${fmtUsd(Math.round(openValUsd))} (${openPct}%)`
      : `${depPct}% of NLV`;
    tiles.push(`
      <div class="broker-tile" title="Initial buying power committed across open IBKR positions">
        <span class="broker-tile-k"><i class="broker-tile-dot" style="background:${palette.OPEN.dot};"></i>Deployed BP</span>
        <span class="broker-tile-v mono">${esc(fmtUsd(Math.round(deployedUsd)))}</span>
        <span class="broker-tile-sub mono">${esc(bpSub)}</span>
      </div>`);
  }

  const segs = [];
  if (openValUsd > 0) {
    segs.push({
      short: "Open",
      label: "Open Positions",
      usd: openValUsd,
      pct: openPct,
      approx: false,
      style: palette.OPEN,
    });
  }

  for (const row of cashRows) {
    const { c, u, style } = row;
    const pct = nlvUsd > 0 ? Math.round((u / pctDenom) * 100) : 0;
    const settledTip = `Settled: ${fmtCcy(c.currency, c.ending_settled_cash)}`;
    tiles.push(`
      <div class="broker-tile" title="${esc(settledTip)}">
        <span class="broker-tile-k"><i class="broker-tile-dot" style="background:${style.dot};"></i>${esc(c.currency)} Cash</span>
        <span class="broker-tile-v mono">${esc(fmtCcy(c.currency, c.ending_cash))}</span>
        <span class="broker-tile-sub mono">${pct}% · ~${esc(fmtUsd(Math.round(u)))}</span>
      </div>`);
    if (u > 0) {
      segs.push({
        short: String(c.currency || "").toUpperCase(),
        label: `${c.currency} Cash`,
        usd: u,
        pct,
        approx: String(c.currency || "").toUpperCase() !== "USD",
        style,
      });
    }
  }

  let barSection = "";
  if (nlvUsd > 0 && segs.length) {
    segs.sort((a, b) => b.usd - a.usd);
    const segTotal = Math.max(segs.reduce((acc, s) => acc + s.usd, 0), 1);
    const idleExcess = Math.max(0, cashUsdTot - nlvUsd * 0.30);
    const estYieldYr = Math.round(idleExcess * 0.042);
    const yieldTag = estYieldYr >= 50 ? ` · ~${fmtUsd(estYieldYr)}/yr idle vs. IB01 (4.2%)` : "";
    const idlePill = cashPct >= 65
      ? `<span class="badge b-approach" title="HAA holds ~70% of IBKR capital in interest-bearing UCITS collateral (IB01/T-Bills ~4.2%) while keeping ~30% cash buffer for options.">${cashPct}% cash · HAA target ~70% UCITS${esc(yieldTag)}</span>`
      : "";
    const bpMeta = deployedUsd > 0 && Math.abs(deployedUsd - openValUsd) >= 25
      ? ` <span class="muted">(Cost BP ${esc(fmtUsd(Math.round(deployedUsd)))})</span>`
      : "";
    const barHtml = segs.map(s => {
      const w = Math.max(1.8, (s.usd / segTotal) * 100);
      const inlineLbl = w >= 8 ? `${esc(s.short)} ${s.pct}%` : "";
      const tipTxt = `${s.label}: ${s.approx ? "~" : ""}${fmtUsd(Math.round(s.usd))} (${s.pct}% of NLV)`;
      return `<div class="broker-alloc-seg mono" style="width:${w.toFixed(1)}%;background:${s.style.fill};border-color:${s.style.border};" title="${esc(tipTxt)}">${inlineLbl}</div>`;
    }).join("");
    const legendHtml = segs.map(s => `
      <span class="broker-legend-item">
        <i class="broker-tile-dot" style="background:${s.style.dot};"></i>
        <span>${esc(s.label)}</span>
        <b class="mono" style="color:var(--text);">${s.pct}%</b>
        <span class="muted mono">(${s.approx ? "~" : ""}${esc(fmtUsd(Math.round(s.usd)))})</span>
      </span>`).join("");
    barSection = `
      <div class="broker-alloc-wrap">
        <div class="broker-alloc-head">
          <span><b style="color:var(--text);">Capital Allocation:</b> <span class="mono" style="color:var(--text);">${cashPct}%</span> Cash (${esc(fmtUsd(Math.round(cashUsdTot)))}) &middot; <span class="mono" style="color:var(--text);">${openPct}%</span> Open Value (${esc(fmtUsd(Math.round(openValUsd)))})${bpMeta}</span>
          ${idlePill}
        </div>
        <div class="broker-alloc-bar">${barHtml}</div>
        <div class="broker-alloc-legend">${legendHtml}</div>
      </div>`;
  }

  return `
    ${tiles.length ? `<div class="broker-tile-grid">${tiles.join("")}</div>` : ""}
    ${barSection}`;
}

function buildSyncPreviewHtml(pendingDiff, { alignHaaChecked, syncFxChecked, busy }) {
  if (!pendingDiff) return "";
  const nOpen = (pendingDiff.new_open_positions || []).length;
  const uOpen = (pendingDiff.updated_open_positions || []).length;
  const cOpen = (pendingDiff.closed_open_positions || []).length;
  const nClosed = (pendingDiff.new_closed_trades || []).length;
  const totalChanges = nOpen + uOpen + cOpen + nClosed;

  const changeChips = [];
  if (nOpen > 0) changeChips.push(`<span class="badge b-entry mono">+${nOpen} open</span>`);
  if (uOpen > 0) changeChips.push(`<span class="badge b-approach mono">~${uOpen} upd</span>`);
  if (cOpen > 0) changeChips.push(`<span class="badge b-invalid mono">-${cOpen} closed</span>`);
  if (nClosed > 0) changeChips.push(`<span class="badge b-armed mono">+${nClosed} realized</span>`);
  if (!changeChips.length) {
    changeChips.push(`<span class="badge b-entry">✓ Positions Up to Date</span>`);
  }
  const untouched = Number(pendingDiff.preserved_manual_or_ike_count || 0);
  const untouchedChip = `<span class="muted mono" style="font-size:11px;">${esc(untouched)} manual/IKE untouched</span>`;

  const pBase = String(pendingDiff.base_currency || "USD").toUpperCase();
  const pNlv = Number(pendingDiff.net_liquidation_base || 0);
  const pNlvUsd = Number(pendingDiff.ibkr_usd_total_est || 0);
  const pFx = Number(pendingDiff.usd_to_base_fx || 0);
  const incomingParts = [];
  if (pNlv > 0) {
    const usdEq = pBase !== "USD" && pNlvUsd > 0 ? ` (~${fmtUsd(pNlvUsd)})` : "";
    incomingParts.push(`<span>NLV <b class="mono">${esc(fmtCcy(pBase, pNlv))}${esc(usdEq)}</b></span>`);
  }
  if (pBase !== "USD" && pFx > 1.01) {
    incomingParts.push(`<span>FX <b class="mono">${esc(pFx.toFixed(4))} ${esc(pBase)}/USD</b></span>`);
  }
  const previewCash = (pendingDiff.cash_balances || []).map(c =>
    `<span class="mono">${esc(c.currency)} <b>${esc(fmtCcy(c.currency, c.ending_cash))}</b></span>`
  );
  const metaStripHtml = (incomingParts.length || previewCash.length)
    ? `<div class="broker-preview-meta">${[...incomingParts, ...previewCash].join('<span class="muted">·</span>')}</div>`
    : "";

  const items = [
    ...(pendingDiff.new_open_positions || []),
    ...(pendingDiff.updated_open_positions || []),
    ...(pendingDiff.closed_open_positions || []),
    ...(pendingDiff.new_closed_trades || []),
  ].slice(0, 8);
  const badgeForAction = (act) => {
    if (act === "add_open") return "b-entry";
    if (act === "close_open") return "b-invalid";
    if (act === "add_closed") return "b-armed";
    return "b-approach";
  };
  const diffListHtml = items.length
    ? `<div class="broker-diff-list">${items.map(it =>
        `<div class="broker-diff-row">
           <span class="badge ${badgeForAction(it.action)} mono" style="font-size:10px;">${esc(it.action.replace("_", " ").toUpperCase())}</span>
           <b class="mono">${esc(it.symbol)}</b>
           <span class="badge b-neutral" style="font-size:10px;">${esc(it.sleeve)}</span>
           <span>${esc(it.detail)}</span>
         </div>`
      ).join("")}</div>`
    : "";

  const warns = (pendingDiff.warnings || []).filter(Boolean);
  const autoOpenNotes = warns.some(w => /Trade row|Open\/Close Indicator|Fifo Pnl Realized|Recovered \d+ closed/i.test(String(w)));
  const warnsHtml = warns.length
    ? `<details class="broker-notes-disclosure"${autoOpenNotes ? " open" : ""}>
         <summary>&#8505; ${warns.length} Flex statement ${warns.length === 1 ? "note" : "notes"} &#9662;</summary>
         <div class="broker-notes-body">${warns.map(w => `<div>${esc(w)}</div>`).join("")}</div>
       </details>`
    : "";

  const fxToggleHtml = pBase === "PLN" && pFx > 1.01
    ? `<label class="broker-toggle-pill">
         <input type="checkbox" id="chkBrokerSyncFx" ${syncFxChecked ? "checked" : ""} />
         <span>Sync live FX <b class="mono">${esc(pFx.toFixed(4))} PLN/USD</b></span>
       </label>`
    : "";
  const haaToggleHtml = `
    <label class="broker-toggle-pill" title="Updates IBKR HAA Base in Strategy Board while keeping your External IKE PLN untouched">
      <input type="checkbox" id="chkBrokerSyncHaa" ${alignHaaChecked ? "checked" : ""} />
      <span>Align HAA Base to <b class="mono">${esc(fmtUsd(pNlvUsd))}</b> <span class="muted">(IKE untouched)</span></span>
    </label>`;
  const applyLbl = busy
    ? "Applying..."
    : (totalChanges > 0 ? "Accept &amp; Apply Sync" : "Update Cash &amp; FX");

  return `
    <div class="broker-preview-card">
      <div class="broker-preview-head">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <strong style="font-size:13px;">Sync Preview</strong>
          <span class="badge b-armed mono">${esc(pendingDiff.masked_account_id || "IBKR")}</span>
          <span class="badge b-neutral mono" title="IBKR Activity Flex statements finalize after US market close (EOD)">Statement ${esc(pendingDiff.as_of)} · IBKR EOD</span>
        </div>
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
          ${changeChips.join(" ")}
          ${untouchedChip}
        </div>
      </div>
      ${metaStripHtml}
      ${diffListHtml}
      ${warnsHtml}
      <div class="broker-preview-foot">
        <div class="broker-toggle-row">
          ${fxToggleHtml}
          ${haaToggleHtml}
        </div>
        <div style="display:flex;gap:8px;align-items:center;">
          <button type="button" class="ghost sm" data-action="broker-cancel" ${busy ? "disabled" : ""}>Cancel</button>
          <button type="button" class="success sm" data-action="broker-apply" ${busy ? "disabled" : ""}>${applyLbl}</button>
        </div>
      </div>
    </div>`;
}

export function renderBrokerSyncPanel(
  status,
  pendingDiff = null,
  busy = false,
  openPositions = [],
  opts = {}
) {
  const host = document.getElementById("brokerSyncBox");
  if (!host) return;
  const alignHaaChecked = Boolean(opts.alignHaaChecked);
  const syncFxChecked = opts.syncFxChecked !== undefined ? Boolean(opts.syncFxChecked) : true;
  const st = status || { configured: false, read_only: true, cash_balances: [], missing_env_vars: ["IBKR_FLEX_TOKEN", "IBKR_FLEX_QUERY_ID"] };
  const acctTag = st.masked_account_id ? `<span class="badge b-armed mono">${esc(st.masked_account_id)}</span>` : "";

  let actionHtml = "";
  let setupHintHtml = "";
  if (!st.configured) {
    const missing = (st.missing_env_vars || []).join(", ") || "IBKR_FLEX_TOKEN, IBKR_FLEX_QUERY_ID";
    setupHintHtml = `
      <div class="muted" style="font-size:12px;line-height:1.5;margin-top:6px;">
        Read-only IBKR Flex sync is ready (zero extra dependencies, secrets never stored on disk).
        To enable, set environment variables <code class="mono">${esc(missing)}</code> before launching <code>python run.py app</code>.
      </div>`;
  } else {
    actionHtml = `
      <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
        <span class="muted" style="font-size:11.5px;">Last sync: <b class="mono">${esc(st.last_sync_at || "never")}</b></span>
        <button type="button" class="primary sm" data-action="broker-preview" ${busy ? "disabled" : ""}>${busy ? "Fetching Flex..." : "Preview IBKR Sync"}</button>
      </div>`;
  }

  const capitalHtml = buildCashDeploymentSection(st, openPositions);
  const previewHtml = buildSyncPreviewHtml(pendingDiff, { alignHaaChecked, syncFxChecked, busy });
  const twsStripHtml = renderTwsStatusCard(opts.twsStatus, Boolean(opts.twsBusy));
  host.innerHTML = `
    <div class="quick-risk-card" style="margin-bottom:0;margin-top:0;">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <strong style="font-size:13.5px;">IBKR Read-Only Broker Desk</strong>
          <span class="badge ${st.configured ? "b-entry" : "b-neutral"}">${st.configured ? "FLEX READY · READ-ONLY" : "LOCAL ONLY"}</span>
          ${acctTag}
        </div>
        ${actionHtml || `<span class="muted" style="font-size:11.5px;">Env-var auth only &middot; Zero order transmit</span>`}
      </div>
      ${setupHintHtml}
      ${capitalHtml}
      ${previewHtml}
      ${twsStripHtml}
    </div>`;
}

export function createBrokerModule({ api, showToast, getState, renderAll, onMutation, switchTab }) {
  let pendingDiff = null;
  let busy = false;
  let twsBusy = false;
  let mtmBusy = false;
  let popoverOpen = false;
  let alignHaaChecked = false;
  let syncFxChecked = true;
  const cachedStrategyChains = new Map();
  let strategyChainLoading = null;

  function restoreStrategyLiveChain() {
    const host = document.getElementById("sbLiveChainHost");
    if (!host) return;
    const kind = (host.dataset && host.dataset.kind) || "";
    const sig = (host.dataset && host.dataset.chainSig) || "";
    if (!kind) return;
    if (strategyChainLoading && strategyChainLoading.kind === kind && strategyChainLoading.sig === sig) {
      host.innerHTML = `<div class="muted" style="margin-top:8px;font-size:12px;">Fetching IBKR live option chain &amp; Greeks...</div>`;
      return;
    }
    const cached = cachedStrategyChains.get(kind);
    if (cached && cached.sig === sig && cached.chain) {
      host.innerHTML = renderLiveChainCard(cached.chain);
    }
  }

  function captureCheckboxState() {
    const chk = document.getElementById("chkBrokerSyncHaa");
    const chkFx = document.getElementById("chkBrokerSyncFx");
    if (chk) alignHaaChecked = Boolean(chk.checked);
    if (chkFx) syncFxChecked = Boolean(chkFx.checked);
  }

  function renderCurrent() {
    if (pendingDiff) captureCheckboxState();
    const st = getState();
    const bs = st && st.broker_status;
    const twsSt = st && st.tws_status;
    const openPos = (st && st.positions_summary && st.positions_summary.open_positions)
      || (st && st.positions && st.positions.open_positions)
      || [];
    renderBrokerTopbarPill(bs, popoverOpen, busy, twsSt);
    renderBrokerSyncPanel(bs, pendingDiff, busy, openPos, {
      alignHaaChecked,
      syncFxChecked,
      twsStatus: twsSt,
      twsBusy,
    });
    restoreStrategyLiveChain();
  }

  function bindEvents() {
    document.addEventListener("change", (e) => {
      if (e.target && e.target.id === "chkBrokerSyncHaa") alignHaaChecked = Boolean(e.target.checked);
      if (e.target && e.target.id === "chkBrokerSyncFx") syncFxChecked = Boolean(e.target.checked);
    });
    document.addEventListener("click", (e) => {
      if (!popoverOpen) return;
      const host = document.getElementById("brokerTopbarHost");
      if (host && !host.contains(e.target)) {
        popoverOpen = false;
        renderCurrent();
      }
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && popoverOpen) {
        popoverOpen = false;
        renderCurrent();
      }
    });
  }

  function togglePopover() {
    popoverOpen = !popoverOpen;
    renderCurrent();
  }

  function openPortfolioFromPopover() {
    popoverOpen = false;
    renderCurrent();
    if (switchTab) switchTab("portfolio");
  }

  async function previewFromPopover() {
    popoverOpen = false;
    if (switchTab) switchTab("portfolio");
    await previewSync();
  }

  async function previewSync() {
    if (busy) return;
    busy = true;
    renderCurrent();
    try {
      const res = await api("/api/broker/preview", "POST", {}, { timeoutMs: 45000 });
      pendingDiff = res.diff || null;
      alignHaaChecked = false;
      syncFxChecked = true;
      showToast("IBKR Flex preview loaded (no changes saved yet).", "info");
    } catch (err) {
      showToast(err.message || "IBKR Flex preview failed.", "error");
    } finally {
      busy = false;
      renderCurrent();
    }
  }

  async function applySync() {
    if (busy) return;
    // Capture checkbox states BEFORE renderCurrent() rebuilds innerHTML!
    captureCheckboxState();
    const updateHaa = alignHaaChecked;
    const updateFx = syncFxChecked;
    busy = true;
    renderCurrent();
    try {
      if (onMutation) onMutation();
      const res = await api(
        "/api/broker/sync",
        "POST",
        { update_haa_ibkr: updateHaa, update_usd_pln: updateFx },
        { timeoutMs: 45000 }
      );
      if (onMutation) onMutation();
      pendingDiff = null;
      alignHaaChecked = false;
      renderAll(res.state, true);
      showToast("IBKR Flex portfolio & cash synced (manual/IKE positions preserved).", "success");
    } catch (err) {
      showToast(err.message || "IBKR Flex sync failed.", "error");
    } finally {
      busy = false;
      renderCurrent();
    }
  }

  function cancelPreview() {
    pendingDiff = null;
    renderCurrent();
  }

  async function connectTws() {
    if (twsBusy) return;
    const portEl = document.getElementById("twsPortSelect");
    const mdtEl = document.getElementById("twsMdtSelect");
    const port = portEl ? Number(portEl.value) : 4002;
    const mdt = mdtEl ? Number(mdtEl.value) : 4;
    twsBusy = true;
    renderCurrent();
    try {
      if (onMutation) onMutation();
      const res = await api(
        "/api/broker/tws/connect",
        "POST",
        { host: "127.0.0.1", port, market_data_type: mdt },
        { timeoutMs: 20000 }
      );
      if (onMutation) onMutation();
      if (res.state) renderAll(res.state, true);
      const ts = res.tws_status || {};
      if (ts.connected) {
        showToast(`IBKR TWS ${ts.account_mode || "PAPER"} connected (${ts.masked_account_id || "Read-Only"}).`, "success");
      } else {
        showToast(ts.error || ts.hint || "IBKR Paper TWS not reachable.", "warn");
      }
    } catch (err) {
      showToast(err.message || "IBKR TWS connection probe failed.", "error");
    } finally {
      twsBusy = false;
      renderCurrent();
    }
  }

  async function quoteStrategyChain(strategyKind) {
    const host = document.getElementById("sbLiveChainHost");
    if (!host || !strategyKind) return;
    const sig = (host.dataset && host.dataset.chainSig) || "";
    strategyChainLoading = { kind: strategyKind, sig };
    restoreStrategyLiveChain();
    try {
      const res = await api("/api/broker/quote-chain", "POST", { strategy: strategyKind }, { timeoutMs: 35000 });
      cachedStrategyChains.set(strategyKind, { sig, chain: res.chain });
      strategyChainLoading = null;
      restoreStrategyLiveChain();
    } catch (err) {
      strategyChainLoading = null;
      const curHost = document.getElementById("sbLiveChainHost");
      if (curHost) {
        curHost.innerHTML = `<div style="margin-top:8px;font-size:12px;color:var(--red);">${esc(err.message || "Could not load option chain.")}</div>`;
      }
    }
  }

  async function refreshLiveMtm() {
    if (mtmBusy) return;
    const btn = document.getElementById("btnRefreshLiveMtm");
    mtmBusy = true;
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Marking via IBKR...";
    }
    try {
      if (onMutation) onMutation();
      const res = await api("/api/broker/tws/refresh-mtm", "POST", {}, { timeoutMs: 35000 });
      if (onMutation) onMutation();
      if (res.state) renderAll(res.state, true);
      const m = res.mtm || {};
      const warns = Array.isArray(m.warnings) ? m.warnings : [];
      if (Number(m.marked_count || 0) > 0) {
        const suffix = warns.length ? ` (${warns[0]})` : "";
        showToast(`Live IBKR MTM updated for ${m.marked_count}/${m.eligible_count} open spread(s).${suffix}`, "success");
      } else {
        showToast(warns[0] || "Could not refresh IBKR MTM — check IB Gateway Paper.", "warn");
      }
    } catch (err) {
      showToast(err.message || "IBKR Live MTM failed.", "error");
    } finally {
      mtmBusy = false;
      const curBtn = document.getElementById("btnRefreshLiveMtm");
      if (curBtn) {
        curBtn.disabled = false;
        curBtn.textContent = "Live MTM (IB Gateway)";
      }
    }
  }

  return {
    bindEvents,
    renderCurrent,
    togglePopover,
    openPortfolioFromPopover,
    previewFromPopover,
    previewSync,
    applySync,
    cancelPreview,
    connectTws,
    refreshLiveMtm,
    quoteStrategyChain,
  };
}
