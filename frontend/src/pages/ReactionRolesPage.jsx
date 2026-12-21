import React, { useCallback, useEffect, useState } from "react";
import {
  ExternalLink,
  Plus,
  Save,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api/client";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import { useToast } from "../components/Toast.jsx";
import {
  Alert,
  ChannelSelect,
  Empty,
  Field,
  Modal,
  PageHead,
  Pill,
  RefreshButton,
  RoleSelect,
  discordMessageUrl,
} from "../components/UI";

const TEXT_TYPES = [0, 5, 10, 11, 12];
const STYLES = [
  ["primary", "Primary (blurple)"],
  ["secondary", "Secondary (grey)"],
  ["success", "Success (green)"],
  ["danger", "Danger (red)"],
];
const MAX_PANEL_ROLES = 25;

function emptyRow() {
  return { role_id: "", label: "", emoji: "", style: "secondary" };
}

export default function ReactionRolesPage({ guildId }) {
  const toast = useToast();
  const [panels, setPanels] = useState([]);
  const [channels, setChannels] = useState([]);
  const [roles, setRoles] = useState([]);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [posting, setPosting] = useState(false);
  const [builder, setBuilder] = useState({
    channel_id: "",
    title: "🎭 Role Panel",
    description: "Choose your roles below.",
    mode: "buttons",
    rows: [emptyRow()],
  });
  const [manage, setManage] = useState(null);

  const load = useCallback(async () => {
    try {
      const [p, c, r] = await Promise.all([
        api(`/reaction-roles/${guildId}`),
        api(`/meta/${guildId}/channels`),
        api(`/meta/${guildId}/roles`),
      ]);
      const nextPanels = p.panels || [];
      setPanels(nextPanels);
      setChannels(c.channels || []);
      setRoles(r.roles || []);
      setErr("");
      return nextPanels;
    } catch (e) {
      setErr(e.message);
      return null;
    } finally {
      setLoading(false);
    }
  }, [guildId]);

  useEffect(() => {
    setLoading(true);
    load();
  }, [load]);

  useLiveRefresh(guildId, load);

  function roleName(id) {
    const role = roles.find((r) => String(r.id) === String(id));
    return role?.name || `Role ${id}`;
  }

  function roleColor(id) {
    const role = roles.find((r) => String(r.id) === String(id));
    return role?.color || "#5b7cfa";
  }

  function channelLabel(id) {
    const channel = channels.find((c) => String(c.id) === String(id));
    return channel ? `#${channel.name}` : `Channel ${id}`;
  }

  function updateRow(index, key, value) {
    setBuilder((prev) => {
      const rows = prev.rows.map((row, i) => {
        if (i !== index) return row;
        const next = { ...row, [key]: value };
        if (key === "role_id" && value && !row.label?.trim()) {
          next.label = roleName(value);
        }
        return next;
      });
      return { ...prev, rows };
    });
    setErr("");
  }

  function addRow() {
    if (builder.rows.length >= MAX_PANEL_ROLES) {
      setErr(`A panel can hold at most ${MAX_PANEL_ROLES} roles.`);
      return;
    }
    setBuilder((prev) => ({ ...prev, rows: [...prev.rows, emptyRow()] }));
    setErr("");
  }

  function removeRow(index) {
    setBuilder((prev) => ({
      ...prev,
      rows: prev.rows.length > 1 ? prev.rows.filter((_, i) => i !== index) : [emptyRow()],
    }));
  }

  async function createPanel() {
    setErr("");
    if (!builder.channel_id) {
      setErr("Select a channel for the role panel.");
      return;
    }
    const rows = builder.rows.filter((row) => row.role_id);
    if (rows.length === 0) {
      setErr("Add at least one role to the panel.");
      return;
    }
    const seen = new Set();
    for (const row of rows) {
      if (seen.has(String(row.role_id))) {
        setErr("Each role can only appear once on a panel.");
        return;
      }
      seen.add(String(row.role_id));
    }
    if (!confirm(`Post a ${builder.mode === "select" ? "dropdown" : "button"} role panel in ${channelLabel(builder.channel_id)}?`)) {
      return;
    }
    setPosting(true);
    try {
      const res = await api(`/reaction-roles/${guildId}/panels`, {
        method: "POST",
        body: {
          channel_id: builder.channel_id,
          title: builder.title.trim() || "🎭 Role Panel",
          description: builder.description.trim() || "Choose your roles below.",
          mode: builder.mode,
          roles: rows.map((row) => ({
            role_id: row.role_id,
            label: row.label.trim() || roleName(row.role_id),
            emoji: row.emoji.trim(),
            style: builder.mode === "select" ? "secondary" : row.style || "secondary",
          })),
        },
      });
      toast.success(
        `Role panel posted in #${res.channel_name || res.channel_id} with ${res.role_count} role(s).`
      );
      setBuilder((prev) => ({
        ...prev,
        title: "🎭 Role Panel",
        description: "Choose your roles below.",
        rows: [emptyRow()],
      }));
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setPosting(false);
    }
  }

  function openManage(panel) {
    setManage({ panel, role_id: "", label: "", emoji: "", style: "secondary", busy: false });
  }

  async function addRoleToManagedPanel() {
    if (!manage) return;
    if (!manage.role_id) {
      setErr("Select a role to add to the panel.");
      return;
    }
    if (manage.panel.roles.some((r) => String(r.role_id) === String(manage.role_id))) {
      setErr("That role is already on this panel.");
      return;
    }
    const panelId = manage.panel.message_id;
    setManage((prev) => ({ ...prev, busy: true }));
    setErr("");
    try {
      const res = await api(`/reaction-roles/${guildId}/panels/${panelId}/roles`, {
        method: "POST",
        body: {
          role_id: manage.role_id,
          label: manage.label.trim() || roleName(manage.role_id),
          emoji: manage.emoji.trim(),
          style: manage.panel.mode === "select" ? "secondary" : manage.style,
        },
      });
      toast.success(
        res.message_updated
          ? "Role added and panel message updated."
          : "Role added, but the Discord message could not be updated."
      );
      const fresh = await load();
      if (fresh) {
        const updated = fresh.find((p) => String(p.message_id) === String(panelId));
        setManage((prev) =>
          prev
            ? {
                ...prev,
                panel: updated || prev.panel,
                role_id: "",
                label: "",
                emoji: "",
                style: "secondary",
                busy: false,
              }
            : null
        );
      } else {
        setManage((prev) => (prev ? { ...prev, busy: false } : null));
      }
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
      setManage((prev) => (prev ? { ...prev, busy: false } : null));
    }
  }

  async function removeRoleFromPanel(panel, roleId) {
    if (
      !confirm(
        `Remove @${roleName(roleId)} from this panel? Members who already have the role keep it.`
      )
    ) {
      return;
    }
    setBusy(`role:${panel.message_id}:${roleId}`);
    setErr("");
    try {
      const res = await api(
        `/reaction-roles/${guildId}/panels/${panel.message_id}/roles/${roleId}`,
        { method: "DELETE" }
      );
      toast.success(
        res.message_updated
          ? "Role removed and panel message updated."
          : "Role removed, but the Discord message could not be updated."
      );
      const fresh = await load();
      if (fresh && manage && String(manage.panel.message_id) === String(panel.message_id)) {
        const updated = fresh.find((p) => String(p.message_id) === String(panel.message_id));
        if (updated) setManage((prev) => (prev ? { ...prev, panel: updated } : null));
      }
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function deletePanel(panel) {
    if (
      !confirm(
        `Delete this role panel (message ${panel.message_id})? Its components will be removed from Discord.`
      )
    ) {
      return;
    }
    setBusy(`panel:${panel.message_id}`);
    setErr("");
    try {
      const res = await api(`/reaction-roles/${guildId}/panels/${panel.message_id}`, {
        method: "DELETE",
      });
      toast.success(
        res.message_updated
          ? "Role panel deleted and Discord message disabled."
          : "Role panel deleted from the database."
      );
      if (manage && String(manage.panel.message_id) === String(panel.message_id)) setManage(null);
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="stack">
      <PageHead
        kicker="REACTION ROLES"
        title="Reaction Roles"
        subtitle="Create button or dropdown role panels and keep their Discord messages synchronized."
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
            <h3>Create Role Panel</h3>
            <p className="muted tiny">
              Posts a new message with buttons or a dropdown menu that toggles roles for members.
            </p>
          </div>
          <span className="card-icon">
            <Sparkles size={18} />
          </span>
        </div>

        <div className="grid three">
          <Field label="Panel channel">
            <ChannelSelect
              channels={channels}
              types={TEXT_TYPES}
              value={builder.channel_id}
              onChange={(v) => setBuilder((prev) => ({ ...prev, channel_id: v || "" }))}
              placeholder="Select a channel"
              allowNone={false}
            />
          </Field>
          <Field label="Panel type" hint="Dropdowns are compact; buttons are more visual.">
            <select
              value={builder.mode}
              onChange={(e) => setBuilder((prev) => ({ ...prev, mode: e.target.value }))}
            >
              <option value="buttons">Buttons</option>
              <option value="select">Dropdown select menu</option>
            </select>
          </Field>
          <Field label="Embed title">
            <input
              maxLength={256}
              value={builder.title}
              onChange={(e) => setBuilder((prev) => ({ ...prev, title: e.target.value }))}
              placeholder="🎭 Role Panel"
            />
          </Field>
        </div>
        <Field label="Embed description">
          <textarea
            rows={2}
            maxLength={4000}
            value={builder.description}
            onChange={(e) => setBuilder((prev) => ({ ...prev, description: e.target.value }))}
            placeholder="Choose your roles below."
          />
        </Field>

        <div className="builder-head">
          <div>
            <h4>Panel Roles</h4>
            <p className="muted tiny">
              {builder.rows.filter((r) => r.role_id).length} role(s) selected · max {MAX_PANEL_ROLES}
            </p>
          </div>
          <button
            type="button"
            className="btn ghost small"
            onClick={addRow}
            disabled={builder.rows.length >= MAX_PANEL_ROLES}
          >
            <Plus size={14} /> Add Role Row
          </button>
        </div>

        <div className="role-builder">
          {builder.rows.map((row, index) => (
            <div
              className={`role-builder-row${builder.mode === "select" ? " select-mode" : ""}`}
              key={index}
            >
              <div className="field compact">
                <label>Role</label>
                <RoleSelect
                  roles={roles}
                  value={row.role_id}
                  onChange={(v) => updateRow(index, "role_id", v || "")}
                  onlyManageable
                  placeholder="Select a role"
                />
              </div>
              <div className="field compact">
                <label>Label</label>
                <input
                  maxLength={80}
                  value={row.label}
                  onChange={(e) => updateRow(index, "label", e.target.value)}
                  placeholder="Button / option label"
                />
              </div>
              <div className="field compact">
                <label>Emoji</label>
                <input
                  maxLength={64}
                  value={row.emoji}
                  onChange={(e) => updateRow(index, "emoji", e.target.value)}
                  placeholder="✅ or <:name:id>"
                />
              </div>
              {builder.mode === "buttons" && (
                <div className="field compact">
                  <label>Style</label>
                  <select
                    value={row.style}
                    onChange={(e) => updateRow(index, "style", e.target.value)}
                  >
                    {STYLES.map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </select>
                </div>
              )}
              <button
                type="button"
                className="icon-btn danger"
                onClick={() => removeRow(index)}
                aria-label="Remove role row"
                title="Remove row"
              >
                <X size={16} />
              </button>
            </div>
          ))}
        </div>

        <div className="row wrap" style={{ marginTop: 14 }}>
          <button type="button" className="btn primary" onClick={createPanel} disabled={posting}>
            <Save size={15} /> {posting ? "Posting panel…" : "Post Role Panel"}
          </button>
        </div>
      </div>

      <div className="stack">
        <div className="section-title-row">
          <h3>Active Panels</h3>
          <Pill tone={panels.length ? "accent" : "muted"}>{panels.length}</Pill>
        </div>

        {panels.length === 0 ? (
          <div className="card">
            <Empty icon={Sparkles} title="No role panels yet">
              Create a panel above to let members pick roles with buttons or a dropdown.
            </Empty>
          </div>
        ) : (
          panels.map((panel) => {
            const url = discordMessageUrl(guildId, panel.channel_id, panel.message_id);
            return (
              <div className="card" key={panel.message_id}>
                <div className="card-head">
                  <div>
                    <h3>
                      {channelLabel(panel.channel_id)}{" "}
                      <span className="muted tiny mono">· message {panel.message_id}</span>
                    </h3>
                    <p className="muted tiny">
                      {panel.role_count} role(s) · mode: {panel.mode}
                    </p>
                  </div>
                  <div className="row wrap">
                    <Pill tone={panel.valid ? "ok" : "danger"}>
                      {panel.valid ? "Active" : "No valid roles"}
                    </Pill>
                    <a className="btn ghost small" href={url} target="_blank" rel="noreferrer">
                      <ExternalLink size={13} /> Open
                    </a>
                    <button
                      type="button"
                      className="btn ghost small"
                      onClick={() => openManage(panel)}
                      disabled={!!busy}
                    >
                      <Plus size={13} /> Add Role
                    </button>
                    <button
                      type="button"
                      className="btn ghost small danger-text"
                      onClick={() => deletePanel(panel)}
                      disabled={busy === `panel:${panel.message_id}`}
                    >
                      <Trash2 size={13} /> Delete Panel
                    </button>
                  </div>
                </div>

                {panel.roles.length === 0 ? (
                  <p className="muted">This panel has no roles. Add a role to make it usable.</p>
                ) : (
                  <div className="panel-role-list">
                    {panel.roles.map((role) => (
                      <div className="panel-role" key={`${role.id}:${role.role_id}`}>
                        <span
                          className="role-dot"
                          style={{ background: role.role_color || roleColor(role.role_id) }}
                        />
                        <span className="panel-role-emoji">{role.emoji || ""}</span>
                        <span className="panel-role-label">
                          <b>{role.label || roleName(role.role_id)}</b>
                          <span className="muted tiny">
                            {role.role_name ? `@${role.role_name}` : `Role ${role.role_id}`}
                            {!role.exists ? " · missing role" : ""}
                            {role.managed ? " · managed" : ""}
                          </span>
                        </span>
                        {panel.mode === "buttons" && (
                          <Pill tone="muted">{role.style}</Pill>
                        )}
                        <button
                          type="button"
                          className="icon-btn danger small"
                          onClick={() => removeRoleFromPanel(panel, role.role_id)}
                          disabled={busy === `role:${panel.message_id}:${role.role_id}`}
                          aria-label={`Remove ${role.label || role.role_id} from panel`}
                          title="Remove role from panel"
                        >
                          <X size={14} />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>

      <Modal
        open={!!manage}
        title={
          manage
            ? `Add Role · ${channelLabel(manage.panel.channel_id)} (message ${manage.panel.message_id})`
            : "Add Role"
        }
        onClose={() => setManage(null)}
        footer={
          <div className="row wrap">
            <button
              type="button"
              className="btn primary"
              onClick={addRoleToManagedPanel}
              disabled={!!manage?.busy}
            >
              <Plus size={15} /> {manage?.busy ? "Adding…" : "Add Role to Panel"}
            </button>
            <button type="button" className="btn ghost" onClick={() => setManage(null)}>
              Close
            </button>
          </div>
        }
      >
        {manage && (
          <>
            <div className="grid two">
              <Field label="Role" hint="Only roles below the bot's top role can be added.">
                <RoleSelect
                  roles={roles}
                  value={manage.role_id}
                  onChange={(v) =>
                    setManage((prev) => ({
                      ...prev,
                      role_id: v || "",
                      label: prev.label?.trim() ? prev.label : v ? roleName(v) : "",
                    }))
                  }
                  onlyManageable
                  excludeIds={manage.panel.roles.map((r) => r.role_id)}
                  placeholder="Select a role"
                />
              </Field>
              <Field label="Label" hint="Shown on the button or dropdown option.">
                <input
                  maxLength={80}
                  value={manage.label}
                  onChange={(e) => setManage((prev) => ({ ...prev, label: e.target.value }))}
                  placeholder="Button label"
                />
              </Field>
              <Field label="Emoji" hint="Unicode emoji or custom format <:name:id>.">
                <input
                  maxLength={64}
                  value={manage.emoji}
                  onChange={(e) => setManage((prev) => ({ ...prev, emoji: e.target.value }))}
                  placeholder="✅"
                />
              </Field>
              {manage.panel.mode === "buttons" && (
                <Field label="Style">
                  <select
                    value={manage.style}
                    onChange={(e) => setManage((prev) => ({ ...prev, style: e.target.value }))}
                  >
                    {STYLES.map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </select>
                </Field>
              )}
            </div>
            <p className="muted tiny">
              Existing roles on this panel: {manage.panel.roles.length}. The panel message components
              are updated automatically after adding a role.
            </p>
          </>
        )}
      </Modal>
    </div>
  );
}
