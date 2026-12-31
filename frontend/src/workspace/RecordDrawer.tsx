import { useCallback, useEffect, useRef, useState } from 'react';
import { Download, ExternalLink, FileCheck2, Link2, Pencil, ShieldAlert, Trash2, Upload, X } from 'lucide-react';
import {
  errorText, ws, type Framework, type ModuleSchema, type Navigate, type Options, type RecordDetail, type TypeSchema, type WorkspaceRecord,
} from './client';
import CreateRecord from './CreateRecord';
import { lower, MODULE_PREFIX, show, sourceTarget, toPayload, type Values } from './format';
import { FormFields, MappingPicker } from './RecordForm';
import { ComplianceBadge, ComplianceBadges, Drawer, DueBadge, RiskBadge, RiskPair } from './ui';

interface Props {
  type: string;
  id: number;
  schema: ModuleSchema;
  options: Options | null;
  frameworks: Framework[];
  onClose: () => void;
  onChanged: () => void;
  onNavigate: Navigate;
}

type Run = (action: () => Promise<unknown>) => Promise<boolean>;
type Tab = 'overview' | 'children' | 'dependencies' | 'compliance' | 'evidence' | 'notes' | 'activity';

export default function RecordDrawer({ type, id, schema, options, frameworks, onClose, onChanged, onNavigate }: Props) {
  const [record, setRecord] = useState<RecordDetail | null>(null);
  const [tab, setTab] = useState<Tab>('overview');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const typeSchema = schema.types.find((t) => t.key === type);
  const child = schema.types.find((t) => t.parent === type);

  const load = useCallback(() => ws.record(type, id).then(setRecord), [type, id]);
  const open = useCallback(() => { load().then(() => setError(null)).catch((e) => setError(errorText(e))); }, [load]);
  useEffect(open, [open]);

  /** Run a change, then refresh this record and the list behind it. */
  const run: Run = async (action) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      await load();
      onChanged();
      return true;
    } catch (e) {
      setError(errorText(e));
      return false;
    } finally {
      setBusy(false);
    }
  };

  if (!record || !typeSchema) {
    return <Drawer label="Record" onClose={onClose}>{error ? <div className="alert-banner" role="alert" style={{ marginRight: '3rem' }}>{error} <button type="button" className="btn btn-sm" onClick={open}>Try again</button></div> : <div className="muted">Loading…</div>}</Drawer>;
  }

  const isRisk = type === 'risk';
  const linkedSource = isRisk && record.data.source_record_id != null;
  const goToSource = () => onNavigate(sourceTarget(record));
  const tabs: [Tab, string][] = [
    ['overview', 'Overview'],
    ...(child ? [['children', `${child.label}s`] as [Tab, string]] : []),
    ...(type === 'asset' ? [['dependencies', 'Dependencies'] as [Tab, string]] : []),
    ['compliance', `Compliance (${record.mappings.length})`],
    ['evidence', `Evidence (${record.evidence.length})`],
    ['notes', `Notes (${record.notes.length})`],
    ['activity', 'Activity'],
  ];

  const remove = async () => {
    if (!window.confirm(`Delete ${record.code}? Its history is kept in the activity ledger.`)) return;
    setBusy(true);
    try {
      await (type === 'note' ? ws.deleteNote(id) : ws.deleteRedline(id));
      onChanged();
      onClose();
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  };

  return (
    <Drawer label={`${record.code} ${record.title}`} onClose={onClose}>
      <span className="mono">{record.code}</span>
      <h2>{record.title}</h2>
      <div className="ws-meta">
        <RiskPair record={record} />
        {typeSchema.status_field && (
          <select aria-label="Status" value={record.status ?? ''} disabled={busy}
            onChange={(e) => { const next = e.target.value; run(() => ws.patch(type, id, { [typeSchema.status_field!]: next })); }}>
            {[...new Set([...typeSchema.statuses, record.status ?? ''])].map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        )}
        {record.due_date && <span className="muted">{record.due_label} {record.due_date} <DueBadge days={record.days_left} /></span>}
        {linkedSource && <button type="button" className="btn btn-sm" onClick={goToSource}><ExternalLink size={13} /> Open {String(record.data.source_code)}</button>}
        {(type === 'note' || type === 'redline') && <button type="button" className="btn btn-sm" disabled={busy} onClick={remove}><Trash2 size={13} /> Delete</button>}
      </div>
      {error && <div className="alert-banner" role="alert">{error}</div>}
      <div className="ws-tabs" role="tablist">
        {tabs.map(([key, label]) => <button key={key} type="button" role="tab" aria-selected={tab === key} className="ws-tab" onClick={() => setTab(key)}>{label}</button>)}
      </div>

      {tab === 'overview' && <Overview record={record} schema={typeSchema} effectiveness={schema.effectiveness} options={options} busy={busy} run={run} onNavigate={onNavigate} />}
      {tab === 'children' && child && <Children parent={record} schema={child} options={options} frameworks={frameworks} run={run} onNavigate={onNavigate} />}
      {tab === 'dependencies' && <Dependencies record={record} options={options} run={run} onNavigate={onNavigate} />}
      {tab === 'compliance' && (
        <section className="card">
          <h3 className="card-title">Framework and control mappings</h3>
          <p className="muted">Badge colour shows how the matching POL crosswalk control last tested.</p>
          {record.mappings.map((m) => (
            <div key={`${m.standard_id}|${m.control_ref}`} className="ws-item ws-inline">
              <ComplianceBadge mapping={m} />
              <span className="ws-grow muted">
                {m.crosswalk.length ? m.crosswalk.map((c) => `${c.control_code} ${c.control_title}: ${c.test_status}`).join('; ')
                  : m.control_ref ? 'No crosswalk control covers this yet' : 'Whole framework'}
                {m.origin === 'rule' && ' · added by a risk rule'}
              </span>
              {m.id != null && <button type="button" className="btn btn-sm" disabled={busy} aria-label={`Remove ${m.standard_name} ${m.control_ref}`} onClick={() => run(() => ws.removeMapping(type, id, m.id!))}><X size={13} /></button>}
            </div>
          ))}
          {!record.mappings.length && <div className="muted ws-empty">Not mapped to any framework yet.</div>}
          {linkedSource ? <p className="muted">Tags follow {String(record.data.source_code)}. Edit them on the source record.</p>
            : <div className="ws-item"><MappingPicker frameworks={frameworks} onAdd={async (m) => { await run(() => ws.addMapping(type, id, m)); }} /></div>}
        </section>
      )}
      {tab === 'evidence' && <EvidencePanel record={record} busy={busy} run={run} />}
      {tab === 'notes' && <Notes record={record} busy={busy} run={run} />}
      {tab === 'activity' && <ActivityPanel record={record} busy={busy} run={run} />}
    </Drawer>
  );
}

function Overview({ record, schema, effectiveness, options, busy, run, onNavigate }: {
  record: RecordDetail; schema: TypeSchema; effectiveness: string[]; options: Options | null; busy: boolean; run: Run; onNavigate: Navigate;
}) {
  const { data } = record;
  const linkedSource = record.record_type === 'risk' && data.source_record_id != null;
  const fromSource = ['title', 'severity', 'likelihood', 'linked_asset_id', 'linked_vendor_id'];
  const editable = schema.fields.filter((f) => f.edit && !(linkedSource && fromSource.includes(f.name)));
  const [draft, setDraft] = useState<Values | null>(null);
  // Read-only extras worth showing that are not form fields.
  const extras: [string, unknown][] = [
    ['routed_modules', 'Routed to'], ['spawned_tickets', 'Tickets created'], ['rule_check_status', 'NIST SC-7 check'], ['redline_count', 'Redlines'],
    ['open_redline_count', 'Open redlines'], ['evidence_total', 'Evidence requests'], ['evidence_overdue', 'Overdue requests'], ['detected_at', 'Detected'], ['created_at', 'Created'],
  ].flatMap(([k, label]) => (k in data ? [[label, data[k]] as [string, unknown]] : []));

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const payload = toPayload(editable, draft!);
    const changes = Object.fromEntries(Object.entries(payload).filter(([k, v]) => {
      const now = data[k];
      return JSON.stringify(v ?? '') !== JSON.stringify(typeof v === 'number' && now != null ? Number(now) : now ?? '');
    }));
    if (!Object.keys(changes).length || await run(() => ws.patch(record.record_type, record.id, changes))) setDraft(null);
  };

  return (
    <>
      {record.risk_drivers.length > 0 && (
        <div className="ws-drivers">
          <strong><ShieldAlert size={14} style={{ display: 'inline', verticalAlign: '-2px' }} /> {record.record_type === 'risk' && !data.source_active ? 'Conditions when last active' : 'Risk conditions met'}</strong>
          <ul>{record.risk_drivers.map((d) => <li key={d.rule}><RiskBadge level={d.rating} /> <span>{d.message}</span></li>)}</ul>
        </div>
      )}
      {record.linked_risk && (
        <div className="card ws-inline">
          <span className="ws-grow">Tracked in the risk register as <span className="mono">{record.linked_risk.risk_code}</span> · {record.linked_risk.status} · {record.linked_risk.treatment}</span>
          <button type="button" className="btn btn-sm" onClick={() => onNavigate({ module: 'risk', recordType: 'risk', recordId: record.linked_risk!.id })}><ExternalLink size={13} /> Open risk</button>
        </div>
      )}
      <section className="card">
        <div className="card-header">
          <h3 className="card-title">Details</h3>
          {!draft && <button type="button" className="btn btn-sm" onClick={() => setDraft(Object.fromEntries(editable.map((f) => [f.name, (data[f.name] ?? '') as Values[string]])))}><Pencil size={13} /> Edit</button>}
        </div>
        {draft ? (
          <form onSubmit={save}>
            <div className="ws-form"><FormFields fields={editable} values={draft} options={options} onChange={setDraft} /></div>
            <div className="ws-inline" style={{ marginTop: '1rem' }}>
              <button type="submit" className="btn btn-primary" disabled={busy}>Save</button>
              <button type="button" className="btn" onClick={() => setDraft(null)}>Cancel</button>
            </div>
          </form>
        ) : (
          <dl className="ws-facts">
            {schema.fields.filter((f) => !['asset', 'vendor'].includes(f.kind)).map((f) => (
              <div key={f.name} className={f.kind === 'textarea' ? 'ws-wide' : ''}>
                <dt>{f.label}</dt>
                <dd>{f.kind === 'policy' ? options?.policy.find((o) => o.id === data[f.name])?.label ?? '—' : show(data[f.name])}</dd>
              </div>
            ))}
            {extras.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{show(value)}</dd></div>)}
            {'linked_asset_id' in data && (
              <div><dt>Linked CMDB asset</dt><dd>{data.linked_asset_id
                ? <button type="button" className="ws-source" onClick={() => onNavigate({ module: 'cmdb', recordType: 'asset', recordId: Number(data.linked_asset_id) })}>{String(data.linked_asset_code)} {String(data.linked_asset_name)}</button> : '—'}
                {!!data.linked_asset_tier && <span className="muted"> {String(data.linked_asset_tier)}</span>}</dd></div>
            )}
            {record.vendor && <div><dt>Linked vendor</dt><dd><button type="button" className="ws-source" onClick={() => onNavigate({ module: 'tpra', vendorId: record.vendor!.id })}>{record.vendor.name}</button></dd></div>}
          </dl>
        )}
      </section>
      {/* Keyed on the saved values, so a change from the linked risk replaces what is shown. */}
      <ControlsForm key={`${data.compensating_controls}|${data.control_effectiveness}`} record={record} effectiveness={effectiveness} busy={busy} run={run} />
    </>
  );
}

function ControlsForm({ record, effectiveness, busy, run }: { record: RecordDetail; effectiveness: string[]; busy: boolean; run: Run }) {
  const savedControls = String(record.data.compensating_controls ?? '');
  const savedRating = String(record.data.control_effectiveness ?? 'None');
  const [controls, setControls] = useState(savedControls);
  const [rating, setRating] = useState(savedRating);
  const controlsChanged = controls !== savedControls || rating !== savedRating;
  return (
    <section className="card">
      <h3 className="card-title">Compensating controls and residual risk</h3>
      <p className="muted">Partial lowers inherent risk by one level and Effective by two. A rating only counts once the control is described.</p>
      <form className="ws-form" onSubmit={(e) => { e.preventDefault(); run(() => ws.patch(record.record_type, record.id, { compensating_controls: controls, control_effectiveness: rating })); }}>
        <div className="field ws-wide"><label htmlFor="ws-controls">Controls in place</label><textarea id="ws-controls" rows={2} value={controls} onChange={(e) => setControls(e.target.value)} /></div>
        <div className="field"><label htmlFor="ws-eff">Effectiveness</label><select id="ws-eff" value={rating} onChange={(e) => setRating(e.target.value)}>{effectiveness.map((x) => <option key={x}>{x}</option>)}</select></div>
        <div className="ws-inline" style={{ alignSelf: 'end' }}>
          <span>Inherent <RiskBadge level={record.inherent_risk} /></span><span>Residual <RiskBadge level={record.residual_risk} /></span>
          <button type="submit" className="btn btn-sm" disabled={busy || !controlsChanged}>Save controls</button>
        </div>
      </form>
    </section>
  );
}

function Children({ parent, schema, options, frameworks, run, onNavigate }: {
  parent: RecordDetail; schema: TypeSchema; options: Options | null; frameworks: Framework[]; run: Run; onNavigate: Navigate;
}) {
  const [items, setItems] = useState<WorkspaceRecord[] | null>(null);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { module, id } = parent;
  const load = useCallback(() => ws.records(module, { record_type: schema.key, parent_id: String(id) }).then((r) => setItems(r.records)), [module, schema.key, id]);
  const open = useCallback(() => { load().then(() => setError(null)).catch((e) => setError(errorText(e))); }, [load]);
  useEffect(open, [open]);
  return (
    <section className="card">
      <div className="card-header">
        <h3 className="card-title">{schema.label}s</h3>
        {!adding && <button type="button" className="btn btn-sm btn-primary" onClick={() => setAdding(true)}>Add {lower(schema.label)}</button>}
      </div>
      {adding && <div className="ws-item"><CreateRecord schema={schema} parentId={id} options={options} frameworks={frameworks} onCancel={() => setAdding(false)}
        onCreated={() => { setAdding(false); run(load); }} /></div>}
      {error && <div className="alert-banner" role="alert">{error} <button type="button" className="btn btn-sm" onClick={open}>Try again</button></div>}
      {!items && !error && <div className="muted ws-empty">Loading…</div>}
      {items?.map((c) => (
        <div key={c.id} className="ws-item">
          <div className="ws-inline">
            <button type="button" className="ws-source mono" onClick={() => onNavigate({ module, recordType: c.record_type, recordId: c.id })}>{c.code}</button>
            <strong className="ws-grow">{String(c.data.request_title ?? c.data.clause_category ?? c.title)}</strong>
            <RiskPair record={c} />{c.days_left != null && <DueBadge days={c.days_left} />}
            <select aria-label={`Status of ${c.code}`} value={c.status ?? ''} onChange={(e) => { const v = e.target.value; run(() => ws.patch(c.record_type, c.id, { [schema.status_field!]: v }).then(load)); }}>
              {schema.statuses.map((s) => <option key={s}>{s}</option>)}
            </select>
          </div>
          {schema.fields.filter((f) => f.kind === 'textarea' && c.data[f.name]).map((f) => <div key={f.name}><span className="muted">{f.label}:</span> {show(c.data[f.name])}</div>)}
          <ComplianceBadges mappings={c.mappings} />
        </div>
      ))}
      {items?.length === 0 && !adding && <div className="muted ws-empty">None yet.</div>}
    </section>
  );
}

function Dependencies({ record, options, run, onNavigate }: { record: RecordDetail; options: Options | null; run: Run; onNavigate: Navigate }) {
  const [other, setOther] = useState('');
  const [kind, setKind] = useState('depends_on');
  const open = (module: string, recordType: string, recordId: number) => onNavigate({ module, recordType, recordId });
  return (
    <>
      <section className="card">
        <h3 className="card-title">Asset relationships</h3>
        {record.relationships?.map((r) => (
          <div key={r.id} className="ws-item ws-inline">
            <span className="muted">{r.outgoing ? r.relationship_type.replaceAll('_', ' ') : `${r.relationship_type.replaceAll('_', ' ')} (incoming)`}</span>
            <button type="button" className="ws-source" onClick={() => open('cmdb', 'asset', r.asset_id)}>{r.asset_code} {r.name}</button><span className="muted">{r.criticality_tier}</span>
          </div>
        ))}
        {!record.relationships?.length && <div className="muted ws-empty">No relationships mapped.</div>}
        <form className="ws-item ws-inline" onSubmit={async (e) => { e.preventDefault(); if (await run(() => ws.relate({ parent_asset_id: record.id, child_asset_id: Number(other), relationship_type: kind }))) setOther(''); }}>
          <span>This asset</span>
          <select aria-label="Relationship" value={kind} onChange={(e) => setKind(e.target.value)}>{['depends_on', 'hosted_on', 'sends_data_to'].map((k) => <option key={k} value={k}>{k.replaceAll('_', ' ')}</option>)}</select>
          <select aria-label="Other asset" required value={other} onChange={(e) => setOther(e.target.value)}>
            <option value="">Select asset</option>{options?.asset.filter((a) => a.id !== record.id).map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
          </select>
          <button type="submit" className="btn btn-sm"><Link2 size={13} /> Link</button>
        </form>
      </section>
      <section className="card">
        <h3 className="card-title">Records linked to this asset</h3>
        {record.used_by?.map((u) => (
          <div key={`${u.record_type}${u.id}`} className="ws-item ws-inline">
            <span className="muted">{MODULE_PREFIX[u.module]}</span><button type="button" className="ws-source mono" onClick={() => open(u.module, u.record_type, u.id)}>{u.code}</button>
            <span className="ws-grow">{u.title}</span><RiskBadge level={u.residual_risk} />
          </div>
        ))}
        {!record.used_by?.length && <div className="muted ws-empty">Nothing links here yet.</div>}
      </section>
    </>
  );
}

function EvidencePanel({ record, busy, run }: { record: RecordDetail; busy: boolean; run: Run }) {
  const [checks, setChecks] = useState<Record<number, string>>({});
  const [library, setLibrary] = useState<Awaited<ReturnType<typeof ws.library>>['files'] | null>(null);
  const form = useRef<HTMLFormElement>(null);
  const attached = new Set(record.evidence.map((e) => e.sha256_hash));
  return (
    <section className="card">
      <h3 className="card-title">Vaulted evidence</h3>
      {record.evidence.map((e) => (
        <div key={e.id} className="ws-item">
          <div className="ws-inline">
            <strong className="ws-grow">{e.original_filename}</strong>
            {checks[e.id] && <span className={`badge badge-${checks[e.id] === 'VERIFIED' ? 'low' : 'critical'}`}>{checks[e.id]}</span>}
            <button type="button" className="btn btn-sm" disabled={busy} onClick={() => run(() => ws.verify(e.id).then((r) => setChecks((c) => ({ ...c, [e.id]: r.status }))))}><FileCheck2 size={13} /> Verify hash</button>
            <a className="btn btn-sm" href={ws.downloadUrl(e.id)} aria-label={`Download ${e.original_filename}`}><Download size={13} /></a>
            <button type="button" className="btn btn-sm" disabled={busy} aria-label={`Detach ${e.original_filename}`}
              onClick={() => { if (window.confirm('Detach this file from the record? The vaulted file is kept.')) run(() => ws.detach(e.id)); }}><X size={13} /></button>
          </div>
          <div className="muted">{e.category} · {(e.file_size_bytes / 1024).toFixed(1)} KB · {show(e.uploaded_at)}{e.expiration_date && ` · expires ${e.expiration_date}`}{e.description && ` · ${e.description}`}</div>
          <div className="mono muted">SHA-256 {e.sha256_hash}</div>
        </div>
      ))}
      {!record.evidence.length && <div className="muted ws-empty">No evidence attached.</div>}
      <form ref={form} className="ws-item ws-form" onSubmit={async (e) => {
        e.preventDefault();
        const data = new FormData(e.currentTarget);
        // A contract's source document goes through the contract endpoint, which also extracts its text.
        const source = record.record_type === 'contract' && data.get('category') === 'Contract Source';
        if (await run(() => (source ? ws.uploadContract(record.id, data) : ws.upload(record.record_type, record.id, data)))) form.current?.reset();
      }}>
        <div className="field ws-wide"><label htmlFor="ws-file">File (up to 50 MB)</label><input id="ws-file" name="file" type="file" required /></div>
        <div className="field"><label htmlFor="ws-cat">Category</label>
          <select id="ws-cat" name="category">
            {[...(record.record_type === 'contract' ? ['Contract Source'] : []), 'General Evidence', 'Policy / Procedure', 'Test Result', 'Diagram', 'Screenshot', 'Approval', 'Log Export'].map((c) => <option key={c}>{c}</option>)}
          </select></div>
        <div className="field"><label htmlFor="ws-exp">Expires</label><input id="ws-exp" name="expiration_date" type="date" /></div>
        <div className="field"><label htmlFor="ws-desc">Description</label><input id="ws-desc" name="description" /></div>
        <div className="ws-inline ws-wide">
          <button type="submit" className="btn btn-sm btn-primary" disabled={busy}><Upload size={13} /> Upload to vault</button>
          <button type="button" className="btn btn-sm" onClick={() => run(() => ws.library('').then((r) => setLibrary(r.files)))}><Link2 size={13} /> Reference a vaulted file</button>
        </div>
      </form>
      {library && (
        <div className="ws-suggest">
          {library.filter((f) => !attached.has(f.sha256_hash)).map((f) => (
            <button key={`${f.source}${f.id}`} type="button" className="ws-list-item" onClick={async () => { if (await run(() => ws.reference(record.record_type, record.id, f.source, f.id))) setLibrary(null); }}>
              <span className="muted">{f.origin_label}</span><span className="ws-grow">{f.original_filename}</span><span className="mono">{f.sha256_hash.slice(0, 12)}</span>
            </button>
          ))}
          {library.every((f) => attached.has(f.sha256_hash)) && <div className="muted ws-empty">No other files in the vault.</div>}
        </div>
      )}
    </section>
  );
}

function Notes({ record, busy, run }: { record: RecordDetail; busy: boolean; run: Run }) {
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [category, setCategory] = useState('General');
  return (
    <section className="card">
      <h3 className="card-title">Linked notes</h3>
      {record.notes.map((n) => (
        <div key={n.id} className="ws-item"><div><span className="mono">{n.note_code}</span> <strong>{n.title}</strong> <span className="muted">{n.category} · {show(n.created_at)}</span></div>
          <div style={{ whiteSpace: 'pre-wrap' }}>{n.body}</div></div>
      ))}
      {!record.notes.length && <div className="muted ws-empty">No linked notes.</div>}
      <form className="ws-item ws-form" onSubmit={async (e) => { e.preventDefault(); if (await run(() => ws.addNote(record.record_type, record.id, { title, body, category }))) { setTitle(''); setBody(''); } }}>
        <div className="field"><label htmlFor="ws-nt">Title</label><input id="ws-nt" required value={title} onChange={(e) => setTitle(e.target.value)} /></div>
        <div className="field"><label htmlFor="ws-nc">Category</label><select id="ws-nc" value={category} onChange={(e) => setCategory(e.target.value)}>{['General', 'Meeting', 'Red Flag', 'Architecture', 'Audit'].map((c) => <option key={c}>{c}</option>)}</select></div>
        <div className="field ws-wide"><label htmlFor="ws-nb">Note</label><textarea id="ws-nb" rows={3} required value={body} onChange={(e) => setBody(e.target.value)} /></div>
        <button type="submit" className="btn btn-sm btn-primary" disabled={busy}>Add note</button>
      </form>
    </section>
  );
}

function ActivityPanel({ record, busy, run }: { record: RecordDetail; busy: boolean; run: Run }) {
  const [text, setText] = useState('');
  return (
    <section className="card">
      <h3 className="card-title">Activity and audit history</h3>
      <form className="ws-inline" style={{ margin: '0.75rem 0' }} onSubmit={async (e) => { e.preventDefault(); if (await run(() => ws.comment(record.record_type, record.id, text))) setText(''); }}>
        <input style={{ flex: '1 1 220px' }} aria-label="Comment" required value={text} placeholder="Log an update" onChange={(e) => setText(e.target.value)} />
        <button type="submit" className="btn btn-sm btn-primary" disabled={busy}>Log</button>
      </form>
      <ol className="ws-timeline">
        {record.activity.map((a) => (
          <li key={a.id}>
            <strong>{a.action.replaceAll('_', ' ')}</strong> <span className="muted">{a.actor} · {show(a.created_at)}</span>
            {a.details && <div>{a.details}</div>}
            {a.action !== 'CREATED' && a.after_state && Object.keys(a.after_state).map((k) => (
              <div key={k} className="muted">{k.replaceAll('_', ' ')}: {a.before_state && `${show(a.before_state[k])} → `}{show(a.after_state![k])}</div>
            ))}
            <div className="mono muted">SHA-256 {a.sha256_hash.slice(0, 16)}…</div>
          </li>
        ))}
        {record.request_log?.map((a) => (
          <li key={`r${a.id}`}><strong>{a.action.replaceAll('_', ' ')}</strong> <span className="muted">{a.actor} · {show(a.created_at)} · request log</span><div>{a.details}</div></li>
        ))}
        {!record.activity.length && !record.request_log?.length && <li className="muted">No activity recorded.</li>}
      </ol>
    </section>
  );
}
