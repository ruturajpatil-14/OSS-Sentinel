import { ArrowLeft, ArrowUpRight, Check, FileUp, Search, Send, Sparkles } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { api, apiResponse, useApi, useEventStream } from './api';
import type { Alert, Citation, Investigation, Package, Page, User } from './api';
import { age, CitationList, date, Empty, human, PageTitle, Panel, Pill, State } from './ui';

type Claim = { text: string; evidence_id: string };
type Answer = { mode: string; claims: Claim[]; citations: Citation[]; package?: string; assessment?: { value: number; level: string; coverage: number } };
type Conversation = { text: string; answer: Answer };

export function Assistant({ user }: { user: User }) {
  const [params, setParams] = useSearchParams();
  const [question, setQuestion] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const conversationKey = 'sentinel.conversation.' + user.id;
  const [history, setHistory] = useState<Conversation[]>(() => {
    try { return JSON.parse(sessionStorage.getItem(conversationKey) || '[]'); }
    catch { return []; }
  });
  useEffect(() => { sessionStorage.setItem(conversationKey, JSON.stringify(history.slice(-20))); }, [history, conversationKey]);
  const packages = useApi<Page<Package>>('/packages?size=100');
  const packageId = params.get('package') || '';
  const ask = async (text: string) => {
    if (busy || text.trim().length < 2) return;
    setBusy(true); setError('');
    try {
      const answer = await api<Answer>('/ai/ask', { method: 'POST', body: JSON.stringify({ question: text, package_id: packageId || undefined }) });
      setHistory(previous => [...previous, { text, answer }]);
      setQuestion('');
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  };
  return <><PageTitle title="Intelligence assistant">Query collected evidence and review the sources behind each answer.</PageTitle>
    <Panel title="Evidence conversation" action={<button className="secondary" onClick={() => setHistory([])} disabled={!history.length || busy}>Clear conversation</button>}>
      <div className="assistant"><label>Package context<select value={packageId} onChange={event => setParams(event.target.value ? { package: event.target.value } : {})}>
        <option value="">All monitored packages</option>{packages.data?.items.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>
      {!history.length && <div className="assistant-intro"><Sparkles size={26} /><h3>What would you like to investigate?</h3>
        <div className="chips">{['Show vulnerability advisory evidence', 'What does the registry say?', 'Show repository commit activity'].map(text =>
          <button key={text} className="secondary" disabled={busy} onClick={() => void ask(text)}>{text}</button>)}</div></div>}
      <div className="conversation" aria-live="polite">{history.map(({ text, answer }, index) => <article className="exchange" key={index}>
        <div className="question">{text}</div><div className="answer"><div className="between"><strong>{answer.package || 'Evidence search'}</strong><span className="muted">{human(answer.mode)}</span></div>
          {answer.assessment && <p><Pill level={answer.assessment.level} /> Score {answer.assessment.value} / 100 · {Math.round(answer.assessment.coverage * 100)}% coverage</p>}
          {answer.claims.length === 0 ? <p>There was insufficient evidence to answer this question.</p> : <ul>{answer.claims.map((claim, claimIndex) => {
            const source = answer.citations.find(row => row.id === claim.evidence_id);
            return <li key={claimIndex}>{claim.text} {source?.url.startsWith('https://') && <a href={source.url} target="_blank" rel="noreferrer" title={source.title}><ArrowUpRight size={14} /><span className="sr-only">{source.title}</span></a>}</li>;
          })}</ul>}
          {answer.citations.length > 0 && <details><summary>Sources ({answer.citations.length})</summary><CitationList items={answer.citations} /></details>}
        </div></article>)}</div>
      {error && <p className="error" role="alert">{error}</p>}
      <form className="composer" onSubmit={event => { event.preventDefault(); void ask(question.trim()); }}>
        <label className="sr-only" htmlFor="question">Ask a question</label><input id="question" value={question} maxLength={800} onChange={event => setQuestion(event.target.value)} placeholder="Ask a question about a package…" />
        <button className="primary" disabled={busy || question.trim().length < 2}><Send size={16} />{busy ? 'Searching…' : 'Ask'}</button>
      </form></div>
    </Panel></>;
}

type Step = { name: string; summary: string; date: string };
type Report = { version: string; mode: string; findings: Claim[]; citations: Citation[]; missing_sources: string[]; next_steps: string[] };
type Review = { decision: string; notes: string; date: string; false_positive: boolean };

export function Investigations({ user }: { user: User }) {
  const { id } = useParams();
  const items = useApi<Investigation[]>('/investigations', 14000);
  useEventStream('/investigation-stream', items.refresh);
  return <><PageTitle title="Investigation center">Follow evidence collection and review package reports.</PageTitle>
    {id ? <InvestigationDetails key={id} id={id} user={user} /> : <Panel title="Investigation queue">
      <State loading={!items.data} error={items.error} empty={items.data?.length === 0 && 'Start an investigation from a package assessment.'}>
        <div className="table-wrap"><table><thead><tr><th>Package</th><th>Status</th><th>Last update</th></tr></thead><tbody>
          {items.data?.map(item => <tr key={item.id}><td><Link to={'/investigations/' + item.id}>{item.package_name}</Link></td><td><Pill level={item.status} /></td><td>{date(item.updated_at)}</td></tr>)}
        </tbody></table></div>
      </State>
    </Panel>}</>;
}

function InvestigationDetails({ id, user }: { id: string; user: User }) {
  const target = '/investigations/' + id;
  const item = useApi<Investigation>(target, 3000);
  const progress = useApi<Step[]>(target + '/steps', 3000);
  const content = useApi<{ report?: Report; reviews: Review[]; status: string }>(target + '/report', 3000);
  const [notes, setNotes] = useState('');
  const [falsePositive, setFalsePositive] = useState(false);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const submit = async (decision: string) => {
    setBusy(true); setMessage('');
    try {
      await api(target + (decision === 'cancel' ? '/cancel' : '/review'), {
        method: 'POST', body: JSON.stringify({ decision, notes, false_positive: falsePositive }),
      });
      setNotes(''); setFalsePositive(false); item.refresh(); progress.refresh(); content.refresh();
    } catch (error) { setMessage((error as Error).message); }
    finally { setBusy(false); }
  };
  const report = content.data?.report;
  return <><Link to="/investigations" className="back-link"><ArrowLeft size={16} /> Investigation queue</Link>
    <State loading={!item.data} error={item.error}>{item.data && <div className="two-columns">
      <Panel title={item.data.package_name} subtitle={'Started ' + date(item.data.created_at)} action={<Pill level={item.data.status} />}>
        <div className="list-stack">{progress.data?.map(step => <article className="citation" key={step.name}><strong><Check size={15} /> {step.summary}</strong>
          <p>{date(step.date)}</p></article>)}
          {progress.data?.length === 0 && <Empty title="Awaiting job execution" />}
          {user.role !== 'viewer' && ['queued', 'running'].includes(item.data.status) &&
            <button className="secondary" disabled={busy} onClick={() => void submit('cancel')}>Cancel investigation</button>}</div>
      </Panel>
      <Panel title="Investigation report" action={<Link className="more" to={'/packages/' + item.data.package_id}>View package <ArrowUpRight size={15} /></Link>}>
        <State loading={!content.data} error={content.error}>{report ? <div className="list-stack">
          <p>Version <b className="mono">{report.version}</b>{report.mode === 'fixture' ? ' · Synthetic fixture' : ''}</p>
          {report.missing_sources.length > 0 && <p className="muted">Missing sources · {report.missing_sources.join(', ')}</p>}
          {report.findings.length > 0 && <><h3>Findings</h3><ul>{report.findings.map((finding, index) => {
            const source = report.citations.find(citation => citation.id === finding.evidence_id);
            return <li key={index}>{finding.text}{source?.url.startsWith('https://') && <> <a href={source.url} target="_blank" rel="noreferrer">{source.title}</a></>}</li>;
          })}</ul></>}
          <CitationList items={report.citations} />
          <ul>{report.next_steps.map(step => <li key={step}>{step}</li>)}</ul>
        </div> : <Empty title="Report pending" />}</State>
        {item.data.status === 'review' && user.role !== 'viewer' && <div className="form-block">
          <label>Analyst notes<textarea value={notes} onChange={event => setNotes(event.target.value)} maxLength={2000} /></label>
          <label className="checkbox-label"><input type="checkbox" checked={falsePositive} onChange={event => setFalsePositive(event.target.checked)} /> Mark false positive</label>
          <div className="row-actions">
            <button className="primary" onClick={() => void submit('approve')} disabled={busy}>Approve</button>
            <button className="secondary" onClick={() => void submit('dismiss')} disabled={busy}>Dismiss</button>
            <button className="secondary" onClick={() => void submit('request_more')} disabled={busy}>Request more evidence</button>
          </div>
        </div>}
        {message && <p className="error" role="alert">{message}</p>}
        {content.data?.reviews.map((review, index) => <article className="citation" key={index}>
          <strong>{human(review.decision)} {review.false_positive && '· False positive'}</strong><p>{review.notes || date(review.date)}</p>
        </article>)}
      </Panel>
    </div>}</State></>;
}

type ScanStatus = { id: string; filename: string; status: string; date: string };
type Dependency = { name: string; version?: string; ecosystem: string; requested: string; relationship: string; advisory_status: string;
  advisory_source?: 'osv' | 'cache'; advisories?: string[]; package_id?: string; recommendation: string };
type ScanResults = { items: Dependency[]; summary: Record<string, number>; affected: number };
type CompareResult = { current: Dependency; candidate: Dependency; change?: { resolved: string[]; introduced: string[] } };
type AdvisoryLookupMode = 'auto' | 'opt_in' | 'cached';

function AdvisoryLookup({ mode, checked, onChange }: { mode: AdvisoryLookupMode; checked: boolean; onChange: (value: boolean) => void }) {
  if (mode === 'cached') return <p className="muted">Advisory checks use cached public data.</p>;
  return <label className="checkbox-label"><input type="checkbox" checked={checked} onChange={event => onChange(event.target.checked)} />
    <span>Check OSV using exact package names and versions</span></label>;
}

function ComparisonResult({ result }: { result: CompareResult }) {
  return <p role="status">{result.change ? 'Resolved ' + (result.change.resolved.join(', ') || 'none') + ' · Introduced ' + (result.change.introduced.join(', ') || 'none')
    : 'Advisory data is unavailable for one or both versions.'}</p>;
}

export function Scanner() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const id = params.get('scan');
  const [file, setFile] = useState<File>();
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [component, setComponent] = useState<number>();
  const [lookup, setLookup] = useState<boolean>();
  const capabilities = useApi<{ advisory_lookup: AdvisoryLookupMode }>('/scans/capabilities');
  const recent = useApi<{ items: ScanStatus[] }>('/scans?limit=10');
  const lookupMode = capabilities.data?.advisory_lookup ?? 'cached';
  const shouldLookup = lookupMode !== 'cached' && (lookup ?? lookupMode === 'auto');
  const scan = useApi<ScanStatus>(id ? '/scans/' + id : null, 2500);
  const result = useApi<ScanResults>(scan.data?.status === 'complete' ? '/scans/' + id + '/results' : null);
  const graph = useApi<{ coverage: string; reaches_application: boolean | null; application_path?: string[]; dependents: {
    ref: string; purl: string; distance: number;
  }[] }>(result.data && component !== undefined ? '/scans/' + id + '/impact?component=' + component : null);
  const selected = component === undefined ? undefined : result.data?.items[component];
  useEffect(() => setComponent(undefined), [id]);
  const refreshRecent = recent.refresh;
  useEffect(() => { if (scan.data?.status) refreshRecent(); }, [scan.data?.status, refreshRecent]);
  const chooseFile = (next: File | undefined) => { setFile(next); setLookup(undefined); };
  const downloadSbom = async () => {
    setError('');
    try {
      const response = await apiResponse('/scans/' + id + '/sbom');
      const url = URL.createObjectURL(await response.blob());
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = 'oss-sentinel.cdx.json';
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) { setError((error as Error).message); }
  };
  const submit = async () => {
    if (!file) return;
    setBusy(true); setError('');
    try {
      const initial = await api<{ id: string }>('/scans?advisory_lookup=' + shouldLookup, { method: 'POST', headers: {
        'Content-Type': 'application/octet-stream', 'X-Filename': file.name,
      }, body: file });
      setLookup(undefined);
      navigate('/scanner?scan=' + initial.id);
    } catch (error) { setError((error as Error).message); }
    finally { setBusy(false); }
  };
  return <><PageTitle title="Dependency scanner">Check a manifest for known exposure and review resolved package versions.</PageTitle>
    <Panel title="Upload a manifest" subtitle="package.json, package-lock.json, requirements.txt, pyproject.toml, poetry.lock, uv.lock, or a CycloneDX SBOM (.cdx.json or bom.json)">
      <div className="form-block"><label className={'dropzone' + (drag ? ' dragging' : '')}
        onDragOver={event => { event.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
        onDrop={event => { event.preventDefault(); setDrag(false); chooseFile(event.dataTransfer.files[0]); }}>
        <FileUp size={28} /><strong>{file?.name || 'Drop your manifest here or browse files'}</strong><span>UTF-8 text or JSON · Up to 1 MiB</span>
        <input type="file" aria-label="Manifest file" onChange={event => chooseFile(event.target.files?.[0])} />
      </label>
      <AdvisoryLookup mode={lookupMode} checked={shouldLookup} onChange={setLookup} />
      <button className="primary" disabled={!file || busy} onClick={() => void submit()}>{busy ? 'Submitting…' : 'Run scan'}</button>
      {error && <p className="error" role="alert">{error}</p>}</div>
    </Panel>
    {id && <Panel title={scan.data?.filename || 'Scan results'} action={scan.data && <Pill level={scan.data.status} />}>
      <State error={scan.error || result.error} loading={!scan.data}>{result.data ? <><div className="results-summary">
        <strong>{result.data.affected} affected</strong>{Object.entries(result.data.summary).map(([status, count]) => <span key={status}>{count} {status}</span>)}
        <button className="secondary" onClick={() => void downloadSbom()}>Download CycloneDX SBOM</button>
      </div><div className="table-wrap"><table><thead><tr><th>Dependency</th><th>Version</th><th>Relationship</th><th>Advisories</th><th>Defensive action</th></tr></thead>
        <tbody>{result.data.items.map((row, index) => <tr key={index}><td>{row.package_id ? <Link to={'/packages/' + row.package_id}>{row.name}</Link> : row.name}</td>
          <td className="mono">{row.version || row.requested || 'Unresolved'}</td><td>{row.relationship}</td>
          <td>{row.advisories?.length ? row.advisories.map(advisory => <a className="advisory-link" key={advisory} href={'https://osv.dev/vulnerability/' + encodeURIComponent(advisory)} target="_blank" rel="noreferrer">{advisory}</a>)
            : row.advisory_status === 'checked' ? 'None matched' : human(row.advisory_status)}
            {row.advisory_source && <div className="muted">{row.advisory_source === 'osv' ? 'OSV lookup' : 'Cached advisories'}</div>}</td><td>{row.recommendation}{' '}
              <button className="quiet" aria-expanded={component === index} onClick={() => setComponent(component === index ? undefined : index)}>Trace dependents</button>
            </td></tr>)}</tbody></table></div>
        {component !== undefined && selected && <div className="form-block"><h3>Dependents of {selected.name}</h3>
          <State error={graph.error} loading={!graph.data}>{graph.data?.coverage === 'inventory_only'
            ? <p>Upload an npm v2 or v3 lockfile or a CycloneDX SBOM with dependency references to trace paths.</p>
            : <><p>{graph.data?.reaches_application ? 'A resolved path reaches the application.' : 'No resolved path to the application was found.'}</p>
              {!!graph.data?.application_path?.length && <ol aria-label="Dependency path from the application"><li>Application</li>
                {graph.data.application_path.map((name, index) => <li key={index}>{name}</li>)}</ol>}
              {!!graph.data?.dependents.length && <ul>{graph.data.dependents.map(row =>
                <li key={row.ref}>{row.purl} · {row.distance} {row.distance === 1 ? 'edge' : 'edges'}</li>)}</ul>}</>}</State>
          {selected.version && <UpgradeComparison key={id + ':' + component} scanId={id} component={component} dependency={selected} mode={lookupMode} />}
        </div>}</>
        : <Empty title={scan.data?.status === 'failed' ? 'Scan failed' : 'Scan in progress'}>Jobs run in the background.</Empty>}</State>
    </Panel>}
    <Panel title="Recent scans">
      <State error={recent.error} loading={!recent.data} empty={recent.data?.items.length === 0 && 'Run a scan to see it here.'}>
        <div className="list-stack">{recent.data?.items.map(item => <div className="between" key={item.id}>
          <Link to={'/scanner?scan=' + item.id}>{item.filename}</Link>
          <span className="muted">{date(item.date)} · {human(item.status)}</span>
        </div>)}</div>
      </State>
    </Panel>
    <VersionComparison mode={lookupMode} />
  </>;
}

function VersionComparison({ mode }: { mode: AdvisoryLookupMode }) {
  const [result, setResult] = useState<CompareResult>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [lookup, setLookup] = useState<boolean>();
  const shouldLookup = mode !== 'cached' && (lookup ?? mode === 'auto');
  return <Panel title="Compare versions" subtitle="Look up the change in advisory exposure for two exact versions.">
    <form className="form-block" onSubmit={async event => {
      event.preventDefault(); setBusy(true); setResult(undefined); setError('');
      const form = new FormData(event.currentTarget);
      try { setResult(await api<CompareResult>('/scans/compare', { method: 'POST', body: JSON.stringify({ ...Object.fromEntries(form), advisory_lookup: shouldLookup }) })); }
      catch (error) { setError((error as Error).message); }
      finally { setBusy(false); setLookup(undefined); }
    }}><div className="comparison-fields"><label>Ecosystem<select name="ecosystem"><option>npm</option><option>PyPI</option></select></label>
      <label>Package name<input name="name" required /></label><label>Current version<input name="current" required /></label>
      <label>Candidate version<input name="candidate" required /></label></div>
      <AdvisoryLookup mode={mode} checked={shouldLookup} onChange={setLookup} />
      <button className="secondary" disabled={busy}><Search size={16} /> {busy ? 'Comparing…' : 'Compare versions'}</button>
      {error && <p className="error" role="alert">{error}</p>}
      {result && <ComparisonResult result={result} />}
    </form>
  </Panel>;
}

function UpgradeComparison({ scanId, component, dependency, mode }: { scanId: string; component: number; dependency: Dependency; mode: AdvisoryLookupMode }) {
  const [result, setResult] = useState<CompareResult>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [lookup, setLookup] = useState<boolean>();
  const shouldLookup = mode !== 'cached' && (lookup ?? mode === 'auto');
  return <form className="form-block" onSubmit={async event => {
    event.preventDefault(); setBusy(true); setResult(undefined); setError('');
    const candidate = new FormData(event.currentTarget).get('candidate');
    try { setResult(await api<CompareResult>('/scans/' + scanId + '/simulate-upgrade', {
      method: 'POST', body: JSON.stringify({ component, candidate, advisory_lookup: shouldLookup }),
    })); } catch (error) { setError((error as Error).message); }
    finally { setBusy(false); setLookup(undefined); }
  }}>
    <h3>Compare an upgrade for {dependency.name}</h3>
    <p className="muted">Current version {dependency.version}. The comparison uses the dependency paths in the uploaded manifest.</p>
    <label>Upgrade candidate version<input name="candidate" required maxLength={160} /></label>
    <AdvisoryLookup mode={mode} checked={shouldLookup} onChange={setLookup} />
    <button className="secondary" disabled={busy}>{busy ? 'Comparing…' : 'Simulate upgrade'}</button>
    {error && <p className="error" role="alert">{error}</p>}
    {result && <ComparisonResult result={result} />}
  </form>;
}

export function Alerts({ user }: { user: User }) {
  const [severity, setSeverity] = useState('');
  const [error, setError] = useState('');
  const list = useApi<Alert[]>('/alerts' + (severity ? '?severity=' + severity : ''), 14000);
  const investigations = useApi<Investigation[]>('/investigations', 14000);
  useEventStream('/alerts/stream', list.refresh);
  const acknowledge = async (id: string) => {
    setError('');
    try { await api('/alerts/' + id + '/acknowledge', { method: 'POST' }); list.refresh(); }
    catch (error) { setError((error as Error).message); }
  };
  return <><PageTitle title="Alerts center">Review new scoring alerts and related investigations.</PageTitle>
    <Panel title="Recent alerts" action={<select aria-label="Filter severity" value={severity} onChange={event => setSeverity(event.target.value)}>
      <option value="">All severities</option>{['critical', 'high', 'moderate', 'low'].map(level => <option value={level} key={level}>{human(level)}</option>)}</select>}>
      <State loading={!list.data} error={list.error || error} empty={list.data?.length === 0 && 'There are no alerts for this filter.'}>
        <div className="list-stack">{list.data?.map(row => {
          const investigation = investigations.data?.find(item => item.package_id === row.package_id);
          return <article className="citation alert-row" key={row.id}><div><Pill level={row.severity} /><h3>{row.title}</h3>
            <p>{age(row.created_at)} · <Link to={'/packages/' + row.package_id}>Package details</Link>
              {investigation && <> · <Link to={'/investigations/' + investigation.id}>Investigation</Link></>}</p></div>
          {row.acknowledged_at ? <span className="muted"><Check size={15} /> Acknowledged</span> :
            user.role !== 'viewer' && <button className="secondary" onClick={() => void acknowledge(row.id)}>Acknowledge</button>}</article>;
        })}</div>
      </State>
    </Panel></>;
}
