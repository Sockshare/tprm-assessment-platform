import type { FieldSchema, FieldValue, WorkspaceRecord } from './client';

export const MODULE_PREFIX: Record<string, string> = {
  intk: 'INTK', cmdb: 'CMDB', req: 'REQ', note: 'NOTE', tpra: 'TPRA', cont: 'CONT', app: 'APP', priv: 'PRIV', chg: 'CHG',
  fw: 'FW', iam: 'IAM', risk: 'RISK', pol: 'POL', aud: 'AUD', bcdr: 'BCDR', inc_ai: 'INC/AI',
};

/** Lower-case a record label for use mid-sentence, leaving acronyms such as "AI" alone. */
export const lower = (label: string) => label.replace(/\b[A-Z][a-z]+/g, (w) => w.toLowerCase());

export function show(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (Array.isArray(value)) return value.length ? value.map((v) => (typeof v === 'object' ? JSON.stringify(v) : String(v))).join(', ') : '—';
  if (typeof value === 'object') return JSON.stringify(value);
  const text = String(value);
  return /^\d{4}-\d{2}-\d{2}T/.test(text) ? new Date(text).toLocaleString() : text;
}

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

/** The screen that owns the record a synced risk came from. */
export function sourceTarget(record: WorkspaceRecord) {
  const { source_module, source_record_type, source_record_id, linked_vendor_id } = record.data;
  if (source_module === 'tpra') return { module: 'tpra', recordType: String(source_record_type), vendorId: linked_vendor_id == null ? undefined : Number(linked_vendor_id) };
  return { module: String(source_module), recordType: String(source_record_type), recordId: Number(source_record_id) };
}

export function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  const idx = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / 1024 ** idx).toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`;
}
