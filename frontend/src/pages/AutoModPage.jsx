import React, { useCallback, useEffect, useState } from "react";
import { Ban, Bot, Plus, Shield, X } from "lucide-react";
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
  RoleSelect,
  Toggle,
} from "../components/UI";

const TOGGLES = [
  ["automod_enabled", "Enable AutoMod", "Master switch for automatic moderation."],
  ["automod_spam_enabled", "Anti-spam", "Detect rapid message bursts."],
  ["automod_mentions_enabled", "Mention spam limit", "Limit mass user mentions."],
  ["automod_invites_enabled", "Block invite links", "Remove Discord invites from non-whitelisted members."],
  ["automod_links_enabled", "Block links", "Remove external links from non-whitelisted members."],
  ["automod_badwords_enabled", "Banned words filter", "Filter words from the banned word list."],
  ["automod_caps_enabled", "Excessive caps", "Filter messages that are mostly capital letters."],
  ["automod_duplicate_enabled", "Duplicate messages", "Detect repeated messages."],
  ["raid_protection_enabled", "Raid protection", "Extra protection during join spikes."],
];

const NUMBERS = [
  ["automod_mention_limit", "Mention limit", 2, 20, "Max user mentions allowed per message."],
  ["automod_spam_messages", "Spam messages", 3, 20, "Messages allowed inside the spam window."],
  ["automod_spam_seconds", "Spam window (seconds)", 3, 30, "Time window used for spam detection."],
  ["automod_duplicate_messages", "Duplicate threshold", 2, 10, "Repeated messages before action is taken."],
];

const SETTING_KEYS = [
  ...TOGGLES.map(([key]) => key),
  ...NUMBERS.map(([key]) => key),
  "automod_action",
];

export default function AutoModPage({ guildId }) {
  const toast = useToast();
  const [settings, setSettings] = useState(null);
  const [bannedWords, setBannedWords] = useState([]);
  const [whitelistRoles, setWhitelistRoles] = useState([]);
  const [whitelistChannels, setWhitelistChannels] = useState([]);
  const [channels, setChannels] = useState([]);
  const [roles, setRoles] = useState([]);
  const [newWord, setNewWord] = useState("");
  const [newRole, setNewRole] = useState("");
  const [newChannel, setNewChannel] = useState("");
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    try {
      const [automod, c, r] = await Promise.all([
        api(`/data/${guildId}/automod`),
        api(`/meta/${guildId}/channels`),
        api(`/meta/${guildId}/roles`),
      ]);
      setSettings(automod.settings || {});
      setBannedWords(automod.banned_words || []);
      setWhitelistRoles(automod.whitelist_roles || []);
      setWhitelistChannels(automod.whitelist_channels || []);
      setChannels(c.channels || []);
      setRoles(r.roles || []);
      setErr("");
    } catch (e) {
      setErr(e.message);
    } finally {
      setLoading(false);
    }
  }, [guildId]);

  useEffect(() => {
    setLoading(true);
    load();
  }, [load]);

  useLiveRefresh(guildId, load);

  function set(key, value) {
    setSettings((prev) => ({ ...prev, [key]: value }));
    setErr("");
  }

  function channelLabel(id) {
    const channel = channels.find((c) => String(c.id) === String(id));
    return channel ? `#${channel.name}` : `Channel ${id}`;
  }

  function roleLabel(id) {
    const role = roles.find((r) => String(r.id) === String(id));
    return role ? `@${role.name}` : `Role ${id}`;
  }

  async function saveSettings() {
    setErr("");
    for (const [key, label, min, max] of NUMBERS) {
      const raw = settings[key];
      if (!Number.isInteger(raw) || raw < min || raw > max) {
        setErr(`${label} must be a whole number between ${min} and ${max}.`);
        return;
      }
    }
    setSaving(true);
    try {
      const patch = {};
      for (const key of SETTING_KEYS) patch[key] = settings[key];
      const res = await api(`/settings/${guildId}`, { method: "PATCH", body: { settings: patch } });
      setSettings(res.settings || {});
      toast.success("AutoMod settings saved to the shared bot database.");
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setSaving(false);
    }
  }

  async function addWord() {
    const word = newWord.trim().toLowerCase();
    if (!word) {
      setErr("Enter a word to add.");
      return;
    }
    if (/\s/.test(word)) {
      setErr("Banned words cannot contain spaces.");
      return;
    }
    setBusy("add-word");
    setErr("");
    try {
      await api(`/data/${guildId}/automod/words`, { method: "POST", body: { word } });
      setNewWord("");
      toast.success(`Added banned word “${word}”.`);
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function removeWord(word) {
    if (!confirm(`Remove “${word}” from the banned words list?`)) return;
    setBusy(`word:${word}`);
    setErr("");
    try {
      await api(`/data/${guildId}/automod/words/${encodeURIComponent(word)}`, { method: "DELETE" });
      toast.success(`Removed “${word}”.`);
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function addWhitelistRole() {
    if (!newRole) {
      setErr("Select a role to whitelist.");
      return;
    }
    setBusy("add-role");
    setErr("");
    try {
      await api(`/data/${guildId}/automod/whitelist/roles`, {
        method: "POST",
        body: { role_id: newRole },
      });
      setNewRole("");
      toast.success(`Whitelisted ${roleLabel(newRole)}.`);
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function removeWhitelistRole(roleId) {
    setBusy(`role:${roleId}`);
    setErr("");
    try {
      await api(`/data/${guildId}/automod/whitelist/roles/${roleId}`, { method: "DELETE" });
      toast.success(`Removed ${roleLabel(roleId)} from the whitelist.`);
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function addWhitelistChannel() {
    if (!newChannel) {
      setErr("Select a channel to whitelist.");
      return;
    }
    setBusy("add-channel");
    setErr("");
    try {
      await api(`/data/${guildId}/automod/whitelist/channels`, {
        method: "POST",
        body: { channel_id: newChannel },
      });
      toast.success(`Whitelisted ${channelLabel(newChannel)}.`);
      setNewChannel("");
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function removeWhitelistChannel(channelId) {
    setBusy(`channel:${channelId}`);
    setErr("");
    try {
      await api(`/data/${guildId}/automod/whitelist/channels/${channelId}`, { method: "DELETE" });
      toast.success(`Removed ${channelLabel(channelId)} from the whitelist.`);
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  if (!settings) {
    return (
      <div className="stack">
        <PageHead
          kicker="AUTOMOD"
          title="AutoMod"
          subtitle="Configure automatic moderation filters and exemptions."
        />
        {err ? <Alert type="error">{err}</Alert> : <div className="loader" />}
      </div>
    );
  }

  return (
    <div className="stack">
      <PageHead
        kicker="AUTOMOD"
        title="AutoMod"
        subtitle="Configure automatic moderation filters, banned words, and whitelist exemptions."
        actions={<RefreshButton onClick={load} loading={loading} />}
      />

      {err && (
        <Alert type="error" onClose={() => setErr("")}>
          {err}
        </Alert>
      )}

      <div className="card">
        <div className="card-head">
          <div>
            <h3>AutoMod Settings</h3>
            <p className="muted tiny">
              Saved to the shared database. The bot applies these filters on incoming messages.
            </p>
          </div>
          <span className="card-icon">
            <Bot size={18} />
          </span>
        </div>

        <div className="toggle-grid">
          {TOGGLES.map(([key, label, hint]) => (
            <Toggle
              key={key}
              checked={!!settings[key]}
              onChange={(v) => set(key, v)}
              label={label}
              hint={hint}
            />
          ))}
        </div>

        <div className="divider" />

        <div className="grid four">
          {NUMBERS.map(([key, label, min, max, hint]) => (
            <Field key={key} label={label} hint={hint}>
              <input
                type="number"
                min={min}
                max={max}
                value={settings[key] ?? ""}
                onChange={(e) => {
                  const raw = e.target.value;
                  set(key, raw === "" ? "" : Number(raw));
                }}
              />
            </Field>
          ))}
          <Field label="Action" hint="What happens when a filter triggers.">
            <select
              value={settings.automod_action || "warn"}
              onChange={(e) => set("automod_action", e.target.value)}
            >
              <option value="warn">Warn (log a warning)</option>
              <option value="delete">Delete message</option>
              <option value="timeout">Timeout member</option>
            </select>
          </Field>
        </div>

        <div className="row wrap">
          <button type="button" className="btn primary" onClick={saveSettings} disabled={saving}>
            {saving ? "Saving…" : "Save AutoMod Settings"}
          </button>
        </div>
      </div>

      <div className="grid two">
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Banned Words</h3>
              <p className="muted tiny">Used when the banned words filter is enabled.</p>
            </div>
            <Pill tone={bannedWords.length ? "warn" : "muted"}>{bannedWords.length}</Pill>
          </div>
          <div className="row wrap">
            <input
              value={newWord}
              onChange={(e) => setNewWord(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  addWord();
                }
              }}
              placeholder="Enter a word (no spaces)"
              maxLength={64}
              style={{ flex: "1 1 200px" }}
            />
            <button
              type="button"
              className="btn primary"
              onClick={addWord}
              disabled={busy === "add-word"}
            >
              <Plus size={15} /> {busy === "add-word" ? "Adding…" : "Add Word"}
            </button>
          </div>
          {bannedWords.length === 0 ? (
            <p className="muted empty-inline">No banned words configured.</p>
          ) : (
            <div className="chip-list">
              {bannedWords.map((word) => (
                <span className="chip" key={word}>
                  <Ban size={13} />
                  <span className="mono">{word}</span>
                  <button
                    type="button"
                    className="chip-remove"
                    onClick={() => removeWord(word)}
                    disabled={busy === `word:${word}`}
                    aria-label={`Remove ${word}`}
                  >
                    <X size={13} />
                  </button>
                </span>
              ))}
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-head">
            <div>
              <h3>Whitelist Roles</h3>
              <p className="muted tiny">Members with these roles bypass AutoMod filters.</p>
            </div>
            <Pill tone={whitelistRoles.length ? "ok" : "muted"}>{whitelistRoles.length}</Pill>
          </div>
          <div className="row wrap">
            <div style={{ flex: "1 1 200px" }}>
              <RoleSelect
                roles={roles}
                value={newRole}
                onChange={setNewRole}
                placeholder="Select a role"
                allowNone={false}
              />
            </div>
            <button
              type="button"
              className="btn primary"
              onClick={addWhitelistRole}
              disabled={busy === "add-role"}
            >
              <Plus size={15} /> Add Role
            </button>
          </div>
          {whitelistRoles.length === 0 ? (
            <p className="muted empty-inline">No whitelisted roles.</p>
          ) : (
            <div className="chip-list">
              {whitelistRoles.map((roleId) => (
                <span className="chip" key={roleId}>
                  <Shield size={13} />
                  <span>{roleLabel(roleId)}</span>
                  <button
                    type="button"
                    className="chip-remove"
                    onClick={() => removeWhitelistRole(roleId)}
                    disabled={busy === `role:${roleId}`}
                    aria-label={`Remove ${roleLabel(roleId)}`}
                  >
                    <X size={13} />
                  </button>
                </span>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h3>Whitelist Channels</h3>
            <p className="muted tiny">AutoMod does not act on messages sent in these channels.</p>
          </div>
          <Pill tone={whitelistChannels.length ? "ok" : "muted"}>{whitelistChannels.length}</Pill>
        </div>
        <div className="row wrap">
          <div style={{ flex: "1 1 240px" }}>
            <ChannelSelect
              channels={channels}
              types={[0, 2, 5, 13]}
              value={newChannel}
              onChange={(v) => setNewChannel(v || "")}
              placeholder="Select a channel"
              allowNone={false}
            />
          </div>
          <button
            type="button"
            className="btn primary"
            onClick={addWhitelistChannel}
            disabled={busy === "add-channel"}
          >
            <Plus size={15} /> Add Channel
          </button>
        </div>
        {whitelistChannels.length === 0 ? (
          <p className="muted empty-inline">No whitelisted channels.</p>
        ) : (
          <div className="chip-list">
            {whitelistChannels.map((channelId) => (
              <span className="chip" key={channelId}>
                <span>{channelLabel(channelId)}</span>
                <button
                  type="button"
                  className="chip-remove"
                  onClick={() => removeWhitelistChannel(channelId)}
                  disabled={busy === `channel:${channelId}`}
                  aria-label={`Remove ${channelLabel(channelId)}`}
                >
                  <X size={13} />
                </button>
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
