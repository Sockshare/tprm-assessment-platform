import { useEffect, useRef, type ReactNode } from 'react';
import { X } from 'lucide-react';
import type { Deadline, Level, Mapping, WorkspaceRecord } from './client';

export const MODULE_PREFIX: Record<string, string> = {
  intk: 'INTK', cmdb: 'CMDB', req: 'REQ', note: 'NOTE', tpra: 'TPRA', cont: 'CONT', app: 'APP', priv: 'PRIV', chg: 'CHG',
  fw: 'FW', iam: 'IAM', risk: 'RISK', pol: 'POL', aud: 'AUD', bcdr: 'BCDR', inc_ai: 'INC/AI',
};

/** Lower-case a record label for use mid-sentence, leaving acronyms such as "AI" alone. */
export const lower = (label: string) => label.replace(/\b[A-Z][a-z]+/g, (w) => w.toLowerCase());

export function RiskBadge({ level }: { level: Level | string }) {
  return <span className={`badge badge-${level.toLowerCase()}`}>{level}</span>;
}

/** Inherent rating, then residual when controls have moved it. */
export function RiskPair({ record }: { record: Pick<WorkspaceRecord, 'inherent_risk' | 'residual_risk'> }) {
  if (record.inherent_risk === record.residual_risk) return <RiskBadge level={record.residual_risk} />;
  return (
    <span className="ws-risk-pair" title={`Inherent ${record.inherent_risk}, residual ${record.residual_risk}`}>
      <s className="muted">{record.inherent_risk}</s> <RiskBadge level={record.residual_risk} />
    </span>
  );
}

export function DueBadge({ days }: { days: number | null }) {
  if (days == null) return <>—</>;
  const tone = days < 0 ? 'critical' : days <= 30 ? 'high' : days <= 90 ? 'medium' : 'low';
  return <span className={`badge badge-${tone}`}>{days < 0 ? `${-days}d overdue` : `${days}d left`}</span>;
}

const mappingState = (m: Mapping) => {
  if (m.crosswalk.some((c) => c.test_status === 'Fail')) return 'critical';
  if (m.crosswalk.some((c) => c.test_status === 'Partial')) return 'high';
  return m.crosswalk.some((c) => c.test_status === 'Pass') ? 'low' : 'info';
};

export function ComplianceBadge({ mapping, children }: { mapping: Mapping; children?: ReactNode }) {
  const tested = mapping.crosswalk.map((c) => `${c.control_code} ${c.test_status}`).join(', ');
  return (
    <span className={`badge badge-${mappingState(mapping)}`} title={tested ? `Crosswalk: ${tested}` : 'No crosswalk control covers this yet'}>
      {mapping.standard_name}{mapping.control_ref && ` ${mapping.control_ref}`}
      {mapping.crosswalk.some((c) => c.test_status === 'Fail') && ' (failing)'}{children}
    </span>
  );
}

export function ComplianceBadges({ mappings, max = 3 }: { mappings: Mapping[]; max?: number }) {
  if (!mappings.length) return <span className="muted">Unmapped</span>;
  return (
    <div className="tag-list" style={{ marginTop: 0 }}>
      {mappings.slice(0, max).map((m) => <ComplianceBadge key={`${m.standard_id}|${m.control_ref}`} mapping={m} />)}
      {mappings.length > max && <span className="muted">+{mappings.length - max}</span>}
    </div>
  );
}

export function Kpi({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: string; tone?: Lowercase<Level> }) {
  return (
    <div className="kpi-card">
      <div className="kpi-label">{label}</div>
      <div className="kpi-value" style={tone && { color: `var(--${tone}-text)` }}>{value}</div>
      {hint && <div className="muted">{hint}</div>}
    </div>
  );
}

export interface Bar { key: string; label: ReactNode; name: string; value: number; note?: string }

/** Horizontal magnitude bars in one hue. Rows act as filters when onSelect is given. */
export function BarList({ bars, selected, onSelect, empty }: { bars: Bar[]; selected?: string; onSelect?: (key: string) => void; empty: string }) {
  if (!bars.some((b) => b.value > 0)) return <div className="muted ws-empty">{empty}</div>;
  const max = Math.max(...bars.map((b) => b.value));
  return (
    <div className="ws-bars">
      {bars.map((b) => {
        const label = `${b.name}: ${b.value}${b.note ? ` (${b.note})` : ''}`;
        const body = (
          <>
            <span className="ws-bar-label">{b.label}</span>
            <span className="ws-bar-track"><span className="ws-bar-fill" style={{ width: `${(b.value / max) * 100}%` }} /></span>
            <span className="ws-bar-value">{b.value}</span>
          </>
        );
        return onSelect
          ? <button key={b.key} type="button" className="ws-bar" title={label} aria-label={label} aria-pressed={selected === b.key} disabled={!b.value} onClick={() => onSelect(b.key)}>{body}</button>
          : <div key={b.key} className="ws-bar" title={label}>{body}</div>;
      })}
    </div>
  );
}

export function DeadlineList({ items, onOpen, showModule, empty }: { items: Deadline[]; onOpen: (d: Deadline) => void; showModule?: boolean; empty: string }) {
  if (!items.length) return <div className="muted ws-empty">{empty}</div>;
  return (
    <div className="ws-list">
      {items.map((d) => (
        <button key={`${d.record_type}${d.record_id}${d.label}${d.code}${d.title}`} type="button" className="ws-list-item" onClick={() => onOpen(d)}>
          <span className="ws-grow">
            <span className="mono">{showModule ? `${MODULE_PREFIX[d.module]} · ` : ''}{d.code}</span> <span className="muted">{d.label}</span>
            <span className="ws-ellipsis">{d.title}</span>
          </span>
          <DueBadge days={d.days_left} />
        </button>
      ))}
    </div>
  );
}

export function Drawer({ label, onClose, children }: { label: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { if (!ref.current?.open) ref.current?.showModal(); }, []);
  return (
    <dialog ref={ref} className="ws-drawer" aria-label={label} onCancel={(e) => { if (e.target === ref.current) { e.preventDefault(); onClose(); } }}
      onMouseDown={(e) => { if (e.target === ref.current) onClose(); }}>
      <div className="ws-drawer-body">
        <button type="button" className="btn btn-icon ws-drawer-close" aria-label="Close" onClick={onClose}><X size={16} /></button>
        {children}
      </div>
    </dialog>
  );
}

export function show(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (Array.isArray(value)) return value.length ? value.map((v) => (typeof v === 'object' ? JSON.stringify(v) : String(v))).join(', ') : '—';
  if (typeof value === 'object') return JSON.stringify(value);
  const text = String(value);
  return /^\d{4}-\d{2}-\d{2}T/.test(text) ? new Date(text).toLocaleString() : text;
}
