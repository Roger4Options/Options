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
