/**
 * SVG Chart & Payoff Visualizers (Mini-Card Track, Equity Curve, JDB Candlestick, TimeFlies Tent).
 * Pure ES module — zero inline handlers, zero third-party deps.
 */

import { cleanCopy, esc, fmtUsd, humanSetup, humanState, humanTf } from "./formatters.js";

export function renderCardMiniViz(s) {
  const sim = s.simulated_pnl || {};
  const mr = s.max_return || {};
  const viz = sim.viz || {};
  const hasSim = sim.available && sim.sim_pnl_usd != null;
  const simCol = !hasSim ? "var(--muted)" : (sim.sim_pnl_usd >= 0 ? "var(--green)" : "var(--red)");
  const simEst = sim.is_estimate ? " <span class='muted'>(Est.)</span>" : "";
  const simHeader = `
    <div style="display:flex;justify-content:space-between;align-items:center;font-size:11.5px;margin-bottom:6px;gap:6px;flex-wrap:wrap;">
      <div><span class="muted">Sim PnL (Entry <b class="num" style="color:var(--text);">${esc(s.trigger_price)}</b> &rarr; Live <b class="num" style="color:${simCol};">${esc(s.last_price)}</b>):</span> <b class="num" style="color:${simCol};">${esc(sim.label || "—")}</b>${simEst}</div>
      <span class="muted" style="font-size:10.5px;color:var(--text-secondary);">Expand chart &nearr;</span>
    </div>`;

  let svg = "";
  const W = 380, H = 58, L = 14, R = 366, span = R - L;
  if (viz.kind === "timeflies_tent") {
    const loPct = Number.isFinite(Number(viz.lo_be_pos_pct)) ? Number(viz.lo_be_pos_pct) : 18;
    const hiPct = Number.isFinite(Number(viz.hi_be_pos_pct)) ? Number(viz.hi_be_pos_pct) : 82;
    const spPct = Number.isFinite(Number(viz.spot_pos_pct)) ? Number(viz.spot_pos_pct) : 50;
    const xLo = L + (loPct / 100) * span;
    const xHi = L + (hiPct / 100) * span;
    const xMid = (xLo + xHi) / 2;
    const xSpot = L + (spPct / 100) * span;
    const yZero = 36, yPeak = 12, yLoss = 50;
    const tpPct = mr.return_on_bp_pct != null ? mr.return_on_bp_pct : 10;
    svg = `
      <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;" aria-hidden="true">
        <line x1="${L}" y1="${yZero}" x2="${R}" y2="${yZero}" stroke="#3e3933" stroke-dasharray="3,3" stroke-width="1"/>
        <polygon points="${xLo},${yZero} ${xMid},${yPeak} ${xHi},${yZero}" fill="rgba(124,152,130,0.14)" stroke="#7c9882" stroke-width="1.6"/>
        <line x1="${L}" y1="${yLoss}" x2="${xLo}" y2="${yZero}" stroke="#b37e76" stroke-width="1.5"/>
        <line x1="${xHi}" y1="${yZero}" x2="${R}" y2="${yLoss}" stroke="#b37e76" stroke-width="1.5"/>
        <line x1="${xSpot}" y1="8" x2="${xSpot}" y2="52" stroke="${viz.inside_tent ? "#d5cdc0" : "#b37e76"}" stroke-width="1.5" stroke-dasharray="2,2"/>
        <circle cx="${xSpot}" cy="${viz.inside_tent ? 22 : 44}" r="4" fill="${viz.inside_tent ? "#d5cdc0" : "#b37e76"}" stroke="#1a1816" stroke-width="1.5"/>
        <text x="${xLo}" y="55" fill="#918a80" font-size="9" text-anchor="middle">BE ${esc(s.stop_price)}</text>
        <text x="${xMid}" y="9" fill="#7c9882" font-size="9" text-anchor="middle">+${esc(tpPct)}% TP</text>
        <text x="${xHi}" y="55" fill="#918a80" font-size="9" text-anchor="middle">BE ${esc(s.target_price)}</text>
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
    const fillCol = xLive >= xEntry ? "rgba(124,152,130,0.42)" : "rgba(179,126,118,0.42)";
    const dotCol = xLive >= xEntry ? "#7c9882" : "#b37e76";
    const entryAnchor = xEntry < 78 ? "start" : "middle";
    const entryTextX = xEntry < 78 ? Math.max(L, xEntry - 2) : xEntry;
    const showK1Text = xK1 != null && (xK1 - entryTextX) > 68 && (R - xK1) > 40;
    const showLiveBottom = xLive > 125 && xLive < 245;
    svg = `
      <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;" aria-hidden="true">
        <rect x="${xStop}" y="${yBar}" width="${Math.max(2, xEntry - xStop)}" height="${bh}" rx="3" fill="rgba(179,126,118,0.15)" stroke="rgba(179,126,118,0.30)" stroke-width="1"/>
        <rect x="${xEntry}" y="${yBar}" width="${Math.max(2, xTarget - xEntry)}" height="${bh}" rx="3" fill="rgba(124,152,130,0.13)" stroke="rgba(124,152,130,0.28)" stroke-width="1"/>
        <rect x="${fillX}" y="${yBar}" width="${fillW}" height="${bh}" rx="2" fill="${fillCol}"/>
        ${xK1 ? `<line x1="${xK1}" y1="${yBar - 4}" x2="${xK1}" y2="${yBar + bh + 4}" stroke="#b89964" stroke-width="1.2" stroke-dasharray="2,2"/>${showK1Text ? `<text x="${xK1}" y="12" fill="#b89964" font-size="8.5" text-anchor="middle">K1</text>` : ""}` : ""}
        <line x1="${xEntry}" y1="${yBar - 5}" x2="${xEntry}" y2="${yBar + bh + 5}" stroke="#d5cdc0" stroke-width="1.6"/>
        <circle cx="${xLive}" cy="${yBar + bh / 2}" r="4.5" fill="${dotCol}" stroke="#1a1816" stroke-width="1.5"/>
        <text x="${xStop}" y="52" fill="#b37e76" font-size="9" text-anchor="start">SL ${esc(s.stop_price)} (-1R)</text>
        <text x="${entryTextX}" y="12" fill="#c0b9ae" font-size="9" text-anchor="${entryAnchor}">Entry ${esc(s.trigger_price)}</text>
        ${showLiveBottom ? `<text x="${xLive}" y="52" fill="${dotCol}" font-size="9" text-anchor="middle">Live ${esc(s.last_price)}</text>` : ""}
        <text x="${xTarget}" y="52" fill="#7c9882" font-size="9" text-anchor="end">Tgt ${esc(s.target_price)} (+${esc(mr.return_on_bp_pct ?? 0)}%)</text>
      </svg>`;
  }
  return `
    <div class="mini-viz-box" data-action="open-viz" data-key="${encodeURIComponent(s.signal_key)}" role="button" tabindex="0" title="Click to open full candlestick / payoff visualizer">
      ${simHeader}
      ${svg}
    </div>`;
}

let activeJournalCurveRange = "all";

export function renderJournalCurve(curve, opts = {}) {
  const host = document.getElementById("journalCurveHost");
  const isNav = String(opts.source || "") === "ibkr_nav";
  const brokerConfigured = Boolean(opts.brokerConfigured);
  const summary = (opts.summary && typeof opts.summary === "object") ? opts.summary : null;
  if (!curve || curve.length < 2) {
    const emptyMsg = brokerConfigured
      ? "Sync IBKR Flex to plot your real daily account equity (NLV), or close a live trade to plot realized P&L."
      : "Close at least 1 live trade to plot your cumulative realized P&L curve.";
    host.innerHTML = `<div class="muted" style="padding:56px 20px;text-align:center;">${esc(emptyMsg)}</div>`;
    return;
  }
  const ytdSum = (isNav && summary && summary.ytd && typeof summary.ytd === "object") ? summary.ytd : null;
  const canToggleYtd = Boolean(ytdSum && ytdSum.from_date);
  const viewRange = (canToggleYtd && activeJournalCurveRange === "ytd") ? "ytd" : "all";
  let plotCurve = curve;
  if (viewRange === "ytd" && ytdSum && ytdSum.from_date) {
    const sliced = curve.filter(p => String(p.date || "") >= String(ytdSum.from_date));
    if (sliced.length >= 2) {
      const hasDeps = sliced.every(p => p.deposited_usd != null && Number.isFinite(Number(p.deposited_usd)));
      if (hasDeps) {
        let basis = Number(sliced[0].equity) || 0;
        plotCurve = sliced.map((p, idx) => {
          if (idx > 0) basis = Number((basis + (Number(p.deposit_usd) || 0)).toFixed(2));
          return { ...p, deposited_usd: basis };
        });
      } else {
        plotCurve = sliced;
      }
    }
  }
  const activeSummary = (viewRange === "ytd" && ytdSum) ? ytdSum : summary;

  const W = 580, H = 208, padL = 66, padR = 18, padT = 14, padB = 24;
  const eqs = plotCurve.map(p => Number(p.equity)).filter(Number.isFinite);
  if (eqs.length < 2) {
    host.innerHTML = `<div class="muted" style="padding:56px 20px;text-align:center;">Not enough valid equity points to plot.</div>`;
    return;
  }
  const depSeries = isNav && plotCurve.every(p => p.deposited_usd != null && Number.isFinite(Number(p.deposited_usd)))
    ? plotCurve.map(p => Number(p.deposited_usd))
    : null;
  const firstEq = eqs[0], lastEq = eqs[eqs.length - 1];
  const deltaEq = lastEq - firstEq;
  const hasDepSummary = Boolean(isNav && activeSummary && activeSummary.has_deposit_data);
  const valChgUsd = hasDepSummary ? Number(activeSummary.value_change_usd || 0) : deltaEq;
  const allVals = depSeries ? [...eqs, ...depSeries] : eqs;
  const rawMin = Math.min(...allVals, isNav ? firstEq : 0);
  const rawMax = Math.max(...allVals, isNav ? firstEq : 0);
  const pad = Math.max(5, Math.abs(rawMax - rawMin) * 0.12, Math.abs(rawMax) * 0.004);
  const yMin = rawMin - pad, yMax = rawMax + pad;
  const xOf = (i) => padL + (i / Math.max(1, plotCurve.length - 1)) * (W - padL - padR);
  const yOf = (v) => padT + ((yMax - v) / Math.max(1e-6, yMax - yMin)) * (H - padT - padB);
  const pts = plotCurve.map((p, i) => `${xOf(i).toFixed(1)},${yOf(Number(p.equity) || 0).toFixed(1)}`).join(" ");
  const up = valChgUsd >= 0;
  const col = up ? "#7c9882" : "#b37e76";
  const fillCol = up ? "rgba(124,152,130,0.11)" : "rgba(179,126,118,0.11)";
  const baseY = H - padB;
  const areaPts = `${xOf(0).toFixed(1)},${baseY} ${pts} ${xOf(plotCurve.length - 1).toFixed(1)},${baseY}`;

  const lastPt = plotCurve[plotCurve.length - 1] || {};
  const titleTxt = isNav ? "Real IBKR Account Equity (NLV)" : "Cumulative Realized Trade P&L";
  const srcBadge = isNav
    ? `<span class="badge b-entry">REAL IBKR NLV</span>`
    : `<span class="badge b-neutral">REALIZED P&amp;L</span>`;
  const rangeToggleHtml = canToggleYtd
    ? `<span style="display:inline-flex;gap:3px;margin-left:4px;">
        <button type="button" class="${viewRange === "ytd" ? "primary" : "ghost"} sm" data-eq-range="ytd" style="padding:1px 7px;font-size:10.5px;">YTD ${esc(ytdSum.year)}</button>
        <button type="button" class="${viewRange === "all" ? "primary" : "ghost"} sm" data-eq-range="all" style="padding:1px 7px;font-size:10.5px;">All</button>
      </span>`
    : "";
  const baseCcy = String((activeSummary && activeSummary.base_currency) || lastPt.base_currency || "USD").toUpperCase();
  const fmtBase = (v) => {
    const n = Math.round(Number(v) || 0);
    return `${n.toLocaleString("en-US")} ${baseCcy}`;
  };
  const fmtSignedUsd = (v) => `${Number(v) >= 0 ? "+" : ""}${fmtUsd(Math.round(Number(v) || 0))}`;
  const fmtSignedBase = (v) => {
    const n = Math.round(Number(v) || 0);
    return `${n >= 0 ? "+" : ""}${n.toLocaleString("en-US")} ${baseCcy}`;
  };
  const baseSub = isNav && baseCcy !== "USD" && lastPt.equity_base
    ? ` &middot; ${esc(fmtBase(lastPt.equity_base))}`
    : "";
  const summaryRight = isNav
    ? `<span class="mono" style="font-size:11.5px;color:var(--text-secondary);">${esc(fmtUsd(Math.round(firstEq)))} &rarr; <b style="color:var(--text);">${esc(fmtUsd(Math.round(lastEq)))}</b>${baseSub}</span>`
    : `<span class="mono" style="font-size:11.5px;color:var(--text-secondary);">Net <b style="color:${up ? "var(--green)" : "var(--red)"};">${esc(fmtSignedUsd(lastEq))}</b>${brokerConfigured ? " &middot; Sync Flex for daily NLV" : ""}</span>`;
  const headerHtml = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;padding:0 2px;">
      <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
        <strong style="font-size:12px;color:var(--text);">${esc(titleTxt)}</strong>
        ${srcBadge}${rangeToggleHtml}
      </div>
      ${summaryRight}
    </div>`;

  const fmtStripRow = (lbl, s, showLegend) => {
    const depUsd = Number(s.net_deposits_usd || 0);
    const depBase = Number(s.net_deposits_base || 0);
    const vcUsd = Number(s.value_change_usd || 0);
    const vcBase = Number(s.value_change_base || 0);
    const vcPct = s.value_change_pct != null ? ` (${Number(s.value_change_pct) >= 0 ? "+" : ""}${s.value_change_pct}%)` : "";
    const vcCol = vcUsd >= 0 ? "var(--green)" : "var(--red)";
    const depSub = baseCcy !== "USD" ? ` <span class="muted">(${esc(fmtSignedBase(depBase))})</span>` : "";
    const vcSub = baseCcy !== "USD" ? ` <span class="muted">(${esc(fmtSignedBase(vcBase))})</span>` : "";
    const legHtml = showLegend && depSeries
      ? `<span class="muted" style="margin-left:auto;font-size:10.5px;"><span style="color:${col};">&#9473;</span> NLV &nbsp;<span style="color:#918a80;">&#9476;</span> Deposited</span>`
      : "";
    return `
      <div style="display:flex;align-items:center;gap:6px 10px;flex-wrap:wrap;">
        ${lbl ? `<span class="badge b-neutral mono" style="font-size:10px;padding:1px 6px;">${esc(lbl)}</span>` : ""}
        <span class="mono"><span class="muted">Start</span> <b>${esc(fmtUsd(Math.round(Number(s.starting_usd || firstEq))))}</b></span>
        <span class="muted">&middot;</span>
        <span class="mono"><span class="muted">Deposits</span> <b style="color:var(--text);">${esc(fmtSignedUsd(depUsd))}</b>${depSub}</span>
        <span class="muted">&middot;</span>
        <span class="mono"><span class="muted">Value Change</span> <b style="color:${vcCol};">${esc(fmtSignedUsd(vcUsd))}${esc(vcPct)}</b>${vcSub}</span>
        ${legHtml}
      </div>`;
  };

  let breakdownHtml = "";
  if (hasDepSummary) {
    const showSecondaryYtd = Boolean(viewRange === "all" && ytdSum && ytdSum.has_deposit_data);
    const primaryLbl = viewRange === "ytd" ? `YTD ${ytdSum.year}` : (showSecondaryYtd ? "Period" : "");
    const ytdRowHtml = showSecondaryYtd
      ? `<div style="border-top:1px solid var(--border);margin-top:4px;padding-top:4px;">${fmtStripRow(`YTD ${ytdSum.year}`, ytdSum, false)}</div>`
      : "";
    breakdownHtml = `
      <div style="margin-bottom:6px;padding:5px 8px;border:1px solid var(--border);border-radius:6px;background:var(--bg-subtle);font-size:11px;">
        ${fmtStripRow(primaryLbl, activeSummary, true)}
        ${ytdRowHtml}
      </div>`;
  } else if (isNav) {
    breakdownHtml = `<div class="muted" style="font-size:11px;margin-bottom:6px;padding:0 2px;">Includes cash deposits — enable <b>Change in NAV (Deposits &amp; Withdrawals)</b> or <b>Cash Transactions</b> in IBKR Flex and re-sync to split Deposits vs. Value Change.</div>`;
  }

  const fmtPointVal = (p) => {
    const v = Number(p.equity) || 0;
    if (isNav) {
      const bStr = p.base_currency && p.base_currency !== "USD" && p.equity_base
        ? ` (${Math.round(Number(p.equity_base)).toLocaleString("en-US")} ${p.base_currency})`
        : "";
      return `${fmtUsd(Math.round(v))}${bStr}`;
    }
    return `${v >= 0 ? "+" : ""}${fmtUsd(Math.round(v))}`;
  };

  let svg = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="${esc(titleTxt)}">`;
  for (let k = 0; k <= 4; k++) {
    const v = yMin + (yMax - yMin) * (k / 4), y = yOf(v);
    svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#2b2723" stroke-width="1"/>`;
    const lbl = isNav ? fmtUsd(Math.round(v)) : `${v >= 0 ? "+" : ""}${fmtUsd(Math.round(v))}`;
    svg += `<text x="${padL - 8}" y="${y + 4}" text-anchor="end" fill="#918a80" font-size="10" font-family="monospace">${esc(lbl)}</text>`;
  }
  if (!isNav && yMin < 0 && yMax > 0) {
    const y0 = yOf(0);
    svg += `<line x1="${padL}" y1="${y0}" x2="${W - padR}" y2="${y0}" stroke="#575047" stroke-width="1" stroke-dasharray="4,3"/>`;
  }
  svg += `<polygon points="${areaPts}" fill="${fillCol}"/>`;
  if (depSeries) {
    const depPts = depSeries.map((v, i) => `${xOf(i).toFixed(1)},${yOf(v).toFixed(1)}`).join(" ");
    svg += `<polyline fill="none" stroke="#918a80" stroke-width="1.5" stroke-dasharray="4,3" points="${depPts}"/>`;
  }
  svg += `<polyline fill="none" stroke="${col}" stroke-width="2.2" points="${pts}"/>`;
  if (plotCurve.length <= 40) {
    plotCurve.forEach((p, i) => {
      const dStr = p.pnl ? `${p.pnl >= 0 ? "+" : ""}$${p.pnl}` : "";
      svg += `<circle cx="${xOf(i)}" cy="${yOf(p.equity)}" r="3.2" fill="${col}" stroke="#151412" stroke-width="1.2"><title>${esc(p.date)} ${esc(p.symbol)}: ${esc(fmtPointVal(p))}${dStr ? ` (${esc(dStr)})` : ""}</title></circle>`;
    });
  }
  svg += `<g class="eq-xhair" style="display:none;pointer-events:none;">
    <line class="eq-xv" x1="0" y1="${padT}" x2="0" y2="${baseY}" stroke="#918a80" stroke-width="1" stroke-dasharray="3,3"/>
    <circle class="eq-xdot" cx="0" cy="0" r="4.5" fill="${col}" stroke="#151412" stroke-width="1.8"/>
    <rect class="eq-xbg" x="${padL + 6}" y="${padT + 2}" width="330" height="19" rx="4" fill="#25221e" stroke="#443e37" stroke-width="1"/>
    <text class="eq-xtxt" x="${padL + 12}" y="${padT + 15}" fill="#e5e0d7" font-size="10" font-family="ui-monospace,Consolas,monospace"></text>
  </g>`;
  svg += `</svg>`;
  host.innerHTML = `${headerHtml}${breakdownHtml}${svg}`;
  if (typeof host.querySelectorAll === "function") {
    host.querySelectorAll("[data-eq-range]").forEach((btn) => {
      if (typeof btn.addEventListener === "function") {
        btn.addEventListener("click", () => {
          activeJournalCurveRange = btn.dataset.eqRange === "ytd" ? "ytd" : "all";
          renderJournalCurve(curve, opts);
        });
      }
    });
  }
  const svgEl = typeof host.querySelector === "function" ? host.querySelector("svg") : null;
  if (svgEl && typeof svgEl.addEventListener === "function") {
    const g = svgEl.querySelector(".eq-xhair");
    const lv = svgEl.querySelector(".eq-xv");
    const dot = svgEl.querySelector(".eq-xdot");
    const txt = svgEl.querySelector(".eq-xtxt");
    svgEl.addEventListener("mousemove", (ev) => {
      const rect = svgEl.getBoundingClientRect();
      if (!rect.width || !g) return;
      const sx = ((ev.clientX - rect.left) / rect.width) * W;
      const frac = Math.max(0, Math.min(1, (sx - padL) / Math.max(1, W - padL - padR)));
      const idx = Math.round(frac * (plotCurve.length - 1));
      const p = plotCurve[idx];
      if (!p) return;
      const cx = xOf(idx).toFixed(1), cy = yOf(Number(p.equity) || 0).toFixed(1);
      g.style.display = "";
      lv.setAttribute("x1", cx); lv.setAttribute("x2", cx);
      dot.setAttribute("cx", cx); dot.setAttribute("cy", cy);
      if (isNav && p.deposited_usd != null) {
        const gain = Number(p.equity) - Number(p.deposited_usd);
        txt.textContent = `${p.date} · NLV ${fmtUsd(Math.round(p.equity))} · Basis ${fmtUsd(Math.round(p.deposited_usd))} · Gain ${fmtSignedUsd(gain)}`;
      } else {
        const pnlStr = p.pnl ? ` (${p.pnl >= 0 ? "+" : ""}${fmtUsd(Math.round(p.pnl))})` : "";
        txt.textContent = `${p.date} ${isNav ? "" : p.symbol + " "}· ${fmtPointVal(p)}${pnlStr}`.trim();
      }
    });
    svgEl.addEventListener("mouseleave", () => { if (g) g.style.display = "none"; });
  }
}

export function renderJdbChart(c, { onContext = null, onApplyPreset = null } = {}) {
  if (onContext) onContext(c);
  const lv = c.levels || {}, mt = c.metrics || {}, bars = c.bars || [];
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
      <button type="button" class="sm" style="border-color:${s.fits_1r ? "var(--green-border)" : "var(--border-strong)"}" data-action="apply-spread-preset" data-idx="${idx}">
        ${esc(s.tier_label)}: <b>${esc(s.legs)}</b> (Est $${esc(s.est_debit)}, ${esc(s.est_rr)}x, ${s.fits_1r ? esc(s.contracts_1r) + "x fits 1R" : "&gt;1R"})
      </button>
    `).join("");
    if (onApplyPreset) onApplyPreset(suggs.findIndex(x => x.fits_1r) >= 0 ? suggs.findIndex(x => x.fits_1r) : 0);
  }

  document.getElementById("vizTitle").textContent = `${c.symbol || ""} (${humanTf(c.timeframe)}) — ${humanSetup(c.setup_type)} (${String(c.direction || "").toUpperCase()}) · ${humanState(c.state)}`;
  document.getElementById("vizSubtitle").textContent = cleanCopy(String(c.wait_note || "").replace(/\boption_spread\b/g, "EU Option Spread").replace(/\bcme_micro_future\b/g, "CME Micro").replace(/\bcme_emini_future\b/g, "CME E-Mini").replace(/\boption_5leg\b/g, "TimeFlies 5-Leg"));
  document.getElementById("vizTicket").textContent = cleanCopy(c.execution_summary || "");

  const fmtPx = (v) => (v != null && Number(v) > 0) ? esc(v) : "—";
  const fmtStop = (v, pct) => (v != null && Number(v) > 0) ? `${esc(v)}${pct ? ` (${esc(pct)}%)` : ""}` : "—";
  const fmtRrPair = (lr, tr) => {
    const a = (lr != null && Number(lr) > 0) ? `${esc(lr)}x` : "—";
    const b = (tr != null && Number(tr) > 0) ? `${esc(tr)}x` : "—";
    return (a === "—" && b === "—") ? "Defined-Risk Spread" : `${a} / ${b}`;
  };

  const pm = (c.is_open_position && c.position_mark) ? c.position_mark : null;
  const hasBrokerMark = Boolean(pm && pm.broker_unrealized_pnl_usd != null);
  const brokerMarkCard = hasBrokerMark
    ? (() => {
        const upnl = Number(pm.broker_unrealized_pnl_usd);
        const col = upnl >= 0 ? "var(--green)" : "var(--red)";
        const costTxt = pm.buying_power_usd > 0 ? `${fmtUsd(pm.buying_power_usd)} &rarr; ${fmtUsd(pm.est_mark_value_usd)}` : "";
        const pctTxt = pm.unrealized_bp_pct != null ? ` (${pm.unrealized_bp_pct >= 0 ? "+" : ""}${esc(pm.unrealized_bp_pct)}%)` : "";
        const asOf = pm.broker_mark_as_of ? ` · ${esc(pm.broker_mark_as_of)}` : "";
        return `<div class="viz-stat"><span>IBKR Exact Mark${asOf}</span><b class="mono" style="color:${col}">${upnl >= 0 ? "+" : ""}${fmtUsd(upnl)}${pctTxt}${costTxt ? ` <span class="muted" style="font-weight:500;">(${costTxt})</span>` : ""}</b></div>`;
      })()
    : "";

  if (isMr) {
    document.getElementById("vizMetrics").innerHTML = `
      <div class="viz-stat"><span>Live / Micro</span><b class="mono">${esc(lv.live)} (${esc(mrm.micro || "Micro")})</b></div>
      <div class="viz-stat"><span>RSI(2) (&lt;10 Entry)</span><b class="mono" style="color:${Number(mrm.rsi2) < 10 ? "var(--green)" : "var(--amber)"}">${esc(mrm.rsi2 ?? "—")}</b></div>
      <div class="viz-stat"><span>IBS (&lt;0.25 Entry)</span><b class="mono" style="color:${Number(mrm.ibs) < 0.25 ? "var(--green)" : "var(--amber)"}">${esc(mrm.ibs ?? "—")}</b></div>
      <div class="viz-stat"><span>SMA200 Regime</span><b class="mono" style="color:${mrm.above_trend ? "var(--green)" : "var(--red)"}">${mrm.above_trend ? "ABOVE" : "BELOW"} (${esc(mrm.trend_ma ?? "—")})</b></div>
      <div class="viz-stat"><span>SMA5 / Prev High Exit</span><b class="mono" style="color:var(--green)">${esc(mrm.sma5 ?? "—")} / ${esc(mrm.prev_high ?? "—")}</b></div>
      <div class="viz-stat"><span>Hard Stop (-3&times;ATR)</span><b class="mono" style="color:var(--red)">${fmtStop(lv.stop, mt.stop_dist_pct)}</b></div>
      ${brokerMarkCard}
    `;
  } else if (fib) {
    document.getElementById("vizMetrics").innerHTML = `
      <div class="viz-stat"><span>Live Price</span><b class="mono">${esc(lv.live)}</b></div>
      <div class="viz-stat"><span>Golden Pocket (50–61.8%)</span><b class="mono" style="color:var(--amber)">${esc(fib.golden_pocket_low)} – ${esc(fib.golden_pocket_high)}</b></div>
      <div class="viz-stat"><span>Fib Hard Stop (${esc(fib.stop_fib_pct ?? 78)}%)</span><b class="mono" style="color:var(--red)">${fmtStop(lv.stop, mt.stop_dist_pct)}</b></div>
      <div class="viz-stat"><span>Fib Anchor (0% / 100%)</span><b class="mono">${esc(fib.anchor_low)} / ${esc(fib.anchor_high)}</b></div>
      <div class="viz-stat"><span>Primary Target (MA200)</span><b class="mono" style="color:var(--green)">${fmtPx(lv.target)}</b></div>
      ${hasBrokerMark ? brokerMarkCard : `<div class="viz-stat"><span>Live / Trigger R/R</span><b class="mono">${fmtRrPair(mt.live_rr, mt.trigger_rr)}</b></div>`}
    `;
  } else {
    const trigLbl = c.is_open_position ? "Entry Fill" : "Entry Trigger";
    const trigSub = (!c.is_open_position && mt.distance_pct != null) ? ` (${mt.distance_pct >= 0 ? "+" : ""}${esc(mt.distance_pct)}%)` : "";
    document.getElementById("vizMetrics").innerHTML = `
      <div class="viz-stat"><span>Live Price</span><b class="mono">${esc(lv.live)}</b></div>
      <div class="viz-stat"><span>${trigLbl}</span><b class="mono" style="color:var(--amber)">${fmtPx(lv.trigger)}${trigSub}</b></div>
      <div class="viz-stat"><span>Hard Stop (SL)</span><b class="mono" style="color:var(--red)">${fmtStop(lv.stop, mt.stop_dist_pct)}</b></div>
      <div class="viz-stat"><span>K1 Milestone</span><b class="mono" style="color:var(--text)">${fmtPx(lv.k1)}</b></div>
      <div class="viz-stat"><span>Primary Target</span><b class="mono" style="color:var(--green)">${fmtPx(lv.target)}</b></div>
      ${hasBrokerMark ? brokerMarkCard : `<div class="viz-stat"><span>${c.is_open_position ? "Live R/R" : "Live / Trigger R/R"}</span><b class="mono">${fmtRrPair(mt.live_rr, mt.trigger_rr)}</b></div>`}
    `;
  }

  const legItems = [];
  if (ov.show_fib && fib) legItems.push(`<span><i class="swatch" style="background:rgba(184,153,100,0.40);border:1px solid #b89964"></i>Fib Retracement (50–61.8% Pocket)</span>`);
  if (ov.show_sma5) legItems.push(`<span><i class="swatch" style="background:#7a93a6"></i>SMA5 (Exit)</span>`);
  if (ov.show_ema20) legItems.push(`<span><i class="swatch" style="background:#b89964"></i>EMA20</span>`);
  if (ov.show_ema50) legItems.push(`<span><i class="swatch" style="background:#918a80"></i>EMA50</span>`);
  if (ov.show_sma200) legItems.push(`<span><i class="swatch" style="background:#d5cdc0"></i>SMA200</span>`);
  if (ov.show_bb) legItems.push(`<span><i class="swatch" style="background:#9a8ca6"></i>BB(20,2)</span>`);
  if (ov.oscillator) legItems.push(`<span><i class="swatch" style="background:#7a93a6"></i>${esc(String(ov.oscillator).toUpperCase())}</span>`);
  legItems.push(`<span id="vizHoverInfo" class="mono" style="margin-left:auto;color:var(--text);">Hover or focus candles to inspect OHLC</span>`);
  document.getElementById("vizLegend").innerHTML = legItems.join("");

  const validBars = bars.filter(b => b && Number.isFinite(Number(b.o)) && Number.isFinite(Number(b.h)) && Number.isFinite(Number(b.l)) && Number.isFinite(Number(b.c)));
  if (!validBars.length) {
    document.getElementById("vizSvgHost").innerHTML = `<div class="muted" style="padding:20px;">No historical bars available.</div>`;
    return;
  }

  const hasOsc = Boolean(ov.oscillator);
  const W = 880, oscH = hasOsc ? 84 : 0, H = 370 + oscH;
  const padL = 16, padR = 88, padT = 16, padB = 28;
  const plotW = W - padL - padR, plotH = 370 - padT - padB;
  const vals = [];
  const pushFinite = (v) => { const n = Number(v); if (Number.isFinite(n) && n > 0) vals.push(n); };
  validBars.forEach(b => {
    pushFinite(b.h); pushFinite(b.l);
    if (ov.show_sma200) pushFinite(b.sma200);
    if (ov.show_bb) { pushFinite(b.bbu); pushFinite(b.bbl); }
  });
  [lv.live, lv.trigger, lv.stop, lv.k1, lv.target].forEach(pushFinite);
  if (ov.show_fib && fib) { pushFinite(fib.anchor_high); pushFinite(fib.anchor_low); }
  const rawMin = Math.min(...vals), rawMax = Math.max(...vals);
  const pad = Math.max((rawMax - rawMin) * 0.06, Math.abs(rawMax) * 0.005, 1e-4);
  const yMin = rawMin - pad, yMax = rawMax + pad;
  const yOf = (v) => padT + ((yMax - v) / Math.max(1e-6, yMax - yMin)) * plotH;
  const stepX = plotW / Math.max(1, validBars.length);
  const xOf = (i) => padL + (i + 0.5) * stepX;

  const fmtAxisPx = (v) => (Math.abs(v) < 5 ? Number(v).toFixed(4) : Number(v).toFixed(2));
  let svg = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="${esc(c.symbol || "Price")} candlestick chart">`;
  for (let g = 0; g <= 5; g++) {
    const val = yMin + (yMax - yMin) * (g / 5);
    const y = yOf(val);
    svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#2b2723" stroke-width="1"/>`;
    svg += `<text x="${W - padR + 6}" y="${y + 4}" fill="#918a80" font-size="10.5" font-family="monospace">${fmtAxisPx(val)}</text>`;
  }

  const refEntry = lv.trigger > 0 ? lv.trigger : lv.live;
  if (refEntry > 0 && lv.stop > 0) {
    const y1 = Math.min(yOf(refEntry), yOf(lv.stop)), y2 = Math.max(yOf(refEntry), yOf(lv.stop));
    svg += `<rect x="${padL}" y="${y1}" width="${plotW}" height="${Math.max(1, y2 - y1)}" fill="rgba(179,126,118,0.07)"/>`;
  }
  if (refEntry > 0 && lv.target > 0) {
    const y1 = Math.min(yOf(refEntry), yOf(lv.target)), y2 = Math.max(yOf(refEntry), yOf(lv.target));
    svg += `<rect x="${padL}" y="${y1}" width="${plotW}" height="${Math.max(1, y2 - y1)}" fill="rgba(124,152,130,0.07)"/>`;
  }

  if (ov.show_fib && fib) {
    const gpY1 = yOf(fib.golden_pocket_high), gpY2 = yOf(fib.golden_pocket_low);
    svg += `<rect x="${padL}" y="${Math.min(gpY1, gpY2)}" width="${plotW}" height="${Math.max(2, Math.abs(gpY2 - gpY1))}" fill="rgba(184,153,100,0.13)"/>`;
    svg += `<text x="${padL + 6}" y="${Math.min(gpY1, gpY2) + 11}" fill="#b89964" font-size="9.5" font-weight="700" font-family="monospace">GOLDEN POCKET 50%–61.8%</text>`;
    (fib.levels || []).forEach(fl => {
      if (fl.role === "entry" || fl.role === "stop" || fl.ratio === "69.44%") return;
      const fy = yOf(fl.price);
      const col = fl.role === "golden" ? "#b89964" : (fl.role === "anchor" ? "#7d766d" : "#5e5850");
      const dash = fl.role === "golden" ? "4,3" : "2,4";
      svg += `<line x1="${padL}" y1="${fy}" x2="${W - padR}" y2="${fy}" stroke="${col}" stroke-width="1.1" stroke-dasharray="${dash}"/>`;
      svg += `<text x="${padL + 6}" y="${fy - 3}" fill="${col}" font-size="9.5" font-family="monospace">${esc(fl.label)} (${esc(fl.price)})</text>`;
    });
  }

  const poly = (key, color, width, dash = "") => {
    const pts = validBars.map((b, i) => b[key] != null && Number.isFinite(Number(b[key])) ? `${xOf(i).toFixed(1)},${yOf(Number(b[key])).toFixed(1)}` : null).filter(Boolean);
    if (pts.length < 2) return "";
    return `<polyline fill="none" stroke="${color}" stroke-width="${width}" ${dash ? `stroke-dasharray="${dash}"` : ""} points="${pts.join(" ")}"/>`;
  };
  if (ov.show_bb) {
    svg += poly("bbu", "rgba(154,140,166,0.52)", 1.2, "3,3");
    svg += poly("bbl", "rgba(154,140,166,0.52)", 1.2, "3,3");
  }
  if (ov.show_sma5) svg += poly("sma5", "#7a93a6", 1.4);
  if (ov.show_ema20) svg += poly("ema20", "#b89964", 1.3);
  if (ov.show_ema50) svg += poly("ema50", "#918a80", 1.3);
  if (ov.show_sma200) svg += poly("sma200", "#d5cdc0", 1.8);

  const cw = Math.max(2, Math.min(9, stepX * 0.68));
  validBars.forEach((b, i) => {
    const x = xOf(i), up = b.c >= b.o, col = up ? "#7c9882" : "#b37e76";
    const yTop = yOf(Math.max(b.o, b.c)), yBot = yOf(Math.min(b.o, b.c));
    svg += `<line x1="${x}" y1="${yOf(b.h)}" x2="${x}" y2="${yOf(b.l)}" stroke="${col}" stroke-width="1.1"/>`;
    svg += `<rect x="${(x - cw / 2).toFixed(1)}" y="${yTop.toFixed(1)}" width="${cw.toFixed(1)}" height="${Math.max(1.5, yBot - yTop).toFixed(1)}" fill="${col}" data-idx="${i}" class="candle-hit" tabindex="0"/>`;
  });

  if (c.is_open_position && c.entry_date) {
    let entIdx = validBars.findIndex(b => b.d >= c.entry_date);
    if (entIdx < 0) entIdx = validBars.length - 1;
    const ex = xOf(entIdx);
    svg += `<line x1="${ex}" y1="${padT}" x2="${ex}" y2="${padT + plotH}" stroke="#7a93a6" stroke-width="1.3" stroke-dasharray="3,3"/>`;
    svg += `<text x="${Math.min(W - padR - 96, ex + 4)}" y="${padT + 11}" fill="#7a93a6" font-size="9.5" font-weight="700" font-family="monospace">ENTRY ${esc(c.entry_date)}</text>`;
  }

  const levelDefs = [];
  const queueLevel = (val, label, color, dash = "5,4") => {
    if (!val || val <= 0) return;
    levelDefs.push({ val, label, color, dash, rawY: yOf(val), pillY: yOf(val) });
  };
  queueLevel(lv.target, isMr ? "EXIT" : "TGT", "#7c9882");
  if (!isMr) queueLevel(lv.k1, "K1", "#c0b9ae", "2,3");
  queueLevel(lv.stop, fib ? "69% SL" : "SL", "#b37e76");
  if (!isMr || c.is_open_position) queueLevel(lv.trigger, c.is_open_position ? "FILLED" : (fib ? "50% ENT" : "ENT"), "#b89964");
  queueLevel(lv.live, "NOW", "#d5cdc0", "1,0");

  levelDefs.forEach(d => {
    svg += `<line x1="${padL}" y1="${d.rawY.toFixed(1)}" x2="${W - padR}" y2="${d.rawY.toFixed(1)}" stroke="${d.color}" stroke-width="1.4" stroke-dasharray="${d.dash}"/>`;
  });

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
    svg += `<text x="${W - padR + 7}" y="${(d.pillY + 3.5).toFixed(1)}" fill="#151412" font-size="9.5" font-weight="700" font-family="monospace">${esc(d.label)} ${esc(d.val)}</text>`;
  });

  const tickCount = Math.min(6, validBars.length);
  const dateY = 370 - 8;
  for (let t = 0; t < tickCount; t++) {
    const idx = tickCount === 1 ? 0 : Math.min(validBars.length - 1, Math.round((t / (tickCount - 1)) * (validBars.length - 1)));
    svg += `<text x="${xOf(idx)}" y="${dateY}" text-anchor="middle" fill="#918a80" font-size="10" font-family="monospace">${esc(validBars[idx].d)}</text>`;
  }

  if (hasOsc) {
    const oscKey = String(ov.oscillator);
    const oTop = 374, oBot = H - 10, oH = oBot - oTop;
    const yOsc = (v) => oTop + ((100 - Math.max(0, Math.min(100, v))) / 100) * oH;
    const lowThr = oscKey === "rsi2" ? 10 : 30;
    const hiThr = 70;
    svg += `<rect x="${padL}" y="${oTop}" width="${plotW}" height="${oH}" fill="#1a1816" stroke="#332f2a" stroke-width="1"/>`;
    svg += `<rect x="${padL}" y="${yOsc(lowThr)}" width="${plotW}" height="${oBot - yOsc(lowThr)}" fill="rgba(124,152,130,0.09)"/>`;
    svg += `<line x1="${padL}" y1="${yOsc(lowThr)}" x2="${W - padR}" y2="${yOsc(lowThr)}" stroke="#7c9882" stroke-width="1" stroke-dasharray="3,3"/>`;
    svg += `<line x1="${padL}" y1="${yOsc(hiThr)}" x2="${W - padR}" y2="${yOsc(hiThr)}" stroke="#b37e76" stroke-width="1" stroke-dasharray="3,3"/>`;
    svg += `<text x="${W - padR + 6}" y="${yOsc(hiThr) + 3}" fill="#b37e76" font-size="9.5" font-family="monospace">${hiThr}</text>`;
    svg += `<text x="${W - padR + 6}" y="${yOsc(lowThr) + 3}" fill="#7c9882" font-size="9.5" font-family="monospace">${lowThr}</text>`;
    svg += `<text x="${padL + 6}" y="${oTop + 11}" fill="#7a93a6" font-size="9.5" font-weight="700" font-family="monospace">${esc(oscKey.toUpperCase())} (${oscKey === "rsi2" ? "&lt;10 Entry / &gt;70 Exit" : "Divergence Monitor"})</text>`;
    const oscPts = validBars.map((b, i) => b[oscKey] != null && Number.isFinite(Number(b[oscKey])) ? `${xOf(i).toFixed(1)},${yOsc(Number(b[oscKey])).toFixed(1)}` : null).filter(Boolean);
    if (oscPts.length >= 2) {
      svg += `<polyline fill="none" stroke="#7a93a6" stroke-width="1.4" points="${oscPts.join(" ")}"/>`;
    }
  }

  svg += `<g class="jdb-xhair" style="display:none;pointer-events:none;">
    <line class="jdb-xv" x1="0" y1="${padT}" x2="0" y2="${hasOsc ? H - 10 : padT + plotH}" stroke="#918a80" stroke-width="1" stroke-dasharray="3,3"/>
    <line class="jdb-xh" x1="${padL}" y1="0" x2="${W - padR}" y2="0" stroke="rgba(145,138,128,0.45)" stroke-width="1" stroke-dasharray="2,3"/>
    <circle class="jdb-xdot" cx="0" cy="0" r="3.8" fill="#d5cdc0" stroke="#151412" stroke-width="1.4"/>
    <rect class="jdb-xbg" x="0" y="${padT + 2}" width="136" height="18" rx="4" fill="#25221e" stroke="#443e37" stroke-width="1"/>
    <text class="jdb-xtxt" x="0" y="${padT + 14}" fill="#e5e0d7" font-size="9.5" font-family="ui-monospace,Consolas,monospace"></text>
  </g>`;
  svg += `</svg>`;
  const host = document.getElementById("vizSvgHost");
  host.innerHTML = svg;
  const svgEl = typeof host.querySelector === "function" ? host.querySelector("svg") : null;
  const xhGroup = svgEl ? svgEl.querySelector(".jdb-xhair") : null;
  const xhV = svgEl ? svgEl.querySelector(".jdb-xv") : null;
  const xhH = svgEl ? svgEl.querySelector(".jdb-xh") : null;
  const xhDot = svgEl ? svgEl.querySelector(".jdb-xdot") : null;
  const xhBg = svgEl ? svgEl.querySelector(".jdb-xbg") : null;
  const xhTxt = svgEl ? svgEl.querySelector(".jdb-xtxt") : null;
  const inspectIdx = (idx) => {
    const b = validBars[idx];
    if (!b) return;
    const extra = isMr
      ? ` | SMA5:${b.sma5 ?? "—"} RSI(2):${b.rsi2 ?? "—"}`
      : (ov.oscillator === "rsi14" ? ` | RSI(14):${b.rsi14 ?? "—"}` : ` | EMA20:${b.ema20 ?? "—"}`);
    const info = document.getElementById("vizHoverInfo");
    if (info) info.textContent = `${b.d} | O:${b.o} H:${b.h} L:${b.l} C:${b.c}${extra} SMA200:${b.sma200 ?? "—"}`;
    if (xhGroup && xhV && xhH && xhDot && xhBg && xhTxt) {
      const cx = xOf(idx), cy = yOf(Number(b.c));
      xhGroup.style.display = "";
      xhV.setAttribute("x1", cx.toFixed(1)); xhV.setAttribute("x2", cx.toFixed(1));
      xhH.setAttribute("y1", cy.toFixed(1)); xhH.setAttribute("y2", cy.toFixed(1));
      xhDot.setAttribute("cx", cx.toFixed(1)); xhDot.setAttribute("cy", cy.toFixed(1));
      const bx = Math.max(padL + 4, Math.min(W - padR - 140, cx - 68));
      xhBg.setAttribute("x", bx.toFixed(1));
      xhTxt.setAttribute("x", (bx + 6).toFixed(1));
      xhTxt.textContent = `${b.d} · C ${fmtAxisPx(Number(b.c))}`;
    }
  };
  host.querySelectorAll(".candle-hit").forEach(el => {
    el.addEventListener("mouseenter", () => inspectIdx(Number(el.dataset.idx)));
    el.addEventListener("focus", () => inspectIdx(Number(el.dataset.idx)));
  });
  if (svgEl && typeof svgEl.addEventListener === "function") {
    svgEl.addEventListener("mousemove", (ev) => {
      const rect = svgEl.getBoundingClientRect();
      if (!rect.width) return;
      const sx = ((ev.clientX - rect.left) / rect.width) * W;
      const idx = Math.max(0, Math.min(validBars.length - 1, Math.floor((sx - padL) / Math.max(1e-6, stepX))));
      inspectIdx(idx);
    });
    svgEl.addEventListener("mouseleave", () => { if (xhGroup) xhGroup.style.display = "none"; });
  }
}

export function renderTimefliesChart(c) {
  const vm = c.vol_metrics || {}, pts = c.points || [], be = c.breakevens || {};
  const vrpColor = vm.vrp_pass ? "var(--green)" : "var(--red)";
  const isOpen = Boolean(c.is_open_position);
  const entrySpot = c.entry_spot ?? c.spot;
  const curMove = Number(c.current_move_pct ?? 0);
  const hasEstPnl = c.est_live_pnl_usd != null && Number.isFinite(Number(c.est_live_pnl_usd));
  const estPnl = hasEstPnl ? Number(c.est_live_pnl_usd) : null;
  const estBpPct = c.est_live_bp_pct != null && Number.isFinite(Number(c.est_live_bp_pct)) ? Number(c.est_live_bp_pct) : null;
  const pnlCol = estPnl == null ? "var(--text)" : (estPnl >= 0 ? "var(--green)" : "var(--red)");
  const exitBanner = c.exit_due_today ? " · ⚠ 2-DTE EXIT DUE TODAY" : "";

  document.getElementById("vizTitle").textContent = isOpen
    ? `${c.symbol || ""} Open TimeFlies Position (${c.lots}x lot) · Entered ${c.entry_date || ""}${exitBanner}`
    : `${c.symbol || ""} TimeFlies 2-DTE Payoff Curve (${c.lots}x lot) · ${humanState(c.state)}`;
  document.getElementById("vizSubtitle").textContent = isOpen
    ? `Entry ${entrySpot} -> Live ${c.spot} (${curMove >= 0 ? "+" : ""}${curMove}%) · Front ${c.front_expiry} / Back ${c.back_expiry} · Hard 2-DTE Exit: ${c.hard_exit_date}${c.exit_due_today ? " (CLOSE BEFORE US CLOSE)" : ""}`
    : `Front ${c.front_expiry} / Back ${c.back_expiry} · Hard 2-DTE Exit: ${c.hard_exit_date}`;
  document.getElementById("vizTicket").textContent = `Combo A: ${c.combo_a || "—"}   ||   Combo B: ${c.combo_b || "—"}`;

  const openPnlCard = isOpen && hasEstPnl
    ? `<div class="viz-stat" style="border-color:${pnlCol}"><span>Est. Live PnL (Verify in Broker)</span><b class="mono" style="color:${pnlCol}">${estPnl >= 0 ? "+" : ""}${fmtUsd(estPnl)}${estBpPct != null ? ` (${estBpPct >= 0 ? "+" : ""}${esc(estBpPct)}% BP)` : ""}</b></div>`
    : `<div class="viz-stat" style="border-color:${vrpColor}"><span>VRP Hard Guard (IV - RV)</span><b class="mono" style="color:${vrpColor}">${vm.vrp_pts != null && Number(vm.vrp_pts) >= 0 ? "+" : ""}${esc(vm.vrp_pts ?? "—")} pts (${vm.vrp_pass ? "PASS" : "NO ENTRY"})</b></div>`;

  document.getElementById("vizMetrics").innerHTML = `
    <div class="viz-stat"><span>${isOpen ? "Entry → Live Spot" : "Current Spot"}</span><b class="mono">${isOpen ? `${esc(entrySpot)} → ${esc(c.spot)} (${curMove >= 0 ? "+" : ""}${esc(curMove)}%)` : esc(c.spot)}</b></div>
    <div class="viz-stat"><span>Deployed BP</span><b class="mono">${fmtUsd(c.deployed_bp_usd)}</b></div>
    <div class="viz-stat"><span>TP / SL (+10% / -18%)</span><b class="mono nowrap"><span style="color:var(--green)">+${fmtUsd(c.tp_usd)}</span> / <span style="color:var(--red)">${fmtUsd(c.sl_usd)}</span></b></div>
    <div class="viz-stat"><span>2-DTE Breakevens</span><b class="mono">${esc(be.downside ?? "—")} (${esc(be.downside_pct ?? "—")}%) to ${esc(be.upside ?? "—")} (${be.upside_pct != null && be.upside_pct >= 0 ? "+" : ""}${esc(be.upside_pct ?? "—")}%)</b></div>
    <div class="viz-stat"><span>Hard 2-DTE Exit</span><b class="mono" style="color:${c.exit_due_today ? "var(--amber)" : "var(--text)"}">${esc(c.hard_exit_date)}${c.exit_due_today ? " · EXIT TODAY" : ""}</b></div>
    ${openPnlCard}
  `;
  const g = c.greeks || {};
  document.getElementById("vizLegend").innerHTML = `
    <span>Delta: <b>${esc(g.delta ?? "—")}</b></span>
    <span>Theta: <b style="color:var(--green)">+$${esc(g.theta_per_day_usd ?? "—")}/day</b></span>
    <span>Vega: <b>+$${esc(g.vega_per_1pct_iv_usd ?? "—")}/1%IV</b></span>
    ${isOpen ? `<span style="color:#7a93a6;font-weight:600;">● Blue marker = YOU ARE HERE (${esc(c.spot)}, ${curMove >= 0 ? "+" : ""}${esc(curMove)}%)</span>` : ""}
    <span id="vizHoverInfo" class="mono" style="margin-left:auto;color:var(--text);">Hover or focus points for 2-DTE PnL</span>
  `;

  if (!pts.length) {
    document.getElementById("vizSvgHost").innerHTML = `<div class="muted" style="padding:20px;">No 2-DTE payoff points available.</div>`;
    return;
  }

  const W = 880, H = 330, padL = 62, padR = 24, padT = 24, padB = 34;
  const plotW = W - padL - padR, plotH = H - padT - padB;
  const pnls = pts.map(p => Number(p.pnl)).concat([0, Number(c.tp_usd) || 0, Number(c.sl_usd) || 0]).concat(estPnl != null ? [estPnl] : []).filter(Number.isFinite);
  const rawYMin = Math.min(...pnls), rawYMax = Math.max(...pnls);
  const yPad = Math.max(15, (rawYMax - rawYMin) * 0.14);
  const yMin = rawYMin - yPad, yMax = rawYMax + yPad;
  const rawX = pts.map(p => Number(p.move_pct)).concat(isOpen ? [curMove] : []).filter(Number.isFinite);
  const xMin = Math.min(...rawX), xMax = Math.max(...rawX);
  const xOf = (mv) => padL + ((mv - xMin) / Math.max(0.01, xMax - xMin)) * plotW;
  const yOf = (v) => padT + ((yMax - v) / Math.max(1, yMax - yMin)) * plotH;
  const y0 = yOf(0);

  let svg = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="${esc(c.symbol || "TimeFlies")} 2-DTE payoff curve">`;
  for (let k = 0; k <= 5; k++) {
    const v = yMin + (yMax - yMin) * (k / 5), y = yOf(v);
    svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#2b2723" stroke-width="1"/>`;
    svg += `<text x="${padL - 8}" y="${y + 4}" text-anchor="end" fill="#918a80" font-size="10.5" font-family="monospace">${fmtUsd(Math.round(v))}</text>`;
  }

  const beLoPct = be.downside_pct != null ? Number(be.downside_pct) : null;
  const beHiPct = be.upside_pct != null ? Number(be.upside_pct) : null;
  if (beLoPct != null && beHiPct != null && beHiPct > beLoPct) {
    const xLo = Math.max(padL, Math.min(W - padR, xOf(beLoPct)));
    const xHi = Math.max(padL, Math.min(W - padR, xOf(beHiPct)));
    if (xHi > xLo) {
      svg += `<rect x="${xLo.toFixed(1)}" y="${padT}" width="${(xHi - xLo).toFixed(1)}" height="${plotH}" fill="rgba(124,152,130,0.06)"/>`;
    }
    if (beLoPct >= xMin && beLoPct <= xMax) {
      svg += `<line x1="${xLo.toFixed(1)}" y1="${padT}" x2="${xLo.toFixed(1)}" y2="${H - padB}" stroke="#b89964" stroke-width="1" stroke-dasharray="3,3"/>`;
      svg += `<text x="${(xLo + 3).toFixed(1)}" y="${H - padB - 6}" fill="#b89964" font-size="9.5" font-family="monospace">BE ${be.downside}</text>`;
    }
    if (beHiPct >= xMin && beHiPct <= xMax) {
      svg += `<line x1="${xHi.toFixed(1)}" y1="${padT}" x2="${xHi.toFixed(1)}" y2="${H - padB}" stroke="#b89964" stroke-width="1" stroke-dasharray="3,3"/>`;
      svg += `<text x="${(xHi + 3).toFixed(1)}" y="${H - padB - 6}" fill="#b89964" font-size="9.5" font-family="monospace">BE ${be.upside}</text>`;
    }
  }

  svg += `<line x1="${padL}" y1="${y0}" x2="${W - padR}" y2="${y0}" stroke="#5c564e" stroke-width="1.3"/>`;
  svg += `<line x1="${padL}" y1="${yOf(c.tp_usd)}" x2="${W - padR}" y2="${yOf(c.tp_usd)}" stroke="#7c9882" stroke-width="1.3" stroke-dasharray="5,4"/>`;
  svg += `<text x="${W - padR - 4}" y="${yOf(c.tp_usd) - 4}" text-anchor="end" fill="#7c9882" font-size="10" font-family="monospace">TP +$${Math.round(c.tp_usd)} (+10% BP)</text>`;
  svg += `<line x1="${padL}" y1="${yOf(c.sl_usd)}" x2="${W - padR}" y2="${yOf(c.sl_usd)}" stroke="#b37e76" stroke-width="1.3" stroke-dasharray="5,4"/>`;
  svg += `<text x="${W - padR - 4}" y="${yOf(c.sl_usd) + 12}" text-anchor="end" fill="#b37e76" font-size="10" font-family="monospace">SL -$${Math.abs(Math.round(c.sl_usd))} (-18% BP)</text>`;
  svg += `<line x1="${xOf(0)}" y1="${padT}" x2="${xOf(0)}" y2="${H - padB}" stroke="#918a80" stroke-width="1.2" stroke-dasharray="3,3"/>`;
  svg += `<text x="${xOf(0) - 4}" y="${padT + 12}" text-anchor="end" fill="#918a80" font-size="10" font-family="monospace">${isOpen ? `ENTRY ${entrySpot}` : `SPOT ${c.spot}`}</text>`;

  const polyPts = pts.map(p => `${xOf(p.move_pct).toFixed(1)},${yOf(p.pnl).toFixed(1)}`);
  const areaPts = [`${xOf(pts[0].move_pct).toFixed(1)},${y0.toFixed(1)}`, ...polyPts, `${xOf(pts[pts.length - 1].move_pct).toFixed(1)},${y0.toFixed(1)}`];
  svg += `<polygon points="${areaPts.join(" ")}" fill="rgba(229,224,215,0.06)"/>`;
  svg += `<polyline fill="none" stroke="#d5cdc0" stroke-width="2.2" points="${polyPts.join(" ")}"/>`;

  pts.forEach((p, i) => {
    const cx = xOf(p.move_pct), cy = yOf(p.pnl), col = p.pnl >= 0 ? "#7c9882" : "#b37e76";
    svg += `<circle cx="${cx}" cy="${cy}" r="5" fill="${col}" stroke="#1a1816" stroke-width="1.5" data-idx="${i}" class="tf-dot" tabindex="0" style="cursor:pointer;"/>`;
    svg += `<text x="${cx}" y="${H - 12}" text-anchor="middle" fill="#918a80" font-size="10" font-family="monospace">${p.move_pct > 0 ? "+" : ""}${esc(p.move_pct)}%</text>`;
  });

  if (isOpen) {
    const xNow = xOf(curMove);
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
    const markerCol = (yMarkerVal ?? 0) >= 0 ? "#7a93a6" : "#b37e76";
    const anchorSide = xNow > W - 210 ? "end" : "start";
    const labelDx = anchorSide === "end" ? -10 : 10;
    const pnlLbl = estPnl != null ? ` · Est ${estPnl >= 0 ? "+" : ""}${fmtUsd(estPnl)}` : "";
    svg += `<line x1="${xNow.toFixed(1)}" y1="${padT}" x2="${xNow.toFixed(1)}" y2="${H - padB}" stroke="${markerCol}" stroke-width="2" stroke-dasharray="4,2"/>`;
    svg += `<circle cx="${xNow.toFixed(1)}" cy="${yNow.toFixed(1)}" r="10" fill="${markerCol}" opacity="0.20"/>`;
    svg += `<circle cx="${xNow.toFixed(1)}" cy="${yNow.toFixed(1)}" r="5.5" fill="${markerCol}" stroke="#151412" stroke-width="2"/>`;
    svg += `<text x="${(xNow + labelDx).toFixed(1)}" y="${Math.max(padT + 14, yNow - 10).toFixed(1)}" text-anchor="${anchorSide}" fill="${markerCol}" font-size="11" font-weight="700" font-family="monospace">YOU ARE HERE: ${esc(c.spot)} (${curMove >= 0 ? "+" : ""}${esc(curMove)}%)${esc(pnlLbl)}</text>`;
  }

  svg += `<g class="tf-xhair" style="display:none;pointer-events:none;">
    <line class="tf-xv" x1="0" y1="${padT}" x2="0" y2="${H - padB}" stroke="#918a80" stroke-width="1" stroke-dasharray="3,3"/>
    <line class="tf-xh" x1="${padL}" y1="0" x2="${W - padR}" y2="0" stroke="rgba(145,138,128,0.45)" stroke-width="1" stroke-dasharray="2,3"/>
    <circle class="tf-xdot" cx="0" cy="0" r="4.5" fill="#d5cdc0" stroke="#151412" stroke-width="1.6"/>
  </g>`;
  svg += `</svg>`;
  const host = document.getElementById("vizSvgHost");
  host.innerHTML = svg;
  const svgEl = typeof host.querySelector === "function" ? host.querySelector("svg") : null;
  const tfG = svgEl ? svgEl.querySelector(".tf-xhair") : null;
  const tfV = svgEl ? svgEl.querySelector(".tf-xv") : null;
  const tfH = svgEl ? svgEl.querySelector(".tf-xh") : null;
  const tfDot = svgEl ? svgEl.querySelector(".tf-xdot") : null;
  const showTfPoint = (mv, spotVal, pnlVal, ivVal, rocVal) => {
    const info = document.getElementById("vizHoverInfo");
    if (info) {
      const ivPart = ivVal != null ? ` | IV ${ivVal}%` : "";
      const rocPart = rocVal != null ? ` (${rocVal >= 0 ? "+" : ""}${rocVal}% ROC)` : "";
      info.textContent = `Move ${mv >= 0 ? "+" : ""}${mv.toFixed(1)}% (Spot ${spotVal.toFixed(1)})${ivPart} | Est PnL ${pnlVal >= 0 ? "+" : ""}${fmtUsd(Math.round(pnlVal))}${rocPart}`;
    }
    if (tfG && tfV && tfH && tfDot) {
      const cx = xOf(mv), cy = yOf(pnlVal);
      tfG.style.display = "";
      tfV.setAttribute("x1", cx.toFixed(1)); tfV.setAttribute("x2", cx.toFixed(1));
      tfH.setAttribute("y1", cy.toFixed(1)); tfH.setAttribute("y2", cy.toFixed(1));
      tfDot.setAttribute("cx", cx.toFixed(1)); tfDot.setAttribute("cy", cy.toFixed(1));
      tfDot.setAttribute("fill", pnlVal >= 0 ? "#7c9882" : "#b37e76");
    }
  };
  const inspectDot = (el) => {
    const p = pts[Number(el.dataset.idx)];
    if (!p) return;
    showTfPoint(Number(p.move_pct), Number(p.spot), Number(p.pnl), p.iv, p.roc);
  };
  host.querySelectorAll(".tf-dot").forEach(el => {
    el.addEventListener("mouseenter", () => inspectDot(el));
    el.addEventListener("focus", () => inspectDot(el));
  });
  if (svgEl && typeof svgEl.addEventListener === "function" && pts.length >= 2) {
    svgEl.addEventListener("mousemove", (ev) => {
      const rect = svgEl.getBoundingClientRect();
      if (!rect.width) return;
      const sx = ((ev.clientX - rect.left) / rect.width) * W;
      const mv = Math.max(xMin, Math.min(xMax, xMin + ((sx - padL) / Math.max(1, plotW)) * (xMax - xMin)));
      let pnl = Number(pts[0].pnl), spotV = Number(pts[0].spot), ivV = pts[0].iv, rocV = pts[0].roc;
      for (let i = 0; i < pts.length - 1; i++) {
        const a = pts[i], b = pts[i + 1];
        if (mv >= Number(a.move_pct) && mv <= Number(b.move_pct)) {
          const t = (mv - Number(a.move_pct)) / Math.max(1e-6, Number(b.move_pct) - Number(a.move_pct));
          pnl = Number(a.pnl) + t * (Number(b.pnl) - Number(a.pnl));
          spotV = Number(a.spot) + t * (Number(b.spot) - Number(a.spot));
          ivV = Number((Number(a.iv) + t * (Number(b.iv) - Number(a.iv))).toFixed(1));
          rocV = Number((Number(a.roc) + t * (Number(b.roc) - Number(a.roc))).toFixed(1));
          break;
        }
      }
      showTfPoint(mv, spotV, pnl, ivV, rocV);
    });
    svgEl.addEventListener("mouseleave", () => { if (tfG) tfG.style.display = "none"; });
  }
}
