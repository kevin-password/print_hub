// Sends crashes and failed requests to the admin (Admin > Errors). Uses fetch directly so it can never loop.
const seen = new Set();
let sent = 0;

export function reportError({ kind = 'crash', message, stack = '', source = '' }) {
  try {
    message = String(message || '').slice(0, 300);
    if (!message || /ResizeObserver loop|Script error\.?$/i.test(message)) return;
    const page = window.location.pathname;
    const key = `${kind}|${message}|${page}|${source}`;
    if (seen.has(key) || sent >= 15) return;      // once per problem per visit, and never a flood
    seen.add(key); sent += 1;
    let token = null;
    try { token = localStorage.getItem('ph_token'); } catch { /* ignore */ }
    fetch('/api/v1/client-errors/', {
      method: 'POST', keepalive: true,
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Token ${token}` } : {}) },
      body: JSON.stringify({ kind, message, stack: String(stack || '').slice(0, 3000), source, page,
        device: `${navigator.userAgent}`.slice(0, 200), build: typeof __BUILD__ !== 'undefined' ? String(__BUILD__) : '' }),
    }).catch(() => {});
  } catch { /* reporting must never break the app */ }
}

export function installErrorReporting() {
  window.addEventListener('error', (e) => {
    if (e.target && e.target !== window) return;                       // broken image or script tags are not app errors
    reportError({ kind: 'crash', message: e.message, stack: e.error?.stack, source: `${(e.filename || '').split('/').pop()}:${e.lineno || 0}` });
  });
  window.addEventListener('unhandledrejection', (e) => {
    const r = e.reason;
    if (r && (r.status !== undefined || r.name === 'ApiError')) return; // failed requests are reported where they happen
    reportError({ kind: 'promise', message: r?.message || String(r), stack: r?.stack });
  });
}
