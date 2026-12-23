import test from "node:test";
import assert from "node:assert/strict";

import { esc, fmtUsd, safeDecode, tip } from "../../src/options_lab/app/static/js/formatters.js";
import { api } from "../../src/options_lab/app/static/js/api.js";
import { renderCardMiniViz, renderJournalCurve, renderTimefliesChart } from "../../src/options_lab/app/static/js/charts.js";

test("esc neutralizes backticks, safeDecode survives malformed %, and fmtUsd handles NaN/0", () => {
  assert.equal(esc("`alert(1)`"), "&#96;alert(1)&#96;");
  assert.equal(safeDecode("%E0%A4%A"), "%E0%A4%A");
  assert.equal(safeDecode("SPY%20100"), "SPY 100");
  assert.equal(fmtUsd(NaN), "—");
  assert.equal(fmtUsd("not-a-number"), "—");
  assert.equal(fmtUsd(Infinity), "—");
  assert.equal(fmtUsd(0), "$0");
  assert.equal(fmtUsd(null), "$0");
  const t = tip("vrp", 'down" onclick="alert(1)');
  assert.ok(!t.includes('onclick="alert'));
});

test("api() surfaces ok:false and non-JSON errors cleanly", async () => {
  const origFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () => ({
      ok: false,
      status: 400,
      text: async () => JSON.stringify({ ok: false, error: "Invalid qty" }),
    });
    await assert.rejects(() => api("/api/signals/fill", "POST", { qty: 0 }), /Invalid qty/);

    globalThis.fetch = async () => ({
      ok: true,
      status: 200,
      text: async () => "not-json",
    });
    await assert.rejects(() => api("/api/state"), /invalid json/i);
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("charts.js escapes labels, survives negative equity curves, and guards empty TimeFlies points", () => {
  const elements = new Map();
  const makeEl = () => ({ innerHTML: "", textContent: "", style: {}, querySelectorAll: () => [] });
  for (const id of [
    "journalCurveHost",
    "vizTitle",
    "vizSubtitle",
    "vizTicket",
    "vizMetrics",
    "vizLegend",
    "vizSvgHost",
  ]) {
    elements.set(id, makeEl());
  }
  const origDoc = globalThis.document;
  globalThis.document = { getElementById: (id) => elements.get(id) };
  try {
    // Negative equity curve must not invert Y axis or produce NaN
    renderJournalCurve([
      { date: "2026-12-01", symbol: "<img/onerror=x>", pnl: -500, equity: -500 },
      { date: "2026-12-02", symbol: "SPY", pnl: -200, equity: -700 },
    ]);
    const curveHtml = elements.get("journalCurveHost").innerHTML;
    assert.ok(curveHtml.includes("<svg"));
    assert.ok(!curveHtml.includes("NaN"));
    assert.ok(!curveHtml.includes("<img/onerror=x>"));

    // Empty TimeFlies points must render fallback instead of throwing TypeError on pts[0]
    renderTimefliesChart({
      symbol: "XSP",
      lots: 1,
      spot: 600,
      tp_usd: 90,
      sl_usd: -162,
      deployed_bp_usd: 900,
      points: [],
      breakevens: {},
      vol_metrics: { vrp_pts: 3.2, vrp_pass: true },
    });
    assert.ok(elements.get("vizSvgHost").innerHTML.includes("No 2-DTE payoff points"));

    // Mini-viz escapes sim.label and avoids NaN when viz percentages are missing
    const mini = renderCardMiniViz({
      signal_key: "k1",
      trigger_price: 100,
      last_price: 101,
      stop_price: 95,
      target_price: 130,
      simulated_pnl: { available: true, sim_pnl_usd: 10, label: '<button data-action="close-pos">', viz: { kind: "timeflies_tent" } },
      max_return: { return_on_bp_pct: 0 },
    });
    assert.ok(!mini.includes('<button data-action="close-pos">'));
    assert.ok(!mini.includes("NaN"));
    assert.ok(mini.includes("+0% TP"));
  } finally {
    globalThis.document = origDoc;
  }
});
