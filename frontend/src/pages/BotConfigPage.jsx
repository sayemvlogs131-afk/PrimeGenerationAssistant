import React, { useEffect, useState } from "react";
import { api } from "../api/client";

export default function BotConfigPage({ guildId }) {
  const [data, setData] = useState(null); const [err, setErr] = useState("");
  useEffect(()=>{(async()=>{try{ const d=await api(`/dashboard/${guildId}/overview`); setData(d);}catch(e){setErr(e.message);} })();},[guildId]);
  if (err) return <div className="alert error">{err}</div>;
  if (!data) return <div className="loader"/>;
  const bot = data.bot||{};
  return <div className="stack">
    <div className="page-head"><div><div className="kicker">BOT</div><h2>Bot Configuration / Status</h2></div></div>
    <div className="card">
      <h3>Runtime</h3>
      <div className="kv"><span>Connected</span><b>{bot.connected ? "Yes":"No"}</b></div>
      <div className="kv"><span>Bot</span><b>{bot.user?.name || "—"}</b></div>
      <div className="kv"><span>Bot ID</span><b>{bot.user?.id || "—"}</b></div>
      <div className="kv"><span>Uptime</span><b>{bot.uptime_seconds ? Math.floor(bot.uptime_seconds/3600)+"h "+Math.floor((bot.uptime_seconds%3600)/60)+"m" : "—"}</b></div>
      <div className="kv"><span>Application ID</span><b>{data.app_id || "-"}</b></div>
      <div className="kv"><span>Database</span><b>Shared SQLite (same as bot)</b></div>
      <p className="muted tiny" style={{marginTop:12}}>Secrets are backend-only. This page does not expose the bot token or OAuth client secret.</p>
    </div>
  </div>;
}
