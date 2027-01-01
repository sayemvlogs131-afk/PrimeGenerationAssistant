import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link, Navigate, Route, Routes, useParams } from "react-router-dom";
import { ArrowLeft, RefreshCw } from "lucide-react";
import Layout from "../layouts/Layout.jsx";
import { api } from "../api/client";
import OverviewPage from "./OverviewPage.jsx";
import SettingsPage from "./SettingsPage.jsx";
import AutoModPage from "./AutoModPage.jsx";
import LevelsPage from "./LevelsPage.jsx";
import MembersPage from "./MembersPage.jsx";
import ModerationPage from "./ModerationPage.jsx";
import RolesPage from "./RolesPage.jsx";
import AnnouncementsPage from "./AnnouncementsPage.jsx";
import TicketsPage from "./TicketsPage.jsx";
import GiveawaysPage from "./GiveawaysPage.jsx";
import SuggestionsPage from "./SuggestionsPage.jsx";
import ReactionRolesPage from "./ReactionRolesPage.jsx";
import UtilityPage from "./UtilityPage.jsx";
import BotConfigPage from "./BotConfigPage.jsx";
import DatabasePage from "./DatabasePage.jsx";

export default function DashboardPage() {
  const { gid } = useParams();
  const [guild, setGuild] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const guildReq = useRef(0);

  const loadGuild = useCallback(async () => {
    const reqId = ++guildReq.current;
    try {
      const d = await api(`/dashboard/${gid}/overview`);
      if (guildReq.current !== reqId) return;
      setGuild(d.guild);
      setError("");
    } catch (e) {
      if (guildReq.current !== reqId) return;
      setError(e.message);
    } finally {
      if (guildReq.current === reqId) setLoading(false);
    }
  }, [gid]);

  useEffect(() => {
    setGuild(null);
    setLoading(true);
    setError("");
    loadGuild();
    return () => {
      guildReq.current += 1;
    };
  }, [loadGuild]);

  const onGuildChange = useCallback((patch) => {
    setGuild((prev) => (prev ? { ...prev, ...patch } : prev));
  }, []);

  if (error) {
    return (
      <div className="center-page">
        <div className="card error-card">
          <div className="kicker">SERVER UNAVAILABLE</div>
          <h2>Could not open this server</h2>
          <div className="alert error">{error}</div>
          <div className="row wrap">
            <button type="button" className="btn primary" onClick={() => { setLoading(true); loadGuild(); }}>
              <RefreshCw size={15} /> Retry
            </button>
            <Link className="btn ghost" to="/servers">
              <ArrowLeft size={15} /> Back to servers
            </Link>
          </div>
        </div>
      </div>
    );
  }

  if (loading || !guild) {
    return (
      <div className="center-page">
        <div className="loader" />
        <p className="muted">Loading server…</p>
      </div>
    );
  }

  return (
    <Layout guild={guild}>
      <Routes>
        <Route path="overview" element={<OverviewPage guildId={gid} />} />
        <Route
          path="settings"
          element={<SettingsPage guildId={gid} mode="server" onGuildChange={onGuildChange} />}
        />
        <Route path="welcome" element={<SettingsPage guildId={gid} mode="welcome" />} />
        <Route path="automod" element={<AutoModPage guildId={gid} />} />
        <Route path="logging" element={<SettingsPage guildId={gid} mode="logging" />} />
        <Route path="tickets" element={<TicketsPage guildId={gid} />} />
        <Route path="levels" element={<LevelsPage guildId={gid} />} />
        <Route path="suggestions" element={<SuggestionsPage guildId={gid} />} />
        <Route path="giveaways" element={<GiveawaysPage guildId={gid} />} />
        <Route path="reaction-roles" element={<ReactionRolesPage guildId={gid} />} />
        <Route path="members" element={<MembersPage guildId={gid} />} />
        <Route path="moderation" element={<ModerationPage guildId={gid} />} />
        <Route path="roles" element={<RolesPage guildId={gid} />} />
        <Route path="announcements" element={<AnnouncementsPage guildId={gid} />} />
        <Route path="utility" element={<UtilityPage guildId={gid} />} />
        <Route path="bot-config" element={<BotConfigPage guildId={gid} />} />
        <Route path="database" element={<DatabasePage guildId={gid} />} />
        <Route path="*" element={<Navigate to="overview" replace />} />
      </Routes>
    </Layout>
  );
}
