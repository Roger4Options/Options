// Level 2A Read-Only IBKR Flex Sync & Level 2B Paper TWS Live Chains controller (env-var/loopback auth only).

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

function buildCashDeploymentBar(st, openPositions = []) {
  const nlvUsd = Number(st.net_liquidation_usd || 0);
  const cashList = st.cash_balances || [];
  if (nlvUsd <= 0 || !cashList.length) return "";
  const fx = Number(st.usd_to_base_fx || 4.0) > 1.01 ? Number(st.usd_to_base_fx) : 4.0;
  const toUsd = (ccy, val) => {
    const c = String(ccy || "USD").toUpperCase();
    const n = Number(val) || 0;
    if (c === "USD") return n;
    if (c === "PLN") return n / fx;
    if (c === "EUR") return n * 1.08;
    return n;
  };
  const segs = [];
  let cashUsdTot = 0;
  const colors = { USD: "#38bdf8", PLN: "#a78bfa", EUR: "#fbbf24" };
  for (const c of cashList) {
    const u = Math.max(0, toUsd(c.currency, c.ending_cash));
    if (u <= 0) continue;
    cashUsdTot += u;
    segs.push({ label: `${c.currency} Cash`, usd: u, color: colors[c.currency] || "#94a3b8" });
  }
  const deployedUsd = (openPositions || [])
    .filter(p => p && p.source !== "ike_external")
    .reduce((acc, p) => acc + Math.max(0, Number(p.buying_power_usd || 0)), 0);
  if (deployedUsd > 0) segs.push({ label: "Deployed BP", usd: deployedUsd, color: "#22c55e" });
  const denom = Math.max(nlvUsd, cashUsdTot + deployedUsd, 1);
  const cashPct = Math.min(100, Math.round((cashUsdTot / nlvUsd) * 100));
  const depPct = Math.min(100, Math.round((deployedUsd / nlvUsd) * 100));
  const idleHint = cashPct >= 65
    ? ` &middot; <span style="color:var(--amber);">${cashPct}% sitting in cash (HAA target ~70% UCITS collateral)</span>`
    : "";
  const barHtml = segs.map(s => {
    const w = Math.max(1, (s.usd / denom) * 100);
    return `<div style="width:${w.toFixed(1)}%;background:${s.color};height:100%;" title="${esc(s.label)}: ${esc(fmtUsd(Math.round(s.usd)))} (${Math.round((s.usd / nlvUsd) * 100)}%)"></div>`;
  }).join("");
  const legHtml = segs.map(s =>
    `<span style="display:inline-flex;align-items:center;gap:4px;"><i style="display:inline-block;width:7px;height:7px;border-radius:2px;background:${s.color};"></i>${esc(s.label)} ${Math.round((s.usd / nlvUsd) * 100)}%</span>`
  ).join(" &middot; ");
  return `
    <div style="margin-top:8px;padding-top:8px;border-top:1px solid var(--border);font-size:11.5px;">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;margin-bottom:5px;">
        <span class="muted"><b>Cash vs. Deployed:</b> ${cashPct}% Cash (${esc(fmtUsd(Math.round(cashUsdTot)))}) &middot; ${depPct}% Deployed (${esc(fmtUsd(Math.round(deployedUsd)))})${idleHint}</span>
        <span class="muted mono" style="font-size:11px;">${legHtml}</span>
      </div>
      <div style="display:flex;height:6px;border-radius:999px;overflow:hidden;background:var(--panel-2);gap:1px;">${barHtml}</div>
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
  const cashChips = (st.cash_balances || []).map(c =>
    `<span class="badge b-neutral mono" title="Settled: ${esc(fmtCcy(c.currency, c.ending_settled_cash))}">${esc(c.currency)} ${esc(fmtCcy(c.currency, c.ending_cash))}</span>`
  ).join(" ");

  const acctTag = st.masked_account_id ? `<span class="badge b-armed mono">${esc(st.masked_account_id)}</span>` : "";
  const nlvBase = Number(st.net_liquidation_base || 0);
  const nlvUsd = Number(st.net_liquidation_usd || 0);
  const baseCcy = String(st.base_currency || "USD").toUpperCase();
  const fx = Number(st.usd_to_base_fx || 1);
  const usdHint = baseCcy !== "USD" && nlvUsd > 0 ? ` (~${fmtUsd(nlvUsd)})` : "";
  const fxChip = baseCcy !== "USD" && fx > 1.01
    ? `<span class="badge b-neutral mono" title="USD to ${esc(baseCcy)} Flex FX rate">FX ${esc(fx.toFixed(4))}</span>`
    : "";
  const nlvTxt = nlvBase > 0
    ? ` &middot; NLV <b>${esc(fmtCcy(baseCcy, nlvBase))}${esc(usdHint)}</b>`
    : "";

  let bodyHtml = "";
  if (!st.configured) {
    const missing = (st.missing_env_vars || []).join(", ") || "IBKR_FLEX_TOKEN, IBKR_FLEX_QUERY_ID";
    bodyHtml = `
      <div class="muted" style="font-size:12px;line-height:1.5;">
        Read-only IBKR Flex sync is ready (zero extra dependencies, secrets never stored on disk).
        To enable, set environment variables <code class="mono">${esc(missing)}</code> before launching <code>python run.py app</code>.
      </div>`;
  } else {
    bodyHtml = `
      <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:10px;">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:12px;">
          <span class="muted">Last sync: <b class="mono">${esc(st.last_sync_at || "never")}</b>${nlvTxt}</span>
          ${cashChips}
          ${fxChip}
        </div>
        <button type="button" class="primary sm" data-action="broker-preview" ${busy ? "disabled" : ""}>${busy ? "Fetching Flex..." : "Preview IBKR Sync"}</button>
      </div>`;
  }

  let previewHtml = "";
  if (pendingDiff) {
    const nOpen = (pendingDiff.new_open_positions || []).length;
    const uOpen = (pendingDiff.updated_open_positions || []).length;
    const cOpen = (pendingDiff.closed_open_positions || []).length;
    const nClosed = (pendingDiff.new_closed_trades || []).length;
    const items = [
      ...(pendingDiff.new_open_positions || []),
      ...(pendingDiff.updated_open_positions || []),
      ...(pendingDiff.closed_open_positions || []),
      ...(pendingDiff.new_closed_trades || []),
    ].slice(0, 8);
    const listHtml = items.length
      ? `<ul style="margin:8px 0 10px 18px;padding:0;font-size:12px;color:var(--text-secondary);">${items.map(it =>
          `<li><b>${esc(it.action.toUpperCase())}</b> <span class="mono">${esc(it.symbol)}</span> (${esc(it.sleeve)}): ${esc(it.detail)}</li>`
        ).join("")}</ul>`
      : `<div class="muted" style="margin:8px 0;font-size:12px;">Already up to date — no position changes needed.</div>`;
    const warnsHtml = (pendingDiff.warnings || []).length
      ? `<div style="font-size:11.5px;color:var(--amber);margin-bottom:8px;">${pendingDiff.warnings.map(w => esc(w)).join(" · ")}</div>`
      : "";
    const pBase = String(pendingDiff.base_currency || "USD").toUpperCase();
    const pNlv = Number(pendingDiff.net_liquidation_base || 0);
    const pNlvUsd = Number(pendingDiff.ibkr_usd_total_est || 0);
    const pNlvTag = pNlv > 0
      ? ` &middot; NLV ${fmtCcy(pBase, pNlv)}${pBase !== "USD" && pNlvUsd > 0 ? ` (~${fmtUsd(pNlvUsd)})` : ""}`
      : "";
    const pFx = Number(pendingDiff.usd_to_base_fx || 0);
    const fxChkHtml = pBase === "PLN" && pFx > 1.01
      ? `<label style="display:inline-flex;align-items:center;gap:6px;font-size:12px;color:var(--text-secondary);cursor:pointer;">
            <input type="checkbox" id="chkBrokerSyncFx" style="width:auto;" ${syncFxChecked ? "checked" : ""} />
            Sync live FX (<span class="mono">${esc(pFx.toFixed(4))} PLN/USD</span>) to HAA Settings
          </label>`
      : "";
    previewHtml = `
      <div style="margin-top:10px;padding:12px;border:1px solid var(--border-strong);border-radius:8px;background:var(--bg-elevated);">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <strong style="font-size:12.5px;">Sync Preview (${esc(pendingDiff.masked_account_id || "IBKR")} &middot; As of ${esc(pendingDiff.as_of)}${esc(pNlvTag)})</strong>
          <span class="muted mono">+${nOpen} open · ~${uOpen} upd · -${cOpen} closed · +${nClosed} realized · ${esc(pendingDiff.preserved_manual_or_ike_count)} manual/IKE untouched</span>
        </div>
        ${listHtml}
        ${warnsHtml}
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
          <div style="display:flex;flex-direction:column;gap:4px;">
            <label style="display:inline-flex;align-items:center;gap:6px;font-size:12px;color:var(--text-secondary);cursor:pointer;">
              <input type="checkbox" id="chkBrokerSyncHaa" style="width:auto;" ${alignHaaChecked ? "checked" : ""} />
              Also align IBKR HAA Base to ${esc(fmtUsd(pendingDiff.ibkr_usd_total_est))} (External IKE PLN untouched)
            </label>
            ${fxChkHtml}
          </div>
          <div style="display:flex;gap:8px;">
            <button type="button" class="ghost sm" data-action="broker-cancel" ${busy ? "disabled" : ""}>Cancel</button>
            <button type="button" class="success sm" data-action="broker-apply" ${busy ? "disabled" : ""}>${busy ? "Applying..." : "Accept &amp; Apply Sync"}</button>
          </div>
        </div>
      </div>`;
  }

  const deployBarHtml = buildCashDeploymentBar(st, openPositions);
  const twsCardHtml = renderTwsStatusCard(opts.twsStatus, Boolean(opts.twsBusy));
  host.innerHTML = `
    <div class="quick-risk-card" style="margin-bottom:0;">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:6px;">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <strong style="font-size:13.5px;">IBKR Read-Only Broker Sync (Level 2A)</strong>
          <span class="badge ${st.configured ? "b-entry" : "b-neutral"}">${st.configured ? "FLEX READY · READ-ONLY" : "LOCAL ONLY"}</span>
          ${acctTag}
        </div>
        <span class="muted" style="font-size:11.5px;">Env-var auth only &middot; Zero order transmit</span>
      </div>
      ${bodyHtml}
      ${deployBarHtml}
      ${previewHtml}
    </div>
    ${twsCardHtml}`;
}

export function createBrokerModule({ api, showToast, getState, renderAll, onMutation, switchTab }) {
  let pendingDiff = null;
  let busy = false;
  let twsBusy = false;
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
    const openPos = (st && st.positions && st.positions.open_positions) || [];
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
      const res = await api("/api/broker/quote-chain", "POST", { strategy: strategyKind }, { timeoutMs: 25000 });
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
    quoteStrategyChain,
  };
}
