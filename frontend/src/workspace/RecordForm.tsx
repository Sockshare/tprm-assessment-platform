import { useEffect, useId, useState } from 'react';
import { X } from 'lucide-react';
import { errorText, ws, type FieldSchema, type FieldValue, type Framework, type Mapping, type MappingInput, type Options } from './client';

export type Values = Record<string, FieldValue>;

export const blankValues = (fields: FieldSchema[]): Values =>
  Object.fromEntries(fields.map((f) => [f.name, f.default ?? (f.kind === 'bool' ? false : f.kind === 'multi' || f.kind === 'tags' ? [] : '')]));

/** Empty inputs become null for typed fields, so the API never receives '' as a date or number. */
export function toPayload(fields: FieldSchema[], values: Values): Record<string, unknown> {
  return Object.fromEntries(fields.map((f) => {
    const v = values[f.name];
    if (['asset', 'vendor', 'policy', 'int', 'number'].includes(f.kind)) return [f.name, v === '' || v == null ? null : Number(v)];
    if (f.kind === 'date') return [f.name, v || null];
    if (f.kind === 'tags') return [f.name, (Array.isArray(v) ? v : String(v ?? '').split(',')).map((t) => t.trim()).filter(Boolean)];
    return [f.name, v ?? (f.kind === 'bool' ? false : f.kind === 'multi' ? [] : '')];
  }));
}

export function FormFields({ fields, values, options, onChange }: {
  fields: FieldSchema[]; values: Values; options: Options | null; onChange: (values: Values) => void;
}) {
  const base = useId();
  const set = (f: FieldSchema, v: FieldValue) => {
    const next = { ...values, [f.name]: v };
    // Picking a TPRA vendor fills in the name the contract is filed under.
    if (f.kind === 'vendor' && 'vendor_name' in values && v) next.vendor_name = options?.vendor.find((o) => o.id === Number(v))?.label ?? values.vendor_name;
    onChange(next);
  };
  return (
    <>
      {fields.map((f) => {
        const id = `${base}-${f.name}`;
        const v = values[f.name];
        if (f.kind === 'bool') {
          return <label key={f.name} className="ws-check"><input type="checkbox" checked={!!v} onChange={(e) => set(f, e.target.checked)} /> {f.label}</label>;
        }
        if (f.kind === 'multi') {
          const chosen = Array.isArray(v) ? v : [];
          return (
            <div key={f.name} className="field ws-wide" role="group" aria-label={f.label}>
              <span className="muted">{f.label}</span>
              <div className="chip-group">
                {(f.options ?? []).map((o) => (
                  <button key={o} type="button" className={`chip ${chosen.includes(o) ? 'selected' : ''}`} aria-pressed={chosen.includes(o)}
                    onClick={() => set(f, chosen.includes(o) ? chosen.filter((x) => x !== o) : [...chosen, o])}>{o}</button>
                ))}
              </div>
            </div>
          );
        }
        const text = Array.isArray(v) ? v.join(', ') : String(v ?? '');
        const picker = f.kind === 'asset' || f.kind === 'vendor' || f.kind === 'policy' ? options?.[f.kind] ?? [] : null;
        return (
          <div key={f.name} className={`field ${f.kind === 'textarea' ? 'ws-wide' : ''}`}>
            <label htmlFor={id}>{f.label}{f.required && ' *'}</label>
            {picker ? (
              <select id={id} value={text} onChange={(e) => set(f, e.target.value)}>
                <option value="">None</option>
                {picker.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
              </select>
            ) : f.kind === 'select' ? (
              <select id={id} value={text} onChange={(e) => set(f, e.target.value)}>
                {/* Keep a stored value visible even if it is not one of today's choices. */}
                {[...new Set([...(f.options ?? []), text])].map((o) => <option key={o} value={o}>{o || 'Not set'}</option>)}
              </select>
            ) : f.kind === 'textarea' ? (
              <textarea id={id} rows={3} value={text} required={f.required} placeholder={f.placeholder} onChange={(e) => set(f, e.target.value)} />
            ) : (
              <input id={id} type={f.kind === 'date' ? 'date' : f.kind === 'int' || f.kind === 'number' ? 'number' : 'text'} min={0} step={f.kind === 'number' ? 'any' : undefined}
                value={text} required={f.required} placeholder={f.placeholder} onChange={(e) => set(f, e.target.value)} />
            )}
          </div>
        );
      })}
    </>
  );
}

/** Pick a framework, then optionally one of its controls from the standards library. */
export function MappingPicker({ frameworks, onAdd }: { frameworks: Framework[]; onAdd: (m: MappingInput) => void | Promise<void> }) {
  const [standard, setStandard] = useState('SOC2');
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<{ control_id: string; title: string }[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!query.trim()) { setHits([]); return; }
    const abort = new AbortController();
    const timer = window.setTimeout(() => {
      ws.controls(standard, query, abort.signal).then((r) => { setHits(r.controls); setError(null); })
        .catch((e) => { if (!abort.signal.aborted) setError(errorText(e)); });
    }, 200);
    return () => { window.clearTimeout(timer); abort.abort(); };
  }, [standard, query]);

  const add = async (control_ref: string) => { setQuery(''); setHits([]); await onAdd({ standard_id: standard, control_ref }); };

  return (
    <div>
      <div className="ws-inline">
        <select aria-label="Framework" value={standard} onChange={(e) => setStandard(e.target.value)}>
          <optgroup label="Core frameworks">{frameworks.filter((f) => f.primary).map((f) => <option key={f.standard_id} value={f.standard_id}>{f.name}</option>)}</optgroup>
          <optgroup label="Also in the library">{frameworks.filter((f) => !f.primary).map((f) => <option key={f.standard_id} value={f.standard_id}>{f.name}</option>)}</optgroup>
        </select>
        <input style={{ flex: '1 1 200px' }} aria-label="Search controls" value={query} placeholder="Search controls by ID or title" onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); if (hits[0]) add(hits[0].control_id); } }} />
        <button type="button" className="btn btn-sm" onClick={() => add('')}>Tag framework only</button>
      </div>
      {error && <div className="alert-banner">{error}</div>}
      {query.trim() && (
        <div className="ws-suggest">
          {hits.map((h) => (
            <button key={h.control_id} type="button" className="ws-list-item" onClick={() => add(h.control_id)}>
              <span className="mono">{h.control_id}</span><span className="ws-grow">{h.title}</span>
            </button>
          ))}
          {!hits.length && <div className="muted ws-empty">No matching control</div>}
        </div>
      )}
    </div>
  );
}

export function PendingMappings({ items, frameworks, onRemove }: { items: MappingInput[]; frameworks: Framework[]; onRemove: (index: number) => void }) {
  const name = (id: string): Mapping['standard_name'] => frameworks.find((f) => f.standard_id === id)?.name ?? id;
  return (
    <div className="tag-list">
      {items.map((m, i) => (
        <span key={`${m.standard_id}|${m.control_ref}`} className="badge badge-info">{name(m.standard_id)} {m.control_ref}
          <button type="button" className="ws-remove" aria-label="Remove tag" onClick={() => onRemove(i)}><X size={12} /></button>
        </span>
      ))}
    </div>
  );
}
