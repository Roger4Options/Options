/** Pure zero-DOM formatters, HTML escaping, glossary tooltips, and signal labels. */

export const GLOSSARY_TIPS = {
  vrp: "Volatility Risk Premium (IV minus Realized Vol). Positive = options are priced richer than actual movement (good for sellers). Below 0 = hard stand-down.",
  bp: "Buying Power: cash or margin locked by your broker while the trade is open. Return % is measured on this deployed capital.",
  r1: "1R (Risk Unit): fixed % of JDB capital (e.g. 3% × $17k = $510) lost if your hard stop is hit. Futures notional can exceed capital; actual risk = Stop Distance × Point Value. Both Risk (-R) and Target (+R) are measured in multiples of 1R.",
  k1: "K1 Milestone: first profit checkpoint. For JDB Cake+Cherry, close linear shares at K1 and let the option ladder ride.",
  dte: "Days to Expiration: calendar days left until option expiry. TimeFlies exits unconditionally at 2 DTE.",
  ibs: "Internal Bar Strength = (Close - Low) / (High - Low). Below 0.25 means price closed near the bottom of the day's range.",
  rsi2: "2-day Relative Strength Index (0–100). Below 10 inside an uptrend signals sharp short-term washout; above 70 signals bounce completion.",
  beta: "Net Beta Risk: total open Long risk minus total open Short risk across your portfolio.",
  corr: "Correlated Equity Cap (6%): max combined same-direction risk across stocks/ETFs with >= 0.35 rolling 252-day SPY correlation (or >= 0.45 pairwise). Low-correlation positions (e.g. MCD, XLE) are tracked separately as Uncorrelated.",
  pf: "Profit Factor = gross winning dollars divided by gross losing dollars. Above 1.5 is strong; above 2.0 is excellent.",
  secular: "Secular = multi-year structural trend (3–10+ years), like Rolls-Royce or Rheinmetall, rather than a short bounce.",
  golden_pocket: "50%–61.8% Fibonacci bounce zone after a trend breakdown. Entry limit sits at 55% inside the pocket; hard stop sits above at 78% (hysteresis buffer).",
  quick_tp: "Quick 50% TP Rule: if unrealized profit reaches +50% of Buying Power with more than half of DTE remaining, consider taking profits early.",
  live_rr: "Reward-to-Risk ratio recalculated from the current live price. JDB requires at least 5.0x at entry.",
  breadth: "Percentage of watchlist stocks currently trading above their Weekly 20-EMA trend line.",
  haa: "Hybrid Asset Allocation (Dr. Wouter Keller): monthly tactical rotation using EU UCITS ETFs as base collateral under your active options sleeves.",
  tip_canary: "TIP Canary (13612U momentum): when TIP > 0%, HAA stays Offensive in Top-4 ETFs; when TIP <= 0%, HAA rotates 100% into Safe Harbor (IEF or BIL/XEON).",
  jade_lizard: "4-leg defined-risk credit structure (Short Put Spread + Narrow Short Call Spread) that harvests theta with zero upside risk when credit covers the call spread width.",
  upside_risk: "Zero Upside Risk rule: Total Net Credit >= Call Spread Width. Even if the market rockets higher, the trade still finishes at a small profit.",
  vix_curl: "High-volatility crisis handover: stays flat in calm markets (VIX < 25) and enters XSP Put Spread (B1) or 1x MES (B2) when ^VIX curls down >= 5% off its 5-day panic peak.",
};

export const esc = (v) => String(v ?? "")
  .replace(/&/g, "&amp;")
  .replace(/</g, "&lt;")
  .replace(/>/g, "&gt;")
  .replace(/"/g, "&quot;")
  .replace(/'/g, "&#39;")
  .replace(/`/g, "&#96;");

export const safeDecode = (v) => {
  try {
    return decodeURIComponent(String(v ?? ""));
  } catch (_) {
    return String(v ?? "");
  }
};

export const shortTf = (tf) => ({ W: "W", M: "M", D: "D", Weekly: "W", Monthly: "M", Daily: "D" }[tf] || tf || "");

export const tip = (key, align = "") => {
  const text = GLOSSARY_TIPS[key];
  if (!text) return "";
  const cls = align
    ? " " + align
        .split(/\s+/)
        .map(c => c.replace(/[^a-z0-9_-]/gi, ""))
        .filter(Boolean)
        .map(c => (c.startsWith("tip-") ? c : `tip-${c}`))
        .join(" ")
    : "";
  return `<span class="tip-icon${cls}" tabindex="0" data-tip="${esc(text)}" aria-label="${esc(text)}">?</span>`;
};

export const humanCategory = (cat) => {
  const raw = String(cat || "General");
  if (/^Futures_/i.test(raw)) return `CME Futures · ${raw.slice(8).replace(/_/g, " ")}`;
  return raw.replace(/_/g, " ");
};

export const humanInstMode = (m) => ({
  both: "Spreads & Futures",
  auto: "Auto Best Vehicle",
  options: "EU Option Spreads",
  mes: "CME Micros",
  emini: "CME E-Minis",
  jdb_original: "JDB Cake+Cherry",
}[String(m || "").toLowerCase()] || String(m || "").toUpperCase());

export const isBlockedSignal = (s) => {
  if (!s) return false;
  const st = String(s.state || "");
  const pl = s.payload || {};
  if (st.startsWith("BLOCKED_") || st === "INVALIDATED") return true;
  if (s.sleeve === "timeflies" && pl.vrp_pts != null && Number(pl.vrp_pts) < 0) return true;
  return false;
};

export const cleanCopy = (txt) => String(txt || "")
  .replace(/\(\(max loss ([^)]+)\)\)/gi, "(max loss $1)")
  .replace(/\b1x contracts\b/gi, "1 contract")
  .replace(/\bAPPROACHING_C1_LONG:\s*/g, "Approaching Trend Breakout: ")
  .replace(/\bAPPROACHING_C1_SHORT:\s*/g, "Approaching Trend Breakdown: ")
  .replace(/\bNEAR_FLAT_UPPER_BB_SHORT:\s*/g, "Near Upper Band Rejection: ")
  .replace(/\bNEAR_FLAT_LOWER_BB_LONG:\s*/g, "Near Lower Band Pullback: ")
  .replace(/\bNEAR_RR_ARMED_C2:\s*/g, "Near 55% Fib Retracement: ")
  .replace(/\bpointed_roof_blowoff\b/g, "blow-off peak")
  .replace(/\bSTAND_DOWN_NEG_VRP\b/g, "Stand Down (Negative VRP)");

export const fmtUsd = (n) => {
  if (n == null || n === "") return "$0";
  const v = Number(n);
  if (!Number.isFinite(v)) return "—";
  const absStr = Math.abs(v).toLocaleString("en-US", { maximumFractionDigits: 0 });
  return v < 0 ? `-$${absStr}` : `$${absStr}`;
};

export const humanTf = (tf) => {
  const s = shortTf(tf);
  return s === "M" ? "Monthly" : (s === "W" ? "Weekly" : (s === "D" ? "Daily" : s));
};

export const humanTier = (t) => ({
  TIER1: "Confirmed (Tier 1)",
  TIER2: "55% Fib Trap",
  POSSIBLE: "Developing",
  TIMEFLIES: "Weekly Income",
  MR_DAILY: "2-Day Dip",
}[t] || t);

export const humanSetup = (code) => ({
  C1_MA_BREAK_LONG: "Trend MA Breakout",
  C1_MA_BREAK_SHORT: "Trend MA Breakdown",
  C2_FIB50_SHORT: "55% Fib Bounce Short",
  C3_BB_BULL_LONG: "Lower Band Pullback",
  C3_BB_BEAR_SHORT: "Upper Band Rejection",
  C3_C4_TOP_SHORT: "Upper Band + RSI Divergence",
  C4_RSI_DIV_SHORT: "Momentum Divergence",
  TIMEFLIES_5LEG: "Weekly Income Tent",
  RSI2_IBS_LONG: "2-Day Dip Buy (RSI2+IBS)",
  SECULAR_BREAKOUT_LONG: "Multi-Year Breakout",
  SECULAR_PULLBACK_LONG: "Leader Pullback",
  TURNAROUND_RECLAIM_LONG: "Turnaround Reclaim",
  PARABOLIC_EXTENDED_WATCH: "Too Extended — Wait",
  MONITOR: "Monitor Only",
}[code] || String(code || "").replace(/_/g, " "));

export const humanState = (st, s = null) => {
  const pl = (s && s.payload) || {};
  if (s && s.sleeve === "timeflies") {
    if (st === "BLOCKED_NEG_VRP" || (pl.vrp_pts != null && Number(pl.vrp_pts) < 0)) return "Stand Down · Negative VRP";
    if (st === "INVALIDATED" || st === "BLOCKED_IV_CAP") return "Stand Down · High IV";
  }
  if (s && s.sleeve === "mean_reversion" && st === "INVALIDATED" && pl.above_trend === false) {
    return "Stand Down · Bear Trend";
  }
  return ({
    ENTRY_SIGNAL: "Ready to Enter",
    APPROACHING: "Near Trigger",
    ARMED: "Watching",
    INVALIDATED: "Cancelled",
    FILLED: "Filled",
    DISMISSED: "Dismissed",
    BLOCKED_HELD: "Blocked · Held",
    BLOCKED_SECTOR: "Blocked · Sector Full",
    BLOCKED_RISK: "Blocked · Risk Full",
    BLOCKED_OPEN: "Blocked · Cycle Open",
    BLOCKED_NEG_VRP: "Stand Down · Negative VRP",
    BLOCKED_IV_CAP: "Stand Down · High IV",
  }[st] || st);
};

export const humanInstrument = (inst) => ({
  option_spread: "EU Option Spread",
  option_combo: "Option Combo",
  option_4leg: "Jade Lizard 4-Leg",
  option_5leg: "TimeFlies 5-Leg",
  cme_micro_future: "CME Micro",
  cme_emini_future: "CME E-Mini",
  linear_shares: "Linear Shares",
  jdb_original: "JDB Cake+Cherry",
  etf_ucits: "EU UCITS ETF (HAA)",
}[inst] || inst);

export const formatTicketHtml = (raw) => {
  const parts = String(raw || "—").split(/\s*\|\|\s*|\s+\|\s+/).filter(Boolean);
  if (parts.length <= 1) return esc(parts[0] || "—");
  return parts.map(p => `<div class="ticket-line">${esc(p)}</div>`).join("");
};

export const badgeClass = (st) => ({
  ENTRY_SIGNAL: "b-entry",
  APPROACHING: "b-approach",
  ARMED: "b-armed",
  INVALIDATED: "b-invalid",
  FILLED: "b-filled",
  DISMISSED: "b-invalid",
  BLOCKED_HELD: "b-approach",
  BLOCKED_SECTOR: "b-approach",
  BLOCKED_RISK: "b-invalid",
  BLOCKED_OPEN: "b-approach",
  BLOCKED_NEG_VRP: "b-invalid",
  BLOCKED_IV_CAP: "b-invalid",
}[st] || "b-armed");
