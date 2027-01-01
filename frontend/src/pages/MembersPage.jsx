import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Clock,
  ExternalLink,
  RefreshCw,
  Search,
  Shield,
  UserMinus,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import { api } from "../api/client";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import { useToast } from "../components/Toast.jsx";
import {
  Alert,
  Empty,
  Modal,
  PageHead,
  Pill,
  RefreshButton,
  RoleSelect,
  formatDate,
} from "../components/UI";

const ACTION_TONE = {
  ban: "danger",
  kick: "warn",
  warn: "warn",
  timeout: "warn",
  unban: "ok",
  untimeout: "ok",
  clear: "ok",
  "clear-warning": "ok",
};

function MemberAvatar({ member, size = 34 }) {
  const initial = (member?.display_name || member?.username || "?").slice(0, 1).toUpperCase();
  if (member?.avatar) {
    return (
      <img
        className="avatar"
        style={{ width: size, height: size }}
        src={member.avatar}
        alt=""
        loading="lazy"
      />
    );
  }
  return (
    <div className="avatar fallback" style={{ width: size, height: size }}>
      {initial}
    </div>
  );
}

export default function MembersPage({ guildId }) {
  const toast = useToast();
  const [searchInput, setSearchInput] = useState("");
  const [query, setQuery] = useState("");
  const [members, setMembers] = useState([]);
  const [total, setTotal] = useState(0);
  const [roles, setRoles] = useState([]);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);

  const [selected, setSelected] = useState(null);
  const [modalErr, setModalErr] = useState("");
  const memberReq = useRef(0);
  const [roleToAdd, setRoleToAdd] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    try {
      const [d, r] = await Promise.all([
        api(`/members/${guildId}?q=${encodeURIComponent(query)}&limit=50`),
        api(`/meta/${guildId}/roles`),
      ]);
      setMembers(d.members || []);
      setTotal(d.total || 0);
      setRoles(r.roles || []);
      setErr("");
    } catch (e) {
      setErr(e.message);
    } finally {
      setLoading(false);
    }
  }, [guildId, query]);

  useEffect(() => {
    setLoading(true);
    load();
  }, [load]);

  useLiveRefresh(guildId, load);

  function submitSearch(e) {
    e.preventDefault();
    const next = searchInput.trim();
    if (next === query) load();
    else setQuery(next);
  }

  function roleName(id) {
    if (String(id) === String(guildId)) return "@everyone";
    const role = roles.find((r) => String(r.id) === String(id));
    return role?.name || `Role ${id}`;
  }

  function roleColor(id) {
    if (String(id) === String(guildId)) return "#99aab5";
    const role = roles.find((r) => String(r.id) === String(id));
    return role?.color || "#5b7cfa";
  }

  const fetchMember = useCallback(
    async (userId) => {
      const d = await api(`/members/${guildId}/${userId}`);
      return d;
    },
    [guildId]
  );

  function closeMember() {
    memberReq.current += 1;
    setSelected(null);
    setModalErr("");
  }

  async function openMember(userId) {
    const id = String(userId);
    const reqId = ++memberReq.current;
    setSelected({ id, loading: true, data: null });
    setModalErr("");
    setRoleToAdd("");
    try {
      const data = await fetchMember(id);
      if (memberReq.current !== reqId) return;
      setSelected((prev) => (prev && prev.id === id ? { id, loading: false, data } : prev));
    } catch (e) {
      if (memberReq.current !== reqId) return;
      setSelected((prev) =>
        prev && prev.id === id ? { ...prev, loading: false, data: null } : prev
      );
      setModalErr(e.message);
      toast.error(e.message);
    }
  }

  async function refreshSelected() {
    const id = selected?.id;
    if (!id) return;
    const reqId = ++memberReq.current;
    try {
      const data = await fetchMember(id);
      if (memberReq.current !== reqId) return;
      setSelected((prev) => (prev && prev.id === id ? { ...prev, data, loading: false } : prev));
      setModalErr("");
    } catch (e) {
      if (memberReq.current !== reqId) return;
      setModalErr(e.message);
    }
  }

  async function changeRole(roleId, action) {
    if (!selected?.id || !roleId) return;
    const label = roleName(roleId);
    if (
      action === "remove" &&
      !confirm(`Remove @${label} from ${selected.data?.member?.display_name || selected.id}?`)
    ) {
      return;
    }
    setBusy(`role:${action}:${roleId}`);
    setModalErr("");
    try {
      await api(`/members/${guildId}/${selected.id}/role`, {
        method: "POST",
        body: { role_id: String(roleId), action },
      });
      toast.success(
        action === "add" ? `Added @${label} to the member.` : `Removed @${label} from the member.`
      );
      if (action === "add") setRoleToAdd("");
      await Promise.all([refreshSelected(), load()]);
    } catch (e) {
      setModalErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function clearWarning(warningId) {
    if (!selected?.id) return;
    if (!confirm(`Clear warning #${warningId}? This marks it inactive and records a case.`)) return;
    setBusy(`warning:${warningId}`);
    setModalErr("");
    try {
      await api(`/moderation/${guildId}/warnings/${warningId}`, { method: "DELETE" });
      toast.success(`Warning #${warningId} cleared.`);
      await Promise.all([refreshSelected(), load()]);
    } catch (e) {
      setModalErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  const detail = selected?.data;
  const member = detail?.member;
  const warnings = detail?.warnings || [];
  const cases = detail?.cases || [];
  const memberRoles = member?.roles || [];
  const timeoutActive =
    member?.communication_disabled_until &&
    new Date(member.communication_disabled_until).getTime() > Date.now();

  return (
    <div className="stack">
      <PageHead
        kicker="MEMBERS"
        title="Member Management"
        subtitle="Search server members, inspect moderation history, manage roles, and clear active warnings."
        actions={<RefreshButton onClick={load} loading={loading} />}
      />

      {err && (
        <Alert type="error" onClose={() => setErr("")}>
          {err}
        </Alert>
      )}

      <div className="card">
        <form className="toolbar-row" onSubmit={submitSearch}>
          <div className="search grow">
            <Search size={16} />
            <input
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search by username, display name, or exact user ID…"
              aria-label="Search members"
            />
          </div>
          <button type="submit" className="btn primary" disabled={loading}>
            {loading ? "Searching…" : "Search"}
          </button>
          {query && (
            <button
              type="button"
              className="btn ghost"
              onClick={() => {
                setSearchInput("");
                setQuery("");
              }}
            >
              <X size={14} /> Clear
            </button>
          )}
          <span className="muted tiny nowrap">
            {total} member{total === 1 ? "" : "s"}
            {query ? ` matching “${query}”` : ""}
          </span>
        </form>

        {members.length === 0 ? (
          <Empty icon={Users} title={loading ? "Loading members…" : "No members found"}>
            {query
              ? "No member matched that search. Try a different name or paste the full user ID."
              : "Members from this server fetched through Discord will appear here."}
          </Empty>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Member</th>
                  <th>User ID</th>
                  <th>Joined</th>
                  <th>Roles</th>
                  <th>Status</th>
                  <th className="align-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {members.map((m) => {
                  const timedOut =
                    m.communication_disabled_until &&
                    new Date(m.communication_disabled_until).getTime() > Date.now();
                  return (
                    <tr key={m.id}>
                      <td>
                        <div className="member-cell">
                          <MemberAvatar member={m} />
                          <div>
                            <div className="member-name">
                              {m.display_name || m.username}
                              {m.bot && <Pill tone="accent">BOT</Pill>}
                            </div>
                            <div className="muted tiny">
                              @{m.username}
                              {m.global_name && m.global_name !== m.display_name
                                ? ` · ${m.global_name}`
                                : ""}
                            </div>
                          </div>
                        </div>
                      </td>
                      <td className="mono tiny">{m.id}</td>
                      <td className="muted tiny nowrap">{formatDate(m.joined_at)}</td>
                      <td>
                        <Pill tone={(m.roles || []).length ? "accent" : "muted"}>
                          {(m.roles || []).length}
                        </Pill>
                      </td>
                      <td>
                        {timedOut ? (
                          <Pill tone="warn">
                            <Clock size={12} /> Timed out
                          </Pill>
                        ) : (
                          <Pill tone="ok">Active</Pill>
                        )}
                      </td>
                      <td className="align-right">
                        <button
                          type="button"
                          className="btn ghost small"
                          onClick={() => openMember(m.id)}
                        >
                          Manage
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {total > members.length && (
          <p className="muted tiny" style={{ marginTop: 12 }}>
            Showing the first {members.length} of {total} matching members. Refine your search to
            narrow the list.
          </p>
        )}
      </div>

      <Modal
        open={!!selected}
        wide
        title={
          member
            ? `${member.display_name || member.username} · ${member.id}`
            : `Member ${selected?.id || ""}`
        }
        onClose={closeMember}
        footer={
          <div className="row wrap">
            <button
              type="button"
              className="btn ghost"
              onClick={closeMember}
            >
              Close
            </button>
          </div>
        }
      >
        {selected?.loading && !detail ? (
          <div className="loading-row">
            <div className="loader" />
            <span className="muted">Loading member details…</span>
          </div>
        ) : !detail ? (
          <Alert type="error">{modalErr || "Could not load this member."}</Alert>
        ) : (
          <div className="stack">
            {modalErr && (
              <Alert type="error" onClose={() => setModalErr("")}>
                {modalErr}
              </Alert>
            )}

            <div className="member-hero">
              <MemberAvatar member={member} size={56} />
              <div className="grow">
                <div className="member-hero-name">
                  {member.display_name || member.username}
                  {member.bot && <Pill tone="accent">BOT</Pill>}
                  {timeoutActive && (
                    <Pill tone="warn">
                      <Clock size={12} /> Timed out until {formatDate(member.communication_disabled_until)}
                    </Pill>
                  )}
                </div>
                <div className="muted tiny">
                  @{member.username}
                  {member.nick ? ` · Nickname: ${member.nick}` : ""}
                </div>
                <div className="member-hero-meta muted tiny">
                  <span>
                    ID: <span className="mono">{member.id}</span>
                  </span>
                  <span>Joined: {formatDate(member.joined_at)}</span>
                  <a
                    className="inline-link"
                    href={`https://discord.com/users/${member.id}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Open profile <ExternalLink size={12} />
                  </a>
                </div>
              </div>
            </div>

            <div className="card inner-card">
              <div className="section-title-row">
                <h3>
                  <Shield size={16} /> Roles
                </h3>
                <Pill tone={memberRoles.length ? "accent" : "muted"}>
                  {memberRoles.length}
                </Pill>
              </div>

              {memberRoles.length === 0 ? (
                <p className="muted empty-inline">This member has no roles assigned.</p>
              ) : (
                <div className="chip-list">
                  {memberRoles.map((roleId) => {
                    const isEveryone = String(roleId) === String(guildId);
                    const label = roleName(roleId);
                    const role = roles.find((r) => String(r.id) === String(roleId));
                    return (
                      <span className="chip" key={roleId}>
                        <span
                          className="role-dot"
                          style={{ background: roleColor(roleId), marginRight: 0 }}
                        />
                        <span>
                          {label}
                          {role?.managed ? <span className="muted tiny"> · managed</span> : null}
                        </span>
                        {!isEveryone && (
                          <button
                            type="button"
                            className="chip-remove"
                            onClick={() => changeRole(roleId, "remove")}
                            disabled={!!busy}
                            aria-label={`Remove ${label} role`}
                            title={`Remove @${label}`}
                          >
                            {busy === `role:remove:${roleId}` ? (
                              <RefreshCw size={12} className="spin" />
                            ) : (
                              <UserMinus size={13} />
                            )}
                          </button>
                        )}
                      </span>
                    );
                  })}
                </div>
              )}

              <div className="row wrap align-end" style={{ marginTop: 14 }}>
                <div className="field compact grow" style={{ margin: 0 }}>
                  <label>Add a role</label>
                  <RoleSelect
                    roles={roles}
                    value={roleToAdd}
                    onChange={(v) => setRoleToAdd(v || "")}
                    excludeIds={memberRoles}
                    placeholder="Select a role to add"
                    allowNone={false}
                  />
                </div>
                <button
                  type="button"
                  className="btn primary"
                  disabled={!roleToAdd || !!busy}
                  onClick={() => changeRole(roleToAdd, "add")}
                >
                  {busy === `role:add:${roleToAdd}` ? (
                    <RefreshCw size={15} className="spin" />
                  ) : (
                    <UserPlus size={15} />
                  )}{" "}
                  {busy === `role:add:${roleToAdd}` ? "Adding…" : "Add Role"}
                </button>
              </div>
              <p className="muted tiny" style={{ marginBottom: 0 }}>
                Discord role hierarchy is enforced by the bot. Managed roles and roles above the
                bot cannot be assigned.
              </p>
            </div>

            <div className="card inner-card">
              <div className="section-title-row">
                <h3>
                  <AlertTriangle size={16} /> Warnings
                </h3>
                <Pill tone={warnings.some((w) => w.active) ? "warn" : "muted"}>
                  {warnings.length} total
                </Pill>
              </div>
              {warnings.length === 0 ? (
                <p className="muted empty-inline">No warnings recorded for this member.</p>
              ) : (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>#</th>
                        <th>Status</th>
                        <th>Reason</th>
                        <th>Moderator</th>
                        <th>Created</th>
                        <th className="align-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {warnings.map((w) => (
                        <tr key={w.id}>
                          <td className="mono">#{w.id}</td>
                          <td>
                            <Pill tone={w.active ? "warn" : "muted"}>
                              {w.active ? "Active" : "Cleared"}
                            </Pill>
                          </td>
                          <td className="muted reason-cell">{w.reason || "—"}</td>
                          <td className="mono tiny">{w.moderator_id || "—"}</td>
                          <td className="muted tiny nowrap">{formatDate(w.created_at)}</td>
                          <td className="align-right">
                            {w.active ? (
                              <button
                                type="button"
                                className="btn ghost small danger-text"
                                onClick={() => clearWarning(w.id)}
                                disabled={!!busy}
                              >
                                {busy === `warning:${w.id}` ? "Clearing…" : "Clear Warning"}
                              </button>
                            ) : (
                              <span className="muted tiny">—</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="card inner-card">
              <div className="section-title-row">
                <h3>Moderation History</h3>
                <Pill tone={cases.length ? "accent" : "muted"}>{cases.length}</Pill>
              </div>
              {cases.length === 0 ? (
                <p className="muted empty-inline">No moderation cases recorded for this member.</p>
              ) : (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Case</th>
                        <th>Action</th>
                        <th>Reason</th>
                        <th>Moderator</th>
                        <th>When</th>
                      </tr>
                    </thead>
                    <tbody>
                      {cases.map((c) => (
                        <tr key={c.id ?? c.case_id}>
                          <td className="mono">#{c.id ?? c.case_id}</td>
                          <td>
                            <Pill tone={ACTION_TONE[c.action] || "accent"}>{c.action}</Pill>
                          </td>
                          <td className="muted reason-cell">{c.reason || "—"}</td>
                          <td className="mono tiny">{c.moderator_id || "—"}</td>
                          <td className="muted tiny nowrap">{formatDate(c.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
