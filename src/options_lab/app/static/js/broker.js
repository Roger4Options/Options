// Level 2A Read-Only IBKR Flex Sync panel & Topbar multi-currency cash popover (env-var auth only).

import { esc, fmtUsd } from "./formatters.js";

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

export function renderBrokerTopbarPill(status, popoverOpen = false, busy = false) {
  const host = document.getElementById("brokerTopbarHost");
  if (!host) return;
  const st = status || {};
  const hasSync = Boolean(st.masked_account_id || Number(st.net_liquidation_base || 0) > 0);
  if (!st.configured && !hasSync) {
    host.innerHTML = "";
    return;
  }

  const baseCcy = String(st.base_currency || "USD").toUpperCase();
  const nlvBase = Number(st.net_liquidation_base || 0);
  const nlvUsd = Number(st.net_liquidation_usd || 0);
  const fx = Number(st.usd_to_base_fx || 1);
  const dotCls = st.configured ? (nlvBase > 0 ? "dot-ok" : "dot-warn") : "dot-off";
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

  host.innerHTML = `
    <button type="button" class="broker-pill" data-action="broker-topbar-toggle" aria-expanded="${popoverOpen ? "true" : "false"}" title="IBKR Read-Only Broker Cash &amp; Sync">
      <span class="${dotCls}"></span>
      <span class="mono">${esc(acctLbl + valPart)}</span>
    </button>
    ${popHtml}`;
}

export function renderBrokerSyncPanel(status, pendingDiff = null, busy = false) {
  const host = document.getElementById("brokerSyncBox");
  if (!host) return;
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
    previewHtml = `
      <div style="margin-top:10px;padding:12px;border:1px solid var(--border-strong);border-radius:8px;background:var(--bg-elevated);">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <strong style="font-size:12.5px;">Sync Preview (${esc(pendingDiff.masked_account_id || "IBKR")} &middot; As of ${esc(pendingDiff.as_of)}${esc(pNlvTag)})</strong>
          <span class="muted mono">+${nOpen} open · ~${uOpen} upd · -${cOpen} closed · +${nClosed} realized · ${esc(pendingDiff.preserved_manual_or_ike_count)} manual/IKE untouched</span>
        </div>
        ${listHtml}
        ${warnsHtml}
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
          <label style="display:inline-flex;align-items:center;gap:6px;font-size:12px;color:var(--text-secondary);cursor:pointer;">
            <input type="checkbox" id="chkBrokerSyncHaa" style="width:auto;" />
            Also align IBKR HAA Base to ${esc(fmtUsd(pendingDiff.ibkr_usd_total_est))} (External IKE PLN untouched)
          </label>
          <div style="display:flex;gap:8px;">
            <button type="button" class="ghost sm" data-action="broker-cancel" ${busy ? "disabled" : ""}>Cancel</button>
            <button type="button" class="success sm" data-action="broker-apply" ${busy ? "disabled" : ""}>${busy ? "Applying..." : "Accept &amp; Apply Sync"}</button>
          </div>
        </div>
      </div>`;
  }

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
      ${previewHtml}
    </div>`;
}

export function createBrokerModule({ api, showToast, getState, renderAll, onMutation, switchTab }) {
  let pendingDiff = null;
  let busy = false;
  let popoverOpen = false;

  function renderCurrent() {
    const st = getState();
    const bs = st && st.broker_status;
    renderBrokerTopbarPill(bs, popoverOpen, busy);
    renderBrokerSyncPanel(bs, pendingDiff, busy);
  }

  function bindEvents() {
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
    busy = true;
    renderCurrent();
    try {
      if (onMutation) onMutation();
      const chk = document.getElementById("chkBrokerSyncHaa");
      const updateHaa = Boolean(chk && chk.checked);
      const res = await api("/api/broker/sync", "POST", { update_haa_ibkr: updateHaa }, { timeoutMs: 45000 });
      if (onMutation) onMutation();
      pendingDiff = null;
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

  return {
    bindEvents,
    renderCurrent,
    togglePopover,
    openPortfolioFromPopover,
    previewFromPopover,
    previewSync,
    applySync,
    cancelPreview,
  };
}
