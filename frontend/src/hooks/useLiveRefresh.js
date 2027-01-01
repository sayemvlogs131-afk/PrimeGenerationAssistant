import { useEffect, useRef } from "react";
import { API_BASE, notifyUnauthorized } from "../api/client";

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

    const stop = () => {
      stopped = true;
      clearTimeout(debounceTimer);
      if (pollTimer) {
        clearInterval(pollTimer);
        pollTimer = null;
      }
      if (es) {
        es.close();
        es = null;
      }
    };

    const handleUnauthorized = () => {
      if (stopped) return;
      stop();
      notifyUnauthorized();
    };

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
        if (res.status === 401) {
          handleUnauthorized();
          return;
        }
        if (res.ok) {
          const data = await res.json();
          const sig = data?.signature || "";
          if (!baselineSet) {
            baselineSet = true;
            lastSignature = sig;
          } else if (sig !== lastSignature) {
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
          if (stopped) return;
          if (es) {
            es.close();
            es = null;
          }
          // If the session is no longer valid, polling will detect the 401 and
          // end the dashboard session instead of silently keeping stale data.
          startPolling();
        };
      } catch {
        startPolling();
      }
    } else {
      startPolling();
    }

    return () => {
      stop();
    };
  }, [guildId, enabled]);
}
