import React, { createContext, useContext, useEffect, useState } from "react";
import { api } from "../api/client";

const AuthCtx = createContext(null);
export function useAuth() { return useContext(AuthCtx); }

export function AuthProvider({ children }) {
  const [state, setState] = useState({ loading: true, authenticated: false, user: null, denied: false });
  async function refresh() {
    try {
      const me = await api("/auth/me");
      setState({ loading: false, authenticated: !!me.authenticated, user: me.user || null, denied: !!me.denied });
    } catch {
      setState({ loading: false, authenticated: false, user: null, denied: false });
    }
  }
  useEffect(() => { refresh(); }, []);
  return <AuthCtx.Provider value={{ ...state, refresh }}>{children}</AuthCtx.Provider>;
}
