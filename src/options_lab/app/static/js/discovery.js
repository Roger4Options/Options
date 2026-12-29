/**
 * Global Multi-Strategy Opportunity Discovery & Custom Watchlist UI module.
 */

import { esc, humanSetup } from "./formatters.js";
import { createLatestGuard } from "./api.js";

export function renderCustomWatchlistChips(tickers) {
  const cntEl = document.getElementById("customWlCount");
  const host = document.getElementById("customWlChips");
  if (cntEl) cntEl.textContent = String(tickers.length);
  if (!host) return;
  if (!tickers.length) {
    host.innerHTML = `<span class="muted">No custom tickers tracked yet — inspect any global symbol (like <b>RR.L</b>) and click <b>+ Track</b>.</span>`;
    return;
  }
  host.innerHTML = tickers.map(t => {
    const enc = encodeURIComponent(t.symbol);
    return `<span class="badge b-neutral" style="display:inline-flex;align-items:center;gap:6px;padding:4px 8px;">
      <button type="button" class="ghost sm" style="padding:0 2px;min-height:18px;font-weight:700;" data-action="inspect-symbol" data-sym="${enc}">${esc(t.symbol)}</button>
      <span class="muted">${esc(t.category)}</span>
      <button type="button" class="ghost sm" style="padding:0 5px;min-height:18px;font-size:11px;" data-action="manage-custom" data-op="remove" data-sym="${enc}" title="Remove from custom watchlist">&times;</button>
    </span>`;
  }).join("");
}

export function createDiscoveryModule({ api, showToast, openDialog, renderAll, chartGuard, onRenderJdbChart, onResetViz, onMutation }) {
  const inspectGuard = createLatestGuard();
  const searchGuard = createLatestGuard();
  let customBusy = false;

  async function manageCustomTicker(action, symbol, category = "Custom_Discovery", notes = "") {
    if (customBusy) return;
    customBusy = true;
    try {
      if (onMutation) onMutation();
      const res = await api("/api/discovery/watchlist", "POST", { action, symbol, category, notes });
      if (onMutation) onMutation();
      renderAll(res.state, true);
      showToast(action === "add" ? `Added ${symbol} to custom watchlist.` : `Removed ${symbol} from custom watchlist.`, "success");
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      customBusy = false;
    }
  }

  async function openDiscoveryChart(symbol) {
    const req = chartGuard.next();
    if (onResetViz) onResetViz();
    document.getElementById("btnVizFill").style.display = "none";
    document.getElementById("spreadAuditPanel").style.display = "none";
    document.getElementById("vizTitle").textContent = `Loading Chart (${symbol})...`;
    document.getElementById("vizSubtitle").textContent = "";
    document.getElementById("vizMetrics").innerHTML = "";
    document.getElementById("vizLegend").innerHTML = "";
    document.getElementById("vizSvgHost").innerHTML = `<div class="muted" style="padding:36px;text-align:center;">Fetching OHLC bars for ${esc(symbol)}...</div>`;
    document.getElementById("vizTicket").textContent = "";
    openDialog(document.getElementById("vizModal"));
    try {
      const res = await api(`/api/discovery/chart?symbol=${encodeURIComponent(symbol)}`, "GET", null, { signal: req.signal });
      if (!chartGuard.isCurrent(req.id)) return;
      onRenderJdbChart(res.chart);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (!chartGuard.isCurrent(req.id)) return;
      document.getElementById("vizSvgHost").innerHTML = `<div style="color:var(--red);padding:20px;">Error: ${esc(err.message)}</div>`;
    }
  }

  async function inspectGlobalSymbol(symbol) {
    const sym = String(symbol || "").trim().toUpperCase();
    if (!sym) {
      showToast("Enter a ticker or company name first.", "warn");
      return;
    }
    const req = inspectGuard.next();
    const host = document.getElementById("discInspectCard");
    host.innerHTML = `<div class="muted">Analyzing <b>${esc(sym)}</b> across Secular Breakout, JDB (W/M), and Connors RSI(2)+IBS...</div>`;
    try {
      const res = await api("/api/discovery/inspect", "POST", { symbol: sym, refresh_cache: false }, { signal: req.signal });
      if (!inspectGuard.isCurrent(req.id)) return;
      const it = res.item;
      const enc = encodeURIComponent(it.symbol);
      const badgesHtml = (it.badges || []).map(b => `<span class="badge b-entry">${esc(humanSetup(b))}</span>`).join(" ");
      host.innerHTML = `
        <div style="border:1px solid var(--border-strong);border-radius:10px;padding:12px 14px;background:var(--panel-2);">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <strong style="font-size:16px;color:var(--text);">${esc(it.symbol)}</strong>
              <span class="badge b-neutral">${esc(it.exchange)}</span>
              <span class="badge ${it.score >= 70 ? "b-entry" : "b-approach"}">Score ${esc(it.score)}/100</span>
              ${badgesHtml}
            </div>
            <div style="display:flex;gap:6px;">
              <button type="button" class="primary sm" data-action="open-disc-chart" data-sym="${enc}">Chart</button>
              <button type="button" class="success sm" data-action="manage-custom" data-op="add" data-sym="${enc}" data-cat="Custom_Discovery" data-note="${encodeURIComponent(it.summary || "")}">+ Track in Watchlist</button>
            </div>
          </div>
          <div class="mono" style="font-size:12.5px;margin-bottom:6px;">
            Price: <b>${esc(it.close_display)} ${esc(it.display_ccy)}</b> · 1Y: <b style="color:${it.ret_1y_pct >= 0 ? "var(--green)" : "var(--red)"}">${it.ret_1y_pct >= 0 ? "+" : ""}${esc(it.ret_1y_pct)}%</b> · vs 52wH: <b>${esc(it.dist_52w_pct)}%</b> · RSI(2): <b>${esc(it.rsi2)}</b> · IBS: <b>${esc(it.ibs)}</b>
          </div>
          <div style="font-size:12.5px;color:var(--text-secondary);margin-bottom:6px;">${esc(it.summary)}</div>
          <div class="ticket" style="font-size:12px;">${esc(it.execution_ticket)}</div>
        </div>`;
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (!inspectGuard.isCurrent(req.id)) return;
      host.innerHTML = `<div style="color:var(--red);">Could not inspect ${esc(sym)}: ${esc(err.message)}</div>`;
    }
  }

  function bindEvents() {
    document.getElementById("btnDiscSearch").onclick = async () => {
      const q = document.getElementById("discQuery").value.trim();
      if (!q) {
        showToast("Enter a company name or ticker to search.", "warn");
        return;
      }
      const req = searchGuard.next();
      const host = document.getElementById("discSearchHits");
      host.innerHTML = `<span class="muted">Searching global exchanges...</span>`;
      try {
        const res = await api(`/api/discovery/search?q=${encodeURIComponent(q)}`, "GET", null, { signal: req.signal });
        if (!searchGuard.isCurrent(req.id)) return;
        const hits = res.results || [];
        if (!hits.length) {
          host.innerHTML = `<span class="muted">No global matches for "${esc(q)}". Try a Yahoo ticker symbol directly (e.g. RR.L, RHM.DE, GEV).</span>`;
          return;
        }
        host.innerHTML = hits.map(h => {
          const enc = encodeURIComponent(h.symbol);
          return `<button type="button" class="ghost sm" data-action="inspect-symbol" data-sym="${enc}">
            <b>${esc(h.symbol)}</b> · ${esc(h.name)} <span class="muted">(${esc(h.exchange)})</span>
          </button>`;
        }).join("");
      } catch (err) {
        if (err && err.name === "AbortError") return;
        if (!searchGuard.isCurrent(req.id)) return;
        host.innerHTML = `<span style="color:var(--red);">${esc(err.message)}</span>`;
      }
    };

    document.getElementById("btnDiscInspect").onclick = () => {
      const q = document.getElementById("discQuery").value.trim();
      inspectGlobalSymbol(q);
    };
    document.getElementById("discQuery").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        document.getElementById("btnDiscSearch").click();
      }
    });

    document.getElementById("btnRunDiscovery").onclick = async (e) => {
      const btn = e.currentTarget;
      const orig = btn.textContent;
      btn.disabled = true; btn.textContent = "Scanning...";
      const hint = document.getElementById("discStatusHint");
      hint.textContent = "Scanning global universe (parallel Yahoo cache)...";
      try {
        const res = await api("/api/discovery/scan", "POST", {
          universe: document.getElementById("discUniverse").value,
          include_live_screener: document.getElementById("chkDiscScreener").checked,
          refresh_cache: document.getElementById("chkRefresh").checked,
        });
        const rep = res.report;
        const opps = rep.opportunities || [];
        const bSubD = document.getElementById("subBadgeDiscovery");
        if (bSubD) {
          const cnt = rep.counts.opportunities || opps.length;
          bSubD.textContent = String(cnt);
          bSubD.style.display = cnt > 0 ? "inline-flex" : "none";
        }
        hint.textContent = `Scanned ${rep.scanned_count}/${rep.total_candidates} · ${rep.counts.secular_leaders} Multi-Year Leaders · ${rep.counts.jdb_setups} JDB · ${rep.counts.rsi2_ibs_entries} 2-Day Dips`;
        document.getElementById("discBody").innerHTML = opps.map(r => {
          const enc = encodeURIComponent(r.symbol);
          return `<tr>
            <td class="mono"><b>${esc(r.score)}</b></td>
            <td><strong style="color:var(--text);">${esc(r.symbol)}</strong><div class="muted">${esc(r.exchange)} · ${esc(r.category)}</div></td>
            <td><span class="badge ${r.score >= 75 ? "b-entry" : "b-approach"}">${esc(humanSetup(r.primary_opportunity))}</span><div class="muted">${esc(r.summary)}</div></td>
            <td class="mono right"><b>${esc(r.close_display)}</b> <span class="muted">${esc(r.display_ccy)}</span></td>
            <td class="mono right"><b style="color:${r.ret_1y_pct >= 0 ? "var(--green)" : "var(--red)"}">${r.ret_1y_pct >= 0 ? "+" : ""}${esc(r.ret_1y_pct)}%</b><div class="muted">${esc(r.dist_52w_pct)}% vs 52wH</div></td>
            <td class="mono right">${esc(r.rsi2)}</td>
            <td class="mono" style="font-size:11.5px;min-width:210px;overflow-wrap:break-word;">${esc(r.execution_ticket)}</td>
            <td class="right" style="white-space:nowrap;">
              <button type="button" class="primary sm" style="margin-right:4px;" data-action="open-disc-chart" data-sym="${enc}">Chart</button>
              <button type="button" class="success sm" data-action="manage-custom" data-op="add" data-sym="${enc}" data-cat="${encodeURIComponent(r.category || "")}" data-note="${encodeURIComponent(r.summary || "")}">+ Track</button>
            </td>
          </tr>`;
        }).join("") || `<tr><td colspan="8" class="muted" style="text-align:center;padding:24px;">No opportunities matched in this scan.</td></tr>`;
      } catch (err) {
        hint.textContent = `Error: ${err.message}`;
      } finally {
        btn.disabled = false; btn.textContent = orig;
      }
    };
  }

  return { manageCustomTicker, openDiscoveryChart, inspectGlobalSymbol, bindEvents };
}
