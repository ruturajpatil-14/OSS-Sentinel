import { ArrowDownRight, ArrowUpRight, Box, CircleAlert, ExternalLink, PackageSearch } from 'lucide-react';
import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import type { Citation, Package } from './api';

export const colors: Record<string, string> = { critical: '#f87181', high: '#f3a364', moderate: '#e3c86f', low: '#4fd5a7', unscored: '#74839c' };
export const human = (value: string) => value.replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
export const number = (value: number) => new Intl.NumberFormat().format(value);

export function date(value?: string) {
  if (!value) return 'Awaiting data';
  const parsed = new Date(/(?:Z|[+-]\d\d:\d\d)$/.test(value) ? value : value + 'Z');
  return Number.isFinite(parsed.getTime()) ? new Intl.DateTimeFormat(undefined, {
    month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
  }).format(parsed) : value;
}

export function age(value?: string) {
  if (!value) return 'Awaiting data';
  const parsed = new Date(/(?:Z|[+-]\d\d:\d\d)$/.test(value) ? value : value + 'Z');
  const minutes = (Date.now() - parsed.getTime()) / 60000;
  if (minutes < 1) return 'Just now';
  if (minutes < 60) return Math.floor(minutes) + ' min ago';
  if (minutes < 1440) return Math.floor(minutes / 60) + ' hr ago';
  return Math.floor(minutes / 1440) + ' days ago';
}

export function Pill({ level, children }: { level: string; children?: ReactNode }) {
  return <span className={'pill ' + level}><i />{children || human(level)}</span>;
}

export function Empty({ title = 'No records found', children }: { title?: string; children?: ReactNode }) {
  return <div className="empty"><PackageSearch size={24} /><strong>{title}</strong>{children && <p>{children}</p>}</div>;
}

export function State({ error, empty, loading, children }: { error?: string; empty?: ReactNode; loading?: boolean; children: ReactNode }) {
  if (error) return <div role="alert" className="error"><CircleAlert size={18} />{error}</div>;
  if (loading) return <div className="skeletons" role="status" aria-label="Loading"><i /><i /><i /></div>;
  if (empty) return <Empty>{empty}</Empty>;
  return children;
}

export function Panel({ title, subtitle, action, children, className = '' }: {
  title: string; subtitle?: string; action?: ReactNode; children: ReactNode; className?: string;
}) {
  return <section className={'panel ' + className}>
    <div className="panel-head"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</div>
    {children}
  </section>;
}

export function PageTitle({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="page-title"><div><h1>{title}</h1>{children && <p>{children}</p>}</div>{action}</div>;
}

export function More({ to, children }: { to: string; children: ReactNode }) {
  return <Link className="more" to={to}>{children}<ArrowUpRight size={15} /></Link>;
}

export function CitationList({ items }: { items: Citation[] }) {
  if (!items.length) return <Empty title="No cited evidence" />;
  return <div className="list-stack">{items.map(item =>
    <article className="citation" key={item.id}><div className="between">
      <a href={item.url.startsWith('https://') ? item.url : undefined} target="_blank" rel="noreferrer">{item.title} <ExternalLink size={13} /></a>
      <small>{human(item.kind)}</small>
    </div><p>{item.excerpt}</p></article>)}</div>;
}

export function PackageTable({ items, extra }: { items: Package[]; extra?: (item: Package) => ReactNode }) {
  return <div className="table-wrap"><table>
    <thead><tr><th>Package</th><th>Ecosystem</th><th>Version</th><th>Risk score</th><th>Risk level</th><th>Advisories</th>{extra && <th>Watch</th>}</tr></thead>
    <tbody>{items.map(p => <tr key={p.id}>
      <td><Link className="package-link" to={'/packages/' + p.id}><span className="package-icon"><Box size={17} /></span>
        <span><b>{p.name}</b>{p.mode === 'fixture' && <small>Fixture</small>}</span></Link></td>
      <td><span className="ecosystem">{p.ecosystem}</span></td><td className="mono">{p.version}</td>
      <td><span className="inline-score"><strong>{p.risk?.value ?? '—'}</strong>{p.risk && <span><i style={{ width: p.risk.value + '%', background: colors[p.risk.level] }} /></span>}</span></td>
      <td><Pill level={p.risk?.level || 'unscored'} /></td><td>{p.advisory_count || '0'}</td>
      {extra && <td>{extra(p)}</td>}
    </tr>)}</tbody>
  </table></div>;
}

export function DownLink({ to, children }: { to: string; children: ReactNode }) {
  return <Link className="secondary button" to={to}>{children}<ArrowDownRight size={15} /></Link>;
}
