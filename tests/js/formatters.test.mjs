import assert from "node:assert/strict";
import test from "node:test";

import {
  GLOSSARY_TIPS,
  badgeClass,
  cleanCopy,
  esc,
  fmtUsd,
  formatTicketHtml,
  humanSetup,
  humanState,
  isBlockedSignal,
  tip,
} from "../../src/options_lab/app/static/js/formatters.js";
import { createLatestGuard } from "../../src/options_lab/app/static/js/api.js";
import { shortSimPct, shortVehicleFlag } from "../../src/options_lab/app/static/js/action_desk.js";
import { renderCardMiniViz } from "../../src/options_lab/app/static/js/charts.js";
import { createDiscoveryModule } from "../../src/options_lab/app/static/js/discovery.js";
import {
  humanChange,
  humanSentiment,
  humanVerdict,
  sentimentBadgeCls,
  verdictBadgeCls,
} from "../../src/options_lab/app/static/js/jdb_feed.js";

test("esc neutralizes HTML and attribute XSS payloads", () => {
  const payload = `<img src=x onerror="alert('xss')"> & 'quotes'`;
  const safe = esc(payload);
  assert.ok(!safe.includes("<img"));
  assert.ok(!safe.includes('"'));
  assert.ok(!safe.includes("'"));
  assert.equal(safe, "&lt;img src=x onerror=&quot;alert(&#39;xss&#39;)&quot;&gt; &amp; &#39;quotes&#39;");
});

test("fmtUsd formats positive, negative, and zero values cleanly", () => {
  assert.equal(fmtUsd(20000), "$20,000");
  assert.equal(fmtUsd(-450), "-$450");
  assert.equal(fmtUsd(0), "$0");
});

test("humanState and isBlockedSignal handle BLOCKED_IV_CAP and negative VRP", () => {
  const ivBlocked = { sleeve: "timeflies", state: "BLOCKED_IV_CAP", payload: { vrp_pts: 2.1 } };
  assert.equal(humanState("BLOCKED_IV_CAP", ivBlocked), "Stand Down · High IV");
  assert.equal(isBlockedSignal(ivBlocked), true);
  assert.equal(badgeClass("BLOCKED_IV_CAP"), "b-invalid");

  const negVrp = { sleeve: "timeflies", state: "ARMED", payload: { vrp_pts: -1.4 } };
  assert.equal(humanState("ARMED", negVrp), "Stand Down · Negative VRP");
  assert.equal(isBlockedSignal(negVrp), true);
});

test("cleanCopy, tip, and formatTicketHtml escape text and expand plain-English labels", () => {
  assert.equal(cleanCopy("APPROACHING_C1_LONG: 1x contracts ((max loss $500))"), "Approaching Trend Breakout: 1 contract (max loss $500)");
  assert.equal(humanSetup("C2_FIB50_SHORT"), "50% Fib Bounce Short");
  assert.ok(GLOSSARY_TIPS.vrp.length > 20);
  const t = tip("vrp", "left");
  assert.ok(t.includes("tip-left") && t.includes("data-tip="));
  const ticket = formatTicketHtml("Leg A <script> | Leg B");
  assert.ok(!ticket.includes("<script>"));
  assert.ok(ticket.includes("&lt;script&gt;"));
});

test("createLatestGuard aborts superseded requests and marks only latest current", () => {
  const guard = createLatestGuard();
  const r1 = guard.next();
  assert.equal(guard.isCurrent(r1.id), true);
  assert.equal(r1.signal.aborted, false);

  const r2 = guard.next();
  assert.equal(r1.signal.aborted, true);
  assert.equal(guard.isCurrent(r1.id), false);
  assert.equal(guard.isCurrent(r2.id), true);
  assert.equal(r2.signal.aborted, false);
});

test("modularized ES modules (charts, action_desk, discovery, jdb_feed) load and format cleanly", () => {
  assert.equal(shortVehicleFlag("EU Option Spread (3x)"), "3x");
  assert.equal(shortVehicleFlag("JDB Original"), "JDB");
  assert.equal(shortSimPct({ available: true, sim_pnl_usd: 120, sim_bp_pct: 12.5 }), "+12.5%");
  assert.equal(shortSimPct({ available: false }), null);

  const mini = renderCardMiniViz({
    signal_key: "k1",
    trigger_price: 100,
    last_price: 105,
    stop_price: 90,
    target_price: 150,
    max_return: { return_on_bp_pct: 120 },
    simulated_pnl: { available: true, sim_pnl_usd: 50, label: "+10%", viz: { kind: "jdb_payoff_track", entry_pos_pct: 18, live_pos_pct: 30 } },
  });
  assert.ok(mini.includes("<svg") && mini.includes("Entry 100"));

  assert.equal(typeof createDiscoveryModule, "function");
  assert.equal(humanSentiment("BULLISH"), "Bullish");
  assert.equal(sentimentBadgeCls("BEARISH"), "b-invalid");
  assert.equal(humanChange("DIRECTION_FLIP"), "Direction Flip");
  assert.equal(humanVerdict("ALIGNED"), "Aligned \u2713");
  assert.equal(verdictBadgeCls("CONFLICT"), "b-invalid");
});
