import React, { useEffect, useState } from "react";
import { api } from "../api/client";

export default function RolesPage({ guildId }) {
  const [roles, setRoles] = useState([]);
  const [name, setName] = useState(""); const [color, setColor] = useState("#5865F2");
  const [msg, setMsg] = useState(""); const [err, setErr] = useState("");
  async function load(){ try{ const d=await api(`/roles/${guildId}`); setRoles(d.roles||[]);}catch(e){setErr(e.message);} }
  useEffect(()=>{load();},[guildId]);
  async function create(){
    setMsg(""); setErr(""); try{ await api(`/roles/${guildId}`,{method:"POST", body:JSON.stringify({name,color})}); setName(""); setMsg("Role created."); load(); }catch(e){setErr(e.message);} }
  async function del(role){ if(!confirm(`Delete role ${role.name}?`)) return; setMsg(""); setErr(""); try{ await api(`/roles/${guildId}/${role.id}`,{method:"DELETE"}); setMsg("Role deleted."); load(); }catch(e){setErr(e.message);} }
  return <div className="stack">
    <div className="page-head"><div><div className="kicker">ROLES</div><h2>Role Management</h2><p className="muted">Manage roles through the bot (hierarchy/permission checks apply).</p></div></div>
    {msg && <div className="alert ok">{msg}</div>}
    {err && <div className="alert error">{err}</div>}
    <div className="card">
      <h3>Create Role</h3>
      <div className="row">
        <input placeholder="Role name" value={name} onChange={e=>setName(e.target.value)} />
        <input type="color" value={color} onChange={e=>setColor(e.target.value)} style={{width:64,padding:4}} />
        <button className="btn primary" onClick={create}>Create</button>
      </div>
    </div>
    <div className="card">
      <h3>Roles ({roles.length})</h3>
      <table className="table"><thead><tr><th>Role</th><th>ID</th><th>Position</th><th>Managed</th><th></th></tr></thead>
      <tbody>{roles.map(r => <tr key={r.id}><td><span className="role-dot" style={{background:r.color}}></span>{r.name}</td><td className="muted tiny">{r.id}</td><td>{r.position}</td><td>{r.managed?"Yes":"No"}</td><td><button className="btn ghost small danger-text" onClick={()=>del(r)} disabled={r.managed || r.name==="@everyone"}>Delete</button></td></tr>)}</tbody></table>
    </div>
  </div>;
}
