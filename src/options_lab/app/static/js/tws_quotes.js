// Read-only IBKR Gateway / TWS connection status and live option chain / Greeks renderers (strict CSP, zero deps).

import { esc, fmtUsd } from "./formatters.js";

export function pricingSourceBadge(source) {
  const s = String(source || "bs_estimate").toLowerCase();
  if (s === "ibkr_live") return `<span class="badge b-entry">LIVE IBKR</span>`;
  if (s === "ibkr_delayed") return `<span class="badge b-approach">DELAYED IBKR</span>`;
  return `<span class="badge b-neutral">BS EST.</span>`;
}

function fmtOptPx(val) {
  if (val == null || !Number.isFinite(Number(val))) return "—";
  return Number(val).toFixed(2);
}

function fmtGreek(val, digits = 2) {
  if (val == null || !Number.isFinite(Number(val))) return "—";
  const n = Number(val);
  return `${n >= 0 ? "+" : ""}${n.toFixed(digits)}`;
}

export function renderTwsStatusCard(twsStatus, busy = false) {
  const st = twsStatus || {
    installed: false,
    connected: false,
    read_only: true,
    host: "127.0.0.1",
    port: 4002,
    account_mode: "OFFLINE",
    masked_account_id: "",
    market_data_type: 4,
    last_check_at: "never",
  };
  const port = Number(st.port || 4002);
  const mdt = Number(st.market_data_type || 4);
  const badgeCls = st.connected ? "b-entry" : (st.installed ? "b-neutral" : "b-approach");
  const badgeTxt = st.connected
    ? `${esc(st.account_mode || "PAPER")} CONNECTED · READ-ONLY`
    : (st.installed ? "TWS PAPER OFFLINE" : "ib_async NOT INSTALLED");
  const acctTag = st.masked_account_id
    ? `<span class="badge b-armed mono">${esc(st.masked_account_id)}</span>`
    : "";
  const errHtml = st.error
    ? `<div style="margin-top:6px;font-size:11.5px;color:var(--amber);">${esc(st.error)}</div>`
    : "";
  const hintHtml = st.hint
    ? `<div class="muted" style="margin-top:4px;font-size:11.5px;">${esc(st.hint)}</div>`
    : "";
  const mdtShort = mdt === 4 ? "Delayed-Frozen" : (mdt === 3 ? "Delayed" : "Live");
  const shouldOpen = Boolean(st.error || !st.connected);

  return `
    <div class="broker-gw-strip">
      <div class="broker-gw-head">
        <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;">
          <span class="broker-gw-label">IB Gateway / TWS Chains</span>
          <span class="badge ${badgeCls}">${badgeTxt}</span>
          ${acctTag}
          <span class="muted mono" style="font-size:11px;">127.0.0.1:${port} &middot; ${esc(mdtShort)}</span>
        </div>
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <span class="muted" style="font-size:11px;">Checked: <b class="mono">${esc(st.last_check_at || "never")}</b></span>
          <button type="button" class="ghost sm" data-action="broker-tws-connect" ${busy ? "disabled" : ""}>${busy ? "Probing TWS..." : "Test Paper Connection"}</button>
        </div>
      </div>
      <details class="broker-gw-disclosure" ${shouldOpen ? "open" : ""}>
        <summary>Gateway settings &#9662;</summary>
        <div class="broker-gw-controls">
          <label style="display:inline-flex;align-items:center;gap:5px;color:var(--text-secondary);">
            Socket
            <select id="twsPortSelect" aria-label="IBKR Paper Socket Port" style="width:auto;padding:4px 8px;font-size:12px;">
              <option value="4002" ${port === 4002 ? "selected" : ""}>127.0.0.1:4002 (IB Gateway Paper)</option>
              <option value="7497" ${port === 7497 ? "selected" : ""}>127.0.0.1:7497 (TWS Paper)</option>
            </select>
          </label>
          <label style="display:inline-flex;align-items:center;gap:5px;color:var(--text-secondary);">
            Data
            <select id="twsMdtSelect" aria-label="IBKR Market Data Type" style="width:auto;padding:4px 8px;font-size:12px;">
              <option value="4" ${mdt === 4 ? "selected" : ""}>Delayed-Frozen (Best 24/7)</option>
              <option value="3" ${mdt === 3 ? "selected" : ""}>Delayed (US Hours)</option>
              <option value="1" ${mdt === 1 ? "selected" : ""}>Live (Sub Required)</option>
            </select>
          </label>
          <span class="muted" style="font-size:11px;">Loopback only (127.0.0.1) &middot; Read-Only &middot; Zero order transmit</span>
        </div>
      </details>
      ${errHtml}
      ${hintHtml}
    </div>`;
}

export function renderLiveChainCard(chain) {
  if (!chain || !Array.isArray(chain.legs)) return "";
  const srcBadge = pricingSourceBadge(chain.pricing_source);
  const isConnectedFallback = Boolean(chain.connected && String(chain.pricing_source || "").toLowerCase() === "bs_estimate");
  const modeBadge = chain.connected
    ? (isConnectedFallback
        ? `<span class="badge b-approach">${esc(chain.account_mode || "PAPER")} &middot; FALLBACK</span>`
        : `<span class="badge b-entry">${esc(chain.account_mode || "PAPER")}</span>`)
    : `<span class="badge b-neutral">OFFLINE FALLBACK</span>`;
  const hasSpreadData = chain.legs.some(lg => lg.half_spread_pct != null);
  const liqBadge = !hasSpreadData
    ? `<span class="badge b-approach">NO QUOTES</span>`
    : (chain.liquidity_ok
        ? `<span class="badge b-entry">Spread &le;5% OK</span>`
        : `<span class="badge b-invalid">WIDE SPREAD (&gt;5%)</span>`);
  const oiBadge = chain.oi_ok
    ? ""
    : `<span class="badge b-approach">LOW OI (&lt;100)</span>`;

  const ng = chain.net_greeks || {};
  const kindLbl = chain.price_kind === "credit" ? "Net Credit" : "Net Debit";
  const spotPart = chain.underlying_spot != null ? `Spot <b class="mono">${esc(chain.underlying_spot)}</b> &middot; ` : "";

  const checks = chain.strategy_checks || {};
  let stratLine = "";
  if (chain.strategy === "jade_lizard" && checks.call_width_pts != null) {
    const pass = Boolean(checks.no_upside_risk);
    const col = pass ? "var(--green)" : "var(--red)";
    stratLine = `<div style="margin-top:6px;font-size:12px;color:${col};"><b>[${esc(checks.verdict)}]</b> Mid Credit <b>$${esc(fmtOptPx(checks.mid_credit_per_lot))}</b> vs Call Width <b>$${esc(checks.call_width_pts)}</b> (${pass ? "Zero Upside Risk PASS" : "Upside Risk FAIL"}) &middot; Est. Credit ${esc(fmtUsd(checks.total_credit_usd))} &middot; BPR ${esc(fmtUsd(checks.est_bpr_usd))}</div>`;
  } else if (chain.strategy === "timeflies" && checks.combo_a_mid_pts != null) {
    stratLine = `<div style="margin-top:6px;font-size:12px;"><b>[${esc(checks.verdict)}]</b> Combo A Mid <b class="mono">$${esc(fmtOptPx(checks.combo_a_mid_pts))}</b> &middot; Combo B Mid <b class="mono">$${esc(fmtOptPx(checks.combo_b_mid_pts))}</b> &middot; Package <b class="mono">${esc(fmtUsd(checks.net_debit_usd))}</b></div>`;
  } else if (chain.strategy === "vix_curl_b1" && checks.credit_usd != null) {
    stratLine = `<div style="margin-top:6px;font-size:12px;"><b>[${esc(checks.verdict)}]</b> Credit <b class="mono">${esc(fmtUsd(checks.credit_usd))}</b> &middot; BPR <b class="mono">${esc(fmtUsd(checks.bpr_usd))}</b> &middot; ROC <b class="mono">${esc(checks.roc_pct)}%</b></div>`;
  }

  const rowsHtml = chain.legs.map(lg => {
    const hsCol = lg.half_spread_pct != null && Number(lg.half_spread_pct) > 5 ? "var(--red)" : "var(--text-secondary)";
    const oiCol = lg.open_interest != null && Number(lg.open_interest) < 100 ? "var(--amber)" : "var(--text-secondary)";
    return `
      <tr>
        <td><b>${esc(lg.label)}</b> <span class="muted mono">${esc(lg.action)} ${esc(lg.qty)}x</span></td>
        <td class="mono">${esc(lg.expiry)}</td>
        <td class="right mono">${esc(fmtOptPx(lg.bid))} / ${esc(fmtOptPx(lg.ask))}</td>
        <td class="right mono"><b>${esc(fmtOptPx(lg.mid))}</b></td>
        <td class="right mono">${lg.iv_pct != null ? `${esc(Number(lg.iv_pct).toFixed(1))}%` : "—"}</td>
        <td class="right mono">${esc(fmtGreek(lg.delta, 3))}</td>
        <td class="right mono">${esc(fmtGreek(lg.theta, 3))}</td>
        <td class="right mono" style="color:${oiCol};">${lg.open_interest != null ? esc(lg.open_interest) : "—"}</td>
        <td class="right mono" style="color:${hsCol};">${lg.half_spread_pct != null ? `${esc(lg.half_spread_pct)}%` : "—"}</td>
      </tr>`;
  }).join("");

  const warnsHtml = (chain.warnings || []).length
    ? `<div style="margin-top:6px;font-size:11.5px;color:var(--amber);">${chain.warnings.map(w => esc(w)).join(" · ")}</div>`
    : "";

  return `
    <div style="margin-top:10px;padding:10px 12px;border:1px solid var(--border-strong);border-radius:8px;background:var(--bg-elevated);">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;margin-bottom:6px;">
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
          ${srcBadge}
          ${modeBadge}
          ${liqBadge}
          ${oiBadge}
          <span class="mono" style="font-size:12px;"><b>${esc(chain.symbol)}</b></span>
        </div>
        <div class="muted" style="font-size:11.5px;">
          ${spotPart}${kindLbl} <b class="mono">$${esc(fmtOptPx(chain.net_mid))}</b> (Worst $${esc(fmtOptPx(chain.net_worst))})
          &middot; &Delta; <b class="mono">${esc(fmtGreek(ng.delta, 1))}</b>
          &middot; &Theta; <b class="mono">${esc(fmtGreek(ng.theta, 1))}/d</b>
          &middot; &nu; <b class="mono">${esc(fmtGreek(ng.vega, 1))}</b>
        </div>
      </div>
      ${stratLine}
      <div class="table-wrap" style="margin-top:8px;">
        <table>
          <thead>
            <tr>
              <th>Leg</th>
              <th>Expiry</th>
              <th class="right">Bid / Ask</th>
              <th class="right">Mid</th>
              <th class="right">IV</th>
              <th class="right">&Delta;</th>
              <th class="right">&Theta;</th>
              <th class="right">OI</th>
              <th class="right">Half-Spd</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
      ${warnsHtml}
    </div>`;
}
