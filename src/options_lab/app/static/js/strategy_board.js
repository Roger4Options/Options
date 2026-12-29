/**
 * Unified 6-Strategy Assessment Board, Inline Strategy SVG Charts & Today's Playbook renderer.
 *
 * Pure ES module (zero dependencies, strict CSP safe, full HTML escaping via `esc()`).
 * Renders:
 *   1. Today's Playbook strip (calendar-aware focus + @JDB Feed bridge + Sync All 6 shortcut)
 *   2. 6 compact Traffic-Light Strategy Cards (HAA, JDB, TimeFlies, RSI(2)+IBS, Jade Lizard, VIX Curl)
 *      with Today -> Explore quick-jump links when a sleeve has armed setups waiting in Radar
 *   3. Interactive Detail Drawer with strategy-specific inline SVG charts:
 *        - HAA Collateral: 13612U Momentum Diverging Bar Chart + Dual USD (IBKR) / PLN (IKE) table
 *        - Jade Lizard: Expiration Payoff Curve SVG (showing Zero Upside Risk shelf) + fast/mid comparison
 *        - VIX Panic Curl: 30-Day ^VIX Chart SVG (25.0 Panic line + 5d Peak + -5% Curl line) + B1/B2 tickets
 */

import { esc, fmtUsd, tip } from "./formatters.js";

function fmtPln(v) {
  const n = Number(v || 0);
  if (!Number.isFinite(n)) return "—";
  return `${Math.round(n).toLocaleString("en-US")} PLN`;
}

function toneBadgeClass(tone) {
  if (tone === "green") return "b-entry";
  if (tone === "amber") return "b-approach";
  if (tone === "red") return "b-invalid";
  return "b-neutral";
}

function cardBadgeText(card) {
  const b = card && card.badge ? String(card.badge) : "";
  if (card && card.status === "STAND_DOWN_CALM" && b === "DORMANT") return "CALM";
  return b;
}

// ── INLINE SVG CHART 1: HAA 13612U MOMENTUM BAR CHART ────────────────────────
export function renderHaaMomentumSvg(details) {
  const d = details || {};
  const canaries = Object.entries(d.canary_scores_pct || {});
  const offensive = Object.entries(d.offensive_scores_pct || {}).sort((a, b) => Number(b[1]) - Number(a[1]));
  const defensive = Object.entries(d.defensive_scores_pct || {}).sort((a, b) => Number(b[1]) - Number(a[1]));
  const rows = [
    ...canaries.map(([sym, sc]) => ({ sym, sc: Number(sc), group: "canary" })),
    ...offensive.map(([sym, sc]) => ({ sym, sc: Number(sc), group: "offensive" })),
    ...defensive.map(([sym, sc]) => ({ sym, sc: Number(sc), group: "defensive" })),
  ].filter(r => Number.isFinite(r.sc));

  if (!rows.length) return "";
  const selected = new Set((d.selected_symbols || []).map(s => String(s).toUpperCase()));
  const maxAbs = Math.max(5, ...rows.map(r => Math.abs(r.sc)));

  const W = 680;
  const rowH = 22;
  const padT = 22;
  const padB = 14;
  const labelW = 128;
  const rightPad = 76;
  const plotW = W - labelW - rightPad;
  const zeroX = labelW + plotW * 0.5;
  const H = padT + rows.length * rowH + padB;
  const scale = (plotW * 0.46) / maxAbs;

  let body = `
    <line x1="${zeroX.toFixed(1)}" y1="${padT - 6}" x2="${zeroX.toFixed(1)}" y2="${H - padB + 4}" stroke="#4f4941" stroke-dasharray="3 3" stroke-width="1" />
    <text x="${zeroX.toFixed(1)}" y="13" text-anchor="middle" fill="#918a80" font-size="10" font-family="ui-monospace,Consolas,monospace">0% Momentum Gate</text>`;

  rows.forEach((r, idx) => {
    const y = padT + idx * rowH;
    const isSel = selected.has(r.sym.toUpperCase());
    const isCanary = r.group === "canary";
    const isDef = r.group === "defensive";
    const bw = Math.max(2, Math.abs(r.sc) * scale);
    const bx = r.sc >= 0 ? zeroX : zeroX - bw;
    let fill = r.sc >= 0 ? "#47423b" : "rgba(179,126,118,0.38)";
    if (isCanary) fill = r.sc > 0 ? "#7c9882" : "#b37e76";
    else if (isSel) fill = isDef ? "#b89964" : "#6c8973";

    const tag = isCanary ? "CANARY" : (isSel ? "HOLD" : (isDef ? "SAFE" : ""));
    const tagCol = isCanary ? (r.sc > 0 ? "#7c9882" : "#b37e76") : (isSel ? "#c7aa77" : "#716b62");
    const valStr = `${r.sc >= 0 ? "+" : ""}${r.sc.toFixed(1)}%`;
    const valX = r.sc >= 0 ? bx + bw + 6 : bx - 6;
    const anchor = r.sc >= 0 ? "start" : "end";

    body += `
      <text x="${labelW - 8}" y="${(y + 14).toFixed(1)}" text-anchor="end" fill="${isSel || isCanary ? "#e5e0d7" : "#918a80"}" font-size="11" font-weight="${isSel || isCanary ? "700" : "500"}" font-family="ui-monospace,Consolas,monospace">${esc(r.sym)}${tag ? ` · ${esc(tag)}` : ""}</text>
      <rect x="${bx.toFixed(1)}" y="${(y + 4).toFixed(1)}" width="${bw.toFixed(1)}" height="13" rx="3" fill="${fill}" />
      <text x="${valX.toFixed(1)}" y="${(y + 14).toFixed(1)}" text-anchor="${anchor}" fill="${isSel || isCanary ? tagCol : "#918a80"}" font-size="10.5" font-weight="${isSel || isCanary ? "700" : "500"}" font-family="ui-monospace,Consolas,monospace">${esc(valStr)}</text>`;
  });

  return `
    <div class="sb-chart-card">
      <div class="sb-chart-head">
        <span>HAA 13612 Momentum Ranking &amp; Canary Gate</span>
        <span class="muted">Green/Gold = Held Now &middot; Canary &gt; 0% = Offensive</span>
      </div>
      <svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="HAA 13612 Momentum Bar Chart">${body}</svg>
    </div>`;
}

// ── INLINE SVG CHART 2: JADE LIZARD EXPIRATION PAYOFF CURVE ──────────────────
export function renderJadeLizardPayoffSvg(details) {
  const d = details || {};
  const tk = d.ticket || {};
  const reg = d.regime || {};
  const lp = Number(tk.k_long_put);
  const sp = Number(tk.k_short_put);
  const sc = Number(tk.k_short_call);
  const lc = Number(tk.k_long_call);
  const spot = Number(reg.spot);
  const lots = Math.max(1, Number(tk.lots || 1));
  const credit = Number(tk.total_credit_usd || 0);
  if (![lp, sp, sc, lc, spot].every(Number.isFinite) || lp <= 0 || lc <= lp) return "";

  const padPts = Math.max(4, (lc - lp) * 0.25);
  const minX = lp - padPts;
  const maxX = lc + padPts;
  const payoffAt = (px) => {
    const putSpLoss = (Math.max(0, sp - px) - Math.max(0, lp - px)) * 100 * lots;
    const callSpLoss = (Math.max(0, px - sc) - Math.max(0, px - lc)) * 100 * lots;
    return credit - putSpLoss - callSpLoss;
  };

  const knots = [minX, lp, sp, sc, lc, maxX];
  const pts = knots.map(px => ({ px, pnl: payoffAt(px) }));
  const pnls = pts.map(p => p.pnl);
  const maxPnl = Math.max(credit * 1.25, ...pnls, 50);
  const minPnl = Math.min(...pnls, -50);
  const spanY = Math.max(1, maxPnl - minPnl);

  const W = 680;
  const H = 195;
  const mL = 58;
  const mR = 24;
  const mT = 24;
  const mB = 34;
  const pW = W - mL - mR;
  const pH = H - mT - mB;
  const sx = (px) => mL + ((px - minX) / (maxX - minX)) * pW;
  const sy = (v) => mT + ((maxPnl - v) / spanY) * pH;
  const zeroY = sy(0);

  const polyPts = pts.map(p => `${sx(p.px).toFixed(1)},${sy(p.pnl).toFixed(1)}`).join(" ");
  const spotX = sx(Math.min(maxX, Math.max(minX, spot)));
  const upsidePnl = payoffAt(maxX);
  const upsideTxt = upsidePnl >= 0
    ? `Upside Shelf: +${fmtUsd(upsidePnl)} (Zero Upside Risk ✓)`
    : `Upside Risk: ${fmtUsd(upsidePnl)}`;
  const upsideCol = upsidePnl >= 0 ? "#7c9882" : "#b37e76";

  const strikeTicks = [
    { x: lp, lbl: `+${lp}P` },
    { x: sp, lbl: `-${sp}P` },
    { x: sc, lbl: `-${sc}C` },
    { x: lc, lbl: `+${lc}C` },
  ].map(t => `
    <line x1="${sx(t.x).toFixed(1)}" y1="${mT}" x2="${sx(t.x).toFixed(1)}" y2="${H - mB}" stroke="rgba(145,138,128,0.22)" stroke-dasharray="2 3" />
    <text x="${sx(t.x).toFixed(1)}" y="${H - 12}" text-anchor="middle" fill="#918a80" font-size="10" font-family="ui-monospace,Consolas,monospace">${esc(t.lbl)}</text>`).join("");

  return `
    <div class="sb-chart-card">
      <div class="sb-chart-head">
        <span>Jade Lizard Expiration Payoff (${esc(d.symbol)} &middot; ${esc(lots)}x &middot; ${esc(d.preset)})</span>
        <span style="color:${upsideCol};font-weight:700;">${esc(upsideTxt)}</span>
      </div>
      <svg class="sb-jl-svg" viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Jade Lizard Expiration Payoff Curve">
        <rect x="${mL}" y="${mT}" width="${pW}" height="${Math.max(0, zeroY - mT).toFixed(1)}" fill="rgba(124,152,130,0.06)" />
        <rect x="${mL}" y="${zeroY.toFixed(1)}" width="${pW}" height="${Math.max(0, H - mB - zeroY).toFixed(1)}" fill="rgba(179,126,118,0.06)" />
        ${strikeTicks}
        <line x1="${mL}" y1="${zeroY.toFixed(1)}" x2="${W - mR}" y2="${zeroY.toFixed(1)}" stroke="#6e685f" stroke-dasharray="4 3" stroke-width="1" />
        <line x1="${spotX.toFixed(1)}" y1="${mT}" x2="${spotX.toFixed(1)}" y2="${H - mB}" stroke="#b89964" stroke-width="1.5" stroke-dasharray="3 2" />
        <polyline points="${polyPts}" fill="none" stroke="#7c9882" stroke-width="2.3" stroke-linejoin="round" />
        <circle cx="${spotX.toFixed(1)}" cy="${sy(payoffAt(spot)).toFixed(1)}" r="4" fill="#b89964" />
        <text x="${spotX.toFixed(1)}" y="${mT - 7}" text-anchor="middle" fill="#b89964" font-size="10.5" font-weight="700" font-family="ui-monospace,Consolas,monospace">Spot ${esc(spot)}</text>
        <text x="${mL - 6}" y="${sy(credit).toFixed(1)}" text-anchor="end" fill="#7c9882" font-size="10" font-family="ui-monospace,Consolas,monospace">+${esc(fmtUsd(credit))}</text>
        <text x="${mL - 6}" y="${(zeroY + 3).toFixed(1)}" text-anchor="end" fill="#918a80" font-size="10" font-family="ui-monospace,Consolas,monospace">$0</text>
        <text x="${mL - 6}" y="${sy(minPnl).toFixed(1)}" text-anchor="end" fill="#b37e76" font-size="10" font-family="ui-monospace,Consolas,monospace">${esc(fmtUsd(minPnl))}</text>
        <g class="sb-xhair" style="display:none;pointer-events:none;">
          <line class="sb-xv" x1="0" y1="${mT}" x2="0" y2="${H - mB}" stroke="#918a80" stroke-width="1" stroke-dasharray="3 3" />
          <circle class="sb-xdot" cx="0" cy="0" r="4.2" fill="#d5cdc0" stroke="#151412" stroke-width="1.5" />
          <rect class="sb-xbg" x="${mL + 6}" y="${mT + 3}" width="178" height="18" rx="4" fill="#25221e" stroke="#443e37" stroke-width="1" />
          <text class="sb-xtxt" x="${mL + 12}" y="${mT + 15}" fill="#e5e0d7" font-size="10" font-family="ui-monospace,Consolas,monospace"></text>
        </g>
      </svg>
    </div>`;
}

// ── INLINE SVG CHART 3: 30-DAY ^VIX PANIC CURL CHART ─────────────────────────
export function renderVixCurlSvg(details) {
  const d = details || {};
  const hist = Array.isArray(d.vix_history) ? d.vix_history : [];
  if (hist.length < 2) return "";

  const vals = hist.map(p => Number(p.close)).filter(Number.isFinite);
  if (vals.length < 2) return "";
  const thresh = Number(d.vix_threshold || 25);
  const peak5 = Number(d.vix_5d_peak || 0);
  const vixNow = Number(d.vix_close || vals[vals.length - 1]);
  const curlTrig = peak5 >= thresh ? Number((peak5 * 0.95).toFixed(2)) : null;

  const minY = Math.max(8, Math.min(...vals, thresh - 6) - 1.5);
  const maxY = Math.max(...vals, thresh + 2, peak5 + 1.5);
  const spanY = Math.max(1, maxY - minY);

  const W = 680;
  const H = 175;
  const mL = 44;
  const mR = 24;
  const mT = 22;
  const mB = 28;
  const pW = W - mL - mR;
  const pH = H - mT - mB;
  const sx = (i) => mL + (i / (hist.length - 1)) * pW;
  const sy = (v) => mT + ((maxY - v) / spanY) * pH;

  const linePts = hist.map((p, i) => `${sx(i).toFixed(1)},${sy(Number(p.close)).toFixed(1)}`).join(" ");
  const threshY = sy(thresh);
  const lastX = sx(hist.length - 1);
  const lastY = sy(vixNow);
  const strokeCol = vixNow >= thresh ? "#b37e76" : "#7a93a6";

  const curlLine = curlTrig != null ? `
    <line x1="${mL}" y1="${sy(curlTrig).toFixed(1)}" x2="${W - mR}" y2="${sy(curlTrig).toFixed(1)}" stroke="#7c9882" stroke-dasharray="3 3" stroke-width="1.2" />
    <text x="${W - mR}" y="${(sy(curlTrig) - 4).toFixed(1)}" text-anchor="end" fill="#7c9882" font-size="10" font-family="ui-monospace,Consolas,monospace">-5% Curl Trigger (${esc(curlTrig)})</text>` : "";

  return `
    <div class="sb-chart-card">
      <div class="sb-chart-head">
        <span>30-Day ^VIX Panic &amp; Curl Monitor</span>
        <span class="muted">Threshold ${esc(thresh)} &middot; 5d Peak ${esc(peak5)} &middot; Now ${esc(vixNow)}</span>
      </div>
      <svg class="sb-vix-svg" viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="30-Day VIX Panic Curl Chart">
        <rect x="${mL}" y="${mT}" width="${pW}" height="${Math.max(0, threshY - mT).toFixed(1)}" fill="rgba(179,126,118,0.06)" />
        <line x1="${mL}" y1="${threshY.toFixed(1)}" x2="${W - mR}" y2="${threshY.toFixed(1)}" stroke="#b37e76" stroke-dasharray="4 3" stroke-width="1.2" />
        <text x="${mL + 6}" y="${(threshY - 4).toFixed(1)}" fill="#b37e76" font-size="10" font-family="ui-monospace,Consolas,monospace">Panic Threshold (${esc(thresh)})</text>
        ${curlLine}
        <polyline points="${linePts}" fill="none" stroke="${strokeCol}" stroke-width="2.2" stroke-linejoin="round" />
        <circle cx="${lastX.toFixed(1)}" cy="${lastY.toFixed(1)}" r="4" fill="${strokeCol}" />
        <text x="${(lastX - 6).toFixed(1)}" y="${(lastY - 8).toFixed(1)}" text-anchor="end" fill="#e5e0d7" font-size="10.5" font-weight="700" font-family="ui-monospace,Consolas,monospace">VIX ${esc(vixNow)}</text>
        <text x="${mL - 6}" y="${(mT + 4).toFixed(1)}" text-anchor="end" fill="#918a80" font-size="10" font-family="ui-monospace,Consolas,monospace">${esc(maxY.toFixed(0))}</text>
        <text x="${mL - 6}" y="${(H - mB).toFixed(1)}" text-anchor="end" fill="#918a80" font-size="10" font-family="ui-monospace,Consolas,monospace">${esc(minY.toFixed(0))}</text>
        <text x="${mL}" y="${H - 8}" fill="#716b62" font-size="10" font-family="ui-monospace,Consolas,monospace">${esc(hist[0].date)}</text>
        <text x="${W - mR}" y="${H - 8}" text-anchor="end" fill="#716b62" font-size="10" font-family="ui-monospace,Consolas,monospace">${esc(hist[hist.length - 1].date)}</text>
        <g class="sb-xhair" style="display:none;pointer-events:none;">
          <line class="sb-xv" x1="0" y1="${mT}" x2="0" y2="${H - mB}" stroke="#918a80" stroke-width="1" stroke-dasharray="3 3" />
          <circle class="sb-xdot" cx="0" cy="0" r="4" fill="#d5cdc0" stroke="#151412" stroke-width="1.5" />
          <rect class="sb-xbg" x="${mL + 6}" y="${mT + 3}" width="164" height="18" rx="4" fill="#25221e" stroke="#443e37" stroke-width="1" />
          <text class="sb-xtxt" x="${mL + 12}" y="${mT + 15}" fill="#e5e0d7" font-size="10" font-family="ui-monospace,Consolas,monospace"></text>
        </g>
      </svg>
    </div>`;
}

function renderHaaDetailHtml(card, settings) {
  const d = card.details || {};
  const s = settings || {};
  if (d.error || !Array.isArray(d.allocations)) {
    return `
      <div class="sb-detail-head">
        <div>
          <h3>HAA Collateral — Dual Currency (IBKR USD + IKE PLN)</h3>
          <div class="muted">${esc(d.error || "Click Sync All 6 to evaluate HAA Balanced ETFs.")}</div>
        </div>
        <button type="button" class="ghost sm" data-action="close-strategy-detail">Close</button>
      </div>`;
  }

  const rowsHtml = d.allocations.map(r => `
    <tr>
      <td><strong>${esc(r.eu_ucits)}</strong><div class="muted" style="font-size:11px;">${esc(r.signal_symbol)} &middot; ${esc(r.eu_name)}</div></td>
      <td class="right mono"><strong>${esc(r.weight_pct)}%</strong></td>
      <td class="right mono" style="color:${Number(r.momentum_pct || 0) >= 0 ? "var(--green)" : "var(--red)"};">${r.momentum_pct != null ? `${Number(r.momentum_pct) >= 0 ? "+" : ""}${esc(r.momentum_pct)}%` : "—"}</td>
      <td class="right mono"><strong>${esc(fmtUsd(r.ibkr_target_usd))}</strong>${Number(r.ibkr_deposit_usd) > 0 ? `<div class="muted" style="font-size:11px;">+${esc(fmtUsd(r.ibkr_deposit_usd))} new</div>` : ""}</td>
      <td class="right mono"><strong>${esc(fmtPln(r.ike_target_pln))}</strong>${Number(r.ike_deposit_pln) > 0 ? `<div class="muted" style="font-size:11px;">+${esc(fmtPln(r.ike_deposit_pln))} new</div>` : ""}</td>
    </tr>`).join("");

  const canaryChips = Object.entries(d.canary_scores_pct || {}).map(([sym, sc]) => {
    const pos = Number(sc) > 0;
    return `<span class="badge ${pos ? "b-entry" : "b-invalid"} mono">${esc(sym)} ${pos ? "+" : ""}${esc(sc)}%</span>`;
  }).join(" ");

  return `
    <div class="sb-detail-head">
      <div>
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <h3>HAA Collateral ${tip("haa")} &middot; ${esc(d.preset_label || d.preset || "Balanced")}</h3>
          <span class="badge ${d.is_defensive ? "b-approach" : "b-entry"}">${esc(d.regime || "—")}</span>
          ${canaryChips} ${tip("tip_canary")}
        </div>
        <div class="muted" style="margin-top:3px;">
          As of ${esc(d.as_of || "—")} &middot; ${esc(d.rebalance_label || "")} &middot;
          IBKR 70% Collateral: <b>${esc(fmtUsd(d.ibkr_haa_usd))}</b> (Cash Buffer ${esc(fmtUsd(d.ibkr_cash_usd))}, Est. Margin Power <b>${esc(fmtUsd(d.ibkr_margin_power_usd))}</b>) &middot;
          IKE External: <b>${esc(fmtPln(d.ike_total_pln))}</b> (~${esc(fmtUsd(d.ike_equiv_usd))})
        </div>
      </div>
      <div style="display:flex;gap:6px;align-items:center;">
        <button type="button" class="ghost sm" data-action="open-manual-fill" data-kind="haa">Log ETF</button>
        <button type="button" class="ghost sm" data-action="close-strategy-detail">Close</button>
      </div>
    </div>

    ${renderHaaMomentumSvg(d)}

    <div class="sb-controls-grid">
      <div class="form-row">
        <label for="sbHaaPreset">HAA Preset</label>
        <select id="sbHaaPreset">
          <option value="balanced" ${s.haa_preset === "balanced" ? "selected" : ""}>Balanced (HAA Top-4 · Recommended)</option>
          <option value="growth" ${s.haa_preset === "growth" ? "selected" : ""}>Growth (HAA Top-2)</option>
          <option value="baa_g12" ${s.haa_preset === "baa_g12" ? "selected" : ""}>BAA-G12 (4-Canary Global 12)</option>
        </select>
      </div>
      <div class="form-row"><label for="sbHaaIbkrUsd">IBKR Account ($)</label><input id="sbHaaIbkrUsd" type="number" step="500" min="0" value="${esc(s.haa_ibkr_usd ?? 20000)}" /></div>
      <div class="form-row"><label for="sbHaaIbkrDep">IBKR Deposit ($/mo)</label><input id="sbHaaIbkrDep" type="number" step="100" min="0" value="${esc(s.haa_ibkr_deposit_usd ?? 1000)}" /></div>
      <div class="form-row"><label for="sbHaaIkePln">IKE External (PLN)</label><input id="sbHaaIkePln" type="number" step="5000" min="0" value="${esc(s.haa_ike_pln ?? 100000)}" /></div>
      <div class="form-row"><label for="sbHaaIkeDep">IKE Deposit (PLN/mo)</label><input id="sbHaaIkeDep" type="number" step="500" min="0" value="${esc(s.haa_ike_deposit_pln ?? 0)}" /></div>
      <div class="form-row"><label for="sbUsdPlnRate">USD/PLN Rate</label><input id="sbUsdPlnRate" type="number" step="0.05" min="1" max="20" value="${esc(s.usd_pln_rate ?? 4.0)}" /></div>
      <div class="form-row" style="justify-content:flex-end;">
        <button type="button" class="primary sm" data-action="save-haa-settings">Update HAA Sizing</button>
      </div>
    </div>

    <div class="table-wrap" style="margin-top:12px;">
      <table>
        <thead>
          <tr>
            <th>EU UCITS Twin (AtlasETF Best TCO)</th>
            <th class="right">Weight</th>
            <th class="right">13612 Mom.</th>
            <th class="right">IBKR Target (USD · 70% Coll.)</th>
            <th class="right">IKE External (PLN · 100%)</th>
          </tr>
        </thead>
        <tbody>${rowsHtml}</tbody>
      </table>
    </div>`;
}

function renderJadeLizardDetailHtml(card, settings) {
  const d = card.details || {};
  const s = settings || {};
  if (d.error || !d.ticket) {
    const reason = d.error || (Array.isArray(d.reasons) && d.reasons[0]) || "Click Sync All 6 to evaluate Jade Lizard.";
    const switchBtn = d.verdict === "UNDERFUNDED" && d.symbol === "^GSPC"
      ? `<button type="button" class="primary sm" data-action="set-jl-symbol" data-symbol="XSP">Switch to XSP</button>`
      : "";
    return `
      <div class="sb-detail-head">
        <div>
          <h3>Defined-Risk Jade Lizard${d.verdict === "UNDERFUNDED" ? ' <span class="badge b-neutral">UNDERFUNDED</span>' : ""}</h3>
          <div class="muted">${esc(reason)}</div>
        </div>
        <div style="display:flex;gap:6px;align-items:center;">
          ${switchBtn}
          <button type="button" class="ghost sm" data-action="close-strategy-detail">Close</button>
        </div>
      </div>`;
  }
  const tk = d.ticket;
  const reg = d.regime || {};
  const cmp = d.comparison || null;
  const presets = d.available_presets || [
    { id: "fast_21dte", label: "Fast 21->7 DTE (+12.9% CAGR)" },
    { id: "mid_28dte", label: "Mid 28->10 DTE (PF 10.52)" },
    { id: "standard", label: "Standard 42->21 DTE (5.8% DD)" },
    { id: "high_iv", label: "High-IV Handover (18-45%)" },
  ];
  const activeSym = s.jl_symbol || d.symbol || "XSP";
  const symBtns = [
    { id: "XSP", lbl: "XSP" },
    { id: "^GSPC", lbl: "SPX" },
  ].map(o => `<button type="button" class="${o.id === activeSym ? "primary" : "ghost"} sm" data-action="set-jl-symbol" data-symbol="${esc(o.id)}">${esc(o.lbl)}</button>`).join(" ");
  const presetBtns = presets.map(p => {
    const active = p.id === (s.jl_preset || d.preset);
    return `<button type="button" class="${active ? "primary" : "ghost"} sm" data-action="set-jl-preset" data-preset="${esc(p.id)}">${esc(p.id)}</button>`;
  }).join(" ");

  const isEnter = d.verdict === "ENTER_JADE_LIZARD";
  const ticketStr = `SELL ${tk.lots}x ${d.symbol} ${tk.expiry} (${tk.dte} DTE) Jade Lizard: -${tk.k_short_put}P / +${tk.k_long_put}P & -${tk.k_short_call}C / +${tk.k_long_call}C | Credit ~$${tk.total_credit_usd} | BPR ~$${tk.total_bpr_usd} | TP 50% ($${tk.total_tp_usd}) | SL 2x ($${tk.total_sl_usd}) | Exit ${tk.exit_date}`;
  const cmpHtml = cmp && cmp.ticket ? `
    <div class="sb-cmp-box">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
        <span><strong>Side-by-Side Comparison:</strong> <code>${esc(cmp.preset)}</code> (${esc(cmp.preset_label)})</span>
        <span class="badge ${cmp.verdict === "ENTER_JADE_LIZARD" ? "b-entry" : "b-neutral"}">${esc(cmp.verdict === "ENTER_JADE_LIZARD" ? "ENTER" : "WAIT")}</span>
      </div>
      <div class="muted" style="margin-top:4px;font-size:12px;">
        ${esc(cmp.ticket.expiry)} (${esc(cmp.ticket.dte)}d) &middot; -${esc(cmp.ticket.k_short_put)}P/+${esc(cmp.ticket.k_long_put)}P &amp; -${esc(cmp.ticket.k_short_call)}C/+${esc(cmp.ticket.k_long_call)}C &middot;
        Credit <b>${esc(fmtUsd(cmp.ticket.total_credit_usd))}</b> &middot; BPR ${esc(fmtUsd(cmp.ticket.total_bpr_usd))} &middot;
        Upside Risk Free: <b>${cmp.ticket.no_upside_risk ? "YES" : "NO"}</b>
      </div>
    </div>` : "";

  return `
    <div class="sb-detail-head">
      <div>
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <h3>Jade Lizard ${tip("jade_lizard")} &middot; ${esc(d.symbol)} (${esc(d.preset_label || d.preset)})</h3>
          <span class="badge ${isEnter ? "b-entry" : "b-approach"}">${esc(isEnter ? "ENTER" : d.verdict)}</span>
        </div>
        <div class="muted" style="margin-top:3px;">${esc((d.reasons || [])[0] || "")}</div>
      </div>
      <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
        ${symBtns}
        ${presetBtns}
        <button type="button" class="ghost sm" data-action="quote-strategy-chain" data-kind="jade_lizard">Live IBKR Chain</button>
        <button type="button" class="${isEnter ? "success" : "ghost"} sm" data-action="open-manual-fill" data-kind="jade_lizard">Log Trade</button>
        <button type="button" class="ghost sm" data-action="close-strategy-detail">Close</button>
      </div>
    </div>

    ${renderJadeLizardPayoffSvg(d)}

    <div class="sb-metrics-row">
      <div class="sb-metric"><span class="k">Spot / SMA200</span><span class="v mono">${esc(reg.spot)} / ${esc(reg.sma200 ?? "—")}</span></div>
      <div class="sb-metric"><span class="k">ATM IV / VRP ${tip("vrp")}</span><span class="v mono">${esc(reg.atm_iv_pct)}% (${Number(reg.vrp_pts) >= 0 ? "+" : ""}${esc(reg.vrp_pts)} pts)</span></div>
      <div class="sb-metric"><span class="k">Zero Upside Risk ${tip("upside_risk")}</span><span class="v mono" style="color:${tk.no_upside_risk ? "var(--green)" : "var(--red)"};">${tk.no_upside_risk ? "PASS ✓" : "FAIL ✗"}</span></div>
      <div class="sb-metric"><span class="k">Credit / BPR</span><span class="v mono">${esc(fmtUsd(tk.total_credit_usd))} / ${esc(fmtUsd(tk.total_bpr_usd))}</span></div>
      <div class="sb-metric"><span class="k">TP 50% / Fee Drag</span><span class="v mono">${esc(fmtUsd(tk.total_tp_usd))} (${esc(tk.fee_drag_pct)}%)</span></div>
    </div>

    <div class="ticket" style="margin-top:10px;">${esc(ticketStr)}</div>
    <div id="sbLiveChainHost" data-kind="jade_lizard" data-chain-sig="${esc(`${d.symbol || ""}:${d.preset || ""}:${tk.expiry || ""}`)}" aria-live="polite"></div>
    ${cmpHtml}`;
}

function renderVixCurlDetailHtml(card) {
  const d = card.details || {};
  if (d.error || !d.b1) {
    return `
      <div class="sb-detail-head">
        <div>
          <h3>VIX Panic Curl — Crisis Handover</h3>
          <div class="muted">${esc(d.error || "Click Sync All 6 to check ^VIX panic curl.")}</div>
        </div>
        <button type="button" class="ghost sm" data-action="close-strategy-detail">Close</button>
      </div>`;
  }
  const b1 = d.b1 || {};
  const b2 = d.b2 || {};
  const bearBadge = d.is_prolonged_bear
    ? `<span class="badge b-approach" title="SPY >= ${esc(d.prolonged_bear_threshold ?? 63)} sessions off 126d high: B1 reduced to 0.5x BPR, B2 MES skipped">PROLONGED BEAR (${esc(d.days_since_126d_high ?? 0)}d off hi)</span>`
    : `<span class="badge b-neutral" title="SPY ${esc(d.days_since_126d_high ?? 0)} sessions off 126d high (< ${esc(d.prolonged_bear_threshold ?? 63)}d): full acute-panic sizing">ACUTE PANIC OK (${esc(d.days_since_126d_high ?? 0)}d off hi)</span>`;
  return `
    <div class="sb-detail-head">
      <div>
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <h3>VIX Panic Curl ${tip("vix_curl")} &middot; High-Vol Crisis Handover</h3>
          <span class="badge ${toneBadgeClass(card.tone)}">${esc(cardBadgeText(card))}</span>
          ${bearBadge}
        </div>
        <div class="muted" style="margin-top:3px;">
          As of ${esc(d.as_of)} &middot; SPY <b>${esc(d.spy_close)}</b> &middot;
          ^VIX <b>${esc(d.vix_close)}</b> (5d Peak <b>${esc(d.vix_5d_peak)}</b>, Curl <b>-${esc(d.vix_curl_drop_pct)}%</b>, Threshold &gt;= ${esc(d.vix_threshold)})
        </div>
      </div>
      <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
        <button type="button" class="ghost sm" data-action="quote-strategy-chain" data-kind="vix_curl_b1">Live B1 Chain</button>
        <button type="button" class="${String(b1.status || "").startsWith("ENTER") ? "success" : "ghost"} sm" data-action="open-manual-fill" data-kind="vix_curl_b1">Log B1 (XSP)</button>
        <button type="button" class="${String(b2.status || "").startsWith("ENTER") ? "success" : "ghost"} sm" data-action="open-manual-fill" data-kind="vix_curl_b2">Log B2 (MES)</button>
        <button type="button" class="ghost sm" data-action="close-strategy-detail">Close</button>
      </div>
    </div>

    ${renderVixCurlSvg(d)}

    <div class="sb-vix-grid">
      <div class="sb-cmp-box">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <strong>Option B1 &middot; XSP 30-DTE Put Spread</strong>
          <span class="badge ${String(b1.status || "").startsWith("ENTER") ? "b-entry" : "b-neutral"}">${esc(b1.status)}</span>
        </div>
        <div class="muted" style="margin-top:6px;font-size:12px;">${esc(b1.action_note || b1.note || "")}</div>
      </div>
      <div class="sb-cmp-box">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <strong>Option B2 &middot; 1x MES Relief Bounce</strong>
          <span class="badge ${String(b2.status || "").startsWith("ENTER") ? "b-entry" : "b-neutral"}">${esc(b2.status)}</span>
        </div>
        <div class="muted" style="margin-top:6px;font-size:12px;">${esc(b2.action_note || b2.note || "")}</div>
      </div>
    </div>
    <div id="sbLiveChainHost" data-kind="vix_curl_b1" data-chain-sig="${esc(`${b1.symbol || "XSP"}:${b1.expiry || ""}:${b1.k_short || ""}`)}" aria-live="polite"></div>`;
}

export function renderStrategyBoardView({
  board,
  selectedDetailId,
  activeSleeveFilter,
  jdbFeed = null,
}) {
  const playbookHost = document.getElementById("strategyPlaybookHost");
  const gridHost = document.getElementById("strategyBoardGrid");
  const detailHost = document.getElementById("strategyDetailHost");
  if (!playbookHost || !gridHost || !detailHost) return;

  if (!board || !Array.isArray(board.cards) || !board.cards.length) {
    playbookHost.innerHTML = "";
    gridHost.innerHTML = "";
    detailHost.innerHTML = "";
    return;
  }

  const stepsHtml = (board.playbook_steps || []).map(st => `
    <button type="button" class="playbook-chip ${st.priority === "high" ? "high" : ""}"
            data-action="select-strategy-card" data-id="${esc(st.kind)}"
            title="${esc(st.detail)}">
      ${esc(st.label)}
    </button>`).join("");

  // Optional @JDB_trading Feed bridge chip when aligned or conflicting posts exist
  const feedRows = (jdbFeed && Array.isArray(jdbFeed.ticker_summary)) ? jdbFeed.ticker_summary : [];
  const alignedCnt = feedRows.filter(r => r.verdict === "ALIGNED").length;
  const conflictCnt = feedRows.filter(r => r.verdict === "CONFLICT").length;
  let feedChipHtml = "";
  if (alignedCnt > 0 || conflictCnt > 0) {
    const parts = [];
    if (alignedCnt > 0) parts.push(`${alignedCnt} aligned`);
    if (conflictCnt > 0) parts.push(`${conflictCnt} conflict`);
    feedChipHtml = `
      <button type="button" class="playbook-chip ${conflictCnt > 0 ? "high" : ""}"
              data-action="switch-tab" data-tab="explore" data-sub="jdbfeed"
              title="Open @JDB_trading Feed vs. Engine comparisons in Explore">
        @JDB Feed: ${esc(parts.join(" · "))} &rarr;
      </button>`;
  }

  const quietCues = [];
  if (Number(board.action_count || 0) === 0) {
    const haaC = board.cards.find(c => c.id === "haa");
    const haaDays = haaC && haaC.details ? haaC.details.days_to_rebalance : null;
    if (haaDays != null && Number.isFinite(Number(haaDays))) quietCues.push(`HAA rebalance in ${haaDays}d`);
    const tfC = board.cards.find(c => c.id === "timeflies" && c.status !== "INACTIVE" && c.status !== "UNDERFUNDED");
    if (tfC) quietCues.push("TimeFlies Thu 19:30 CET");
  }
  const quietCueHtml = quietCues.length
    ? `<span class="muted" style="font-size:11.5px;">&middot; Next: ${esc(quietCues.join(" · "))}</span>`
    : "";

  playbookHost.innerHTML = `
    <div class="playbook-bar">
      <div class="playbook-left">
        <span class="playbook-kicker">PLAYBOOK</span>
        <span class="playbook-headline">${esc(board.playbook_headline || "All 6 strategies assessed")}</span>
        ${quietCueHtml}
      </div>
      <div class="playbook-right">
        ${stepsHtml}
        ${feedChipHtml}
        <button type="button" class="ghost sm" data-action="sync-all-strategies" title="Refresh all 6 strategies now">Sync All 6</button>
      </div>
    </div>`;

  gridHost.innerHTML = board.cards.map(c => {
    const isSelected = (c.detail_kind === "filter" && activeSleeveFilter === c.id)
      || (c.detail_kind !== "filter" && selectedDetailId === c.id);
    const isDim = c.status === "INACTIVE" || c.status === "UNDERFUNDED";
    const armedCnt = Number((c.details && c.details.armed) || 0);
    const tfSigKey = c.id === "timeflies" && c.details && c.details.signal_key ? String(c.details.signal_key) : "";
    const canJumpExplore = c.detail_kind === "filter" && !c.action_needed && armedCnt > 0;
    const actionLink = tfSigKey
      ? `<button type="button" class="sc-jump-link" data-action="open-viz-card" data-key="${encodeURIComponent(tfSigKey)}">Payoff &rarr;</button>`
      : (canJumpExplore
        ? `<button type="button" class="sc-jump-link" data-action="jump-explore-sleeve" data-sleeve="${esc(c.id)}">Explore ${esc(armedCnt)} armed &rarr;</button>`
        : `<span class="sc-hint">${esc(
            c.detail_kind === "filter"
              ? (activeSleeveFilter === c.id ? "Filtered" : "Filter")
              : (selectedDetailId === c.id ? "Hide" : "Details")
          )}</span>`);
    const cardTip = [c.cadence, c.headline, c.subline].filter(Boolean).join(" · ");
    return `
      <article class="strategy-card tone-${esc(c.tone || "muted")} ${isSelected ? "selected" : ""} ${c.action_needed ? "action-hot" : ""} ${isDim ? "is-dim" : ""}" title="${esc(cardTip)}">
        <div class="sc-body" role="button" tabindex="0" aria-pressed="${isSelected ? "true" : "false"}"
             data-action="select-strategy-card" data-id="${esc(c.id)}">
          <div class="sc-top">
            <div class="sc-name">${esc(c.name)}</div>
            <span class="badge ${toneBadgeClass(c.tone)}">${esc(cardBadgeText(c))}</span>
          </div>
          <div class="sc-headline">${esc(c.headline)}</div>
        </div>
        <div class="sc-foot">
          <span class="sc-subline" title="${esc(c.subline || "")}">${esc(c.subline)}</span>
          ${actionLink}
        </div>
      </article>`;
  }).join("");

  const detailCard = selectedDetailId
    ? board.cards.find(c => c.id === selectedDetailId && c.detail_kind !== "filter")
    : null;

  if (!detailCard) {
    detailHost.innerHTML = "";
    detailHost.style.display = "none";
    return;
  }

  detailHost.style.display = "";
  if (detailCard.detail_kind === "haa") {
    detailHost.innerHTML = `<div class="strategy-detail-panel">${renderHaaDetailHtml(detailCard, board.settings)}</div>`;
  } else if (detailCard.detail_kind === "jade_lizard") {
    detailHost.innerHTML = `<div class="strategy-detail-panel">${renderJadeLizardDetailHtml(detailCard, board.settings)}</div>`;
    wireJadeLizardCrosshair(detailHost, detailCard.details);
  } else if (detailCard.detail_kind === "vix_curl") {
    detailHost.innerHTML = `<div class="strategy-detail-panel">${renderVixCurlDetailHtml(detailCard)}</div>`;
    wireVixCurlCrosshair(detailHost, detailCard.details);
  } else {
    detailHost.innerHTML = "";
    detailHost.style.display = "none";
  }
}

function wireJadeLizardCrosshair(host, details) {
  const svgEl = typeof host.querySelector === "function" ? host.querySelector(".sb-jl-svg") : null;
  if (!svgEl || typeof svgEl.addEventListener !== "function") return;
  const d = details || {}, tk = d.ticket || {};
  const lp = Number(tk.k_long_put), sp = Number(tk.k_short_put), sc = Number(tk.k_short_call), lc = Number(tk.k_long_call);
  const lots = Math.max(1, Number(tk.lots || 1)), credit = Number(tk.total_credit_usd || 0);
  if (![lp, sp, sc, lc].every(Number.isFinite) || lc <= lp) return;
  const padPts = Math.max(4, (lc - lp) * 0.25), minX = lp - padPts, maxX = lc + padPts;
  const payoffAt = (px) => credit - (Math.max(0, sp - px) - Math.max(0, lp - px)) * 100 * lots - (Math.max(0, px - sc) - Math.max(0, px - lc)) * 100 * lots;
  const pnls = [minX, lp, sp, sc, lc, maxX].map(payoffAt);
  const maxPnl = Math.max(credit * 1.25, ...pnls, 50), minPnl = Math.min(...pnls, -50), spanY = Math.max(1, maxPnl - minPnl);
  const W = 680, H = 195, mL = 58, mR = 24, mT = 24, mB = 34, pW = W - mL - mR, pH = H - mT - mB;
  const g = svgEl.querySelector(".sb-xhair"), lv = svgEl.querySelector(".sb-xv"), dot = svgEl.querySelector(".sb-xdot"), txt = svgEl.querySelector(".sb-xtxt");
  svgEl.addEventListener("mousemove", (ev) => {
    const rect = svgEl.getBoundingClientRect();
    if (!rect.width || !g) return;
    const sx = ((ev.clientX - rect.left) / rect.width) * W;
    const frac = Math.max(0, Math.min(1, (sx - mL) / pW));
    const px = minX + frac * (maxX - minX), pnl = payoffAt(px);
    const cx = (mL + frac * pW).toFixed(1), cy = (mT + ((maxPnl - pnl) / spanY) * pH).toFixed(1);
    g.style.display = "";
    lv.setAttribute("x1", cx); lv.setAttribute("x2", cx);
    dot.setAttribute("cx", cx); dot.setAttribute("cy", cy);
    dot.setAttribute("fill", pnl >= 0 ? "#7c9882" : "#b37e76");
    txt.textContent = `At ${px.toFixed(1)}: ${pnl >= 0 ? "+" : ""}${fmtUsd(Math.round(pnl))} exp`;
  });
  svgEl.addEventListener("mouseleave", () => { if (g) g.style.display = "none"; });
}

function wireVixCurlCrosshair(host, details) {
  const svgEl = typeof host.querySelector === "function" ? host.querySelector(".sb-vix-svg") : null;
  const hist = details && Array.isArray(details.vix_history) ? details.vix_history : [];
  if (!svgEl || typeof svgEl.addEventListener !== "function" || hist.length < 2) return;
  const vals = hist.map(p => Number(p.close)).filter(Number.isFinite);
  const thresh = Number(details.vix_threshold || 25), peak5 = Number(details.vix_5d_peak || 0);
  const minY = Math.max(8, Math.min(...vals, thresh - 6) - 1.5), maxY = Math.max(...vals, thresh + 2, peak5 + 1.5);
  const spanY = Math.max(1, maxY - minY), W = 680, H = 175, mL = 44, mR = 24, mT = 22, mB = 28, pW = W - mL - mR, pH = H - mT - mB;
  const g = svgEl.querySelector(".sb-xhair"), lv = svgEl.querySelector(".sb-xv"), dot = svgEl.querySelector(".sb-xdot"), txt = svgEl.querySelector(".sb-xtxt");
  svgEl.addEventListener("mousemove", (ev) => {
    const rect = svgEl.getBoundingClientRect();
    if (!rect.width || !g) return;
    const sx = ((ev.clientX - rect.left) / rect.width) * W;
    const frac = Math.max(0, Math.min(1, (sx - mL) / pW));
    const idx = Math.round(frac * (hist.length - 1)), pt = hist[idx];
    if (!pt) return;
    const cx = (mL + (idx / (hist.length - 1)) * pW).toFixed(1);
    const cy = (mT + ((maxY - Number(pt.close)) / spanY) * pH).toFixed(1);
    g.style.display = "";
    lv.setAttribute("x1", cx); lv.setAttribute("x2", cx);
    dot.setAttribute("cx", cx); dot.setAttribute("cy", cy);
    txt.textContent = `${pt.date} · VIX ${Number(pt.close).toFixed(2)}`;
  });
  svgEl.addEventListener("mouseleave", () => { if (g) g.style.display = "none"; });
}
