export type Level = 'Critical' | 'High' | 'Medium' | 'Low';
export type FieldValue = string | number | boolean | string[] | null;

export interface CrosswalkHit { id: number; control_code: string; control_title: string; test_status: string }
export interface Mapping { id: number | null; standard_id: string; standard_name: string; control_ref: string; origin: string; crosswalk: CrosswalkHit[] }
export interface MappingInput { standard_id: string; control_ref: string }
export interface Driver { rule: string; message: string; rating: Level }
export interface LinkedRisk { id: number; risk_code: string; status: string; treatment: string; inherent_risk: Level; residual_risk: Level }

export interface WorkspaceRecord {
  module: string;
  record_type: string;
  id: number;
  code: string;
  title: string;
  status: string | null;
  is_open: boolean;
  inherent_risk: Level;
  residual_risk: Level;
  risk_drivers: Driver[];
  due_date: string | null;
  days_left: number | null;
  due_label: string;
  mappings: Mapping[];
  evidence_count: number;
  linked_risk: LinkedRisk | null;
  data: Record<string, unknown>;
}

export interface Evidence {
  id: number; original_filename: string; sha256_hash: string; file_size_bytes: number; category: string;
  description: string; expiration_date: string | null; origin: string; uploaded_at: string;
}
export interface Activity {
  id: number; actor: string; action: string; details: string; sha256_hash: string; created_at: string;
  before_state: Record<string, unknown> | null; after_state: Record<string, unknown> | null;
}
export interface Note { id: number; note_code: string; title: string; body: string; category: string; created_at: string }
export interface Relationship { id: number; relationship_type: string; outgoing: boolean; asset_id: number; asset_code: string; name: string; criticality_tier: string }
export interface UsedBy { module: string; record_type: string; id: number; code: string; title: string; residual_risk: Level }

export interface RecordDetail extends WorkspaceRecord {
  evidence: Evidence[];
  notes: Note[];
  activity: Activity[];
  request_log?: { id: number; actor: string; action: string; details: string; created_at: string }[];
  relationships?: Relationship[];
  used_by?: UsedBy[];
  vendor?: { id: number; name: string; inherent_risk_tier: string } | null;
}

export interface FieldSchema {
  name: string; label: string; kind: string; options: string[] | null; required: boolean; default: FieldValue;
  create: boolean; edit: boolean; placeholder: string;
}
export interface TypeSchema {
  key: string; label: string; statuses: string[]; status_field: string | null; create_path: string; parent: string | null;
  columns: { key: string; label: string }[]; fields: FieldSchema[]; due_label: string;
}
export interface ModuleSchema { types: TypeSchema[]; levels: Level[]; effectiveness: string[] }

export interface Deadline {
  module: string; record_type: string; record_id: number; code: string; title: string; label: string; due_date: string; days_left: number;
}
export interface Summary {
  kpis: {
    total: number; open: number; high_critical: number; overdue: number; due_90d: number;
    coverage_pct: number | null; mapped: number; evidence_files: number;
  };
  signals: { label: string; value: number }[];
  by_residual: Record<Level, number>;
  by_framework: { standard_id: string; name: string; count: number }[];
  deadlines: Deadline[];
}
export type LevelCounts = Record<Level, number>;
export interface RiskDashboardData {
  total: number; open: number; accepted: number; closed: number; auto_ingested: number;
  by_residual: LevelCounts; by_inherent: LevelCounts;
  heatmap: { likelihood: string; impact: Level; inherent: Level; count: number }[];
  by_module: ({ module: string; total: number } & LevelCounts)[];
  by_framework: ({ standard_id: string; name: string; total: number } & LevelCounts)[];
  by_treatment: Record<string, number>;
  expiring_exceptions: { id: number; risk_code: string; title: string; residual_risk: Level; owner: string; exception_expires_on: string; days_left: number }[];
  accepted_without_expiry: number;
}
export interface Framework { standard_id: string; name: string; full_name: string; control_count: number; primary: boolean }
export interface Option { id: number; label: string }
export type Options = Record<'asset' | 'vendor' | 'policy', Option[]>;
export interface Posture {
  checked_at: string;
  open_risks: { total: number } & LevelCounts;
  accepted_risks: number;
  radar: { total: number; overdue: number; items: Deadline[] };
  framework_gaps: { standard_id: string; name: string; gaps: number }[];
  storage: { db_bytes: number; vault_files: number; vault_bytes: number; evidence_records: number };
  ledgers: { platform: { status: string; entries: number }; tpra: { status: string } };
  latest_backup: string | null;
  modules: { key: string; prefix: string; name: string; records: number; open_risks_count: number; compliance_gaps_count: number; radar_alerts_90d: number }[];
}

/** Where a click should take the user: a module, and optionally one record inside it. */
export interface Target { module: string; recordType?: string; recordId?: number; vendorId?: number }
export type Navigate = (target: Target) => void;

export const LEVELS: Level[] = ['Critical', 'High', 'Medium', 'Low'];

export async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, options);
  if (!res.ok) {
    const text = await res.text();
    let message = text || `HTTP ${res.status}`;
    try {
      const { detail } = JSON.parse(text);
      message = typeof detail === 'string' ? detail
        : Array.isArray(detail) ? detail.map((d) => `${(d.loc ?? []).at(-1)}: ${d.msg}`).join('; ') : message;
    } catch { /* not JSON: show the raw text */ }
    throw new Error(message);
  }
  return res.json();
}

const send = <T,>(method: string, url: string, body?: unknown) =>
  request<T>(url, { method, headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });

export const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e));

const WS = '/api/workspace';
const rec = (type: string, id: number) => `${WS}/records/${type}/${id}`;

export const ws = {
  schema: (module: string) => request<ModuleSchema>(`${WS}/${module}/schema`),
  summary: (module: string) => request<Summary>(`${WS}/${module}/summary`),
  records: (module: string, params: Record<string, string> = {}, signal?: AbortSignal) => {
    const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v));
    return request<{ total: number; records: WorkspaceRecord[] }>(`${WS}/${module}/records?${qs}`, { signal });
  },
  record: (type: string, id: number) => request<RecordDetail>(rec(type, id)),
  create: (path: string, body: Record<string, unknown>) => send<{ id: number }>('POST', path, body),
  patch: (type: string, id: number, changes: Record<string, unknown>) => send<RecordDetail>('PATCH', rec(type, id), { changes }),
  comment: (type: string, id: number, details: string) => send<RecordDetail>('POST', `${rec(type, id)}/comments`, { details }),
  addNote: (type: string, id: number, body: { title: string; body: string; category: string }) => send<RecordDetail>('POST', `${rec(type, id)}/notes`, body),
  addMapping: (type: string, id: number, m: MappingInput) => send<RecordDetail>('POST', `${rec(type, id)}/mappings`, m),
  removeMapping: (type: string, id: number, mappingId: number) => send<RecordDetail>('DELETE', `${rec(type, id)}/mappings/${mappingId}`),
  upload: (type: string, id: number, form: FormData) => request<RecordDetail>(`${rec(type, id)}/evidence`, { method: 'POST', body: form }),
  uploadContract: (id: number, form: FormData) => request<unknown>(`/api/contracts/${id}/upload`, { method: 'POST', body: form }),
  reference: (type: string, id: number, source: string, fileId: number) =>
    send<RecordDetail>('POST', `${rec(type, id)}/evidence/reference`, { source, file_id: fileId }),
  library: (q: string) => request<{ files: { source: string; id: number; original_filename: string; sha256_hash: string; origin_label: string }[] }>(
    `${WS}/evidence/library?q=${encodeURIComponent(q)}`),
  verify: (id: number) => send<{ status: string }>('POST', `${WS}/evidence/${id}/verify`),
  detach: (id: number) => send<unknown>('DELETE', `${WS}/evidence/${id}`),
  downloadUrl: (id: number) => `${WS}/evidence/${id}/download`,
  frameworks: () => request<{ frameworks: Framework[] }>(`${WS}/frameworks`),
  controls: (standardId: string, q: string, signal?: AbortSignal) =>
    request<{ controls: { control_id: string; title: string }[] }>(`${WS}/controls?standard_id=${standardId}&q=${encodeURIComponent(q)}`, { signal }),
  options: () => request<Options>(`${WS}/options`),
  relate: (body: Record<string, unknown>) => send<unknown>('POST', '/api/core/cmdb/relationships', body),
  deleteNote: (id: number) => send<unknown>('DELETE', `/api/core/notes/${id}`),
  deleteRedline: (id: number) => send<unknown>('DELETE', `/api/contracts/redlines/${id}`),
  riskDashboard: () => request<RiskDashboardData>('/api/gov/risks/dashboard'),
  syncRisks: () => send<unknown>('POST', '/api/gov/risks/sync'),
  posture: () => request<Posture>('/api/admin/posture'),
};
