import { useEffect, useState } from 'react';
import { api } from './api';
import type { StandardCatalog, StandardControl, StandardSummary } from './types';

const ALL = '';
const PAGE_SIZE = 50;
const MIN_GLOBAL_SEARCH = 2;

interface Props {
  index: StandardSummary[];
  initialStandardId?: string;
  badgeClass: (val?: string | null) => string;
}

export default function StandardsLibrary({ index, initialStandardId = 'TPRM_BASELINE', badgeClass }: Props) {
  const [standardId, setStandardId] = useState(initialStandardId);
  const [family, setFamily] = useState('');
  const [tag, setTag] = useState('');
  const [model, setModel] = useState('');
  const [searchText, setSearchText] = useState('');
  const [search, setSearch] = useState('');
  // Results and paging are stored with the query they belong to, so a new query starts clean.
  const [result, setResult] = useState<{ query: string; catalog?: StandardCatalog; error?: string } | null>(null);
  const [paging, setPaging] = useState({ query: '', visible: PAGE_SIZE });

  const selected = index.find((s) => s.standard_id === standardId);
  const totalControls = index.reduce((sum, s) => sum + s.control_count, 0);
  // Searching every framework needs a keyword, so the whole library is never loaded at once.
  const needsKeyword = standardId === ALL && search.length < MIN_GLOBAL_SEARCH;

  useEffect(() => {
    const timer = setTimeout(() => setSearch(searchText.trim()), 250);
    return () => clearTimeout(timer);
  }, [searchText]);

  const query = JSON.stringify({ standard_id: standardId, control_family: family, baseline_tag: tag, delivery_model: model, search });
  const catalog = result?.query === query ? result.catalog : undefined;
  const error = result?.query === query ? result.error : undefined;
  const visible = paging.query === query ? paging.visible : PAGE_SIZE;

  useEffect(() => {
    if (needsKeyword) return;
    const controller = new AbortController();
    api
      .getStandards(JSON.parse(query), controller.signal)
      .then((catalog) => setResult({ query, catalog }))
      .catch((e: unknown) => {
        if (!controller.signal.aborted) setResult({ query, error: e instanceof Error ? e.message : String(e) });
      });
    return () => controller.abort();
  }, [query, needsKeyword]);

  const chooseStandard = (id: string) => {
    setStandardId(id);
    setFamily('');
    setTag('');
  };

  const rows = Object.entries(catalog ?? {}).flatMap(([stdId, std]) => std.controls.map((control) => ({ stdId, control })));
  const shown = rows.slice(0, visible);

  return (
    <div className="library">
      <nav className="card library-nav" aria-label="Frameworks">
        <button type="button" className={`library-item ${standardId === ALL ? 'active' : ''}`} aria-pressed={standardId === ALL} onClick={() => chooseStandard(ALL)}>
          <span>Search all frameworks</span><span className="muted">{totalControls.toLocaleString()}</span>
        </button>
        {index.map((s) => (
          <button type="button" key={s.standard_id} className={`library-item ${standardId === s.standard_id ? 'active' : ''}`} aria-pressed={standardId === s.standard_id} onClick={() => chooseStandard(s.standard_id)}>
            <span>{s.name}</span><span className="muted">{s.control_count.toLocaleString()}</span>
          </button>
        ))}
      </nav>

      <div className="library-main">
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">{selected ? <>{selected.name} <span className="muted">({selected.version})</span></> : 'All Frameworks'}</h3>
            {selected && <span className="badge badge-info">{selected.category}</span>}
          </div>
          <div className="form-grid">
            <div className="field"><label htmlFor="std-search">Keyword or Control ID</label><input id="std-search" value={searchText} onChange={(e) => setSearchText(e.target.value)} placeholder="e.g., CC6.1, 72 hours, ZDR, encryption..." /></div>
            <div className="field"><label htmlFor="std-family">Control Family</label>
              <select id="std-family" value={family} disabled={!selected} onChange={(e) => setFamily(e.target.value)}>
                <option value="">{selected ? `All Families (${selected.control_families.length})` : 'Select a framework first'}</option>
                {selected?.control_families.map((f) => <option key={f}>{f}</option>)}
              </select>
            </div>
            <div className="field"><label htmlFor="std-model">Delivery Model</label>
              <select id="std-model" value={model} onChange={(e) => setModel(e.target.value)}><option value="">All Models</option><option>SaaS</option><option>PaaS</option><option>IaaS</option><option>AI Application</option></select>
            </div>
            {selected && selected.baseline_tags.length > 1 && (
              <div className="field"><label htmlFor="std-tag">Baseline / Level</label>
                <select id="std-tag" value={tag} onChange={(e) => setTag(e.target.value)}><option value="">All</option>{selected.baseline_tags.map((t) => <option key={t}>{t}</option>)}</select>
              </div>
            )}
          </div>
          {selected && <div className="muted" style={{ marginTop: '0.7rem' }}><strong>Source:</strong> {selected.source}</div>}
        </div>

        {error && <div className="alert-banner">{error}</div>}
        <div className="card">
          {needsKeyword ? (
            <div className="muted">Enter at least {MIN_GLOBAL_SEARCH} characters to search every framework, or choose one from the list.</div>
          ) : !catalog ? (
            !error && <div className="muted">Loading controls…</div>
          ) : (
            <>
              <div className="muted" style={{ marginBottom: '0.6rem' }} aria-live="polite">
                {rows.length === 0 ? 'No controls match these filters.' : `Showing ${shown.length.toLocaleString()} of ${rows.length.toLocaleString()} matching controls`}
              </div>
              {rows.length > 0 && (
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>Control</th><th>Requirement & Objectives</th><th>Severity / SLA</th><th>Models</th></tr></thead>
                    <tbody>{shown.map(({ stdId, control }) => <ControlRow key={`${stdId}:${control.control_id}`} stdId={standardId === ALL ? stdId : undefined} control={control} badgeClass={badgeClass} />)}</tbody>
                  </table>
                </div>
              )}
              {rows.length > shown.length && (
                <div style={{ marginTop: '0.9rem', textAlign: 'center' }}>
                  <button type="button" className="btn" onClick={() => setPaging({ query, visible: visible + PAGE_SIZE })}>Show {Math.min(PAGE_SIZE, rows.length - shown.length)} more</button>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

const LONG_TEXT = 600;

function ControlRow({ stdId, control: c, badgeClass }: { stdId?: string; control: StandardControl; badgeClass: Props['badgeClass'] }) {
  const [expanded, setExpanded] = useState(false);
  const long = c.requirement.length > LONG_TEXT;
  return (
    <tr>
      <td className="control-cell">
        {stdId && <div className="mono muted">{stdId}</div>}
        <div className="mono"><strong>{c.control_id}</strong></div>
        <div>{c.title}</div>
        <div className="muted">{c.control_family}</div>
        {c.baseline_tags.length > 0 && <div className="tag-list">{c.baseline_tags.map((t) => <span key={t} className="badge badge-info">{t}</span>)}</div>}
      </td>
      <td className="requirement-cell">
        <div className="requirement">{long && !expanded ? `${c.requirement.slice(0, LONG_TEXT)}…` : c.requirement}</div>
        {long && <button type="button" className="btn btn-sm" style={{ marginTop: '0.35rem' }} aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>{expanded ? 'Show less' : 'Show full requirement'}</button>}
        <details className="objectives">
          <summary>Assessment objectives ({c.objectives.length})</summary>
          <ul>{c.objectives.map((o, i) => <li key={i}>{o}</li>)}</ul>
        </details>
        <div className="muted"><strong>Suggested Addendum:</strong> {c.suggested_addendum}</div>
      </td>
      <td><span className={badgeClass(c.default_severity)}>{c.default_severity}</span><div className="muted">{c.sla_days}d SLA</div></td>
      <td>{c.delivery_models.join(', ')}</td>
    </tr>
  );
}
