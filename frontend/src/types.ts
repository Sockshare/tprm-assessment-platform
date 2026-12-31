export interface Vendor {
  id: number;
  name: string;
  industry: string;
  delivery_model: 'SaaS' | 'PaaS' | 'IaaS' | 'AI Application';
  lifecycle_status: string;
  inherent_risk_tier: string;
  business_owner: string;
  business_purpose: string;
  data_types: string[];
  data_flow_method: string;
  system_integration: string;
  communication_style: string;
  exit_strategy: string;
  next_review_date: string | null;
  cod_received: boolean;
  notes: string;
  latest_residual_risk?: string | null;
  latest_score?: number | null;
  open_gaps?: number;
}

export interface VendorContact {
  id: number;
  vendor_id: number;
  full_name: string;
  email: string;
  phone: string;
  side: 'External Vendor' | 'Internal Business';
  role: string;
  notes: string;
}

export interface Subprocessor {
  id: number;
  vendor_id: number;
  name: string;
  purpose: string;
  data_shared: string;
  region: string;
}

export interface TriggerEvent {
  id: number;
  vendor_id: number;
  event_type: string;
  description: string;
  requires_reassessment: boolean;
  resolved: boolean;
  event_date: string;
}

export interface Assessment {
  id: number;
  vendor_id: number;
  version_label: string;
  standards_selected: string[];
  model_used: string;
  overall_score: number;
  residual_risk: string;
  analyst_summary: string;
  decision: string;
  decision_rationale: string;
  analyst_signoff: string;
  sponsor_signoff: string;
  finalized_at: string | null;
  report_hash: string | null;
  created_at: string;
}

export interface EvidenceDocument {
  id: number;
  assessment_id: number;
  filename: string;
  doc_type: string;
  content_text: string;
  evidence_date: string | null;
  expiration_date: string | null;
  bridge_letter_required: boolean;
}

export interface Finding {
  id: number;
  assessment_id: number;
  standard_id: string;
  control_id: string;
  control_title: string;
  severity: 'Critical' | 'High' | 'Medium' | 'Low';
  ai_verdict: 'Met' | 'Partial' | 'Gap' | 'N/A';
  ai_location: string;
  ai_evidence_quote: string;
  ai_violation_explanation: string;
  final_verdict: 'Met' | 'Partial' | 'Gap' | 'N/A';
  evidence_present: boolean;
  evidence_source_type: string;
  analyst_explanation: string;
  attested_by_contact_id: number | null;
  attested_by_name?: string | null;
  overridden_by: string | null;
  overridden_at: string | null;
  remediation_sla_days: number;
  target_fix_date: string | null;
  exception_approved: boolean;
  exception_owner: string;
  compensating_control: string;
  exception_expires_at: string | null;
  vendor_id?: number;
  vendor_name?: string;
  business_owner?: string;
  version_label?: string;
  days_to_fix?: number | null;
}

export interface FollowUp {
  id: number;
  assessment_id: number;
  finding_id: number | null;
  owner_side: 'External Vendor' | 'Internal Business';
  assigned_contact_id: number | null;
  assigned_contact_name?: string | null;
  question: string;
  required_artifact: string;
  status: 'Open' | 'Pending Vendor' | 'Pending Business' | 'Resolved';
  due_date: string | null;
  next_followup_date: string | null;
  days_until_followup?: number | null;
  response_notes: string;
}

export interface ContractAddendum {
  id: number;
  assessment_id: number;
  clause_title: string;
  rationale: string;
  priority: string;
  status: 'Required' | 'Sent to Legal' | 'Executed';
}

export interface VendorDetail extends Vendor {
  contacts: VendorContact[];
  subprocessors: Subprocessor[];
  triggers: TriggerEvent[];
  assessments: Assessment[];
}

export interface AssessmentDetail extends Assessment {
  evidence_documents: EvidenceDocument[];
  findings: Finding[];
  follow_ups: FollowUp[];
  contract_addendums: ContractAddendum[];
}

export interface StandardControl {
  control_id: string;
  title: string;
  control_family: string;
  requirement: string;
  objectives: string[];
  baseline_tags: string[];
  default_severity: string;
  sla_days: number;
  delivery_models: string[];
  suggested_addendum: string;
}

export interface StandardCatalog {
  [standardId: string]: {
    standard_id: string;
    name: string;
    version: string;
    category: string;
    source: string;
    controls: StandardControl[];
  };
}

/** One standard without its controls, as returned by /api/standards/index. */
export interface StandardSummary {
  standard_id: string;
  name: string;
  version: string;
  category: string;
  source: string;
  control_count: number;
  control_families: string[];
  baseline_tags: string[];
}

export interface StandardFilters {
  standard_id?: string;
  search?: string;
  delivery_model?: string;
  control_family?: string;
  baseline_tag?: string;
}

export interface DashboardData {
  total_vendors: number;
  risk_counts: { Critical: number; High: number; Medium: number; Low: number };
  overdue_followups: number;
  concentration_risk: { name: string; vendor_count: number }[];
  vendors: Vendor[];
}

export interface AuditLog {
  id: number;
  vendor_id: number | null;
  assessment_id: number | null;
  actor: string;
  event_type: string;
  before_state: Record<string, unknown> | null;
  after_state: Record<string, unknown> | null;
  reason: string;
  sha256_hash: string;
  created_at: string;
}
