import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  BarChart3,
  ExternalLink,
  Hand,
  MessageSquare,
  Plus,
  RefreshCw,
  Send,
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
  PageHead,
  Pill,
  RefreshButton,
  discordMessageUrl,
} from "../components/UI";

const TEXT_TYPES = [0, 5, 10, 11, 12];
const KEYCAPS = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣"];

export default function UtilityPage({ guildId }) {
  const toast = useToast();
  const [channels, setChannels] = useState([]);
  const [settings, setSettings] = useState({});
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);

  const [poll, setPoll] = useState({ channel_id: "", question: "", options: ["", ""] });
  const [polling, setPolling] = useState(false);
  const [pollResult, setPollResult] = useState(null);

  const [testBusy, setTestBusy] = useState("");
  const [testErr, setTestErr] = useState("");
  const [testResult, setTestResult] = useState(null);

  const load = useCallback(async () => {
    try {
      const [c, s] = await Promise.all([
        api(`/meta/${guildId}/channels`),
        api(`/settings/${guildId}`),
      ]);
      setChannels(c.channels || []);
      setSettings(s.settings || {});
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

  function updateOption(index, value) {
    setPoll((prev) => ({
      ...prev,
      options: prev.options.map((opt, i) => (i === index ? value : opt)),
    }));
    setErr("");
  }

  function addOption() {
    if (poll.options.length >= 5) {
      setErr("A poll can have at most 5 options.");
      return;
    }
    setPoll((prev) => ({ ...prev, options: [...prev.options, ""] }));
    setErr("");
  }

  function removeOption(index) {
    if (poll.options.length <= 2) return;
    setPoll((prev) => ({ ...prev, options: prev.options.filter((_, i) => i !== index) }));
    setErr("");
  }

  async function createPoll() {
    setErr("");
    setPollResult(null);
    if (!poll.channel_id) {
      setErr("Select a channel for the poll.");
      return;
    }
    const question = poll.question.trim();
    if (!question) {
      setErr("Enter a poll question.");
      return;
    }
    const options = poll.options.map((o) => o.trim());
    if (options.some((o) => !o)) {
      setErr("Fill in every poll option, or remove the empty ones (minimum 2 options).");
      return;
    }
    if (options.length < 2 || options.length > 5) {
      setErr("A poll needs between 2 and 5 options.");
      return;
    }
    if (!confirm(`Post a poll in ${channelLabel(poll.channel_id)}?\n\n${question}\n${options.join(" · ")}`)) {
      return;
    }
    setPolling(true);
    try {
      const res = await api(`/messages/${guildId}/poll`, {
        method: "POST",
        body: {
          channel_id: poll.channel_id,
          question,
          options,
        },
      });
      setPollResult(res);
      toast.success(`Poll posted in #${res.channel_name || res.channel_id}.`);
      setPoll((prev) => ({ ...prev, question: "", options: ["", ""] }));
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setPolling(false);
    }
  }

  async function sendTest(kind) {
    setTestErr("");
    setTestResult(null);
    const channelId = kind === "welcome" ? settings.welcome_channel_id : settings.farewell_channel_id;
    const label = kind === "welcome" ? "welcome" : "goodbye";
    if (!channelId) {
      setTestErr(`No ${label} channel is configured. Save one in Welcome & Goodbye first.`);
      return;
    }
    if (!confirm(`Send a test ${label} message to ${channelLabel(channelId)}?`)) return;
    setTestBusy(kind);
    try {
      const res = await api(`/messages/${guildId}/${kind}-test`, { method: "POST" });
      setTestResult({ kind, message: res.message, message_id: res.message_id, channel_id: channelId });
      toast.success(res.message || `Test ${label} message sent.`);
    } catch (e) {
      setTestErr(e.message);
      toast.error(e.message);
    } finally {
      setTestBusy("");
    }
  }

  return (
    <div className="stack">
      <PageHead
        kicker="UTILITY TOOLS"
        title="Utility Tools"
        subtitle="Post reaction polls, preview the saved welcome and goodbye templates in Discord, and jump to configuration."
        actions={<RefreshButton onClick={load} loading={loading} />}
      />

      {err && (
        <Alert type="error" onClose={() => setErr("")}>
          {err}
        </Alert>
      )}

      <div className="grid two">
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Poll Creator</h3>
              <p className="muted tiny">
                Posts an embed with the question and adds number reactions for voting (2–5 options).
              </p>
            </div>
            <span className="card-icon">
              <BarChart3 size={18} />
            </span>
          </div>

          <Field label="Channel">
            <ChannelSelect
              channels={channels}
              types={TEXT_TYPES}
              value={poll.channel_id}
              onChange={(v) => {
                setPoll((prev) => ({ ...prev, channel_id: v || "" }));
                setErr("");
              }}
              placeholder="Select a channel"
              allowNone={false}
            />
          </Field>

          <Field label="Question">
            <input
              value={poll.question}
              maxLength={256}
              onChange={(e) => {
                setPoll((prev) => ({ ...prev, question: e.target.value }));
                setErr("");
              }}
              placeholder="What should we do next?"
            />
          </Field>

          <div className="field">
            <label>Options ({poll.options.length}/5)</label>
            <div className="poll-options">
              {poll.options.map((opt, index) => (
                <div className="poll-option-row" key={index}>
                  <span className="poll-keycap" aria-hidden="true">
                    {KEYCAPS[index]}
                  </span>
                  <input
                    value={opt}
                    maxLength={100}
                    onChange={(e) => updateOption(index, e.target.value)}
                    placeholder={`Option ${index + 1}`}
                    aria-label={`Poll option ${index + 1}`}
                  />
                  <button
                    type="button"
                    className="icon-btn danger"
                    onClick={() => removeOption(index)}
                    disabled={poll.options.length <= 2}
                    aria-label={`Remove option ${index + 1}`}
                    title={
                      poll.options.length <= 2
                        ? "A poll needs at least 2 options"
                        : "Remove option"
                    }
                  >
                    <X size={15} />
                  </button>
                </div>
              ))}
            </div>
            <button
              type="button"
              className="btn ghost small"
              onClick={addOption}
              disabled={poll.options.length >= 5}
              style={{ alignSelf: "flex-start", marginTop: 8 }}
            >
              <Plus size={14} /> Add Option
            </button>
          </div>

          <div className="row wrap">
            <button
              type="button"
              className="btn primary"
              onClick={createPoll}
              disabled={polling || loading}
            >
              {polling ? (
                <RefreshCw size={15} className="spin" />
              ) : (
                <Send size={15} />
              )}{" "}
              {polling ? "Posting poll…" : "Post Poll"}
            </button>
            <button
              type="button"
              className="btn ghost"
              onClick={() => {
                setPoll((prev) => ({ ...prev, question: "", options: ["", ""] }));
                setPollResult(null);
                setErr("");
              }}
              disabled={polling}
            >
              Reset
            </button>
          </div>

          {pollResult && (
            <div className="callout accent" style={{ marginTop: 14 }}>
              <div className="callout-title">
                <BarChart3 size={15} /> Poll posted in{" "}
                {pollResult.channel_name ? `#${pollResult.channel_name}` : `channel ${pollResult.channel_id}`}
              </div>
              <div className="muted tiny">
                {pollResult.options_count} option(s) · {pollResult.reactions_added} reaction(s) added ·
                message <span className="mono">{pollResult.message_id}</span>
              </div>
              <div className="row wrap" style={{ marginTop: 8 }}>
                <a
                  className="inline-link"
                  href={discordMessageUrl(guildId, pollResult.channel_id, pollResult.message_id)}
                  target="_blank"
                  rel="noreferrer"
                >
                  Open poll in Discord <ExternalLink size={12} />
                </a>
              </div>
            </div>
          )}
        </div>

        <div className="stack">
          <div className="card">
            <div className="card-head">
              <div>
                <h3>Test Welcome &amp; Goodbye</h3>
                <p className="muted tiny">
                  Sends the saved welcome or goodbye template to its configured channel as a test
                  embed.
                </p>
              </div>
              <span className="card-icon">
                <Hand size={18} />
              </span>
            </div>

            {testErr && (
              <Alert type="error" onClose={() => setTestErr("")}>
                {testErr}
              </Alert>
            )}

            <div className="stack">
              <div className="test-row">
                <div className="grow">
                  <div className="test-row-title">Welcome message</div>
                  <div className="muted tiny">
                    {settings.welcome_channel_id
                      ? `Channel: ${channelLabel(settings.welcome_channel_id)}${
                          settings.welcome_enabled ? "" : " · welcome messages are currently disabled"
                        }`
                      : "No welcome channel configured yet."}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn ghost"
                  onClick={() => sendTest("welcome")}
                  disabled={!settings.welcome_channel_id || !!testBusy}
                >
                  {testBusy === "welcome" ? (
                    <RefreshCw size={15} className="spin" />
                  ) : (
                    <Send size={15} />
                  )}{" "}
                  {testBusy === "welcome" ? "Sending…" : "Send Test Welcome"}
                </button>
              </div>

              <div className="test-row">
                <div className="grow">
                  <div className="test-row-title">Goodbye message</div>
                  <div className="muted tiny">
                    {settings.farewell_channel_id
                      ? `Channel: ${channelLabel(settings.farewell_channel_id)}${
                          settings.farewell_enabled ? "" : " · goodbye messages are currently disabled"
                        }`
                      : "No goodbye channel configured yet."}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn ghost"
                  onClick={() => sendTest("farewell")}
                  disabled={!settings.farewell_channel_id || !!testBusy}
                >
                  {testBusy === "farewell" ? (
                    <RefreshCw size={15} className="spin" />
                  ) : (
                    <Hand size={15} />
                  )}{" "}
                  {testBusy === "farewell" ? "Sending…" : "Send Test Goodbye"}
                </button>
              </div>
            </div>

            <div className="row wrap" style={{ marginTop: 14 }}>
              <Link className="btn ghost small" to={`/app/${guildId}/welcome`}>
                Open Welcome &amp; Goodbye settings
              </Link>
              <Link className="btn ghost small" to={`/app/${guildId}/announcements`}>
                <MessageSquare size={13} /> Embed Builder
              </Link>
            </div>

            {testResult && (
              <div className="callout ok" style={{ marginTop: 14 }}>
                <div className="callout-title">
                  <Hand size={15} /> Test {testResult.kind} message sent
                </div>
                <div className="muted tiny">
                  {testResult.message || "Message sent."} · message{" "}
                  <span className="mono">{testResult.message_id}</span>
                </div>
                <div className="row wrap" style={{ marginTop: 8 }}>
                  <a
                    className="inline-link"
                    href={discordMessageUrl(guildId, testResult.channel_id, testResult.message_id)}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Open test message in Discord <ExternalLink size={12} />
                  </a>
                </div>
              </div>
            )}
          </div>

          <div className="card compact-card">
            <div className="card-head">
              <div>
                <h3>Quick Jump</h3>
                <p className="muted tiny">Other tools that pair with this page.</p>
              </div>
            </div>
            <div className="quick-links vertical">
              <Link className="quick-link" to={`/app/${guildId}/announcements`}>
                <MessageSquare size={15} /> Announcement &amp; Embed Builder
              </Link>
              <Link className="quick-link" to={`/app/${guildId}/tickets`}>
                <Pill tone="accent">Tickets</Pill> Post ticket panels &amp; review tickets
              </Link>
              <Link className="quick-link" to={`/app/${guildId}/reaction-roles`}>
                <Pill tone="accent">Roles</Pill> Reaction role panels &amp; dropdowns
              </Link>
              <Link className="quick-link" to={`/app/${guildId}/bot-config`}>
                <Pill tone="accent">Bot</Pill> Runtime status &amp; slash commands
              </Link>
            </div>
          </div>
        </div>
      </div>

      {loading && channels.length === 0 && (
        <Empty icon={BarChart3} title="Loading server channels…">
          Fetching channels and saved settings from the bot backend.
        </Empty>
      )}
    </div>
  );
}
