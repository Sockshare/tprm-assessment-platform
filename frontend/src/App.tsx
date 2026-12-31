import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import {
  ShieldCheck,
  LayoutDashboard,
  Building2,
  ClipboardCheck,
  ListChecks,
  Sparkles,
  BookOpen,
  History,
  Plus,
  Send,
  RefreshCw,
  Download,
  AlertTriangle,
  FileQuestion,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Sun,
  X,
  Settings,
  Loader2,
  Briefcase,
} from 'lucide-react';
import { api } from './api';
import AdminPanel from './AdminPanel';
import MarkdownView from './MarkdownView';
import QuestionnaireBuilder from './QuestionnaireBuilder';
import AnalystWorkbench from './AnalystWorkbench';
import AuditVerifyPanel from './AuditVerifyPanel';
import RiskExceptionPanel from './RiskExceptionPanel';
import CommandPalette, { type PaletteNavItem } from './CommandPalette';
import ExecutiveCharts from './ExecutiveCharts';
import InherentRiskScorer from './InherentRiskScorer';
import AsyncJobProgress, { type AssessmentJobState } from './AsyncJobProgress';
import EvidenceUploader from './EvidenceUploader';
import StandardsLibrary from './StandardsLibrary';
import type {
  AssessmentDetail,
  AuditLog,
  DashboardData,
  Finding,
  StandardSummary,
  VendorDetail,
} from './types';

type TabKey = 'dashboard' | 'vendor' | 'assessment' | 'followups' | 'ai' | 'questionnaires' | 'workbench' | 'standards' | 'audit' | 'admin';

const NAV_ITEMS: PaletteNavItem<TabKey>[] = [
  { key: 'dashboard', label: 'Executive Dashboard', group: 'Overview', icon: LayoutDashboard },
  { key: 'vendor', label: 'Vendors', group: 'Third-Party Risk', icon: Building2 },
  { key: 'assessment', label: 'Assessment & Findings', group: 'Third-Party Risk', icon: ClipboardCheck },
  { key: 'followups', label: 'Follow-Ups & Addendums', group: 'Third-Party Risk', icon: ListChecks },
  { key: 'questionnaires', label: 'Questionnaires', group: 'Third-Party Risk', icon: FileQuestion },
  { key: 'workbench', label: 'Analyst Workbench', group: 'Third Party Risk', icon: Briefcase },
  { key: 'ai', label: 'AI Insights', group: 'Governance & Assurance', icon: Sparkles },
  { key: 'standards', label: 'Standards Library', group: 'Governance & Assurance', icon: BookOpen },
  { key: 'audit', label: 'Audit Logs', group: 'Governance & Assurance', icon: History },
  { key: 'admin', label: 'Admin Panel', group: 'Governance & Assurance', icon: Settings },
];
const NAV_GROUPS = [...new Set(NAV_ITEMS.map((n) => n.group))];

const IS_MAC = /Mac|iPhone|iPad/.test(navigator.userAgent);
const NARROW_VIEWPORT = '(max-width: 900px)';

const readPref = (key: string) => {
  try { return localStorage.getItem(key); } catch { return null; }
};
const writePref = (key: string, value: string) => {
  try { localStorage.setItem(key, value); } catch { /* storage blocked: the choice lasts for this page only */ }
};

const DATA_TYPE_OPTIONS = ['PII', 'PCI', 'ePHI', 'Financial', 'Source Code', 'Confidential IP', 'Public'];

const LARGE_ASSESSMENT = 150;

const BADGE_CLASS = (val?: string | null) => {
  const v = (val || '').toLowerCase();
  if (v.includes('critical') || v === 'gap' || v === 'rejected') return 'badge badge-critical';
  if (v.includes('high') || v === 'partial') return 'badge badge-high';
  if (v.includes('medium') || v === 'pending' || v.includes('conditional')) return 'badge badge-medium';
  if (v.includes('low') || v === 'met' || v === 'approved' || v === 'resolved' || v === 'executed') return 'badge badge-low';
  return 'badge badge-info';
};

/** initialVendorId opens straight on that vendor, for links from the risk register. */
export default function App({ initialVendorId }: { initialVendorId?: number } = {}) {
  const [tab, setTab] = useState<TabKey>(initialVendorId ? 'vendor' : 'dashboard');
  const [theme, setTheme] = useState<'dark' | 'light'>(() => (readPref('tprm-theme') === 'light' ? 'light' : 'dark'));
  const [collapsed, setCollapsed] = useState(() => readPref('tprm-sidebar') === 'collapsed' || window.matchMedia(NARROW_VIEWPORT).matches);
  const [paletteOpen, setPaletteOpen] = useState(false);
  // The counter remounts the library, so picking the same standard twice still jumps to it.
  const [libraryTarget, setLibraryTarget] = useState({ id: 'TPRM_BASELINE', visit: 0 });
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [activeJob, setActiveJob] = useState<AssessmentJobState | null>(null);

  const [dashboard, setDashboard] = useState<DashboardData | null>(null);
  const [riskRegister, setRiskRegister] = useState<Finding[]>([]);
  const [fullRegister, setFullRegister] = useState<Finding[]>([]);
  const [severityFilter, setSeverityFilter] = useState('');
  const [tierFilter, setTierFilter] = useState('');
  const [standardsIndex, setStandardsIndex] = useState<StandardSummary[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);

  const [selectedVendorId, setSelectedVendorId] = useState<number | null>(initialVendorId ?? null);
  const [vendorDetail, setVendorDetail] = useState<VendorDetail | null>(null);
  const [selectedAssessmentId, setSelectedAssessmentId] = useState<number | null>(null);
  const [assessmentDetail, setAssessmentDetail] = useState<AssessmentDetail | null>(null);

  const [showNewVendor, setShowNewVendor] = useState(false);
  const [vForm, setVForm] = useState({
    name: '',
    industry: '',
    delivery_model: 'SaaS',
    inherent_risk_tier: 'Tier 1 - Critical',
    business_owner: '',
    business_purpose: '',
    data_types: ['PII'] as string[],
    data_flow_method: 'Bi-directional API',
    system_integration: 'SSO / IdP',
    communication_style: 'Shared Slack & Email',
    exit_strategy: '30-day data export + CoD',
    next_review_date: '',
  });

  const [cForm, setCForm] = useState({ full_name: '', email: '', phone: '', side: 'External Vendor', role: 'Security Lead' });
  const [sForm, setSForm] = useState({ name: '', purpose: '', data_shared: '', region: 'US-East' });
  const [tForm, setTForm] = useState({ event_type: 'Public Breach', description: '' });

  const [aForm, setAForm] = useState({
    version_label: 'v1 - Onboarding 2026',
    model_used: 'qwen3:8b',
    standards_selected: ['TPRM_BASELINE', 'SOC2', 'PRIVACY'] as string[],
    filename: 'vendor_security_packet.txt',
    doc_type: 'SOC 2 Type II',
    evidence_date: '',
    expiration_date: '',
    bridge_letter_required: false,
    content_text: '',
  });

  const [overrideTarget, setOverrideTarget] = useState<Finding | null>(null);
  const [exceptionTarget, setExceptionTarget] = useState<Finding | null>(null);
  const [overrideForm, setOverrideForm] = useState({
    final_verdict: 'Met',
    evidence_source_type: 'Phone Call / Verbal Attestation',
    analyst_explanation: '',
    attested_by_contact_id: '',
    actor: 'Julian Morrisette',
  });

  const [signoffForm, setSignoffForm] = useState({
    decision: 'Approved with Conditions',
    decision_rationale: '',
    analyst_signoff: 'Julian Morrisette',
    sponsor_signoff: '',
  });

  const [aiScope, setAiScope] = useState<'global' | 'vendor'>('global');
  const [aiModel, setAiModel] = useState('qwen3:8b');
  const [aiPrompt, setAiPrompt] = useState('');
  const [aiMessages, setAiMessages] = useState<{ role: 'user' | 'assistant'; text: string }[]>([]);
  const [livingDoc, setLivingDoc] = useState<{ content_md: string; token_estimate: number; sha256_hash: string } | null>(null);

  const selectedControlCount = standardsIndex
    .filter((s) => aForm.standards_selected.includes(s.standard_id))
    .reduce((sum, s) => sum + s.control_count, 0);

  // Long-running callbacks (job polling) outlive the render that created them, so they read these instead of stale state.
  const severityRef = useRef(severityFilter);
  const activeVendorRef = useRef(selectedVendorId);
  const dashboardRequest = useRef(0);

  const refreshDashboard = async () => {
    const request = ++dashboardRequest.current;
    const severity = severityRef.current;
    try {
      const [d, rr, all] = await Promise.all([
        api.getDashboard(),
        api.getRiskRegister(severity || undefined),
        severity ? api.getRiskRegister() : null,
      ]);
      if (request !== dashboardRequest.current) return;
      setDashboard(d);
      setRiskRegister(rr);
      setFullRegister(all ?? rr);
      if (!selectedVendorId && d.vendors.length > 0) setSelectedVendorId(d.vendors[0].id);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const refreshVendor = async (id: number) => {
    try {
      const vd = await api.getVendorDetail(id);
      const latest = vd.assessments.length > 0 ? await api.getAssessmentDetail(vd.assessments[0].id) : null;
      // The user may have switched vendor while this was loading.
      if (activeVendorRef.current !== id) return;
      setVendorDetail(vd);
      if (latest) {
        setSelectedAssessmentId(latest.id);
        setAssessmentDetail(latest);
      } else {
        setSelectedAssessmentId(null);
        setAssessmentDetail(null);
      }
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const refreshStandards = async () => {
    try {
      setStandardsIndex(await api.getStandardsIndex());
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const refreshAudit = async () => {
    try {
      setAuditLogs(await api.getAuditLogs());
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const refreshLivingContext = async () => {
    try {
      setLivingDoc(await api.getLivingContext(aiScope, aiScope === 'vendor' ? selectedVendorId || undefined : undefined));
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  useEffect(() => { refreshDashboard(); refreshStandards(); refreshAudit(); }, []);
  useEffect(() => { severityRef.current = severityFilter; refreshDashboard(); }, [severityFilter]);
  useEffect(() => { activeVendorRef.current = selectedVendorId; if (selectedVendorId) refreshVendor(selectedVendorId); }, [selectedVendorId]);
  useEffect(() => { if (tab === 'ai') refreshLivingContext(); if (tab === 'audit') refreshAudit(); }, [tab, aiScope, selectedVendorId]);

  useLayoutEffect(() => { document.documentElement.dataset.theme = theme; }, [theme]);
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((open) => !open);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const goTo = (key: TabKey) => {
    setTab(key);
    window.scrollTo(0, 0);
    if (window.matchMedia(NARROW_VIEWPORT).matches) setCollapsed(true);
  };

  const toggleTheme = () => {
    const next = theme === 'dark' ? 'light' : 'dark';
    setTheme(next);
    writePref('tprm-theme', next);
  };

  const toggleSidebar = () => {
    setCollapsed(!collapsed);
    writePref('tprm-sidebar', collapsed ? 'expanded' : 'collapsed');
  };

  const handleSelectCell = (tier: string, severity: string) => {
    const clearing = tierFilter === tier && severityFilter === severity;
    setTierFilter(clearing ? '' : tier);
    setSeverityFilter(clearing ? '' : severity);
  };

  const vendors = dashboard?.vendors ?? [];
  const visibleRegister = riskRegister.filter((r) =>
    (!severityFilter || r.severity === severityFilter) &&
    (!tierFilter || (!r.exception_approved && vendors.find((v) => v.id === r.vendor_id)?.inherent_risk_tier === tierFilter))
  );

  const handleCreateVendor = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!vForm.name.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const created = await api.createVendor({ ...vForm, next_review_date: vForm.next_review_date || null, actor: 'Julian Morrisette' });
      setShowNewVendor(false);
      setSelectedVendorId(created.id);
      await refreshDashboard();
      await refreshVendor(created.id);
      setTab('vendor');
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const handleRunAssessment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedVendorId || !aForm.content_text.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const startRes = await fetch(`/api/vendors/${selectedVendorId}/assessments/async`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          version_label: aForm.version_label,
          standards_selected: aForm.standards_selected,
          model_used: aForm.model_used,
          actor: 'Julian Morrisette',
          documents: [{
            filename: aForm.filename || 'evidence.txt',
            doc_type: aForm.doc_type,
            content_text: aForm.content_text,
            evidence_date: aForm.evidence_date || null,
            expiration_date: aForm.expiration_date || null,
            bridge_letter_required: aForm.bridge_letter_required,
          }],
        }),
      });
      if (!startRes.ok) throw new Error(await startRes.text());
      const { job_id } = await startRes.json();
      setActiveJob({
        job_id,
        status: 'queued',
        total_controls: 0,
        completed_controls: 0,
        current_control: 'Starting Ollama job...',
        assessment_id: null,
        error: null,
      });

      const poll = window.setInterval(async () => {
        try {
          const r = await fetch(`/api/assessment-jobs/${job_id}`);
          if (!r.ok) return;
          const job: AssessmentJobState = await r.json();
          setActiveJob(job);
          if (job.status === 'completed' || job.status === 'failed' || job.status === 'cancelled') {
            window.clearInterval(poll);
            setLoading(false);
            if (job.assessment_id) {
              if (activeVendorRef.current === selectedVendorId) setSelectedAssessmentId(job.assessment_id);
              await refreshVendor(selectedVendorId);
              await refreshDashboard();
            }
          }
        } catch {
          // keep polling on transient hiccup
        }
      }, 1500);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
      setLoading(false);
    }
  };

  const handleCancelJob = async () => {
    if (!activeJob) return;
    await fetch(`/api/assessment-jobs/${activeJob.job_id}/cancel`, { method: 'POST' });
  };

  const handleOverrideSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!overrideTarget) return;
    setLoading(true);
    try {
      await api.overrideFinding(overrideTarget.id, {
        final_verdict: overrideForm.final_verdict,
        evidence_present: overrideForm.final_verdict === 'Met',
        evidence_source_type: overrideForm.evidence_source_type,
        analyst_explanation: overrideForm.analyst_explanation,
        attested_by_contact_id: overrideForm.attested_by_contact_id ? Number(overrideForm.attested_by_contact_id) : null,
        actor: overrideForm.actor,
      });
      setOverrideTarget(null);
      if (selectedAssessmentId) setAssessmentDetail(await api.getAssessmentDetail(selectedAssessmentId));
      await refreshDashboard();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const handleSignoff = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedAssessmentId) return;
    setLoading(true);
    try {
      await api.signoffAssessment(selectedAssessmentId, { ...signoffForm, actor: signoffForm.analyst_signoff || 'Analyst' });
      setAssessmentDetail(await api.getAssessmentDetail(selectedAssessmentId));
      await refreshDashboard();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const handleAskAi = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!aiPrompt.trim()) return;
    const q = aiPrompt.trim();
    setAiMessages((prev) => [...prev, { role: 'user', text: q }]);
    setAiPrompt('');
    setLoading(true);
    try {
      const res = await api.askAiInsights({
        prompt: q,
        scope: aiScope,
        vendor_id: aiScope === 'vendor' ? selectedVendorId || undefined : undefined,
        model: aiModel,
      });
      setAiMessages((prev) => [...prev, { role: 'assistant', text: `${res.answer}\n\n[Grounded Context SHA-256: ${res.context_hash.slice(0, 12)}… | ~${res.token_estimate} tokens]` }]);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const exportExecutiveReport = () => {
    if (!vendorDetail || !assessmentDetail) return;
    const lines = [
      `# Executive TPRM Risk Report — ${vendorDetail.name}`,
      `Assessment: ${assessmentDetail.version_label} | Model: ${assessmentDetail.model_used}`,
      `Overall Score: ${assessmentDetail.overall_score}% | Residual Risk: ${assessmentDetail.residual_risk}`,
      `Governance Decision: ${assessmentDetail.decision} | SHA-256: ${assessmentDetail.report_hash || 'Pending'}`,
      ``,
      `## Findings (${assessmentDetail.findings.length})`,
      ...assessmentDetail.findings.map(
        (f) => `- [${f.severity}] ${f.standard_id} ${f.control_id} (${f.control_title}): Final=${f.final_verdict} (AI=${f.ai_verdict})` +
          (f.analyst_explanation ? ` | Override (${f.evidence_source_type}): ${f.analyst_explanation}` : ` | ${f.ai_violation_explanation}`)
      ),
    ];
    const blob = new Blob([lines.join('\n')], { type: 'text/markdown' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${vendorDetail.name.replace(/\s+/g, '_')}_TPRM_Report.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const toggleArrayValue = (arr: string[], val: string) =>
    arr.includes(val) ? arr.filter((x) => x !== val) : [...arr, val];

  const [updatingContext, setUpdatingContext] = useState(false);
  const [contextUpdateMsg, setContextUpdateMsg] = useState<string | null>(null);

  const handleUpdateContext = async () => {
    setUpdatingContext(true);
    setContextUpdateMsg(null);
    try {
      const res = await fetch('/api/living-context/update', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model: aiModel || 'qwen3:8b' }),
      });
      if (!res.ok) throw new Error(await res.text());
      const data = await res.json();
      setLivingDoc({
        content_md: data.content_md || '',
        token_estimate: data.token_estimate || Math.ceil((data.content_md || '').length / 4),
        sha256_hash: data.sha256_hash || 'updated',
      });
      
      setContextUpdateMsg(`Context updated by ${data.model} (${Number(data.chars || 0).toLocaleString()} chars)`);
    } catch (e: unknown) {
      setContextUpdateMsg(`Update failed: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setUpdatingContext(false);
    }
  };

  return (
    <div className={`app-shell ${collapsed ? 'sidebar-collapsed' : ''}`}>
      <aside className="sidebar">
        <div className="brand">
          <ShieldCheck size={24} color="var(--accent)" aria-hidden />
          <div className="sidebar-text">
            <div>TPRM Workbench</div>
            <div className="brand-sub">SHA-256 Auditable Ledger</div>
          </div>
        </div>
        <nav className="sidebar-nav" aria-label="Main">
          {NAV_GROUPS.map((group) => (
            <div key={group} className="nav-group" role="group" aria-label={group}>
              <div className="nav-group-label"><span className="sidebar-text">{group}</span></div>
              {NAV_ITEMS.filter((n) => n.group === group).map(({ key, label, icon: Icon }) => (
                <button key={key} className={`nav-item ${tab === key ? 'active' : ''}`} aria-current={tab === key ? 'page' : undefined} aria-label={label} title={collapsed ? label : undefined} onClick={() => goTo(key)}>
                  <Icon size={18} aria-hidden /> <span className="sidebar-text">{label}</span>
                </button>
              ))}
            </div>
          ))}
        </nav>
        <button className="nav-item sidebar-toggle" aria-expanded={!collapsed} aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} title={collapsed ? 'Expand sidebar' : undefined} onClick={toggleSidebar}>
          {collapsed ? <PanelLeftOpen size={18} aria-hidden /> : <PanelLeftClose size={18} aria-hidden />} <span className="sidebar-text">Collapse</span>
        </button>
      </aside>

      <header className="topbar">
        <h1 className="page-title">{NAV_ITEMS.find((n) => n.key === tab)?.label}</h1>
        {vendors.length > 0 && (
          <label className="vendor-pill" title="Switch active vendor">
            <Building2 size={14} aria-hidden />
            <span className="vendor-pill-label">Active vendor</span>
            <select aria-label="Active vendor" value={selectedVendorId || ''} onChange={(e) => setSelectedVendorId(Number(e.target.value))}>
              {vendors.map((v) => <option key={v.id} value={v.id}>{v.name} ({v.delivery_model})</option>)}
            </select>
          </label>
        )}
        <div className="topbar-actions">
          <button className="search-trigger" aria-label="Search" aria-keyshortcuts="Meta+K Control+K" onClick={() => setPaletteOpen(true)}>
            <Search size={15} aria-hidden /> <span>Search...</span> <kbd>{IS_MAC ? '⌘K' : 'Ctrl K'}</kbd>
          </button>
          <button className="btn btn-icon" aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`} title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`} onClick={toggleTheme}>
            {theme === 'dark' ? <Sun size={16} aria-hidden /> : <Moon size={16} aria-hidden />}
          </button>
          <button className="btn btn-primary" aria-label="New Vendor" onClick={() => { setShowNewVendor(true); goTo('vendor'); }}>
            <Plus size={15} aria-hidden /> <span className="btn-label">New Vendor</span>
          </button>
        </div>
      </header>

      {paletteOpen && (
        <CommandPalette
          navItems={NAV_ITEMS}
          vendors={vendors}
          standards={standardsIndex}
          activeVendorId={selectedVendorId}
          onNavigate={goTo}
          onSelectVendor={setSelectedVendorId}
          onSelectStandard={(id) => { setLibraryTarget((prev) => ({ id, visit: prev.visit + 1 })); goTo('standards'); }}
          onClose={() => setPaletteOpen(false)}
        />
      )}

      <main className="main-content">
        {error && (
          <div className="alert-banner">
            <strong>Error:</strong> {error}{' '}
            <button className="btn btn-sm" style={{ marginLeft: '0.75rem' }} onClick={() => setError(null)}>Dismiss</button>
          </div>
        )}

        {tab === 'dashboard' && dashboard && (
          <>
            <div className="grid-4">
              <div className="kpi-card"><div className="kpi-label">Active Vendors</div><div className="kpi-value">{dashboard.total_vendors}</div></div>
              <div className="kpi-card"><div className="kpi-label">Open Critical / High Risks</div><div className="kpi-value" style={{ color: 'var(--critical-text)' }}>{dashboard.risk_counts.Critical} / {dashboard.risk_counts.High}</div></div>
              <div className="kpi-card"><div className="kpi-label">Open Medium / Low Risks</div><div className="kpi-value" style={{ color: 'var(--medium-text)' }}>{dashboard.risk_counts.Medium} / {dashboard.risk_counts.Low}</div></div>
              <div className="kpi-card"><div className="kpi-label">Overdue Follow-Ups</div><div className="kpi-value" style={{ color: dashboard.overdue_followups > 0 ? 'var(--critical-text)' : 'var(--low-text)' }}>{dashboard.overdue_followups}</div></div>
            </div>

            {dashboard.concentration_risk.length > 0 && (
              <div className="card">
                <div className="card-header"><h3 className="card-title"><AlertTriangle size={16} color="#f97316" /> 4th-Party Concentration Risk</h3></div>
                <div className="chip-group">
                  {dashboard.concentration_risk.map((c) => (
                    <span key={c.name} className="badge badge-high">{c.name} — shared by {c.vendor_count} vendors</span>
                  ))}
                </div>
              </div>
            )}

            <ExecutiveCharts vendors={vendors} register={fullRegister} tierFilter={tierFilter} severityFilter={severityFilter} onSelectCell={handleSelectCell} />

            <div className="card">
              <div className="card-header">
                <h3 className="card-title">Master Risk Register (All Open Gaps & Partials)</h3>
                <div className="card-actions">
                  {tierFilter && <button className="chip selected" aria-label={`Clear filter: ${tierFilter}`} onClick={() => setTierFilter('')}>{tierFilter} • open only <X size={12} aria-hidden /></button>}
                  <select aria-label="Filter by severity" value={severityFilter} onChange={(e) => setSeverityFilter(e.target.value)}>
                    <option value="">All Severities</option><option value="Critical">Critical</option><option value="High">High</option><option value="Medium">Medium</option><option value="Low">Low</option>
                  </select>
                  <a className="btn btn-primary btn-sm" href="/api/risk-register/export/xlsx" target="_blank" rel="noreferrer"><Download size={14} /> Export POA&amp;M (.xlsx)</a>
                </div>
              </div>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Vendor</th><th>Control</th><th>Severity</th><th>Verdict</th><th>Target Fix</th><th>Days Remaining</th><th>Exception</th></tr></thead>
                  <tbody>
                    {visibleRegister.map((r) => (
                      <tr key={r.id}>
                        <td><strong>{r.vendor_name}</strong><div className="muted">{r.business_owner}</div></td>
                        <td><span className="mono">{r.standard_id} {r.control_id}</span><div>{r.control_title}</div></td>
                        <td><span className={BADGE_CLASS(r.severity)}>{r.severity}</span></td>
                        <td><span className={BADGE_CLASS(r.final_verdict)}>{r.final_verdict}</span></td>
                        <td>{r.target_fix_date || '—'}</td>
                        <td>{r.days_to_fix != null ? <span className={r.days_to_fix < 0 ? 'badge badge-critical' : r.days_to_fix <= 7 ? 'badge badge-medium' : 'badge badge-low'}>{r.days_to_fix < 0 ? `${Math.abs(r.days_to_fix)}d overdue` : `${r.days_to_fix}d left`}</span> : '—'}</td>
                        <td>{r.exception_approved ? <span className="badge badge-info">Accepted</span> : '—'}</td>
                      </tr>
                    ))}
                    {visibleRegister.length === 0 && <tr><td colSpan={7} className="muted">{severityFilter || tierFilter ? 'No risks match these filters.' : 'No open risks recorded yet.'}</td></tr>}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <h3 className="card-title">Vendor Portfolio Overview</h3>
                <button className="btn btn-sm" onClick={refreshDashboard}><RefreshCw size={13} /> Refresh</button>
              </div>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Vendor</th><th>Model</th><th>Business Owner</th><th>Lifecycle</th><th>Inherent Tier</th><th>Residual Risk</th><th>Score</th><th>Open Gaps</th></tr></thead>
                  <tbody>
                    {dashboard.vendors.map((v) => (
                      <tr key={v.id} style={{ cursor: 'pointer' }} onClick={() => { setSelectedVendorId(v.id); goTo('vendor'); }}>
                        <td><strong>{v.name}</strong></td>
                        <td><span className="badge badge-info">{v.delivery_model}</span></td>
                        <td>{v.business_owner || '—'}</td>
                        <td>{v.lifecycle_status}</td>
                        <td>{v.inherent_risk_tier}</td>
                        <td><span className={BADGE_CLASS(v.latest_residual_risk)}>{v.latest_residual_risk || 'Pending'}</span></td>
                        <td>{v.latest_score != null ? `${v.latest_score}%` : '—'}</td>
                        <td>{v.open_gaps ?? 0}</td>
                      </tr>
                    ))}
                    {dashboard.vendors.length === 0 && <tr><td colSpan={8} className="muted">No vendors yet. Click "+ New Vendor" to start intake.</td></tr>}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        )}

        {tab === 'vendor' && (
          <>
            <InherentRiskScorer />
            {showNewVendor && (
              <div className="card">
                <div className="card-header">
                  <h3 className="card-title">New Vendor & Internal Business Intake</h3>
                  <button className="btn btn-sm" onClick={() => setShowNewVendor(false)}>Cancel</button>
                </div>
                <form onSubmit={handleCreateVendor}>
                  <div className="form-grid">
                    <div className="field"><label>Vendor Name *</label><input required value={vForm.name} onChange={(e) => setVForm({ ...vForm, name: e.target.value })} placeholder="e.g., Acme AI Analytics" /></div>
                    <div className="field"><label>Industry</label><input value={vForm.industry} onChange={(e) => setVForm({ ...vForm, industry: e.target.value })} /></div>
                    <div className="field"><label>Delivery Model</label><select value={vForm.delivery_model} onChange={(e) => setVForm({ ...vForm, delivery_model: e.target.value })}><option>SaaS</option><option>PaaS</option><option>IaaS</option><option>AI Application</option></select></div>
                    <div className="field"><label>Inherent Risk Tier</label><select value={vForm.inherent_risk_tier} onChange={(e) => setVForm({ ...vForm, inherent_risk_tier: e.target.value })}><option>Tier 1 - Critical</option><option>Tier 2 - High</option><option>Tier 3 - Medium</option><option>Tier 4 - Low</option></select></div>
                    <div className="field"><label>Internal Business Owner</label><input value={vForm.business_owner} onChange={(e) => setVForm({ ...vForm, business_owner: e.target.value })} /></div>
                    <div className="field"><label>Data Flow Method</label><input value={vForm.data_flow_method} onChange={(e) => setVForm({ ...vForm, data_flow_method: e.target.value })} /></div>
                    <div className="field"><label>System Integration</label><input value={vForm.system_integration} onChange={(e) => setVForm({ ...vForm, system_integration: e.target.value })} /></div>
                    <div className="field"><label>Communication Style</label><input value={vForm.communication_style} onChange={(e) => setVForm({ ...vForm, communication_style: e.target.value })} /></div>
                    <div className="field"><label>Next Review Date</label><input type="date" value={vForm.next_review_date} onChange={(e) => setVForm({ ...vForm, next_review_date: e.target.value })} /></div>
                  </div>
                  <div className="field" style={{ marginTop: '0.8rem' }}>
                    <label>Data Types Sent</label>
                    <div className="chip-group">
                      {DATA_TYPE_OPTIONS.map((dt) => (
                        <button type="button" key={dt} className={`chip ${vForm.data_types.includes(dt) ? 'selected' : ''}`} onClick={() => setVForm({ ...vForm, data_types: toggleArrayValue(vForm.data_types, dt) })}>{dt}</button>
                      ))}
                    </div>
                  </div>
                  <div className="field" style={{ marginTop: '0.8rem' }}><label>Internal Business Purpose</label><textarea rows={2} value={vForm.business_purpose} onChange={(e) => setVForm({ ...vForm, business_purpose: e.target.value })} /></div>
                  <div style={{ marginTop: '1rem' }}><button className="btn btn-primary" disabled={loading}>{loading ? 'Saving...' : 'Create Vendor Record'}</button></div>
                </form>
              </div>
            )}

            {vendorDetail ? (
              <div className="grid-2">
                <div className="card">
                  <div className="card-header"><h3 className="card-title">{vendorDetail.name}</h3><span className="badge badge-info">{vendorDetail.delivery_model} • {vendorDetail.lifecycle_status}</span></div>
                  <p className="muted">{vendorDetail.business_purpose || 'No business purpose documented.'}</p>
                  <table><tbody>
                    <tr><th>Business Owner</th><td>{vendorDetail.business_owner || '—'}</td></tr>
                    <tr><th>Inherent Risk</th><td>{vendorDetail.inherent_risk_tier}</td></tr>
                    <tr><th>Data Types</th><td>{(vendorDetail.data_types || []).join(', ') || '—'}</td></tr>
                    <tr><th>Data Flow</th><td>{vendorDetail.data_flow_method || '—'}</td></tr>
                    <tr><th>Integration</th><td>{vendorDetail.system_integration || '—'}</td></tr>
                    <tr><th>Comms Style</th><td>{vendorDetail.communication_style || '—'}</td></tr>
                  </tbody></table>
                </div>

                <div className="card">
                  <div className="card-header"><h3 className="card-title">Attached Contacts (Vendor & Business)</h3></div>
                  <div className="table-wrap" style={{ marginBottom: '0.8rem' }}>
                    <table>
                      <thead><tr><th>Name</th><th>Side</th><th>Role</th><th>Contact</th></tr></thead>
                      <tbody>{vendorDetail.contacts.map((c) => (<tr key={c.id}><td><strong>{c.full_name}</strong></td><td><span className="badge badge-info">{c.side}</span></td><td>{c.role}</td><td className="muted">{c.email} {c.phone}</td></tr>))}</tbody>
                    </table>
                  </div>
                  <form className="form-grid" onSubmit={async (e) => { e.preventDefault(); if (!cForm.full_name.trim()) return; await api.addContact(vendorDetail.id, cForm); setCForm({ full_name: '', email: '', phone: '', side: 'External Vendor', role: 'Security Lead' }); refreshVendor(vendorDetail.id); }}>
                    <input placeholder="Full Name" value={cForm.full_name} onChange={(e) => setCForm({ ...cForm, full_name: e.target.value })} required />
                    <input placeholder="Email" value={cForm.email} onChange={(e) => setCForm({ ...cForm, email: e.target.value })} />
                    <select value={cForm.side} onChange={(e) => setCForm({ ...cForm, side: e.target.value })}><option>External Vendor</option><option>Internal Business</option></select>
                    <input placeholder="Role" value={cForm.role} onChange={(e) => setCForm({ ...cForm, role: e.target.value })} />
                    <button className="btn btn-primary btn-sm">Add Contact</button>
                  </form>
                </div>

                <div className="card">
                  <div className="card-header"><h3 className="card-title">4th-Party Subprocessors</h3></div>
                  <div className="table-wrap" style={{ marginBottom: '0.8rem' }}>
                    <table>
                      <thead><tr><th>Subprocessor</th><th>Purpose</th><th>Data</th><th>Region</th></tr></thead>
                      <tbody>{vendorDetail.subprocessors.map((s) => (<tr key={s.id}><td><strong>{s.name}</strong></td><td>{s.purpose}</td><td>{s.data_shared}</td><td>{s.region}</td></tr>))}</tbody>
                    </table>
                  </div>
                  <form className="form-grid" onSubmit={async (e) => { e.preventDefault(); if (!sForm.name.trim()) return; await api.addSubprocessor(vendorDetail.id, sForm); setSForm({ name: '', purpose: '', data_shared: '', region: 'US-East' }); refreshVendor(vendorDetail.id); refreshDashboard(); }}>
                    <input placeholder="Subprocessor (AWS, OpenAI...)" value={sForm.name} onChange={(e) => setSForm({ ...sForm, name: e.target.value })} required />
                    <input placeholder="Purpose" value={sForm.purpose} onChange={(e) => setSForm({ ...sForm, purpose: e.target.value })} />
                    <input placeholder="Data Shared" value={sForm.data_shared} onChange={(e) => setSForm({ ...sForm, data_shared: e.target.value })} />
                    <button className="btn btn-primary btn-sm">Add Subprocessor</button>
                  </form>
                </div>

                <div className="card">
                  <div className="card-header"><h3 className="card-title">Ad-Hoc Trigger Events</h3></div>
                  <div className="table-wrap" style={{ marginBottom: '0.8rem' }}>
                    <table>
                      <thead><tr><th>Date</th><th>Type</th><th>Description</th></tr></thead>
                      <tbody>{vendorDetail.triggers.map((t) => (<tr key={t.id}><td>{t.event_date}</td><td><span className="badge badge-high">{t.event_type}</span></td><td>{t.description}</td></tr>))}</tbody>
                    </table>
                  </div>
                  <form className="form-grid" onSubmit={async (e) => { e.preventDefault(); if (!tForm.description.trim()) return; await api.addTrigger(vendorDetail.id, tForm); setTForm({ event_type: 'Public Breach', description: '' }); refreshVendor(vendorDetail.id); }}>
                    <select value={tForm.event_type} onChange={(e) => setTForm({ ...tForm, event_type: e.target.value })}><option>Public Breach</option><option>M&A / Acquisition</option><option>Scope Expansion</option><option>SLA Failure</option></select>
                    <input placeholder="Trigger details..." value={tForm.description} onChange={(e) => setTForm({ ...tForm, description: e.target.value })} required />
                    <button className="btn btn-primary btn-sm">Log Trigger</button>
                  </form>
                </div>
              </div>
            ) : <div className="card muted">Select or create a vendor to view its profile.</div>}
          </>
        )}

        {tab === 'assessment' && (
          <>
            <div className="card">
              <div className="card-header"><h3 className="card-title">Run New Ollama Compliance Assessment</h3><span className="muted">Target: {vendorDetail?.name || 'No vendor selected'}</span></div>
              <form onSubmit={handleRunAssessment}>
                <EvidenceUploader
                  onParsed={(d) =>
                    setAForm((prev) => ({
                      ...prev,
                      filename: d.filename,
                      doc_type: d.doc_type,
                      content_text: prev.content_text
                        ? `${prev.content_text}\n\n===== ${d.filename} (SHA-256: ${d.sha256_hash.slice(0, 12)}) =====\n${d.content_text}`
                        : d.content_text,
                    }))
                  }
                />
                <div className="form-grid">
                  <div className="field"><label>Version Label</label><input value={aForm.version_label} onChange={(e) => setAForm({ ...aForm, version_label: e.target.value })} /></div>
                  <div className="field"><label>Local Ollama Model</label><input value={aForm.model_used} onChange={(e) => setAForm({ ...aForm, model_used: e.target.value })} /></div>
                  <div className="field"><label>Evidence Filename</label><input value={aForm.filename} onChange={(e) => setAForm({ ...aForm, filename: e.target.value })} /></div>
                  <div className="field"><label>Document Type</label><select value={aForm.doc_type} onChange={(e) => setAForm({ ...aForm, doc_type: e.target.value })}><option>SOC 2 Type II</option><option>PCI AoC</option><option>SIG / CAIQ</option><option>DPA</option><option>Security Policy</option><option>Pen Test</option></select></div>
                  <div className="field"><label>Evidence Expiration Date</label><input type="date" value={aForm.expiration_date} onChange={(e) => setAForm({ ...aForm, expiration_date: e.target.value })} /></div>
                </div>
                <div className="field" style={{ marginTop: '0.8rem' }}>
                  <label>Select Compliance Standards</label>
                  <div className="chip-group">
                    {standardsIndex.map((s) => (
                      <button type="button" key={s.standard_id} title={`${s.name} (${s.version})`} className={`chip ${aForm.standards_selected.includes(s.standard_id) ? 'selected' : ''}`} onClick={() => setAForm({ ...aForm, standards_selected: toggleArrayValue(aForm.standards_selected, s.standard_id) })}>{s.standard_id} <span className="muted">{s.control_count}</span></button>
                    ))}
                  </div>
                  <div className={selectedControlCount > LARGE_ASSESSMENT ? 'alert-banner' : 'muted'} style={{ marginTop: '0.4rem', marginBottom: 0 }}>
                    {selectedControlCount.toLocaleString()} controls selected.
                    {selectedControlCount > LARGE_ASSESSMENT && ' Each control is a separate Ollama call, run one after another, so this assessment may take hours. Consider fewer standards.'}
                  </div>
                </div>
                <div className="field" style={{ marginTop: '0.8rem' }}><label>Paste Vendor Evidence / Policy / Questionnaire Text</label><textarea rows={6} required value={aForm.content_text} onChange={(e) => setAForm({ ...aForm, content_text: e.target.value })} placeholder="Paste vendor SOC 2 summary, security policy, DPA excerpt, or SIG answers here..." /></div>
                <div style={{ marginTop: '0.9rem' }}><button className="btn btn-primary" disabled={loading || !selectedVendorId}>{loading ? 'Evaluating with Ollama...' : 'Run Ollama Assessment'}</button></div>
              </form>
            </div>

            <AsyncJobProgress job={activeJob} onCancel={handleCancelJob} onDismiss={() => setActiveJob(null)} />

            {assessmentDetail && (
              <>
                <div className="card">
                  <div className="card-header">
                    <h3 className="card-title">Findings — {assessmentDetail.version_label} <span className="muted">{assessmentDetail.overall_score}%</span> <span className={BADGE_CLASS(assessmentDetail.residual_risk)}>{assessmentDetail.residual_risk}</span></h3>
                    <div className="card-actions">
                      <a className="btn btn-primary btn-sm" href={`/api/assessments/${assessmentDetail.id}/export/pdf`} target="_blank" rel="noreferrer"><Download size={14} /> Executive PDF</a>
                      <button className="btn btn-sm" onClick={exportExecutiveReport}><Download size={14} /> Export Report (.md)</button>
                    </div>
                  </div>
                  <div className="table-wrap">
                    <table>
                      <thead><tr><th>Control</th><th>Severity</th><th>AI Verdict</th><th>Final Verdict</th><th>Citation & Explanation</th><th>HITL Action</th></tr></thead>
                      <tbody>
                        {assessmentDetail.findings.map((f) => (
                          <tr key={f.id}>
                            <td><div className="mono">{f.standard_id} {f.control_id}</div><strong>{f.control_title}</strong></td>
                            <td><span className={BADGE_CLASS(f.severity)}>{f.severity}</span></td>
                            <td><span className={BADGE_CLASS(f.ai_verdict)}>{f.ai_verdict}</span></td>
                            <td><span className={BADGE_CLASS(f.final_verdict)}>{f.final_verdict}</span></td>
                            <td>
                              <div className="mono muted">{f.ai_location}</div>
                              <div>{f.ai_violation_explanation}</div>
                              {f.analyst_explanation && <div style={{ marginTop: '0.35rem', color: 'var(--low-text)' }}><strong>HITL Override ({f.evidence_source_type}):</strong> {f.analyst_explanation}{f.attested_by_name ? ` — Attested by ${f.attested_by_name}` : ''}</div>}
                              {f.exception_approved && <div style={{ marginTop: '0.35rem', color: 'var(--high-text)' }}><strong>Risk Exception Approved</strong> (Owner: {f.exception_owner || 'Unassigned'}{f.exception_expires_at ? ` • Expires ${f.exception_expires_at}` : ''}): {f.compensating_control}</div>}
                            </td>
                            <td><div className="card-actions"><button className="btn btn-sm" onClick={() => { setOverrideTarget(f); setOverrideForm({ final_verdict: f.final_verdict, evidence_source_type: f.evidence_source_type || 'Phone Call / Verbal Attestation', analyst_explanation: f.analyst_explanation || '', attested_by_contact_id: f.attested_by_contact_id ? String(f.attested_by_contact_id) : '', actor: 'Julian Morrisette' }); }}>Override</button>{(f.final_verdict === 'Gap' || f.final_verdict === 'Partial') && <button className="btn btn-sm" onClick={() => setExceptionTarget(f)}>Exception</button>}</div></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                {exceptionTarget && (
                  <RiskExceptionPanel
                    finding={exceptionTarget}
                    onClose={() => setExceptionTarget(null)}
                    onSaved={async () => {
                      if (selectedAssessmentId) {
                        setAssessmentDetail(await api.getAssessmentDetail(selectedAssessmentId));
                      }
                      await refreshDashboard();
                    }}
                  />
                )}

                {overrideTarget && (
                  <div className="card" style={{ borderColor: '#3b82f6' }}>
                    <div className="card-header"><h3 className="card-title">HITL Override — {overrideTarget.standard_id} {overrideTarget.control_id}</h3><button className="btn btn-sm" onClick={() => setOverrideTarget(null)}>Cancel</button></div>
                    <form onSubmit={handleOverrideSubmit} className="form-grid">
                      <div className="field"><label>Final Verdict</label><select value={overrideForm.final_verdict} onChange={(e) => setOverrideForm({ ...overrideForm, final_verdict: e.target.value })}><option>Met</option><option>Partial</option><option>Gap</option><option>N/A</option></select></div>
                      <div className="field"><label>Evidence Source</label><select value={overrideForm.evidence_source_type} onChange={(e) => setOverrideForm({ ...overrideForm, evidence_source_type: e.target.value })}><option>Phone Call / Verbal Attestation</option><option>Live Screen-Share</option><option>Follow-Up Email</option><option>Uploaded Document</option></select></div>
                      <div className="field"><label>Attested By Contact</label><select value={overrideForm.attested_by_contact_id} onChange={(e) => setOverrideForm({ ...overrideForm, attested_by_contact_id: e.target.value })}><option value="">None / Unspecified</option>{(vendorDetail?.contacts || []).map((c) => (<option key={c.id} value={c.id}>{c.full_name} ({c.role})</option>))}</select></div>
                      <div className="field" style={{ gridColumn: '1 / -1' }}><label>Analyst Explanation / Audit Rationale</label><textarea required rows={2} value={overrideForm.analyst_explanation} onChange={(e) => setOverrideForm({ ...overrideForm, analyst_explanation: e.target.value })} /></div>
                      <button className="btn btn-primary" disabled={loading}>Save Auditable Override</button>
                    </form>
                  </div>
                )}

                <div className="card">
                  <div className="card-header"><h3 className="card-title">Final Governance Sign-Off (Go / No-Go Gate)</h3><span className={BADGE_CLASS(assessmentDetail.decision)}>{assessmentDetail.decision}</span></div>
                  <form onSubmit={handleSignoff} className="form-grid">
                    <div className="field"><label>Disposition</label><select value={signoffForm.decision} onChange={(e) => setSignoffForm({ ...signoffForm, decision: e.target.value })}><option>Approved</option><option>Approved with Conditions</option><option>Rejected</option></select></div>
                    <div className="field"><label>Analyst Sign-Off</label><input required value={signoffForm.analyst_signoff} onChange={(e) => setSignoffForm({ ...signoffForm, analyst_signoff: e.target.value })} /></div>
                    <div className="field"><label>Business Sponsor Sign-Off</label><input required value={signoffForm.sponsor_signoff} onChange={(e) => setSignoffForm({ ...signoffForm, sponsor_signoff: e.target.value })} /></div>
                    <div className="field" style={{ gridColumn: '1 / -1' }}><label>Final Rationale</label><textarea required rows={2} value={signoffForm.decision_rationale} onChange={(e) => setSignoffForm({ ...signoffForm, decision_rationale: e.target.value })} /></div>
                    <button className="btn btn-primary" disabled={loading}>Lock Final Governance Decision (SHA-256)</button>
                  </form>
                </div>
              </>
            )}
          </>
        )}

        {tab === 'followups' && (
          assessmentDetail ? (
            <div className="grid-2">
              <div className="card">
                <div className="card-header"><h3 className="card-title">Follow-Ups & POA&M Tracker</h3></div>
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>Owner</th><th>Question</th><th>Next Check-In</th><th>Status</th></tr></thead>
                    <tbody>
                      {assessmentDetail.follow_ups.map((fu) => (
                        <tr key={fu.id}>
                          <td><span className="badge badge-info">{fu.owner_side}</span></td>
                          <td>{fu.question}</td>
                          <td>{fu.next_followup_date || '—'}</td>
                          <td><select value={fu.status} onChange={async (e) => { await api.updateFollowUp(fu.id, { status: e.target.value, response_notes: fu.response_notes }); setAssessmentDetail(await api.getAssessmentDetail(assessmentDetail.id)); refreshDashboard(); }}><option>Open</option><option>Pending Vendor</option><option>Pending Business</option><option>Resolved</option></select></td>
                        </tr>
                      ))}
                      {assessmentDetail.follow_ups.length === 0 && <tr><td colSpan={4} className="muted">No follow-ups generated for this assessment.</td></tr>}
                    </tbody>
                  </table>
                </div>
              </div>
              <div className="card">
                <div className="card-header"><h3 className="card-title">Required Legal Contract Addendums</h3></div>
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>Clause</th><th>Priority</th><th>Status</th></tr></thead>
                    <tbody>
                      {assessmentDetail.contract_addendums.map((add) => (
                        <tr key={add.id}>
                          <td><strong>{add.clause_title}</strong><div className="muted">{add.rationale}</div></td>
                          <td><span className={BADGE_CLASS(add.priority)}>{add.priority}</span></td>
                          <td><select value={add.status} onChange={async (e) => { await api.updateAddendum(add.id, e.target.value); setAssessmentDetail(await api.getAssessmentDetail(assessmentDetail.id)); }}><option>Required</option><option>Sent to Legal</option><option>Executed</option></select></td>
                        </tr>
                      ))}
                      {assessmentDetail.contract_addendums.length === 0 && <tr><td colSpan={3} className="muted">No contract addendums required.</td></tr>}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          ) : <div className="card muted">Run an assessment first to manage follow-ups and contract addendums.</div>
        )}

        {tab === 'ai' && (
          <div className="grid-2">
            <div className="card">
              <div className="card-header">
                <h3 className="card-title"><Sparkles size={16} color="#3b82f6" /> Local Ollama AI Insights</h3>
                <div style={{ display: 'flex', gap: '0.5rem' }}>
                  <select value={aiScope} onChange={(e) => setAiScope(e.target.value as 'global' | 'vendor')}><option value="global">Entire Portfolio</option><option value="vendor">Active Vendor Dossier</option></select>
                  <input style={{ width: '130px' }} value={aiModel} onChange={(e) => setAiModel(e.target.value)} />
                </div>
              </div>
              <div className="chat-box">
                {aiMessages.length === 0 && <div className="muted">Ask anything grounded in your live TPRM data—e.g. "Which vendors have open Critical risks?"</div>}
                {aiMessages.map((m, idx) => (<div key={idx} className={`chat-msg ${m.role}`}><MarkdownView content={m.text} /></div>))}
              </div>
              <form onSubmit={handleAskAi} style={{ display: 'flex', gap: '0.5rem' }}>
                <input style={{ flex: 1 }} value={aiPrompt} onChange={(e) => setAiPrompt(e.target.value)} placeholder="Ask your local Ollama TPRM copilot..." />
                <button className="btn btn-primary" disabled={loading}><Send size={14} /> Ask</button>
              </form>
            </div>
            <div className="card">
              <div className="card-header"><h3 className="card-title">Live Grounded Context Document</h3><div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>{contextUpdateMsg && <span className="muted" style={{ fontSize: "0.78rem" }}>{contextUpdateMsg}</span>}<button className="btn btn-primary btn-sm" onClick={handleUpdateContext} disabled={updatingContext}>{updatingContext ? <Loader2 size={13} /> : <Sparkles size={13} />} {updatingContext ? 'Updating Context...' : 'Update Context'}</button></div></div>
              {livingDoc && (<><div className="context-meta-bar"><span className="meta-pill">Tokens: ~{livingDoc.token_estimate.toLocaleString()}</span><span className="meta-pill">SHA-256: {livingDoc.sha256_hash.slice(0, 16)}…</span></div><div className="context-doc-surface"><MarkdownView content={livingDoc.content_md} /></div></>)}
            </div>
          </div>
        )}

        {tab === 'questionnaires' && <QuestionnaireBuilder vendors={vendors} selectedVendorId={selectedVendorId} />}
        {tab === 'workbench' && <AnalystWorkbench vendors={vendors} selectedVendorId={selectedVendorId} />}

        {tab === 'standards' && <StandardsLibrary key={libraryTarget.visit} initialStandardId={libraryTarget.id} index={standardsIndex} badgeClass={BADGE_CLASS} />}
        {tab === 'admin' && <AdminPanel onDataChanged={() => window.location.reload()} />}
      {tab === 'audit' && (
          <>
            <AuditVerifyPanel />
            <div className="card">
              <div className="card-header"><h3 className="card-title">Immutable SHA-256 Audit Ledger</h3><button className="btn btn-sm" onClick={refreshAudit}><RefreshCw size={13} /> Refresh</button></div>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Timestamp</th><th>Event</th><th>Actor</th><th>Reason</th><th>SHA-256 Digest</th></tr></thead>
                  <tbody>
                    {auditLogs.map((log) => (<tr key={log.id}><td className="mono">{new Date(log.created_at).toLocaleString()}</td><td><span className="badge badge-info">{log.event_type}</span></td><td>{log.actor}</td><td>{log.reason}</td><td className="mono">{log.sha256_hash.slice(0, 18)}…</td></tr>))}
                    {auditLogs.length === 0 && <tr><td colSpan={5} className="muted">No audit events recorded yet.</td></tr>}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        )}
      </main>
    </div>
  );
}
