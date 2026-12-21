import React, { createContext, useCallback, useContext, useMemo, useRef, useState } from "react";
import { AlertTriangle, Check, Info, X } from "lucide-react";

const ToastCtx = createContext(null);

export function useToast() {
  const ctx = useContext(ToastCtx);
  if (!ctx) {
    // Safe fallback if a component is ever rendered outside the provider.
    return {
      push: (message) => console.log(message),
      success: (message) => console.log(message),
      error: (message) => console.error(message),
      info: (message) => console.log(message),
    };
  }
  return ctx;
}

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const nextId = useRef(1);

  const dismiss = useCallback((id) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const push = useCallback(
    (message, type = "info") => {
      if (!message) return;
      const id = nextId.current++;
      setToasts((prev) => [...prev.slice(-4), { id, message: String(message), type }]);
      setTimeout(() => dismiss(id), 4500);
    },
    [dismiss]
  );

  const value = useMemo(
    () => ({
      push,
      success: (message) => push(message, "ok"),
      error: (message) => push(message, "error"),
      info: (message) => push(message, "info"),
    }),
    [push]
  );

  return (
    <ToastCtx.Provider value={value}>
      {children}
      <div className="toast-stack" aria-live="polite" aria-atomic="false">
        {toasts.map((t) => {
          const Icon = t.type === "ok" ? Check : t.type === "error" ? AlertTriangle : Info;
          return (
            <div key={t.id} className={`toast ${t.type}`} role={t.type === "error" ? "alert" : "status"}>
              <span className="toast-icon">
                <Icon size={16} />
              </span>
              <span className="toast-body">{t.message}</span>
              <button
                type="button"
                className="toast-close"
                onClick={() => dismiss(t.id)}
                aria-label="Dismiss notification"
              >
                <X size={14} />
              </button>
            </div>
          );
        })}
      </div>
    </ToastCtx.Provider>
  );
}
