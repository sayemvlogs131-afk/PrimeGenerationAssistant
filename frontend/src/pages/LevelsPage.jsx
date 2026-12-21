import React, { useCallback, useEffect, useState } from "react";
import { Hash, Plus, Shield, Star, Trophy, X } from "lucide-react";
import { api } from "../api/client";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import { useToast } from "../components/Toast.jsx";
import {
  Alert,
  ChannelSelect,
  Empty,
  Field,
  PageHead,
  Pill,
  RefreshButton,
  RoleSelect,
  Toggle,
  formatDate,
} from "../components/UI";

const TEXT_TYPES = [0, 5, 10, 11, 12];

export default function LevelsPage({ guildId }) {
  const toast = useToast();
  const [tab, setTab] = useState("leaderboard");
  const [settings, setSettings] = useState(null);
  const [leaderboard, setLeaderboard] = useState([]);
  const [rewards, setRewards] = useState([]);
  const [disabledChannels, setDisabledChannels] = useState([]);
  const [disabledRoles, setDisabledRoles] = useState([]);
  const [channels, setChannels] = useState([]);
  const [roles, setRoles] = useState([]);
  const [newRewardLevel, setNewRewardLevel] = useState("5");
  const [newRewardRole, setNewRewardRole] = useState("");
  const [newDisabledChannel, setNewDisabledChannel] = useState("");
  const [newDisabledRole, setNewDisabledRole] = useState("");
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    try {
      const [s, lvl, c, r] = await Promise.all([
        api(`/settings/${guildId}`),
        api(`/data/${guildId}/leveling`),
        api(`/meta/${guildId}/channels`),
        api(`/meta/${guildId}/roles`),
      ]);
      setSettings(s.settings || {});
      setLeaderboard(lvl.leaderboard || []);
      setRewards(lvl.rewards || []);
      setDisabledChannels(lvl.disabled_channels || []);
      setDisabledRoles(lvl.disabled_roles || []);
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

  function roleColor(id) {
    const role = roles.find((r) => String(r.id) === String(id));
    return role?.color || "#5b7cfa";
  }

  async function saveSettings() {
    setErr("");
    const minXp = settings.level_min_xp;
    const maxXp = settings.level_max_xp;
    const cooldown = settings.level_cooldown_seconds;
    if (!Number.isInteger(minXp) || minXp < 1 || minXp > 100) {
      setErr("Minimum XP per message must be a whole number between 1 and 100.");
      return;
    }
    if (!Number.isInteger(maxXp) || maxXp < 1 || maxXp > 100) {
      setErr("Maximum XP per message must be a whole number between 1 and 100.");
      return;
    }
    if (minXp > maxXp) {
      setErr("Minimum XP cannot be greater than maximum XP.");
      return;
    }
    if (!Number.isInteger(cooldown) || cooldown < 10 || cooldown > 300) {
      setErr("Cooldown must be a whole number between 10 and 300 seconds.");
      return;
    }
    setSaving(true);
    try {
      const patch = {
        level_enabled: settings.level_enabled,
        level_announce_channel_id: settings.level_announce_channel_id,
        level_min_xp: minXp,
        level_max_xp: maxXp,
        level_cooldown_seconds: cooldown,
      };
      const res = await api(`/settings/${guildId}`, { method: "PATCH", body: { settings: patch } });
      setSettings(res.settings || {});
      toast.success("Level settings saved to the shared bot database.");
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setSaving(false);
    }
  }

  async function addReward() {
    setErr("");
    const level = Number(newRewardLevel);
    if (!Number.isInteger(level) || level < 1 || level > 500) {
      setErr("Reward level must be a whole number between 1 and 500.");
      return;
    }
    if (!newRewardRole) {
      setErr("Select a role for this reward.");
      return;
    }
    setBusy("add-reward");
    try {
      await api(`/data/${guildId}/leveling/rewards`, {
        method: "POST",
        body: { level, role_id: newRewardRole },
      });
      toast.success(`Level ${level} reward set to ${roleLabel(newRewardRole)}.`);
      setNewRewardRole("");
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function removeReward(reward) {
    if (!confirm(`Remove the level ${reward.level} reward (${roleLabel(reward.role_id)})?`)) return;
    setBusy(`reward:${reward.level}:${reward.role_id}`);
    setErr("");
    try {
      await api(`/data/${guildId}/leveling/rewards/${reward.level}/${reward.role_id}`, {
        method: "DELETE",
      });
      toast.success("Level reward removed.");
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function addDisabledChannel() {
    if (!newDisabledChannel) {
      setErr("Select a channel first.");
      return;
    }
    setBusy("add-channel");
    setErr("");
    try {
      await api(`/data/${guildId}/leveling/disabled-channels`, {
        method: "POST",
        body: { channel_id: newDisabledChannel },
      });
      toast.success(`${channelLabel(newDisabledChannel)} excluded from XP gain.`);
      setNewDisabledChannel("");
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function removeDisabledChannel(channelId) {
    setBusy(`channel:${channelId}`);
    setErr("");
    try {
      await api(`/data/${guildId}/leveling/disabled-channels/${channelId}`, { method: "DELETE" });
      toast.success(`${channelLabel(channelId)} re-enabled for XP.`);
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function addDisabledRole() {
    if (!newDisabledRole) {
      setErr("Select a role first.");
      return;
    }
    setBusy("add-role");
    setErr("");
    try {
      await api(`/data/${guildId}/leveling/disabled-roles`, {
        method: "POST",
        body: { role_id: newDisabledRole },
      });
      toast.success(`${roleLabel(newDisabledRole)} excluded from XP gain.`);
      setNewDisabledRole("");
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function removeDisabledRole(roleId) {
    setBusy(`role:${roleId}`);
    setErr("");
    try {
      await api(`/data/${guildId}/leveling/disabled-roles/${roleId}`, { method: "DELETE" });
      toast.success(`${roleLabel(roleId)} re-enabled for XP.`);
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
          kicker="LEVEL SYSTEM"
          title="Level System"
          subtitle="Manage XP settings, leaderboard, level rewards and XP restrictions."
        />
        {err ? <Alert type="error">{err}</Alert> : <div className="loader" />}
      </div>
    );
  }

  const tabs = [
    ["leaderboard", `Leaderboard (${leaderboard.length})`],
    ["settings", "Level Settings"],
    ["rewards", `Rewards (${rewards.length})`],
    ["restrictions", "Restrictions"],
  ];

  return (
    <div className="stack">
      <PageHead
        kicker="LEVEL SYSTEM"
        title="Level System"
        subtitle="Manage XP settings, leaderboard, level rewards and XP restrictions."
        actions={<RefreshButton onClick={load} loading={loading} />}
      />

      {err && (
        <Alert type="error" onClose={() => setErr("")}>
          {err}
        </Alert>
      )}

      <div className="tabs" role="tablist" aria-label="Level system sections">
        {tabs.map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            className={`tab${tab === key ? " active" : ""}`}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "leaderboard" && (
        <div className="card">
          <div className="card-head">
            <div>
              <h3>XP Leaderboard</h3>
              <p className="muted tiny">
                Top {leaderboard.length} members ordered by XP. Data comes from the shared bot database.
              </p>
            </div>
            <Pill tone={settings.level_enabled ? "ok" : "muted"}>
              Leveling {settings.level_enabled ? "enabled" : "disabled"}
            </Pill>
          </div>
          {leaderboard.length === 0 ? (
            <Empty icon={Trophy} title="No XP recorded yet">
              Members will appear here once the bot starts tracking XP in this server.
            </Empty>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Rank</th>
                    <th>Member</th>
                    <th>Level</th>
                    <th>XP</th>
                    <th>Last XP</th>
                  </tr>
                </thead>
                <tbody>
                  {leaderboard.map((row, index) => {
                    const name = row.display_name || row.username || row.user_id;
                    return (
                      <tr key={row.user_id}>
                        <td>
                          <span className={`rank-badge${index < 3 ? ` top-${index + 1}` : ""}`}>
                            #{index + 1}
                          </span>
                        </td>
                        <td>
                          <div className="member-cell">
                            {row.avatar ? (
                              <img className="avatar" src={row.avatar} alt="" />
                            ) : (
                              <div className="avatar fallback">{String(name || "?").slice(0, 1).toUpperCase()}</div>
                            )}
                            <div>
                              <div>{name}</div>
                              <div className="muted tiny mono">
                                {row.username ? `@${row.username} · ` : ""}
                                {row.user_id}
                              </div>
                            </div>
                          </div>
                        </td>
                        <td>
                          <Pill tone="accent">Level {row.level}</Pill>
                        </td>
                        <td>
                          <b>{Number(row.xp || 0).toLocaleString()}</b>
                        </td>
                        <td className="muted tiny nowrap">{formatDate(row.last_xp_at)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {tab === "settings" && (
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Level Settings</h3>
              <p className="muted tiny">
                Controls how members earn XP. Saved to the shared database used by the bot.
              </p>
            </div>
            <Toggle
              checked={!!settings.level_enabled}
              onChange={(v) => set("level_enabled", v)}
              label="Enable leveling"
            />
          </div>
          <div className="grid three">
            <Field label="Minimum XP per message" hint="1–100 XP.">
              <input
                type="number"
                min={1}
                max={100}
                value={settings.level_min_xp ?? 15}
                onChange={(e) => set("level_min_xp", Number(e.target.value))}
              />
            </Field>
            <Field label="Maximum XP per message" hint="1–100 XP, at least the minimum.">
              <input
                type="number"
                min={1}
                max={100}
                value={settings.level_max_xp ?? 25}
                onChange={(e) => set("level_max_xp", Number(e.target.value))}
              />
            </Field>
            <Field label="XP cooldown (seconds)" hint="10–300 seconds between XP gains.">
              <input
                type="number"
                min={10}
                max={300}
                value={settings.level_cooldown_seconds ?? 60}
                onChange={(e) => set("level_cooldown_seconds", Number(e.target.value))}
              />
            </Field>
          </div>
          <Field label="Level-up announcement channel" hint="Leave as None to keep level-ups private.">
            <ChannelSelect
              channels={channels}
              types={TEXT_TYPES}
              value={settings.level_announce_channel_id}
              onChange={(v) => set("level_announce_channel_id", v)}
            />
          </Field>
          <div className="row wrap">
            <button type="button" className="btn primary" onClick={saveSettings} disabled={saving}>
              {saving ? "Saving…" : "Save Level Settings"}
            </button>
          </div>
        </div>
      )}

      {tab === "rewards" && (
        <div className="stack">
          <div className="card">
            <div className="card-head">
              <div>
                <h3>Add Level Reward</h3>
                <p className="muted tiny">
                  Assign a role automatically when a member reaches a level. The bot must be above the role.
                </p>
              </div>
              <span className="card-icon">
                <Star size={18} />
              </span>
            </div>
            <div className="row wrap align-end">
              <div className="field compact">
                <label>Level</label>
                <input
                  type="number"
                  min={1}
                  max={500}
                  value={newRewardLevel}
                  onChange={(e) => setNewRewardLevel(e.target.value)}
                />
              </div>
              <div className="field compact grow">
                <label>Role</label>
                <RoleSelect
                  roles={roles}
                  value={newRewardRole}
                  onChange={setNewRewardRole}
                  onlyManageable
                  placeholder="Select a role"
                  allowNone={false}
                />
              </div>
              <button
                type="button"
                className="btn primary"
                onClick={addReward}
                disabled={busy === "add-reward"}
              >
                <Plus size={15} /> Add Reward
              </button>
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <h3>Configured Rewards</h3>
                <p className="muted tiny">Roles granted at each level milestone.</p>
              </div>
              <Pill tone={rewards.length ? "accent" : "muted"}>{rewards.length}</Pill>
            </div>
            {rewards.length === 0 ? (
              <Empty icon={Star} title="No level rewards configured">
                Add a reward above to grant a role when members reach a level.
              </Empty>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Level</th>
                      <th>Role</th>
                      <th>Role ID</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {rewards.map((reward) => (
                      <tr key={`${reward.level}:${reward.role_id}`}>
                        <td>
                          <Pill tone="accent">Level {reward.level}</Pill>
                        </td>
                        <td>
                          <span
                            className="role-dot"
                            style={{ background: roleColor(reward.role_id) }}
                          />
                          {roleLabel(reward.role_id)}
                        </td>
                        <td className="muted tiny mono">{reward.role_id}</td>
                        <td className="align-right">
                          <button
                            type="button"
                            className="btn ghost small danger-text"
                            onClick={() => removeReward(reward)}
                            disabled={busy === `reward:${reward.level}:${reward.role_id}`}
                          >
                            <X size={14} /> Remove
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {tab === "restrictions" && (
        <div className="grid two">
          <div className="card">
            <div className="card-head">
              <div>
                <h3>Disabled Channels</h3>
                <p className="muted tiny">Members do not earn XP in these channels.</p>
              </div>
              <span className="card-icon">
                <Hash size={18} />
              </span>
            </div>
            <div className="row wrap">
              <div style={{ flex: "1 1 200px" }}>
                <ChannelSelect
                  channels={channels}
                  types={[0, 2, 5, 13]}
                  value={newDisabledChannel}
                  onChange={(v) => setNewDisabledChannel(v || "")}
                  placeholder="Select a channel"
                  allowNone={false}
                />
              </div>
              <button
                type="button"
                className="btn primary"
                onClick={addDisabledChannel}
                disabled={busy === "add-channel"}
              >
                <Plus size={15} /> Disable XP
              </button>
            </div>
            {disabledChannels.length === 0 ? (
              <p className="muted empty-inline">No channels are disabled for XP.</p>
            ) : (
              <div className="chip-list">
                {disabledChannels.map((channelId) => (
                  <span className="chip" key={channelId}>
                    <span>{channelLabel(channelId)}</span>
                    <button
                      type="button"
                      className="chip-remove"
                      onClick={() => removeDisabledChannel(channelId)}
                      disabled={busy === `channel:${channelId}`}
                      aria-label={`Re-enable XP in ${channelLabel(channelId)}`}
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
                <h3>Disabled Roles</h3>
                <p className="muted tiny">Members with these roles do not earn XP.</p>
              </div>
              <span className="card-icon">
                <Shield size={18} />
              </span>
            </div>
            <div className="row wrap">
              <div style={{ flex: "1 1 200px" }}>
                <RoleSelect
                  roles={roles}
                  value={newDisabledRole}
                  onChange={setNewDisabledRole}
                  placeholder="Select a role"
                  allowNone={false}
                />
              </div>
              <button
                type="button"
                className="btn primary"
                onClick={addDisabledRole}
                disabled={busy === "add-role"}
              >
                <Plus size={15} /> Disable XP
              </button>
            </div>
            {disabledRoles.length === 0 ? (
              <p className="muted empty-inline">No roles are disabled for XP.</p>
            ) : (
              <div className="chip-list">
                {disabledRoles.map((roleId) => (
                  <span className="chip" key={roleId}>
                    <span>{roleLabel(roleId)}</span>
                    <button
                      type="button"
                      className="chip-remove"
                      onClick={() => removeDisabledRole(roleId)}
                      disabled={busy === `role:${roleId}`}
                      aria-label={`Re-enable XP for ${roleLabel(roleId)}`}
                    >
                      <X size={13} />
                    </button>
                  </span>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
