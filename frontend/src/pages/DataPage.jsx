import React, { useEffect, useState } from "react";
import { api } from "../api/client";

export default function DataPage({ guildId, kind }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  useEffect(()=>{ (async()=>{
    setErr(""); setData(null);
    try {
      if (kind==="suggestions") setData(await api(`/data/${guildId}/suggestions`));
      else if (kind==="giveaways") setData(await api(`/data/${guildId}/giveaways`));
      else if (kind==="reaction_roles") setData({info:true});
      else if (kind==="utility") setData({info:true});
      else if (kind==="database") setData({info:true});
    } catch(e){ setErr(e.message); }
  })(); }, [guildId, kind]);

  const titles = {suggestions:"Suggestions", giveaways:"Giveaways", reaction_roles:"Reaction Roles", utility:"Utility Tools", database:"Database & Backups"};
  return <div className="stack">
    <div className="page-head"><div><div className="kicker">PRIME CONTROL</div><h2>{titles[kind]||kind}</h2></div></div>
    {err && <div className="alert error">{err}</div>}
    {kind==="suggestions" && <div className="card">
      <h3>Suggestions (from shared DB)</h3>
      {!data ? <div className="loader"/> : (data.suggestions||[]).length===0 ? <p className="muted">No suggestions yet.</p> :
      <table className="table"><thead><tr><th>ID</th><th>User</th><th>Status</th><th>Content</th></tr></thead>
      <tbody>{(data.suggestions||[]).map(s=><tr key={s.id}><td>{s.id}</td><td>{s.user_id}</td><td>{s.status}</td><td className="muted">{s.content}</td></tr>)}</tbody></table>}
    </div>}
    {kind==="giveaways" && <div className="card">
      <h3>Giveaways (from shared DB)</h3>
      {!data ? <div className="loader"/> : (data.giveaways||[]).length===0 ? <p className="muted">No giveaways yet.</p> :
      <table className="table"><thead><tr><th>ID</th><th>Prize</th><th>Winners</th><th>Ended</th><th>Ends at</th></tr></thead>
      <tbody>{(data.giveaways||[]).map(g=><tr key={g.id}><td>{g.id}</td><td>{g.prize}</td><td>{g.winners_count}</td><td>{g.ended?"Yes":"No"}</td><td className="muted tiny">{g.ends_at}</td></tr>)}</tbody></table>}
    </div>}
    {kind==="reaction_roles" && <div className="card"><h3>Reaction Roles</h3><p className="muted">Reaction role panels are stored in the bot database (<code>reaction_roles</code> table). The bot already handles button-based role panels. This page can be extended to create panels via a bot endpoint; current safe build shows the shared config state and uses existing bot commands/UI for panel creation.</p></div>}
    {kind==="utility" && <div className="card"><h3>Utility Tools</h3><p className="muted">Use the Overview, Members, Roles, and Announcements pages for live server/member/role info and message tools. Poll/embed tools are available through the bot and can be wired here as additional endpoints.</p></div>}
    {kind==="database" && <div className="card"><h3>Database</h3><p className="muted">The dashboard uses the same SQLite database as the bot: <code>database/bot.db</code>. Backups can be created with the bot's existing backup task and the local file system. For safety, this web UI does not expose raw DB file download publicly.</p><div className="kv"><span>Shared DB</span><b>database/bot.db</b></div><div className="kv"><span>Backup dir</span><b>database/backups/</b></div></div>}
  </div>;
}
