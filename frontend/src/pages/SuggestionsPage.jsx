import React, { useCallback, useEffect, useState } from "react";
import {
  Check,
  ExternalLink,
  MessageSquare,
  Send,
  Settings,
  Trash2,
  Undo2,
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

const STATUS_TONE = {
  pending: "warn",
  approved: "ok",
  denied: "danger",
  considered: "accent",
};

const STATUS_OPTIONS = [
  ["approved", "Approved"],
  ["considered", "Considered"],
  ["denied", "Denied"],
  ["pending", "Reset to Pending"],
];

export default function SuggestionsPage({ guildId }) {
  const toast = useToast();
  const [filter, setFilter] = useState("");
  const [suggestions, setSuggestions] = useState([]);
  const [counts, setCounts] = useState({ pending: 0, approved: 0, denied: 0, considered: 0 });
  const [total, setTotal] = useState(0);
  const [settings, setSettings] = useState(null);
  const [channels, setChannels] = useState([]);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [savingChannel, setSavingChannel] = useState(false);
  const [review, setReview] = useState(null);

  const load = useCallback(async () => {
    try {
      const query = filter ? `?status=${encodeURIComponent(filter)}` : "";
      const [s, st, c] = await Promise.all([
        api(`/suggestions/${guildId}${query}`),
        api(`/settings/${guildId}`),
        api(`/meta/${guildId}/channels`),
      ]);
      setSuggestions(s.suggestions || []);
      setCounts(s.counts || { pending: 0, approved: 0, denied: 0, considered: 0 });
      setTotal(s.total || 0);
      setSettings(st.settings || {});
      setChannels(c.channels || []);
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

  function channelLabel(id) {
    const channel = channels.find((c) => String(c.id) === String(id));
    return channel ? `#${channel.name}` : `Channel ${id}`;
  }

  function openReview(suggestion, status) {
    setReview({
      suggestion,
      status: status || (suggestion.status === "pending" ? "approved" : suggestion.status),
      reason: suggestion.reason || "",
      notify: true,
    });
  }

  async function submitReview() {
    if (!review) return;
    const { suggestion, status, reason, notify } = review;
    if (status !== "pending" && status !== suggestion.status && !reason.trim()) {
      // Reason is optional server-side; no hard block.
    }
    setBusy("review");
    setErr("");
    try {
      const res = await api(`/suggestions/${guildId}/${suggestion.id}/review`, {
        method: "POST",
        body: {
          status,
          reason: status === "pending" ? null : reason.trim() || null,
          notify: status !== "pending" ? !!notify : false,
        },
      });
      const parts = [`Suggestion #${suggestion.id} marked ${status}.`];
      if (status !== "pending" && res.dm_sent) parts.push("Author notified via DM.");
      if (suggestion.channel_id && suggestion.message_id && !res.message_updated) {
        parts.push("The Discord message could not be updated (it may have been deleted).");
      }
      toast.success(parts.join(" "));
      setReview(null);
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function deleteSuggestion(suggestion) {
    if (!confirm(`Delete suggestion #${suggestion.id} and its votes? This cannot be undone.`)) return;
    setBusy(`delete:${suggestion.id}`);
    setErr("");
    try {
      const res = await api(`/suggestions/${guildId}/${suggestion.id}`, { method: "DELETE" });
      toast.success(
        res.message_deleted
          ? "Suggestion deleted and Discord message removed."
          : "Suggestion deleted from the database."
      );
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function saveChannel() {
    setSavingChannel(true);
    setErr("");
    try {
      const res = await api(`/settings/${guildId}`, {
        method: "PATCH",
        body: { settings: { suggest_channel_id: settings.suggest_channel_id || null } },
      });
      setSettings(res.settings || {});
      toast.success("Suggestion channel saved.");
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setSavingChannel(false);
    }
  }

  const filterTabs = [
    ["", `All (${total})`],
    ["pending", `Pending (${counts.pending})`],
    ["approved", `Approved (${counts.approved})`],
    ["considered", `Considered (${counts.considered})`],
    ["denied", `Denied (${counts.denied})`],
  ];

  return (
    <div className="stack">
      <PageHead
        kicker="SUGGESTIONS"
        title="Suggestions"
        subtitle="Review member suggestions, update their public post, notify authors, and manage the suggestion channel."
        actions={<RefreshButton onClick={load} loading={loading} />}
      />

      {err && (
        <Alert type="error" onClose={() => setErr("")}>
          {err}
        </Alert>
      )}

      {settings && (
        <div className="card compact-card">
          <div className="card-head">
            <div>
              <h3>Suggestion Channel</h3>
              <p className="muted tiny">Suggestions submitted through the bot are posted in this channel.</p>
            </div>
            <span className="card-icon">
              <Settings size={18} />
            </span>
          </div>
          <div className="row wrap align-end">
            <div className="field compact grow" style={{ margin: 0 }}>
              <label>Channel</label>
              <ChannelSelect
                channels={channels}
                types={TEXT_TYPES}
                value={settings.suggest_channel_id}
                onChange={(v) =>
                  setSettings((prev) => ({ ...prev, suggest_channel_id: v }))
                }
              />
            </div>
            <button
              type="button"
              className="btn primary"
              onClick={saveChannel}
              disabled={savingChannel}
            >
              {savingChannel ? "Saving…" : "Save Channel"}
            </button>
            {settings.suggest_channel_id && (
              <span className="muted tiny">Current: {channelLabel(settings.suggest_channel_id)}</span>
            )}
          </div>
        </div>
      )}

      <div className="tabs" role="tablist" aria-label="Filter suggestions">
        {filterTabs.map(([value, label]) => (
          <button
            key={value || "all"}
            type="button"
            role="tab"
            aria-selected={filter === value}
            className={`tab${filter === value ? " active" : ""}`}
            onClick={() => setFilter(value)}
          >
            {label}
          </button>
        ))}
      </div>

      {suggestions.length === 0 ? (
        <div className="card">
          <Empty icon={MessageSquare} title="No suggestions found">
            {filter
              ? `There are no ${filter} suggestions in this server.`
              : "Suggestions submitted through the bot will appear here."}
          </Empty>
        </div>
      ) : (
        <div className="suggestion-list">
          {suggestions.map((s) => {
            const messageUrl =
              s.channel_id && s.message_id
                ? discordMessageUrl(guildId, s.channel_id, s.message_id)
                : null;
            return (
              <div className="card suggestion-card" key={s.id}>
                <div className="suggestion-head">
                  <div className="row wrap">
                    <Pill tone="muted">#{s.id}</Pill>
                    <Pill tone={STATUS_TONE[s.status] || "muted"}>{s.status}</Pill>
                    <span className="muted tiny">
                      by{" "}
                      <a
                        className="id-link mono"
                        href={`https://discord.com/users/${s.author_id}`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {s.author_id}
                      </a>{" "}
                      · {formatDate(s.created_at)}
                    </span>
                  </div>
                  <div className="vote-pills">
                    <span className="vote-pill up">👍 {s.upvotes ?? 0}</span>
                    <span className="vote-pill down">👎 {s.downvotes ?? 0}</span>
                  </div>
                </div>

                <p className="suggestion-content">{s.content}</p>

                {s.reason && (
                  <div className="callout subtle">
                    <div className="callout-title">Staff note</div>
                    <div className="muted tiny">{s.reason}</div>
                  </div>
                )}

                <div className="suggestion-meta muted tiny">
                  {s.reviewed_by && (
                    <span>
                      Reviewed by <span className="mono">{s.reviewed_by}</span>
                      {s.reviewed_at ? ` · ${formatDate(s.reviewed_at)}` : ""}
                    </span>
                  )}
                  {messageUrl && (
                    <a className="inline-link" href={messageUrl} target="_blank" rel="noreferrer">
                      Open Discord post <ExternalLink size={12} />
                    </a>
                  )}
                </div>

                <div className="row-actions suggestion-actions">
                  {s.status !== "approved" && (
                    <button
                      type="button"
                      className="btn ghost small"
                      onClick={() => openReview(s, "approved")}
                      disabled={!!busy}
                    >
                      <Check size={13} /> Approve
                    </button>
                  )}
                  {s.status !== "considered" && (
                    <button
                      type="button"
                      className="btn ghost small"
                      onClick={() => openReview(s, "considered")}
                      disabled={!!busy}
                    >
                      <MessageSquare size={13} /> Consider
                    </button>
                  )}
                  {s.status !== "denied" && (
                    <button
                      type="button"
                      className="btn ghost small"
                      onClick={() => openReview(s, "denied")}
                      disabled={!!busy}
                    >
                      <X size={13} /> Deny
                    </button>
                  )}
                  {s.status !== "pending" && (
                    <button
                      type="button"
                      className="btn ghost small"
                      onClick={() => openReview(s, "pending")}
                      disabled={!!busy}
                    >
                      <Undo2 size={13} /> Reset
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn ghost small"
                    onClick={() => openReview(s)}
                    disabled={!!busy}
                  >
                    <Send size={13} /> Review…
                  </button>
                  <button
                    type="button"
                    className="btn ghost small danger-text"
                    onClick={() => deleteSuggestion(s)}
                    disabled={!!busy}
                  >
                    <Trash2 size={13} /> Delete
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      <Modal
        open={!!review}
        title={review ? `Review Suggestion #${review.suggestion.id}` : "Review Suggestion"}
        onClose={() => setReview(null)}
        footer={
          <div className="row wrap">
            <button
              type="button"
              className="btn primary"
              onClick={submitReview}
              disabled={busy === "review"}
            >
              {busy === "review" ? "Updating…" : `Mark ${review?.status || ""}`}
            </button>
            <button type="button" className="btn ghost" onClick={() => setReview(null)}>
              Cancel
            </button>
          </div>
        }
      >
        {review && (
          <>
            <div className="callout subtle" style={{ marginBottom: 14 }}>
              <div className="callout-title">
                <MessageSquare size={14} /> Suggestion #{review.suggestion.id}
              </div>
              <p className="suggestion-content" style={{ margin: "8px 0 0" }}>
                {review.suggestion.content}
              </p>
            </div>
            <div className="grid two">
              <Field label="Decision">
                <select
                  value={review.status}
                  onChange={(e) => setReview((prev) => ({ ...prev, status: e.target.value }))}
                >
                  {STATUS_OPTIONS.map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Author ID">
                <input value={review.suggestion.author_id || ""} readOnly className="readonly-input" />
              </Field>
            </div>
            <Field
              label="Staff note / reason"
              hint={
                review.status === "pending"
                  ? "Cleared automatically when resetting a suggestion to pending."
                  : "Optional note included in the public post and the DM notification."
              }
            >
              <textarea
                rows={3}
                maxLength={1000}
                value={review.reason}
                onChange={(e) => setReview((prev) => ({ ...prev, reason: e.target.value }))}
                disabled={review.status === "pending"}
                placeholder="Explain the decision…"
              />
            </Field>
            <label className={`check-row${review.status === "pending" ? " disabled" : ""}`}>
              <input
                type="checkbox"
                checked={!!review.notify}
                disabled={review.status === "pending"}
                onChange={(e) => setReview((prev) => ({ ...prev, notify: e.target.checked }))}
              />
              <span>
                <b>Notify author via DM</b>
                <span className="hint">Best effort — Discord may block DMs from the bot.</span>
              </span>
            </label>
          </>
        )}
      </Modal>
    </div>
  );
}
