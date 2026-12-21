import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  Bot,
  Clock,
  RefreshCw,
  Search,
  Server,
  Shield,
  Terminal,
} from "lucide-react";
import { api } from "../api/client";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import {
  Alert,
  Empty,
  PageHead,
  Pill,
  RefreshButton,
  StatCard,
  formatDate,
  formatUptime,
} from "../components/UI";

export default function BotConfigPage({ guildId }) {
  const [overview, setOverview] = useState(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);

  const [cmdData, setCmdData] = useState(null);
  const [cmdErr, setCmdErr] = useState("");
  const [cmdLoading, setCmdLoading] = useState(true);
  const [search, setSearch] = useState("");

  const loadRuntime = useCallback(async () => {
    try {
      const d = await api(`/dashboard/${guildId}/overview`);
      setOverview(d);
      setErr("");
    } catch (e) {
      setErr(e.message);
    } finally {
      setLoading(false);
    }
  }, [guildId]);

  const loadCommands = useCallback(async () => {
    setCmdLoading(true);
    try {
      const d = await api(`/meta/${guildId}/commands`);
      setCmdData(d);
      setCmdErr("");
    } catch (e) {
      setCmdErr(e.message);
    } finally {
      setCmdLoading(false);
    }
  }, [guildId]);

  useEffect(() => {
    setLoading(true);
    setCmdLoading(true);
    setOverview(null);
    setCmdData(null);
    loadRuntime();
    loadCommands();
  }, [loadRuntime, loadCommands]);

  useLiveRefresh(guildId, loadRuntime);

  function refreshAll() {
    loadRuntime();
    loadCommands();
  }

  const bot = overview?.bot || {};
  const commands = cmdData?.commands || [];

  const filteredCommands = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return commands;
    return commands.filter(
      (c) =>
        String(c.name || "").toLowerCase().includes(q) ||
        String(c.description || "").toLowerCase().includes(q) ||
        (c.options || []).some((o) => o.toLowerCase().includes(q))
    );
  }, [commands, search]);

  return (
    <div className="stack">
      <PageHead
        kicker="BOT"
        title="Bot Config & Runtime"
        subtitle="Inspect the bot runtime, REST connection, shared database mode, and the globally synced slash commands."
        actions={<RefreshButton onClick={refreshAll} loading={loading || cmdLoading} />}
      />

      {err && (
        <Alert type="error" onClose={() => setErr("")}>
          {err}
        </Alert>
      )}

      {!overview ? (
        !err && (
          <div className="loading-row">
            <div className="loader" />
            <span className="muted">Loading bot runtime…</span>
          </div>
        )
      ) : (
        <>
          <div className="grid stats">
            <StatCard
              icon={Activity}
              label="Connection"
              value={bot.connected ? "Online" : "Offline"}
              sub={bot.connected ? "Bot identity verified via REST" : "REST API not connected yet"}
              tone={bot.connected ? "green" : "red"}
            />
            <StatCard
              icon={Bot}
              label="Bot Account"
              value={bot.user?.name || "—"}
              sub={bot.user?.id ? `ID ${bot.user.id}` : "Not available"}
              tone="indigo"
            />
            <StatCard
              icon={Clock}
              label="Backend Uptime"
              value={formatUptime(bot.uptime_seconds)}
              sub="Time since this control backend started"
              tone="blue"
            />
            <StatCard
              icon={Terminal}
              label="Slash Commands"
              value={cmdData ? cmdData.count : cmdLoading ? "…" : "—"}
              sub={cmdData ? "Synced globally" : cmdErr ? "Could not load" : "Loading"}
              tone="violet"
            />
          </div>

          <div className="grid two">
            <div className="card">
              <div className="card-head">
                <div>
                  <h3>Runtime Details</h3>
                  <p className="muted tiny">
                    The dashboard uses the bot token over Discord REST. No second Gateway connection
                    is opened.
                  </p>
                </div>
                <span className={`card-icon${bot.connected ? " ok" : " danger"}`}>
                  <Bot size={18} />
                </span>
              </div>
              <div className="kv">
                <span>Connected</span>
                <b>
                  <Pill tone={bot.connected ? "ok" : "danger"}>
                    {bot.connected ? "Online" : "Offline"}
                  </Pill>
                </b>
              </div>
              <div className="kv">
                <span>Bot user</span>
                <b>
                  {bot.user?.name ? `@${bot.user.name}` : "—"}
                  {bot.user?.id && (
                    <span className="muted tiny mono"> ({bot.user.id})</span>
                  )}
                </b>
              </div>
              <div className="kv">
                <span>Uptime</span>
                <b>{formatUptime(bot.uptime_seconds)}</b>
              </div>
              <div className="kv">
                <span>Application ID</span>
                <b className="mono tiny">{overview.app_id || "—"}</b>
              </div>
              <div className="kv">
                <span>Server</span>
                <b>
                  {overview.guild?.name || "—"}{" "}
                  <span className="muted tiny mono">({guildId})</span>
                </b>
              </div>
              <div className="kv">
                <span>Connection mode</span>
                <b>REST API</b>
              </div>
              <div className="kv">
                <span>Shared database</span>
                <b>Same SQLite / Turso store as the bot</b>
              </div>
            </div>

            <div className="card">
              <div className="card-head">
                <div>
                  <h3>Application Profile</h3>
                  <p className="muted tiny">
                    Public application metadata fetched from Discord for the slash command sync.
                  </p>
                </div>
                <span className="card-icon">
                  <Server size={18} />
                </span>
              </div>

              {cmdErr ? (
                <Alert type="error" onClose={() => setCmdErr("")}>
                  {cmdErr}
                </Alert>
              ) : !cmdData ? (
                <div className="loading-row">
                  <div className="loader" />
                  <span className="muted">Loading application info…</span>
                </div>
              ) : (
                <>
                  <div className="kv">
                    <span>Application name</span>
                    <b>{cmdData.application?.name || "—"}</b>
                  </div>
                  <div className="kv">
                    <span>Application ID</span>
                    <b className="mono tiny">{cmdData.application?.id || "—"}</b>
                  </div>
                  <div className="kv">
                    <span>Description</span>
                    <b className="align-right">
                      {cmdData.application?.description || "—"}
                    </b>
                  </div>
                  <div className="kv">
                    <span>Public bot</span>
                    <b>
                      <Pill tone={cmdData.application?.bot_public ? "ok" : "muted"}>
                        {cmdData.application?.bot_public ? "Yes" : "No"}
                      </Pill>
                    </b>
                  </div>
                  <div className="kv">
                    <span>Commands fetched</span>
                    <b>{formatDate(cmdData.fetched_at ? new Date(cmdData.fetched_at * 1000) : null)}</b>
                  </div>
                  <div className="callout subtle" style={{ marginTop: 14 }}>
                    <div className="callout-title">
                      <Shield size={14} /> Secrets stay on the backend
                    </div>
                    <div className="muted tiny">
                      The bot token, OAuth client secret, session secret, and database credentials
                      are never sent to the browser. Only this safe runtime metadata is exposed.
                    </div>
                  </div>
                </>
              )}
            </div>
          </div>
        </>
      )}

      <div className="card">
        <div className="card-head">
          <div>
            <h3>Global Slash Commands</h3>
            <p className="muted tiny">
              {cmdData
                ? `${cmdData.count} command${cmdData.count === 1 ? "" : "s"} synced globally · showing ${filteredCommands.length}`
                : "Registered global application commands."}
            </p>
          </div>
          <div className="card-head-tools">
            <div className="search compact-search">
              <Search size={14} />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search commands…"
                aria-label="Search slash commands"
              />
            </div>
            <button
              type="button"
              className="btn ghost small"
              onClick={loadCommands}
              disabled={cmdLoading}
            >
              <RefreshCw size={14} className={cmdLoading ? "spin" : ""} /> Refresh
            </button>
          </div>
        </div>

        {cmdErr ? (
          <Alert type="error" onClose={() => setCmdErr("")}>
            {cmdErr}
          </Alert>
        ) : cmdLoading && !cmdData ? (
          <div className="loading-row">
            <div className="loader" />
            <span className="muted">Loading slash commands…</span>
          </div>
        ) : filteredCommands.length === 0 ? (
          <Empty
            icon={Terminal}
            title={commands.length ? "No commands match your search" : "No global commands found"}
          >
            {commands.length
              ? "Try a different command name or option."
              : "Global slash commands synced by the bot will appear here."}
          </Empty>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Command</th>
                  <th>Type</th>
                  <th>Description</th>
                  <th>Options</th>
                  <th>Default permissions</th>
                </tr>
              </thead>
              <tbody>
                {filteredCommands.map((c) => (
                  <tr key={`${c.type}:${c.id}`}>
                    <td>
                      <span className="command-name mono">/{c.name}</span>
                      <div className="muted tiny mono">{c.id}</div>
                    </td>
                    <td>
                      <Pill tone="accent">{c.type_name || c.type}</Pill>
                    </td>
                    <td className="muted reason-cell">{c.description || "—"}</td>
                    <td>
                      {(c.options || []).length ? (
                        <div className="pill-row">
                          {c.options.map((opt) => (
                            <Pill key={opt} tone="muted">
                              {opt}
                            </Pill>
                          ))}
                        </div>
                      ) : (
                        <span className="muted tiny">—</span>
                      )}
                    </td>
                    <td className="mono tiny">
                      {c.default_member_permissions === null ||
                      c.default_member_permissions === undefined
                        ? "Default"
                        : String(c.default_member_permissions)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
