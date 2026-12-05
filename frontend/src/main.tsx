import {
  Activity, Bell, Boxes, CircleHelp, ClipboardCheck, Command, FileScan, LayoutDashboard, LogOut, Menu, Settings,
  ShieldCheck, Sparkles, TrendingUp, X,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { api, apiOrigin, authenticate, logout, setTokens, useApi } from './api';
import type { System, User, Watch } from './api';
import { Analytics, Dashboard } from './dashboard';
import { Explorer, PackageDetails } from './packages';
import { age, date, human, PageTitle, Panel, Pill, State } from './ui';
import { Alerts, Assistant, Investigations, Scanner } from './workflows';
import './styles.css';

const workspace = [
  { to: '/', label: 'Overview', Icon: LayoutDashboard },
  { to: '/packages', label: 'Package explorer', Icon: Boxes },
  { to: '/investigations', label: 'Investigations', Icon: ClipboardCheck },
  { to: '/scanner', label: 'Dependency scanner', Icon: FileScan },
  { to: '/alerts', label: 'Alerts', Icon: Bell },
  { to: '/analytics', label: 'Analytics', Icon: TrendingUp },
];
const operations = [
  { to: '/health', label: 'System health', Icon: Activity },
  { to: '/settings', label: 'Settings', Icon: Settings },
];

function Brand() {
  return <div className="brand"><span><ShieldCheck size={25} strokeWidth={2.1} /></span><strong>OSS <b>Sentinel</b></strong></div>;
}

function Login({ onLogin }: { onLogin: (user: User) => void }) {
  const [isRegister, setRegister] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  return <main className="login"><div className="login-box"><Brand />
    <div><h1>{isRegister ? 'Create your account' : 'Sign in to OSS Sentinel'}</h1><p>Open-source supply-chain intelligence</p></div>
    <form onSubmit={async event => {
      event.preventDefault(); setBusy(true); setError('');
      const form = new FormData(event.currentTarget);
      try { onLogin(await authenticate(String(form.get('email')), String(form.get('password')), isRegister)); }
      catch (error) { setError((error as Error).message); }
      finally { setBusy(false); }
    }}>
      <label>Email address<input type="email" name="email" autoComplete="username" required /></label>
      <label>Password<input type="password" name="password" minLength={12} maxLength={128}
        autoComplete={isRegister ? 'new-password' : 'current-password'} required /></label>
      {error && <p className="error" role="alert">{error}</p>}
      <button className="primary" disabled={busy}>{busy ? 'Working…' : isRegister ? 'Create account' : 'Sign in'}</button>
    </form>{import.meta.env.VITE_ALLOW_REGISTRATION !== 'false' &&
      <button className="quiet" onClick={() => { setRegister(!isRegister); setError(''); }}>{isRegister ? 'Use an existing account' : 'Create an account'}</button>}
  </div></main>;
}

function SettingsPage({ user, update }: { user: User; update: (user: User) => void }) {
  const watch = useApi<Watch[]>('/watchlists');
  const [theme, setTheme] = useState(user.preferences.theme || 'dark');
  const [notifications, setNotifications] = useState(user.preferences.notifications ?? true);
  const [message, setMessage] = useState('');
  return <><PageTitle title="Settings">Manage your profile, preferences, and watched packages.</PageTitle>
    <div className="two-columns"><Panel title="Account preferences"><form className="form-block" onSubmit={async event => {
      event.preventDefault(); setMessage('');
      try {
        const updated = await api<User>('/auth/me', { method: 'PATCH', body: JSON.stringify({ theme, notifications }) });
        update(updated); setMessage('Preferences saved.');
      } catch (error) { setMessage((error as Error).message); }
    }}>
      <label>Email<input value={user.email} readOnly /></label><label>Role<input value={human(user.role)} readOnly /></label>
      <label>Theme<select value={theme} onChange={event => setTheme(event.target.value)}><option value="dark">Dark</option>
        <option value="light">Light</option><option value="system">System</option></select></label>
      <label className="checkbox-label"><input type="checkbox" checked={notifications} onChange={event => setNotifications(event.target.checked)} /> Show alert shortcut</label>
      <button className="primary">Save preferences</button>{message && <p role="status">{message}</p>}
    </form></Panel><Panel title="Watched packages"><State loading={!watch.data} error={watch.error} empty={watch.data?.length === 0 && 'Star a package in the explorer to add it here.'}>
      <div className="key-values">{watch.data?.map(row => <div key={row.id}><Link to={'/packages/' + row.package_id}>{row.name}</Link>
        <button className="secondary" onClick={async () => {
          try { await api('/watchlists/' + row.id, { method: 'DELETE' }); watch.refresh(); }
          catch (error) { setMessage((error as Error).message); }
        }}>Remove</button></div>)}</div>
    </State></Panel></div>
  </>;
}

type Run = { id: string; source: string; mode: string; status: string; date: string; counts: Record<string, number>; seconds: number; storage_bytes: number };

function HealthPage() {
  const status = useApi<System>('/system/status', 5000);
  const runs = useApi<Run[]>('/system/data-freshness', 10000);
  return <><PageTitle title="System health">Monitor source observations, service heartbeats, and ingestion history.</PageTitle>
    <div className="two-columns"><Panel title="Service status"><State loading={!status.data} error={status.error}>
      <div className="key-values"><div><span>Operational database</span><strong>{status.data?.database}</strong></div>
        <div><span>Worker</span><Pill level={status.data?.worker === 'healthy' ? 'low' : 'high'}>{human(status.data?.worker || 'unknown')}</Pill></div>
        <div><span>Last worker heartbeat</span><strong>{age(status.data?.worker_last_seen)}</strong></div>
        <div><span>AI provider</span><strong>{status.data?.provider || 'Unconfigured'}</strong></div>
        <div><span>Last streaming heartbeat</span><strong>{date(status.data?.streaming)}</strong></div>
        <div><span>Latest model run</span><strong>{status.data?.model_version || 'No model recorded'}</strong></div>
      </div></State></Panel><Panel title="Source coverage" subtitle="Status across the 500 most recently observed packages">
      <State loading={!status.data} error={status.error}><div className="key-values">{Object.entries(status.data?.sources || {}).map(([source, values]) =>
        <div key={source}><span>{human(source)}</span><strong>{Object.entries(values).map(([key, count]) => count + ' ' + key.replaceAll('_', ' ')).join(' · ') || 'Awaiting ingestion'}</strong></div>)}</div></State>
    </Panel></div>
    <Panel title="Ingestion history"><State loading={!runs.data} error={runs.error} empty={runs.data?.length === 0 && 'No collection jobs recorded.'}>
      <div className="table-wrap"><table><thead><tr><th>Started</th><th>Source</th><th>Mode</th><th>Status</th><th>Packages / observations</th><th>Data stored</th><th>Elapsed</th></tr></thead>
        <tbody>{runs.data?.map(row => <tr key={row.id}><td>{date(row.date)}</td><td>{row.source}</td><td>{human(row.mode)}</td>
          <td><Pill level={row.status} /></td><td>{row.counts.packages ?? row.counts.observations ?? 0}</td><td>{(row.storage_bytes / 1024 ** 2).toFixed(2)} MiB</td><td>{row.seconds}s</td></tr>)}</tbody></table></div>
    </State></Panel></>;
}

function Shell({ user, update }: { user: User; update: (user: User | null) => void }) {
  const [expanded, setExpanded] = useState(false);
  const [message, setMessage] = useState('');
  const preference = user.preferences.theme || 'dark';
  const location = useLocation();
  const current = [...workspace, ...operations, { to: '/assistant', label: 'Intelligence assistant' }]
    .find(route => route.to === '/' ? location.pathname === '/' : location.pathname.startsWith(route.to));
  useEffect(() => {
    const media = matchMedia('(prefers-color-scheme: light)');
    const sync = () => { document.documentElement.dataset.theme = preference === 'system' ? (media.matches ? 'light' : 'dark') : preference; };
    sync(); media.addEventListener('change', sync);
    return () => media.removeEventListener('change', sync);
  }, [preference]);
  const nav = (items: typeof workspace) => items.map(({ to, label, Icon }) =>
    <NavLink end={to === '/'} key={to} to={to} onClick={() => setExpanded(false)}><Icon size={17} /><span>{label}</span></NavLink>);
  return <div className="app-shell">
    <a className="skip" href="#main-content">Skip to content</a>
    {expanded && <button className="scrim" aria-label="Close navigation" onClick={() => setExpanded(false)} />}
    <aside className={'sidebar' + (expanded ? ' expanded' : '')}>
      <Link to="/" onClick={() => setExpanded(false)} aria-label="OSS Sentinel home"><Brand /></Link>
      <nav aria-label="Primary navigation"><div className="nav-group"><div>Workspace</div>{nav(workspace)}</div>
        <div className="nav-group"><div>Intelligence</div>{nav([{ to: '/assistant', label: 'AI assistant', Icon: Sparkles }])}</div>
        <div className="nav-group"><div>Operations</div>{nav(operations)}</div>
      </nav>
      <div className="sidebar-foot"><a className="docs-link" href={apiOrigin + '/docs'} target="_blank" rel="noreferrer"><CircleHelp size={17} /> API documentation</a>
        <div className="account"><span className="avatar">{user.email[0].toUpperCase()}</span><div><b>{user.email}</b><small>{human(user.role)}</small></div>
          <button className="icon-button" aria-label="Sign out" onClick={async () => {
            try { await logout(); update(null); }
            catch (error) { setMessage((error as Error).message); }
          }}><LogOut size={17} /></button></div></div>
    </aside>
    <div className="main-shell"><header className="topbar">
      <button className="menu-toggle icon-button" aria-label={expanded ? 'Close navigation' : 'Open navigation'} onClick={() => setExpanded(!expanded)}>{expanded ? <X size={20} /> : <Menu size={20} />}</button>
      <div className="breadcrumb"><Command size={15} /><span>Workspace</span><span>/</span><strong>{current?.label || 'Overview'}</strong></div>
      {user.preferences.notifications !== false && <Link to="/alerts" className="icon-button" aria-label="Open alerts"><Bell size={18} /></Link>}
    </header><main id="main-content" tabIndex={-1} className="main-content">
      {message && <p className="error" role="alert">{message}</p>}
      <Routes><Route path="/" element={<Dashboard />} /><Route path="/packages" element={<Explorer />} />
        <Route path="/packages/:id" element={<PackageDetails user={user} />} /><Route path="/analytics" element={<Analytics />} />
        <Route path="/assistant" element={<Assistant user={user} />} /><Route path="/investigations" element={<Investigations user={user} />} />
        <Route path="/investigations/:id" element={<Investigations user={user} />} /><Route path="/scanner" element={<Scanner />} />
        <Route path="/alerts" element={<Alerts user={user} />} /><Route path="/health" element={<HealthPage />} />
        <Route path="/settings" element={<SettingsPage user={user} update={update} />} /><Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </main></div>
  </div>;
}

function App() {
  const [user, setUser] = useState<User | null | undefined>(undefined);
  useEffect(() => {
    let active = true;
    const expired = () => { setTokens(null); setUser(null); };
    window.addEventListener('sentinel:logout', expired);
    if (sessionStorage.getItem('sentinel.refresh')) api<User>('/auth/me').then(value => { if (active) setUser(value); })
      .catch(() => { if (active) setUser(null); });
    else setUser(null);
    return () => { active = false; window.removeEventListener('sentinel:logout', expired); };
  }, []);
  if (user === undefined) return <main className="login"><div role="status">Loading your workspace…</div></main>;
  return user ? <Shell user={user} update={setUser} /> : <Login onLogin={setUser} />;
}

createRoot(document.getElementById('root')!).render(<BrowserRouter><App /></BrowserRouter>);
