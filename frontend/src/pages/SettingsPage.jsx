import React, { useEffect, useState } from "react";
import { api } from "../api/client";

function Toggle({checked,onChange,label}) {
  return <label className="toggle"><input type="checkbox" checked={!!checked} onChange={e=>onChange(e.target.checked)} /><span>{label}</span></label>;
}

function Field({label,children}) { return <div className="field"><label>{label}</label>{children}</div>; }

function ChannelSelect({channels,value,onChange,types}) {
  const filtered = channels.filter(c => !types || types.includes(c.type));
  return <select value={value||""} onChange={e=>onChange(e.target.value||null)}>
    <option value="">— None —</option>
    {filtered.map(c => <option key={c.id} value={c.id}>#{c.name} ({c.id})</option>)}
  </select>;
}
function RoleSelect({roles,value,onChange}) {
  return <select value={value||""} onChange={e=>onChange(e.target.value||null)}>
    <option value="">— None —</option>
    {roles.map(r => <option key={r.id} value={r.id}>@{r.name}</option>)}
  </select>;
}

export default function SettingsPage({ guildId, mode }) {
  const [settings, setSettings] = useState(null);
  const [channels, setChannels] = useState([]);
  const [roles, setRoles] = useState([]);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => { (async()=>{
    try {
      const [s, c, r] = await Promise.all([api(`/settings/${guildId}`), api(`/meta/${guildId}/channels`), api(`/meta/${guildId}/roles`)]);
      setSettings(s.settings || {}); setChannels(c.channels||[]); setRoles(r.roles||[]);
    } catch(e){ setErr(e.message); }
  })(); }, [guildId]);

  function set(k,v){ setSettings(p=>({...p,[k]:v})); setMsg(""); setErr(""); }
  async function save(keys) {
    setSaving(true); setMsg(""); setErr("");
    try {
      const patch = {};
      keys.forEach(k => patch[k] = settings[k]);
      const res = await api(`/settings/${guildId}`, {method:"PATCH", body: JSON.stringify({settings: patch})});
      setSettings(res.settings); setMsg("Saved to database. The bot will use this configuration.");
    } catch(e){ setErr(e.message); } finally { setSaving(false); }
  }
  async function testWelcome() {
    setMsg(""); setErr("");
    try { const r = await api(`/messages/${guildId}/welcome-test`, {method:"POST"}); setMsg(r.message || "Test sent."); }
    catch(e){ setErr(e.message); }
  }

  if (!settings) return <div>{err ? <div className="alert error">{err}</div> : <div className="loader" />}</div>;
  const textTypes = [0,5]; // guild_text, announcement

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <div className="kicker">CONFIGURATION</div>
          <h2>{mode==="welcome"?"Welcome & Goodbye":mode==="automod"?"AutoMod":mode==="logging"?"Server Logging":mode==="tickets"?"Tickets":mode==="levels"?"Level System":"Server Settings"}</h2>
          <p className="muted">Changes are saved to the shared bot database and used by the live bot.</p>
        </div>
      </div>
      {msg && <div className="alert ok">{msg}</div>}
      {err && <div className="alert error">{err}</div>}

      {mode==="welcome" && <>
        <div className="card">
          <h3>Welcome Messages</h3>
          <Toggle checked={!!settings.welcome_enabled} onChange={v=>set("welcome_enabled",v)} label="Enable welcome messages" />
          <div className="grid two">
            <Field label="Welcome channel"><ChannelSelect channels={channels} types={textTypes} value={settings.welcome_channel_id} onChange={v=>set("welcome_channel_id",v)} /></Field>
          </div>
          <Field label="Welcome message template"><textarea rows={4} value={settings.welcome_message||""} onChange={e=>set("welcome_message",e.target.value)} placeholder="Welcome {user} to {server}! You are member #{member_count}." /></Field>
          <p className="muted tiny">Placeholders: {"{user} {username} {server} {member_count} {user_id}"}</p>
          <div className="row">
            <button className="btn primary" disabled={saving} onClick={()=>save(["welcome_enabled","welcome_channel_id","welcome_message"])}>{saving?"Saving...":"Save Welcome Settings"}</button>
            <button className="btn ghost" onClick={testWelcome}>Send Test Welcome</button>
          </div>
        </div>
        <div className="card">
          <h3>Goodbye Messages</h3>
          <Toggle checked={!!settings.farewell_enabled} onChange={v=>set("farewell_enabled",v)} label="Enable goodbye messages" />
          <div className="grid two">
            <Field label="Goodbye channel"><ChannelSelect channels={channels} types={textTypes} value={settings.farewell_channel_id} onChange={v=>set("farewell_channel_id",v)} /></Field>
          </div>
          <Field label="Goodbye message template"><textarea rows={4} value={settings.farewell_message||""} onChange={e=>set("farewell_message",e.target.value)} placeholder="{username} left {server}." /></Field>
          <div className="row">
            <button className="btn primary" disabled={saving} onClick={()=>save(["farewell_enabled","farewell_channel_id","farewell_message"])}>{saving?"Saving...":"Save Goodbye Settings"}</button>
          </div>
        </div>
      </>}

      {mode==="automod" && <div className="card">
        <h3>AutoMod</h3>
        <div className="grid two">
          <Toggle checked={!!settings.automod_enabled} onChange={v=>set("automod_enabled",v)} label="Enable AutoMod" />
          <Toggle checked={!!settings.automod_spam_enabled} onChange={v=>set("automod_spam_enabled",v)} label="Anti-spam" />
          <Toggle checked={!!settings.automod_mentions_enabled} onChange={v=>set("automod_mentions_enabled",v)} label="Mention spam limit" />
          <Toggle checked={!!settings.automod_invites_enabled} onChange={v=>set("automod_invites_enabled",v)} label="Block invite links" />
          <Toggle checked={!!settings.automod_links_enabled} onChange={v=>set("automod_links_enabled",v)} label="Block links" />
          <Toggle checked={!!settings.automod_badwords_enabled} onChange={v=>set("automod_badwords_enabled",v)} label="Banned words filter" />
          <Toggle checked={!!settings.automod_caps_enabled} onChange={v=>set("automod_caps_enabled",v)} label="Excessive caps" />
          <Toggle checked={!!settings.automod_duplicate_enabled} onChange={v=>set("automod_duplicate_enabled",v)} label="Duplicate messages" />
          <Toggle checked={!!settings.raid_protection_enabled} onChange={v=>set("raid_protection_enabled",v)} label="Raid protection" />
        </div>
        <div className="grid three" style={{marginTop:16}}>
          <Field label="Mention limit"><input type="number" value={settings.automod_mention_limit??5} onChange={e=>set("automod_mention_limit",Number(e.target.value))} /></Field>
          <Field label="Spam messages"><input type="number" value={settings.automod_spam_messages??5} onChange={e=>set("automod_spam_messages",Number(e.target.value))} /></Field>
          <Field label="Spam seconds"><input type="number" value={settings.automod_spam_seconds??8} onChange={e=>set("automod_spam_seconds",Number(e.target.value))} /></Field>
        </div>
        <Field label="Action (warn/delete/timeout)"><select value={settings.automod_action||"warn"} onChange={e=>set("automod_action",e.target.value)}><option value="warn">warn</option><option value="delete">delete</option><option value="timeout">timeout</option></select></Field>
        <button className="btn primary" disabled={saving} onClick={()=>save(["automod_enabled","automod_spam_enabled","automod_mentions_enabled","automod_invites_enabled","automod_links_enabled","automod_badwords_enabled","automod_caps_enabled","automod_duplicate_enabled","raid_protection_enabled","automod_mention_limit","automod_spam_messages","automod_spam_seconds","automod_duplicate_messages","automod_action"])}>{saving?"Saving...":"Save AutoMod Settings"}</button>
      </div>}

      {mode==="logging" && <div className="card">
        <h3>Server Logging Channels</h3>
        <p className="muted tiny">The bot uses these channels for log messages (shared with /logging commands).</p>
        <div className="grid two">
          <Field label="Default log channel"><ChannelSelect channels={channels} types={textTypes} value={settings.log_channel_id} onChange={v=>set("log_channel_id",v)} /></Field>
          <Field label="Mod log channel"><ChannelSelect channels={channels} types={textTypes} value={settings.modlog_channel_id} onChange={v=>set("modlog_channel_id",v)} /></Field>
          <Field label="Message log channel"><ChannelSelect channels={channels} types={textTypes} value={settings.message_log_channel_id} onChange={v=>set("message_log_channel_id",v)} /></Field>
          <Field label="Member log channel"><ChannelSelect channels={channels} types={textTypes} value={settings.member_log_channel_id} onChange={v=>set("member_log_channel_id",v)} /></Field>
          <Field label="Server log channel"><ChannelSelect channels={channels} types={textTypes} value={settings.server_log_channel_id} onChange={v=>set("server_log_channel_id",v)} /></Field>
        </div>
        <button className="btn primary" disabled={saving} onClick={()=>save(["log_channel_id","modlog_channel_id","message_log_channel_id","member_log_channel_id","server_log_channel_id"])}>{saving?"Saving...":"Save Logging Settings"}</button>
      </div>}

      {mode==="tickets" && <div className="card">
        <h3>Ticket System</h3>
        <div className="grid two">
          <Field label="Ticket category"><ChannelSelect channels={channels} types={[4]} value={settings.ticket_category_id} onChange={v=>set("ticket_category_id",v)} /></Field>
          <Field label="Ticket log channel"><ChannelSelect channels={channels} types={textTypes} value={settings.ticket_log_channel_id} onChange={v=>set("ticket_log_channel_id",v)} /></Field>
          <Field label="Support staff role"><RoleSelect roles={roles} value={settings.ticket_staff_role_id} onChange={v=>set("ticket_staff_role_id",v)} /></Field>
          <Field label="Transcript channel"><ChannelSelect channels={channels} types={textTypes} value={settings.ticket_transcript_channel_id} onChange={v=>set("ticket_transcript_channel_id",v)} /></Field>
        </div>
        <button className="btn primary" disabled={saving} onClick={()=>save(["ticket_category_id","ticket_log_channel_id","ticket_staff_role_id","ticket_transcript_channel_id"])}>{saving?"Saving...":"Save Ticket Settings"}</button>
      </div>}

      {mode==="levels" && <div className="card">
        <h3>Level System</h3>
        <Toggle checked={!!settings.level_enabled} onChange={v=>set("level_enabled",v)} label="Enable leveling" />
        <div className="grid three" style={{marginTop:16}}>
          <Field label="Min XP per message"><input type="number" value={settings.level_min_xp??15} onChange={e=>set("level_min_xp",Number(e.target.value))} /></Field>
          <Field label="Max XP per message"><input type="number" value={settings.level_max_xp??25} onChange={e=>set("level_max_xp",Number(e.target.value))} /></Field>
          <Field label="Cooldown (seconds)"><input type="number" value={settings.level_cooldown_seconds??60} onChange={e=>set("level_cooldown_seconds",Number(e.target.value))} /></Field>
        </div>
        <Field label="Level-up announce channel (optional)"><ChannelSelect channels={channels} types={textTypes} value={settings.level_announce_channel_id} onChange={v=>set("level_announce_channel_id",v)} /></Field>
        <button className="btn primary" disabled={saving} onClick={()=>save(["level_enabled","level_min_xp","level_max_xp","level_cooldown_seconds","level_announce_channel_id"])}>{saving?"Saving...":"Save Level Settings"}</button>
      </div>}

      {mode==="server" && <div className="card">
        <h3>Server / Bot Config (shared)</h3>
        <p className="muted">This page controls shared bot settings stored in the same database used by Discord slash commands. Server-name/icon changes can be added via Discord API where bot has permission; current build safely exposes config and operational controls.</p>
        <div className="kv"><span>Guild ID</span><b>{guildId}</b></div>
        <div className="kv"><span>Welcome enabled</span><b>{settings.welcome_enabled ? "Yes":"No"}</b></div>
        <div className="kv"><span>AutoMod enabled</span><b>{settings.automod_enabled ? "Yes":"No"}</b></div>
        <div className="kv"><span>Leveling enabled</span><b>{settings.level_enabled ? "Yes":"No"}</b></div>
      </div>}
    </div>
  );
}
