/**
 * @JDB_trading X/Twitter Monitor & Engine Comparator UI module.
 */

import { esc, humanSetup } from "./formatters.js";

export const humanSentiment = (s) => ({
  BULLISH: "Bullish",
  LEANING_BULLISH: "Leaning Bullish",
  NEUTRAL: "Neutral",
  CAUTIOUS: "Cautious",
  LEANING_BEARISH: "Leaning Bearish",
  BEARISH: "Bearish",
}[s] || s || "Neutral");

export const sentimentBadgeCls = (s) => ({
  BULLISH: "b-entry",
  LEANING_BULLISH: "b-entry",
  BEARISH: "b-invalid",
  LEANING_BEARISH: "b-invalid",
  CAUTIOUS: "b-approach",
}[s] || "b-neutral");

export const humanChange = (c) => ({
  NEW_TICKER: "New Ticker",
  DIRECTION_FLIP: "Direction Flip",
  LEVEL_UPDATE: "Levels Updated",
  EXIT_OR_TRIM: "Trim / Exit",
  POSITION_UPDATE: "Update",
  REITERATED: "Reiterated",
}[c] || c || "Mention");

export const humanVerdict = (v) => ({
  ALIGNED: "Aligned \u2713",
  CONFLICT: "Conflict \u26A0",
  JDB_EARLY: "JDB Early · Monitor",
  MANAGEMENT_UPDATE: "Review Open Trade",
  INFO_WATCH: "Commentary",
  NO_DATA: "No Data",
}[v] || v);

export const verdictBadgeCls = (v) => ({
  ALIGNED: "b-entry",
  CONFLICT: "b-invalid",
  JDB_EARLY: "b-approach",
  MANAGEMENT_UPDATE: "b-approach",
}[v] || "b-neutral");

export function createJdbFeedModule({ api, showToast, renderAll, onMutation }) {
  let jdbCfgPopulated = false;
  let deleteBusy = false;

  function renderJdbFeed(feed) {
    if (!feed) return;
    const cfg = feed.config || {};
    const ov = feed.overall_sentiment || {};
    const posts = feed.posts || [];
    const summary = feed.ticker_summary || [];

    const badge = document.getElementById("subBadgeJdbFeed");
    if (badge) {
      badge.textContent = String(posts.length);
      badge.style.display = posts.length > 0 ? "inline-flex" : "none";
    }

    const sentBadge = document.getElementById("jdbOverallSentBadge");
    if (sentBadge) {
      const sc = Number(ov.avg_score || 0);
      sentBadge.textContent = ov.sample_size
        ? `Sentiment: ${ov.label} (${sc >= 0 ? "+" : ""}${sc})`
        : "No posts tracked yet";
      sentBadge.className = "badge " + (sc >= 10 ? "b-entry" : (sc <= -10 ? "b-invalid" : "b-neutral"));
    }

    const srcBadge = document.getElementById("jdbFeedSourceBadge");
    if (srcBadge) srcBadge.textContent = `Source: ${cfg.active_source || "Manual Paste"}`;

    if (!jdbCfgPopulated) {
      const hEl = document.getElementById("jdbCfgHandle");
      const rEl = document.getElementById("jdbCfgRss");
      const aEl = document.getElementById("jdbCfgAutoAdd");
      if (hEl) hEl.value = cfg.handle || "JDB_trading";
      if (rEl) rEl.value = cfg.rss_feed_url || "";
      if (aEl) aEl.checked = Boolean(cfg.auto_add_to_watchlist);
      jdbCfgPopulated = true;
    }

    const cmpBody = document.getElementById("jdbCompareBody");
    if (cmpBody) {
      cmpBody.innerHTML = summary.map(r => {
        const enc = encodeURIComponent(r.symbol);
        const lv = r.jdb_levels || {};
        const lvBits = [];
        if (lv.entry) lvBits.push(`Entry ${lv.entry}`);
        if (lv.stop) lvBits.push(`SL ${lv.stop}`);
        if (lv.target) lvBits.push(`Tgt ${lv.target}`);
        if (lv.k1) lvBits.push(`K1 ${lv.k1}`);
        if (lv.rr) lvBits.push(`${lv.rr}x R/R`);
        const hints = (r.jdb_setup_hints || []).join(" · ");

        const engLevels = [];
        if (r.engine_trigger) engLevels.push(`Trig ${r.engine_trigger}`);
        if (r.engine_stop) engLevels.push(`SL ${r.engine_stop}`);
        if (r.engine_target) engLevels.push(`Tgt ${r.engine_target}`);
        if (r.engine_rr) engLevels.push(`${r.engine_rr}x`);

        const trackBtn = r.in_watchlist
          ? `<span class="badge b-filled">Tracked &#10003;</span>`
          : `<button type="button" class="success sm" data-action="manage-custom" data-op="add" data-sym="${enc}" data-cat="JDB_X_Feed" data-note="${encodeURIComponent(r.verdict_note || "")}">+ Track</button>`;

        return `<tr>
          <td>
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
              <strong style="font-size:13.5px;color:var(--text);">${esc(r.symbol)}</strong>
              <span class="badge ${r.change_type === "DIRECTION_FLIP" || r.change_type === "EXIT_OR_TRIM" ? "b-invalid" : (r.change_type === "NEW_TICKER" ? "b-entry" : "b-approach")}">${esc(humanChange(r.change_type))}</span>
            </div>
            <div class="muted">${esc(r.change_note)}</div>
          </td>
          <td>
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
              <b>${esc(r.jdb_direction)}</b>
              <span class="badge ${sentimentBadgeCls(r.jdb_sentiment)}">${esc(humanSentiment(r.jdb_sentiment))}</span>
            </div>
            ${hints ? `<div class="muted">${esc(hints)}</div>` : ""}
            ${lvBits.length ? `<div class="mono" style="font-size:11.5px;margin-top:2px;">${esc(lvBits.join(" · "))}</div>` : ""}
          </td>
          <td>
            <div><b>${esc(humanSetup(r.engine_primary))}</b> ${r.engine_close != null ? `<span class="mono muted">(${esc(r.engine_close)} ${esc(r.engine_ccy || "USD")})</span>` : ""}</div>
            ${engLevels.length ? `<div class="mono" style="font-size:11.5px;">${esc(engLevels.join(" · "))}</div>` : ""}
            <div class="muted">${esc(r.engine_summary || "")}</div>
          </td>
          <td>
            <span class="badge ${verdictBadgeCls(r.verdict)}">${esc(humanVerdict(r.verdict))}</span>
            <div class="muted" style="margin-top:3px;max-width:240px;">${esc(r.verdict_note || "")}</div>
          </td>
          <td class="right" style="white-space:nowrap;">
            <button type="button" class="primary sm" style="margin-right:4px;" data-action="open-disc-chart" data-sym="${enc}">Chart</button>
            ${trackBtn}
          </td>
        </tr>`;
      }).join("") || `<tr><td colspan="5" class="muted" style="text-align:center;padding:24px;">Paste a @JDB_trading post above (or configure X/RSS sync) to compare JDB's proposal against your Engine side-by-side.</td></tr>`;
    }

    const listEl = document.getElementById("jdbPostList");
    if (listEl) {
      listEl.innerHTML = posts.map(p => {
        const encId = encodeURIComponent(p.post_id);
        const cmps = (p.comparisons || []).map(c =>
          `<span class="badge ${verdictBadgeCls(c.verdict)}">${esc(c.symbol)} · ${esc(humanVerdict(c.verdict))}</span>`
        ).join(" ");
        const linkHtml = (p.url && p.url.startsWith("https://"))
          ? `<a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer" class="muted" style="text-decoration:underline;">Open post &nearr;</a>`
          : "";
        return `
          <div class="jdb-post-card">
            <div class="jdb-post-head">
              <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;">
                <strong>@${esc(p.handle || "JDB_trading")}</strong>
                <span class="badge ${sentimentBadgeCls(p.sentiment)}">${esc(humanSentiment(p.sentiment))} (${p.sentiment_score >= 0 ? "+" : ""}${esc(p.sentiment_score)})</span>
                <span class="badge b-neutral">${esc(p.direction || "NEUTRAL")}</span>
                <span class="muted mono">${esc((p.posted_at || "").slice(0, 16))}</span>
                ${linkHtml}
              </div>
              <button type="button" class="ghost sm" data-action="delete-jdb-post" data-id="${encId}" title="Remove post">&times;</button>
            </div>
            <div style="font-size:13px;color:var(--text-secondary);line-height:1.5;">${esc(p.text)}</div>
            ${cmps ? `<div style="display:flex;flex-wrap:wrap;gap:6px;">${cmps}</div>` : ""}
          </div>`;
      }).join("") || `<div class="muted" style="padding:22px;text-align:center;">No @JDB_trading posts stored yet.</div>`;
    }
  }

  async function deleteJdbPostItem(postId) {
    if (deleteBusy) return;
    deleteBusy = true;
    try {
      if (onMutation) onMutation();
      const res = await api("/api/jdb-feed/delete", "POST", { post_id: postId });
      if (onMutation) onMutation();
      renderAll(res.state, true);
      showToast("Post removed.", "info");
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      deleteBusy = false;
    }
  }

  function bindEvents() {
    document.getElementById("btnJdbFeedCfgToggle").onclick = (e) => {
      const box = document.getElementById("jdbFeedCfgBox");
      const open = box.style.display === "none";
      box.style.display = open ? "block" : "none";
      e.currentTarget.setAttribute("aria-expanded", open ? "true" : "false");
    };

    document.getElementById("btnJdbCfgSave").onclick = async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true; btn.textContent = "Saving...";
      const msg = document.getElementById("jdbFeedStatusMsg");
      try {
        if (onMutation) onMutation();
        const res = await api("/api/jdb-feed/config", "POST", {
          handle: document.getElementById("jdbCfgHandle").value.trim(),
          rss_feed_url: document.getElementById("jdbCfgRss").value.trim(),
          x_bearer_token: document.getElementById("jdbCfgToken").value.trim(),
          auto_add_to_watchlist: document.getElementById("jdbCfgAutoAdd").checked,
        });
        if (onMutation) onMutation();
        document.getElementById("jdbCfgToken").value = "";
        document.getElementById("jdbFeedCfgBox").style.display = "none";
        document.getElementById("btnJdbFeedCfgToggle").setAttribute("aria-expanded", "false");
        msg.textContent = `Saved feed settings (@${res.config.handle} · ${res.config.active_source}).`;
        jdbCfgPopulated = false;
        renderAll(res.state, true);
      } catch (err) {
        msg.textContent = `Error: ${err.message}`;
      } finally {
        btn.disabled = false; btn.textContent = "Save Feed Settings";
      }
    };

    document.getElementById("btnJdbIngest").onclick = async (e) => {
      const text = document.getElementById("jdbPostInput").value.trim();
      if (!text) {
        showToast("Paste a @JDB_trading post text first.", "warn");
        return;
      }
      const btn = e.currentTarget;
      btn.disabled = true; btn.textContent = "Analyzing...";
      const msg = document.getElementById("jdbFeedStatusMsg");
      msg.textContent = "Parsing tickers, sentiment, changes & running live Engine comparison...";
      try {
        if (onMutation) onMutation();
        const res = await api("/api/jdb-feed/ingest", "POST", {
          text,
          url: document.getElementById("jdbPostUrl").value.trim(),
          auto_add: document.getElementById("jdbPostAutoAdd").checked,
        });
        if (onMutation) onMutation();
        const p = res.post;
        document.getElementById("jdbPostInput").value = "";
        document.getElementById("jdbPostUrl").value = "";
        const addedTxt = (p.auto_added && p.auto_added.length) ? ` · Added to watchlist: ${p.auto_added.join(", ")}` : "";
        msg.textContent = `Analyzed (${humanSentiment(p.sentiment)} · ${(p.tickers || []).length} ticker(s))${addedTxt}.`;
        renderAll(res.state, true);
      } catch (err) {
        msg.textContent = `Error: ${err.message}`;
      } finally {
        btn.disabled = false; btn.textContent = "Analyze & Compare vs Engine";
      }
    };

    document.getElementById("btnJdbFeedSync").onclick = async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true; btn.textContent = "Syncing...";
      const msg = document.getElementById("jdbFeedStatusMsg");
      try {
        const res = await api("/api/jdb-feed/sync", "POST", {});
        msg.textContent = `${res.result.note} (new posts: ${res.result.new_count})`;
        renderAll(res.state);
      } catch (err) {
        msg.textContent = `Error: ${err.message}`;
      } finally {
        btn.disabled = false; btn.textContent = "Sync X / RSS";
      }
    };
  }

  return { renderJdbFeed, deleteJdbPostItem, bindEvents };
}
