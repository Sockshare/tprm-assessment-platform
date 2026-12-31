import type {
  AssessmentDetail,
  AuditLog,
  DashboardData,
  Finding,
  StandardCatalog,
  StandardFilters,
  StandardSummary,
  Vendor,
  VendorDetail,
} from './types';

async function req<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(options?.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json();
}

export const api = {
  getDashboard: () => req<DashboardData>('/api/dashboard'),
  getRiskRegister: (severity?: string, vendorId?: number) => {
    const params = new URLSearchParams();
    if (severity) params.set('severity', severity);
    if (vendorId) params.set('vendor_id', String(vendorId));
    const qs = params.toString();
    return req<Finding[]>(`/api/risk-register${qs ? `?${qs}` : ''}`);
  },
  getStandardsIndex: () => req<StandardSummary[]>('/api/standards/index'),
  getStandards: (filters: StandardFilters = {}, signal?: AbortSignal) => {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(filters)) if (value) params.set(key, value);
    const qs = params.toString();
    return req<StandardCatalog>(`/api/standards${qs ? `?${qs}` : ''}`, { signal });
  },
  listVendors: () => req<Vendor[]>('/api/vendors'),
  createVendor: (payload: Record<string, unknown>) =>
    req<Vendor>('/api/vendors', { method: 'POST', body: JSON.stringify(payload) }),
  getVendorDetail: (id: number) => req<VendorDetail>(`/api/vendors/${id}`),
  addContact: (vendorId: number, payload: Record<string, unknown>) =>
    req(`/api/vendors/${vendorId}/contacts`, { method: 'POST', body: JSON.stringify(payload) }),
  addSubprocessor: (vendorId: number, payload: Record<string, unknown>) =>
    req(`/api/vendors/${vendorId}/subprocessors`, { method: 'POST', body: JSON.stringify(payload) }),
  addTrigger: (vendorId: number, payload: Record<string, unknown>) =>
    req(`/api/vendors/${vendorId}/triggers`, { method: 'POST', body: JSON.stringify(payload) }),
  runAssessment: (vendorId: number, payload: Record<string, unknown>) =>
    req<{ assessment: AssessmentDetail; findings: Finding[] }>(`/api/vendors/${vendorId}/assessments`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getAssessmentDetail: (id: number) => req<AssessmentDetail>(`/api/assessments/${id}`),
  overrideFinding: (findingId: number, payload: Record<string, unknown>) =>
    req(`/api/findings/${findingId}/override`, { method: 'PATCH', body: JSON.stringify(payload) }),
  grantException: (findingId: number, payload: Record<string, unknown>) =>
    req(`/api/findings/${findingId}/exception`, { method: 'PATCH', body: JSON.stringify(payload) }),
  signoffAssessment: (assessmentId: number, payload: Record<string, unknown>) =>
    req(`/api/assessments/${assessmentId}/signoff`, { method: 'POST', body: JSON.stringify(payload) }),
  createFollowUp: (assessmentId: number, payload: Record<string, unknown>) =>
    req(`/api/assessments/${assessmentId}/follow-ups`, { method: 'POST', body: JSON.stringify(payload) }),
  updateFollowUp: (followUpId: number, payload: Record<string, unknown>) =>
    req(`/api/follow-ups/${followUpId}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  updateAddendum: (addendumId: number, status: string) =>
    req(`/api/addendums/${addendumId}`, { method: 'PATCH', body: JSON.stringify({ status }) }),
  getLivingContext: (scope: 'global' | 'vendor', vendorId?: number) => {
    const params = new URLSearchParams({ scope });
    if (vendorId) params.set('vendor_id', String(vendorId));
    return req<{ content_md: string; token_estimate: number; sha256_hash: string }>(
      `/api/living-context?${params.toString()}`
    );
  },
  askAiInsights: (payload: { prompt: string; scope: 'global' | 'vendor'; vendor_id?: number; model: string }) =>
    req<{ answer: string; context_hash: string; token_estimate: number }>('/api/ai-insights', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getAuditLogs: (vendorId?: number) =>
    req<AuditLog[]>(`/api/audit-logs${vendorId ? `?vendor_id=${vendorId}` : ''}`),
  updateLivingContext: async (model = 'qwen3:8b') => {
    const res = await fetch('/api/living-context/update', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model }),
    });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  },
};
