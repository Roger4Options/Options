/** Accessibility helpers: non-blocking toast notifications, modal focus traps, and focus restoration. */

const FOCUSABLE_SELECTOR = [
  "a[href]",
  "button:not([disabled])",
  "input:not([disabled]):not([type='hidden'])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  "[tabindex]:not([tabindex='-1'])",
].join(",");

const openerMap = new WeakMap();

export function showToast(message, tone = "info", durationMs = 4500) {
  const host = document.getElementById("toastHost");
  if (!host) return;
  const el = document.createElement("div");
  el.className = `toast-item toast-${tone}`;
  el.setAttribute("role", tone === "error" ? "alert" : "status");
  el.textContent = String(message || "");
  host.appendChild(el);
  setTimeout(() => {
    el.classList.add("toast-out");
    setTimeout(() => el.remove(), 220);
  }, durationMs);
}

export function setOfflineBanner(message) {
  const el = document.getElementById("offlineBanner");
  if (!el) return;
  if (!message) {
    el.hidden = true;
    el.textContent = "";
  } else {
    el.hidden = false;
    el.textContent = String(message);
  }
}

export function openDialog(backdropEl) {
  if (!backdropEl) return;
  if (!backdropEl.classList.contains("open")) {
    openerMap.set(backdropEl, document.activeElement instanceof HTMLElement ? document.activeElement : null);
  }
  backdropEl.classList.add("open");
  backdropEl.setAttribute("aria-hidden", "false");
  const focusables = [...backdropEl.querySelectorAll(FOCUSABLE_SELECTOR)].filter(
    (el) => el instanceof HTMLElement && el.offsetParent !== null
  );
  if (focusables.length > 0) {
    focusables[0].focus();
  }
}

export function closeDialog(backdropEl) {
  if (!backdropEl || !backdropEl.classList.contains("open")) return;
  backdropEl.classList.remove("open");
  backdropEl.setAttribute("aria-hidden", "true");
  const prev = openerMap.get(backdropEl);
  openerMap.delete(backdropEl);
  if (prev && document.contains(prev)) {
    try { prev.focus(); } catch (_) {}
  }
}

export function handleDialogFocusTrap(e) {
  if (e.key !== "Tab") return;
  const openModals = document.querySelectorAll(".modal-backdrop.open, .drawer-backdrop.open");
  if (!openModals.length) return;
  const topModal = openModals[openModals.length - 1];
  const focusables = [...topModal.querySelectorAll(FOCUSABLE_SELECTOR)].filter(
    (el) => el instanceof HTMLElement && el.offsetParent !== null
  );
  if (!focusables.length) return;
  const first = focusables[0];
  const last = focusables[focusables.length - 1];
  if (!topModal.contains(document.activeElement)) {
    e.preventDefault();
    (e.shiftKey ? last : first).focus();
  } else if (e.shiftKey && document.activeElement === first) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault();
    first.focus();
  }
}
