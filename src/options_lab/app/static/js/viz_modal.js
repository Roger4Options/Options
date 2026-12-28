// Entry & Open-Position Chart Modal + Broker Spread Auditor + Level 2B Live IBKR Chain controller.

import { esc, isBlockedSignal, safeDecode } from "./formatters.js";
import { renderJdbChart as renderJdbChartView, renderTimefliesChart } from "./charts.js";
import { pricingSourceBadge, renderLiveChainCard } from "./tws_quotes.js";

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
  let vizTfContext = null;
  let spreadAuditBusy = false;

  function renderJdbChart(c) {
    vizTfContext = null;
    const tfBar = document.getElementById("tfLiveChainBar");
    if (tfBar) tfBar.style.display = "none";
    renderJdbChartView(c, {
      onContext: (ctx) => { vizChartContext = ctx; },
      onApplyPreset: (idx) => applySpreadPreset(idx),
    });
  }

  function renderTfWithLiveBar(c) {
    vizChartContext = null;
    vizTfContext = c;
    renderTimefliesChart(c);
    const tfBar = document.getElementById("tfLiveChainBar");
    const tfHost = document.getElementById("tfLiveChainHost");
    if (tfHost) tfHost.innerHTML = "";
    if (tfBar) tfBar.style.display = (c && c.front_expiry && c.back_expiry) ? "block" : "none";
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
    document.getElementById("spreadAuditResult").textContent = "Preset loaded — pull live IBKR quotes or type Bid/Ask and click Audit.";
    const liveHost = document.getElementById("spreadLiveChainHost");
    if (liveHost) liveHost.innerHTML = "";
  }

  function resetVizLoading(titleText, loadingText) {
    document.getElementById("spreadAuditPanel").style.display = "none";
    document.getElementById("spreadAuditResult").textContent = "";
    const liveHost = document.getElementById("spreadLiveChainHost");
    if (liveHost) liveHost.innerHTML = "";
    const tfBar = document.getElementById("tfLiveChainBar");
    if (tfBar) tfBar.style.display = "none";
    const tfHost = document.getElementById("tfLiveChainHost");
    if (tfHost) tfHost.innerHTML = "";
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
    vizTfContext = null;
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
      if (c.chart_type === "timeflies_payoff") renderTfWithLiveBar(c);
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
    vizTfContext = null;
    document.getElementById("btnVizFill").style.display = "none";
    resetVizLoading(`Loading Open Position Chart (${posId})...`, "Fetching live position chart...");
    openDialog(document.getElementById("vizModal"));
    try {
      const res = await api(`/api/positions/chart?id=${encodeURIComponent(posId)}`, "GET", null, { signal: req.signal });
      if (!chartGuard.isCurrent(req.id)) return;
      const c = res.chart;
      if (c.chart_type === "timeflies_payoff") renderTfWithLiveBar(c);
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
    vizTfContext = null;
  }

  function formatAuditSummary(a, pricingSource = null) {
    const col = String(a.verdict || "").startsWith("PASS") ? "var(--green)" : "var(--red)";
    const srcHtml = pricingSource ? `${pricingSourceBadge(pricingSource)} ` : "";
    return `${srcHtml}<b style="color:${col}">[${esc(a.verdict)}]</b> Mid Debit $${esc(a.mid_debit)} (Worst $${esc(a.worst_debit)}) · R/R <b>${esc(a.rr_mid)}x</b> (Worst ${esc(a.rr_worst)}x) · Half-Spread ${esc(a.max_half_spread_pct)}% · BE ${esc(a.breakeven_mid)} · <b>${esc(a.contracts_1r)}x</b> for 1R ($${esc(a.total_risk_usd)})`;
  }

  async function pullLiveSpreadQuotes() {
    if (!vizChartContext || spreadAuditBusy) return;
    const kLong = parseFloat(document.getElementById("saKLong").value);
    const kShort = parseFloat(document.getElementById("saKShort").value);
    if (!Number.isFinite(kLong) || !Number.isFinite(kShort) || kLong <= 0 || kShort <= 0) {
      document.getElementById("spreadAuditResult").innerHTML = `<span style="color:var(--red)">Enter valid Long &amp; Short strikes first.</span>`;
      return;
    }
    const expEl = document.getElementById("saExpiry");
    const expiry = expEl ? String(expEl.value || "").trim() : "";
    const appState = getState();
    const risk1r = (appState && appState.capital && appState.capital.jdb_1r_usd) ? appState.capital.jdb_1r_usd : 500;
    const spot = (vizChartContext.levels && vizChartContext.levels.live) || 0;
    spreadAuditBusy = true;
    const liveHost = document.getElementById("spreadLiveChainHost");
    if (liveHost) liveHost.innerHTML = `<div class="muted" style="margin-top:8px;font-size:12px;">Pulling IBKR option quotes &amp; Greeks...</div>`;
    try {
      const res = await api("/api/broker/quote-chain", "POST", {
        strategy: "jdb_spread",
        symbol: vizChartContext.symbol,
        direction: vizChartContext.direction,
        long_strike: kLong,
        short_strike: kShort,
        expiry,
        spot,
        risk_usd: risk1r,
      }, { timeoutMs: 25000 });
      const ch = res.chain || {};
      const legs = ch.legs || [];
      const lLeg = legs.find(x => x.action === "BUY") || legs[0];
      const sLeg = legs.find(x => x.action === "SELL") || legs[1];
      if (lLeg && lLeg.bid != null && lLeg.ask != null) {
        document.getElementById("saLBid").value = Number(lLeg.bid).toFixed(2);
        document.getElementById("saLAsk").value = Number(lLeg.ask).toFixed(2);
      }
      if (sLeg && sLeg.bid != null && sLeg.ask != null) {
        document.getElementById("saSBid").value = Number(sLeg.bid).toFixed(2);
        document.getElementById("saSAsk").value = Number(sLeg.ask).toFixed(2);
      }
      if (expEl && !expiry && lLeg && lLeg.expiry) expEl.value = lLeg.expiry;
      const audit = ch.strategy_checks && ch.strategy_checks.spread_audit;
      if (audit) {
        document.getElementById("spreadAuditResult").innerHTML = formatAuditSummary(audit, ch.pricing_source);
      } else {
        document.getElementById("spreadAuditResult").innerHTML = `${pricingSourceBadge(ch.pricing_source)} Quotes loaded into Bid/Ask fields.`;
      }
      if (liveHost) liveHost.innerHTML = renderLiveChainCard(ch);
    } catch (err) {
      document.getElementById("spreadAuditResult").innerHTML = `<span style="color:var(--red)">${esc(err.message)}</span>`;
      if (liveHost) liveHost.innerHTML = "";
    } finally {
      spreadAuditBusy = false;
    }
  }

  async function pullLiveTimefliesQuotes() {
    if (!vizTfContext || spreadAuditBusy) return;
    const tfHost = document.getElementById("tfLiveChainHost");
    if (!tfHost) return;
    spreadAuditBusy = true;
    tfHost.innerHTML = `<div class="muted" style="margin-top:8px;font-size:12px;">Pulling live IBKR 5-leg TimeFlies chain &amp; Greeks...</div>`;
    try {
      const res = await api("/api/broker/quote-chain", "POST", {
        strategy: "timeflies",
        signal_key: vizSignalKey || "",
        symbol: vizTfContext.symbol,
        front_expiry: vizTfContext.front_expiry,
        back_expiry: vizTfContext.back_expiry,
        combo_a: vizTfContext.combo_a,
        combo_b: vizTfContext.combo_b,
        lots: vizTfContext.lots || 1,
        spot: vizTfContext.spot || 0,
        iv_pct: (vizTfContext.vol_metrics && vizTfContext.vol_metrics.atm_iv_pct) || 18,
      }, { timeoutMs: 25000 });
      tfHost.innerHTML = renderLiveChainCard(res.chain);
    } catch (err) {
      tfHost.innerHTML = `<div style="margin-top:8px;font-size:12px;color:var(--red);">${esc(err.message)}</div>`;
    } finally {
      spreadAuditBusy = false;
    }
  }

  function bindEvents() {
    const pullBtn = document.getElementById("btnPullLiveSpread");
    if (pullBtn) pullBtn.onclick = pullLiveSpreadQuotes;
    const pullTfBtn = document.getElementById("btnPullLiveTf");
    if (pullTfBtn) pullTfBtn.onclick = pullLiveTimefliesQuotes;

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
        document.getElementById("spreadAuditResult").innerHTML = formatAuditSummary(res.audit || {});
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
    pullLiveSpreadQuotes,
    pullLiveTimefliesQuotes,
    resetContext,
  };
}
