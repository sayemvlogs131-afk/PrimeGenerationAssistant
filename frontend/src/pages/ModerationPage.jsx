import React, { useEffect, useState } from "react";
import { api } from "../api/client";

export default function ModerationPage({ guildId }) {
  const [cases, setCases] = useState([]);
  const [userId, setUserId] = useState("");
  const [reason, setReason] = useState("");
  const [minutes, setMinutes] = useState(10);
  const [msg, setMsg] = useState(""); const [err, setErr] = useState("");

  async function load() { try { const d = await api(`/moderation/${guildId}/cases?limit=50`); setCases(d.cases||[]);} catch(e){ setErr(e.message);} }
  useEffect(()=>{ load(); }, [guildId]);

  async function act(action) {
    setMsg(""); setErr("");
    if (!userId) return setErr("User ID is required.");
    if (!confirm(`Confirm ${action} for ${userId}?`)) return;
    try {
      const r = await api(`/moderation/${guildId}/action`, {method:"POST", body: JSON.stringify({action, user_id:Number(userId), reason, minutes:Number(minutes)})});
      setMsg(`Action ${r.action} completed (case #${r.case_id}).`);
      load();
    } catch(e){ setErr(e.message); }
  }

  return <div className="stack">
    <div className="page-head"><div><div className="kicker">MODERATION</div><h2>Moderation Control</h2><p className="muted">Actions are executed by the bot through Discord API and recorded in the shared database.</p></div></div>
    {msg && <div className="alert ok">{msg}</div>}
    {err && <div className="alert error">{err}</div>}
    <div className="card">
      <h3>Action</h3>
      <div className="grid three">
        <div className="field"><label>User ID</label><input value={userId} onChange={e=>setUserId(e.target.value)} placeholder="Discord user ID" /></div>
        <div className="field"><label>Timeout minutes</label><input type="number" value={minutes} onChange={e=>setMinutes(e.target.value)} /></div>
        <div className="field"><label>Reason</label><input value={reason} onChange={e=>setReason(e.target.value)} placeholder="Reason" /></div>
      </div>
      <div className="row wrap">
        <button className="btn ghost" onClick={()=>act("warn")}>Warn</button>
        <button className="btn ghost" onClick={()=>act("timeout")}>Timeout</button>
        <button className="btn ghost" onClick={()=>act("untimeout")}>Remove Timeout</button>
        <button className="btn ghost" onClick={()=>act("kick")}>Kick</button>
        <button className="btn danger" onClick={()=>act("ban")}>Ban</button>
        <button className="btn ghost" onClick={()=>act("unban")}>Unban</button>
      </div>
    </div>
    <div className="card">
      <h3>Recent Cases</h3>
      <table className="table"><thead><tr><th>Case</th><th>Action</th><th>User</th><th>Moderator</th><th>Reason</th><th>Time</th></tr></thead>
      <tbody>{cases.map(c => <tr key={c.case_id}><td>#{c.case_id}</td><td>{c.action}</td><td>{c.user_id}</td><td>{c.moderator_id}</td><td className="muted">{c.reason||"—"}</td><td className="muted tiny">{c.created_at}</td></tr>)}</tbody></table>
    </div>
  </div>;
}
