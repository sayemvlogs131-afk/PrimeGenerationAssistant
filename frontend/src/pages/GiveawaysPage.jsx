import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Clock,
  ExternalLink,
  Eye,
  Gift,
  Plus,
  RotateCcw,
  Trash2,
  Trophy,
  Users,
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
  discordMessageUrl,
  formatDate,
} from "../components/UI";

const TEXT_TYPES = [0, 5, 10, 11, 12];

export default function GiveawaysPage({ guildId }) {
  const toast = useToast();
  const [tab, setTab] = useState("giveaways");
  const [giveaways, setGiveaways] = useState([]);
  const [counts, setCounts] = useState({ active: 0, total: 0 });
  const [channels, setChannels] = useState([]);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [form, setForm] = useState({
    channel_id: "",
    prize: "",
    winners_count: 2,
    duration: "1h",
  });
  const [creating, setCreating] = useState(false);
  const [createResult, setCreateResult] = useState(null);
  const [actionResult, setActionResult] = useState(null);
  const [entriesModal, setEntriesModal] = useState(null);
  const entriesReq = useRef(0);

  const load = useCallback(async () => {
    try {
      const [g, c] = await Promise.all([
        api(`/giveaways/${guildId}`),
        api(`/meta/${guildId}/channels`),
      ]);
      setGiveaways(g.giveaways || []);
      setCounts({ active: g.active || 0, total: g.total || 0 });
      setChannels(c.channels || []);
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

  function channelLabel(id) {
    const channel = channels.find((c) => String(c.id) === String(id));
    return channel ? `#${channel.name}` : `Channel ${id}`;
  }

  async function createGiveaway() {
    setErr("");
    const prize = form.prize.trim();
    if (!prize) {
      setErr("Prize is required.");
      return;
    }
    if (!form.channel_id) {
      setErr("Select a channel for the giveaway.");
      return;
    }
    const winners = Number(form.winners_count);
    if (!Number.isInteger(winners) || winners < 1 || winners > 20) {
      setErr("Winners must be a whole number between 1 and 20.");
      return;
    }
    if (!form.duration.trim()) {
      setErr("Duration is required (for example 10m, 1h, 2d).");
      return;
    }
    if (!confirm(`Start a giveaway for “${prize}” in ${channelLabel(form.channel_id)}?`)) return;
    setCreating(true);
    try {
      const res = await api(`/giveaways/${guildId}`, {
        method: "POST",
        body: {
          channel_id: form.channel_id,
          prize,
          winners_count: winners,
          duration: form.duration.trim(),
        },
      });
      setCreateResult(res);
      setForm((prev) => ({ ...prev, prize: "" }));
      toast.success(`Giveaway started in #${res.channel_name || res.channel_id}.`);
      setTab("giveaways");
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setCreating(false);
    }
  }

  function closeEntries() {
    entriesReq.current += 1;
    setEntriesModal(null);
  }

  async function viewEntries(giveaway) {
    const reqId = ++entriesReq.current;
    setEntriesModal({ giveaway, loading: true, entries: [], giveawayInfo: giveaway });
    try {
      const res = await api(`/giveaways/${guildId}/${giveaway.id}/entries`);
      if (entriesReq.current !== reqId) return;
      setEntriesModal({
        giveaway,
        loading: false,
        entries: res.entries || [],
        giveawayInfo: res.giveaway || giveaway,
      });
    } catch (e) {
      if (entriesReq.current !== reqId) return;
      setEntriesModal(null);
      setErr(e.message);
      toast.error(e.message);
    }
  }

  async function endGiveaway(giveaway) {
    if (!confirm(`End “${giveaway.prize}” now and pick winners?`)) return;
    setBusy(`end:${giveaway.id}`);
    setErr("");
    try {
      const res = await api(`/giveaways/${guildId}/${giveaway.id}/end`, { method: "POST" });
      const winners = res.winners || [];
      setActionResult({
        kind: "ended",
        title: `Giveaway ended · ${giveaway.prize}`,
        description: winners.length
          ? `${winners.length} winner(s) selected from ${res.entries_count} entries: ${winners.join(", ")}`
          : `No winners were selected (${res.entries_count} entries).`,
        giveawayId: giveaway.id,
      });
      toast.success(
        winners.length ? `Giveaway ended with ${winners.length} winner(s).` : "Giveaway ended with no winners."
      );
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function rerollGiveaway(giveaway) {
    if (!confirm(`Reroll winners for “${giveaway.prize}”?`)) return;
    setBusy(`reroll:${giveaway.id}`);
    setErr("");
    try {
      const res = await api(`/giveaways/${guildId}/${giveaway.id}/reroll`, {
        method: "POST",
        body: { count: giveaway.winners_count || 1 },
      });
      const winners = res.winners || [];
      setActionResult({
        kind: "reroll",
        title: `Winners rerolled · ${giveaway.prize}`,
        description: winners.length
          ? `New winner(s): ${winners.join(", ")}`
          : "No winners were selected.",
        giveawayId: giveaway.id,
      });
      toast.success(winners.length ? `Rerolled: ${winners.join(", ")}` : "Reroll completed.");
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function cancelGiveaway(giveaway) {
    if (!confirm(`Cancel and delete “${giveaway.prize}” from the database? This also clears its entries.`)) return;
    setBusy(`delete:${giveaway.id}`);
    setErr("");
    try {
      await api(`/giveaways/${guildId}/${giveaway.id}`, { method: "DELETE" });
      toast.success(`Giveaway “${giveaway.prize}” cancelled.`);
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
        kicker="GIVEAWAYS"
        title="Giveaways"
        subtitle="Create giveaways, inspect entries, end early, reroll winners, and cancel giveaways."
        actions={<RefreshButton onClick={load} loading={loading} />}
      />

      {err && (
        <Alert type="error" onClose={() => setErr("")}>
          {err}
        </Alert>
      )}

      <div className="tabs" role="tablist" aria-label="Giveaway sections">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "giveaways"}
          className={`tab${tab === "giveaways" ? " active" : ""}`}
          onClick={() => setTab("giveaways")}
        >
          Giveaways ({counts.total})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "create"}
          className={`tab${tab === "create" ? " active" : ""}`}
          onClick={() => setTab("create")}
        >
          Create Giveaway
        </button>
      </div>

      {createResult && (
        <div className="callout">
          <div className="callout-title">
            <Gift size={15} /> Giveaway posted
          </div>
          <div className="muted tiny">
            Started in {createResult.channel_name ? `#${createResult.channel_name}` : `channel ${createResult.channel_id}`} · ends{" "}
            {formatDate(createResult.ends_at)}
          </div>
          <a
            className="inline-link"
            style={{ marginTop: 8, display: "inline-flex" }}
            href={discordMessageUrl(guildId, createResult.channel_id, createResult.message_id)}
            target="_blank"
            rel="noreferrer"
          >
            Open giveaway message <ExternalLink size={12} />
          </a>
        </div>
      )}

      {actionResult && (
        <div className={`callout ${actionResult.kind === "reroll" ? "accent" : "ok"}`}>
          <div className="callout-title">
            <Trophy size={15} /> {actionResult.title}
          </div>
          <div className="muted tiny">{actionResult.description}</div>
        </div>
      )}

      {tab === "giveaways" && (
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Giveaway List</h3>
              <p className="muted tiny">
                {counts.active} active · {counts.total} total
              </p>
            </div>
          </div>
          {giveaways.length === 0 ? (
            <Empty icon={Gift} title="No giveaways yet">
              Start a giveaway from the Create Giveaway tab. Members can enter with the button or by reacting 🎉.
            </Empty>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Prize</th>
                    <th>Status</th>
                    <th>Winners</th>
                    <th>Entries</th>
                    <th>Host</th>
                    <th>Channel</th>
                    <th>Ends</th>
                    <th className="align-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {giveaways.map((g) => {
                    const active = g.effective_status === "active";
                    const channelUrl = g.channel_id
                      ? discordMessageUrl(guildId, g.channel_id, g.message_id)
                      : null;
                    return (
                      <tr key={g.id}>
                        <td>
                          <b>{g.prize}</b>
                          <div className="muted tiny mono">ID {g.id}</div>
                        </td>
                        <td>
                          <Pill tone={active ? "ok" : "muted"}>{g.effective_status || (g.ended ? "ended" : "active")}</Pill>
                        </td>
                        <td>{g.winners_count ?? 1}</td>
                        <td>{g.entries_count ?? "—"}</td>
                        <td className="mono tiny">{g.host_id || "—"}</td>
                        <td>
                          {channelUrl ? (
                            <a
                              className="inline-link"
                              href={channelUrl}
                              target="_blank"
                              rel="noreferrer"
                            >
                              {g.channel_id ? channelLabel(g.channel_id) : "Open"}
                              <ExternalLink size={12} />
                            </a>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td className="muted tiny nowrap">{formatDate(g.ends_at)}</td>
                        <td>
                          <div className="row-actions">
                            <button
                              type="button"
                              className="btn ghost small"
                              onClick={() => viewEntries(g)}
                              disabled={!!busy}
                            >
                              <Eye size={13} /> Entries
                            </button>
                            {!g.ended && (
                              <button
                                type="button"
                                className="btn ghost small"
                                onClick={() => endGiveaway(g)}
                                disabled={!!busy}
                              >
                                <Trophy size={13} /> {busy === `end:${g.id}` ? "Ending…" : "End now"}
                              </button>
                            )}
                            {Number(g.ended) === 1 && (
                              <button
                                type="button"
                                className="btn ghost small"
                                onClick={() => rerollGiveaway(g)}
                                disabled={!!busy}
                              >
                                <RotateCcw size={13} /> Reroll
                              </button>
                            )}
                            <button
                              type="button"
                              className="btn ghost small danger-text"
                              onClick={() => cancelGiveaway(g)}
                              disabled={!!busy}
                            >
                              <Trash2 size={13} /> Cancel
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

      {tab === "create" && (
        <div className="grid two">
          <div className="card">
            <div className="card-head">
              <div>
                <h3>Create Giveaway</h3>
                <p className="muted tiny">
                  Posts a real giveaway message with an <b>Enter Giveaway</b> button and a 🎉 reaction entry option.
                </p>
              </div>
              <span className="card-icon">
                <Gift size={18} />
              </span>
            </div>
            <Field label="Prize">
              <input
                value={form.prize}
                maxLength={256}
                onChange={(e) => setForm((f) => ({ ...f, prize: e.target.value }))}
                placeholder="What are you giving away?"
              />
            </Field>
            <Field label="Channel" hint="Giveaways must be posted in a text or announcement channel.">
              <ChannelSelect
                channels={channels}
                types={TEXT_TYPES}
                value={form.channel_id}
                onChange={(v) => setForm((f) => ({ ...f, channel_id: v || "" }))}
                placeholder="Select a channel"
                allowNone={false}
              />
            </Field>
            <div className="grid two">
              <Field label="Winners" hint="1–20 winners.">
                <input
                  type="number"
                  min={1}
                  max={20}
                  value={form.winners_count}
                  onChange={(e) => setForm((f) => ({ ...f, winners_count: Number(e.target.value) }))}
                />
              </Field>
              <Field label="Duration" hint="Between 10 seconds and 30 days. Examples: 10m, 1h, 2d.">
                <input
                  value={form.duration}
                  onChange={(e) => setForm((f) => ({ ...f, duration: e.target.value }))}
                  placeholder="1h"
                />
              </Field>
            </div>
            <div className="row wrap">
              <button type="button" className="btn primary" onClick={createGiveaway} disabled={creating}>
                <Plus size={15} /> {creating ? "Posting…" : "Create Giveaway"}
              </button>
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <h3>How It Works</h3>
                <p className="muted tiny">Everything is backed by the shared bot database.</p>
              </div>
              <span className="card-icon">
                <Clock size={18} />
              </span>
            </div>
            <ul className="info-list">
              <li>
                <Users size={15} />
                <span>Members click the <b>Enter Giveaway</b> button or react 🎉; entries go into the shared database. Reactions added while the bot is offline are counted automatically when it reconnects.</span>
              </li>
              <li>
                <Clock size={15} />
                <span>The bot ends giveaways automatically when the timer expires, or you can end one early from the Giveaways tab.</span>
              </li>
              <li>
                <Trophy size={15} />
                <span>Winners are picked from stored entries after reactions are reconciled. Use <b>Reroll</b> after a giveaway ends to pick new winners (previous winners are skipped when possible).</span>
              </li>
              <li>
                <Trash2 size={15} />
                <span>Cancelling removes the giveaway and entries from the database and updates the Discord message.</span>
              </li>
            </ul>
          </div>
        </div>
      )}

      <Modal
        open={!!entriesModal}
        title={
          entriesModal?.giveawayInfo
            ? `Entries · ${entriesModal.giveawayInfo.prize}`
            : "Giveaway Entries"
        }
        onClose={closeEntries}
        footer={
          <div className="row wrap">
            {entriesModal?.giveawayInfo &&
              Number(entriesModal.giveawayInfo.ended) !== 1 && (
                <button
                  type="button"
                  className="btn primary small"
                  onClick={() => {
                    const g = entriesModal.giveawayInfo;
                    closeEntries();
                    endGiveaway(g);
                  }}
                >
                  <Trophy size={14} /> End Giveaway
                </button>
              )}
            <button type="button" className="btn ghost small" onClick={closeEntries}>
              Close
            </button>
          </div>
        }
      >
        {entriesModal?.loading ? (
          <div className="loading-row">
            <div className="loader" />
            <span className="muted">Loading entries…</span>
          </div>
        ) : entriesModal ? (
          <>
            <div className="row wrap" style={{ marginBottom: 14 }}>
              <Pill tone="accent">
                {entriesModal.entries.length} {entriesModal.entries.length === 1 ? "entry" : "entries"}
              </Pill>
              <span className="muted tiny">
                {entriesModal.giveawayInfo?.winners_count ?? 1} winner(s) will be selected
              </span>
            </div>
            {entriesModal.entries.length === 0 ? (
              <Empty icon={Users} title="No entries yet">
                Members who click the giveaway button or react 🎉 will appear here.
              </Empty>
            ) : (
              <div className="chip-list">
                {entriesModal.entries.map((userId) => (
                  <a
                    key={userId}
                    className="chip chip-link mono"
                    href={`https://discord.com/users/${userId}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {userId}
                    <ExternalLink size={12} />
                  </a>
                ))}
              </div>
            )}
          </>
        ) : null}
      </Modal>
    </div>
  );
}
