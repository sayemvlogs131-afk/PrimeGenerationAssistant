import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, setCsrfToken } from "../api/client";

const AuthCtx = createContext(null);

export function useAuth() {
  return useContext(AuthCtx);
}

export function AuthProvider({ children }) {
  const [state, setState] = useState({
    loading: true,
    authenticated: false,
    user: null,
    denied: false,
  });

  const refresh = useCallback(async () => {
    try {
      const me = await api("/auth/me");
      setCsrfToken(me.csrfToken || "");
      setState({
        loading: false,
        authenticated: !!me.authenticated,
        user: me.user || null,
        denied: !!me.denied,
      });
    } catch {
      setCsrfToken("");
      setState({ loading: false, authenticated: false, user: null, denied: false });
    }
  }, []);

  const logout = useCallback(async () => {
    try {
      await api("/auth/logout", { method: "POST" });
    } catch (err) {
      // Only treat the session as ended locally when the server confirms the
      // session is already invalid. Other failures (network, server error)
      // must surface so we never pretend a persistent session was revoked.
      if (err?.status !== 401) throw err;
    }
    setCsrfToken("");
    setState({ loading: false, authenticated: false, user: null, denied: false });
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    function onUnauthorized() {
      setCsrfToken("");
      setState({ loading: false, authenticated: false, user: null, denied: false });
    }
    window.addEventListener("prime-control:unauthorized", onUnauthorized);
    return () => window.removeEventListener("prime-control:unauthorized", onUnauthorized);
  }, []);

  const value = useMemo(() => ({ ...state, refresh, logout }), [state, refresh, logout]);
  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>;
}
