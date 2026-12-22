/** Fetch wrapper with timeouts, AbortController support, safe JSON parsing, and stale-response guards. */

export async function api(url, method = "GET", body = null, { signal = null, timeoutMs = 45000 } = {}) {
  const controller = new AbortController();
  let timedOut = false;
  const timer = timeoutMs > 0
    ? setTimeout(() => {
        timedOut = true;
        controller.abort();
      }, timeoutMs)
    : null;

  const onExternalAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) {
      if (timer) clearTimeout(timer);
      throw new DOMException("Aborted", "AbortError");
    }
    signal.addEventListener("abort", onExternalAbort, { once: true });
  }

  try {
    const opts = {
      method,
      headers: {
        "Content-Type": "application/json",
        "X-OptionsLab-Client": "1",
      },
      signal: controller.signal,
    };
    if (body !== null) opts.body = JSON.stringify(body);
    const res = await fetch(url, opts);
    const text = await res.text();
    let data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch (_) {
        if (!res.ok) throw new Error(`Server error (${res.status}): ${text.slice(0, 140)}`);
        throw new Error("Received invalid JSON response from server.");
      }
    } else {
      data = {};
    }
    if (!res.ok || data.ok === false) {
      throw new Error((data && data.error) || `Request failed (${res.status})`);
    }
    return data;
  } catch (err) {
    if (timedOut) {
      throw new Error(`Request timed out after ${Math.round(timeoutMs / 1000)}s.`);
    }
    throw err;
  } finally {
    if (timer) clearTimeout(timer);
    if (signal) signal.removeEventListener("abort", onExternalAbort);
  }
}

/**
 * Tracks in-flight async requests so out-of-order responses never overwrite newer UI state.
 */
export function createLatestGuard() {
  let seq = 0;
  let activeController = null;
  return {
    next() {
      if (activeController) {
        try { activeController.abort(); } catch (_) {}
      }
      activeController = new AbortController();
      const id = ++seq;
      return { id, signal: activeController.signal };
    },
    isCurrent(id) {
      return id === seq;
    },
  };
}
