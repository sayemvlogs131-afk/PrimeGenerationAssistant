import React, { useCallback, useEffect, useState } from "react";
import { Pencil, Plus, RefreshCw, Save, Shield, Star, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import { useToast } from "../components/Toast.jsx";
import {
  Alert,
  Empty,
  Field,
  Modal,
  PageHead,
  Pill,
  RefreshButton,
  Toggle,
} from "../components/UI";

const HEX_RE = /^#[0-9a-fA-F]{6}$/;

function normalizeHex(value) {
  const raw = String(value || "").trim();
  if (HEX_RE.test(raw)) return raw.toLowerCase();
  if (/^[0-9a-fA-F]{6}$/.test(raw)) return `#${raw.toLowerCase()}`;
  return null;
}

export default function RolesPage({ guildId }) {
  const toast = useToast();
  const [roles, setRoles] = useState([]);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");

  const [createForm, setCreateForm] = useState({
    name: "",
    color: "#5865f2",
    hoist: false,
    mentionable: false,
  });
  const [creating, setCreating] = useState(false);

  const [edit, setEdit] = useState(null);

  const load = useCallback(async () => {
    try {
      const d = await api(`/roles/${guildId}`);
      setRoles(d.roles || []);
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

  function isEveryone(role) {
    return String(role.id) === String(guildId) || role.name === "@everyone";
  }

  function canModify(role) {
    return !role.managed && !isEveryone(role);
  }

  async function createRole() {
    setErr("");
    const name = createForm.name.trim();
    if (!name) {
      setErr("Role name is required.");
      return;
    }
    if (name.length > 100) {
      setErr("Role name must be 100 characters or fewer.");
      return;
    }
    const color = normalizeHex(createForm.color);
    if (!color) {
      setErr("Role color must be a hex color like #5865f2.");
      return;
    }
    if (!confirm(`Create role “${name}” with color ${color}?`)) return;
    setCreating(true);
    try {
      await api(`/roles/${guildId}`, {
        method: "POST",
        body: {
          name,
          color,
          hoist: !!createForm.hoist,
          mentionable: !!createForm.mentionable,
        },
      });
      toast.success(`Role “${name}” created.`);
      setCreateForm({ name: "", color: "#5865f2", hoist: false, mentionable: false });
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setCreating(false);
    }
  }

  async function deleteRole(role) {
    if (!canModify(role)) return;
    if (
      !confirm(
        `Delete role “${role.name}” (${role.id})? Members who have this role will lose it. This cannot be undone.`
      )
    ) {
      return;
    }
    setBusy(`delete:${role.id}`);
    setErr("");
    try {
      await api(`/roles/${guildId}/${role.id}`, { method: "DELETE" });
      toast.success(`Role “${role.name}” deleted.`);
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  function openEdit(role) {
    setEdit({
      role,
      name: role.name || "",
      color: normalizeHex(role.color) || "#000000",
      hoist: !!role.hoist,
      mentionable: !!role.mentionable,
      error: "",
      busy: false,
    });
  }

  async function saveEdit() {
    if (!edit) return;
    const name = edit.name.trim();
    const color = normalizeHex(edit.color);
    let error = "";
    if (!name) error = "Role name cannot be empty.";
    else if (name.length > 100) error = "Role name must be 100 characters or fewer.";
    else if (!color) error = "Role color must be a hex color like #5865f2.";
    if (error) {
      setEdit((prev) => (prev ? { ...prev, error } : prev));
      return;
    }
    if (!confirm(`Save changes to role “${edit.role.name}”?`)) return;
    setEdit((prev) => (prev ? { ...prev, busy: true, error: "" } : prev));
    try {
      await api(`/roles/${guildId}/${edit.role.id}`, {
        method: "PATCH",
        body: {
          name,
          color,
          hoist: !!edit.hoist,
          mentionable: !!edit.mentionable,
        },
      });
      toast.success(`Role “${name}” updated.`);
      setEdit(null);
      await load();
    } catch (e) {
      setEdit((prev) => (prev ? { ...prev, busy: false, error: e.message } : prev));
      toast.error(e.message);
    }
  }

  return (
    <div className="stack">
      <PageHead
        kicker="ROLES"
        title="Role Management"
        subtitle="Create, edit, and delete server roles through the bot with Discord hierarchy checks applied."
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
            <h3>Create Role</h3>
            <p className="muted tiny">
              The new role is created below the bot's highest role. Assign colors, hoisting, and
              mentionability.
            </p>
          </div>
          <span className="card-icon">
            <Plus size={18} />
          </span>
        </div>

        <div className="grid four">
          <Field label="Role name">
            <input
              value={createForm.name}
              maxLength={100}
              onChange={(e) => setCreateForm((p) => ({ ...p, name: e.target.value }))}
              placeholder="e.g. Event Ping"
            />
          </Field>
          <Field label="Color" hint="Hex color used for the role in Discord.">
            <div className="color-field">
              <input
                type="color"
                value={normalizeHex(createForm.color) || "#5865f2"}
                onChange={(e) => setCreateForm((p) => ({ ...p, color: e.target.value }))}
                aria-label="Role color picker"
              />
              <input
                value={createForm.color}
                maxLength={7}
                onChange={(e) => setCreateForm((p) => ({ ...p, color: e.target.value }))}
                placeholder="#5865f2"
                className="mono"
                aria-label="Role hex color"
              />
            </div>
          </Field>
          <Toggle
            checked={!!createForm.hoist}
            onChange={(v) => setCreateForm((p) => ({ ...p, hoist: v }))}
            label="Display separately"
            hint="Show members with this role in their own group."
          />
          <Toggle
            checked={!!createForm.mentionable}
            onChange={(v) => setCreateForm((p) => ({ ...p, mentionable: v }))}
            label="Allow anyone to @mention"
            hint="Members can mention this role."
          />
        </div>

        <div className="row wrap">
          <button
            type="button"
            className="btn primary"
            onClick={createRole}
            disabled={creating || !createForm.name.trim()}
          >
            {creating ? <RefreshCw size={15} className="spin" /> : <Plus size={15} />}{" "}
            {creating ? "Creating…" : "Create Role"}
          </button>
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h3>Server Roles</h3>
            <p className="muted tiny">
              {roles.length} role{roles.length === 1 ? "" : "s"} ordered by Discord hierarchy.
              Managed roles and @everyone cannot be edited or deleted.
            </p>
          </div>
          <span className="card-icon">
            <Star size={18} />
          </span>
        </div>

        {roles.length === 0 ? (
          <Empty icon={Shield} title={loading ? "Loading roles…" : "No roles found"}>
            Roles fetched from Discord through the bot will appear here.
          </Empty>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Role</th>
                  <th>Role ID</th>
                  <th>Position</th>
                  <th>Flags</th>
                  <th className="align-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {roles.map((role) => {
                  const everyone = isEveryone(role);
                  const modifiable = canModify(role);
                  return (
                    <tr key={role.id}>
                      <td>
                        <div className="member-cell">
                          <span
                            className="role-swatch"
                            style={{ background: role.color || "#000000" }}
                          />
                          <div>
                            <div className="member-name">
                              {role.name}
                              {everyone && <Pill tone="muted">default</Pill>}
                              {role.managed && <Pill tone="accent">managed</Pill>}
                            </div>
                            <div className="muted tiny mono">{role.color}</div>
                          </div>
                        </div>
                      </td>
                      <td className="mono tiny">{role.id}</td>
                      <td>{role.position}</td>
                      <td>
                        <div className="pill-row">
                          {role.hoist && <Pill tone="accent">hoisted</Pill>}
                          {role.mentionable && <Pill tone="ok">mentionable</Pill>}
                          {!role.hoist && !role.mentionable && (
                            <span className="muted tiny">—</span>
                          )}
                        </div>
                      </td>
                      <td className="align-right">
                        <div className="row-actions end">
                          <button
                            type="button"
                            className="btn ghost small"
                            onClick={() => openEdit(role)}
                            disabled={!modifiable || !!busy}
                            title={
                              !modifiable
                                ? everyone
                                  ? "@everyone cannot be edited"
                                  : "Managed roles cannot be edited"
                                : "Edit role"
                            }
                          >
                            <Pencil size={13} /> Edit
                          </button>
                          <button
                            type="button"
                            className="btn ghost small danger-text"
                            onClick={() => deleteRole(role)}
                            disabled={!modifiable || !!busy}
                            title={
                              !modifiable
                                ? everyone
                                  ? "@everyone cannot be deleted"
                                  : "Managed roles cannot be deleted"
                                : "Delete role"
                            }
                          >
                            {busy === `delete:${role.id}` ? (
                              <RefreshCw size={13} className="spin" />
                            ) : (
                              <Trash2 size={13} />
                            )}{" "}
                            Delete
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <Modal
        open={!!edit}
        title={edit ? `Edit Role · ${edit.role.name}` : "Edit Role"}
        onClose={() => setEdit(null)}
        footer={
          <div className="row wrap">
            <button
              type="button"
              className="btn primary"
              onClick={saveEdit}
              disabled={!!edit?.busy}
            >
              {edit?.busy ? (
                <RefreshCw size={15} className="spin" />
              ) : (
                <Save size={15} />
              )}{" "}
              {edit?.busy ? "Saving…" : "Save Changes"}
            </button>
            <button type="button" className="btn ghost" onClick={() => setEdit(null)}>
              Cancel
            </button>
          </div>
        }
      >
        {edit && (
          <div className="stack">
            {edit.error && (
              <Alert type="error" onClose={() => setEdit((p) => ({ ...p, error: "" }))}>
                {edit.error}
              </Alert>
            )}
            <Field label="Role name">
              <input
                value={edit.name}
                maxLength={100}
                onChange={(e) => setEdit((p) => ({ ...p, name: e.target.value }))}
                placeholder="Role name"
              />
            </Field>
            <Field label="Color" hint="Hex color, for example #5865f2.">
              <div className="color-field">
                <input
                  type="color"
                  value={normalizeHex(edit.color) || "#000000"}
                  onChange={(e) => setEdit((p) => ({ ...p, color: e.target.value }))}
                  aria-label="Role color picker"
                />
                <input
                  value={edit.color}
                  maxLength={7}
                  onChange={(e) => setEdit((p) => ({ ...p, color: e.target.value }))}
                  className="mono"
                  aria-label="Role hex color"
                />
              </div>
            </Field>
            <div className="grid two">
              <Toggle
                checked={!!edit.hoist}
                onChange={(v) => setEdit((p) => ({ ...p, hoist: v }))}
                label="Display separately"
                hint="Show this role as its own group in the member list."
              />
              <Toggle
                checked={!!edit.mentionable}
                onChange={(v) => setEdit((p) => ({ ...p, mentionable: v }))}
                label="Allow anyone to @mention"
                hint="Members can mention this role in messages."
              />
            </div>
            <div className="kv">
              <span>Role ID</span>
              <b className="mono tiny">{edit.role.id}</b>
            </div>
            <div className="kv">
              <span>Position</span>
              <b>{edit.role.position}</b>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
