// Sends crashes to the admin (Admin > Errors on the website), same as the website does.
import { API, VERSION } from './config';
import { getToken } from './api';

const seen = new Set();
let sent = 0;
export function reportError(message, stack = '', source = '', kind = 'crash') {
  try {
    message = String(message || '').slice(0, 300);
    const key = `${kind}|${message}|${source}`;
    if (!message || seen.has(key) || sent >= 10) return;
    seen.add(key); sent += 1;
    const t = getToken();
    fetch(`${API}/client-errors/`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', ...(t ? { Authorization: `Token ${t}` } : {}) },
      body: JSON.stringify({ kind, message, stack: String(stack || '').slice(0, 3000), source, page: `app:${source || 'unknown'}`, device: `PrintHub app ${VERSION}`, build: VERSION }),
    }).catch(() => {});
  } catch { /* never break the app */ }
}
export function installReporting() {
  try {
    const prev = global.ErrorUtils?.getGlobalHandler?.();
    global.ErrorUtils?.setGlobalHandler?.((err, fatal) => { reportError(err?.message || String(err), err?.stack, fatal ? 'fatal' : 'error'); prev?.(err, fatal); });
  } catch { /* ignore */ }
}
