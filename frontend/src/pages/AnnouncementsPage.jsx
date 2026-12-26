import React, { useCallback, useEffect, useState } from "react";
import {
  Bot,
  ExternalLink,
  Megaphone,
  Plus,
  RefreshCw,
  Send,
  Trash2,
  User,
  X,
} from "lucide-react";
import { api } from "../api/client";
import { useToast } from "../components/Toast.jsx";
import { useAuth } from "../hooks/useAuth.jsx";
import {
  Alert,
  ChannelSelect,
  Field,
  PageHead,
  Pill,
  RefreshButton,
  Toggle,
  discordMessageUrl,
} from "../components/UI";

const TEXT_TYPES = [0, 5, 10, 11, 12];
const HEX_RE = /^#[0-9a-fA-F]{6}$/;
const MAX_FIELDS = 25;

function emptyField() {
  return { name: "", value: "", inline: false };
}

function emptyForm() {
  return {
    channel_id: "",
    content: "",
    mention_everyone: false,
    embed: {
      title: "",
      description: "",
      color: "#2b2d7f",
      footer: "",
      image: "",
      thumbnail: "",
      fields: [],
    },
  };
}

function validUrl(value) {
  if (!value) return true;
  try {
    const u = new URL(value);
    return u.protocol === "http:" || u.protocol === "https:";
  } catch {
    return false;
  }
}

export default function AnnouncementsPage({ guildId }) {
  const toast = useToast();
  const { user } = useAuth();
  const [channels, setChannels] = useState([]);
  const [metaErr, setMetaErr] = useState("");
  const [metaLoading, setMetaLoading] = useState(true);
  const [identity, setIdentity] = useState(null);
  const [sendAs, setSendAs] = useState("bot");
  const [form, setForm] = useState(emptyForm);
  const [err, setErr] = useState("");
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState(null);

  const loadMeta = useCallback(async () => {
    const [channelsRes, identityRes] = await Promise.allSettled([
      api(`/meta/${guildId}/channels`),
      api(`/meta/${guildId}/me`),
    ]);
    if (channelsRes.status === "fulfilled") {
      setChannels(channelsRes.value.channels || []);
      setMetaErr("");
    } else {
      setMetaErr(channelsRes.reason?.message || "Could not load channels");
    }
    if (identityRes.status === "fulfilled") {
      setIdentity(identityRes.value || null);
    }
    setMetaLoading(false);
  }, [guildId]);

  useEffect(() => {
    setMetaLoading(true);
    loadMeta();
  }, [loadMeta]);

  function setEmbed(key, value) {
    setForm((prev) => ({ ...prev, embed: { ...prev.embed, [key]: value } }));
    setErr("");
  }

  function updateField(index, key, value) {
    setForm((prev) => {
      const fields = prev.embed.fields.map((f, i) => (i === index ? { ...f, [key]: value } : f));
      return { ...prev, embed: { ...prev.embed, fields } };
    });
    setErr("");
  }

  function addField() {
    if (form.embed.fields.length >= MAX_FIELDS) {
      setErr(`An embed can contain at most ${MAX_FIELDS} fields.`);
      return;
    }
    setForm((prev) => ({
      ...prev,
      embed: { ...prev.embed, fields: [...prev.embed.fields, emptyField()] },
    }));
  }

  function removeField(index) {
    setForm((prev) => ({
      ...prev,
      embed: { ...prev.embed, fields: prev.embed.fields.filter((_, i) => i !== index) },
    }));
  }

  function clearForm() {
    setForm(emptyForm());
    setErr("");
    setResult(null);
  }

  function channelLabel(id) {
    const channel = channels.find((c) => String(c.id) === String(id));
    return channel ? `#${channel.name}` : `Channel ${id}`;
  }

  const embed = form.embed;
  const usedFields = embed.fields.filter((f) => f.name.trim() || f.value.trim());
  const memberName = identity?.username || user?.username || "You";
  const memberAvatar = identity?.avatar_url || user?.avatar || "";
  const asMember = sendAs === "member";

  async function sendAnnouncement() {
    setErr("");
    setResult(null);
    const channelId = form.channel_id;
    const content = form.content.trim();
    const title = embed.title.trim();
    const description = embed.description.trim();
    const footer = embed.footer.trim();
    const image = embed.image.trim();
    const thumbnail = embed.thumbnail.trim();
    const color = HEX_RE.test(embed.color) ? embed.color : "#2b2d7f";

    if (!channelId) {
      setErr("Select a channel to send the announcement in.");
      return;
    }
    if (content.length > 2000) {
      setErr("Message content must be 2000 characters or fewer.");
      return;
    }
    if (!content && !title && !description) {
      setErr("Add message content, an embed title, or an embed description before sending.");
      return;
    }
    if ((footer || image || thumbnail || usedFields.length) && !title && !description) {
      setErr("Add an embed title or description so the embed extras are included.");
      return;
    }
    for (const [index, f] of usedFields.entries()) {
      if (!f.name.trim() || !f.value.trim()) {
        setErr(`Embed field ${index + 1} needs both a name and a value.`);
        return;
      }
    }
    if (!validUrl(image)) {
      setErr("Embed image must be a valid http(s) URL.");
      return;
    }
    if (!validUrl(thumbnail)) {
      setErr("Embed thumbnail must be a valid http(s) URL.");
      return;
    }

    const hasEmbed = !!(title || description);
    const embedPayload = hasEmbed
      ? {
          title: title || null,
          description: description || null,
          color,
          footer: footer || null,
          image: image || null,
          thumbnail: thumbnail || null,
          fields: usedFields.map((f) => ({
            name: f.name.trim(),
            value: f.value.trim(),
            inline: !!f.inline,
          })),
        }
      : null;

    const summary = [
      `Send ${hasEmbed ? "an embed announcement" : "a message"} to ${channelLabel(channelId)}?`,
      asMember
        ? `Sender: ${memberName} (webhook styled with your name and avatar)`
        : "Sender: bot account",
      content ? `Content: ${content.slice(0, 140)}${content.length > 140 ? "…" : ""}` : "",
      title ? `Embed title: ${title}` : "",
      form.mention_everyone ? "This message will ping @everyone." : "",
    ]
      .filter(Boolean)
      .join("\n");
    if (!confirm(summary)) return;

    setSending(true);
    try {
      const res = await api(`/messages/${guildId}/announce`, {
        method: "POST",
        body: {
          channel_id: channelId,
          content,
          mention_everyone: !!form.mention_everyone,
          embed: embedPayload,
          send_as: sendAs,
        },
      });
      setResult(res);
      const senderLabel =
        res.sent_as === "member" ? ` as ${res.display_name || memberName}` : "";
      toast.success(`Announcement sent to #${res.channel_name || channelId}${senderLabel}.`);
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setSending(false);
    }
  }

  const previewColor = HEX_RE.test(embed.color) ? embed.color : "#2b2d7f";

  return (
    <div className="stack">
      <PageHead
        kicker="ANNOUNCEMENTS"
        title="Announcement & Embed Builder"
        subtitle="Compose a message with an optional rich embed, then send it through the bot or with your own name and avatar via a webhook. Nothing is sent until you confirm."
        actions={<RefreshButton onClick={loadMeta} loading={metaLoading} label="Refresh channels" />}
      />

      {metaErr && (
        <Alert type="error" onClose={() => setMetaErr("")}>
          {metaErr}
        </Alert>
      )}

      {err && (
        <Alert type="error" onClose={() => setErr("")}>
          {err}
        </Alert>
      )}

      {result && (
        <div className="callout ok">
          <div className="callout-title">
            <Megaphone size={15} /> Announcement sent
          </div>
          <div className="muted tiny">
            Posted in {result.channel_name ? `#${result.channel_name}` : `channel ${result.channel_id}`} ·
            message <span className="mono">{result.message_id}</span>
            {result.sent_as === "member" ? (
              <>
                {" "}· sent as <strong>{result.display_name}</strong> via webhook
              </>
            ) : null}
          </div>
          <div className="row wrap" style={{ marginTop: 8 }}>
            <a
              className="inline-link"
              href={discordMessageUrl(guildId, result.channel_id, result.message_id)}
              target="_blank"
              rel="noreferrer"
            >
              Open in Discord <ExternalLink size={12} />
            </a>
          </div>
        </div>
      )}

      <div className="grid two compose-grid">
        <div className="stack">
          <div className="card">
            <div className="card-head">
              <div>
                <h3>Message</h3>
                <p className="muted tiny">Choose where to post and write the message body.</p>
              </div>
              <span className="card-icon">
                <Megaphone size={18} />
              </span>
            </div>

            <Field label="Channel" hint="Text, announcement, or thread channels only.">
              <ChannelSelect
                channels={channels}
                types={TEXT_TYPES}
                value={form.channel_id}
                onChange={(v) => {
                  setForm((prev) => ({ ...prev, channel_id: v || "" }));
                  setErr("");
                }}
                placeholder="Select a channel"
                allowNone={false}
              />
            </Field>

            <Field
              label="Send as"
              hint={
                asMember
                  ? "Posts through a channel webhook styled with your server display name and avatar. The bot needs Manage Webhooks and Send Messages in the channel. Discord shows it as a webhook message, not activity from your real account."
                  : "Posts as the PrimeGenerationAssistant bot account."
              }
            >
              <div className="segmented sender-toggle" role="group" aria-label="Send messages as">
                <button
                  type="button"
                  className={!asMember ? "active" : ""}
                  onClick={() => {
                    setSendAs("bot");
                    setErr("");
                  }}
                >
                  <Bot size={13} /> Bot account
                </button>
                <button
                  type="button"
                  className={asMember ? "active" : ""}
                  onClick={() => {
                    setSendAs("member");
                    setErr("");
                  }}
                >
                  <User size={13} /> My name &amp; avatar
                </button>
              </div>
            </Field>

            <Field
              label={`Message content (${form.content.length}/2000)`}
              hint="Optional when using an embed. Supports standard Discord markdown."
            >
              <textarea
                rows={4}
                maxLength={2000}
                value={form.content}
                onChange={(e) => {
                  setForm((prev) => ({ ...prev, content: e.target.value }));
                  setErr("");
                }}
                placeholder="Write your announcement…"
              />
            </Field>

            <Toggle
              checked={!!form.mention_everyone}
              onChange={(v) => {
                setForm((prev) => ({ ...prev, mention_everyone: v }));
                setErr("");
              }}
              label="Mention @everyone"
              hint="Use carefully — only the allowed mentions are parsed."
            />
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <h3>Embed</h3>
                <p className="muted tiny">
                  Included when a title or description is set. All fields are optional.
                </p>
              </div>
            </div>

            <div className="grid two">
              <Field label="Embed title">
                <input
                  value={embed.title}
                  maxLength={256}
                  onChange={(e) => setEmbed("title", e.target.value)}
                  placeholder="Announcement title"
                />
              </Field>
              <Field label="Embed color" hint="Hex color used for the embed accent.">
                <div className="color-field">
                  <input
                    type="color"
                    value={previewColor}
                    onChange={(e) => setEmbed("color", e.target.value)}
                    aria-label="Embed color picker"
                  />
                  <input
                    value={embed.color}
                    maxLength={7}
                    onChange={(e) => setEmbed("color", e.target.value)}
                    className="mono"
                    placeholder="#2b2d7f"
                    aria-label="Embed hex color"
                  />
                </div>
              </Field>
            </div>

            <Field
              label={`Embed description (${embed.description.length}/4000)`}
              hint="Main body of the embed. Supports markdown."
            >
              <textarea
                rows={5}
                maxLength={4000}
                value={embed.description}
                onChange={(e) => setEmbed("description", e.target.value)}
                placeholder="Describe the announcement…"
              />
            </Field>

            <div className="grid two">
              <Field label="Footer text">
                <input
                  value={embed.footer}
                  maxLength={2048}
                  onChange={(e) => setEmbed("footer", e.target.value)}
                  placeholder="Optional footer"
                />
              </Field>
              <Field label="Thumbnail URL" hint="Small image shown in the top-right corner.">
                <input
                  value={embed.thumbnail}
                  onChange={(e) => setEmbed("thumbnail", e.target.value)}
                  placeholder="https://example.com/thumb.png"
                />
              </Field>
            </div>

            <Field label="Image URL" hint="Large image shown at the bottom of the embed.">
              <input
                value={embed.image}
                onChange={(e) => setEmbed("image", e.target.value)}
                placeholder="https://example.com/banner.png"
              />
            </Field>

            <div className="builder-head">
              <div>
                <h4>Embed Fields</h4>
                <p className="muted tiny">
                  {usedFields.length} of {MAX_FIELDS} fields used
                </p>
              </div>
              <button
                type="button"
                className="btn ghost small"
                onClick={addField}
                disabled={embed.fields.length >= MAX_FIELDS}
              >
                <Plus size={14} /> Add Field
              </button>
            </div>

            {embed.fields.length === 0 ? (
              <p className="muted empty-inline">
                No fields added. Use fields for structured details like dates, rules, or links.
              </p>
            ) : (
              <div className="field-editor">
                {embed.fields.map((f, index) => (
                  <div className="field-editor-row" key={index}>
                    <div className="field compact">
                      <label>Name</label>
                      <input
                        value={f.name}
                        maxLength={256}
                        onChange={(e) => updateField(index, "name", e.target.value)}
                        placeholder="Field name"
                      />
                    </div>
                    <div className="field compact grow">
                      <label>Value</label>
                      <input
                        value={f.value}
                        maxLength={1024}
                        onChange={(e) => updateField(index, "value", e.target.value)}
                        placeholder="Field value"
                      />
                    </div>
                    <label className="check-inline">
                      <input
                        type="checkbox"
                        checked={!!f.inline}
                        onChange={(e) => updateField(index, "inline", e.target.checked)}
                      />
                      Inline
                    </label>
                    <button
                      type="button"
                      className="icon-btn danger"
                      onClick={() => removeField(index)}
                      aria-label="Remove embed field"
                      title="Remove field"
                    >
                      <X size={16} />
                    </button>
                  </div>
                ))}
              </div>
            )}

            <div className="divider" />
            <div className="row wrap">
              <button
                type="button"
                className="btn primary"
                onClick={sendAnnouncement}
                disabled={sending || metaLoading}
              >
                {sending ? (
                  <RefreshCw size={15} className="spin" />
                ) : (
                  <Send size={15} />
                )}{" "}
                {sending ? "Sending…" : "Send Announcement"}
              </button>
              <button
                type="button"
                className="btn ghost"
                onClick={clearForm}
                disabled={sending}
              >
                <Trash2 size={14} /> Clear Form
              </button>
            </div>
          </div>
        </div>

        <div>
          <div className="card preview-card sticky-card">
            <div className="card-head">
              <div>
                <h3>Live Preview</h3>
                <p className="muted tiny">
                  Approximates how Discord will render the message. Actual rendering may vary.
                </p>
              </div>
            </div>

            {!form.content.trim() && !embed.title.trim() && !embed.description.trim() ? (
              <div className="embed-preview placeholder-preview">
                <div className="muted">
                  Start typing a message or embed title to see a preview here.
                </div>
              </div>
            ) : (
              <div className="discord-message-preview">
                <div className="preview-author">
                  {asMember ? (
                    memberAvatar ? (
                      <img
                        className="preview-avatar"
                        src={memberAvatar}
                        alt=""
                        referrerPolicy="no-referrer"
                        onError={(e) => {
                          e.currentTarget.style.display = "none";
                        }}
                      />
                    ) : (
                      <div className="logo small-logo">
                        {(memberName || "?").slice(0, 2).toUpperCase()}
                      </div>
                    )
                  ) : (
                    <div className="logo small-logo">PG</div>
                  )}
                  <div>
                    <div className="preview-bot-name">
                      {asMember ? memberName : "PrimeGenerationAssistant"}{" "}
                      <Pill>{asMember ? "WEBHOOK" : "APP"}</Pill>
                    </div>
                    <div className="muted tiny">
                      Today at 12:00{asMember ? " · via webhook" : ""}
                    </div>
                  </div>
                </div>

                {form.content.trim() && (
                  <div className="preview-content">
                    {form.mention_everyone && (
                      <div>
                        <span className="mention-chip">@everyone</span>
                      </div>
                    )}
                    {form.content}
                  </div>
                )}

                {(embed.title.trim() || embed.description.trim()) && (
                  <div className="embed-preview" style={{ borderLeftColor: previewColor }}>
                    <div className="embed-top">
                      <div className="embed-main">
                        {embed.title.trim() && (
                          <div className="embed-title">{embed.title}</div>
                        )}
                        {embed.description.trim() && (
                          <div className="embed-desc">{embed.description}</div>
                        )}
                      </div>
                      {embed.thumbnail.trim() && validUrl(embed.thumbnail) && (
                        <img
                          className="embed-thumb"
                          src={embed.thumbnail}
                          alt=""
                          onError={(e) => {
                            e.currentTarget.style.display = "none";
                          }}
                        />
                      )}
                    </div>

                    {usedFields.length > 0 && (
                      <div className="embed-fields">
                        {usedFields.map((f, i) => (
                          <div
                            className={`embed-field${f.inline ? " inline" : ""}`}
                            key={i}
                          >
                            <div className="embed-field-name">{f.name || "Field name"}</div>
                            <div className="embed-field-value">{f.value || "—"}</div>
                          </div>
                        ))}
                      </div>
                    )}

                    {embed.image.trim() && validUrl(embed.image) && (
                      <img
                        className="embed-image"
                        src={embed.image}
                        alt=""
                        onError={(e) => {
                          e.currentTarget.style.display = "none";
                        }}
                      />
                    )}

                    {embed.footer.trim() && (
                      <div className="embed-footer">{embed.footer}</div>
                    )}
                  </div>
                )}

                {form.mention_everyone && !form.content.trim() && (
                  <div className="muted tiny" style={{ marginTop: 8 }}>
                    @everyone mention is enabled.
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
