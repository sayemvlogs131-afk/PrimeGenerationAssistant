import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Archive,
  Database,
  Download,
  HardDrive,
  RefreshCw,
  Server,
  Shield,
  Upload,
} from "lucide-react";
import { api, apiBlob } from "../api/client";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import { useToast } from "../components/Toast.jsx";
import {
  Alert,
  Empty,
  Field,
  PageHead,
  Pill,
  RefreshButton,
  StatCard,
  downloadBlob,
  formatBytes,
  formatDate,
} from "../components/UI";

const TABLE_LABELS = {
  guild_settings: "Guild settings",
  warnings: "Warnings",
  mod_cases: "Moderation cases",
  tickets: "Tickets",
  ticket_members: "Ticket members",
  giveaways: "Giveaways",
  giveaway_entries: "Giveaway entries",
  levels: "Level entries",
  level_rewards: "Level rewards",
  level_disabled_channels: "XP-disabled channels",
  level_disabled_roles: "XP-disabled roles",
  suggestions: "Suggestions",
  suggestion_votes: "Suggestion votes",
  autoroles: "Autoroles",
  reaction_roles: "Reaction roles",
  automod_words: "Banned words",
  automod_whitelist_roles: "AutoMod whitelist roles",
  automod_whitelist_channels: "AutoMod whitelist channels",
  auto_responses: "Auto responses",
};

function timestampSlug() {
  return new Date().toISOString().replace(/[:.]/g, "-");
}

export default function DatabasePage({ guildId }) {
  const toast = useToast();
  const [stats, setStats] = useState(null);
  const [backups, setBackups] = useState([]);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [actionErr, setActionErr] = useState("");

  const [importMode, setImportMode] = useState("merge");
  const [importText, setImportText] = useState("");
  const [importFileName, setImportFileName] = useState("");
  const [importBusy, setImportBusy] = useState(false);
  const [importErr, setImportErr] = useState("");
  const [importResult, setImportResult] = useState(null);
  const fileInputRef = useRef(null);

  const load = useCallback(async () => {
    try {
      const [s, b] = await Promise.all([
        api(`/database/${guildId}/stats`),
        api(`/database/${guildId}/backups`),
      ]);
      setStats(s);
      setBackups(b.backups || []);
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

  const tableRows = useMemo(() => {
    const counts = stats?.table_counts || {};
    return Object.entries(counts)
      .map(([table, count]) => ({
        table,
        label: TABLE_LABELS[table] || table,
        count: Number(count) || 0,
      }))
      .sort((a, b) => b.count - a.count || a.label.localeCompare(b.label));
  }, [stats]);

  const totalRows = useMemo(
    () => tableRows.reduce((sum, row) => sum + row.count, 0),
    [tableRows]
  );
  const nonEmptyTables = useMemo(
    () => tableRows.filter((row) => row.count > 0).length,
    [tableRows]
  );

  async function createBackup() {
    if (
      !confirm(
        "Create a snapshot backup of the shared database now? The backup file is stored on the backend server and can be downloaded from this page."
      )
    ) {
      return;
    }
    setBusy("backup");
    setActionErr("");
    try {
      const res = await api(`/database/${guildId}/backup`, { method: "POST" });
      toast.success(`Backup created: ${res.backup?.filename || "database backup"}`);
      await load();
    } catch (e) {
      setActionErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function downloadBackup(filename) {
    setBusy(`download:${filename}`);
    setActionErr("");
    try {
      const blob = await apiBlob(
        `/database/${guildId}/backups/${encodeURIComponent(filename)}/download`
      );
      downloadBlob(blob, filename);
      toast.success(`Downloading ${filename}.`);
    } catch (e) {
      setActionErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function exportSnapshot() {
    setBusy("export");
    setActionErr("");
    try {
      const snapshot = await api(`/database/${guildId}/export`);
      const filename = `prime-control-${guildId}-export-${timestampSlug()}.json`;
      downloadBlob(
        new Blob([JSON.stringify(snapshot, null, 2)], { type: "application/json" }),
        filename
      );
      const tableCount = Object.keys(snapshot.tables || {}).length;
      toast.success(`Exported ${tableCount} tables to ${filename}.`);
    } catch (e) {
      setActionErr(e.message);
      toast.error(e.message);
    } finally {
      setBusy("");
    }
  }

  async function handleImportFile(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setImportErr("");
    setImportResult(null);
    if (file.size > 20 * 1024 * 1024) {
      setImportErr("File is too large (maximum 20 MB).");
      if (fileInputRef.current) fileInputRef.current.value = "";
      return;
    }
    try {
      const text = await file.text();
      setImportText(text);
      setImportFileName(file.name);
    } catch {
      setImportErr("Could not read that file.");
    }
  }

  async function submitImport() {
    setImportErr("");
    setImportResult(null);
    if (!importText.trim()) {
      setImportErr("Choose an export file or paste a snapshot JSON document first.");
      return;
    }
    let snapshot;
    try {
      snapshot = JSON.parse(importText);
    } catch {
      setImportErr("That is not valid JSON. Paste the full PRIME CONTROL export file.");
      return;
    }
    if (!snapshot || typeof snapshot !== "object" || Array.isArray(snapshot)) {
      setImportErr("Snapshot must be a JSON object exported from PRIME CONTROL.");
      return;
    }
    if (snapshot.format !== "prime-control-export") {
      setImportErr("Unsupported snapshot format. Use an export created by PRIME CONTROL.");
      return;
    }
    if (String(snapshot.guild_id) !== String(guildId)) {
      setImportErr(
        `This snapshot belongs to server ${snapshot.guild_id}, not the current server (${guildId}).`
      );
      return;
    }
    if (importMode === "replace") {
      const typed = window.prompt(
        "REPLACE mode first DELETES all existing tickets, giveaways, suggestions, levels, warnings, cases, autoroles, reaction roles, AutoMod data, auto responses and settings for this server.\n\nCreate a backup first if you are unsure. Type REPLACE (all caps) to continue:"
      );
      if (typed !== "REPLACE") {
        if (typed !== null) setImportErr("Replace confirmation did not match. Nothing was imported.");
        return;
      }
    } else if (
      !confirm(
        "Merge this snapshot into the shared database? Existing rows are kept and matching rows are skipped."
      )
    ) {
      return;
    }

    setImportBusy(true);
    try {
      const res = await api(`/database/${guildId}/import`, {
        method: "POST",
        body: { mode: importMode, snapshot },
      });
      setImportResult(res);
      toast.success(
        `Import complete (${res.mode}): ${res.total_rows} row${res.total_rows === 1 ? "" : "s"} processed.`
      );
      setImportText("");
      setImportFileName("");
      if (fileInputRef.current) fileInputRef.current.value = "";
      await load();
    } catch (e) {
      setImportErr(e.message);
      toast.error(e.message);
    } finally {
      setImportBusy(false);
    }
  }

  if (!stats) {
    return (
      <div className="stack">
        <PageHead
          kicker="DATABASE"
          title="Database & Backups"
          subtitle="Inspect the shared database, create backups, and export or import server-scoped snapshots."
        />
        {err ? (
          <>
            <Alert type="error" onClose={() => setErr("")}>
              {err}
            </Alert>
            <div>
              <button type="button" className="btn ghost" onClick={load}>
                Retry
              </button>
            </div>
          </>
        ) : (
          <div className="loading-row">
            <div className="loader" />
            <span className="muted">Loading database information…</span>
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="stack">
      <PageHead
        kicker="DATABASE"
        title="Database & Backups"
        subtitle="Inspect the shared database used by the live bot, create backups, and export or import server-scoped snapshots."
        actions={<RefreshButton onClick={load} loading={loading} />}
      />

      {err && (
        <Alert type="error" onClose={() => setErr("")}>
          {err}
        </Alert>
      )}
      {actionErr && (
        <Alert type="error" onClose={() => setActionErr("")}>
          {actionErr}
        </Alert>
      )}

      <div className="grid stats">
        <StatCard
          icon={Database}
          label="Database engine"
          value={stats.remote ? "Turso (remote)" : "SQLite (local)"}
          sub={`Backend: ${stats.backend || "sqlite"}`}
          tone="indigo"
        />
        <StatCard
          icon={HardDrive}
          label={stats.remote ? "Remote storage" : "Database file"}
          value={stats.remote ? "Cloud" : stats.database_file || "—"}
          sub={stats.remote ? "Rows are stored in Turso" : `File size: ${formatBytes(stats.size_bytes)}`}
          tone="blue"
        />
        <StatCard
          icon={Archive}
          label="Backups"
          value={stats.backup_count ?? backups.length}
          sub="Snapshot files stored on the backend server"
          tone="violet"
        />
        <StatCard
          icon={Server}
          label="Shared database rows"
          value={totalRows.toLocaleString()}
          sub={`${nonEmptyTables} of ${tableRows.length} tables contain data`}
          tone="green"
        />
      </div>

      <div className="grid two">
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Table Row Counts</h3>
              <p className="muted tiny">
                Counts cover the whole shared database (all servers). Export and import below are
                scoped to this server only.
              </p>
            </div>
            <span className="card-icon">
              <Database size={18} />
            </span>
          </div>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Table</th>
                  <th>Purpose</th>
                  <th className="align-right">Rows</th>
                </tr>
              </thead>
              <tbody>
                {tableRows.map((row) => (
                  <tr key={row.table}>
                    <td className="mono tiny">{row.table}</td>
                    <td>{row.label}</td>
                    <td className="align-right">
                      {row.count > 0 ? (
                        <b>{row.count.toLocaleString()}</b>
                      ) : (
                        <span className="muted">0</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="stack">
          <div className="card">
            <div className="card-head">
              <div>
                <h3>Backups</h3>
                <p className="muted tiny">
                  Snapshot copies of the full shared database. Download them for safekeeping or
                  create a new backup before risky changes.
                </p>
              </div>
              <span className="card-icon">
                <Archive size={18} />
              </span>
            </div>

            <div className="row wrap" style={{ marginBottom: 14 }}>
              <button
                type="button"
                className="btn primary"
                onClick={createBackup}
                disabled={!!busy}
              >
                {busy === "backup" ? (
                  <RefreshCw size={15} className="spin" />
                ) : (
                  <Archive size={15} />
                )}{" "}
                {busy === "backup" ? "Creating backup…" : "Create Backup Now"}
              </button>
              <span className="muted tiny">
                Backups are created by the backend and stored in the configured backup directory.
              </span>
            </div>

            {backups.length === 0 ? (
              <Empty icon={Archive} title="No backups yet">
                Create your first backup to snapshot the shared database.
              </Empty>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>File</th>
                      <th>Size</th>
                      <th>Created</th>
                      <th className="align-right">Download</th>
                    </tr>
                  </thead>
                  <tbody>
                    {backups.map((b) => (
                      <tr key={b.filename}>
                        <td>
                          <span className="mono tiny break-all">{b.filename}</span>
                        </td>
                        <td className="nowrap">{formatBytes(b.size_bytes)}</td>
                        <td className="muted tiny nowrap">{formatDate(b.created_at)}</td>
                        <td className="align-right">
                          <button
                            type="button"
                            className="btn ghost small"
                            onClick={() => downloadBackup(b.filename)}
                            disabled={!!busy}
                          >
                            {busy === `download:${b.filename}` ? (
                              <RefreshCw size={13} className="spin" />
                            ) : (
                              <Download size={13} />
                            )}{" "}
                            Download
                          </button>
                        </td>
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
                <h3>Export Server Snapshot</h3>
                <p className="muted tiny">
                  Download a JSON snapshot of this server's settings, tickets, giveaways,
                  suggestions, levels, warnings, moderation cases, autoroles, reaction roles,
                  AutoMod configuration, and auto responses.
                </p>
              </div>
              <span className="card-icon">
                <Download size={18} />
              </span>
            </div>
            <div className="row wrap">
              <button
                type="button"
                className="btn primary"
                onClick={exportSnapshot}
                disabled={!!busy}
              >
                {busy === "export" ? (
                  <RefreshCw size={15} className="spin" />
                ) : (
                  <Download size={15} />
                )}{" "}
                {busy === "export" ? "Preparing export…" : "Download Export (.json)"}
              </button>
              <span className="muted tiny">
                Exports never include the bot token or backend secrets.
              </span>
            </div>
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h3>Import Server Snapshot</h3>
            <p className="muted tiny">
              Restore a snapshot that was exported from this same server. Only PRIME CONTROL export
              files for server <span className="mono">{guildId}</span> are accepted.
            </p>
          </div>
          <span className="card-icon">
            <Upload size={18} />
          </span>
        </div>

        {importErr && (
          <Alert type="error" onClose={() => setImportErr("")}>
            {importErr}
          </Alert>
        )}

        {importResult && (
          <div className="callout ok" style={{ marginBottom: 14 }}>
            <div className="callout-title">
              <Shield size={15} /> Import finished ({importResult.mode})
            </div>
            <div className="muted tiny">
              {importResult.total_rows} row{importResult.total_rows === 1 ? "" : "s"} processed across{" "}
              {Object.keys(importResult.written || {}).length} table(s).
            </div>
            {importResult.written && Object.keys(importResult.written).length > 0 && (
              <div className="pill-row" style={{ marginTop: 8 }}>
                {Object.entries(importResult.written).map(([table, count]) => (
                  <Pill key={table} tone="muted">
                    {TABLE_LABELS[table] || table}: {count}
                  </Pill>
                ))}
              </div>
            )}
          </div>
        )}

        <div className="grid two">
          <div className="stack">
            <Field label="Snapshot file" hint="Select a .json export file (maximum 20 MB).">
              <input
                ref={fileInputRef}
                type="file"
                accept=".json,application/json"
                onChange={handleImportFile}
                disabled={importBusy}
              />
            </Field>
            {importFileName && (
              <div className="muted tiny">
                Loaded file: <b className="mono">{importFileName}</b>
                <button
                  type="button"
                  className="btn ghost small"
                  style={{ marginLeft: 10 }}
                  onClick={() => {
                    setImportFileName("");
                    setImportText("");
                    setImportErr("");
                    if (fileInputRef.current) fileInputRef.current.value = "";
                  }}
                  disabled={importBusy}
                >
                  Clear file
                </button>
              </div>
            )}
            <Field
              label="Or paste snapshot JSON"
              hint="The snapshot must have format “prime-control-export” and match this server's ID."
            >
              <textarea
                rows={7}
                value={importText}
                onChange={(e) => {
                  setImportText(e.target.value);
                  setImportErr("");
                }}
                placeholder='{"format":"prime-control-export","version":1,"guild_id":"...","tables":{...}}'
                className="mono tiny"
                spellCheck={false}
                disabled={importBusy}
              />
            </Field>
          </div>

          <div className="stack">
            <Field label="Import mode">
              <div className="radio-cards">
                <label className={`radio-card${importMode === "merge" ? " active" : ""}`}>
                  <input
                    type="radio"
                    name="import-mode"
                    value="merge"
                    checked={importMode === "merge"}
                    onChange={() => setImportMode("merge")}
                    disabled={importBusy}
                  />
                  <span>
                    <b>Merge</b>
                    <span className="hint">
                      Keep existing rows and add rows from the snapshot. Matching rows are skipped.
                    </span>
                  </span>
                </label>
                <label
                  className={`radio-card${importMode === "replace" ? " active danger" : ""}`}
                >
                  <input
                    type="radio"
                    name="import-mode"
                    value="replace"
                    checked={importMode === "replace"}
                    onChange={() => setImportMode("replace")}
                    disabled={importBusy}
                  />
                  <span>
                    <b>Replace</b>
                    <span className="hint">
                      Delete all existing server data in the imported tables first, then insert the
                      snapshot rows.
                    </span>
                  </span>
                </label>
              </div>
            </Field>

            {importMode === "replace" && (
              <div className="callout danger">
                <div className="callout-title">
                  <AlertTriangle size={15} /> Replace is destructive
                </div>
                <div className="muted tiny">
                  All tickets, giveaways, suggestions, levels, warnings, cases, autoroles, reaction
                  roles, AutoMod data, auto responses, and settings for this server are deleted before the snapshot
                  is imported. Create a backup first. You will be asked to type REPLACE to confirm.
                </div>
              </div>
            )}

            <div className="row wrap">
              <button
                type="button"
                className={`btn ${importMode === "replace" ? "danger" : "primary"}`}
                onClick={submitImport}
                disabled={importBusy || !importText.trim()}
              >
                {importBusy ? (
                  <RefreshCw size={15} className="spin" />
                ) : (
                  <Upload size={15} />
                )}{" "}
                {importBusy
                  ? "Importing…"
                  : importMode === "replace"
                    ? "Replace Server Data"
                    : "Merge Snapshot"}
              </button>
              <button
                type="button"
                className="btn ghost"
                onClick={() => {
                  setImportText("");
                  setImportFileName("");
                  setImportErr("");
                  setImportResult(null);
                  if (fileInputRef.current) fileInputRef.current.value = "";
                }}
                disabled={importBusy}
              >
                Clear
              </button>
            </div>
            <p className="muted tiny" style={{ margin: 0 }}>
              Tip: download a fresh export or backup before importing if you might need to roll
              back.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
