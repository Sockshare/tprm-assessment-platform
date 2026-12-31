import { useCallback, useEffect, useRef, useState } from 'react';
import { Plus, RefreshCw } from 'lucide-react';
import {
  errorText, LEVELS, ws, type Framework, type ModuleSchema, type Navigate, type Options, type RiskDashboardData, type Summary, type Target, type WorkspaceRecord,
} from './client';
import CreateRecord from './CreateRecord';
import { lower, MODULE_PREFIX, show, sourceTarget } from './format';
import RecordDrawer from './RecordDrawer';
import RiskDashboard, { type HeatCell } from './RiskDashboard';
import { BarList, ComplianceBadges, DeadlineList, Drawer, DueBadge, Kpi, RiskBadge, RiskPair } from './ui';
import './workspace.css';

interface Props {
  module: string;
  title: string;
  description?: string;
  focus: Target | null;
  onNavigate: Navigate;
  onCloseRecord: () => void;
}

const NO_FILTERS = { q: '', type: '', status: '', risk: '', framework: '', source_module: '' };

export default function ModuleWorkspace({ module, title, description, focus, onNavigate, onCloseRecord }: Props) {
  const [schema, setSchema] = useState<ModuleSchema | null>(null);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [riskData, setRiskData] = useState<RiskDashboardData | null>(null);
  const [records, setRecords] = useState<WorkspaceRecord[] | null>(null);
  const [options, setOptions] = useState<Options | null>(null);
  const [frameworks, setFrameworks] = useState<Framework[]>([]);
  const [filters, setFilters] = useState(NO_FILTERS);
  const [cell, setCell] = useState<HeatCell | null>(null);
  const [creating, setCreating] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isRisk = module === 'risk';
  const [listFailed, setListFailed] = useState(false);
  const listRequest = useRef<AbortController | null>(null);

  const loadList = useCallback(async () => {
    listRequest.current?.abort();
    const abort = new AbortController();
    listRequest.current = abort;
    const { type, ...rest } = filters;
    try {
      const { records: rows } = await ws.records(module, { ...rest, record_type: type }, abort.signal);
      if (!abort.signal.aborted) { setRecords(rows); setListFailed(false); }
    } catch (e) {
      if (!abort.signal.aborted) { setListFailed(true); setError(errorText(e)); }
    }
  }, [module, filters]);

  const loadDashboard = useCallback(() => {
    Promise.all([ws.summary(module), ws.options(), isRisk ? ws.riskDashboard() : null])
      .then(([s, o, r]) => { setSummary(s); setOptions(o); setRiskData(r); })
      .catch((e) => setError(errorText(e)));
  }, [module, isRisk]);

  const loadSchema = useCallback(() => {
    Promise.all([ws.schema(module), ws.frameworks()]).then(([s, f]) => { setSchema(s); setFrameworks(f.frameworks); }).catch((e) => setError(errorText(e)));
  }, [module]);
  useEffect(loadSchema, [loadSchema]);
  useEffect(loadDashboard, [loadDashboard]);
  useEffect(() => {
    const timer = window.setTimeout(loadList, 150); // wait for a pause in typing
    return () => window.clearTimeout(timer);
  }, [loadList]);

  const refresh = () => { setError(null); loadDashboard(); loadList(); };
  const toggle = (key: keyof typeof NO_FILTERS, value: string) => setFilters((f) => ({ ...f, [key]: f[key] === value ? '' : value }));
  const setStatus = async (r: WorkspaceRecord, field: string, value: string) => {
    try {
      await ws.patch(r.record_type, r.id, { [field]: value });
      refresh();
    } catch (e) {
      setError(errorText(e));
    }
  };

  if (!schema) return <div className="ws-page"><div className="main-content">{error ? <div className="alert-banner" role="alert">{error} <button type="button" className="btn btn-sm" onClick={() => { loadSchema(); refresh(); }}>Try again</button></div> : <div className="muted">Loading…</div>}</div></div>;

  const topTypes = schema.types.filter((t) => !t.parent);
  const typeOf = (key: string) => schema.types.find((t) => t.key === key);
  const createSchema = creating ? typeOf(creating) : undefined;
  const shownTypes = filters.type ? topTypes.filter((t) => t.key === filters.type) : topTypes;
  const statuses = [...new Set(shownTypes.flatMap((t) => t.statuses))];
  const columns = shownTypes.length === 1 ? shownTypes[0].columns : [];
  const visible = (records ?? []).filter((r) => !cell || (r.is_open && r.status !== 'Accepted' && r.data.severity === cell.impact && r.data.likelihood === cell.likelihood));
  const filtered = !!cell || Object.values(filters).some(Boolean);
  const k = summary?.kpis;
  const open = (r: { module?: string; record_type: string; id: number }) => onNavigate({ module: r.module ?? module, recordType: r.record_type, recordId: r.id });

  return (
    <div className="ws-page">
      <main className="main-content">
        <div className="ws-head">
          <div><h1>{title}</h1>{description && <div className="muted">{description}</div>}</div>
          <div className="ws-inline">
            {isRisk && <button type="button" className="btn" disabled={syncing} onClick={async () => { setSyncing(true); try { await ws.syncRisks(); refresh(); } catch (e) { setError(errorText(e)); } finally { setSyncing(false); } }}><RefreshCw size={14} /> {syncing ? 'Syncing…' : 'Sync all modules'}</button>}
            {!isRisk && <button type="button" className="btn" onClick={refresh}><RefreshCw size={14} /> Refresh</button>}
            {topTypes.map((t) => <button key={t.key} type="button" className="btn btn-primary" onClick={() => setCreating(t.key)}><Plus size={14} /> New {lower(t.label)}</button>)}
          </div>
        </div>
        {error && <div className="alert-banner" role="alert">{error} <button type="button" className="btn btn-sm" onClick={() => setError(null)}>Dismiss</button></div>}

        {!error && !(isRisk ? riskData : summary) && <div className="card muted">Loading summary…</div>}
        {isRisk && riskData && (
          <RiskDashboard data={riskData} cell={cell} onCell={setCell} sourceModule={filters.source_module} framework={filters.framework} risk={filters.risk}
            onModule={(v) => toggle('source_module', v)} onFramework={(v) => toggle('framework', v)} onRisk={(v) => toggle('risk', v)} onNavigate={onNavigate} />
        )}
        {!isRisk && summary && k && (
          <>
            <div className="ws-kpis">
              <Kpi label="Total items" value={k.total} hint={`${k.evidence_files} evidence files`} />
              <Kpi label="Open / in review" value={k.open} />
              <Kpi label="High / Critical" value={k.high_critical} hint="Open, by residual risk" tone={k.high_critical ? 'critical' : 'low'} />
              <Kpi label="Overdue / due in 90 days" value={`${k.overdue} / ${k.due_90d}`} tone={k.overdue ? 'critical' : k.due_90d ? 'medium' : 'low'} />
              <Kpi label="Compliance coverage" value={k.coverage_pct == null ? '—' : `${k.coverage_pct}%`} hint={`${k.mapped} of ${k.total} mapped to a framework`} />
            </div>
            {summary.signals.length > 0 && <div className="ws-signals">{summary.signals.map((s) => <span key={s.label} className="ws-signal">{s.label} <strong>{s.value}</strong></span>)}</div>}
            <div className="ws-grid-3">
              <section className="card"><h3 className="card-title">Open by residual risk</h3>
                <BarList empty="Nothing open." selected={filters.risk} onSelect={(v) => toggle('risk', v)} bars={LEVELS.map((l) => ({ key: l, name: l, label: <RiskBadge level={l} />, value: summary.by_residual[l] }))} /></section>
              <section className="card"><h3 className="card-title">Records by framework</h3>
                <BarList empty="No records are mapped to a framework yet." selected={filters.framework} onSelect={(v) => toggle('framework', v)} bars={summary.by_framework.map((f) => ({ key: f.standard_id, name: f.name, label: f.name, value: f.count }))} /></section>
              <section className="card"><h3 className="card-title">Deadlines within 90 days</h3>
                <DeadlineList items={summary.deadlines} empty="Nothing overdue or due soon." onOpen={(d) => open({ record_type: d.record_type, id: d.record_id })} /></section>
            </div>
          </>
        )}

        <section className="card">
          <div className="ws-filters">
            <input type="search" aria-label="Search records" placeholder="Search by code, title, or control" value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} />
            {topTypes.length > 1 && (
              <select aria-label="Record type" value={filters.type} onChange={(e) => setFilters({ ...filters, type: e.target.value, status: '' })}>
                <option value="">All types</option>{topTypes.map((t) => <option key={t.key} value={t.key}>{t.label}s</option>)}
              </select>
            )}
            {statuses.length > 0 && <select aria-label="Status" value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value })}><option value="">All statuses</option>{statuses.map((s) => <option key={s}>{s}</option>)}</select>}
            <select aria-label="Residual risk" value={filters.risk} onChange={(e) => setFilters({ ...filters, risk: e.target.value })}><option value="">All risk ratings</option>{LEVELS.map((l) => <option key={l}>{l}</option>)}</select>
            <select aria-label="Framework" value={filters.framework} onChange={(e) => setFilters({ ...filters, framework: e.target.value })}><option value="">All frameworks</option>{frameworks.map((f) => <option key={f.standard_id} value={f.standard_id}>{f.name}</option>)}</select>
            {isRisk && <select aria-label="Source module" value={filters.source_module} onChange={(e) => setFilters({ ...filters, source_module: e.target.value })}><option value="">All sources</option>{Object.entries(MODULE_PREFIX).map(([key, p]) => <option key={key} value={key}>{p}</option>)}</select>}
            {filtered && <button type="button" className="btn btn-sm" onClick={() => { setFilters(NO_FILTERS); setCell(null); }}>Clear filters</button>}
            <span className="muted">{visible.length} shown</span>
          </div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Record</th>{columns.map((c) => <th key={c.key}>{c.label}</th>)}<th>Risk</th><th>Compliance</th><th>Due</th><th>Status</th></tr></thead>
              <tbody>
                {visible.map((r) => {
                  const t = typeOf(r.record_type)!;
                  return (
                    <tr key={`${r.record_type}${r.id}`} className="ws-row" onClick={() => open(r)}>
                      <td><span className="mono">{r.code}</span><button type="button" className="ws-title-btn" onClick={(e) => { e.stopPropagation(); open(r); }}>{r.title}</button>
                        {r.linked_risk && r.linked_risk.status !== 'Closed' && <span className="muted">In register: {r.linked_risk.risk_code}</span>}</td>
                      {columns.map((c) => (
                        <td key={c.key}>
                          {c.key === 'source_code' && r.data.source_record_id != null
                            ? <button type="button" className="ws-source mono" onClick={(e) => { e.stopPropagation(); onNavigate(sourceTarget(r)); }}>{show(r.data.source_code)}</button>
                            : c.key === 'source_module' ? MODULE_PREFIX[String(r.data.source_module)] ?? show(r.data.source_module) : show(r.data[c.key])}
                        </td>
                      ))}
                      <td><RiskPair record={r} /></td>
                      <td><ComplianceBadges mappings={r.mappings} max={2} /></td>
                      <td><DueBadge days={r.days_left} /></td>
                      <td onClick={(e) => e.stopPropagation()}>{t.status_field
                        ? <select aria-label={`Status of ${r.code}`} value={r.status ?? ''} onChange={(e) => setStatus(r, t.status_field!, e.target.value)}>{[...new Set([...t.statuses, r.status ?? ''])].map((s) => <option key={s}>{s}</option>)}</select> : '—'}</td>
                    </tr>
                  );
                })}
                {records && !visible.length && <tr><td colSpan={columns.length + 5} className="muted">{filtered ? 'No records match these filters.' : isRisk ? 'No risks yet. High-risk records in other modules appear here automatically.' : 'No records yet. Create the first one above.'}</td></tr>}
                {!records && <tr><td colSpan={columns.length + 5} className="muted">{listFailed ? 'Could not load records. Use Refresh or change a filter to try again.' : 'Loading…'}</td></tr>}
              </tbody>
            </table>
          </div>
        </section>
      </main>

      {createSchema && (
        <Drawer label={`New ${createSchema.label}`} onClose={() => setCreating(null)}>
          <h2>New {lower(createSchema.label)}</h2>
          <CreateRecord schema={createSchema} options={options} frameworks={frameworks} onCancel={() => setCreating(null)}
            onCreated={(id) => { setCreating(null); refresh(); open({ record_type: createSchema.key, id }); }} />
        </Drawer>
      )}
      {focus?.recordType && focus.recordId != null && (
        <RecordDrawer key={`${focus.recordType}${focus.recordId}`} type={focus.recordType} id={focus.recordId} schema={schema} options={options} frameworks={frameworks}
          onClose={onCloseRecord} onChanged={refresh} onNavigate={onNavigate} />
      )}
    </div>
  );
}
