import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  Bot,
  Database,
  Gift,
  Hash,
  Megaphone,
  MessageSquare,
  Shield,
  Sparkles,
  Ticket,
  Users,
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
  formatDay,
  formatUptime,
} from "../components/UI";

const SERIES = [
  { key: "cases", label: "Mod cases", className: "cases" },
  { key: "tickets", label: "Tickets", className: "tickets" },
  { key: "suggestions", label: "Suggestions", className: "suggestions" },
];

function activityTone(action) {
  switch (action) {
    case "ban":
      return "danger";
    case "kick":
      return "warn";
    case "warn":
    case "timeout":
      return "warn";
    case "unban":
    case "untimeout":
    case "clear-warning":
    case "clear":
      return "ok";
    default:
      return "accent";
  }
}

function ActivityChart({ activity = [] }) {
  const max = Math.max(
    1,
    ...activity.flatMap((d) => [Number(d.cases) || 0, Number(d.tickets) || 0, Number(d.suggestions) || 0])
  );
  const total = activity.reduce(
    (sum, d) => sum + (Number(d.cases) || 0) + (Number(d.tickets) || 0) + (Number(d.suggestions) || 0),
    0
  );
  const labelEvery = Math.max(1, Math.ceil(activity.length / 10));

  if (total === 0) {
    return (
      <Empty icon={BarChartIcon} title="No activity yet">
        Moderation cases, tickets and suggestions created in this window will appear here.
      </Empty>
    );
  }

  return (
    <div className="chart-scroll">
      <div className="chart" style={{ minWidth: activity.length > 14 ? 760 : 440 }}>
        {activity.map((day, index) => {
          const cases = Number(day.cases) || 0;
          const tickets = Number(day.tickets) || 0;
          const suggestions = Number(day.suggestions) || 0;
          const showLabel = index % labelEvery === 0 || index === activity.length - 1;
          return (
            <div
              className="chart-day"
              key={day.day}
              title={`${formatDay(day.day)} — ${cases} cases, ${tickets} tickets, ${suggestions} suggestions`}
            >
              <div className="chart-bars">
                {SERIES.map((series) => {
                  const value = Number(day[series.key]) || 0;
                  const height = value ? Math.max(6, (value / max) * 100) : 0;
                  return (
                    <div
                      key={series.key}
                      className={`chart-bar ${series.className}${value ? "" : " zero"}`}
                      style={{ height: `${height}%` }}
                    />
                  );
                })}
              </div>
              <div className="chart-label">{showLabel ? formatDay(day.day) : "\u00a0"}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function BarChartIcon(props) {
  return <Activity {...props} />;
}

function ActionBreakdown({ rows = [] }) {
  if (!rows.length) {
    return <p className="muted">No moderation actions have been recorded for this server yet.</p>;
  }
  const max = Math.max(1, ...rows.map((r) => Number(r.count) || 0));
  return (
    <div className="breakdown">
      {rows.map((row) => (
        <div className="breakdown-row" key={row.action}>
          <span className="breakdown-label">{row.action}</span>
          <div className="breakdown-track">
            <div
              className="breakdown-fill"
              style={{ width: `${Math.max(4, ((Number(row.count) || 0) / max) * 100)}%` }}
            />
          </div>
          <b className="breakdown-count">{row.count}</b>
        </div>
      ))}
    </div>
  );
}

export default function OverviewPage({ guildId }) {
  const [data, setData] = useState(null);
  const [days, setDays] = useState(7);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const d = await api(`/dashboard/${guildId}/overview?days=${days}`);
      setData(d);
      setErr("");
    } catch (e) {
      setErr(e.message);
    } finally {
      setLoading(false);
    }
  }, [guildId, days]);

  useEffect(() => {
    setLoading(true);
    load();
  }, [load]);

  useLiveRefresh(guildId, load);

  if (!data) {
    return (
      <div className="stack">
        <PageHead kicker="OVERVIEW" title="Server Overview" subtitle="Loading live server data…" />
        {err ? <Alert type="error">{err}</Alert> : <div className="loader" />}
      </div>
    );
  }

  const g = data.guild || {};
  const s = data.stats || {};
  const bot = data.bot || {};
  const activity = data.activity || [];
  const recentCases = data.recent_cases || [];
  const recentTickets = data.recent_tickets || [];
  const activityTotal = activity.reduce(
    (sum, d) => sum + (Number(d.cases) || 0) + (Number(d.tickets) || 0) + (Number(d.suggestions) || 0),
    0
  );

  return (
    <div className="stack">
      <PageHead
        kicker="OVERVIEW"
        title="Server Overview"
        subtitle="Live snapshot of your server, the bot runtime, and shared database activity."
        actions={<RefreshButton onClick={load} loading={loading} />}
      />

      {err && <Alert type="error">{err}</Alert>}

      <div className="quick-links">
        <Link className="quick-link" to={`/app/${guildId}/announcements`}>
          <Megaphone size={15} /> Send announcement
        </Link>
        <Link className="quick-link" to={`/app/${guildId}/tickets`}>
          <Ticket size={15} /> Ticket panel
        </Link>
        <Link className="quick-link" to={`/app/${guildId}/giveaways`}>
          <Gift size={15} /> Start giveaway
        </Link>
        <Link className="quick-link" to={`/app/${guildId}/reaction-roles`}>
          <Sparkles size={15} /> Role panel
        </Link>
        <Link className="quick-link" to={`/app/${guildId}/database`}>
          <Database size={15} /> Backup &amp; export
        </Link>
      </div>

      <div className="grid stats">
        <StatCard
          icon={Users}
          label="Members"
          value={g.member_count ?? "—"}
          sub={`${g.online_count ?? 0} online`}
          tone="indigo"
        />
        <StatCard
          icon={Hash}
          label="Channels"
          value={g.channels ?? 0}
          sub={`${g.text_channels ?? 0} text · ${g.voice_channels ?? 0} voice`}
          tone="blue"
        />
        <StatCard
          icon={Shield}
          label="Roles"
          value={g.roles ?? 0}
          sub={`${s.autoroles ?? 0} autorole mappings`}
          tone="violet"
        />
        <StatCard
          icon={Activity}
          label="Bot Status"
          value={bot.connected ? "Online" : "Offline"}
          sub={bot.user?.name ? `@${bot.user.name}` : "REST API mode"}
          tone={bot.connected ? "green" : "red"}
        />
        <StatCard
          icon={Ticket}
          label="Open Tickets"
          value={s.tickets_open ?? 0}
          sub={`${s.tickets_total ?? 0} total tickets`}
          tone="blue"
        />
        <StatCard
          icon={Gift}
          label="Active Giveaways"
          value={s.giveaways_active ?? 0}
          sub={`${s.giveaways_total ?? 0} total giveaways`}
          tone="amber"
        />
        <StatCard
          icon={MessageSquare}
          label="Pending Suggestions"
          value={s.suggestions_pending ?? 0}
          sub={`${s.suggestions_total ?? 0} total suggestions`}
          tone="indigo"
        />
        <StatCard
          icon={AlertTriangle}
          label="Mod Cases"
          value={s.mod_cases ?? 0}
          sub={`${s.warnings ?? 0} active warnings`}
          tone="rose"
        />
      </div>

      <div className="grid two activity-grid">
        <div className="card chart-card">
          <div className="card-head">
            <div>
              <h3>Activity</h3>
              <p className="muted tiny">
                Items created per day over the last {days} days · {activityTotal} total
              </p>
            </div>
            <div className="card-head-tools">
              <div className="segmented" role="group" aria-label="Activity window">
                {[7, 14, 30].map((value) => (
                  <button
                    key={value}
                    type="button"
                    className={days === value ? "active" : ""}
                    onClick={() => setDays(value)}
                  >
                    {value}d
                  </button>
                ))}
              </div>
            </div>
          </div>
          <div className="chart-legend">
            {SERIES.map((series) => (
              <span key={series.key}>
                <i className={`legend-dot ${series.className}`} /> {series.label}
              </span>
            ))}
          </div>
          <ActivityChart activity={activity} />
        </div>

        <div className="card">
          <div className="card-head">
            <div>
              <h3>Moderation Breakdown</h3>
              <p className="muted tiny">Recorded actions across all time</p>
            </div>
          </div>
          <ActionBreakdown rows={data.action_breakdown || []} />
        </div>
      </div>

      <div className="grid two">
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Server Info</h3>
              <p className="muted tiny">Live data fetched from Discord</p>
            </div>
            <span className="card-icon">
              <Users size={18} />
            </span>
          </div>
          {g.description && <p className="server-desc">{g.description}</p>}
          <div className="kv">
            <span>Name</span>
            <b>{g.name || "—"}</b>
          </div>
          <div className="kv">
            <span>Server ID</span>
            <b className="mono">{g.id || guildId}</b>
          </div>
          <div className="kv">
            <span>Owner ID</span>
            <b className="mono">{g.owner_id || "—"}</b>
          </div>
          <div className="kv">
            <span>Members</span>
            <b>
              {g.member_count ?? "—"} <span className="muted tiny">({g.online_count ?? 0} online)</span>
            </b>
          </div>
          <div className="kv">
            <span>Channels</span>
            <b>
              {g.channels ?? 0}{" "}
              <span className="muted tiny">
                ({g.text_channels ?? 0} text / {g.voice_channels ?? 0} voice / {g.categories ?? 0} categories)
              </span>
            </b>
          </div>
          <div className="kv">
            <span>Roles</span>
            <b>{g.roles ?? 0}</b>
          </div>
          <div className="kv">
            <span>Boost Tier</span>
            <b>
              Tier {g.premium_tier ?? 0}{" "}
              <span className="muted tiny">({g.premium_subscription_count ?? 0} boosts)</span>
            </b>
          </div>
        </div>

        <div className="card">
          <div className="card-head">
            <div>
              <h3>Bot Status</h3>
              <p className="muted tiny">REST control — no second gateway connection</p>
            </div>
            <span className={`card-icon${bot.connected ? " ok" : " danger"}`}>
              <Bot size={18} />
            </span>
          </div>
          <div className="kv">
            <span>Connected</span>
            <b>
              <Pill tone={bot.connected ? "ok" : "danger"}>{bot.connected ? "Online" : "Offline"}</Pill>
            </b>
          </div>
          <div className="kv">
            <span>Bot User</span>
            <b>
              {bot.user?.name ? `@${bot.user.name}` : "—"}{" "}
              {bot.user?.id && <span className="muted tiny mono">({bot.user.id})</span>}
            </b>
          </div>
          <div className="kv">
            <span>Uptime</span>
            <b>{formatUptime(bot.uptime_seconds)}</b>
          </div>
          <div className="kv">
            <span>Application ID</span>
            <b className="mono">{data.app_id || "—"}</b>
          </div>
          <div className="kv">
            <span>Mode</span>
            <b>REST API (safe, no double gateway)</b>
          </div>
          <div className="kv">
            <span>Shared Database</span>
            <b>SQLite / Turso (same as bot)</b>
          </div>
        </div>
      </div>

      <div className="grid two">
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Recent Moderation Cases</h3>
              <p className="muted tiny">Latest 8 recorded cases</p>
            </div>
            <Link className="btn ghost small" to={`/app/${guildId}/moderation`}>
              Open Moderation
            </Link>
          </div>
          {recentCases.length === 0 ? (
            <Empty icon={Shield} title="No cases yet">
              Moderation actions performed through the bot or this dashboard will show up here.
            </Empty>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Case</th>
                    <th>Action</th>
                    <th>User</th>
                    <th>Reason</th>
                    <th>When</th>
                  </tr>
                </thead>
                <tbody>
                  {recentCases.map((c) => (
                    <tr key={c.id ?? c.case_id}>
                      <td className="mono">#{c.id ?? c.case_id}</td>
                      <td>
                        <Pill tone={activityTone(c.action)}>{c.action}</Pill>
                      </td>
                      <td className="mono tiny">{c.user_id || "—"}</td>
                      <td className="muted reason-cell">{c.reason || "—"}</td>
                      <td className="muted tiny nowrap">{formatDate(c.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-head">
            <div>
              <h3>Recent Tickets</h3>
              <p className="muted tiny">Latest 8 tickets</p>
            </div>
            <Link className="btn ghost small" to={`/app/${guildId}/tickets`}>
              Open Tickets
            </Link>
          </div>
          {recentTickets.length === 0 ? (
            <Empty icon={Ticket} title="No tickets yet">
              Tickets opened through the bot panel will appear here.
            </Empty>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>Status</th>
                    <th>Owner</th>
                    <th>Claimed by</th>
                    <th>Topic</th>
                    <th>Created</th>
                  </tr>
                </thead>
                <tbody>
                  {recentTickets.map((t) => (
                    <tr key={t.id}>
                      <td className="mono">#{String(t.ticket_number || 0).padStart(4, "0")}</td>
                      <td>
                        <Pill tone={t.status === "open" ? "ok" : "muted"}>{t.status}</Pill>
                      </td>
                      <td className="mono tiny">{t.owner_id || "—"}</td>
                      <td className="mono tiny">{t.claimed_by || "—"}</td>
                      <td className="muted reason-cell">{t.topic || "—"}</td>
                      <td className="muted tiny nowrap">{formatDate(t.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
