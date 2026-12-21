import React, { useEffect, useState } from "react";
import { Routes, Route, Navigate, useParams } from "react-router-dom";
import Layout from "../layouts/Layout.jsx";
import { api } from "../api/client";
import OverviewPage from "./OverviewPage.jsx";
import SettingsPage from "./SettingsPage.jsx";
import MembersPage from "./MembersPage.jsx";
import ModerationPage from "./ModerationPage.jsx";
import RolesPage from "./RolesPage.jsx";
import AnnouncementsPage from "./AnnouncementsPage.jsx";
import DataPage from "./DataPage.jsx";
import BotConfigPage from "./BotConfigPage.jsx";

export default function DashboardPage() {
  const { gid } = useParams();
  const [guild, setGuild] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    (async () => {
      try { const d = await api(`/dashboard/${gid}/overview`); setGuild(d.guild); }
      catch (e) { setError(e.message); }
    })();
  }, [gid]);

  if (error) return <div className="center-page"><div className="alert error" style={{maxWidth:520}}>{error}<div style={{marginTop:12}}><a className="btn ghost" href="/servers">Back to servers</a></div></div></div>;
  if (!guild) return <div className="center-page"><div className="loader" /></div>;

  return (
    <Layout guild={guild}>
      <Routes>
        <Route path="overview" element={<OverviewPage guildId={gid} />} />
        <Route path="settings" element={<SettingsPage guildId={gid} mode="server" />} />
        <Route path="welcome" element={<SettingsPage guildId={gid} mode="welcome" />} />
        <Route path="automod" element={<SettingsPage guildId={gid} mode="automod" />} />
        <Route path="logging" element={<SettingsPage guildId={gid} mode="logging" />} />
        <Route path="tickets" element={<SettingsPage guildId={gid} mode="tickets" />} />
        <Route path="levels" element={<SettingsPage guildId={gid} mode="levels" />} />
        <Route path="suggestions" element={<DataPage guildId={gid} kind="suggestions" />} />
        <Route path="giveaways" element={<DataPage guildId={gid} kind="giveaways" />} />
        <Route path="reaction-roles" element={<DataPage guildId={gid} kind="reaction_roles" />} />
        <Route path="members" element={<MembersPage guildId={gid} />} />
        <Route path="moderation" element={<ModerationPage guildId={gid} />} />
        <Route path="roles" element={<RolesPage guildId={gid} />} />
        <Route path="announcements" element={<AnnouncementsPage guildId={gid} />} />
        <Route path="utility" element={<DataPage guildId={gid} kind="utility" />} />
        <Route path="bot-config" element={<BotConfigPage guildId={gid} />} />
        <Route path="database" element={<DataPage guildId={gid} kind="database" />} />
        <Route path="*" element={<Navigate to="overview" replace />} />
      </Routes>
    </Layout>
  );
}
