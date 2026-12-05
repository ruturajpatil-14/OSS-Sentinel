import { ArrowLeft, Box, GitBranch, Search, ShieldCheck, Star } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { api, useApi } from './api';
import type { Citation, Investigation, Package, Page, Risk, User, Watch } from './api';
import { CitationList, date, Empty, human, PackageTable, PageTitle, Panel, Pill, State } from './ui';

export function Explorer() {
  const [params, setParams] = useSearchParams();
  const [query, setQuery] = useState(params.get('q') || '');
  const [selected, setSelected] = useState<string[]>([]);
  const [message, setMessage] = useState('');
  const watch = useApi<Watch[]>('/watchlists');
  const result = useApi<Page<Package>>('/packages?' + (params.size ? params + '&size=12' : 'size=12'));
  const data = result.data;
  const filters = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value); else next.delete(key);
    if (key !== 'page') next.delete('page');
    setParams(next);
  };
  const effectiveQuery = params.get('q') || '';
  useEffect(() => { setQuery(effectiveQuery); }, [effectiveQuery]);
  const toggle = async (item: Package) => {
    setMessage('');
    try {
      const existing = watch.data?.find(row => row.package_id === item.id);
      if (existing) await api('/watchlists/' + existing.id, { method: 'DELETE' });
      else await api('/watchlists', { method: 'POST', body: JSON.stringify({ package_id: item.id }) });
      watch.refresh();
    } catch (error) { setMessage((error as Error).message); }
  };
  return <>
    <PageTitle title="Package explorer">Find monitored dependencies and compare the evidence behind their assessments.</PageTitle>
    <Panel title="Monitored packages" action={<span className="muted">{data?.total ?? '—'} results</span>}>
      <div className="filters"><form onSubmit={event => { event.preventDefault(); filters('q', query.trim()); }}>
        <label className="search"><Search size={17} /><input aria-label="Search packages" value={query} onChange={event => setQuery(event.target.value)} placeholder="Search packages" /><button className="secondary">Search</button></label>
      </form><label className="sr-only" htmlFor="ecosystem">Ecosystem</label>
        <select id="ecosystem" value={params.get('ecosystem') || ''} onChange={e => filters('ecosystem', e.target.value)}><option value="">All ecosystems</option><option>npm</option><option>PyPI</option></select>
        <label className="sr-only" htmlFor="risk-level">Risk level</label>
        <select id="risk-level" value={params.get('level') || ''} onChange={e => filters('level', e.target.value)}><option value="">All risk levels</option><option value="priority">High and critical</option>
          {['critical', 'high', 'moderate', 'low'].map(level => <option key={level} value={level}>{human(level)}</option>)}</select>
        <label className="sr-only" htmlFor="sort">Sort packages</label><select id="sort" value={params.get('sort') || 'risk'} onChange={e => filters('sort', e.target.value)}>
          <option value="risk">Sort by risk</option><option value="name">Sort by name</option><option value="observed">Sort by observation</option></select>
      </div>
      <State loading={!data} error={result.error || watch.error} empty={data?.total === 0 && 'Try a different query or reset the filters.'}>
        <PackageTable items={data?.items || []} extra={item => <div className="row-actions">
          <button className="icon-button" aria-label={'Watch ' + item.name} aria-pressed={watch.data?.some(value => value.package_id === item.id) || false}
            onClick={() => void toggle(item)}><Star size={17} fill={watch.data?.some(row => row.package_id === item.id) ? 'currentColor' : 'none'} /></button>
          <label className="compare"><input type="checkbox" aria-label={'Compare ' + item.name} checked={selected.includes(item.id)}
            disabled={selected.length === 2 && !selected.includes(item.id)}
            onChange={e => setSelected(values => e.target.checked ? [...values, item.id] : values.filter(value => value !== item.id))} /></label>
        </div>} />
      </State>
      {message && <p role="alert" className="error">{message}</p>}
      {data && <div className="pagination"><span>Page {data.page} of {Math.max(1, Math.ceil(data.total / data.size))}</span><div>
        <button className="secondary" disabled={data.page <= 1} onClick={() => filters('page', String(data.page - 1))}>Previous</button>
        <button className="secondary" disabled={data.page * data.size >= data.total} onClick={() => filters('page', String(data.page + 1))}>Next</button>
      </div></div>}
    </Panel>
    {selected.length > 0 && <Panel title="Selected for comparison" action={<button className="secondary" onClick={() => setSelected([])}>Clear selection</button>}>
      <div className="two-columns">{selected.map(id => <Comparison key={id} id={id} />)}</div>
    </Panel>}
  </>;
}

function Comparison({ id }: { id: string }) {
  const p = useApi<Package>('/packages/' + id);
  return <State loading={!p.data} error={p.error}>{p.data && <div className="comparison"><Link to={'/packages/' + id}>{p.data.name}</Link>
    <p>{p.data.version} · {p.data.ecosystem}</p><Pill level={p.data.risk?.level || 'unscored'} /> <b>{p.data.risk?.value ?? '—'} / 100</b>
    <p>{p.data.advisory_count} advisory groups</p></div>}</State>;
}

type Release = { version: string; published_at?: string; metadata: { deprecated?: boolean; dependency_count?: number } };
type Activity = { id: string; date: string; summary: string; url: string };
type DetailTab = 'Assessment' | 'Releases' | 'Activity' | 'Dependencies' | 'Advisories' | 'Evidence';

export function PackageDetails({ user }: { user: User }) {
  const { id } = useParams();
  const navigate = useNavigate();
  const target = id ? '/packages/' + id : null;
  const record = useApi<Package>(target);
  const history = useApi<Risk[]>(target ? target + '/risk-history' : null);
  const [tab, setTab] = useState<DetailTab>('Assessment');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const path = (segment: string, current: DetailTab) => target && tab === current ? target + segment : null;
  const releases = useApi<Release[]>(path('/versions', 'Releases'));
  const activity = useApi<Activity[]>(path('/activity', 'Activity'));
  const dependencies = useApi<Record<string, { spec: string; kind: string }>>(path('/dependencies', 'Dependencies'));
  const advisories = useApi<{ status: string; items: Citation[] }>(path('/vulnerabilities', 'Advisories'));
  const evidence = useApi<Citation[]>(path('/evidence', 'Evidence'));
  const data = record.data;
  const submit = async () => {
    setBusy(true); setMessage('');
    try {
      const created = await api<Investigation>('/investigations', { method: 'POST', body: JSON.stringify({ package_id: id }) });
      navigate('/investigations/' + created.id);
    } catch (error) { setMessage((error as Error).message); }
    finally { setBusy(false); }
  };
  return <><Link to="/packages" className="back-link"><ArrowLeft size={16} /> Package explorer</Link>
    <State error={record.error} loading={!data}>{data && <>
      <PageTitle title={data.name} action={<div className="row-actions"><Link to={'/assistant?package=' + data.id} className="secondary button">Ask assistant</Link>
        {user.role !== 'viewer' && <button className="primary" onClick={() => void submit()} disabled={busy}>{busy ? 'Starting…' : 'Start investigation'}</button>}</div>}>
        {data.description || 'Package metadata from the registry.'}
      </PageTitle>
      <div className="meta-strip"><span className="ecosystem">{data.ecosystem}</span><span className="mono"><Box size={15} /> {data.version}</span>
        {data.mode === 'fixture' && <Pill level="moderate">Synthetic fixture</Pill>}
        {data.repository && <a href={data.repository} target="_blank" rel="noreferrer"><GitBranch size={15} /> Repository</a>}
        <span>Observed {date(data.observed_at)}</span></div>
      {message && <p className="error" role="alert">{message}</p>}
      <div className="tabbar" aria-label="Package details">{(['Assessment', 'Releases', 'Activity', 'Dependencies', 'Advisories', 'Evidence'] as const).map(value =>
        <button key={value} aria-pressed={tab === value} onClick={() => setTab(value)}>{value}</button>)}</div>
      {tab === 'Assessment' && <div className="two-columns"><Panel title="Current assessment">
        {data.risk ? <><div className="score-detail"><ShieldCheck size={30} /><strong>{data.risk.value}<small> / 100</small></strong><Pill level={data.risk.level} /></div>
          <div className="key-values"><div><span>Data coverage</span><strong>{Math.round(data.risk.coverage * 100)}%</strong></div>
            {Object.entries(data.risk.dimensions).map(([key, value]) => <div key={key}><span>{human(key)}</span><strong>{value ?? 'Unavailable'}</strong></div>)}</div></> : <Empty title="No current score" />}
      </Panel><Panel title="Risk factors">{data.risk?.factors.length ? <div className="list-stack">{data.risk.factors.map(factor => <article className="citation" key={factor.feature}>
        <strong>{human(factor.feature)}</strong><p>{factor.description}</p></article>)}</div> : <Empty title="No active risk factors">Review source coverage before drawing conclusions.</Empty>}
        <div className="key-values"><div><span>Recorded assessments</span><strong>{history.data?.length ?? '—'}</strong></div>
          {Object.entries(data.source_status).map(([source, status]) => <div key={source}><span>{human(source)}</span><strong>{human(status)}</strong></div>)}</div>
      </Panel></div>}
      {tab === 'Releases' && <Panel title="Release history"><State loading={!releases.data} error={releases.error} empty={releases.data?.length === 0 && 'No release timestamps are available.'}>
        <div className="key-values">{releases.data?.map(row => <div key={row.version}><span className="mono">{row.version}</span>
          <span>{row.metadata.deprecated ? 'Deprecated · ' : ''}{date(row.published_at)}</span></div>)}</div></State></Panel>}
      {tab === 'Activity' && <Panel title="Repository activity"><State loading={!activity.data} error={activity.error} empty={activity.data?.length === 0 && 'No repository activity was collected.'}>
        <div className="list-stack">{activity.data?.map(row => <article className="citation" key={row.id}><a href={row.url} target="_blank" rel="noreferrer">{row.summary}</a><p>{date(row.date)}</p></article>)}</div></State></Panel>}
      {tab === 'Dependencies' && <Panel title="Declared dependencies"><State loading={!dependencies.data} error={dependencies.error} empty={dependencies.data && !Object.keys(dependencies.data).length && 'The registry lists no dependencies for this version.'}>
        <div className="key-values">{Object.entries(dependencies.data || {}).map(([name, row]) => <div key={name}><span>{name}</span><span className="mono">{row.spec} · {row.kind}</span></div>)}</div></State></Panel>}
      {tab === 'Advisories' && <Panel title="Matched advisories" subtitle={'Source status · ' + human(advisories.data?.status || 'pending')}>
        <State loading={!advisories.data} error={advisories.error}><CitationList items={advisories.data?.items || []} /></State></Panel>}
      {tab === 'Evidence' && <Panel title="Evidence timeline"><State loading={!evidence.data} error={evidence.error}><CitationList items={evidence.data || []} /></State></Panel>}
    </>}</State>
  </>;
}
