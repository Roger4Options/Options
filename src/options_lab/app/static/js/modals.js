// Modal & Drawer controllers: Fill Trade, Close Position, Settings/Custom Strategy, and Bell Drawer.

import { fmtUsd, humanSetup, safeDecode } from "./formatters.js";

export function createModalsModule({ api, showToast, openDialog, closeDialog, getState, renderAll, onMutation }) {
  let fillSignalKey = null;
  let manualFillMeta = null;
  let closePosIdPending = null;
  let voidPosIdPending = null;
  let editPosIdPending = null;
  let editPosSuggestedSig = null;
  let lastSyncedAcct = 20000;
  let lastTierAcct = 20000;
  let syncBusy = false;

  function switchSettingsTab(tab) {
    const isCustom = tab === "custom";
    const pTab = document.getElementById("settingsTabProfile");
    const cTab = document.getElementById("settingsTabCustom");
    const pPane = document.getElementById("settingsPaneProfile");
    const cPane = document.getElementById("settingsPaneCustom");
    if (pTab) {
      pTab.classList.toggle("active", !isCustom);
      pTab.setAttribute("aria-selected", !isCustom ? "true" : "false");
    }
    if (cTab) {
      cTab.classList.toggle("active", isCustom);
      cTab.setAttribute("aria-selected", isCustom ? "true" : "false");
    }
    if (pPane) pPane.style.display = isCustom ? "none" : "block";
    if (cPane) cPane.style.display = isCustom ? "block" : "none";
  }

  async function syncActiveProfile(opts = {}) {
    if (syncBusy) return;
    const triggerBtn = opts.triggerBtn || null;
    const origText = triggerBtn ? triggerBtn.textContent : "";
    syncBusy = true;
    if (triggerBtn) {
      triggerBtn.disabled = true;
      triggerBtn.textContent = "Syncing...";
    }
    try {
      if (onMutation) onMutation();
      const profSel = document.getElementById("profileSelect");
      const stateNow = getState();
      const profile = opts.profile || (profSel && profSel.value) || (stateNow && stateNow.active_profile) || "small_20k";
      const chk = document.getElementById("chkRefresh");
      const refresh_cache = Boolean(opts.refresh_cache ?? (chk && chk.checked));
      await api("/api/sync", "POST", { profile, refresh_cache }, { timeoutMs: 120000 });
      const polled = await api("/api/poll", "POST");
      if (onMutation) onMutation();
      renderAll(polled.state, true);
      if (opts.closeSettings) closeSettingsModal();
      showToast(`Synced all 6 strategies for ${profile}.`, "success");
    } catch (err) {
      showToast(err.message || "Sync failed.", "error");
    } finally {
      syncBusy = false;
      if (triggerBtn) {
        triggerBtn.disabled = false;
        triggerBtn.textContent = origText;
      }
    }
  }

  function openBellDrawer() {
    openDialog(document.getElementById("bellDrawerBackdrop"));
  }
  function closeBellDrawer() {
    closeDialog(document.getElementById("bellDrawerBackdrop"));
  }

  function closeAllModals() {
    document.querySelectorAll(".modal-backdrop.open").forEach(m => closeDialog(m));
    closeBellDrawer();
  }

  function syncFillComboVisibility() {
    const isTf = document.getElementById("fInstrument").value === "option_5leg";
    document.getElementById("tfComboBpBox").style.display = isTf ? "block" : "none";
  }

  function recalcComboBp() {
    const a = parseFloat(document.getElementById("fComboABp").value) || 0;
    const b = parseFloat(document.getElementById("fComboBBp").value) || 0;
    const tot = Math.round((a + b) * 100) / 100;
    if (tot > 0) {
      const tp = Math.round(tot * 0.10);
      const sl = Math.round(tot * 0.18);
      document.getElementById("fBp").value = Math.round(tot);
      document.getElementById("fRisk").value = sl;
      document.getElementById("tfComboSummary").innerHTML =
        `Total BP: <b style="color:var(--text);">${fmtUsd(tot)}</b> · <span style="color:var(--green);">+10% TP: +${fmtUsd(tp)}</span> · <span style="color:var(--red);">-18% SL: -${fmtUsd(sl)}</span>`;
    } else {
      document.getElementById("tfComboSummary").textContent = "Enter Combo A & Combo B BP to auto-sum Total BP & -18% SL";
    }
  }

  function openFillModal(encKey) {
    const appState = getState();
    const key = safeDecode(encKey);
    const sig = ((appState && appState.signals) || []).find(s => s.signal_key === key);
    if (!sig) return;
    fillSignalKey = key;
    manualFillMeta = null;
    const pl = sig.payload || {};
    const execSummary = String(sig.execution_summary || "");
    document.getElementById("fillTitle").textContent = `Log Filled Trade: ${sig.symbol} (${humanSetup(sig.setup_type)})`;
    document.getElementById("fillTicketPreview").textContent = execSummary;
    const instSel = document.getElementById("fInstrument");
    const instVal = pl.recommended_instrument || (sig.sleeve === "timeflies" ? "option_5leg" : "option_spread");
    if ([...instSel.options].some(o => o.value === instVal)) {
      instSel.value = instVal;
    } else {
      instSel.value = sig.sleeve === "timeflies" ? "option_5leg" : "option_spread";
    }
    const rawRecQty = pl.recommended_qty != null ? Number(pl.recommended_qty) : (pl.recommended_lots != null ? Number(pl.recommended_lots) : 1);
    document.getElementById("fQty").value = Number.isFinite(rawRecQty) ? rawRecQty : 1;
    const mr = sig.max_return || {};
    const liveFutRisk = (mr.live_fut_risk_1x_usd != null && sig.tier !== "TIER2" && (instVal === "cme_micro_future" || instVal === "cme_emini_future"))
      ? Number(mr.live_fut_risk_1x_usd)
      : null;
    if (liveFutRisk != null && mr.live_fut_exceeds_1r) {
      document.getElementById("fillTicketPreview").textContent =
        `⚠ WARNING: Live 1x ${mr.live_fut_micro || "Future"} stop risk at current price is ${fmtUsd(liveFutRisk)} (${mr.live_fut_risk_in_1r}R > 1R=${fmtUsd(mr.account_1r_usd)}). ${execSummary}`;
    } else if (rawRecQty <= 0) {
      document.getElementById("fillTicketPreview").textContent = `⚠ WARNING: Recommended size is 0 (1 share/contract exceeds your 1R risk budget). Adjust quantity >= 1 only if overriding intentionally. ${execSummary}`;
    }
    const recBp = pl.recommended_bp_usd ?? pl.deployed_bp_usd ?? pl.default_risk_usd ?? 500;
    const recRisk = liveFutRisk != null
      ? Math.max(liveFutRisk, Number(pl.recommended_risk_usd ?? 0))
      : (pl.recommended_risk_usd ?? pl.risk_usd ?? pl.default_risk_usd ?? 500);
    document.getElementById("fBp").value = Math.round(Number(recBp) || 0);
    document.getElementById("fRisk").value = Math.round(Number(recRisk) || 0);
    document.getElementById("fComboABp").value = "";
    document.getElementById("fComboBBp").value = "";
    document.getElementById("fEntry").value = sig.last_price ?? sig.trigger_price ?? 0;
    document.getElementById("fStop").value = sig.stop_price ?? 0;
    document.getElementById("fNotes").value = execSummary.slice(0, 180);
    syncFillComboVisibility();
    recalcComboBp();
    openDialog(document.getElementById("fillModal"));
  }

  function openManualFillModal(spec) {
    if (!spec || !spec.symbol) return;
    fillSignalKey = null;
    manualFillMeta = {
      symbol: spec.symbol,
      sleeve: spec.sleeve || "timeflies",
      category: spec.category || "Strategy_Board",
      direction: spec.direction || "neutral",
      exit_by_date: spec.exit_by_date || "",
      model_entry_cost_usd: spec.model_entry_cost_usd,
      model_target_r: spec.model_target_r,
      model_entry_iv_pct: spec.model_entry_iv_pct,
      model_entry_vrp_pts: spec.model_entry_vrp_pts,
      rule_flags: Array.isArray(spec.rule_flags) ? spec.rule_flags : undefined,
    };
    document.getElementById("fillTitle").textContent = `Log Filled Trade: ${spec.symbol} (${spec.label || spec.category || "Strategy"})`;
    document.getElementById("fillTicketPreview").textContent = spec.notes || "";
    const instSel = document.getElementById("fInstrument");
    if (spec.instrument && [...instSel.options].some(o => o.value === spec.instrument)) {
      instSel.value = spec.instrument;
    } else {
      instSel.value = "option_4leg";
    }
    document.getElementById("fQty").value = Math.max(1, Math.round(Number(spec.qty) || 1));
    document.getElementById("fBp").value = Math.round(Number(spec.buying_power_usd) || 0);
    document.getElementById("fRisk").value = Math.round(Number(spec.risk_usd) || 0);
    document.getElementById("fComboABp").value = "";
    document.getElementById("fComboBBp").value = "";
    document.getElementById("fEntry").value = spec.entry_price ?? 0;
    document.getElementById("fStop").value = spec.stop_price ?? 0;
    document.getElementById("fNotes").value = String(spec.notes || "").slice(0, 220);
    syncFillComboVisibility();
    recalcComboBp();
    openDialog(document.getElementById("fillModal"));
  }

  function closePos(id) {
    closePosIdPending = id;
    voidPosIdPending = null;
    document.getElementById("closePosTitle").textContent = `Close Position ${id}`;
    document.getElementById("closePosSubtitle").textContent = "Record your realized net PnL (after broker commissions) to log this trade in the Journal.";
    const pnlRow = document.getElementById("closePosPnl")?.closest(".form-row");
    if (pnlRow) pnlRow.style.display = "block";
    document.getElementById("closePosPnl").value = "0";
    const okBtn = document.getElementById("btnConfirmClosePos");
    if (okBtn) {
      okBtn.textContent = "Close & Log PnL";
      okBtn.className = "danger";
    }
    openDialog(document.getElementById("closePosModal"));
  }

  function voidPos(id) {
    voidPosIdPending = id;
    closePosIdPending = null;
    document.getElementById("closePosTitle").textContent = `Void / Delete Open Position ${id}`;
    document.getElementById("closePosSubtitle").textContent = "Remove this mistyped or test open position cleanly without recording realized PnL or polluting your Closed Trades / Tax CSV.";
    const pnlRow = document.getElementById("closePosPnl")?.closest(".form-row");
    if (pnlRow) pnlRow.style.display = "none";
    const okBtn = document.getElementById("btnConfirmClosePos");
    if (okBtn) {
      okBtn.textContent = "Delete Mistyped Trade";
      okBtn.className = "danger";
    }
    openDialog(document.getElementById("closePosModal"));
  }

  function editPos(id) {
    const appState = getState();
    const openList = (appState && appState.positions && appState.positions.open_positions) || [];
    const pos = openList.find(p => p.id === id);
    if (!pos) return;
    editPosIdPending = id;
    const sigs = (appState && appState.signals) || [];
    editPosSuggestedSig = sigs.find(
      s => String(s.symbol || "").toUpperCase() === String(pos.symbol || "").toUpperCase() && (Number(s.stop_price) > 0 || Number(s.target_price) > 0)
    ) || null;
    document.getElementById("editPosTitle").textContent = `Edit ${pos.symbol} (${pos.id})`;
    const slvSel = document.getElementById("eSleeve");
    if (slvSel && [...slvSel.options].some(o => o.value === pos.sleeve)) slvSel.value = pos.sleeve;
    document.getElementById("eStop").value = pos.stop_price != null && Number(pos.stop_price) > 0 ? String(pos.stop_price) : "";
    document.getElementById("eK1").value = pos.k1_price != null && Number(pos.k1_price) > 0 ? String(pos.k1_price) : "";
    document.getElementById("eTarget").value = pos.target_price != null && Number(pos.target_price) > 0 ? String(pos.target_price) : "";
    document.getElementById("eNotes").value = String(pos.notes || "");
    const sugRow = document.getElementById("editPosSuggestRow");
    if (sugRow) {
      if (editPosSuggestedSig) {
        sugRow.style.display = "block";
        document.getElementById("editPosSuggestText").textContent =
          `Radar match: SL ${editPosSuggestedSig.stop_price || "—"} / K1 ${editPosSuggestedSig.k1_price || "—"} / Target ${editPosSuggestedSig.target_price || "—"}`;
      } else {
        sugRow.style.display = "none";
      }
    }
    openDialog(document.getElementById("editPosModal"));
  }

  function updateCustomVisibility() {
    const st = document.getElementById("cStrategy").value;
    document.getElementById("rowTfCap").style.display = st === "both" ? "block" : "none";
    document.getElementById("rowTfBp").style.display = (st === "both" || st === "timeflies") ? "block" : "none";
    document.getElementById("rowJdbRisk").style.display = (st === "both" || st === "jdb" || st === "mean_reversion") ? "block" : "none";
    document.getElementById("rowJdbInst").style.display = (st === "both" || st === "jdb") ? "block" : "none";
    document.getElementById("rowEnableMr").style.display = st === "mean_reversion" ? "none" : "block";
  }

  function updateTierHint() {
    const hintEl = document.getElementById("cTierHint");
    if (!hintEl) return;
    const acct = parseFloat(document.getElementById("cAccount").value) || 0;
    if (acct > 0 && acct < 3000) {
      hintEl.textContent = "Micro tier (< $3k): HAA Collateral (UCITS ETFs) fits cleanly; TimeFlies ($3k+), Jade Lizard ($3.5k+), and VIX Curl ($5k+) stay muted until funded.";
    } else if (acct <= 35000) {
      hintEl.textContent = "Small-Account Barbell tier (<= $35k): TimeFlies + JDB + HAA + Jade Lizard (XSP) + VIX Curl.";
    } else if (acct < 100000) {
      hintEl.textContent = "Pure JDB tier (> $35k): TimeFlies defaults OFF (small-account bridge only); JDB + HAA + Jade Lizard + VIX Curl stay active.";
    } else {
      hintEl.textContent = "Large / Institutional tier (>= $100k): Pure JDB (E-mini / Original Cake+Cherry) + HAA + Jade Lizard on SPX (^GSPC) + VIX Curl; TimeFlies OFF.";
    }
  }

  function handleAccountTierChange(applyDefaults) {
    const acctEl = document.getElementById("cAccount");
    const acct = parseFloat(acctEl ? acctEl.value : "") || 0;
    const haaEl = document.getElementById("cHaaIbkrUsd");
    if (haaEl && acct > 0) {
      const curHaa = parseFloat(haaEl.value);
      if (!Number.isFinite(curHaa) || Math.abs(curHaa - lastSyncedAcct) < 1) {
        haaEl.value = String(Math.round(acct));
      }
    }
    if (applyDefaults && acct > 0) {
      const stEl = document.getElementById("cStrategy");
      const jlSymEl = document.getElementById("cJlSymbol");
      if (stEl && acct > 35000 && lastTierAcct <= 35000 && stEl.value === "both") {
        stEl.value = "jdb";
        updateCustomVisibility();
      }
      if (jlSymEl) {
        if (acct >= 100000 && lastTierAcct < 100000) jlSymEl.value = "^GSPC";
        else if (acct < 35000 && lastTierAcct >= 35000) jlSymEl.value = "XSP";
      }
      lastTierAcct = acct;
    }
    if (acct > 0) lastSyncedAcct = acct;
    updateTierHint();
  }

  function openSettingsModal() {
    const appState = getState();
    const cap = (appState && appState.capital) || {};
    if (cap.total_account_usd != null) document.getElementById("cAccount").value = Math.round(Number(cap.total_account_usd) || 0);
    const tfSleeveVal = cap.timeflies_cash_sleeve_usd ?? cap.timeflies_sleeve_usd;
    if (tfSleeveVal != null) document.getElementById("cTfCap").value = Math.round(Number(tfSleeveVal) || 0);
    if (cap.timeflies_target_bp_usd != null) document.getElementById("cTfBp").value = Math.round(Number(cap.timeflies_target_bp_usd) || 0);
    if (cap.jdb_risk_pct != null && Number(cap.jdb_risk_pct) > 0) {
      document.getElementById("cJdbRisk").value = Number(cap.jdb_risk_pct).toFixed(1);
    } else if (cap.jdb_1r_usd && cap.jdb_sleeve_usd) {
      document.getElementById("cJdbRisk").value = ((cap.jdb_1r_usd / cap.jdb_sleeve_usd) * 100).toFixed(1);
    }
    if (cap.jdb_instrument_mode) document.getElementById("cJdbInst").value = cap.jdb_instrument_mode;
    if (cap.strategy_mode) {
      const sm = cap.strategy_mode === "barbell" ? "both" : (cap.strategy_mode === "jdb_only" ? "jdb" : (cap.strategy_mode === "timeflies_only" ? "timeflies" : "mean_reversion"));
      document.getElementById("cStrategy").value = sm;
    }
    if (cap.enable_mean_reversion != null) document.getElementById("cEnableMr").checked = Boolean(cap.enable_mean_reversion);
    const wlSel = document.getElementById("cWatchlist");
    if (wlSel && appState && appState.active_watchlist) {
      const targetWl = String(appState.active_watchlist);
      if ([...wlSel.options].some(o => o.value === targetWl)) wlSel.value = targetWl;
    }
    const sbCfg = (appState && appState.strategy_board && appState.strategy_board.settings) || {};
    const setVal = (id, val) => {
      const el = document.getElementById(id);
      if (el && val != null) el.value = String(val);
    };
    setVal("cHaaPreset", sbCfg.haa_preset || "balanced");
    setVal("cJlPreset", sbCfg.jl_preset || "fast_21dte");
    setVal("cJlSymbol", sbCfg.jl_symbol || "XSP");
    setVal("cHaaIbkrUsd", sbCfg.haa_ibkr_usd ?? cap.total_account_usd ?? 20000);
    setVal("cHaaIbkrDep", sbCfg.haa_ibkr_deposit_usd ?? 1000);
    setVal("cHaaIkePln", sbCfg.haa_ike_pln ?? 100000);
    setVal("cHaaIkeDep", sbCfg.haa_ike_deposit_pln ?? 0);
    setVal("cUsdPlnRate", sbCfg.usd_pln_rate ?? 4.0);
    lastSyncedAcct = parseFloat(document.getElementById("cAccount").value) || 20000;
    lastTierAcct = lastSyncedAcct;
    updateCustomVisibility();
    updateTierHint();
    const isCustomActive = Boolean(appState && String(appState.active_profile || "").startsWith("custom_"));
    switchSettingsTab(isCustomActive ? "custom" : "profile");
    openDialog(document.getElementById("settingsModal"));
  }

  function closeSettingsModal() {
    closeDialog(document.getElementById("settingsModal"));
  }

  function bindEvents() {
    document.getElementById("btnBell").onclick = openBellDrawer;
    document.getElementById("btnCloseDrawer").onclick = closeBellDrawer;
    document.getElementById("bellDrawerBackdrop").addEventListener("click", (e) => {
      if (e.target.id === "bellDrawerBackdrop") closeBellDrawer();
    });
    document.querySelectorAll(".modal-backdrop").forEach(backdrop => {
      backdrop.addEventListener("click", (e) => {
        if (e.target === backdrop) closeDialog(backdrop);
      });
    });

    document.getElementById("fInstrument").onchange = syncFillComboVisibility;
    document.getElementById("fComboABp").oninput = recalcComboBp;
    document.getElementById("fComboBBp").oninput = recalcComboBp;

    document.getElementById("btnCancelFill").onclick = () => closeDialog(document.getElementById("fillModal"));
    document.getElementById("btnConfirmFill").onclick = async (e) => {
      const btn = e.currentTarget;
      if (btn.disabled) return;
      const qtyVal = parseInt(document.getElementById("fQty").value, 10);
      if (!Number.isFinite(qtyVal) || qtyVal < 1) {
        showToast("Quantity must be at least 1 to log a filled trade (recommended size was 0).", "error");
        return;
      }
      const bpVal = parseFloat(document.getElementById("fBp").value);
      const riskVal = parseFloat(document.getElementById("fRisk").value);
      const entryVal = parseFloat(document.getElementById("fEntry").value);
      const stopVal = parseFloat(document.getElementById("fStop").value);
      if (!Number.isFinite(bpVal) || bpVal < 0 || !Number.isFinite(riskVal) || riskVal < 0) {
        showToast("Buying Power and Risk must be valid non-negative numbers.", "error");
        return;
      }
      const origTxt = btn.textContent;
      btn.disabled = true;
      btn.textContent = "Saving...";
      try {
        if (onMutation) onMutation();
        const comboA = parseFloat(document.getElementById("fComboABp").value) || 0;
        const comboB = parseFloat(document.getElementById("fComboBBp").value) || 0;
        let res;
        if (fillSignalKey) {
          res = await api("/api/signals/fill", "POST", {
            signal_key: fillSignalKey,
            instrument: document.getElementById("fInstrument").value,
            qty: qtyVal,
            buying_power_usd: bpVal,
            combo_a_bp_usd: comboA > 0 ? comboA : undefined,
            combo_b_bp_usd: comboB > 0 ? comboB : undefined,
            risk_usd: riskVal,
            entry_price: Number.isFinite(entryVal) ? entryVal : 0,
            stop_price: Number.isFinite(stopVal) ? stopVal : 0,
            notes: document.getElementById("fNotes").value,
          });
        } else if (manualFillMeta) {
          res = await api("/api/positions/add", "POST", {
            ...manualFillMeta,
            instrument: document.getElementById("fInstrument").value,
            qty: qtyVal,
            buying_power_usd: bpVal,
            risk_usd: riskVal,
            entry_price: Number.isFinite(entryVal) ? entryVal : 0,
            stop_price: Number.isFinite(stopVal) ? stopVal : 0,
            notes: document.getElementById("fNotes").value,
          });
        } else {
          throw new Error("No active signal or manual trade selected.");
        }
        if (onMutation) onMutation();
        manualFillMeta = null;
        closeDialog(document.getElementById("fillModal"));
        renderAll(res.state, true);
        showToast("Trade logged in Portfolio.", "success");
      } catch (err) {
        showToast(err.message, "error");
      } finally {
        btn.disabled = false;
        btn.textContent = origTxt;
      }
    };

    document.getElementById("btnCancelClosePos").onclick = () => {
      closePosIdPending = null;
      voidPosIdPending = null;
      closeDialog(document.getElementById("closePosModal"));
    };
    const cancelEditBtn = document.getElementById("btnCancelEditPos");
    if (cancelEditBtn) {
      cancelEditBtn.onclick = () => {
        editPosIdPending = null;
        editPosSuggestedSig = null;
        closeDialog(document.getElementById("editPosModal"));
      };
    }
    const applyRadarBtn = document.getElementById("btnApplyRadarLevels");
    if (applyRadarBtn) {
      applyRadarBtn.onclick = () => {
        if (!editPosSuggestedSig) return;
        if (Number(editPosSuggestedSig.stop_price) > 0) document.getElementById("eStop").value = String(editPosSuggestedSig.stop_price);
        if (Number(editPosSuggestedSig.k1_price) > 0) document.getElementById("eK1").value = String(editPosSuggestedSig.k1_price);
        if (Number(editPosSuggestedSig.target_price) > 0) document.getElementById("eTarget").value = String(editPosSuggestedSig.target_price);
        showToast("Loaded Radar Stop / K1 / Target levels — click Save Changes to apply.", "info");
      };
    }
    const saveEditBtn = document.getElementById("btnSaveEditPos");
    if (saveEditBtn) {
      saveEditBtn.onclick = async (e) => {
        if (!editPosIdPending) return;
        const btn = e.currentTarget;
        const orig = btn.textContent;
        btn.disabled = true;
        btn.textContent = "Saving...";
        try {
          if (onMutation) onMutation();
          const parseOpt = (elId) => {
            const raw = String(document.getElementById(elId)?.value || "").trim();
            if (!raw) return "";
            const n = parseFloat(raw);
            if (!Number.isFinite(n) || n < 0) throw new Error(`Invalid price in ${elId}`);
            return n;
          };
          const res = await api("/api/positions/edit", "POST", {
            id: editPosIdPending,
            sleeve: document.getElementById("eSleeve").value,
            stop_price: parseOpt("eStop"),
            k1_price: parseOpt("eK1"),
            target_price: parseOpt("eTarget"),
            notes: document.getElementById("eNotes").value,
          });
          if (onMutation) onMutation();
          const savedId = editPosIdPending;
          editPosIdPending = null;
          editPosSuggestedSig = null;
          closeDialog(document.getElementById("editPosModal"));
          renderAll(res.state, true);
          showToast(`Saved levels & sleeve for ${savedId} (protected from Flex overwrite).`, "success");
        } catch (err) {
          showToast(err.message || "Could not save position edits.", "error");
        } finally {
          btn.disabled = false;
          btn.textContent = orig;
        }
      };
    }
    document.getElementById("btnConfirmClosePos").onclick = async (e) => {
      if (!closePosIdPending && !voidPosIdPending) return;
      const btn = e.currentTarget;
      const orig = btn.textContent;
      if (voidPosIdPending) {
        btn.disabled = true;
        btn.textContent = "Deleting...";
        try {
          if (onMutation) onMutation();
          const res = await api("/api/positions/delete", "POST", { id: voidPosIdPending });
          if (onMutation) onMutation();
          const delId = voidPosIdPending;
          voidPosIdPending = null;
          closeDialog(document.getElementById("closePosModal"));
          renderAll(res.state, true);
          showToast(`Voided open position ${delId} (excluded from Journal & Tax CSV).`, "info");
        } catch (err) {
          showToast(err.message || "Failed to delete position.", "error");
        } finally {
          btn.disabled = false;
          btn.textContent = orig;
        }
        return;
      }
      const pnl = parseFloat(document.getElementById("closePosPnl").value);
      if (Number.isNaN(pnl) || !Number.isFinite(pnl)) {
        showToast("Please enter a valid numeric PnL value.", "error");
        return;
      }
      btn.disabled = true;
      btn.textContent = "Closing...";
      try {
        if (onMutation) onMutation();
        const res = await api("/api/positions/close", "POST", { id: closePosIdPending, pnl });
        if (onMutation) onMutation();
        const closedId = closePosIdPending;
        closePosIdPending = null;
        closeDialog(document.getElementById("closePosModal"));
        renderAll(res.state, true);
        showToast(`Closed ${closedId} (${pnl >= 0 ? "+" : ""}${fmtUsd(pnl)}).`, "success");
      } catch (err) {
        showToast(err.message || "Failed to close position.", "error");
      } finally {
        btn.disabled = false;
        btn.textContent = orig;
      }
    };

    const smSwitch = document.getElementById("settingsModeSwitch");
    if (smSwitch) {
      smSwitch.addEventListener("click", (e) => {
        const b = e.target.closest("[data-settings-tab]");
        if (b) switchSettingsTab(b.dataset.settingsTab);
      });
    }
    document.getElementById("cStrategy").onchange = updateCustomVisibility;
    document.getElementById("cAccount").oninput = () => handleAccountTierChange(false);
    document.getElementById("cAccount").onchange = () => handleAccountTierChange(true);
    document.getElementById("btnSettings").onclick = openSettingsModal;
    document.getElementById("activeModePill").onclick = openSettingsModal;
    document.getElementById("btnCloseSettings").onclick = closeSettingsModal;
    document.getElementById("btnCancelCustom").onclick = closeSettingsModal;
    const cancelProf = document.getElementById("btnCancelProfile");
    if (cancelProf) cancelProf.onclick = closeSettingsModal;

    document.getElementById("btnApplyCustom").onclick = async (e) => {
      const btn = e.currentTarget;
      const acctVal = parseFloat(document.getElementById("cAccount").value);
      const tfCapVal = parseFloat(document.getElementById("cTfCap").value);
      const tfBpVal = parseFloat(document.getElementById("cTfBp").value);
      const riskPctVal = parseFloat(document.getElementById("cJdbRisk").value);
      if (!Number.isFinite(acctVal) || acctVal < 500) {
        showToast("Account size must be at least $500.", "error");
        return;
      }
      btn.disabled = true;
      btn.textContent = "Syncing...";
      try {
        if (onMutation) onMutation();
        const stVal = document.getElementById("cStrategy").value;
        const numOr = (id, fb) => {
          const el = document.getElementById(id);
          const v = el ? parseFloat(el.value) : NaN;
          return Number.isFinite(v) && v >= 0 ? v : fb;
        };
        const strOr = (id, fb) => {
          const el = document.getElementById(id);
          return el && el.value ? el.value : fb;
        };
        const res = await api("/api/custom-sync", "POST", {
          strategy: stVal,
          enable_mean_reversion: stVal === "mean_reversion" ? true : document.getElementById("cEnableMr").checked,
          account: acctVal,
          timeflies_capital: Number.isFinite(tfCapVal) && tfCapVal >= 0 ? tfCapVal : 0,
          timeflies_bp: Number.isFinite(tfBpVal) && tfBpVal >= 0 ? tfBpVal : 0,
          jdb_risk: (Number.isFinite(riskPctVal) && riskPctVal > 0 ? riskPctVal : 2.0) / 100.0,
          jdb_instrument: document.getElementById("cJdbInst").value,
          watchlist: document.getElementById("cWatchlist").value,
          refresh_cache: document.getElementById("chkRefresh").checked,
          strategy_board_settings: {
            haa_preset: strOr("cHaaPreset", "balanced"),
            haa_ibkr_usd: numOr("cHaaIbkrUsd", acctVal),
            haa_ibkr_deposit_usd: numOr("cHaaIbkrDep", 1000),
            haa_ike_pln: numOr("cHaaIkePln", 100000),
            haa_ike_deposit_pln: numOr("cHaaIkeDep", 0),
            usd_pln_rate: numOr("cUsdPlnRate", 4.0),
            jl_preset: strOr("cJlPreset", "fast_21dte"),
            jl_symbol: strOr("cJlSymbol", "XSP"),
          },
        }, { timeoutMs: 120000 });
        if (onMutation) onMutation();
        closeSettingsModal();
        renderAll(res.state, true);
        showToast("All 6 strategies & watchlist synced.", "success");
      } catch (err) {
        showToast(err.message, "error");
      } finally {
        btn.disabled = false;
        btn.textContent = "Apply Custom & Sync All 6";
      }
    };

    document.getElementById("btnSync").onclick = (e) => {
      syncActiveProfile({ triggerBtn: e.currentTarget, closeSettings: true });
    };
  }

  return {
    bindEvents,
    openBellDrawer,
    closeBellDrawer,
    closeAllModals,
    openFillModal,
    openManualFillModal,
    closePos,
    voidPos,
    editPos,
    syncActiveProfile,
    openSettingsModal,
    closeSettingsModal,
  };
}
