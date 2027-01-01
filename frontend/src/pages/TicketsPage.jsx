import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Check,
  Download,
  ExternalLink,
  FileText,
  Plus,
  RotateCcw,
  Send,
  Ticket,
  X,
} from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../hooks/useAuth.jsx";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import { useToast } from "../components/Toast.jsx";
import {
  Alert,
  ChannelSelect,
  CopyButton,
  Empty,
  Field,
  Modal,
  PageHead,
  Pill,
  RefreshButton,
  RoleSelect,
  downloadBlob,
  formatDate,
  discordMessageUrl,
} from "../components/UI";

const TEXT_TYPES = [0, 5, 10, 11, 12];

export default function TicketsPage({ guildId }) {
  const toast = useToast();
  const auth = useAuth();
  const [tab, setTab] = useState("tickets");
  const [filter, setFilter] = useState("");
  const [tickets, setTickets] = useState([]);
  const [counts, setCounts] = useState({ open: 0, total: 0 });
  const [settings, setSettings] = useState(null);
  const [channels, setChannels] = useState([]);
  const [roles, setRoles] = useState([]);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [transcript, setTranscript] = useState(null);
  const transcriptReq = useRef(0);
  const [panel, setPanel] = useState({
    channel_id: "",
    title: "Support Tickets",
    description: "Need help? Click the button below to open a support ticket.",
  });
  const [panelBusy, setPanelBusy] = useState(false);
  const [panelResult, setPanelResult] = useState(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    try {
      const query = filter ? `?status=${encodeURIComponent(filter)}` : "";
      const [t, s, c, r] = await Promise.all([
        api(`/tickets/${guildId}${query}`),
        api(`/settings/${guildId}`),
        api(`/meta/${guildId}/channels`),
        api(`/meta/${guildId}/roles`),
      ]);
      setTickets(t.tickets || []);
      setCounts({ open: t.open_count || 0, total: t.total || 0 });
      setSettings(s.settings || {});
      setChannels(c.channels || []);
      setRoles(r.roles || []);
      setErr("");
    } catch (e) {
      setErr(e.message);
    } finally {
      setLoading(false);
    }
  }, [guildId, filter]);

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

  async function ticketAction(ticket, action) {
    if (action === "close") {
      if (!confirm(`Close ticket #${String(ticket.ticket_number).padStart(4, "0")}? This locks the ticket channel for the member.`)) return;
    }
    if (action === "reopen") {
      if (!confirm(`Reopen ticket #${String(ticket.ticket_number).padStart(4, "0")}? The member will be able to write again.`)) return;
    }
    setBusy(`${action}:${ticket.id}`);
    setErr("");
    try {
      await api(`/tickets/${guildId}/${ticket.id}/${action}`, { method: "POST" });
      const label = `#${String(ticket.ticket_number).padStart(4, "0")}`;
      if (action === "claim") toast.success(`Ticket ${label} claimed.`);
      else if (action === "close") toast.success(`Ticket ${label} closed.`);
      else toast.success(`Ticket ${label} reopened.`);
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  function closeTranscript() {
    transcriptReq.current += 1;
    setTranscript(null);
  }

  async function openTranscript(ticket) {
    const reqId = ++transcriptReq.current;
    setTranscript({ open: true, loading: true, ticket, data: null });
    try {
      const data = await api(`/tickets/${guildId}/${ticket.id}/transcript`);
      if (transcriptReq.current !== reqId) return;
      setTranscript({ open: true, loading: false, ticket, data });
    } catch (e) {
      if (transcriptReq.current !== reqId) return;
      setTranscript(null);
      setErr(e.message);
      toast.error(e.message);
    }
  }

  function downloadTranscript() {
    const data = transcript?.data;
    if (!data) return;
    downloadBlob(
      new Blob([data.transcript || ""], { type: "text/plain;charset=utf-8" }),
      data.filename || "ticket-transcript.txt"
    );
  }

  async function postPanel() {
    setErr("");
    if (!panel.channel_id) {
      setErr("Select a channel for the ticket panel.");
      return;
    }
    if (!confirm(`Post the ticket panel in ${channelLabel(panel.channel_id)}?`)) return;
    setPanelBusy(true);
    try {
      const res = await api(`/tickets/${guildId}/panel`, {
        method: "POST",
        body: {
          channel_id: panel.channel_id,
          title: panel.title,
          description: panel.description,
        },
      });
      setPanelResult({ channel_id: res.channel_id, message_id: res.message_id });
      toast.success(`Ticket panel posted in #${res.channel_name || res.channel_id}.`);
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setPanelBusy(false);
    }
  }

  async function saveSettings() {
    setErr("");
    const counter = settings.ticket_counter;
    if (!Number.isInteger(counter) || counter < 0 || counter > 1_000_000) {
      setErr("Ticket counter must be a whole number between 0 and 1,000,000.");
      return;
    }
    setSaving(true);
    try {
      const patch = {
        ticket_category_id: settings.ticket_category_id ?? null,
        ticket_log_channel_id: settings.ticket_log_channel_id ?? null,
        ticket_staff_role_id: settings.ticket_staff_role_id ?? null,
        ticket_transcript_channel_id: settings.ticket_transcript_channel_id ?? null,
        ticket_counter: counter,
      };
      const res = await api(`/settings/${guildId}`, { method: "PATCH", body: { settings: patch } });
      setSettings(res.settings || {});
      toast.success("Ticket settings saved to the shared bot database.");
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setSaving(false);
    }
  }

  const currentUserId = auth.user?.id ? String(auth.user.id) : null;
  const configuredPanelUrl =
    settings?.ticket_panel_channel_id && settings?.ticket_panel_message_id
      ? discordMessageUrl(guildId, settings.ticket_panel_channel_id, settings.ticket_panel_message_id)
      : settings?.ticket_panel_channel_id
        ? discordMessageUrl(guildId, settings.ticket_panel_channel_id)
        : null;

  return (
    <div className="stack">
      <PageHead
        kicker="TICKETS"
        title="Ticket System"
        subtitle="Review tickets, claim and close conversations, export transcripts, and manage the ticket panel."
        actions={<RefreshButton onClick={load} loading={loading} />}
      />

      {err && (
        <Alert type="error" onClose={() => setErr("")}>
          {err}
        </Alert>
      )}

      <div className="tabs" role="tablist" aria-label="Ticket sections">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "tickets"}
          className={`tab${tab === "tickets" ? " active" : ""}`}
          onClick={() => setTab("tickets")}
        >
          Tickets ({counts.total})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "panel"}
          className={`tab${tab === "panel" ? " active" : ""}`}
          onClick={() => setTab("panel")}
        >
          Ticket Panel
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "settings"}
          className={`tab${tab === "settings" ? " active" : ""}`}
          onClick={() => setTab("settings")}
        >
          Ticket Settings
        </button>
      </div>

      {tab === "tickets" && (
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Ticket Queue</h3>
              <p className="muted tiny">
                {counts.open} open · {counts.total} total in this server
              </p>
            </div>
            <div className="segmented" role="group" aria-label="Filter tickets">
              {[
                ["", "All"],
                ["open", "Open"],
                ["closed", "Closed"],
              ].map(([value, label]) => (
                <button
                  key={value || "all"}
                  type="button"
                  className={filter === value ? "active" : ""}
                  onClick={() => setFilter(value)}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {tickets.length === 0 ? (
            <Empty icon={Ticket} title="No tickets found">
              {filter
                ? `There are no ${filter} tickets right now.`
                : "Tickets opened through the bot panel will appear here."}
            </Empty>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Ticket</th>
                    <th>Status</th>
                    <th>Owner</th>
                    <th>Claimed by</th>
                    <th>Channel</th>
                    <th>Topic</th>
                    <th>Created</th>
                    <th className="align-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {tickets.map((t) => {
                    const label = `#${String(t.ticket_number || 0).padStart(4, "0")}`;
                    const claimedByOther =
                      t.claimed_by && currentUserId && String(t.claimed_by) !== currentUserId;
                    const claimedByMe =
                      t.claimed_by && currentUserId && String(t.claimed_by) === currentUserId;
                    const channelUrl = t.channel_id
                      ? discordMessageUrl(guildId, t.channel_id)
                      : null;
                    return (
                      <tr key={t.id}>
                        <td>
                          <b className="mono">{label}</b>
                        </td>
                        <td>
                          <Pill tone={t.status === "open" ? "ok" : "muted"}>{t.status}</Pill>
                        </td>
                        <td>
                          {t.owner_id ? (
                            <a
                              className="id-link mono tiny"
                              href={`https://discord.com/users/${t.owner_id}`}
                              target="_blank"
                              rel="noreferrer"
                            >
                              {t.owner_id}
                            </a>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td className="mono tiny">{t.claimed_by || "—"}</td>
                        <td>
                          {channelUrl ? (
                            <a
                              className="inline-link"
                              href={channelUrl}
                              target="_blank"
                              rel="noreferrer"
                            >
                              {t.channel_id ? channelLabel(t.channel_id) : "Open"}
                              <ExternalLink size={12} />
                            </a>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td className="muted reason-cell">{t.topic || "—"}</td>
                        <td className="muted tiny nowrap">{formatDate(t.created_at)}</td>
                        <td>
                          <div className="row-actions">
                            {t.status === "open" && (
                              <button
                                type="button"
                                className="btn ghost small"
                                onClick={() => ticketAction(t, "claim")}
                                disabled={
                                  !!busy || claimedByOther || claimedByMe
                                }
                                title={
                                  claimedByOther
                                    ? `Already claimed by ${t.claimed_by}`
                                    : claimedByMe
                                      ? "Claimed by you"
                                      : "Claim this ticket"
                                }
                              >
                                <Check size={13} /> {claimedByMe ? "Claimed" : "Claim"}
                              </button>
                            )}
                            {t.status === "open" ? (
                              <button
                                type="button"
                                className="btn ghost small danger-text"
                                onClick={() => ticketAction(t, "close")}
                                disabled={!!busy}
                              >
                                <X size={13} /> Close
                              </button>
                            ) : (
                              <button
                                type="button"
                                className="btn ghost small"
                                onClick={() => ticketAction(t, "reopen")}
                                disabled={!!busy}
                              >
                                <RotateCcw size={13} /> Reopen
                              </button>
                            )}
                            <button
                              type="button"
                              className="btn ghost small"
                              onClick={() => openTranscript(t)}
                              disabled={!!busy}
                            >
                              <FileText size={13} /> Transcript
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
      )}

      {tab === "panel" && (
        <div className="grid two">
          <div className="card">
            <div className="card-head">
              <div>
                <h3>Post Ticket Panel</h3>
                <p className="muted tiny">
                  Posts a real message with an <b>Open Ticket</b> button in the selected channel.
                </p>
              </div>
              <span className="card-icon">
                <Ticket size={18} />
              </span>
            </div>
            <Field label="Panel channel" hint="The panel must be posted in a text or announcement channel.">
              <ChannelSelect
                channels={channels}
                types={TEXT_TYPES}
                value={panel.channel_id}
                onChange={(v) => setPanel((p) => ({ ...p, channel_id: v || "" }))}
                placeholder="Select a channel"
                allowNone={false}
              />
            </Field>
            <Field label="Embed title">
              <input
                value={panel.title}
                maxLength={256}
                onChange={(e) => setPanel((p) => ({ ...p, title: e.target.value }))}
                placeholder="Support Tickets"
              />
            </Field>
            <Field label="Embed description" hint="Explain how the ticket system works.">
              <textarea
                rows={4}
                maxLength={4000}
                value={panel.description}
                onChange={(e) => setPanel((p) => ({ ...p, description: e.target.value }))}
                placeholder="Need help? Click the button below to open a support ticket."
              />
            </Field>
            <div className="row wrap">
              <button
                type="button"
                className="btn primary"
                onClick={postPanel}
                disabled={panelBusy}
              >
                <Send size={15} /> {panelBusy ? "Posting…" : "Post Ticket Panel"}
              </button>
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <h3>Active Panel</h3>
                <p className="muted tiny">Panel reference stored in the shared settings table.</p>
              </div>
            </div>
            {configuredPanelUrl ? (
              <>
                <div className="kv">
                  <span>Channel</span>
                  <b>
                    {settings.ticket_panel_channel_id
                      ? channelLabel(settings.ticket_panel_channel_id)
                      : "—"}
                  </b>
                </div>
                <div className="kv">
                  <span>Channel ID</span>
                  <b className="mono tiny">{settings.ticket_panel_channel_id || "—"}</b>
                </div>
                <div className="kv">
                  <span>Message ID</span>
                  <b className="mono tiny">{settings.ticket_panel_message_id || "—"}</b>
                </div>
                <div className="row wrap" style={{ marginTop: 14 }}>
                  <a
                    className="btn primary"
                    href={configuredPanelUrl}
                    target="_blank"
                    rel="noreferrer"
                  >
                    <ExternalLink size={15} /> Jump to Panel in Discord
                  </a>
                </div>
              </>
            ) : (
              <Empty icon={Ticket} title="No panel posted yet">
                Use the form on the left to post your first ticket panel.
              </Empty>
            )}

            {panelResult && (
              <div className="callout" style={{ marginTop: 16 }}>
                <div className="callout-title">
                  <Check size={15} /> Latest panel posted
                </div>
                <div className="muted tiny mono">
                  Message {panelResult.message_id} · Channel {panelResult.channel_id}
                </div>
                <a
                  className="inline-link"
                  style={{ marginTop: 8, display: "inline-flex" }}
                  href={discordMessageUrl(guildId, panelResult.channel_id, panelResult.message_id)}
                  target="_blank"
                  rel="noreferrer"
                >
                  Open in Discord <ExternalLink size={12} />
                </a>
              </div>
            )}
          </div>
        </div>
      )}

      {tab === "settings" && settings && (
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Ticket Settings</h3>
              <p className="muted tiny">
                Configure where tickets are created, who handles them, and where logs are sent.
              </p>
            </div>
          </div>
          <div className="grid two">
            <Field label="Ticket category" hint="New ticket channels are created inside this category.">
              <ChannelSelect
                channels={channels}
                types={[4]}
                value={settings.ticket_category_id}
                onChange={(v) => set("ticket_category_id", v)}
              />
            </Field>
            <Field label="Support staff role" hint="Members with this role can manage tickets.">
              <RoleSelect
                roles={roles}
                value={settings.ticket_staff_role_id}
                onChange={(v) => set("ticket_staff_role_id", v)}
              />
            </Field>
            <Field label="Ticket log channel">
              <ChannelSelect
                channels={channels}
                types={TEXT_TYPES}
                value={settings.ticket_log_channel_id}
                onChange={(v) => set("ticket_log_channel_id", v)}
              />
            </Field>
            <Field label="Transcript channel">
              <ChannelSelect
                channels={channels}
                types={TEXT_TYPES}
                value={settings.ticket_transcript_channel_id}
                onChange={(v) => set("ticket_transcript_channel_id", v)}
              />
            </Field>
            <Field label="Ticket counter" hint="Whole number between 0 and 1,000,000.">
              <input
                type="number"
                min={0}
                max={1000000}
                value={settings.ticket_counter ?? 0}
                onChange={(e) => set("ticket_counter", Number(e.target.value))}
              />
            </Field>
            <div className="field">
              <label>Panel reference</label>
              <div className="readonly-box">
                {settings.ticket_panel_channel_id
                  ? `${channelLabel(settings.ticket_panel_channel_id)} · message ${settings.ticket_panel_message_id || "—"}`
                  : "No panel recorded"}
              </div>
            </div>
          </div>
          <div className="row wrap">
            <button type="button" className="btn primary" onClick={saveSettings} disabled={saving}>
              {saving ? "Saving…" : "Save Ticket Settings"}
            </button>
          </div>
        </div>
      )}

      <Modal
        open={!!transcript?.open}
        title={
          transcript?.ticket
            ? `Transcript · Ticket #${String(transcript.ticket.ticket_number || 0).padStart(4, "0")}`
            : "Transcript"
        }
        onClose={closeTranscript}
        wide
        footer={
          <div className="row wrap">
            <CopyButton
              value={transcript?.data?.transcript || ""}
              label="Copy transcript"
              className="btn ghost small"
            />
            <button
              type="button"
              className="btn primary small"
              onClick={downloadTranscript}
              disabled={!transcript?.data}
            >
              <Download size={14} /> Download .txt
            </button>
            <button type="button" className="btn ghost small" onClick={closeTranscript}>
              Close
            </button>
          </div>
        }
      >
        {transcript?.loading ? (
          <div className="loading-row">
            <div className="loader" />
            <span className="muted">Fetching messages from Discord…</span>
          </div>
        ) : transcript?.data ? (
          <>
            <div className="row wrap" style={{ marginBottom: 12 }}>
              <Pill tone="accent">{transcript.data.message_count} messages</Pill>
              <span className="muted tiny mono">{transcript.data.filename}</span>
            </div>
            <pre className="transcript">{transcript.data.transcript}</pre>
          </>
        ) : null}
      </Modal>
    </div>
  );
}
