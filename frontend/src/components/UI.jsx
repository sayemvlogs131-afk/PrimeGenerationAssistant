import React, { useEffect, useState } from "react";
import { AlertTriangle, Check, Copy, RefreshCw, X } from "lucide-react";

export function cx(...parts) {
  return parts.filter(Boolean).join(" ");
}

export function PageHead({ kicker, title, subtitle, actions }) {
  return (
    <div className="page-head">
      <div>
        {kicker && <div className="kicker">{kicker}</div>}
        <h2>{title}</h2>
        {subtitle && <p className="muted page-sub">{subtitle}</p>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  );
}

export function Alert({ type = "info", children, onClose }) {
  const Icon = type === "error" ? AlertTriangle : type === "ok" ? Check : AlertTriangle;
  return (
    <div className={cx("alert", type)} role={type === "error" ? "alert" : "status"}>
      <Icon size={16} className="alert-icon" />
      <div className="alert-body">{children}</div>
      {onClose && (
        <button className="alert-close" onClick={onClose} type="button" aria-label="Dismiss">
          <X size={15} />
        </button>
      )}
    </div>
  );
}

export function Loading({ label = "Loading..." }) {
  return (
    <div className="loading-row">
      <div className="loader" />
      <span className="muted">{label}</span>
    </div>
  );
}

export function Empty({ icon: Icon, title, children }) {
  return (
    <div className="empty">
      {Icon && <Icon size={28} />}
      <h4>{title}</h4>
      {children && <p className="muted">{children}</p>}
    </div>
  );
}

export function Pill({ tone = "", children }) {
  return <span className={cx("pill", tone)}>{children}</span>;
}

export function Field({ label, hint, children, className }) {
  return (
    <div className={cx("field", className)}>
      {label && <label>{label}</label>}
      {children}
      {hint && <div className="hint">{hint}</div>}
    </div>
  );
}

export function Toggle({ checked, onChange, label, hint, disabled }) {
  return (
    <label className={cx("toggle", disabled && "disabled")}>
      <input
        type="checkbox"
        checked={!!checked}
        onChange={(e) => onChange(e.target.checked)}
        disabled={disabled}
      />
      <span>
        <span className="toggle-label">{label}</span>
        {hint && <span className="hint">{hint}</span>}
      </span>
    </label>
  );
}

export function ChannelSelect({
  channels,
  value,
  onChange,
  types,
  allowNone = true,
  noneLabel = "— None —",
  placeholder,
}) {
  const filtered = (channels || []).filter((c) => !types || types.includes(Number(c.type)));
  return (
    <select value={value ?? ""} onChange={(e) => onChange(e.target.value || null)}>
      {allowNone && <option value="">{noneLabel}</option>}
      {placeholder && !allowNone && <option value="">{placeholder}</option>}
      {filtered.map((c) => (
        <option key={String(c.id)} value={String(c.id)}>
          {Number(c.type) === 4 ? "▸ " : Number(c.type) === 2 ? "🔊 " : "# "}
          {c.name} ({c.id})
        </option>
      ))}
    </select>
  );
}

export function RoleSelect({
  roles,
  value,
  onChange,
  allowNone = true,
  noneLabel = "— None —",
  placeholder,
  excludeIds = [],
  excludeEveryone = true,
  onlyManageable = false,
}) {
  const excluded = new Set((excludeIds || []).map(String));
  const filtered = (roles || []).filter((r) => {
    const id = String(r.id);
    if (excludeEveryone && (r.name === "@everyone" || id === String(r.guild_id || ""))) return false;
    if (onlyManageable && r.managed) return false;
    if (excluded.has(id)) return false;
    return true;
  });
  return (
    <select value={value ?? ""} onChange={(e) => onChange(e.target.value || null)}>
      {allowNone && <option value="">{noneLabel}</option>}
      {placeholder && !allowNone && <option value="">{placeholder}</option>}
      {filtered.map((r) => (
        <option key={String(r.id)} value={String(r.id)}>
          {r.name}
          {r.managed ? " (managed)" : ""}
        </option>
      ))}
    </select>
  );
}

export function Modal({ open, title, onClose, children, footer, wide = false }) {
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => {
      if (e.key === "Escape") onClose?.();
    };
    document.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose?.()}>
      <div className={cx("modal", wide && "wide")} role="dialog" aria-modal="true">
        <div className="modal-head">
          <h3>{title}</h3>
          <button className="icon-btn" onClick={onClose} type="button" aria-label="Close">
            <X size={18} />
          </button>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

export function CopyButton({ value, label = "Copy", className = "btn ghost small" }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(String(value ?? ""));
    } catch {
      const ta = document.createElement("textarea");
      ta.value = String(value ?? "");
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand("copy"); } catch { /* noop */ }
      document.body.removeChild(ta);
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 1400);
  }
  return (
    <button type="button" className={className} onClick={copy}>
      {copied ? <Check size={14} /> : <Copy size={14} />}
      {copied ? "Copied" : label}
    </button>
  );
}

export function RefreshButton({ onClick, loading, label = "Refresh" }) {
  return (
    <button type="button" className="btn ghost" onClick={onClick} disabled={loading}>
      <RefreshCw size={15} className={loading ? "spin" : ""} />
      {loading ? "Refreshing..." : label}
    </button>
  );
}

export function StatCard({ icon: Icon, label, value, sub, tone = "" }) {
  return (
    <div className={cx("card stat-card", tone)}>
      <div className="stat-icon">{Icon && <Icon size={19} />}</div>
      <div className="stat-body">
        <div className="stat-value">{value ?? "—"}</div>
        <div className="stat-label">{label}</div>
        {sub && <div className="stat-sub">{sub}</div>}
      </div>
    </div>
  );
}

export function formatDate(value, fallback = "—") {
  if (!value) return fallback;
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatDay(value) {
  if (!value) return "";
  const d = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return String(value);
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
}

export function formatUptime(seconds) {
  if (seconds === null || seconds === undefined) return "—";
  const s = Math.max(0, Math.floor(Number(seconds) || 0));
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (d > 0) return `${d}d ${h}h ${m}m`;
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m ${s % 60}s`;
  return `${s}s`;
}

export function formatBytes(bytes) {
  if (bytes === null || bytes === undefined) return "—";
  const n = Number(bytes);
  if (Number.isNaN(n)) return "—";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

export function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => {
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }, 500);
}

export function discordMessageUrl(guildId, channelId, messageId) {
  if (!guildId || !channelId) return null;
  return messageId
    ? `https://discord.com/channels/${guildId}/${channelId}/${messageId}`
    : `https://discord.com/channels/${guildId}/${channelId}`;
}

export function errorMessage(err) {
  if (!err) return "";
  if (typeof err === "string") return err;
  return err.message || "Something went wrong";
}
