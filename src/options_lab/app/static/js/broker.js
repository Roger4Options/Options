// Level 2A Read-Only IBKR Flex Sync panel (env-var credentials only, Preview -> Accept flow).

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
  const usdHint = baseCcy !== "USD" && nlvUsd > 0 ? ` (~${fmtUsd(nlvUsd)})` : "";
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

export function createBrokerModule({ api, showToast, getState, renderAll, onMutation }) {
  let pendingDiff = null;
  let busy = false;

  function renderCurrent() {
    const st = getState();
    renderBrokerSyncPanel(st && st.broker_status, pendingDiff, busy);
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

  return { renderCurrent, previewSync, applySync, cancelPreview };
}
