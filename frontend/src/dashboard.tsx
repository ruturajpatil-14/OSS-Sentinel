import { Activity, AlertTriangle, ArrowUpRight, Box, Bug, ClipboardList, Database, Radio, ShieldCheck } from 'lucide-react';
import { Area, AreaChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { Alert, Overview, Package, System } from './api';
import { useApi } from './api';
import { age, colors, Empty, human, More, number, PackageTable, PageTitle, Panel, Pill, State } from './ui';

type Distribution = { level: string; count: number };
type ActivityRow = { date: string; releases: number };
type Trend = { date: string; average_score: number; assessments: number };

export function Chart({ rows, keyName, label, color = '#48d6ac' }: {
  rows: { date: string }[]; keyName: string; label: string; color?: string;
}) {
  if (!rows.length) return <Empty title="Awaiting observations">Recorded data will appear here after ingestion.</Empty>;
  return <div className="chart" role="img" aria-label={label}>
    <ResponsiveContainer width="100%" height={218} minWidth={0} initialDimension={{ width: 540, height: 218 }}>
      <AreaChart data={rows} margin={{ top: 12, right: 15, left: -20, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke="var(--line)" strokeDasharray="3 5" />
        <XAxis dataKey="date" tickFormatter={value => new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', timeZone: 'UTC' }).format(new Date(value))}
          tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: 'var(--muted)' }} minTickGap={23} />
        <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: 'var(--muted)' }} />
        <Tooltip contentStyle={{ background: 'var(--panel)', border: '1px solid var(--line)', color: 'var(--text)' }} />
        <Area type="monotone" name={label} dataKey={keyName} stroke={color} fill={color} fillOpacity={0.13}
          strokeWidth={2.3} isAnimationActive={false} dot={{ fill: color, r: rows.length === 1 ? 5 : 3 }} />
      </AreaChart>
    </ResponsiveContainer>
  </div>;
}

export function DistributionChart({ rows }: { rows: Distribution[] }) {
  const total = rows.reduce((sum, row) => sum + row.count, 0);
  if (!total) return <Empty title="No assessments yet" />;
  const ordered = ['critical', 'high', 'moderate', 'low', 'unscored']
    .map(level => rows.find(row => row.level === level)).filter((row): row is Distribution => Boolean(row));
  return <div className="distribution">
    <div className="doughnut" role="img" aria-label="Distribution of assessed package risk">
      <PieChart width={158} height={158}><Pie data={ordered.filter(row => row.count)} nameKey="level" dataKey="count"
        cx="50%" cy="50%" innerRadius={55} outerRadius={72} stroke="var(--panel)" strokeWidth={2} isAnimationActive={false}>
        {ordered.filter(row => row.count).map(row => <Cell key={row.level} fill={colors[row.level]} />)}
      </Pie></PieChart><div><strong>{number(total)}</strong><span>Packages</span></div>
    </div>
    <ul className="distribution-key">{ordered.map(row => <li key={row.level}>
      <span><i style={{ background: colors[row.level] }} />{human(row.level)}</span><strong>{number(row.count)}</strong>
    </li>)}</ul>
  </div>;
}

export function Dashboard() {
  const overview = useApi<Overview>('/analytics/overview', 12000);
  const distribution = useApi<Distribution[]>('/analytics/risk-distribution', 12000);
  const activity = useApi<ActivityRow[]>('/analytics/activity');
  const top = useApi<Package[]>('/risk/top-packages?limit=6', 12000);
  const alerts = useApi<Alert[]>('/alerts?limit=4', 12000);
  const system = useApi<System>('/system/status', 12000);
  const ecosystems = useApi<{ ecosystem: string; count: number }[]>('/analytics/ecosystems');
  const data = overview.data;
  const metrics = [
    { name: 'Monitored packages', value: data?.packages, icon: Box, color: 'teal', to: '/packages', hint: 'Across connected registries' },
    { name: 'High-risk packages', value: data?.high_risk, icon: AlertTriangle, color: 'amber', to: '/packages?level=priority', hint: 'High and critical priority' },
    { name: 'Known vulnerabilities', value: data?.known_vulnerabilities, icon: Bug, color: 'pink', to: '/packages', hint: 'Matched advisory groups' },
    { name: 'Active investigations', value: data?.active_investigations, icon: ClipboardList, color: 'blue', to: '/investigations', hint: 'In queue or awaiting review' },
  ];
  return <>
    <PageTitle title="Overview" action={<div className="freshness"><span className="state-dot" />Updated {age(data?.data_freshness)}</div>}>
      Monitor package activity, advisory exposure, and open investigations.
    </PageTitle>
    {Boolean(data?.modes.fixture) && <div className="data-banner"><Database size={16} />
      <span>{number(data!.modes.fixture)} demo fixture packages{data?.modes.public ? ' alongside public observations' : ''}. Fixture findings are synthetic.</span></div>}
    <State error={overview.error} loading={!data}>
      <div className="metrics">{metrics.map(metric => <article className="metric" key={metric.name}>
        <div className="between"><span className={'metric-icon ' + metric.color}><metric.icon size={19} /></span>
          <More to={metric.to}><span className="sr-only">View {metric.name.toLowerCase()}</span></More></div>
        <div className="metric-label">{metric.name}</div><strong>{number(metric.value || 0)}</strong><p>{metric.hint}</p>
      </article>)}</div>
    </State>
    <div className="chart-grid">
      <Panel title="Release activity" subtitle="Observed package releases by date" action={<More to="/analytics">Analytics</More>}>
        <State error={activity.error} loading={!activity.data}><Chart rows={activity.data || []} keyName="releases" label="Releases" /></State>
      </Panel>
      <Panel title="Risk distribution" subtitle="Latest package assessments">
        <State error={distribution.error} loading={!distribution.data}><DistributionChart rows={distribution.data || []} /></State>
      </Panel>
    </div>
    <div className="content-grid">
      <Panel title="Priority packages" subtitle="Packages ranked by current risk score" action={<More to="/packages">Explore packages</More>}>
        <State error={top.error} loading={!top.data} empty={top.data?.length === 0 && 'Ingest packages to populate the explorer.'}>
          <PackageTable items={top.data || []} />
        </State>
      </Panel>
      <Panel title="Recent alerts" action={<More to="/alerts">View all</More>}>
        <State error={alerts.error} loading={!alerts.data} empty={alerts.data?.length === 0 && 'New scoring alerts appear here.'}>
          <div className="alert-list">{alerts.data?.map(alert => <div key={alert.id}>
            <Pill level={alert.severity} /><strong>{alert.title}</strong><span>{age(alert.created_at)}</span>
          </div>)}</div>
        </State>
      </Panel>
    </div>
    <div className="chart-grid">
      <Panel title="Ecosystem coverage" subtitle="Tracked packages by registry">
        <State error={ecosystems.error} loading={!ecosystems.data} empty={ecosystems.data?.length === 0 && 'No registry observations yet.'}>
          <div className="key-values">{ecosystems.data?.map(row => <div key={row.ecosystem}><span>{row.ecosystem}</span><strong>{number(row.count)}</strong></div>)}</div>
        </State>
      </Panel>
      <Panel title="System health" action={<More to="/health">Details</More>}>
        <State error={system.error} loading={!system.data}>
          <div className="key-values"><div><span><Database size={15} /> Database</span><strong>{system.data?.database}</strong></div>
            <div><span><Activity size={15} /> Background worker</span><Pill level={system.data?.worker === 'healthy' ? 'low' : 'high'}>{human(system.data?.worker || 'unknown')}</Pill></div>
            <div><span><Radio size={15} /> Streaming</span><strong>{system.data?.streaming ? age(system.data.streaming) : 'No heartbeat'}</strong></div>
            <div><span><ShieldCheck size={15} /> AI provider</span><strong>{human(system.data?.provider_status || 'unknown')}</strong></div>
          </div>
        </State>
      </Panel>
    </div>
  </>;
}

export function Analytics() {
  const risk = useApi<Trend[]>('/risk/trends');
  const releases = useApi<ActivityRow[]>('/analytics/activity');
  const model = useApi<{ models: { id: string; name: string; status: string; metrics: Record<string, number> }[]; false_positive_reviews: number }>('/analytics/model-performance');
  const distribution = useApi<Distribution[]>('/analytics/risk-distribution');
  return <>
    <PageTitle title="Analytics">Review risk history, package activity, and model results.</PageTitle>
    <div className="chart-grid"><Panel title="Risk over time" subtitle="Mean score by assessment date">
      <State error={risk.error} loading={!risk.data}><Chart rows={risk.data || []} keyName="average_score" label="Average score" color="#79a9fd" /></State>
    </Panel><Panel title="Risk distribution"><State error={distribution.error} loading={!distribution.data}>
      <DistributionChart rows={distribution.data || []} />
    </State></Panel></div>
    <Panel title="Release activity"><State error={releases.error} loading={!releases.data}>
      <Chart rows={releases.data || []} keyName="releases" label="Releases" />
    </State></Panel>
    <Panel title="Model evaluation" action={<span className="muted">{model.data?.false_positive_reviews ?? '—'} false-positive reviews</span>}>
      <State error={model.error} loading={!model.data} empty={model.data?.models.length === 0 && 'Train on Gold features to record an experiment.'}>
        <div className="list-stack">{model.data?.models.map(run => <article key={run.id} className="citation"><div className="between"><strong>{run.name}</strong><span>{human(run.status)}</span></div>
          <p className="mono">{run.id}</p><p>{Object.entries(run.metrics).map(([key, value]) => human(key) + ' ' + value).join(' · ')}</p></article>)}</div>
      </State>
    </Panel>
  </>;
}
