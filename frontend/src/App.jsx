import React from "react";
import { Routes, Route, Navigate } from "react-router-dom";
import { AuthProvider, useAuth } from "./hooks/useAuth.jsx";
import { ToastProvider } from "./components/Toast.jsx";
import LoginPage from "./pages/LoginPage.jsx";
import ServersPage from "./pages/ServersPage.jsx";
import DashboardPage from "./pages/DashboardPage.jsx";

function Guard({ children }) {
  const auth = useAuth();
  if (auth.loading) {
    return (
      <div className="center-page">
        <div className="loader" />
        <p className="muted">Loading PRIME CONTROL…</p>
      </div>
    );
  }
  if (!auth.authenticated) return <Navigate to="/" replace />;
  return children;
}

function Home() {
  const auth = useAuth();
  if (auth.loading) {
    return (
      <div className="center-page">
        <div className="loader" />
      </div>
    );
  }
  if (auth.authenticated) return <Navigate to="/servers" replace />;
  return <LoginPage />;
}

export default function App() {
  return (
    <ToastProvider>
      <AuthProvider>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route
            path="/servers"
            element={
              <Guard>
                <ServersPage />
              </Guard>
            }
          />
          <Route
            path="/app/:gid/*"
            element={
              <Guard>
                <DashboardPage />
              </Guard>
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AuthProvider>
    </ToastProvider>
  );
}
