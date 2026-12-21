import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Bot,
  Database,
  Hand,
  MessageSquare,
  ScrollText,
  Settings,
  Shield,
  Ticket,
  Trophy,
} from "lucide-react";
import { api } from "../api/client";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import { useToast } from "../components/Toast.jsx";
import {
  Alert,
  ChannelSelect,
  Field,
  PageHead,
  Pill,
  RefreshButton,
  Toggle,
} from "../components/UI";

const TEXT_TYPES = [0, 5, 10, 11, 12];

function renderTemplate(template, { serverName }) {
  const raw = template || "";
  return raw
    .replaceAll("{user}", "@Test User")
    .replaceAll("{username}", "Test User")
    .replaceAll("{server}", serverName || "Your Server")
    .replaceAll("{member_count}", "128")
    .replaceAll("{user_id}", "123456789012345678");
}

export default function SettingsPage({ guildId, mode = "server", onGuildChange }) {
  const toast = useToast();
  const [settings, setSettings] = useState(null);
  const [guildName, setGuildName] = useState("");
  const [channels, setChannels] = useState([]);
  const [profile, setProfile] = useState({ name: "", description: "" });
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState("");
  const [testing, setTesting] = useState("");
  const [backupBusy, setBackupBusy] = useState(false);
  const [lastBackup, setLastBackup] = useState(null);

  const load = useCallback(async () => {
    try {
      const [s, c, p] = await Promise.all([
        api(`/settings/${guildId}`),
        api(`/meta/${guildId}/channels`),
        mode === "server" ? api(`/settings/profile/${guildId}`) : Promise.resolve(null),
      ]);
      setSettings(s.settings || {});
      setGuildName(s.guild?.name || "");
      setChannels(c.channels || []);
      if (p) setProfile(p.profile || { name: "", description: "" });
      setErr("");
    } catch (e) {
      setErr(e.message);
    } finally {
      setLoading(false);
    }
  }, [guildId, mode]);

  useEffect(() => {
    setLoading(true);
    load();
  }, [load]);

  useLiveRefresh(guildId, load, mode !== "server");

  function set(key, value) {
    setSettings((prev) => ({ ...prev, [key]: value }));
    setErr("");
  }

  async function save(keys, label) {
    setSaving(label);
    setErr("");
    try {
      const patch = {};
      for (const key of keys) {
        const value = settings[key];
        if (value === undefined) continue;
        patch[key] = value === "" ? null : value;
      }
      const res = await api(`/settings/${guildId}`, { method: "PATCH", body: { settings: patch } });
      setSettings(res.settings || {});
      toast.success(`${label} saved to the shared bot database.`);
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setSaving("");
    }
  }

  async function testMessage(kind) {
    setTesting(kind);
    setErr("");
    try {
      const res = await api(`/messages/${guildId}/${kind}-test`, { method: "POST" });
      toast.success(res.message || "Test message sent.");
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setTesting("");
    }
  }

  async function saveProfile() {
    setSaving("profile");
    setErr("");
    const name = (profile.name || "").trim();
    const description = (profile.description || "").trim();
    if (name.length < 2 || name.length > 100) {
      setErr("Server name must be between 2 and 100 characters.");
      setSaving("");
      return;
    }
    if (description.length > 300) {
      setErr("Server description must be 300 characters or fewer.");
      setSaving("");
      return;
    }
    try {
      const res = await api(`/settings/profile/${guildId}`, {
        method: "PATCH",
        body: { name, description },
      });
      setProfile(res.profile || { name, description });
      setGuildName(res.profile?.name || name);
      onGuildChange?.({ name: res.profile?.name || name });
      toast.success("Server profile updated through Discord.");
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setSaving("");
    }
  }

  async function createBackup() {
    setBackupBusy(true);
    setErr("");
    try {
      const res = await api(`/database/${guildId}/backup`, { method: "POST" });
      setLastBackup(res.backup);
      toast.success(`Backup created: ${res.backup?.filename || "database backup"}`);
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBackupBusy(false);
    }
  }

  const titles = {
    server: "Server Settings",
    welcome: "Welcome & Goodbye",
    logging: "Server Logging",
  };

  if (!settings) {
    return (
      <div className="stack">
        <PageHead
          kicker="CONFIGURATION"
          title={titles[mode] || "Server Settings"}
          subtitle="Changes are saved to the shared bot database and used by the live bot."
        />
        {err ? (
          <>
            <Alert type="error">{err}</Alert>
            <div>
              <button type="button" className="btn ghost" onClick={load}>
                Retry
              </button>
            </div>
          </>
        ) : (
          <div className="loader" />
        )}
      </div>
    );
  }

  const statusItems = [
    {
      key: "welcome",
      label: "Welcome Messages",
      enabled: !!settings.welcome_enabled,
      detail: settings.welcome_channel_id ? `Channel ${settings.welcome_channel_id}` : "Channel not set",
      to: `/app/${guildId}/welcome`,
      icon: Hand,
    },
    {
      key: "automod",
      label: "AutoMod",
      enabled: !!settings.automod_enabled,
      detail: `Action: ${settings.automod_action || "warn"}`,
      to: `/app/${guildId}/automod`,
      icon: Bot,
    },
    {
      key: "levels",
      label: "Level System",
      enabled: !!settings.level_enabled,
      detail: `${settings.level_min_xp ?? 15}–${settings.level_max_xp ?? 25} XP · ${settings.level_cooldown_seconds ?? 60}s cooldown`,
      to: `/app/${guildId}/levels`,
      icon: Trophy,
    },
    {
      key: "tickets",
      label: "Ticket System",
      enabled: !!settings.ticket_category_id || !!settings.ticket_staff_role_id,
      detail: settings.ticket_category_id
        ? `Category ${settings.ticket_category_id}`
        : "Category not configured",
      to: `/app/${guildId}/tickets`,
      icon: Ticket,
    },
    {
      key: "suggestions",
      label: "Suggestions",
      enabled: !!settings.suggest_channel_id,
      detail: settings.suggest_channel_id ? `Channel ${settings.suggest_channel_id}` : "Channel not set",
      to: `/app/${guildId}/suggestions`,
      icon: MessageSquare,
    },
    {
      key: "logging",
      label: "Server Logging",
      enabled: !!settings.log_channel_id,
      detail: settings.log_channel_id ? `Channel ${settings.log_channel_id}` : "Log channel not set",
      to: `/app/${guildId}/logging`,
      icon: ScrollText,
    },
    {
      key: "autorole",
      label: "Auto Role",
      enabled: !!settings.autorole_enabled,
      detail: settings.autorole_enabled ? "Enabled on member join" : "Disabled",
      to: `/app/${guildId}/roles`,
      icon: Shield,
    },
  ];

  return (
    <div className="stack">
      <PageHead
        kicker="CONFIGURATION"
        title={titles[mode] || "Server Settings"}
        subtitle="Changes are saved to the shared bot database and used by the live bot."
        actions={<RefreshButton onClick={load} loading={loading} />}
      />

      {err && (
        <Alert type="error" onClose={() => setErr("")}>
          {err}
        </Alert>
      )}

      {mode === "server" && (
        <>
          <div className="card">
            <div className="card-head">
              <div>
                <h3>Server Profile</h3>
                <p className="muted tiny">
                  Update the server name and description. These changes are sent to Discord as the bot.
                </p>
              </div>
              <span className="card-icon">
                <Settings size={18} />
              </span>
            </div>
            <div className="grid two">
              <Field label="Server name" hint="2–100 characters.">
                <input
                  value={profile.name || ""}
                  maxLength={100}
                  onChange={(e) => setProfile((p) => ({ ...p, name: e.target.value }))}
                  placeholder="Server name"
                />
              </Field>
              <Field
                label={`Description (${(profile.description || "").length}/300)`}
                hint="Shown in the server's public description."
              >
                <textarea
                  rows={4}
                  maxLength={300}
                  value={profile.description || ""}
                  onChange={(e) => setProfile((p) => ({ ...p, description: e.target.value }))}
                  placeholder="What is this server about?"
                />
              </Field>
            </div>
            <div className="row wrap">
              <button
                type="button"
                className="btn primary"
                onClick={saveProfile}
                disabled={saving === "profile"}
              >
                {saving === "profile" ? "Saving…" : "Save Server Profile"}
              </button>
              <span className="muted tiny">Guild ID: {guildId}</span>
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <h3>Configuration Overview</h3>
                <p className="muted tiny">Current state of every module stored in the shared database.</p>
              </div>
            </div>
            <div className="module-grid">
              {statusItems.map((item) => {
                const Icon = item.icon;
                return (
                  <Link className="module-tile" to={item.to} key={item.key}>
                    <span className={`module-icon${item.enabled ? " on" : ""}`}>
                      <Icon size={18} />
                    </span>
                    <span className="module-text">
                      <span className="module-title">{item.label}</span>
                      <span className="muted tiny">{item.detail}</span>
                    </span>
                    <Pill tone={item.enabled ? "ok" : "muted"}>
                      {item.enabled ? "Active" : "Off"}
                    </Pill>
                  </Link>
                );
              })}
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <h3>Backup Shortcut</h3>
                <p className="muted tiny">
                  Snapshots the shared database and stores it in the configured backup directory.
                </p>
              </div>
              <span className="card-icon">
                <Database size={18} />
              </span>
            </div>
            <div className="row wrap">
              <button type="button" className="btn primary" onClick={createBackup} disabled={backupBusy}>
                {backupBusy ? "Creating backup…" : "Create Backup Now"}
              </button>
              <Link className="btn ghost" to={`/app/${guildId}/database`}>
                Open Database &amp; Backups
              </Link>
              {lastBackup?.filename && (
                <span className="muted tiny">
                  Last backup this session: <b className="mono">{lastBackup.filename}</b>
                </span>
              )}
            </div>
          </div>
        </>
      )}

      {mode === "welcome" && (
        <>
          <div className="card">
            <div className="card-head">
              <div>
                <h3>Welcome Messages</h3>
                <p className="muted tiny">Sent when a new member joins the server.</p>
              </div>
              <Toggle
                checked={!!settings.welcome_enabled}
                onChange={(v) => set("welcome_enabled", v)}
                label="Enabled"
              />
            </div>
            <div className="grid two">
              <Field label="Welcome channel" hint="Text or announcement channel.">
                <ChannelSelect
                  channels={channels}
                  types={TEXT_TYPES}
                  value={settings.welcome_channel_id}
                  onChange={(v) => set("welcome_channel_id", v)}
                />
              </Field>
              <div className="field">
                <label>Live preview (sample data)</label>
                <div className="message-preview">
                  <div className="preview-title">Welcome</div>
                  <div className="preview-text">
                    {renderTemplate(
                      settings.welcome_message ||
                        "Welcome {user} to **{server}**! You are member **#{member_count}**.",
                      { serverName: guildName || profile.name }
                    )}
                  </div>
                </div>
              </div>
            </div>
            <Field
              label={`Welcome message template (${(settings.welcome_message || "").length}/2000)`}
              hint="Placeholders: {user} {username} {server} {member_count} {user_id}"
            >
              <textarea
                rows={4}
                maxLength={2000}
                value={settings.welcome_message || ""}
                onChange={(e) => set("welcome_message", e.target.value)}
                placeholder="Welcome {user} to {server}! You are member #{member_count}."
              />
            </Field>
            <div className="row wrap">
              <button
                type="button"
                className="btn primary"
                disabled={saving === "Welcome settings"}
                onClick={() =>
                  save(
                    ["welcome_enabled", "welcome_channel_id", "welcome_message"],
                    "Welcome settings"
                  )
                }
              >
                {saving === "Welcome settings" ? "Saving…" : "Save Welcome Settings"}
              </button>
              <button
                type="button"
                className="btn ghost"
                onClick={() => testMessage("welcome")}
                disabled={testing === "welcome" || !settings.welcome_channel_id}
                title={
                  settings.welcome_channel_id
                    ? "Uses the saved database settings"
                    : "Choose and save a welcome channel first"
                }
              >
                {testing === "welcome" ? "Sending…" : "Send Test Welcome"}
              </button>
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <h3>Goodbye Messages</h3>
                <p className="muted tiny">Sent when a member leaves the server.</p>
              </div>
              <Toggle
                checked={!!settings.farewell_enabled}
                onChange={(v) => set("farewell_enabled", v)}
                label="Enabled"
              />
            </div>
            <div className="grid two">
              <Field label="Goodbye channel" hint="Text or announcement channel.">
                <ChannelSelect
                  channels={channels}
                  types={TEXT_TYPES}
                  value={settings.farewell_channel_id}
                  onChange={(v) => set("farewell_channel_id", v)}
                />
              </Field>
              <div className="field">
                <label>Live preview (sample data)</label>
                <div className="message-preview">
                  <div className="preview-title">Goodbye</div>
                  <div className="preview-text">
                    {renderTemplate(settings.farewell_message || "{username} left **{server}**.", {
                      serverName: guildName || profile.name,
                    })}
                  </div>
                </div>
              </div>
            </div>
            <Field
              label={`Goodbye message template (${(settings.farewell_message || "").length}/2000)`}
              hint="Placeholders: {user} {username} {server} {member_count} {user_id}"
            >
              <textarea
                rows={4}
                maxLength={2000}
                value={settings.farewell_message || ""}
                onChange={(e) => set("farewell_message", e.target.value)}
                placeholder="{username} left {server}."
              />
            </Field>
            <div className="row wrap">
              <button
                type="button"
                className="btn primary"
                disabled={saving === "Goodbye settings"}
                onClick={() =>
                  save(
                    ["farewell_enabled", "farewell_channel_id", "farewell_message"],
                    "Goodbye settings"
                  )
                }
              >
                {saving === "Goodbye settings" ? "Saving…" : "Save Goodbye Settings"}
              </button>
              <button
                type="button"
                className="btn ghost"
                onClick={() => testMessage("farewell")}
                disabled={testing === "farewell" || !settings.farewell_channel_id}
                title={
                  settings.farewell_channel_id
                    ? "Uses the saved database settings"
                    : "Choose and save a goodbye channel first"
                }
              >
                {testing === "farewell" ? "Sending…" : "Send Test Goodbye"}
              </button>
            </div>
          </div>
        </>
      )}

      {mode === "logging" && (
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Server Logging Channels</h3>
              <p className="muted tiny">
                The bot uses these channels for log messages (shared with the logging commands).
              </p>
            </div>
            <span className="card-icon">
              <ScrollText size={18} />
            </span>
          </div>
          <div className="grid two">
            <Field label="Default log channel">
              <ChannelSelect
                channels={channels}
                types={TEXT_TYPES}
                value={settings.log_channel_id}
                onChange={(v) => set("log_channel_id", v)}
              />
            </Field>
            <Field label="Mod log channel">
              <ChannelSelect
                channels={channels}
                types={TEXT_TYPES}
                value={settings.modlog_channel_id}
                onChange={(v) => set("modlog_channel_id", v)}
              />
            </Field>
            <Field label="Message log channel">
              <ChannelSelect
                channels={channels}
                types={TEXT_TYPES}
                value={settings.message_log_channel_id}
                onChange={(v) => set("message_log_channel_id", v)}
              />
            </Field>
            <Field label="Member log channel">
              <ChannelSelect
                channels={channels}
                types={TEXT_TYPES}
                value={settings.member_log_channel_id}
                onChange={(v) => set("member_log_channel_id", v)}
              />
            </Field>
            <Field label="Server log channel">
              <ChannelSelect
                channels={channels}
                types={TEXT_TYPES}
                value={settings.server_log_channel_id}
                onChange={(v) => set("server_log_channel_id", v)}
              />
            </Field>
          </div>
          <button
            type="button"
            className="btn primary"
            disabled={saving === "Logging settings"}
            onClick={() =>
              save(
                [
                  "log_channel_id",
                  "modlog_channel_id",
                  "message_log_channel_id",
                  "member_log_channel_id",
                  "server_log_channel_id",
                ],
                "Logging settings"
              )
            }
          >
            {saving === "Logging settings" ? "Saving…" : "Save Logging Settings"}
          </button>
        </div>
      )}
    </div>
  );
}
