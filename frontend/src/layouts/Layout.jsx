import React, { useEffect, useState } from "react";
import { NavLink, useLocation, useNavigate, useParams } from "react-router-dom";
import {
  Activity,
  Bot,
  ChevronDown,
  Database,
  Gift,
  Hand,
  LayoutDashboard,
  LogOut,
  Megaphone,
  Menu,
  MessageSquare,
  ScrollText,
  Server,
  Settings,
  Shield,
  Sparkles,
  Star,
  Ticket,
  Trophy,
  Users,
  Wrench,
  X,
} from "lucide-react";
import { useAuth } from "../hooks/useAuth.jsx";
import { useToast } from "../components/Toast.jsx";
import profileImg from "../assets/prime-profile.jpg";

const NAV_SECTIONS = [
  {
    title: null,
    items: [["overview", "Overview", LayoutDashboard]],
  },
  {
    title: "Server",
    items: [
      ["settings", "Server Settings", Settings],
      ["welcome", "Welcome & Goodbye", Hand],
      ["automod", "AutoMod", Bot],
      ["logging", "Server Logging", ScrollText],
      ["levels", "Level System", Trophy],
    ],
  },
  {
    title: "Community",
    items: [
      ["tickets", "Tickets", Ticket],
      ["giveaways", "Giveaways", Gift],
      ["suggestions", "Suggestions", MessageSquare],
      ["reaction-roles", "Reaction Roles", Sparkles],
      ["announcements", "Announcements", Megaphone],
    ],
  },
  {
    title: "Moderation",
    items: [
      ["members", "Members", Users],
      ["moderation", "Moderation", Shield],
      ["roles", "Role Management", Star],
    ],
  },
  {
    title: "System",
    items: [
      ["utility", "Utility Tools", Wrench],
      ["bot-config", "Bot Config", Bot],
      ["database", "Database & Backups", Database],
    ],
  },
];

const PAGE_TITLES = Object.fromEntries(
  NAV_SECTIONS.flatMap((section) => section.items.map(([key, label]) => [key, label]))
);

export default function Layout({ guild, children }) {
  const { gid } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const auth = useAuth();
  const toast = useToast();
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!menuOpen) return undefined;
    function onKey(e) {
      if (e.key === "Escape") setMenuOpen(false);
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [menuOpen]);

  const suffix = location.pathname.split("/")[3] || "overview";
  const pageLabel = PAGE_TITLES[suffix] || "Dashboard";

  async function handleLogout() {
    try {
      await auth.logout();
      navigate("/", { replace: true });
    } catch (e) {
      toast.error(e.message || "Could not log out. Please try again.");
    }
  }

  return (
    <div className="app">
      {menuOpen && (
        <div
          className="sidebar-backdrop"
          onClick={() => setMenuOpen(false)}
          role="presentation"
        />
      )}
      <aside className={`sidebar${menuOpen ? " open" : ""}`} aria-label="Dashboard navigation">
        <div className="sidebar-top">
          <div className="brand">
            <img className="logo logo-img" src={profileImg} alt="Prime Generation logo" />
            <div>
              <div className="brand-name">PRIME CONTROL</div>
              <div className="brand-sub">Powered by Prime Generation</div>
            </div>
            <button
              type="button"
              className="icon-btn sidebar-close"
              onClick={() => setMenuOpen(false)}
              aria-label="Close navigation"
            >
              <X size={18} />
            </button>
          </div>

          <button
            type="button"
            className="guild-pill"
            onClick={() => navigate("/servers")}
            title="Switch server"
          >
            {guild?.icon ? (
              <img src={guild.icon} alt="" />
            ) : (
              <div className="guild-fallback">{(guild?.name || "?").slice(0, 1).toUpperCase()}</div>
            )}
            <span className="guild-pill-text">
              <span className="guild-pill-name">{guild?.name || "Select server"}</span>
              <span className="guild-pill-id">{gid}</span>
            </span>
            <ChevronDown size={16} className="guild-pill-chevron" />
          </button>
        </div>

        <nav className="nav">
          {NAV_SECTIONS.map((section) => (
            <div className="nav-section" key={section.title || "home"}>
              {section.title && <div className="nav-section-title">{section.title}</div>}
              {section.items.map(([key, label, Icon]) => (
                <NavLink
                  key={key}
                  to={`/app/${gid}/${key}`}
                  className={({ isActive }) => `nav-item${isActive ? " active" : ""}`}
                >
                  <Icon size={17} />
                  <span>{label}</span>
                </NavLink>
              ))}
            </div>
          ))}
        </nav>

        <div className="sidebar-foot">
          <div className="user-chip">
            {auth.user?.avatar ? (
              <img src={auth.user.avatar} alt="" />
            ) : (
              <div className="avatar fallback">{(auth.user?.username || "O").slice(0, 1).toUpperCase()}</div>
            )}
            <div className="user-chip-text">
              <div className="user-chip-name">{auth.user?.username || "Owner"}</div>
              <div className="user-chip-role">
                <Shield size={11} /> Private owner
              </div>
            </div>
          </div>
          <button type="button" className="nav-item logout" onClick={handleLogout}>
            <LogOut size={17} />
            <span>Logout</span>
          </button>
        </div>
      </aside>

      <main className="main">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="icon-btn menu-btn"
              onClick={() => setMenuOpen(true)}
              aria-label="Open navigation"
            >
              <Menu size={20} />
            </button>
            <div className="topbar-title-wrap">
              <div className="page-kicker">ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ</div>
              <div className="page-title">
                {pageLabel}
                <span className="topbar-sep">/</span>
                <span className="topbar-guild">{guild?.name || "Dashboard"}</span>
              </div>
            </div>
          </div>
          <div className="topbar-right">
            <span className="live-badge">
              <span className="status-dot online" />
              <Activity size={13} />
              Live shared DB
            </span>
            <span className="server-chip" title={`Server ID: ${gid}`}>
              <Server size={14} />
              {gid}
            </span>
            <button
              type="button"
              className="btn ghost small danger-text topbar-logout"
              onClick={handleLogout}
              title="Log out of PRIME CONTROL"
            >
              <LogOut size={14} />
              <span>Logout</span>
            </button>
          </div>
        </header>
        <div className="content">{children}</div>
      </main>
    </div>
  );
}
