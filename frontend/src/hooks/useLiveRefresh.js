import { useEffect, useRef } from "react";
import { API_BASE } from "../api/client";

/**
 * Subscribe to shared-database change notifications for a guild.
 * Uses Server-Sent Events when available; falls back to lightweight polling
 * against /events/{guildId}/changes. The callback is debounced so bursty
 * updates (e.g. bot writes) do not spam reload requests.
 */
export function useLiveRefresh(guildId, onChange, enabled = true) {
  const cbRef = useRef(onChange);
  cbRef.current = onChange;

  useEffect(() => {
    if (!guildId || !enabled) return undefined;
    let stopped = false;
    let es = null;
    let pollTimer = null;
    let debounceTimer = null;
    let lastSignature = "";
    let baselineSet = false;

    const trigger = () => {
      if (stopped) return;
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(() => {
        if (!stopped) cbRef.current?.();
      }, 350);
    };

    async function poll() {
      if (stopped) return;
      try {
        const res = await fetch(`${API_BASE}/events/${guildId}/changes`, { credentials: "include" });
        if (res.ok) {
          const data = await res.json();
          const sig = data?.signature || "";
          if (!baselineSet) {
            baselineSet = true;
            lastSignature = sig;
          } else if (sig && sig !== lastSignature) {
            lastSignature = sig;
            trigger();
          }
        }
      } catch {
        // Silent: a temporary network error should not break the page.
      }
    }

    function startPolling() {
      if (stopped || pollTimer) return;
      poll();
      pollTimer = setInterval(poll, 15000);
    }

    if (typeof EventSource !== "undefined") {
      try {
        es = new EventSource(`${API_BASE}/events/${guildId}/stream`, { withCredentials: true });
        es.addEventListener("update", trigger);
        es.onerror = () => {
          if (es) {
            es.close();
            es = null;
          }
          startPolling();
        };
      } catch {
        startPolling();
      }
    } else {
      startPolling();
    }

    return () => {
      stopped = true;
      clearTimeout(debounceTimer);
      if (pollTimer) clearInterval(pollTimer);
      if (es) es.close();
    };
  }, [guildId, enabled]);
}
