import React, { useEffect, useState } from "react";
import { api } from "../api/client";

export default function MembersPage({ guildId }) {
  const [q, setQ] = useState("");
  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);
  const [selected, setSelected] = useState(null);

  async function load() {
    setLoading(true); setErr("");
    try { const d = await api(`/members/${guildId}?q=${encodeURIComponent(q)}&limit=50`); setRows(d.members||[]); setTotal(d.total||0); }
    catch(e){ setErr(e.message); } finally { setLoading(false); }
  }
  useEffect(()=>{ load(); }, [guildId]);

  async function open(id) {
    try { const d = await api(`/members/${guildId}/${id}`); setSelected(d); }
    catch(e){ setErr(e.message); }
  }

  return <div className="stack">
    <div className="page-head"><div><div className="kicker">MEMBERS</div><h2>Member Management</h2><p className="muted">View members and moderation history. Actions use the bot.</p></div></div>
    {err && <div className="alert error">{err}</div>}
    <div className="card">
      <div className="row">
        <input placeholder="Search name or ID..." value={q} onChange={e=>setQ(e.target.value)} />
        <button className="btn primary" onClick={load} disabled={loading}>{loading?"Loading...":"Search"}</button>
        <span className="muted tiny">{total} results</span>
      </div>
      <div className="table-wrap">
        <table className="table"><thead><tr><th>Member</th><th>ID</th><th>Joined</th><th>Roles</th><th></th></tr></thead>
        <tbody>
          {rows.map(m => (
            <tr key={m.id}>
              <td><div className="member-cell">{m.avatar ? <img src={m.avatar} className="avatar" alt=""/> : <div className="avatar fallback">{(m.display_name||"?")[0]}</div>}<div><div>{m.display_name}</div><div className="muted tiny">@{m.username}{m.bot?" • bot":""}</div></div></div></td>
              <td className="muted tiny">{m.id}</td>
              <td className="muted tiny">{m.joined_at ? new Date(m.joined_at).toLocaleDateString() : "—"}</td>
              <td className="muted tiny">{(m.roles||[]).length}</td>
              <td><button className="btn ghost small" onClick={()=>open(m.id)}>View</button></td>
            </tr>
          ))}
        </tbody></table>
      </div>
    </div>
    {selected && <div className="card">
      <h3>{selected.member?.display_name} <span className="muted">({selected.member?.id})</span></h3>
      <div className="grid two">
        <div>
          <div className="kv"><span>Username</span><b>@{selected.member?.username}</b></div>
          <div className="kv"><span>Joined</span><b>{selected.member?.joined_at || "—"}</b></div>
          <div className="kv"><span>Roles</span><b>{(selected.member?.roles||[]).length}</b></div>
        </div>
        <div>
          <h4>Warnings ({(selected.warnings||[]).length})</h4>
          {(selected.warnings||[]).slice(0,5).map(w => <div key={w.id} className="muted tiny">#{w.id} — {w.reason} </div>)}
          {(selected.warnings||[]).length===0 && <div className="muted tiny">No warnings.</div>}
        </div>
      </div>
    </div>}
  </div>;
}
