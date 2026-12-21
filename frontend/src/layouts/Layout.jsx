import React from "react";
import { NavLink, useNavigate, useParams } from "react-router-dom";
import { LayoutDashboard, Settings, Users, Shield, Bot, LogOut, Server, ScrollText, Ticket, Hand, Star, Gift, Sparkles, MessageSquare, Megaphone, Wrench, Database } from "lucide-react";
import { api } from "../api/client";

const nav = [
  ["overview", "Overview", LayoutDashboard],
  ["settings", "Server Settings", Settings],
  ["members", "Members", Users],
  ["moderation", "Moderation", Shield],
  ["automod", "AutoMod", Bot],
  ["welcome", "Welcome & Goodbye", Hand],
  ["tickets", "Tickets", Ticket],
  ["logging", "Server Logging", ScrollText],
  ["roles", "Role Management", Star],
  ["reaction-roles", "Reaction Roles", Sparkles],
  ["giveaways", "Giveaways", Gift],
  ["levels", "Level System", Sparkles],
  ["suggestions", "Suggestions", MessageSquare],
  ["announcements", "Announcements", Megaphone],
  ["utility", "Utility Tools", Wrench],
  ["bot-config", "Bot Config", Bot],
  ["database", "Database & Backups", Database],
];

export default function Layout({ guild, children }) {
  const { gid } = useParams();
  const navg = useNavigate();
  async function logout() { await api("/auth/logout", { method: "POST" }); window.location.href = "/"; }
  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="logo">PG</div>
          <div>
            <div className="brand-name">PRIME CONTROL</div>
            <div className="brand-sub">Powered by Prime Generation</div>
          </div>
        </div>
        <div className="guild-pill" onClick={() => navg("/servers")} title="Switch server">
          {guild?.icon ? <img src={guild.icon} alt="" /> : <div className="guild-fallback">{(guild?.name||"?")[0]}</div>}
          <div className="guild-pill-text">
            <div className="guild-pill-name">{guild?.name || "Select server"}</div>
            <div className="guild-pill-id">{gid}</div>
          </div>
        </div>
        <nav className="nav">
          {nav.map(([key, label, Icon]) => (
            <NavLink key={key} to={`/app/${gid}/${key}`} className={({isActive}) => "nav-item" + (isActive ? " active" : "") }>
              <Icon size={17} /><span>{label}</span>
            </NavLink>
          ))}
        </nav>
        <button className="nav-item logout" onClick={logout}><LogOut size={17} /><span>Logout</span></button>
      </aside>
      <main className="main">
        <header className="topbar">
          <div>
            <div className="page-kicker">ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ</div>
            <div className="page-title">{guild?.name || "Dashboard"}</div>
          </div>
          <div className="topbar-right">
            <span className="status-dot online"></span><span className="muted">Private owner dashboard</span>
          </div>
        </header>
        <div className="content">{children}</div>
      </main>
    </div>
  );
}
