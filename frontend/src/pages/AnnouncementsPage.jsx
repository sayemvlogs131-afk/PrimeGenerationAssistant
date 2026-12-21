import React, { useEffect, useState } from "react";
import { api } from "../api/client";

export default function AnnouncementsPage({ guildId }) {
  const [channels, setChannels] = useState([]);
  const [channelId, setChannelId] = useState("");
  const [content, setContent] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [color, setColor] = useState("#2B2D7F");
  const [mentionEveryone, setMentionEveryone] = useState(false);
  const [msg, setMsg] = useState(""); const [err, setErr] = useState("");
  useEffect(()=>{ (async()=>{ try{ const d=await api(`/meta/${guildId}/channels`); setChannels((d.channels||[]).filter(c=>[0,5].includes(c.type))); }catch(e){setErr(e.message);} })(); },[guildId]);

  async function send() {
    setMsg(""); setErr("");
    if (!channelId) return setErr("Select a channel.");
    if (!confirm("Send this message now?")) return;
    try {
      const r = await api(`/messages/${guildId}/announce`, {method:"POST", body: JSON.stringify({channel_id:Number(channelId), content, mention_everyone:mentionEveryone, embed: (title||description)?{title,description,color}:null})});
      setMsg(`Message sent (ID ${r.message_id}).`);
    } catch(e){ setErr(e.message); }
  }

  return <div className="stack">
    <div className="page-head"><div><div className="kicker">ANNOUNCEMENTS</div><h2>Announcement / Embed Builder</h2><p className="muted">Send a real message through the bot. Nothing is sent until you confirm.</p></div></div>
    {msg && <div className="alert ok">{msg}</div>}
    {err && <div className="alert error">{err}</div>}
    <div className="grid two">
      <div className="card">
        <h3>Compose</h3>
        <div className="field"><label>Channel</label><select value={channelId} onChange={e=>setChannelId(e.target.value)}><option value="">Select channel</option>{channels.map(c=><option key={c.id} value={c.id}>#{c.name}</option>)}</select></div>
        <div className="field"><label>Message content (optional)</label><textarea rows={3} value={content} onChange={e=>setContent(e.target.value)} /></div>
        <div className="field"><label>Embed title</label><input value={title} onChange={e=>setTitle(e.target.value)} /></div>
        <div className="field"><label>Embed description</label><textarea rows={5} value={description} onChange={e=>setDescription(e.target.value)} /></div>
        <div className="field"><label>Embed color</label><input type="color" value={color} onChange={e=>setColor(e.target.value)} /></div>
        <label className="toggle"><input type="checkbox" checked={mentionEveryone} onChange={e=>setMentionEveryone(e.target.checked)} /><span>Mention @everyone (use carefully)</span></label>
        <div className="row"><button className="btn primary" onClick={send}>Send Message</button></div>
      </div>
      <div className="card">
        <h3>Preview</h3>
        <div className="embed-preview" style={{borderLeftColor:color}}>
          {title && <div className="embed-title">{title}</div>}
          {description && <div className="embed-desc">{description}</div>}
          {!title && !description && <div className="muted">Embed preview will appear here.</div>}
        </div>
        {content && <div className="muted" style={{marginTop:12}}><b>Content:</b> {content}</div>}
      </div>
    </div>
  </div>;
}
