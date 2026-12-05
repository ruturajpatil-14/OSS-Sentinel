import { useCallback, useEffect, useState } from 'react';

type Tokens = { access_token: string; refresh_token: string };
let tokens: Tokens | null = null;
let refreshing: Promise<boolean> | null = null;
export const apiOrigin = (import.meta.env.VITE_API_ORIGIN || '').replace(/\/$/, '');
const apiBase = apiOrigin + '/api/v1';

export function setTokens(next: Tokens | null) {
  tokens = next;
  if (next) sessionStorage.setItem('sentinel.refresh', next.refresh_token);
  else {
    sessionStorage.removeItem('sentinel.refresh');
    for (const key of Object.keys(sessionStorage)) {
      if (key.startsWith('sentinel.conversation.')) sessionStorage.removeItem(key);
    }
  }
}

async function renew(): Promise<boolean> {
  if (!refreshing) refreshing = (async () => {
    const refresh = tokens?.refresh_token || sessionStorage.getItem('sentinel.refresh');
    if (!refresh) return false;
    const response = await fetch(apiBase + '/auth/refresh', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refresh }),
    });
    if (!response.ok) { setTokens(null); return false; }
    setTokens(await response.json());
    return true;
  })().finally(() => { refreshing = null; });
  return refreshing;
}

export async function apiResponse(path: string, input: RequestInit = {}, authorized = true): Promise<Response> {
  const run = () => {
    const headers = new Headers(input.headers);
    if (authorized && tokens?.access_token) headers.set('Authorization', 'Bearer ' + tokens.access_token);
    if (typeof input.body === 'string') headers.set('Content-Type', 'application/json');
    return fetch(apiBase + path, { ...input, headers });
  };
  if (authorized && !tokens) await renew();
  const access = tokens?.access_token;
  let response = await run();
  if (authorized && response.status === 401 && ((tokens && tokens.access_token !== access) || await renew())) {
    response = await run();
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    if (authorized && response.status === 401) window.dispatchEvent(new Event('sentinel:logout'));
    throw new Error(typeof body.detail === 'string' ? body.detail :
      body.detail?.[0]?.msg || 'Request failed (' + response.status + ')');
  }
  return response;
}

export async function api<T>(path: string, input?: RequestInit, authorized = true): Promise<T> {
  const response = await apiResponse(path, input, authorized);
  return response.status === 204 ? undefined as T : response.json();
}

export async function logout() {
  const refresh = tokens?.refresh_token || sessionStorage.getItem('sentinel.refresh');
  if (refresh) await api('/auth/logout', { method: 'POST', body: JSON.stringify({ refresh_token: refresh }) }, false);
  setTokens(null);
}

export async function authenticate(email: string, password: string, register: boolean) {
  setTokens(await api<Tokens>(register ? '/auth/register' : '/auth/login', {
    method: 'POST', body: JSON.stringify({ email, password }),
  }, false));
  return api<User>('/auth/me');
}

export function useApi<T>(path: string | null, interval = 0) {
  const [current, setCurrent] = useState<{ path: string | null; data?: T; error?: string }>({ path: null });
  const [update, setUpdate] = useState(0);
  const refresh = useCallback(() => setUpdate(n => n + 1), []);
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    const load = async () => {
      try {
        const data = await api<T>(path, { signal: controller.signal });
        if (!controller.signal.aborted) setCurrent({ path, data });
      } catch (error) {
        if (!controller.signal.aborted) setCurrent({ path, error: String((error as Error).message) });
      }
    };
    void load();
    const timer = interval ? window.setInterval(load, interval) : 0;
    return () => { controller.abort(); if (timer) window.clearInterval(timer); };
  }, [path, interval, update]);
  return current.path === path ? { data: current.data, error: current.error, refresh } : { refresh };
}

export function useEventStream(path: string, onChange: () => void) {
  useEffect(() => {
    const controller = new AbortController();
    let timer = 0;
    let revision: string | undefined;
    const listen = async () => {
      try {
        const response = await apiResponse(path, { signal: controller.signal });
        const reader = response.body?.getReader();
        if (!reader) return;
        const decoder = new TextDecoder();
        let buffer = '';
        while (!controller.signal.aborted) {
          const frame = await reader.read();
          if (frame.done) break;
          buffer += decoder.decode(frame.value, { stream: true });
          const records = buffer.split('\n\n');
          buffer = records.pop() || '';
          for (const record of records) {
            const next = record.split('\n').find(line => line.startsWith('data: '));
            if (next && next !== revision) { revision = next; onChange(); }
          }
        }
      } catch {
        // A slow poll remains available if the stream is interrupted.
      } finally {
        if (!controller.signal.aborted) timer = window.setTimeout(listen, 2500);
      }
    };
    void listen();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [path, onChange]);
}

export type User = { id: string; email: string; role: string; preferences: { theme?: string; notifications?: boolean } };
export type Risk = {
  value: number; level: string; coverage: number; date: string;
  dimensions: Record<string, number | null>; factors: { feature: string; description: string }[];
};
export type Package = {
  id: string; name: string; purl: string; ecosystem: string; version: string; description: string;
  repository?: string; repository_provenance?: string; observed_at: string; mode: string;
  source_status: Record<string, string>; risk?: Risk; advisory_count: number;
};
export type Page<T> = { items: T[]; total: number; page: number; size: number };
export type Alert = {
  id: string; package_id: string; package_name: string; title: string; severity: string;
  created_at: string; acknowledged_at?: string;
};
export type Citation = { id: string; title: string; url: string; excerpt: string; kind: string; observed_at: string };
export type Investigation = {
  id: string; package_id: string; package_name: string; status: string; created_at: string; updated_at: string;
};
export type Watch = { id: string; package_id: string; name: string };
export type Overview = {
  packages: number; high_risk: number; known_vulnerabilities: number; active_investigations: number;
  data_freshness?: string; modes: Record<string, number>;
};
export type System = {
  database: string; worker: string; worker_last_seen?: string; provider?: string; provider_status: string;
  streaming?: string; model_version?: string; sources: Record<string, Record<string, number>>;
};
