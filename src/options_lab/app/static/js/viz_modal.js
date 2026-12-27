// Entry & Open-Position Chart Modal + Broker Spread Auditor controller.

import { esc, isBlockedSignal, safeDecode } from "./formatters.js";
import { renderJdbChart as renderJdbChartView, renderTimefliesChart } from "./charts.js";

export function createVizModalModule({
  api,
  openDialog,
  closeDialog,
  chartGuard,
  getState,
  onOpenFill,
}) {
  let vizSignalKey = null;
  let vizChartContext = null;
  let spreadAuditBusy = false;

  function renderJdbChart(c) {
    renderJdbChartView(c, {
      onContext: (ctx) => { vizChartContext = ctx; },
      onApplyPreset: (idx) => applySpreadPreset(idx),
    });
  }

  function applySpreadPreset(idx) {
    if (!vizChartContext || !vizChartContext.spread_suggestions || !vizChartContext.spread_suggestions[idx]) return;
    const s = vizChartContext.spread_suggestions[idx];
    document.getElementById("saKLong").value = s.long_strike;
    document.getElementById("saKShort").value = s.short_strike;
    const estL = Math.max(0.20, +(s.est_debit * 1.45).toFixed(2));
    const estS = Math.max(0.05, +(estL - s.est_debit).toFixed(2));
    document.getElementById("saLBid").value = +(estL * 0.97).toFixed(2);
    document.getElementById("saLAsk").value = +(estL * 1.03).toFixed(2);
    document.getElementById("saSBid").value = +(estS * 0.96).toFixed(2);
    document.getElementById("saSAsk").value = +(estS * 1.04).toFixed(2);
    document.getElementById("spreadAuditResult").textContent = "Preset loaded — replace Bid/Ask with live broker quotes and click Audit.";
  }

  function resetVizLoading(titleText, loadingText) {
    document.getElementById("spreadAuditPanel").style.display = "none";
    document.getElementById("spreadAuditResult").textContent = "";
    document.getElementById("vizTitle").textContent = titleText;
    document.getElementById("vizSubtitle").textContent = "";
    document.getElementById("vizMetrics").innerHTML = "";
    document.getElementById("vizLegend").innerHTML = "";
    document.getElementById("vizSvgHost").innerHTML = `<div class="muted" style="padding:36px;text-align:center;">${esc(loadingText)}</div>`;
    document.getElementById("vizTicket").textContent = "";
  }

  async function openVizModal(encKey) {
    const key = safeDecode(encKey);
    const req = chartGuard.next();
    vizSignalKey = key;
    vizChartContext = null;
    const fillBtn = document.getElementById("btnVizFill");
    const appState = getState();
    const sigObj = appState && (appState.signals || []).find(x => x.signal_key === key);
    const blocked = isBlockedSignal(sigObj);
    fillBtn.style.display = "inline-flex";
    fillBtn.className = blocked ? "warn-override" : "success";
    fillBtn.innerHTML = blocked ? "Override &amp; Fill &#9888;" : "Mark Filled &rarr; Log Trade";
    resetVizLoading("Loading Entry Visualization...", "Fetching OHLC / payoff data...");
    openDialog(document.getElementById("vizModal"));
    try {
      const res = await api(`/api/signals/chart?key=${encodeURIComponent(key)}`, "GET", null, { signal: req.signal });
      if (!chartGuard.isCurrent(req.id)) return;
      const c = res.chart;
      if (c.chart_type === "timeflies_payoff") renderTimefliesChart(c);
      else renderJdbChart(c);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (!chartGuard.isCurrent(req.id)) return;
      document.getElementById("vizSvgHost").innerHTML = `<div style="color:var(--red);padding:20px;">Error: ${esc(err.message)}</div>`;
    }
  }

  async function openPositionVizModal(posId) {
    const req = chartGuard.next();
    vizSignalKey = null;
    vizChartContext = null;
    document.getElementById("btnVizFill").style.display = "none";
    resetVizLoading(`Loading Open Position Chart (${posId})...`, "Fetching live position chart...");
    openDialog(document.getElementById("vizModal"));
    try {
      const res = await api(`/api/positions/chart?id=${encodeURIComponent(posId)}`, "GET", null, { signal: req.signal });
      if (!chartGuard.isCurrent(req.id)) return;
      const c = res.chart;
      if (c.chart_type === "timeflies_payoff") renderTimefliesChart(c);
      else renderJdbChart(c);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (!chartGuard.isCurrent(req.id)) return;
      document.getElementById("vizSvgHost").innerHTML = `<div style="color:var(--red);padding:20px;">Error: ${esc(err.message)}</div>`;
    }
  }

  function resetContext() {
    vizSignalKey = null;
    vizChartContext = null;
  }

  function bindEvents() {
    document.getElementById("btnRunSpreadAudit").onclick = async () => {
      if (!vizChartContext || spreadAuditBusy) return;
      const fields = {
        long_strike: parseFloat(document.getElementById("saKLong").value),
        short_strike: parseFloat(document.getElementById("saKShort").value),
        long_bid: parseFloat(document.getElementById("saLBid").value),
        long_ask: parseFloat(document.getElementById("saLAsk").value),
        short_bid: parseFloat(document.getElementById("saSBid").value),
        short_ask: parseFloat(document.getElementById("saSAsk").value),
      };
      if (Object.values(fields).some(v => !Number.isFinite(v))) {
        document.getElementById("spreadAuditResult").innerHTML = `<span style="color:var(--red)">Please enter valid numbers for all strikes and Bid/Ask quotes.</span>`;
        return;
      }
      spreadAuditBusy = true;
      const appState = getState();
      const risk1r = (appState && appState.capital && appState.capital.jdb_1r_usd) ? appState.capital.jdb_1r_usd : 500;
      try {
        const res = await api("/api/tools/spread-check", "POST", {
          direction: vizChartContext.direction,
          ...fields,
          risk_usd: risk1r,
        });
        const a = res.audit || {};
        const col = String(a.verdict || "").startsWith("PASS") ? "var(--green)" : "var(--red)";
        document.getElementById("spreadAuditResult").innerHTML =
          `<b style="color:${col}">[${esc(a.verdict)}]</b> Mid Debit $${esc(a.mid_debit)} (Worst $${esc(a.worst_debit)}) · R/R <b>${esc(a.rr_mid)}x</b> (Worst ${esc(a.rr_worst)}x) · Half-Spread ${esc(a.max_half_spread_pct)}% · BE ${esc(a.breakeven_mid)} · <b>${esc(a.contracts_1r)}x</b> for 1R ($${esc(a.total_risk_usd)})`;
      } catch (err) {
        document.getElementById("spreadAuditResult").innerHTML = `<span style="color:var(--red)">${esc(err.message)}</span>`;
      } finally {
        spreadAuditBusy = false;
      }
    };

    document.getElementById("btnCloseViz").onclick = () => {
      chartGuard.next();
      closeDialog(document.getElementById("vizModal"));
    };
    document.getElementById("btnVizFill").onclick = () => {
      chartGuard.next();
      closeDialog(document.getElementById("vizModal"));
      if (vizSignalKey && onOpenFill) onOpenFill(encodeURIComponent(vizSignalKey));
    };
  }

  return {
    bindEvents,
    openVizModal,
    openPositionVizModal,
    renderJdbChart,
    applySpreadPreset,
    resetContext,
  };
}
