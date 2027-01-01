import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useAuth } from "../hooks/useAuth.jsx";
import { useToast } from "../components/Toast.jsx";
import { RefreshCw, Search, LogOut, Server } from "lucide-react";
import bannerImg from "../assets/prime-banner.jpg";
import profileImg from "../assets/prime-profile.jpg";

export default function ServersPage() {
  const [servers, setServers] = useState([]);
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const nav = useNavigate();
  const auth = useAuth();
  const toast = useToast();

  async function load() {
    setLoading(true); setError("");
    try {
      const data = await api("/servers");
      setServers(data.servers || []);
    } catch (e) { setError(e.message); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, []);
  async function logout() {
    try {
      await auth.logout();
      nav("/", { replace: true });
    } catch (e) {
      toast.error(e.message || "Could not log out. Please try again.");
    }
  }

  const filtered = servers.filter(s => (s.name || "").toLowerCase().includes(q.toLowerCase()));
  return (
    <div className="page-wrap">
      <section className="card server-hero">
        <div className="server-hero-banner">
          <img src={bannerImg} alt="Prime Generation server banner" />
        </div>
        <div className="server-hero-body">
          <img
            className="server-hero-avatar"
            src={profileImg}
            alt="Prime Generation server profile"
          />
          <div className="server-hero-copy">
            <div className="kicker">PRIME CONTROL</div>
            <h1>SELECT YOUR SERVER</h1>
            <p className="muted">Choose a Discord server to manage using Prime Control.</p>
          </div>
          <div className="row server-hero-actions">
            <button className="btn ghost" onClick={load}><RefreshCw size={16}/> Refresh</button>
            <button className="btn ghost danger-text" onClick={logout}><LogOut size={16}/> Logout</button>
          </div>
        </div>
      </section>

      <div className="toolbar">
        <div className="search">
          <Search size={16} />
          <input placeholder="Search servers..." value={q} onChange={e=>setQ(e.target.value)} />
        </div>
      </div>

      {error && <div className="alert error">{error}</div>}
      {loading ? <div className="center-page"><div className="loader" /></div> : (
        filtered.length === 0 ? (
          <div className="empty card">
            <Server size={28} />
            <h3>No eligible servers found</h3>
            <p className="muted">Make sure you're the owner, have Manage Server permission, and the bot is installed in the server.</p>
          </div>
        ) : (
          <div className="server-grid">
            {filtered.map(s => (
              <div className="card server-card" key={s.id}>
                <div className="server-card-top">
                  {s.icon ? <img className="server-icon" src={s.icon} alt="" /> : <div className="server-icon fallback">{(s.name||"?")[0]}</div>}
                  <div>
                    <div className="server-name">{s.name}</div>
                    <div className="muted tiny">ID: {s.id}</div>
                  </div>
                </div>
                <div className="server-meta">
                  <span className="pill ok">Bot installed</span>
                  <span className={"pill " + (s.bot_connected ? "ok" : "warn")}>{s.bot_connected ? "Connected" : "Not connected"}</span>
                  {s.member_count ? <span className="pill">{s.member_count} members</span> : null}
                </div>
                <button className="btn primary full" onClick={() => nav(`/app/${s.id}/overview`)}>Manage Server</button>
              </div>
            ))}
          </div>
        )
      )}
    </div>
  );
}
