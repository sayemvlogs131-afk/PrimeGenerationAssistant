const API_BASE = (import.meta.env.VITE_API_BASE || "http://localhost:8000").replace(/\/+$/, "");

let csrfToken = "";

export function setCsrfToken(token) {
  csrfToken = token || "";
}

function getCsrf() {
  if (csrfToken) return csrfToken;
  const m = document.cookie.match(/(?:^|; )pc_csrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

function formatDetail(detail) {
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (typeof item === "string") return item;
        const loc = Array.isArray(item.loc) ? item.loc.filter((p) => p !== "body").join(".") : "";
        return loc ? `${loc}: ${item.msg}` : item.msg || "Invalid input";
      })
      .join("; ");
  }
  if (detail && typeof detail === "object") return detail.message || JSON.stringify(detail);
  return detail ? String(detail) : "";
}

export function notifyUnauthorized() {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event("prime-control:unauthorized"));
  }
}

/**
 * Perform a JSON API request against the PRIME CONTROL backend.
 * - Sends cookies (session) cross-origin.
 * - Adds the X-CSRF-Token header on mutations using the token from /auth/me.
 * - Accepts a plain object/array body (auto-serialized) or a JSON string.
 */
export async function api(path, opts = {}) {
  const method = (opts.method || "GET").toUpperCase();
  const headers = { ...(opts.headers || {}) };
  let body = opts.body;

  const isRawBody =
    body instanceof FormData ||
    body instanceof Blob ||
    body instanceof URLSearchParams ||
    body instanceof ArrayBuffer ||
    body instanceof ReadableStream;

  if (body !== undefined && body !== null && !isRawBody) {
    if (typeof body !== "string") body = JSON.stringify(body);
    if (!headers["Content-Type"]) headers["Content-Type"] = "application/json";
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = getCsrf();
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }

  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...opts,
      method,
      body,
      credentials: "include",
      headers,
    });
  } catch {
    const err = new Error(
      "Unable to reach the PRIME CONTROL backend. Check that it is running and that VITE_API_BASE is correct."
    );
    err.status = 0;
    throw err;
  }

  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { raw: text };
  }
  if (!res.ok) {
    if (res.status === 401) notifyUnauthorized();
    const msg =
      formatDetail(data && (data.detail ?? data.error ?? data.message)) ||
      `Request failed (${res.status})`;
    const err = new Error(msg);
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}

export async function apiBlob(path) {
  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, { credentials: "include" });
  } catch {
    throw new Error("Unable to reach the PRIME CONTROL backend.");
  }
  if (!res.ok) {
    if (res.status === 401) notifyUnauthorized();
    const text = await res.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = { raw: text };
    }
    const msg =
      formatDetail(data && (data.detail ?? data.error ?? data.message)) ||
      `Request failed (${res.status})`;
    const err = new Error(msg);
    err.status = res.status;
    throw err;
  }
  return res.blob();
}

export function eventUrl(path) {
  return `${API_BASE}${path}`;
}

export function loginUrl() {
  return `${API_BASE}/auth/login`;
}

export { API_BASE };
