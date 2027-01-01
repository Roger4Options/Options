// Portfolio tab, TimeFlies status card, Open Risk snapshot, Journal & Alerts list renderers.

import {
  esc,
  fmtUsd,
  humanCategory,
  humanInstrument,
  tip,
} from "./formatters.js";
import { renderJournalCurve } from "./charts.js";

export function renderTimefliesStatusCard({ cap, macro, sigs, queue, upMac, strategyBoardActive = false }) {
  const tfHost = document.getElementById("tfStatusHost");
  if (!tfHost) return;
  if (strategyBoardActive || cap.strategy_mode === "jdb_only" || cap.strategy_mode === "mean_reversion_only") {
    tfHost.innerHTML = "";
    return;
  }
  const tfSigs = sigs.filter(s => s.sleeve === "timeflies");
  const tfInQueue = queue.some(s => s.sleeve === "timeflies");
  if (tfInQueue) {
    tfHost.innerHTML = "";
    return;
  }
  if (!tfSigs.length) {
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
    return;
  }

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
      ? `<span class="badge b-approach" title="${esc(s.event_risk.note || "")}">&#9888; ${esc(s.event_risk.badge)}</span>`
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
          ${s.state === "ENTRY_SIGNAL" ? `<button type="button" class="success sm" data-action="open-fill" data-key="${encodeURIComponent(s.signal_key)}">Mark Filled</button>` : ""}
        </div>
      </div>
      <div class="tf-status-metrics mono">
        <div><span>Symbol / Spot</span><b>${esc(s.symbol)} · ${esc(s.last_price)}</b></div>
        <div><span>ATM IV vs Cap</span><b>${esc(pl.atm_iv_pct ?? "—")}% / &le;${esc(pl.max_iv_cap_pct ?? "—")}%</b></div>
        <div><span>VRP ${tip("vrp")}</span><b style="color:${vrpColor};">${vrpVal != null ? (Number(vrpVal) >= 0 ? "+" : "") + esc(vrpVal) + " pts" : "—"}</b></div>
        <div><span>Deployed BP ${tip("bp")} · Max Return</span><b>${fmtUsd(bpUsd)} · <span style="color:var(--green);">+${esc(mr.return_on_bp_pct ?? 10)}%${mr.max_return_usd ? " (+" + fmtUsd(mr.max_return_usd) + ")" : ""}</span></b></div>
        <div><span>2-DTE Breakevens ${tip("dte", "left")}</span><b>${esc(s.stop_price || "—")} – ${esc(s.target_price || "—")}</b></div>
      </div>
      <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;font-size:12px;">
        <div style="color:var(--text-secondary);">${esc(s.wait_note || macro.timeflies_vol_verdict || "")}</div>
        ${(s.event_risk && s.event_risk.note) ? `<div style="color:var(--amber);font-weight:600;">&#9888; ${esc(s.event_risk.note)}</div>` : ""}
      </div>
    </div>`;
  }).join("");
}

export function renderPortfolioAndRisk({ state, cap, jrn, openPos, totUnrl, unrlCol, unrlValStr, selectedTaxYear = "" }) {
  const exp = state.directional_exposure || {};
  const capCol = exp.cap_breached ? "var(--red)" : (exp.near_cap ? "var(--amber)" : "var(--green)");
  const statusCls = exp.cap_breached ? "is-over" : (exp.near_cap ? "is-warn" : "is-ok");
  const statusLbl = exp.cap_breached ? "Over cap" : (exp.near_cap ? "Near cap" : "Within cap");
  const longUsd = Number(exp.long_risk_usd || 0);
  const shortUsd = Number(exp.short_risk_usd || 0);
  const uncorrUsd = Number(exp.uncorrelated_risk_usd || 0);
  const posCorrs = Array.isArray(exp.position_correlations) ? exp.position_correlations : [];
  const fmtCorrEntry = (pc) => {
    const rTxt = pc.corr_spy != null ? `r=${Number(pc.corr_spy) >= 0 ? "+" : ""}${pc.corr_spy}` : pc.method;
    const bTxt = pc.beta_spy != null ? `, β=${pc.beta_spy}` : "";
    return `${pc.symbol} (${rTxt}${bTxt})`;
  };
  const corrItems = posCorrs.filter(pc => pc && pc.is_correlated);
  const uncorrItems = posCorrs.filter(pc => pc && !pc.is_correlated);
  const corrTip = corrItems.length
    ? `252d SPY-correlated positions: ${corrItems.map(fmtCorrEntry).join(" · ")}`
    : "No correlated equity positions open";
  const uncorrTip = uncorrItems.length
    ? `Excluded from Correlated Equity cap (252d SPY r < 0.35): ${uncorrItems.map(fmtCorrEntry).join(" · ")}`
    : "Positions uncorrelated with SPY equity beta";
  const uncorrChipHtml = uncorrUsd > 0
    ? `<span class="exposure-chip num" title="${esc(uncorrTip)}">Uncorr <b style="color:var(--text-secondary);">${fmtUsd(uncorrUsd)}</b>${uncorrItems.length ? ` <span class="muted">(${esc(uncorrItems.map(x => x.symbol).join(", "))})</span>` : ""}</span>`
    : "";
  const bwNet = exp.beta_weighted_net_risk_usd != null ? Number(exp.beta_weighted_net_risk_usd) : null;
  const bwDir = exp.beta_weighted_direction || (bwNet != null ? (bwNet > 0 ? "LONG" : (bwNet < 0 ? "SHORT" : "FLAT")) : "FLAT");
  const bwChipHtml = (bwNet != null && Math.abs(bwNet) >= 1 && Math.abs(Math.abs(bwNet) - Math.abs(Number(exp.net_risk_usd || 0))) >= 25)
    ? `<span class="exposure-chip num" title="252-day SPY beta-weighted directional exposure across open positions">SPY &beta;-Wt <b style="color:${bwNet > 0 ? "var(--green)" : "var(--red)"};">${esc(bwDir)} ${fmtUsd(Math.abs(bwNet))}</b></span>`
    : "";
  const pctFill = Math.min(100, Math.round(((exp.equity_dominant_pct || 0) / Math.max(exp.cap_pct || 6, 1)) * 100));
  const stressList = Array.isArray(state.stress_scenarios) ? state.stress_scenarios : [];
  const stressStripHtml = stressList.length
    ? `<div class="stress-strip" aria-label="4-Scenario SPY/VIX Stress Preview">
        ${stressList.map(sc => {
          const pVal = Number(sc.pnl_usd || 0);
          const sCol = pVal >= 0 ? "var(--green)" : "var(--red)";
          return `<div class="stress-cell" title="Estimated mark-to-market change across open positions (defined-risk spreads capped at max loss). Primary drivers: ${esc(sc.dominant_driver || "—")}">
            <span class="stress-k">${esc(sc.label)}</span>
            <span class="stress-v mono" style="color:${sCol};">${pVal >= 0 ? "+" : ""}${fmtUsd(Math.round(pVal))} <span class="muted">(${Number(sc.pnl_pct_acct) >= 0 ? "+" : ""}${esc(sc.pnl_pct_acct)}%)</span></span>
            <span class="stress-drv muted">${esc(sc.dominant_driver || "—")}</span>
          </div>`;
        }).join("")}
      </div>`
    : "";
  const exposureInnerHtml = `
    <div class="exposure-row">
      <div class="exposure-group">
        <span class="exposure-label">Net Beta Risk ${tip("beta", "right")}</span>
        <span class="exposure-chip num">Long <b style="color:${longUsd > 0 ? "var(--green)" : "var(--muted)"};">${fmtUsd(longUsd)}</b></span>
        <span class="exposure-chip num">Short <b style="color:${shortUsd > 0 ? "var(--red)" : "var(--muted)"};">${fmtUsd(shortUsd)}</b></span>
        <span class="exposure-chip num">Net <b style="color:var(--text);">${esc(exp.net_direction || "FLAT")} ${fmtUsd(Math.abs(exp.net_risk_usd || 0))}</b></span>
        ${bwChipHtml}
        ${uncorrChipHtml}
      </div>
      <div class="exposure-group" title="${esc(corrTip)}">
        <span class="exposure-label">Correlated Equity ${tip("corr", "left")}</span>
        <span class="num" style="color:var(--text-secondary);">${esc(exp.equity_dominant_side || "FLAT")} <b style="color:${capCol};">${esc(exp.equity_dominant_pct ?? 0)}%</b> <span class="muted">/ ${esc(exp.cap_pct ?? 6)}% cap (${fmtUsd(exp.cap_usd)})</span></span>
        <span class="exposure-meter-wrap" title="Correlated equity cap utilization: ${esc(exp.equity_dominant_pct ?? 0)}% of ${esc(exp.cap_pct ?? 6)}% cap">
          <span class="exposure-meter"><span class="exposure-meter-fill" style="display:block;width:${pctFill}%;background:${capCol};"></span></span>
          <span class="exposure-status ${statusCls}">${statusLbl}</span>
        </span>
      </div>
    </div>
    ${exp.warning_message ? `<div class="exposure-note"><i class="exposure-note-dot" style="background:${capCol};"></i><span>${esc(exp.warning_message)}</span></div>` : ""}
  `;

  // Action Desk quick Open Positions & Exposure snapshot
  const marks = jrn.open_marks || {};
  document.getElementById("quickBetaStrip").innerHTML = `<div style="display:flex;flex-direction:column;gap:8px;font-size:12px;">${exposureInnerHtml}</div>`;
  document.getElementById("quickPosSummary").innerHTML = openPos.length
    ? `<span class="tabular"><b>${openPos.length}</b> open · Unrealized: <b style="color:${unrlCol}">${esc(unrlValStr)}</b></span>`
    : "No open positions logged yet";
  document.getElementById("quickPosPills").innerHTML = openPos.length
    ? openPos.map(p => {
        const mk = marks[p.id] || {};
        const pCol = mk.unrealized_pnl_usd == null ? "var(--muted)" : (mk.unrealized_pnl_usd >= 0 ? "var(--green)" : "var(--red)");
        const pTxt = mk.unrealized_bp_pct != null
          ? `${mk.unrealized_bp_pct >= 0 ? "+" : ""}${mk.unrealized_bp_pct}%`
          : (mk.unrealized_pnl_usd != null ? `${mk.unrealized_pnl_usd >= 0 ? "+" : ""}${fmtUsd(mk.unrealized_pnl_usd)}` : "—");
        const qtp = mk.quick_tp_50 || {};
        const rrChip = qtp.triggered
          ? `<span class="badge b-entry" title="${esc(qtp.note || "")}">CLOSE · 50% TP</span>`
          : (mk.max_rr != null ? `<span class="muted num">Max ${esc(mk.max_rr)}x</span>` : "");
        const dteChip = mk.dte != null ? `<span class="badge ${mk.dte <= 2 ? "b-invalid" : (mk.dte <= 14 ? "b-approach" : "b-neutral")}">${esc(mk.dte)}d DTE</span>` : "";
        return `<div class="qpos-pill" style="${qtp.triggered ? "border-color:var(--green-border);" : ""}">
          <strong>${esc(p.symbol)}</strong>
          <span class="muted">${esc(String(p.direction || "").toUpperCase())} x${esc(p.qty)}</span>
          ${dteChip}
          <span class="num" style="color:${pCol};font-weight:700;">${esc(pTxt)}</span>
          ${rrChip}
        </div>`;
      }).join("")
    : "";

  // Portfolio tab: Beta Exposure & 4-Scenario Stress Preview
  const expBox = document.getElementById("betaExposureBox");
  if (expBox) {
    expBox.innerHTML = `${exposureInnerHtml}${stressStripHtml}`;
  }

  document.getElementById("posCount").textContent = openPos.length;
  const hdrEl = document.getElementById("posUnrlHeader");
  if (hdrEl) {
    hdrEl.style.color = unrlCol;
    hdrEl.textContent = totUnrl != null ? `· Unrealized: ${unrlValStr}` : "";
  }
  const sleeveShortLabel = (id) => ({
    haa: "HAA",
    jdb: "JDB",
    timeflies: "TF",
    mean_reversion: "MR",
    jade_lizard: "JL",
    vix_curl: "VIX",
  }[String(id || "").toLowerCase()] || String(id || "").toUpperCase());

  document.getElementById("posBody").innerHTML = openPos.map(p => {
    const mk = marks[p.id] || {};
    const encPid = encodeURIComponent(p.id);
    let markHtml = `<span class="muted">${esc(mk.mark_note || "—")}</span>`;
    if (mk.unrealized_pnl_usd != null) {
      const col = mk.unrealized_pnl_usd >= 0 ? "var(--green)" : "var(--red)";
      const psrc = String(mk.pricing_source || "").toLowerCase();
      const shortDate = mk.mark_as_of ? String(mk.mark_as_of).slice(5, 10) : "";
      let markBadge;
      if (psrc === "ibkr_live") {
        markBadge = `<span class="badge b-entry" title="${esc(mk.mark_note)}">TWS Live</span>`;
      } else if (psrc === "ibkr_delayed") {
        markBadge = `<span class="badge b-entry" title="${esc(mk.mark_note)}">TWS MTM</span>`;
      } else if (psrc === "ibkr_flex") {
        const flexLbl = shortDate ? `Flex ${shortDate}` : "Flex EOD";
        markBadge = `<span class="badge b-neutral" title="${esc(mk.mark_note)}">${esc(flexLbl)}</span>`;
      } else if (mk.is_estimate) {
        markBadge = `<span class="badge b-approach" title="${esc(mk.mark_note)}">Est.</span>`;
      } else {
        markBadge = `<span class="badge b-entry" title="${esc(mk.mark_note)}">Exact</span>`;
      }
      const pctMain = mk.unrealized_bp_pct != null ? `${mk.unrealized_bp_pct >= 0 ? "+" : ""}${mk.unrealized_bp_pct}% on BP` : `${mk.unrealized_pnl_usd >= 0 ? "+" : ""}${fmtUsd(mk.unrealized_pnl_usd)}`;
      const subDetails = `${mk.unrealized_pnl_usd >= 0 ? "+" : ""}${fmtUsd(mk.unrealized_pnl_usd)}${mk.unrealized_r != null ? ` · ${mk.unrealized_r >= 0 ? "+" : ""}${mk.unrealized_r}R` : ""}`;
      markHtml = `
        <div style="display:flex;align-items:center;justify-content:flex-end;gap:6px;flex-wrap:wrap;">
          <b style="color:${col}">${esc(pctMain)}</b>
          ${markBadge}
        </div>
        <div class="muted">${esc(subDetails)} · ${p.entry_price ? Number(p.entry_price).toFixed(2) + " &rarr; " : "Live "}${mk.live_price != null ? Number(mk.live_price).toFixed(2) : "—"}</div>`;
    } else if (mk.live_price != null) {
      markHtml = `<b>${esc(mk.live_price)}</b><div class="muted">${esc(mk.mark_note)}</div>`;
    }
    const qtp = mk.quick_tp_50 || {};
    const qtpLine = qtp.triggered
      ? `<div style="margin-top:3px;"><span class="badge b-entry" title="${esc(qtp.note)}">&#10003; ${esc(qtp.badge)}</span></div>`
      : (qtp.eligible ? `<div class="muted">${esc(qtp.note)}</div>` : "");
    let maxPotHtml = `<span class="muted">${esc(mk.max_potential_note || "—")}</span>${qtpLine}`;
    if (mk.max_profit_usd != null) {
      const rrTxt = mk.max_rr != null ? `${esc(mk.max_rr)}x R/R` : "";
      const bpTxt = mk.max_return_bp_pct != null ? `+${esc(mk.max_return_bp_pct)}% BP` : "";
      maxPotHtml = `<b style="color:var(--green);">${rrTxt || bpTxt}</b><div class="muted">+${fmtUsd(mk.max_profit_usd)}${bpTxt && rrTxt ? " · " + bpTxt : ""}${mk.max_potential_note ? " · " + esc(mk.max_potential_note) : ""}</div>${qtpLine}`;
    }
    const closeBtn = qtp.triggered
      ? `<button type="button" class="success sm" data-action="close-pos" data-id="${encPid}" title="${esc(qtp.note)}">Close (+50% TP)</button>`
      : `<button type="button" class="danger sm" data-action="close-pos" data-id="${encPid}">Close</button>`;
    const srcTag = p.source === "ibkr_flex"
      ? ` <span class="badge b-armed" title="Synced read-only from IBKR Flex">IBKR</span>`
      : (p.source === "ike_external" ? ` <span class="badge b-neutral" title="External IKE account">IKE</span>` : "");
    return `
    <tr style="${qtp.triggered ? "background:rgba(124,152,130,0.06);" : ""}">
      <td class="mono"><b>${esc(p.id)}</b><div class="muted">${esc(sleeveShortLabel(p.sleeve))} · ${esc(p.entry_date)}${srcTag}</div></td>
      <td><strong style="color:var(--text);">${esc(p.symbol)}</strong><div class="muted">${esc(humanCategory(p.category))}</div></td>
      <td class="nowrap">${esc(humanInstrument(p.instrument))} <span class="badge b-neutral">${esc(String(p.direction || "").toUpperCase())} x${esc(p.qty)}</span>${mk.dte_label ? ` <span class="badge ${mk.dte <= 2 ? "b-invalid" : (mk.dte <= 14 ? "b-approach" : "b-neutral")}">${esc(mk.dte_label)}</span>` : ""}</td>
      <td class="mono right nowrap">${fmtUsd(p.buying_power_usd)} <span class="muted">/ ${fmtUsd(p.risk_usd)}</span></td>
      <td class="mono right nowrap">${markHtml}</td>
      <td class="mono right">${maxPotHtml}</td>
      <td class="mono right nowrap">${esc(p.stop_price ?? "—")} / ${esc(p.k1_price ?? "—")} / ${esc(p.target_price ?? (p.exit_by_date || "—"))}</td>
      <td class="right" style="white-space:nowrap;">
        <button type="button" class="primary sm" style="margin-right:4px;" data-action="open-pos-viz" data-id="${encPid}">Chart</button><button type="button" class="ghost sm" style="margin-right:4px;" data-action="edit-pos" data-id="${encPid}" title="Edit Sleeve, Stop, K1, Target &amp; Notes (kept across IBKR syncs)">Edit</button>${closeBtn}<button type="button" class="ghost sm" style="margin-left:4px;color:var(--muted);" data-action="void-pos" data-id="${encPid}" title="Delete mistyped open trade (excluded from Journal &amp; Tax CSV)">Void</button>
      </td>
    </tr>`;
  }).join("") || `<tr><td colspan="8" class="muted" style="text-align:center;padding:26px;">No open live positions yet. Click "Mark Filled" on any entry signal to log one.</td></tr>`;

  // Performance Journal KPIs, Realized Equity Curve & Closed Trades (All 6 Sleeves)
  const bySlv = jrn.by_sleeve || {};
  const boardCards = (state.strategy_board && Array.isArray(state.strategy_board.cards)) ? state.strategy_board.cards : [];
  const cardStatus = Object.fromEntries(boardCards.map(c => [c.id, c.status]));
  const allSleeves = [
    { id: "haa", short: "HAA" },
    { id: "jdb", short: "JDB" },
    { id: "timeflies", short: "TF" },
    { id: "mean_reversion", short: "MR" },
    { id: "jade_lizard", short: "JL" },
    { id: "vix_curl", short: "VIX" },
  ];
  const visibleSleeves = allSleeves.filter(m => {
    const st = bySlv[m.id] || {};
    const hasActivity = (st.open_count || 0) > 0 || (st.trades || 0) > 0 || Math.abs(st.pnl || 0) > 0 || Math.abs(st.unrealized_pnl_usd || 0) > 0;
    if (hasActivity) return true;
    const cs = cardStatus[m.id];
    if (cs === "INACTIVE" || cs === "UNDERFUNDED") return false;
    if (m.id === "timeflies" && (cap.strategy_mode === "jdb_only" || cap.strategy_mode === "mean_reversion_only")) return false;
    if (m.id === "jdb" && (cap.strategy_mode === "timeflies_only" || cap.strategy_mode === "mean_reversion_only")) return false;
    if (m.id === "mean_reversion" && cap.enable_mean_reversion === false && cap.strategy_mode !== "mean_reversion_only") return false;
    return true;
  });
  const activeSlvs = visibleSleeves.length ? visibleSleeves : allSleeves;
  const attrPnlHtml = activeSlvs.map(m => {
    const st = bySlv[m.id] || {};
    const tot = (st.pnl || 0) + (st.unrealized_pnl_usd || 0);
    const col = tot > 0 ? "var(--green)" : (tot < 0 ? "var(--red)" : "var(--text)");
    return `<span style="white-space:nowrap;">${esc(m.short)} <span style="color:${col};">${tot >= 0 ? "+" : ""}${fmtUsd(tot)}</span></span>`;
  }).join(" &middot; ");
  const attrOpenSub = activeSlvs.map(m => {
    const st = bySlv[m.id] || {};
    return `${m.short}: ${st.open_count || 0}`;
  }).join(" · ") + " open";
  const closedCnt = jrn.closed_count || 0;
  const realUsd = jrn.total_realized_pnl_usd || 0;
  const rCol = closedCnt === 0 ? "var(--text)" : (realUsd >= 0 ? "var(--green)" : "var(--red)");
  const rAccent = closedCnt === 0 ? "var(--border-strong)" : rCol;
  const rPct = jrn.total_realized_return_pct || 0;
  document.getElementById("journalKpis").innerHTML = `
    <div class="kpi" style="--accent: ${rAccent};">
      <div class="label">Total Realized Return</div>
      <div class="value" style="color:${rCol}">${closedCnt === 0 ? "—" : `${rPct >= 0 ? "+" : ""}${rPct}% <span style="font-size:13.5px;font-weight:600;">(${realUsd >= 0 ? "+" : ""}${fmtUsd(realUsd)})</span>`}</div>
      <div class="sub">${closedCnt === 0 ? "No closed trades yet" : `${closedCnt} closed (${jrn.wins || 0}W / ${jrn.losses || 0}L)`}</div>
    </div>
    <div class="kpi" style="--accent: var(--border-strong);">
      <div class="label">Win Rate &amp; Profit Factor ${tip("pf")}</div>
      <div class="value">${closedCnt === 0 ? "—" : `${jrn.win_rate_pct || 0}% · PF ${jrn.profit_factor || 0}`}</div>
      <div class="sub">${closedCnt === 0 ? "Closes after your first completed trade" : `Avg R: ${(jrn.avg_r || 0) >= 0 ? "+" : ""}${jrn.avg_r || 0}R · Max DD: ${fmtUsd(jrn.max_drawdown_usd)}`}</div>
    </div>
    <div class="kpi" style="--accent: var(--border-strong);">
      <div class="label">Sleeve Attribution (Realized + Open)</div>
      <div class="value" style="font-size:13.5px;line-height:1.45;display:flex;flex-wrap:wrap;gap:4px 6px;">${attrPnlHtml}</div>
      <div class="sub">${esc(attrOpenSub)}</div>
    </div>
    <div class="kpi" style="--accent: ${unrlCol};">
      <div class="label">Current Unrealized (All Open)</div>
      <div class="value" style="color:${unrlCol};font-size:18px;">${esc(unrlValStr)}</div>
      <div class="sub">${jrn.has_estimated_marks ? "Linear/Fut exact · Options BS/tent est." : "Live mark-to-market"}</div>
    </div>
  `;
  const taxHost = document.getElementById("taxSummaryHost");
  if (taxHost) {
    const tMap = (jrn && jrn.tax_summary) || {};
    const years = Object.keys(tMap).filter(k => k !== "ALL").sort().reverse();
    const activeYr = tMap[selectedTaxYear] ? selectedTaxYear : (years[0] || "ALL");
    const row = tMap[activeYr] || {
      taxable_trades: 0, taxable_pnl_usd: 0, taxable_pnl_pln: 0,
      commissions_usd: 0, commissions_pln: 0, est_belka_tax_pln: 0,
      ike_taxfree_trades: 0, ike_taxfree_pnl_pln: 0,
    };
    const yrBtns = [...years, "ALL"].map(y =>
      `<button type="button" class="${y === activeYr ? "primary" : "ghost"} sm" data-action="set-tax-year" data-year="${esc(y)}">${esc(y === "ALL" ? "All Years" : y)}</button>`
    ).join("");
    const fmtPln = (v) => `${Math.round(Number(v) || 0).toLocaleString("en-US")} PLN`;
    const tCol = row.taxable_pnl_pln >= 0 ? "var(--green)" : "var(--red)";
    const csvQs = activeYr === "ALL" ? "taxable_only=1" : `year=${encodeURIComponent(activeYr)}&taxable_only=1`;
    taxHost.innerHTML = `
      <div class="quick-risk-card" style="margin-bottom:0;padding:10px 14px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:12px;">
            <strong>Polish PIT-38 / Belka Summary</strong>
            <span style="display:inline-flex;gap:4px;">${yrBtns}</span>
            <span class="muted">&middot; Taxable (${esc(row.taxable_trades)}): <b class="mono" style="color:${tCol}">${row.taxable_pnl_pln >= 0 ? "+" : ""}${esc(fmtPln(row.taxable_pnl_pln))}</b> (${row.taxable_pnl_usd >= 0 ? "+" : ""}${fmtUsd(row.taxable_pnl_usd)})</span>
            <span class="muted">&middot; Comm: <b class="mono">${fmtUsd(row.commissions_usd)}</b></span>
            <span class="muted">&middot; Est. 19% Belka: <b class="mono" style="color:var(--amber)">${esc(fmtPln(row.est_belka_tax_pln))}</b></span>
            ${row.ike_taxfree_trades > 0 ? `<span class="badge b-entry mono">IKE 0% Tax: ${row.ike_taxfree_pnl_pln >= 0 ? "+" : ""}${esc(fmtPln(row.ike_taxfree_pnl_pln))}</span>` : ""}
          </div>
          <a href="/api/journal/export.csv?${csvQs}" download="options_lab_pit38_${esc(activeYr.toLowerCase())}.csv" class="btn-link" style="font-size:11.5px;padding:4px 9px;">PIT-38 CSV (${esc(activeYr)})</a>
        </div>
        <div class="muted" style="font-size:11px;margin-top:4px;">Informational estimate using synced execution FX — verify final PIT-38 amounts against official NBP D-1 rates &amp; IBKR annual tax statement.</div>
      </div>`;
  }
  renderJournalCurve(jrn.equity_curve || [], {
    source: jrn.equity_curve_source || "realized_pnl",
    summary: jrn.equity_curve_summary || null,
    brokerConfigured: Boolean(state.broker_status && state.broker_status.configured),
  });
  document.getElementById("closedBody").innerHTML = (jrn.closed_trades || []).map(tr => {
    const col = tr.realized_pnl_usd >= 0 ? "var(--green)" : "var(--red)";
    const srcBadge = tr.source === "ibkr_flex"
      ? ` <span class="badge b-armed" title="Synced from IBKR Flex">IBKR</span>`
      : (tr.source === "ike_external" ? ` <span class="badge b-neutral">IKE</span>` : "");
    const hasRisk = Number(tr.risk_usd || 0) > 0;
    const hasBase = hasRisk || Number(tr.buying_power_usd || 0) > 0;
    const riskCell = hasRisk ? fmtUsd(tr.risk_usd) : `<span class="muted">—</span>`;
    const retCell = hasBase
      ? `<b>${tr.return_pct >= 0 ? "+" : ""}${esc(tr.return_pct)}%</b> <span class="muted">(${tr.realized_pnl_usd >= 0 ? "+" : ""}${fmtUsd(tr.realized_pnl_usd)})</span>`
      : `<b>${tr.realized_pnl_usd >= 0 ? "+" : ""}${fmtUsd(tr.realized_pnl_usd)}</b>`;
    return `<tr>
      <td class="mono">${esc(tr.exit_date)}</td>
      <td><b>${esc(tr.symbol)}</b> <span class="muted">(${esc(sleeveShortLabel(tr.sleeve))})</span>${srcBadge}</td>
      <td>${esc(humanInstrument(tr.instrument))} x${esc(tr.qty)}</td>
      <td class="mono right">${riskCell}</td>
      <td class="mono right" style="color:${col}">${retCell}</td>
    </tr>`;
  }).join("") || `<tr><td colspan="5" class="muted" style="text-align:center;padding:26px;">No closed trades yet. Close an open position to build your live equity curve.</td></tr>`;

  renderModelCalibrationCard(state.model_calibration);
}

export function renderModelCalibrationCard(cal) {
  const host = document.getElementById("calibrationHost");
  if (!host) return;
  if (!cal || typeof cal !== "object") {
    host.innerHTML = "";
    return;
  }
  const totClosed = Number(cal.total_closed_trades || 0);
  const disc = cal.discipline || {};
  const qcal = cal.quote_calibration || { total_samples: 0, by_strategy: [] };
  const sleeves = Array.isArray(cal.sleeves) ? cal.sleeves : [];
  const advisories = Array.isArray(cal.advisories) ? cal.advisories : [];
  const hasWatch = sleeves.some(s => s.drift_flag === "DRIFT_WATCH");
  const pillCls = hasWatch ? "b-invalid" : (totClosed >= 10 ? "b-entry" : "b-neutral");
  const pillTxt = hasWatch ? "DRIFT WATCH" : (totClosed >= 25 ? "CALIBRATED" : (totClosed >= 10 ? "EARLY SIGNAL" : "COLLECTING DATA"));

  const discRowHtml = `
    <div class="cal-disc-grid">
      <div class="cal-disc-tile">
        <span class="broker-tile-k">In-Policy Trades</span>
        <span class="mono" style="font-size:13px;font-weight:700;">${esc(disc.in_policy_trades || 0)} trades · ${disc.in_policy_wr_pct != null ? `${esc(disc.in_policy_wr_pct)}% WR` : "—"} · ${disc.in_policy_avg_r != null ? `${disc.in_policy_avg_r >= 0 ? "+" : ""}${esc(disc.in_policy_avg_r)}R` : "—"}</span>
        <span class="muted mono">Net ${(disc.in_policy_pnl_usd || 0) >= 0 ? "+" : ""}${fmtUsd(disc.in_policy_pnl_usd || 0)}</span>
      </div>
      <div class="cal-disc-tile">
        <span class="broker-tile-k">Rule Overrides</span>
        <span class="mono" style="font-size:13px;font-weight:700;color:${(disc.override_pnl_usd || 0) < 0 ? "var(--red)" : "var(--text)"};">${esc(disc.override_trades || 0)} trades · ${disc.override_wr_pct != null ? `${esc(disc.override_wr_pct)}% WR` : "—"} · ${disc.override_avg_r != null ? `${disc.override_avg_r >= 0 ? "+" : ""}${esc(disc.override_avg_r)}R` : "—"}</span>
        <span class="muted mono">Net ${(disc.override_pnl_usd || 0) >= 0 ? "+" : ""}${fmtUsd(disc.override_pnl_usd || 0)}</span>
      </div>
    </div>`;

  const slvRowsHtml = sleeves.map(s => {
    const flagCls = s.drift_flag === "DRIFT_WATCH" ? "b-invalid" : (s.drift_flag === "ON_TRACK" ? "b-entry" : "b-neutral");
    const wrCell = s.live_win_rate_pct != null
      ? `<b>${esc(s.live_win_rate_pct)}%</b>${s.wilson_low_pct != null ? ` <span class="muted">(${esc(s.wilson_low_pct)}–${esc(s.wilson_high_pct)}%)</span>` : ""} <span class="muted">/ ${esc(s.model_win_rate_pct)}%</span>`
      : `<span class="muted">— / ${esc(s.model_win_rate_pct)}%</span>`;
    const pfCell = s.live_pf != null
      ? `<b>${esc(s.live_pf)}</b> <span class="muted">/ ${esc(s.model_pf)}</span>`
      : `<span class="muted">— / ${esc(s.model_pf)}</span>`;
    const slipFee = [
      s.avg_slippage_usd != null ? `Slip ${s.avg_slippage_usd >= 0 ? "+" : ""}${fmtUsd(s.avg_slippage_usd)}` : "",
      s.avg_fee_usd != null ? `Fee ${fmtUsd(s.avg_fee_usd)}${s.model_fee_usd != null ? `/${fmtUsd(s.model_fee_usd)}` : ""}` : "",
    ].filter(Boolean).join(" · ") || "—";
    return `<tr>
      <td><b>${esc(s.label)}</b></td>
      <td class="mono right">${esc(s.closed_trades)}${s.closed_trades < 10 ? `<span class="muted">/10</span>` : ""}</td>
      <td class="mono right">${wrCell}</td>
      <td class="mono right">${pfCell}</td>
      <td class="mono right">${slipFee}</td>
      <td class="right"><span class="badge ${flagCls}">${esc(s.status.replace("_", " "))}</span></td>
    </tr>`;
  }).join("");

  const qRows = Array.isArray(qcal.by_strategy) ? qcal.by_strategy : [];
  const qHtml = qRows.length
    ? `<div style="margin-top:10px;">
        <div class="muted" style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.05em;margin-bottom:5px;">Live IBKR vs. Black-Scholes Quote Calibration (${esc(qcal.total_samples)} checks)</div>
        <div class="cal-quote-grid">${qRows.map(q => `
          <div class="cal-quote-chip mono">
            <b>${esc(q.strategy)}</b> (${esc(q.samples)}) · Mid ${q.avg_mid_diff_usd >= 0 ? "+" : ""}${fmtUsd(q.avg_mid_diff_usd)} · Worst Slip ${fmtUsd(q.avg_worst_slippage_usd)} · Half-Spd ${esc(q.avg_half_spread_pct)}% · Liq OK ${esc(q.liquidity_ok_pct)}%
          </div>`).join("")}</div>
      </div>`
    : `<div class="muted" style="margin-top:8px;font-size:11.5px;">Live BS-vs-IBKR quote calibration starts logging automatically each time you pull live IB Gateway Paper option chains.</div>`;

  const advHtml = advisories.length
    ? `<div class="cal-advisories">${advisories.map(a => `<div class="exposure-note" style="border-top:none;padding-top:2px;"><i class="exposure-note-dot" style="background:var(--amber);"></i><span>${esc(a)}</span></div>`).join("")}</div>`
    : "";

  host.innerHTML = `
    <details class="calibration-card" ${totClosed >= 5 || hasWatch ? "open" : ""}>
      <summary class="cal-summary">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <strong style="font-size:13px;">Model vs. Live Calibration</strong>
          <span class="badge ${pillCls}">${pillTxt}</span>
          <span class="muted mono" style="font-size:11.5px;">${totClosed} closed trades &middot; ${esc(qcal.total_samples || 0)} live quote checks</span>
        </div>
        <span class="muted" style="font-size:11.5px;">Details &#9662;</span>
      </summary>
      <div class="cal-body">
        ${discRowHtml}
        ${advHtml}
        <div class="table-wrap" style="margin-top:10px;">
          <table class="table-compact">
            <thead>
              <tr>
                <th>Sleeve</th>
                <th class="right">Sample</th>
                <th class="right">Live WR (90% CI) / Model</th>
                <th class="right">Live PF / Model</th>
                <th class="right">Avg Slippage &amp; Fee</th>
                <th class="right">Status</th>
              </tr>
            </thead>
            <tbody>${slvRowsHtml}</tbody>
          </table>
        </div>
        ${qHtml}
      </div>
    </details>`;
}

export function renderAlertsFeedList(alerts) {
  document.getElementById("alertList").innerHTML = (alerts || []).map(a => `
    <div class="alert-item ${esc(a.severity)} ${a.acknowledged ? "ack" : ""}">
      <div class="alert-head">
        <div style="display:flex;align-items:center;gap:8px;">
          <span class="badge ${a.severity === "ACTION" ? "b-entry" : ((a.severity === "WARN" || a.severity === "WARNING") ? "b-approach" : "b-armed")}">${esc(a.severity)}</span>
          <strong>${esc(a.title)}</strong>
        </div>
        <span class="muted mono">${esc(a.created_at)}</span>
      </div>
      <div style="color:var(--text-secondary);line-height:1.45;">${esc(a.message)}</div>
    </div>
  `).join("") || `<div class="muted" style="padding:26px;text-align:center;">No signal events logged yet.</div>`;
}
