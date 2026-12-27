import AsyncStorage from '@react-native-async-storage/async-storage';
import * as SecureStore from 'expo-secure-store';
import { API } from './config';

const TOKEN_KEY = 'ph_token';
let token = null;
let onUnauthorized = () => {};

export const setUnauthorizedHandler = (fn) => { onUnauthorized = fn; };
export const getToken = () => token;
export async function loadToken() { try { token = await SecureStore.getItemAsync(TOKEN_KEY); } catch { token = null; } return token; }
export async function saveToken(t) {
  token = t || null;
  try { t ? await SecureStore.setItemAsync(TOKEN_KEY, t) : await SecureStore.deleteItemAsync(TOKEN_KEY); } catch { /* ignore */ }
  if (!t) clearCache();
}

export class ApiError extends Error {
  constructor(message, status, data) {
    super(message);
    this.status = status; this.data = data || {}; this.errors = (data && data.errors) || {}; this.field = data && data.field;
  }
}

// ---- saved copies of pages, so the app still shows your last-seen data with no connection
const CP = 'c:';
const cacheable = (p) => !p.startsWith('/drop/') && !p.startsWith('/assistant');
const qs = (params) => {
  const u = Object.entries(params || {}).filter(([, v]) => v !== undefined && v !== null && v !== '').map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join('&');
  return u ? `?${u}` : '';
};
export async function clearCache() {
  try { const keys = (await AsyncStorage.getAllKeys()).filter((k) => k.startsWith(CP)); if (keys.length) await AsyncStorage.multiRemove(keys); } catch { /* ignore */ }
}
async function cacheSet(key, data) { try { const s = JSON.stringify(data); if (s.length < 200000) await AsyncStorage.setItem(CP + key, s); } catch { /* ignore */ } }
async function cacheGet(key) { try { const s = await AsyncStorage.getItem(CP + key); return s ? JSON.parse(s) : undefined; } catch { return undefined; } }

export async function request(path, { method = 'GET', body, params, form } = {}) {
  const headers = { Accept: 'application/json' };
  if (token) headers.Authorization = `Token ${token}`;
  let payload;
  if (form) payload = form;
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }
  const key = path + qs(params);
  let res;
  try {
    res = await fetch(`${API}${path}${qs(params)}`, { method, headers, body: payload });
  } catch {
    if (method === 'GET' && cacheable(path)) { const hit = await cacheGet(key); if (hit !== undefined) return hit; }
    throw new ApiError('Cannot reach the server. Check your connection and try again.', 0);
  }
  let data = null;
  if ((res.headers.get('content-type') || '').includes('application/json')) data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && token) onUnauthorized();
    let msg = (data && (data.detail || data.error)) || `Request failed (${res.status}).`;
    if (res.status === 429) msg = (data && data.detail) || 'Too many requests. Please wait a moment.';
    throw new ApiError(msg, res.status, data);
  }
  if (method === 'GET' && cacheable(path) && data) cacheSet(key, data);
  return data;
}

export const api = {
  get: (p, params) => request(p, { params }),
  post: (p, body) => request(p, { method: 'POST', body: body ?? {} }),
  patch: (p, body) => request(p, { method: 'PATCH', body }),
  del: (p, body) => request(p, { method: 'DELETE', body }),
  upload: (p, form) => request(p, { method: 'POST', form }),
};
