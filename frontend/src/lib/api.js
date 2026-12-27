// Thin fetch wrapper for the PrintHub JSON API (/api/v1). Token auth, JSON or multipart bodies.
const ROOT = import.meta.env.VITE_API_URL || '';
const BASE = ROOT + '/api/v1';
import { pendingStore } from './pending';
import { reportError } from './report';

const TOKEN_KEY = 'ph_token';
const CACHE_PREFIX = 'ph_c:';
const CACHE_MAX = 80;

export const tokenStore = {
  get() { try { return localStorage.getItem(TOKEN_KEY); } catch { return null; } },
  set(t) {
    try {
      if (localStorage.getItem(TOKEN_KEY) !== (t || null)) clearCache();     // saved pages belong to one login
      t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY);
    } catch { /* private mode */ }
  },
};

export class ApiError extends Error {
  constructor(message, status, data) {
    super(message);
    this.status = status;
    this.data = data || {};
    this.errors = (data && data.errors) || {};
    this.field = data && data.field;
  }
}

// ---- saved copies of pages, so the app still opens and shows your last-seen data with no connection
const cacheable = (path) => !path.startsWith('/drop/') && !path.startsWith('/assistant');
const cacheKey = (path, params) => CACHE_PREFIX + path + qs(params);

export function clearCache() {
  try { Object.keys(localStorage).filter((k) => k.startsWith(CACHE_PREFIX)).forEach((k) => localStorage.removeItem(k)); } catch { /* ignore */ }
}
function cacheSet(key, data) {
  try {
    const text = JSON.stringify({ t: Date.now(), d: data });
    if (text.length > 250000) return;
    localStorage.setItem(key, text);
    const keys = Object.keys(localStorage).filter((k) => k.startsWith(CACHE_PREFIX));
    if (keys.length > CACHE_MAX) {
      const aged = keys.map((k) => { try { return [k, JSON.parse(localStorage.getItem(k)).t]; } catch { return [k, 0]; } }).sort((a, b) => a[1] - b[1]);
      aged.slice(0, keys.length - CACHE_MAX).forEach(([k]) => localStorage.removeItem(k));
    }
  } catch { /* storage full or blocked: skip saving */ }
}
function cacheGet(key) {
  try { const s = localStorage.getItem(key); return s ? JSON.parse(s).d : undefined; } catch { return undefined; }
}

function qs(params) {
  if (!params) return '';
  const u = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') u.append(k, v);
  });
  const s = u.toString();
  return s ? `?${s}` : '';
}

async function parse(res) {
  const type = res.headers.get('content-type') || '';
  if (type.includes('application/json')) return res.json().catch(() => ({}));
  return null;
}

export async function request(path, { method = 'GET', body, params, form, raw, base = BASE, queue } = {}) {
  const headers = { Accept: 'application/json' };
  const token = tokenStore.get();
  if (token) headers.Authorization = `Token ${token}`;
  let payload;
  if (form) payload = form;                        // FormData: browser sets the multipart boundary
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }

  let res;
  try {
    res = await fetch(`${base}${path}${qs(params)}`, { method, headers, body: payload });
  } catch {
    if (!raw && base === BASE && method === 'GET' && cacheable(path)) {
      const hit = cacheGet(cacheKey(path, params));
      if (hit !== undefined) return hit;                  // offline: show what was saved last time
    }
    if (queue && base === BASE && method !== 'GET' && !form) {
      pendingStore.add({ owner: token || '', method, path, body, label: queue });
      return { queued: true, detail: 'Saved. It will be sent when you are back online.' };
    }
    throw new ApiError('Cannot reach the server. Check your connection and try again.', 0);
  }
  if (raw) return res;
  const data = await parse(res);
  if (!res.ok) {
    if (res.status === 401 && token) window.dispatchEvent(new Event('ph:unauthorized'));
    let msg = (data && (data.detail || data.error)) || `Request failed (${res.status}).`;
    if (res.status === 429) msg = (data && data.detail) || 'Too many requests. Please wait a moment.';
    if (res.status >= 500) reportError({ kind: 'api', message: `${method} ${path} failed (${res.status}): ${(data && (data.detail || data.error)) || ''}`.slice(0, 300), source: `${method} ${path.replace(/\/\d+/g, '/:id')}` });
    throw new ApiError(msg, res.status, data);
  }
  if (method === 'GET' && base === BASE && data && cacheable(path)) cacheSet(cacheKey(path, params), data);
  return data;
}

export const api = {
  get: (p, params) => request(p, { params }),
  post: (p, body, opts) => request(p, { method: 'POST', body: body ?? {}, ...opts }),
  patch: (p, body) => request(p, { method: 'PATCH', body }),
  del: (p) => request(p, { method: 'DELETE' }),
  upload: (p, form, method = 'POST') => request(p, { method, form }),
};

// Authenticated file download (the API streams local files, or answers {url} for cloud storage).
export async function downloadFile(path, fallbackName = 'download') {
  const res = await request(path, { raw: true });
  if (!res.ok) {
    const data = await parse(res);
    throw new ApiError((data && data.detail) || 'Download failed.', res.status, data);
  }
  const type = res.headers.get('content-type') || '';
  if (type.includes('application/json')) {
    const { url } = await res.json();
    window.open(url, '_blank', 'noopener');
    return;
  }
  const cd = res.headers.get('content-disposition') || '';
  const m = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(cd);
  const name = m ? decodeURIComponent(m[1]) : fallbackName;
  const blob = await res.blob();
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}

// The existing chatbot lives at /api/assistant/ (outside /api/v1).
export const assistant = {
  chat: (message, context) => request('/chat/', { method: 'POST', body: { message, context }, base: ROOT + '/api/assistant' }),
};
