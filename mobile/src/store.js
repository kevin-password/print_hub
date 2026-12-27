import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { api, loadToken, saveToken, setUnauthorizedHandler } from './api';
import { unregisterPush } from './push';
import { Toast } from './ui';

const AuthCtx = createContext(null);
const ConfigCtx = createContext(null);
const ToastCtx = createContext(() => {});

export const useAuth = () => useContext(AuthCtx);
export const useConfig = () => useContext(ConfigCtx);
export const useToast = () => useContext(ToastCtx);

export function AppProviders({ children }) {
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(false);
  const [config, setConfig] = useState(null);
  const [toast, setToast] = useState({ message: '', kind: '' });

  const show = useCallback((message, kind = 'info') => setToast({ message, kind, n: Date.now() }), []);
  const toaster = useMemo(() => ({ success: (m) => show(m), info: (m) => show(m), error: (m) => show(m, 'error') }), [show]);

  const loadConfig = useCallback(() => api.get('/config/').then(setConfig).catch(() => {}), []);
  const refresh = useCallback(async () => { try { setUser(await api.get('/auth/me/')); } catch (e) { if (e.status === 401) { await saveToken(null); setUser(null); } } }, []);

  useEffect(() => {
    setUnauthorizedHandler(async () => { await saveToken(null); setUser(null); });
    (async () => {
      const t = await loadToken();
      loadConfig();
      if (t) await refresh();
      setReady(true);
    })();
  }, [loadConfig, refresh]);

  const auth = useMemo(() => ({
    user, ready, refresh, setUser,
    async login(username, password) { const r = await api.post('/auth/login/', { username, password }); await saveToken(r.token); setUser(r.user); return r.user; },
    async register(body) { const r = await api.post('/auth/register/', body); if (r.token) { await saveToken(r.token); setUser(r.user); } return r; },
    async logout() { try { await unregisterPush(); await api.post('/auth/logout/'); } catch { /* offline: still sign out here */ } await saveToken(null); setUser(null); },
    async afterDelete() { await saveToken(null); setUser(null); },
  }), [user, ready, refresh]);

  return (
    <ToastCtx.Provider value={toaster}>
      <ConfigCtx.Provider value={{ config, reload: loadConfig }}>
        <AuthCtx.Provider value={auth}>{children}<Toast key={toast.n} message={toast.message} kind={toast.kind} onDone={() => setToast({ message: '' })} /></AuthCtx.Provider>
      </ConfigCtx.Provider>
    </ToastCtx.Provider>
  );
}
