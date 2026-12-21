import React, { useEffect, useState } from "react";
import { api } from "../api/client";
import { Users, Hash, Shield, Activity, Ticket, Gift, MessageSquare } from "lucide-react";

function Stat({ icon: Icon, label, value }) {
  return <div className="card stat"><div className="stat-icon"><Icon size={18}/></div><div><div className="stat-value">{value ?? "—"}</div><div className="muted tiny">{label}</div></div></div>;
}

export default function OverviewPage({ guildId }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => { (async()=>{ try{ setData(await api(`/dashboard/${guildId}/overview`)); } catch(e){ setErr(e.message);} })(); }, [guildId]);
  if (err) return <div className="alert error">{err}</div>;
  if (!data) return <div className="loader" />;
  const g = data.guild || {}; const s = data.stats || {}; const bot = data.bot || {};
  return (
    <div className="stack">
      <div className="grid stats">
        <Stat icon={Users} label="Members" value={g.member_count} />
        <Stat icon={Hash} label="Channels" value={g.channels} />
        <Stat icon={Shield} label="Roles" value={g.roles} />
        <Stat icon={Activity} label="Bot" value={bot.connected ? "Online" : "Offline"} />
        <Stat icon={Ticket} label="Open Tickets" value={s.tickets_open} />
        <Stat icon={Gift} label="Active Giveaways" value={s.giveaways_active} />
        <Stat icon={MessageSquare} label="Pending Suggestions" value={s.suggestions_pending} />
        <Stat icon={Shield} label="Mod Cases" value={s.mod_cases} />
      </div>

      <div className="grid two">
        <div className="card">
          <h3>Server Info</h3>
          <div className="kv"><span>Name</span><b>{g.name}</b></div>
          <div className="kv"><span>Server ID</span><b>{g.id}</b></div>
          <div className="kv"><span>Members</span><b>{g.member_count ?? "—"}</b></div>
          <div className="kv"><span>Channels</span><b>{g.channels} ({g.text_channels} text / {g.voice_channels} voice)</b></div>
          <div className="kv"><span>Roles</span><b>{g.roles}</b></div>
          <div className="kv"><span>Boost Tier</span><b>{g.premium_tier ?? 0}</b></div>
        </div>
        <div className="card">
          <h3>Bot Status</h3>
          <div className="kv"><span>Connected</span><b>{bot.connected ? "Yes" : "No"}</b></div>
          <div className="kv"><span>Bot</span><b>{bot.user?.name || "—"}</b></div>
          <div className="kv"><span>Uptime</span><b>{bot.uptime_seconds ? Math.floor(bot.uptime_seconds/3600)+"h "+Math.floor((bot.uptime_seconds%3600)/60)+"m" : "—"}</b></div>
          <div className="kv"><span>Mode</span><b>REST API (safe, no double gateway)</b></div>
        </div>
      </div>

      <div className="grid two">
        <div className="card">
          <h3>Recent Moderation Cases</h3>
          {(data.recent_cases||[]).length===0 ? <p className="muted">No cases yet.</p> :
            <table className="table"><thead><tr><th>ID</th><th>Action</th><th>User</th><th>Reason</th></tr></thead>
            <tbody>{data.recent_cases.map(c=><tr key={c.case_id}><td>#{c.case_id}</td><td>{c.action}</td><td>{c.user_id}</td><td className="muted">{c.reason||"—"}</td></tr>)}</tbody></table>}
        </div>
        <div className="card">
          <h3>Recent Tickets</h3>
          {(data.recent_tickets||[]).length===0 ? <p className="muted">No tickets yet.</p> :
            <table className="table"><thead><tr><th>#</th><th>Status</th><th>User</th><th>Topic</th></tr></thead>
            <tbody>{data.recent_tickets.map(t=><tr key={t.ticket_number}><td>#{t.ticket_number}</td><td>{t.status}</td><td>{t.user_id}</td><td className="muted">{t.topic||"—"}</td></tr>)}</tbody></table>}
        </div>
      </div>
    </div>
  );
}
