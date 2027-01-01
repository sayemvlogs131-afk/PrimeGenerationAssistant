import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Ban,
  Check,
  Clock,
  MessageSquare,
  RefreshCw,
  Search,
  Shield,
  UserX,
  X,
} from "lucide-react";
import { api } from "../api/client";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import { useToast } from "../components/Toast.jsx";
import {
  Alert,
  Empty,
  Field,
  PageHead,
  Pill,
  RefreshButton,
  formatDate,
} from "../components/UI";

const ACTIONS = [
  { value: "warn", label: "Warn member", hint: "Record an active warning and moderation case." },
  { value: "timeout", label: "Timeout member", hint: "Temporarily prevent a member from communicating." },
  { value: "untimeout", label: "Remove timeout", hint: "Lift an active communication timeout." },
  { value: "kick", label: "Kick member", hint: "Remove the member from the server (they can rejoin)." },
  { value: "ban", label: "Ban user", hint: "Permanently ban the user from the server." },
  { value: "unban", label: "Unban user", hint: "Remove a ban by user ID." },
];

const ACTION_TONE = {
  ban: "danger",
  kick: "warn",
  timeout: "warn",
  warn: "warn",
  unban: "ok",
  untimeout: "ok",
  "clear-warning": "ok",
  "clear": "ok",
};

const DESTRUCTIVE = new Set(["kick", "ban", "untimeout", "unban"]);

export default function ModerationPage({ guildId }) {
  const toast = useToast();
  const [cases, setCases] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");
  const [filterAction, setFilterAction] = useState("all");
  const [filterText, setFilterText] = useState("");

  const [userId, setUserId] = useState("");
  const [action, setAction] = useState("warn");
  const [reason, setReason] = useState("");
  const [minutes, setMinutes] = useState(10);
  const [deleteSeconds, setDeleteSeconds] = useState(0);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);

  const [warnUserId, setWarnUserId] = useState("");
  const [warnLookup, setWarnLookup] = useState(null);
  const [warnings, setWarnings] = useState([]);
  const [warnLoading, setWarnLoading] = useState(false);
  const [warnErr, setWarnErr] = useState("");
  const [warningBusy, setWarningBusy] = useState("");
  const warnReq = useRef(0);
  const warnLookupRef = useRef(null);

  const load = useCallback(async () => {
    try {
      const d = await api(`/moderation/${guildId}/cases?limit=100`);
      setCases(d.cases || []);
      setTotal(d.total || 0);
      setErr("");
    } catch (e) {
      setErr(e.message);
    } finally {
      setLoading(false);
    }
  }, [guildId]);

  const refreshWarnings = useCallback(async () => {
    const target = warnLookupRef.current;
    if (!target) return;
    const reqId = ++warnReq.current;
    try {
      const w = await api(`/moderation/${guildId}/warnings/${target}`);
      if (warnReq.current !== reqId || warnLookupRef.current !== target) return;
      setWarnings(w.warnings || []);
    } catch (e) {
      if (warnReq.current !== reqId || warnLookupRef.current !== target) return;
      setWarnErr(e.message);
    }
  }, [guildId]);

  useEffect(() => {
    setLoading(true);
    load();
  }, [load]);

  useLiveRefresh(guildId, () => {
    load();
    refreshWarnings();
  });

  const actionOptions = useMemo(() => {
    const present = new Set(cases.map((c) => c.action).filter(Boolean));
    return Array.from(present).sort();
  }, [cases]);

  const filteredCases = useMemo(() => {
    const q = filterText.trim().toLowerCase();
    return cases.filter((c) => {
      if (filterAction !== "all" && c.action !== filterAction) return false;
      if (!q) return true;
      return (
        String(c.id).includes(q) ||
        String(c.case_id).includes(q) ||
        String(c.user_id || "").includes(q) ||
        String(c.moderator_id || "").includes(q) ||
        String(c.reason || "").toLowerCase().includes(q)
      );
    });
  }, [cases, filterAction, filterText]);

  const selectedAction = ACTIONS.find((a) => a.value === action) || ACTIONS[0];

  async function submitAction() {
    setErr("");
    setResult(null);
    const target = userId.trim();
    if (!/^\d{5,25}$/.test(target)) {
      setErr("Enter a valid Discord user ID (digits only).");
      return;
    }
    const body = {
      action,
      user_id: target,
      reason: reason.trim() || "No reason provided",
    };
    if (action === "timeout") {
      const mins = Number(minutes);
      if (!Number.isInteger(mins) || mins < 1 || mins > 40320) {
        setErr("Timeout minutes must be a whole number between 1 and 40320 (28 days).");
        return;
      }
      body.minutes = mins;
    }
    if (action === "ban") {
      const secs = Number(deleteSeconds);
      if (!Number.isInteger(secs) || secs < 0 || secs > 604800) {
        setErr("Delete message seconds must be a whole number between 0 and 604800 (7 days).");
        return;
      }
      body.delete_seconds = secs;
    }

    const detailParts = [`${selectedAction.label} for user ${target}?`];
    if (action === "timeout") detailParts.push(`Duration: ${body.minutes} minute(s).`);
    if (action === "ban" && body.delete_seconds > 0) {
      detailParts.push(`Recent messages deleted: last ${body.delete_seconds} second(s).`);
    }
    detailParts.push(`Reason: ${body.reason}`);
    if (!confirm(detailParts.join("\n"))) return;

    setBusy(true);
    try {
      const res = await api(`/moderation/${guildId}/action`, { method: "POST", body });
      setResult(res);
      toast.success(`${res.action} completed (case #${res.case_id}).`);
      setReason("");
      await load();
    } catch (e) {
      setErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy(false);
    }
  }

  function resetWarnings() {
    warnReq.current += 1;
    warnLookupRef.current = null;
    setWarnLookup(null);
    setWarnings([]);
    setWarnUserId("");
    setWarnErr("");
    setWarnLoading(false);
  }

  async function lookupWarnings(e) {
    e?.preventDefault();
    const target = warnUserId.trim();
    setWarnErr("");
    if (!/^\d{5,25}$/.test(target)) {
      setWarnErr("Enter a valid Discord user ID (digits only).");
      return;
    }
    const reqId = ++warnReq.current;
    warnLookupRef.current = null;
    setWarnLoading(true);
    setWarnings([]);
    setWarnLookup(null);
    try {
      const d = await api(`/moderation/${guildId}/warnings/${target}`);
      if (warnReq.current !== reqId) return;
      warnLookupRef.current = target;
      setWarnings(d.warnings || []);
      setWarnLookup(target);
    } catch (e2) {
      if (warnReq.current !== reqId) return;
      setWarnErr(e2.message);
      toast.error(e2.message);
    } finally {
      if (warnReq.current === reqId) setWarnLoading(false);
    }
  }

  async function clearWarning(warning) {
    if (
      !confirm(
        `Clear warning #${warning.id} for user ${warning.user_id}? The warning becomes inactive and a case is recorded.`
      )
    ) {
      return;
    }
    setWarningBusy(String(warning.id));
    setWarnErr("");
    try {
      const res = await api(`/moderation/${guildId}/warnings/${warning.id}`, {
        method: "DELETE",
      });
      toast.success(`Warning #${warning.id} cleared (case #${res.case_id}).`);
      const c = await api(`/moderation/${guildId}/cases?limit=100`);
      setCases(c.cases || []);
      setTotal(c.total || 0);
      await refreshWarnings();
    } catch (e) {
      setWarnErr(e.message);
      toast.error(e.message);
    } finally {
      setWarningBusy("");
    }
  }

  const activeWarnings = warnings.filter((w) => w.active);

  return (
    <div className="stack">
      <PageHead
        kicker="MODERATION"
        title="Moderation Control"
        subtitle="Execute real moderation actions through the bot, review every recorded case, and manage active warnings."
        actions={<RefreshButton onClick={load} loading={loading} />}
      />

      {err && (
        <Alert type="error" onClose={() => setErr("")}>
          {err}
        </Alert>
      )}

      {result && (
        <div className="callout ok">
          <div className="callout-title">
            <Check size={15} /> Action completed: {result.action}
          </div>
          <div className="muted tiny">
            Case <b className="mono">#{result.case_id}</b> · target{" "}
            <span className="mono">{result.user_id}</span>
            {result.warning_id ? (
              <>
                {" "}
                · warning <b className="mono">#{result.warning_id}</b>
              </>
            ) : null}
          </div>
        </div>
      )}

      <div className="grid two">
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Take Action</h3>
              <p className="muted tiny">
                Actions use the bot token and Discord REST API. Every action is logged as a
                moderation case.
              </p>
            </div>
            <span className="card-icon">
              <Shield size={18} />
            </span>
          </div>

          <div className="grid two">
            <Field label="Target user ID">
              <input
                value={userId}
                onChange={(e) => setUserId(e.target.value)}
                placeholder="e.g. 123456789012345678"
                inputMode="numeric"
                autoComplete="off"
              />
            </Field>
            <Field label="Action" hint={selectedAction.hint}>
              <select value={action} onChange={(e) => setAction(e.target.value)}>
                {ACTIONS.map((a) => (
                  <option key={a.value} value={a.value}>
                    {a.label}
                  </option>
                ))}
              </select>
            </Field>
          </div>

          {action === "timeout" && (
            <Field label="Timeout duration (minutes)" hint="Between 1 and 40320 minutes (28 days).">
              <input
                type="number"
                min={1}
                max={40320}
                value={minutes}
                onChange={(e) => setMinutes(e.target.value)}
              />
            </Field>
          )}

          {action === "ban" && (
            <Field
              label="Delete recent messages (seconds)"
              hint="0–604800 seconds (7 days). Use 0 to keep messages."
            >
              <input
                type="number"
                min={0}
                max={604800}
                value={deleteSeconds}
                onChange={(e) => setDeleteSeconds(e.target.value)}
              />
            </Field>
          )}

          <Field label="Reason" hint="Stored on the moderation case and shown in the audit log.">
            <textarea
              rows={3}
              maxLength={512}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Describe why this action is being taken…"
            />
          </Field>

          <div className="row wrap">
            <button
              type="button"
              className={`btn primary${DESTRUCTIVE.has(action) ? " danger" : ""}`}
              onClick={submitAction}
              disabled={busy}
            >
              {busy ? (
                <RefreshCw size={15} className="spin" />
              ) : action === "ban" ? (
                <Ban size={15} />
              ) : action === "kick" ? (
                <UserX size={15} />
              ) : action === "timeout" ? (
                <Clock size={15} />
              ) : (
                <Shield size={15} />
              )}{" "}
              {busy ? "Executing…" : selectedAction.label}
            </button>
            <span className="muted tiny">
              Nothing is sent to Discord until you confirm the dialog.
            </span>
          </div>
        </div>

        <div className="card">
          <div className="card-head">
            <div>
              <h3>Warnings Lookup</h3>
              <p className="muted tiny">
                View active and cleared warnings for a member, and clear active warnings.
              </p>
            </div>
            <span className="card-icon">
              <AlertTriangle size={18} />
            </span>
          </div>

          <form className="toolbar-row" onSubmit={lookupWarnings}>
            <div className="search grow">
              <Search size={15} />
              <input
                value={warnUserId}
                onChange={(e) => setWarnUserId(e.target.value)}
                placeholder="Discord user ID"
                inputMode="numeric"
                aria-label="Warning lookup user ID"
              />
            </div>
            <button type="submit" className="btn primary" disabled={warnLoading}>
              {warnLoading ? "Looking up…" : "Lookup"}
            </button>
            {warnLookup && (
              <button
                type="button"
                className="btn ghost"
                onClick={resetWarnings}
              >
                <X size={14} /> Reset
              </button>
            )}
          </form>

          {warnErr && (
            <Alert type="error" onClose={() => setWarnErr("")}>
              {warnErr}
            </Alert>
          )}

          {warnLoading ? (
            <div className="loading-row">
              <div className="loader" />
              <span className="muted">Loading warnings…</span>
            </div>
          ) : !warnLookup ? (
            <p className="muted empty-inline">
              Enter a user ID to inspect their warning history.
            </p>
          ) : warnings.length === 0 ? (
            <Empty icon={AlertTriangle} title="No warnings found">
              User <span className="mono">{warnLookup}</span> has no recorded warnings.
            </Empty>
          ) : (
            <>
              <div className="row wrap" style={{ marginBottom: 10 }}>
                <Pill tone="muted">{warnings.length} total</Pill>
                <Pill tone={activeWarnings.length ? "warn" : "ok"}>
                  {activeWarnings.length} active
                </Pill>
                <span className="muted tiny mono">User {warnLookup}</span>
              </div>
              <div className="warning-list">
                {warnings.map((w) => (
                  <div className={`warning-item${w.active ? " active" : ""}`} key={w.id}>
                    <div className="row wrap">
                      <Pill tone={w.active ? "warn" : "muted"}>
                        #{w.id} · {w.active ? "Active" : "Cleared"}
                      </Pill>
                      <span className="muted tiny">{formatDate(w.created_at)}</span>
                    </div>
                    <div className="warning-reason">{w.reason || "No reason recorded"}</div>
                    <div className="row wrap warning-foot">
                      <span className="muted tiny">
                        Moderator: <span className="mono">{w.moderator_id || "—"}</span>
                      </span>
                      {w.active && (
                        <button
                          type="button"
                          className="btn ghost small danger-text"
                          onClick={() => clearWarning(w)}
                          disabled={!!warningBusy}
                        >
                          {warningBusy === String(w.id) ? "Clearing…" : "Clear Warning"}
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h3>Moderation Cases</h3>
            <p className="muted tiny">
              {total} case{total === 1 ? "" : "s"} recorded · showing {filteredCases.length} of the
              latest {cases.length}
            </p>
          </div>
          <div className="card-head-tools">
            <div className="search compact-search">
              <MessageSquare size={14} />
              <input
                value={filterText}
                onChange={(e) => setFilterText(e.target.value)}
                placeholder="Filter cases…"
                aria-label="Filter moderation cases"
              />
            </div>
            <select
              value={filterAction}
              onChange={(e) => setFilterAction(e.target.value)}
              aria-label="Filter by action"
              style={{ width: "auto" }}
            >
              <option value="all">All actions</option>
              {actionOptions.map((a) => (
                <option key={a} value={a}>
                  {a}
                </option>
              ))}
            </select>
          </div>
        </div>

        {filteredCases.length === 0 ? (
          <Empty icon={Shield} title={cases.length ? "No cases match your filter" : "No cases yet"}>
            {cases.length
              ? "Try clearing the search text or choosing a different action."
              : "Moderation actions executed by the bot or this dashboard will be listed here."}
          </Empty>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Case</th>
                  <th>Action</th>
                  <th>User</th>
                  <th>Moderator</th>
                  <th>Reason</th>
                  <th>When</th>
                </tr>
              </thead>
              <tbody>
                {filteredCases.map((c) => (
                  <tr key={c.id ?? c.case_id}>
                    <td className="mono">#{c.id ?? c.case_id}</td>
                    <td>
                      <Pill tone={ACTION_TONE[c.action] || "accent"}>{c.action}</Pill>
                    </td>
                    <td className="mono tiny">{c.user_id || "—"}</td>
                    <td className="mono tiny">{c.moderator_id || "—"}</td>
                    <td className="muted reason-cell">{c.reason || "—"}</td>
                    <td className="muted tiny nowrap">{formatDate(c.created_at)}</td>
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
