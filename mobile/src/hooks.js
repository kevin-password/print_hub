import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from './api';

/** GET a path and keep the result. Reload with reload(), pull to refresh with refresh(). */
export function useFetch(path, params, { enabled = true, poll } = {}) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(enabled);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState(null);
  const alive = useRef(true);
  const key = path + JSON.stringify(params || {});
  const load = useCallback(async (mode = 'load') => {
    if (!enabled || !path) return;
    if (mode === 'load') setLoading(true); else if (mode === 'pull') setRefreshing(true);
    try { const d = await api.get(path, params); if (alive.current) { setData(d); setError(null); } }
    catch (e) { if (alive.current) setError(e); }
    finally { if (alive.current) { setLoading(false); setRefreshing(false); } }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, enabled]);
  useEffect(() => { alive.current = true; load(); return () => { alive.current = false; }; }, [load]);
  useEffect(() => {
    if (!poll || !enabled) return undefined;
    const id = setInterval(() => load('silent'), poll);
    return () => clearInterval(id);
  }, [poll, enabled, load]);
  return { data, setData, loading, refreshing, error, reload: () => load('load'), refresh: () => load('pull'), silent: () => load('silent') };
}

export function useForm(initial) {
  const [values, setValues] = useState(initial);
  const [errors, setErrors] = useState({});
  const set = (k, v) => setValues((p) => ({ ...p, [k]: v }));
  return { values, set, setValues, errors, setErrors };
}
