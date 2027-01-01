import test from "node:test";
import assert from "node:assert/strict";

import { esc, fmtUsd, humanCategory, humanInstrument, safeDecode, tip } from "../../src/options_lab/app/static/js/formatters.js";
import { api } from "../../src/options_lab/app/static/js/api.js";
import { renderCardMiniViz, renderJournalCurve, renderTimefliesChart } from "../../src/options_lab/app/static/js/charts.js";
import {
  renderHaaMomentumSvg,
  renderJadeLizardPayoffSvg,
  renderStrategyBoardView,
  renderVixCurlSvg,
} from "../../src/options_lab/app/static/js/strategy_board.js";
import { renderPortfolioAndRisk } from "../../src/options_lab/app/static/js/portfolio.js";
import {
  compactOrderChip,
  isFuturesSignal,
  renderActionDeskView,
  renderRadarTableView,
  shortVehicleFlag,
} from "../../src/options_lab/app/static/js/action_desk.js";
import { createVizModalModule } from "../../src/options_lab/app/static/js/viz_modal.js";
import { createBrokerModule, renderBrokerSyncPanel, renderBrokerTopbarPill } from "../../src/options_lab/app/static/js/broker.js";
import { pricingSourceBadge, renderLiveChainCard, renderTwsStatusCard } from "../../src/options_lab/app/static/js/tws_quotes.js";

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
  assert.equal(humanInstrument("option_4leg"), "Jade Lizard 4-Leg");
  assert.equal(humanInstrument("option_combo"), "Option Combo");
  assert.equal(humanInstrument("etf_ucits"), "EU UCITS ETF (HAA)");
  assert.ok(tip("haa").includes("Hybrid Asset Allocation"));
  assert.ok(tip("upside_risk").includes("Zero Upside Risk"));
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
    ], { source: "realized_pnl" });
    const curveHtml = elements.get("journalCurveHost").innerHTML;
    assert.ok(curveHtml.includes("<svg"));
    assert.ok(curveHtml.includes("REALIZED P&amp;L"));
    assert.ok(!curveHtml.includes("NaN"));
    assert.ok(!curveHtml.includes("<img/onerror=x>"));

    // Real IBKR NLV curve shows REAL IBKR NLV badge, Deposits vs Value Change strip, and dashed basis line
    renderJournalCurve([
      { date: "2026-12-26", symbol: "IBKR NLV", pnl: 0, equity: 18400, equity_base: 76500, base_currency: "PLN", deposited_usd: 18400 },
      { date: "2026-12-29", symbol: "IBKR NLV", pnl: 250, equity: 18650, equity_base: 77500, base_currency: "PLN", deposited_usd: 18500, deposit_usd: 100 },
    ], {
      source: "ibkr_nav",
      summary: {
        base_currency: "PLN",
        starting_usd: 18400,
        net_deposits_usd: 100,
        net_deposits_base: 417,
        value_change_usd: 150,
        value_change_base: 583,
        value_change_pct: 0.8,
        has_deposit_data: true,
        has_daily_deposits: true,
        ytd: {
          year: "2026",
          from_date: "2025-12-31",
          to_date: "2026-12-29",
          base_currency: "PLN",
          starting_usd: 5092,
          net_deposits_usd: 8869,
          net_deposits_base: 37000,
          value_change_usd: 4661,
          value_change_base: 19444,
          value_change_pct: 48.9,
          has_deposit_data: true,
        },
      },
    });
    const navHtml = elements.get("journalCurveHost").innerHTML;
    assert.ok(navHtml.includes("REAL IBKR NLV"));
    assert.ok(navHtml.includes("77,500 PLN"));
    assert.ok(navHtml.includes("Deposits"));
    assert.ok(navHtml.includes("Value Change"));
    assert.ok(navHtml.includes("+$150 (+0.8%)"));
    assert.ok(navHtml.includes("YTD 2026"));
    assert.ok(navHtml.includes("+$4,661 (+48.9%)"));
    assert.ok(navHtml.includes("stroke-dasharray=\"4,3\""));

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

test("strategy_board.js renders Playbook, 6 cards, dual USD/PLN HAA detail, and escapes XSS", () => {
  const elements = new Map();
  const makeEl = () => ({ innerHTML: "", textContent: "", style: {} });
  for (const id of ["strategyPlaybookHost", "strategyBoardGrid", "strategyDetailHost"]) {
    elements.set(id, makeEl());
  }
  const origDoc = globalThis.document;
  globalThis.document = { getElementById: (id) => elements.get(id) };
  try {
    const board = {
      playbook_headline: 'All 6 strategies assessed <script>alert(1)</script>',
      playbook_steps: [{ kind: "haa", label: "Month-End HAA", detail: "Rebalance", priority: "high" }],
      settings: { haa_preset: "balanced", haa_ibkr_usd: 20000, haa_ibkr_deposit_usd: 1000, haa_ike_pln: 100000, haa_ike_deposit_pln: 0, usd_pln_rate: 4.0, jl_preset: "fast_21dte" },
      cards: [
        {
          id: "haa",
          name: "HAA Collateral",
          cadence: "Monthly · USD + PLN",
          tone: "green",
          badge: "OFFENSIVE",
          headline: "TIP +3.1% -> SPXS",
          subline: "IBKR $14,700 / IKE 100,000 PLN",
          action_needed: true,
          detail_kind: "haa",
          details: {
            preset: "balanced",
            preset_label: "HAA-Balanced",
            regime: "OFFENSIVE",
            is_defensive: false,
            as_of: "2026-12-26",
            rebalance_label: "Rebalance window OPEN",
            canary_scores_pct: { TIP: 3.1 },
            offensive_scores_pct: { SPY: 12.4, EFA: 8.1, IWM: -2.0 },
            defensive_scores_pct: { IEF: 1.5, BIL: 4.1 },
            selected_symbols: ["SPY"],
            ibkr_haa_usd: 14700,
            ibkr_cash_usd: 6300,
            ibkr_margin_power_usd: 16590,
            ike_total_pln: 100000,
            ike_equiv_usd: 25000,
            allocations: [
              { signal_symbol: "SPY", eu_ucits: "SPXS / SPYL", eu_name: "Invesco S&P 500", weight_pct: 100, momentum_pct: 12.4, ibkr_target_usd: 14700, ibkr_deposit_usd: 700, ike_target_pln: 100000, ike_deposit_pln: 0 },
            ],
          },
        },
        { id: "jdb", name: "JDB Convexity", cadence: "Weekly", tone: "muted", badge: "5 ARMED", headline: "0 ready", subline: "OK", action_needed: false, detail_kind: "filter", details: { armed: 5 } },
      ],
    };

    renderStrategyBoardView({
      board,
      selectedDetailId: "haa",
      activeSleeveFilter: null,
      jdbFeed: { ticker_summary: [{ symbol: "NVDA", verdict: "ALIGNED" }, { symbol: "PLTR", verdict: "CONFLICT" }] },
    });
    const pbHtml = elements.get("strategyPlaybookHost").innerHTML;
    const gridHtml = elements.get("strategyBoardGrid").innerHTML;
    const detHtml = elements.get("strategyDetailHost").innerHTML;

    assert.ok(!pbHtml.includes("<script>"));
    assert.ok(pbHtml.includes("@JDB Feed: 1 aligned · 1 conflict"));
    assert.ok(gridHtml.includes("HAA Collateral"));
    assert.ok(gridHtml.includes("Explore 5 armed"));
    assert.ok(detHtml.includes("SPXS / SPYL"));
    assert.ok(detHtml.includes("100,000 PLN"));
    assert.ok(detHtml.includes("$14,700"));
    assert.ok(detHtml.includes("<svg"));
    assert.ok(!detHtml.includes("NaN"));

    // Verify all 3 standalone inline SVG chart generators produce clean, NaN-free SVG
    const haaSvg = renderHaaMomentumSvg(board.cards[0].details);
    assert.ok(haaSvg.includes("<svg") && haaSvg.includes("TIP") && !haaSvg.includes("NaN"));

    const jlSvg = renderJadeLizardPayoffSvg({
      symbol: "XSP",
      preset: "fast_21dte",
      regime: { spot: 600 },
      ticket: { lots: 1, k_long_put: 575, k_short_put: 590, k_short_call: 610, k_long_call: 614, total_credit_usd: 450 },
    });
    assert.ok(jlSvg.includes("<svg") && jlSvg.includes("Zero Upside Risk") && !jlSvg.includes("NaN"));

    const vcSvg = renderVixCurlSvg({
      vix_threshold: 25,
      vix_5d_peak: 31.2,
      vix_close: 28.4,
      vix_history: [
        { date: "2026-12-01", close: 16.0 },
        { date: "2026-12-15", close: 31.2 },
        { date: "2026-12-26", close: 28.4 },
      ],
    });
    assert.ok(vcSvg.includes("<svg") && vcSvg.includes("Curl Trigger") && !vcSvg.includes("NaN"));

    // Verify UNDERFUNDED Jade Lizard detail drawer renders clear reason and badge
    renderStrategyBoardView({
      board: {
        ...board,
        cards: [
          ...board.cards,
          {
            id: "jade_lizard",
            name: "Jade Lizard",
            cadence: "21→7 DTE · Credit",
            status: "UNDERFUNDED",
            tone: "muted",
            badge: "MIN $3.5K",
            headline: "Account ($2,000) below $3,500 minimum",
            subline: "Requires >= $3,500",
            action_needed: false,
            detail_kind: "jade_lizard",
            details: { symbol: "^GSPC", verdict: "UNDERFUNDED", reasons: ["Switch Jade Lizard Underlying to XSP in Settings, or fund >= $35,000 for SPX."] },
          },
        ],
      },
      selectedDetailId: "jade_lizard",
      activeSleeveFilter: null,
    });
    const jlUnderHtml = elements.get("strategyDetailHost").innerHTML;
    assert.ok(jlUnderHtml.includes("UNDERFUNDED"));
    assert.ok(jlUnderHtml.includes("Switch to XSP"));
    assert.ok(jlUnderHtml.includes("data-action=\"set-jl-symbol\""));
    const gridUnderHtml = elements.get("strategyBoardGrid").innerHTML;
    assert.ok(gridUnderHtml.includes("is-dim"));
    assert.ok(gridUnderHtml.includes('class="sc-subline" title="'));
    assert.equal(typeof createVizModalModule, "function");

    // Verify VIX Curl drawer shows Prolonged Bear badge and action_note
    renderStrategyBoardView({
      board: {
        ...board,
        cards: [
          ...board.cards,
          {
            id: "vix_curl",
            name: "VIX Panic Curl",
            cadence: "Event · Crisis Handover",
            status: "ENTER_VIX_CURL",
            tone: "red",
            badge: "CURL TRIGGERED",
            headline: "VIX 28.0 -> B1 LIVE",
            subline: "Prolonged Bear",
            action_needed: true,
            detail_kind: "vix_curl",
            details: {
              as_of: "2026-12-27",
              spy_close: 510,
              vix_close: 28,
              vix_5d_peak: 31,
              vix_curl_drop_pct: 9.7,
              vix_threshold: 25,
              days_since_126d_high: 72,
              prolonged_bear_threshold: 63,
              is_prolonged_bear: true,
              b1: { status: "ENTER_B1_XSP", action_note: "[PROLONGED BEAR] SELL 1x XSP" },
              b2: { status: "STAND_DOWN_PROLONGED_BEAR", action_note: "Prolonged Bear Guard — skip MES" },
            },
          },
        ],
      },
      selectedDetailId: "vix_curl",
      activeSleeveFilter: null,
    });
    const vcDetailHtml = elements.get("strategyDetailHost").innerHTML;
    assert.ok(vcDetailHtml.includes("PROLONGED BEAR (72d off hi)"));
    assert.ok(vcDetailHtml.includes("Prolonged Bear Guard"));
  } finally {
    globalThis.document = origDoc;
  }
});

test("portfolio.js renders 6-sleeve attribution and respects active vs inactive sleeves", async () => {
  const elements = new Map();
  const makeEl = () => ({ innerHTML: "", textContent: "", style: {} });
  for (const id of [
    "quickBetaStrip",
    "quickPosSummary",
    "quickPosPills",
    "betaExposureBox",
    "posCount",
    "posUnrlHeader",
    "posBody",
    "journalKpis",
    "taxSummaryHost",
    "journalCurveHost",
    "closedBody",
    "calibrationHost",
  ]) {
    elements.set(id, makeEl());
  }
  const origDoc = globalThis.document;
  globalThis.document = { getElementById: (id) => elements.get(id) };
  try {
    renderPortfolioAndRisk({
      state: {
        directional_exposure: {
          long_risk_usd: 500,
          short_risk_usd: 424,
          net_direction: "LONG",
          net_risk_usd: 76,
          equity_dominant_pct: 2,
          cap_pct: 6,
          cap_usd: 1200,
          uncorrelated_risk_usd: 424,
          beta_weighted_net_risk_usd: -940,
          beta_weighted_direction: "SHORT",
          position_correlations: [
            { symbol: "QQQ", direction: "LONG", risk_usd: 500, corr_spy: 0.94, beta_spy: 1.45, is_correlated: true, method: "empirical_252d" },
            { symbol: "MCD", direction: "SHORT", risk_usd: 424, corr_spy: 0.03, beta_spy: 0.03, is_correlated: false, method: "empirical_252d" },
          ],
        },
        stress_scenarios: [
          { id: "crash_10", label: "SPY -10% / VIX +12", spy_shock_pct: -10, vix_shock_pts: 12, pnl_usd: 2100, pnl_pct_acct: 10.5, dominant_driver: "QQQ" },
          { id: "squeeze_10", label: "SPY +10% / VIX -5", spy_shock_pct: 10, vix_shock_pts: -5, pnl_usd: -600, pnl_pct_acct: -3.0, dominant_driver: "QQQ" },
        ],
        model_calibration: {
          total_closed_trades: 12,
          sleeves: [{ sleeve: "timeflies", label: "TimeFlies Income", closed_trades: 12, status: "EARLY_SIGNAL", live_win_rate_pct: 75, model_win_rate_pct: 71, wilson_low_pct: 52, wilson_high_pct: 90, live_pf: 1.8, model_pf: 1.57, live_avg_r: 0.3, avg_slippage_usd: 5, avg_fee_usd: 10, model_fee_usd: 10, drift_flag: "ON_TRACK" }],
          discipline: { in_policy_trades: 10, in_policy_wr_pct: 80, in_policy_avg_r: 0.4, in_policy_pnl_usd: 500, override_trades: 2, override_wr_pct: 50, override_avg_r: -0.2, override_pnl_usd: -80 },
          quote_calibration: { total_samples: 4, by_strategy: [{ strategy: "jade_lizard", samples: 4, avg_mid_diff_usd: -6, avg_worst_slippage_usd: 14, avg_half_spread_pct: 1.9, liquidity_ok_pct: 100 }] },
          advisories: [],
        },
        strategy_board: {
          cards: [
            { id: "haa", status: "OFFENSIVE" },
            { id: "jdb", status: "ARMED" },
            { id: "timeflies", status: "INACTIVE" },
            { id: "mean_reversion", status: "INACTIVE" },
            { id: "jade_lizard", status: "ENTER_JADE_LIZARD" },
            { id: "vix_curl", status: "STAND_DOWN_CALM" },
          ],
        },
      },
      cap: { strategy_mode: "jdb_only", enable_mean_reversion: false },
      jrn: {
        by_sleeve: {
          haa: { open_count: 1, trades: 0, pnl: 0, unrealized_pnl_usd: 120 },
          jdb: { open_count: 1, trades: 1, pnl: 450, unrealized_pnl_usd: 0 },
          timeflies: { open_count: 0, trades: 0, pnl: 0, unrealized_pnl_usd: 0 },
          mean_reversion: { open_count: 0, trades: 0, pnl: 0, unrealized_pnl_usd: 0 },
          jade_lizard: { open_count: 1, trades: 0, pnl: 0, unrealized_pnl_usd: 85 },
          vix_curl: { open_count: 0, trades: 1, pnl: 210, unrealized_pnl_usd: 0 },
        },
        closed_count: 2,
        wins: 2,
        losses: 0,
        total_realized_pnl_usd: 660,
        total_realized_return_pct: 3.3,
        win_rate_pct: 100,
        profit_factor: 99,
        avg_r: 2.1,
        max_drawdown_usd: 0,
        equity_curve: [],
        closed_trades: [
          {
            id: "JDB-2026-09-24-QQQ-IBKRC",
            sleeve: "jdb",
            symbol: "QQQ",
            instrument: "option_spread",
            qty: 1,
            exit_date: "2026-09-24",
            risk_usd: 800,
            buying_power_usd: 800,
            realized_pnl_usd: 323,
            return_pct: 40.4,
            source: "ibkr_flex",
          },
          {
            id: "TF-2026-09-14-XSP-IBKRC",
            sleeve: "timeflies",
            symbol: "XSP",
            instrument: "option_combo",
            qty: 1,
            exit_date: "2026-09-14",
            risk_usd: 0,
            buying_power_usd: 0,
            realized_pnl_usd: 111,
            return_pct: 0,
            source: "ibkr_flex",
          },
        ],
        open_marks: {
          "HAA-2026-12-27-SPXS": {
            live_price: 512.0,
            unrealized_pnl_usd: 120.0,
            unrealized_r: 0.16,
            unrealized_bp_pct: 2.4,
            is_estimate: false,
            mark_note: "DELAYED IBKR TWS mark",
            pricing_source: "ibkr_delayed",
            mark_as_of: "2026-12-29T21:15:00+00:00",
          },
        },
        tax_summary: {
          "2026": {
            year: "2026",
            taxable_trades: 2,
            taxable_pnl_usd: 500,
            taxable_pnl_pln: 2000,
            commissions_usd: 4,
            commissions_pln: 16,
            est_belka_tax_pln: 380,
            ike_taxfree_trades: 1,
            ike_taxfree_pnl_usd: 250,
            ike_taxfree_pnl_pln: 1000,
          },
          ALL: {
            year: "ALL",
            taxable_trades: 2,
            taxable_pnl_usd: 500,
            taxable_pnl_pln: 2000,
            commissions_usd: 4,
            commissions_pln: 16,
            est_belka_tax_pln: 380,
            ike_taxfree_trades: 1,
            ike_taxfree_pnl_usd: 250,
            ike_taxfree_pnl_pln: 1000,
          },
        },
      },
      openPos: [
        {
          id: "HAA-2026-12-27-SPXS",
          sleeve: "haa",
          symbol: "SPXS",
          category: "HAA_Collateral",
          instrument: "etf_ucits",
          direction: "long",
          qty: 10,
          entry_date: "2026-12-27",
          buying_power_usd: 5000,
          risk_usd: 750,
          source: "ibkr_flex",
        },
      ],
      totUnrl: 205,
      unrlCol: "var(--green)",
      unrlValStr: "+$205",
    });
    const kpiHtml = elements.get("journalKpis").innerHTML;
    assert.ok(kpiHtml.includes("HAA"));
    assert.ok(kpiHtml.includes("JDB"));
    assert.ok(kpiHtml.includes("JL"));
    assert.ok(kpiHtml.includes("VIX"));
    assert.ok(elements.get("posBody").innerHTML.includes("TWS MTM"));
    // Inactive TF & MR with 0 open / 0 closed stay uncluttered
    assert.ok(!kpiHtml.includes("TF:"));
    assert.ok(!kpiHtml.includes("MR:"));
    assert.ok(elements.get("posBody").innerHTML.includes('data-action="void-pos"'));
    assert.ok(elements.get("posBody").innerHTML.includes('data-action="edit-pos"'));
    assert.ok(elements.get("posBody").innerHTML.includes(">IBKR<"));
    const expHtml = elements.get("betaExposureBox").innerHTML;
    assert.ok(expHtml.includes("exposure-meter"));
    assert.ok(expHtml.includes("Within cap"));
    assert.ok(expHtml.includes("Uncorr"));
    assert.ok(expHtml.includes("(MCD)"));
    assert.ok(expHtml.includes("SPY &beta;-Wt"));
    assert.ok(expHtml.includes("stress-strip"));
    assert.ok(expHtml.includes("SPY -10% / VIX +12"));
    assert.ok(!expHtml.includes("exposure-bar"));
    const calHtml = elements.get("calibrationHost").innerHTML;
    assert.ok(calHtml.includes("Model vs. Live Calibration"));
    assert.ok(calHtml.includes("In-Policy Trades"));
    assert.ok(calHtml.includes("Rule Overrides"));
    assert.ok(calHtml.includes("jade_lizard"));
    const taxHtml = elements.get("taxSummaryHost").innerHTML;
    assert.ok(taxHtml.includes("Polish PIT-38 / Belka Summary"));
    assert.ok(taxHtml.includes("380 PLN"));
    assert.ok(taxHtml.includes("IKE 0% Tax"));
    assert.ok(taxHtml.includes("year=2026&taxable_only=1"));
    const closedHtml = elements.get("closedBody").innerHTML;
    assert.ok(closedHtml.includes("$800"));
    assert.ok(closedHtml.includes("+40.4%"));
    assert.ok(closedHtml.includes("Option Combo x1"));
    assert.ok(closedHtml.includes(">—<"));
    assert.ok(closedHtml.includes("+$111"));
    assert.ok(!closedHtml.includes("+0%"));

    // Verify IBKR Flex Sync panel, Cash Deployment bar, FX Sync checkbox, and Stale Topbar pill
    const brokerEl = makeEl();
    const topbarEl = makeEl();
    elements.set("brokerSyncBox", brokerEl);
    elements.set("brokerTopbarHost", topbarEl);
    const sampleBrokerStatus = {
      configured: true,
      read_only: true,
      masked_account_id: "U***543",
      last_sync_at: "2026-12-20T12:00:00",
      base_currency: "PLN",
      net_liquidation_base: 80000,
      net_liquidation_usd: 20000,
      usd_to_base_fx: 4.0,
      is_stale: true,
      age_hours: 120,
      pending_changes_count: 2,
      cash_balances: [
        { currency: "USD", ending_cash: 10000, ending_settled_cash: 10000 },
        { currency: "PLN", ending_cash: 25000, ending_settled_cash: 25000 },
      ],
    };
    renderBrokerSyncPanel(
      sampleBrokerStatus,
      {
        masked_account_id: "U***543",
        as_of: "2026-12-26",
        base_currency: "PLN",
        net_liquidation_base: 80000,
        ibkr_usd_total_est: 20000,
        usd_to_base_fx: 4.0,
        new_open_positions: [{ action: "add_open", symbol: "SPXS", sleeve: "haa", detail: "UCITS ETF" }],
        updated_open_positions: [],
        closed_open_positions: [],
        new_closed_trades: [],
        preserved_manual_or_ike_count: 2,
        warnings: [],
      },
      false,
      [{ symbol: "MCD", source: "ibkr_flex", buying_power_usd: 2000 }]
    );
    assert.ok(brokerEl.innerHTML.includes("U***543"));
    assert.ok(brokerEl.innerHTML.includes("80,000 PLN (~$20,000)"));
    assert.ok(brokerEl.innerHTML.includes("FX 4.0000"));
    assert.ok(brokerEl.innerHTML.includes("Capital Allocation:"));
    assert.ok(brokerEl.innerHTML.includes("81%</span> Cash ($16,250)"));
    assert.ok(brokerEl.innerHTML.includes("19%</span> Open Value ($3,750)"));
    assert.ok(brokerEl.innerHTML.includes("broker-alloc-legend"));
    assert.ok(brokerEl.innerHTML.includes("USD 50%"));
    assert.ok(brokerEl.innerHTML.includes("$2,000"));
    assert.ok(!brokerEl.innerHTML.includes("&amp;middot;"));
    assert.ok(brokerEl.innerHTML.includes("Statement 2026-12-26 · IBKR EOD"));
    assert.ok(brokerEl.innerHTML.includes("chkBrokerSyncFx"));
    assert.ok(brokerEl.innerHTML.includes("25,000 PLN"));
    assert.ok(brokerEl.innerHTML.includes("Accept &amp; Apply Sync"));
    assert.ok(brokerEl.innerHTML.includes("2 manual/IKE untouched"));

    // Verify 0-change preview hides zero chips, collapses warnings into <details>, and labels CTA cleanly
    renderBrokerSyncPanel(
      sampleBrokerStatus,
      {
        masked_account_id: "U***543",
        as_of: "2026-12-28",
        base_currency: "PLN",
        net_liquidation_base: 80000,
        ibkr_usd_total_est: 20000,
        usd_to_base_fx: 4.0,
        new_open_positions: [],
        updated_open_positions: [],
        closed_open_positions: [],
        new_closed_trades: [],
        preserved_manual_or_ike_count: 1,
        warnings: ["Skipped 4 zero-value rows"],
      },
      false,
      [{ symbol: "MCD", source: "ibkr_flex", buying_power_usd: 2000 }]
    );
    assert.ok(brokerEl.innerHTML.includes("Positions Up to Date"));
    assert.ok(brokerEl.innerHTML.includes("Update Cash &amp; FX"));
    assert.ok(brokerEl.innerHTML.includes("<details class=\"broker-notes-disclosure\">"));
    assert.ok(!brokerEl.innerHTML.includes("+0 open"));

    renderBrokerTopbarPill(sampleBrokerStatus, true, false);
    assert.ok(topbarEl.innerHTML.includes("IBKR U***543"));
    assert.ok(topbarEl.innerHTML.includes("80,000 PLN (~$20.0k)"));
    assert.ok(topbarEl.innerHTML.includes("4.0000 PLN/USD"));
    assert.ok(topbarEl.innerHTML.includes("2 upd"));
    assert.ok(topbarEl.innerHTML.includes("2 Flex update(s) ready"));
    assert.ok(topbarEl.innerHTML.includes("25,000 PLN"));
    assert.ok(topbarEl.innerHTML.includes('data-action="broker-topbar-preview"'));

    // Verify applySync() preserves checked chkBrokerSyncHaa BEFORE re-rendering innerHTML
    const chkHaa = { checked: true };
    const chkFx = { checked: false };
    elements.set("chkBrokerSyncHaa", chkHaa);
    elements.set("chkBrokerSyncFx", chkFx);
    let sentBody = null;
    const mod = createBrokerModule({
      api: async (url, method, body) => {
        if (url === "/api/broker/preview") {
          return { diff: { masked_account_id: "U***543", as_of: "2026-12-26", base_currency: "PLN", net_liquidation_base: 80000, ibkr_usd_total_est: 20000, usd_to_base_fx: 4.0, new_open_positions: [], updated_open_positions: [], closed_open_positions: [], new_closed_trades: [], preserved_manual_or_ike_count: 0, warnings: [] } };
        }
        sentBody = body;
        return { state: { broker_status: sampleBrokerStatus } };
      },
      showToast: () => {},
      getState: () => ({ broker_status: sampleBrokerStatus, positions: { open_positions: [] } }),
      renderAll: () => {},
    });
    await mod.previewSync();
    chkHaa.checked = true;
    chkFx.checked = false;
    await mod.applySync();
    assert.deepEqual(sentBody, { update_haa_ibkr: true, update_usd_pln: false });
  } finally {
    globalThis.document = origDoc;
  }
});

test("tws_quotes.js & viz_modal.js render Paper TWS status, live chain Greeks, warnings, and Spread Auditor auto-fill", async () => {
  assert.ok(pricingSourceBadge("ibkr_live").includes("LIVE IBKR"));
  assert.ok(pricingSourceBadge("ibkr_delayed").includes("DELAYED IBKR"));
  assert.ok(pricingSourceBadge("bs_estimate").includes("BS EST."));

  const cardOff = renderTwsStatusCard({ installed: false, connected: false, port: 7497, market_data_type: 3, hint: "Install ib_async" });
  assert.ok(cardOff.includes("ib_async NOT INSTALLED"));
  assert.ok(cardOff.includes("127.0.0.1:7497"));

  const cardOn = renderTwsStatusCard({
    installed: true,
    connected: true,
    account_mode: "PAPER",
    masked_account_id: "DU***789",
    port: 4002,
    market_data_type: 1,
    last_check_at: "2026-12-28T14:00:00",
  });
  assert.ok(cardOn.includes("PAPER CONNECTED"));
  assert.ok(cardOn.includes("DU***789"));

  const chainHtml = renderLiveChainCard({
    connected: true,
    account_mode: "PAPER",
    pricing_source: "ibkr_live",
    symbol: "XSP",
    strategy: "jade_lizard",
    underlying_spot: 600,
    price_kind: "credit",
    net_mid: 3.7,
    net_worst: 3.4,
    net_greeks: { delta: 4.5, gamma: -0.02, theta: 18.2, vega: -11.4 },
    liquidity_ok: false,
    oi_ok: false,
    strategy_checks: {
      call_width_pts: 3.0,
      mid_credit_per_lot: 3.7,
      total_credit_usd: 370,
      est_bpr_usd: 1130,
      no_upside_risk: true,
      verdict: "PASS_ZERO_UPSIDE_RISK",
    },
    legs: [
      { label: "Short Put -590P", action: "SELL", qty: 1, expiry: "2027-01-22", bid: 5.1, ask: 5.3, mid: 5.2, iv_pct: 19.5, delta: -0.25, theta: -0.08, open_interest: 45, half_spread_pct: 6.2 },
    ],
    warnings: ["<script>xss</script> wide spread"],
  });
  assert.ok(chainHtml.includes("LIVE IBKR"));
  assert.ok(chainHtml.includes("WIDE SPREAD"));
  assert.ok(chainHtml.includes("LOW OI"));
  assert.ok(chainHtml.includes("Zero Upside Risk PASS"));
  assert.ok(!chainHtml.includes("<script>"));

  // Test Spread Auditor 1-click auto-fill via viz_modal.js
  const elements = new Map();
  const makeEl = (val = "") => ({ value: val, innerHTML: "", textContent: "", style: {}, querySelectorAll: () => [] });
  for (const id of [
    "saKLong", "saKShort", "saLBid", "saLAsk", "saSBid", "saSAsk", "saExpiry",
    "spreadAuditPanel", "spreadPresets", "spreadAuditResult", "spreadLiveChainHost",
    "tfLiveChainBar", "tfLiveChainHost", "vizTitle", "vizSubtitle", "vizTicket",
    "vizMetrics", "vizLegend", "vizSvgHost", "btnPullLiveSpread", "btnPullLiveTf",
    "btnRunSpreadAudit", "btnCloseViz", "btnVizFill",
  ]) {
    elements.set(id, makeEl());
  }
  const origDoc = globalThis.document;
  globalThis.document = { getElementById: (id) => elements.get(id) };
  try {
    const vizMod = createVizModalModule({
      api: async (url) => {
        if (url === "/api/broker/quote-chain") {
          return {
            ok: true,
            chain: {
              connected: true,
              account_mode: "PAPER",
              pricing_source: "ibkr_live",
              symbol: "MCD",
              strategy: "jdb_spread",
              underlying_spot: 280,
              price_kind: "debit",
              net_mid: 3.05,
              net_worst: 3.2,
              net_greeks: { delta: -17, theta: -1.0, vega: 4.0 },
              liquidity_ok: true,
              oi_ok: true,
              strategy_checks: {
                spread_audit: {
                  verdict: "PASS_5X",
                  mid_debit: 3.05,
                  worst_debit: 3.2,
                  rr_mid: 5.56,
                  rr_worst: 5.25,
                  max_half_spread_pct: 2.04,
                  breakeven_mid: 256.95,
                  contracts_1r: 1,
                  total_risk_usd: 305,
                },
              },
              legs: [
                { label: "Long 260P", action: "BUY", qty: 1, expiry: "2027-06-18", bid: 5.4, ask: 5.6, mid: 5.5, iv_pct: 25, delta: -0.34, theta: -0.03, open_interest: 650, half_spread_pct: 1.82 },
                { label: "Short 240P", action: "SELL", qty: 1, expiry: "2027-06-18", bid: 2.4, ask: 2.5, mid: 2.45, iv_pct: 27, delta: -0.17, theta: -0.02, open_interest: 420, half_spread_pct: 2.04 },
              ],
              warnings: [],
            },
          };
        }
        return {};
      },
      openDialog: () => {},
      closeDialog: () => {},
      chartGuard: { next: () => ({ id: 1, signal: null }), isCurrent: () => true },
      getState: () => ({ capital: { jdb_1r_usd: 400 } }),
      onOpenFill: () => {},
    });
    vizMod.renderJdbChart({
      symbol: "MCD",
      direction: "short",
      sleeve: "jdb",
      levels: { live: 280 },
      metrics: {},
      bars: [],
      spread_suggestions: [{ tier_label: "Medium", legs: "260P/240P", long_strike: 260, short_strike: 240, est_debit: 3.1, est_rr: 5.4, contracts_1r: 1, fits_1r: true }],
    });
    await vizMod.pullLiveSpreadQuotes();
    assert.equal(elements.get("saLBid").value, "5.40");
    assert.equal(elements.get("saLAsk").value, "5.60");
    assert.equal(elements.get("saSBid").value, "2.40");
    assert.equal(elements.get("saSAsk").value, "2.50");
    assert.equal(elements.get("saExpiry").value, "2027-06-18");
    assert.ok(elements.get("spreadAuditResult").innerHTML.includes("LIVE IBKR"));
    assert.ok(elements.get("spreadAuditResult").innerHTML.includes("PASS_5X"));
    assert.ok(elements.get("spreadLiveChainHost").innerHTML.includes("Long 260P"));

    // Verify Jade Lizard live chain survives 15s background renderAll()/renderCurrent() re-render
    const sbHost = { innerHTML: "", dataset: { kind: "jade_lizard", chainSig: "XSP:fast_21dte:2027-01-22" } };
    elements.set("sbLiveChainHost", sbHost);
    elements.set("brokerSyncBox", makeEl());
    elements.set("brokerTopbarHost", makeEl());
    const bMod = createBrokerModule({
      api: async () => ({
        ok: true,
        chain: {
          connected: true,
          account_mode: "PAPER",
          pricing_source: "ibkr_delayed",
          symbol: "XSP",
          strategy: "jade_lizard",
          underlying_spot: 739,
          price_kind: "credit",
          net_mid: 1.96,
          net_worst: 1.80,
          net_greeks: { delta: 5.0, theta: 12.0, vega: -8.0 },
          liquidity_ok: true,
          oi_ok: true,
          strategy_checks: { call_width_pts: 6.0, mid_credit_per_lot: 1.96, total_credit_usd: 196, est_bpr_usd: 804, no_upside_risk: false, verdict: "FAIL_UPSIDE_RISK" },
          legs: [{ label: "Short Put -725P", action: "SELL", qty: 1, expiry: "2027-01-22", bid: 3.8, ask: 3.88, mid: 3.84, iv_pct: 14.3, delta: -0.23, theta: -0.08, open_interest: 105, half_spread_pct: 1.04 }],
          warnings: [],
        },
      }),
      showToast: () => {},
      getState: () => ({ broker_status: {}, tws_status: {}, positions: { open_positions: [] } }),
      renderAll: () => {},
    });
    await bMod.quoteStrategyChain("jade_lizard");
    assert.ok(sbHost.innerHTML.includes("Short Put -725P"));
    // Simulate background 15s refresh wiping innerHTML, then calling renderCurrent()
    sbHost.innerHTML = "";
    bMod.renderCurrent();
    assert.ok(sbHost.innerHTML.includes("Short Put -725P"));
    // Switching preset changes chainSig -> stale chain does NOT reappear
    sbHost.innerHTML = "";
    sbHost.dataset.chainSig = "XSP:mid_28dte:2027-01-29";
    bMod.renderCurrent();
    assert.equal(sbHost.innerHTML, "");

    // Connected BS fallback renders PAPER · FALLBACK; empty quotes render NO QUOTES instead of WIDE SPREAD
    const fbHtml = renderLiveChainCard({
      connected: true,
      account_mode: "PAPER",
      pricing_source: "bs_estimate",
      symbol: "XSP",
      strategy: "jade_lizard",
      underlying_spot: 741.9,
      price_kind: "credit",
      net_mid: 4.1,
      net_worst: 3.9,
      net_greeks: { delta: 5.0, theta: 10.0, vega: -8.0 },
      liquidity_ok: true,
      oi_ok: true,
      legs: [{ label: "Short Put -726P", action: "SELL", qty: 2, expiry: "2027-01-15", bid: 3.3, ask: 3.5, mid: 3.4, iv_pct: 18, delta: -0.25, theta: -0.1, open_interest: null, half_spread_pct: 2.9 }],
      warnings: ["0/4 XSP legs received IBKR Bid/Ask quotes"],
    });
    assert.ok(fbHtml.includes("PAPER &middot; FALLBACK"));
    assert.ok(fbHtml.includes("BS EST."));
    const noQuotesHtml = renderLiveChainCard({
      connected: true,
      account_mode: "PAPER",
      pricing_source: "ibkr_delayed",
      symbol: "XSP",
      strategy: "jade_lizard",
      underlying_spot: null,
      price_kind: "credit",
      net_mid: 0,
      net_worst: 0,
      net_greeks: {},
      liquidity_ok: false,
      oi_ok: true,
      legs: [{ label: "Short Put -726P", action: "SELL", qty: 2, expiry: "2027-01-15", bid: null, ask: null, mid: null, iv_pct: null, delta: null, theta: null, open_interest: null, half_spread_pct: null }],
      warnings: [],
    });
    assert.ok(noQuotesHtml.includes("NO QUOTES"));
    assert.ok(!noQuotesHtml.includes("WIDE SPREAD"));
  } finally {
    globalThis.document = origDoc;
  }
});

test("renderRadarTableView renders compact 7-column layout and splits multi-leg order plans", () => {
  const radarEl = { innerHTML: "" };
  const origDoc = globalThis.document;
  globalThis.document = { getElementById: (id) => (id === "radarBody" ? radarEl : null) };
  try {
    renderRadarTableView({
      activeFilter: "ALL",
      radarQuery: "",
      signals: [
        {
          signal_key: "IWM:C2:SHORT",
          symbol: "IWM",
          category: "US_Indices",
          state: "ARMED",
          tier: "TIER2",
          setup_type: "C2_FIB_BOUNCE_SHORT",
          timeframe: "W",
          direction: "short",
          last_price: 267.21,
          trigger_price: 279.22,
          distance_pct: 4.49,
          stop_price: 288.53,
          k1_price: 259.46,
          target_price: 219.94,
          max_return: { return_on_bp_pct: 329.1, max_return_usd: 2962, max_r: 6.4, return_on_acct_pct: 14.8 },
          execution_summary: "Opts: Buy 270P / Sell 235P || Fut: SELL 1x M2K",
          wait_note: "Armed C2 waiting for bounce",
          correlation_risk: { would_breach: true, badge: "Corr Cap (18.9%>6%)", warning: "Cap breached" },
        },
      ],
    });
    const html = radarEl.innerHTML;
    assert.ok(html.includes("IWM"));
    assert.ok(html.includes("267.21 &rarr;"));
    assert.ok(html.includes("279.22"));
    assert.ok(html.includes("radar-order-chip"));
    assert.ok(html.includes("Opts 270P/235P"));
    assert.ok(html.includes("Fut SELL 1x M2K"));
    assert.ok(html.includes("radar-order-details"));
    assert.ok(html.includes("radar-order-leg"));
    assert.ok(html.includes("Opts: Buy 270P / Sell 235P"));
    assert.ok(html.includes("Fut: SELL 1x M2K"));
    assert.ok(html.includes("radar-actions"));
    assert.ok(html.includes(">Fill<"));
    assert.ok(html.includes("Corr Cap (18.9%&gt;6%)"));
    assert.equal((html.match(/<td\b/g) || []).length, 7);

    // Compact chip parser + one-time portfolio guard banner hoisting (no repeated row cap spam!)
    assert.equal(
      compactOrderChip("Opts: Buy 270P / Sell 235P (~180d) (R/R 3.37x, 1x min contract costs $801)"),
      "Opts 270P/235P · 3.37x · $801",
    );
    assert.equal(
      compactOrderChip("Fut: SELL 1x M2K (risk $465, margin $900) · (6.4x)"),
      "Fut SELL 1x M2K · Risk $465 · 6.4x",
    );
    const guardEl = { innerHTML: "" };
    globalThis.document = {
      getElementById: (id) => (id === "radarBody" ? radarEl : (id === "radarGuardBannerHost" ? guardEl : null)),
    };
    renderRadarTableView({
      activeFilter: "ALL",
      radarQuery: "",
      riskBudgetRemaining: 0,
      directionalExposure: { cap_breached: true, equity_dominant_side: "SHORT", equity_dominant_pct: 18.9, cap_pct: 6, cap_usd: 1020 },
      signals: [
        {
          signal_key: "IWM:C2:SHORT",
          symbol: "IWM",
          category: "US_Indices",
          state: "ARMED",
          tier: "TIER2",
          setup_type: "C2_FIB_BOUNCE_SHORT",
          timeframe: "W",
          direction: "short",
          last_price: 267.21,
          trigger_price: 279.22,
          distance_pct: 4.49,
          stop_price: 288.53,
          k1_price: 259.46,
          target_price: 219.94,
          max_return: { return_on_bp_pct: 329.1, max_return_usd: 2962, max_r: 6.4 },
          execution_summary: "Opts: Buy 270P / Sell 235P",
          wait_note: "Waiting",
          correlation_risk: { would_breach: true, badge: "Corr Cap (18.9%>6%)", warning: "Cap breached" },
        },
      ],
    });
    assert.ok(guardEl.innerHTML.includes("Watch-Only"));
    assert.ok(guardEl.innerHTML.includes("Risk Budget $0 (At Cap)"));
    assert.ok(guardEl.innerHTML.includes("Correlated Equity SHORT 18.9%"));
    assert.ok(!radarEl.innerHTML.includes("Corr Cap (18.9%&gt;6%)"));

    // Action desk renders watch-only banner and dims cap-blocked JDB rows
    const deskEls = new Map([
      ["actionGuardBannerHost", { innerHTML: "" }],
      ["actionEmptyHost", { innerHTML: "" }],
      ["actionSplitDesk", { style: {} }],
      ["actionQueueList", { innerHTML: "", querySelector: () => null }],
      ["actionInspector", { innerHTML: "", className: "" }],
    ]);
    globalThis.document = { getElementById: (id) => deskEls.get(id) || null };
    renderActionDeskView({
      queue: [
        {
          signal_key: "XLI:SHORT",
          sleeve: "jdb",
          symbol: "XLI",
          timeframe: "W",
          tier: "TIER1",
          setup_type: "C2_FIB_BOUNCE_SHORT",
          direction: "short",
          state: "APPROACHING",
          last_price: 169.66,
          trigger_price: 171.13,
          distance_pct: 0.87,
          stop_price: 177.33,
          k1_price: 157.63,
          target_price: 133.58,
          execution_summary: "Opts: Buy 165P / Sell 142.5P",
          correlation_risk: { would_breach: true, badge: "Corr Cap", warning: "Cap breached" },
        },
      ],
      armedCount: 5,
      selectedKey: "XLI:SHORT",
      riskBudgetRemaining: 0,
      directionalExposure: { cap_breached: true, equity_dominant_side: "SHORT", equity_dominant_pct: 13.4, cap_pct: 6, cap_usd: 1020 },
    });
    assert.ok(deskEls.get("actionGuardBannerHost").innerHTML.includes("Watch-Only"));
    assert.ok(deskEls.get("actionQueueList").innerHTML.includes("is-cap-blocked"));
    assert.ok(!deskEls.get("actionQueueList").innerHTML.includes("&#9888; Cap"));

    // Restore radarEl mock for subsequent CME futures assertions
    globalThis.document = { getElementById: (id) => (id === "radarBody" ? radarEl : null) };

    // CME Futures filter isolates direct =F futures and CME Micro/E-Mini signals cleanly
    assert.equal(humanCategory("Futures_Energy"), "CME Futures · Energy");
    assert.equal(shortVehicleFlag("CME Micro MCL (2x)"), "MCL 2x");
    assert.equal(shortVehicleFlag("CME MGC (0x · >1R)"), "MGC 0x");
    assert.equal(isFuturesSignal({ symbol: "CL=F", category: "Futures_Energy", payload: {} }), true);
    assert.equal(isFuturesSignal({ symbol: "AAPL", category: "MegaCap_Growth", payload: { recommended_instrument: "option_spread" } }), false);
    renderRadarTableView({
      activeFilter: "FUTURES",
      radarQuery: "",
      signals: [
        {
          signal_key: "CL=F:W",
          symbol: "CL=F",
          category: "Futures_Energy",
          state: "APPROACHING",
          tier: "TIER1",
          setup_type: "C2_FIB50_SHORT",
          timeframe: "W",
          direction: "short",
          last_price: 80.39,
          trigger_price: 82.0,
          distance_pct: 2.0,
          stop_price: 85.0,
          k1_price: 75.0,
          target_price: 62.0,
          execution_summary: "SELL 1x MCL",
          max_return: {
            return_on_bp_pct: 250.0,
            max_return_usd: 4252,
            max_r: 8.3,
            trade_rr: 3.4,
            risk_usd: 1247,
            account_1r_usd: 510,
            risk_in_1r: 2.45,
            exceeds_1r: true,
            live_fut_micro: "MCL",
            live_fut_risk_1x_usd: 1137,
            live_fut_risk_in_1r: 2.23,
            live_fut_exceeds_1r: true,
          },
          payload: { recommended_instrument: "cme_micro_future" },
        },
        { signal_key: "AAPL:W", symbol: "AAPL", category: "MegaCap_Growth", state: "ARMED", tier: "TIER2", setup_type: "C2_FIB50_SHORT", timeframe: "W", direction: "short", last_price: 230, trigger_price: 240, distance_pct: 4.3, stop_price: 250, k1_price: 210, target_price: 180, execution_summary: "Opts: Buy 235P", payload: { recommended_instrument: "option_spread" } },
      ],
    });
    assert.ok(radarEl.innerHTML.includes("CL=F"));
    assert.ok(radarEl.innerHTML.includes("CME Futures · Energy"));
    assert.ok(radarEl.innerHTML.includes("+8.3R (3.4x R/R)"));
    assert.ok(radarEl.innerHTML.includes("Live 1x MCL -2.23R"));
    assert.ok(!radarEl.innerHTML.includes("AAPL"));
  } finally {
    globalThis.document = origDoc;
  }
});
