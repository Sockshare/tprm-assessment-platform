import { useEffect, useState } from 'react';
import {
  ArrowLeft,
  Check,
  Download,
  FileCheck2,
  FileSpreadsheet,
  FolderOpen,
  Plus,
  Sparkles,
  Trash2,
  Upload,
} from 'lucide-react';

interface VendorItem {
  id: number;
  name: string;
}

interface StandardOption {
  id: string;
  label: string;
}

interface TemplateItem {
  id: number;
  name: string;
  client_org: string;
  questionnaire_type: string;
  mapped_standards: string[];
  description: string;
  question_count: number;
  evidence_slot_count: number;
}

interface QuestionRow {
  id?: number;
  section: string;
  question_number: string;
  question_text: string;
  mapped_standard_id: string;
  mapped_control_id: string;
  evidence_required: boolean;
  expected_evidence: string;
  severity: string;
}

interface AssessResult {
  assessment_id: number;
  vendor_name: string;
  overall_score: number;
  residual_risk: string;
  decision: string;
  findings_count: number;
  report_hash: string;
  analyst_summary: string;
}

interface Props {
  vendors: VendorItem[];
  selectedVendorId: number | null;
}

const DEFAULT_STANDARDS: StandardOption[] = [
  { id: 'SOC2', label: 'SOC 2 Type II' },
  { id: 'NIST_800_53', label: 'NIST 800-53' },
  { id: 'NIST_800_171', label: 'NIST 800-171' },
  { id: 'CMMC_L1', label: 'CMMC Level 1' },
  { id: 'CMMC_L2', label: 'CMMC Level 2' },
  { id: 'ISO_27001', label: 'ISO 27001' },
  { id: 'PCI_DSS', label: 'PCI-DSS' },
  { id: 'GDPR', label: 'GDPR' },
  { id: 'HIPAA', label: 'HIPAA' },
  { id: 'AI_GOVERNANCE', label: 'AI Governance' },
];

const makeBlankSlots = (count: number, defaultStd: string): QuestionRow[] =>
  Array.from({ length: count }, (_, i) => ({
    section: 'General Security',
    question_number: `Q-${String(i + 1).padStart(3, '0')}`,
    question_text: '',
    mapped_standard_id: defaultStd,
    mapped_control_id: '',
    evidence_required: false,
    expected_evidence: '',
    severity: 'Medium',
  }));

export default function QuestionnaireBuilder({ vendors, selectedVendorId }: Props) {
  const [view, setView] = useState<'directory' | 'create' | 'detail'>('directory');
  const [templates, setTemplates] = useState<TemplateItem[]>([]);
  const [standardsCatalog, setStandardsCatalog] = useState<StandardOption[]>(DEFAULT_STANDARDS);
  const [companyFilter, setCompanyFilter] = useState('');
  const [activeTemplate, setActiveTemplate] = useState<TemplateItem | null>(null);
  const [detailQuestions, setDetailQuestions] = useState<QuestionRow[]>([]);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  // Create Wizard state
  const [wizardStep, setWizardStep] = useState<1 | 2>(1);
  const [companyName, setCompanyName] = useState('');
  const [qName, setQName] = useState('');
  const [qType, setQType] = useState('Vendor Security Assessment');
  const [selectedStandards, setSelectedStandards] = useState<string[]>(['SOC2', 'NIST_800_53']);
  const [qCount, setQCount] = useState<number>(5);
  const [draftRows, setDraftRows] = useState<QuestionRow[]>([]);
  const [saving, setSaving] = useState(false);

  // Vendor CSV Import + LLM Assessment state
  const [importVendorId, setImportVendorId] = useState<number>(selectedVendorId || (vendors[0]?.id ?? 0));
  const [respondedBy, setRespondedBy] = useState('Vendor Security Team');
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [assessing, setAssessing] = useState(false);
  const [assessResult, setAssessResult] = useState<AssessResult | null>(null);

  const loadTemplates = async () => {
    const res = await fetch('/api/questionnaires/templates-ext');
    if (res.ok) setTemplates(await res.json());
  };

  const openTemplate = async (tpl: TemplateItem) => {
    setActiveTemplate(tpl);
    setStatusMsg(null);
    setAssessResult(null);
    const res = await fetch(`/api/questionnaires/templates-ext/${tpl.id}/questions`);
    if (res.ok) setDetailQuestions(await res.json());
    setView('detail');
  };

  useEffect(() => {
    loadTemplates();
    fetch('/api/standards')
      .then((r) => (r.ok ? r.json() : fetch('/api/questionnaires/standards-catalog').then((r2) => (r2.ok ? r2.json() : null))))
      .then((d) => {
        if (!d) return;
        const rawList = Array.isArray(d)
          ? d
          : Array.isArray(d.standards)
          ? d.standards
          : Object.entries(d).map(([k, v]: [string, any]) => ({ id: k, ...(typeof v === 'object' ? v : { name: String(v) }) }));

        const normalized: StandardOption[] = rawList
          .map((item: any) => {
            const id = String(item.id || item.standard_id || item.key || item.code || '').trim();
            const label = String(item.name || item.title || item.label || id).trim();
            return id ? { id, label } : null;
          })
          .filter((x: StandardOption | null): x is StandardOption => Boolean(x));

        if (normalized.length > 0) {
          setStandardsCatalog(normalized);
          setSelectedStandards((prev) => {
            const valid = prev.filter((id) => normalized.some((s) => s.id === id));
            return valid.length > 0 ? valid : [normalized[0].id];
          });
        }
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (selectedVendorId) setImportVendorId(selectedVendorId);
  }, [selectedVendorId]);

  const toggleStandard = (stdId: string) => {
    setSelectedStandards((prev) =>
      prev.includes(stdId) ? prev.filter((s) => s !== stdId) : [...prev, stdId]
    );
  };

  const handleGenerateSlots = (e: React.FormEvent) => {
    e.preventDefault();
    if (selectedStandards.length === 0) {
      setStatusMsg('Toggle at least one compliance standard before continuing.');
      return;
    }
    const n = Math.max(1, Math.min(200, Number(qCount) || 1));
    setDraftRows(makeBlankSlots(n, selectedStandards[0]));
    setWizardStep(2);
    setStatusMsg(null);
  };

  const updateDraftRow = (idx: number, patch: Partial<QuestionRow>) => {
    setDraftRows((prev) => prev.map((r, i) => (i === idx ? { ...r, ...patch } : r)));
  };

  const handleSaveFullQuestionnaire = async () => {
    const filled = draftRows.filter((r) => r.question_text.trim().length > 0);
    if (filled.length === 0) {
      setStatusMsg('Fill in at least one question before saving.');
      return;
    }
    setSaving(true);
    setStatusMsg(null);
    try {
      const res = await fetch('/api/questionnaires/templates-ext/full', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: qName.trim(),
          client_org: companyName.trim() || 'Internal',
          questionnaire_type: qType.trim(),
          mapped_standards: selectedStandards,
          questions: filled,
        }),
      });
      if (!res.ok) throw new Error(await res.text());
      const data = await res.json();
      await loadTemplates();
      setCompanyName('');
      setQName('');
      setQCount(5);
      setDraftRows([]);
      setWizardStep(1);
      setView('directory');
      setStatusMsg(
        `Saved "${data.template.name}" for ${data.template.client_org} (${data.inserted_questions} questions, formally bound to ${selectedStandards.join(', ')} and logged in Audit Logs).`
      );
    } catch (e: unknown) {
      setStatusMsg(`Save failed: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteTemplate = async (id: number, name: string) => {
    if (!window.confirm(`Delete questionnaire "${name}" and all its questions?`)) return;
    const res = await fetch(`/api/questionnaires/templates-ext/${id}`, { method: 'DELETE' });
    if (res.ok) {
      await loadTemplates();
      if (activeTemplate?.id === id) {
        setActiveTemplate(null);
        setView('directory');
      }
      setStatusMsg(`Deleted "${name}".`);
    }
  };

  const handleImportResponses = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTemplate || !csvFile || !importVendorId) return;
    setStatusMsg(null);
    const fd = new FormData();
    fd.append('vendor_id', String(importVendorId));
    fd.append('responded_by', respondedBy);
    fd.append('file', csvFile);

    const res = await fetch(`/api/questionnaires/templates-ext/${activeTemplate.id}/import-responses`, {
      method: 'POST',
      body: fd,
    });
    if (res.ok) {
      const data = await res.json();
      setCsvFile(null);
      setStatusMsg(
        `Ingested ${data.ingested_responses} vendor answers (${data.skipped_rows} skipped). Click "Run AI Assessment" below to evaluate against ${(activeTemplate.mapped_standards || []).join(', ')}.`
      );
    } else {
      setStatusMsg(`Import failed: ${await res.text()}`);
    }
  };

  const handleRunLLMAssessment = async () => {
    if (!activeTemplate || !importVendorId) return;
    setAssessing(true);
    setStatusMsg(null);
    setAssessResult(null);
    try {
      const res = await fetch(`/api/questionnaires/templates-ext/${activeTemplate.id}/assess`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ vendor_id: importVendorId }),
      });
      if (!res.ok) throw new Error(await res.text());
      const data: AssessResult = await res.json();
      setAssessResult(data);
      setStatusMsg(
        `Assessment #${data.assessment_id} complete! ${data.findings_count} findings written to Assessment & Findings, Executive Dashboard, and Audit Logs.`
      );
    } catch (e: unknown) {
      setStatusMsg(`LLM Assessment failed: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setAssessing(false);
    }
  };

  const filteredTemplates = templates.filter((t) => {
    const q = companyFilter.trim().toLowerCase();
    if (!q) return true;
    return (
      t.client_org.toLowerCase().includes(q) ||
      t.name.toLowerCase().includes(q) ||
      (t.mapped_standards || []).join(' ').toLowerCase().includes(q)
    );
  });

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
      {statusMsg && (
        <div
          style={{
            padding: '0.65rem 0.95rem',
            borderRadius: '8px',
            background: 'rgba(59, 130, 246, 0.12)',
            border: '1px solid rgba(59, 130, 246, 0.3)',
            color: '#93c5fd',
            fontSize: '0.84rem',
          }}
        >
          {statusMsg}
        </div>
      )}

      {/* VIEW 1: ALL QUESTIONNAIRES DIRECTORY */}
      {view === 'directory' && (
        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">
                <FileSpreadsheet size={16} color="#3b82f6" /> All Questionnaires in System ({templates.length})
              </h3>
              <div className="muted" style={{ fontSize: '0.78rem', marginTop: '0.2rem' }}>
                Manage questionnaires across all companies, formally bound compliance standards, and evidence slots.
              </div>
            </div>
            <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
              <input
                placeholder="Filter by company or name..."
                value={companyFilter}
                onChange={(e) => setCompanyFilter(e.target.value)}
                style={{ width: '220px' }}
              />
              <button
                className="btn btn-primary btn-sm"
                onClick={() => {
                  setWizardStep(1);
                  setStatusMsg(null);
                  setView('create');
                }}
              >
                <Plus size={14} /> Create Questionnaire
              </button>
            </div>
          </div>

          <div style={{ overflowX: 'auto' }}>
            <table className="table">
              <thead>
                <tr>
                  <th>Company / Org</th>
                  <th>Questionnaire Name</th>
                  <th>Questions</th>
                  <th>Evidence Slots</th>
                  <th>Bound Compliance Standards</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredTemplates.map((t) => (
                  <tr key={t.id}>
                    <td>
                      <strong>{t.client_org}</strong>
                    </td>
                    <td>{t.name}</td>
                    <td className="mono">{t.question_count}</td>
                    <td className="mono">
                      <span style={{ color: t.evidence_slot_count > 0 ? '#60a5fa' : undefined }}>
                        {t.evidence_slot_count} docs
                      </span>
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: '0.3rem', flexWrap: 'wrap' }}>
                        {(t.mapped_standards || []).map((s) => (
                          <span
                            key={s}
                            className="mono"
                            style={{
                              fontSize: '0.72rem',
                              padding: '0.15rem 0.45rem',
                              borderRadius: '999px',
                              background: 'rgba(59,130,246,0.16)',
                              border: '1px solid rgba(59,130,246,0.35)',
                              color: '#93c5fd',
                            }}
                          >
                            {s}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: '0.35rem' }}>
                        <button className="btn btn-sm" onClick={() => openTemplate(t)}>
                          <FolderOpen size={13} /> Open & Assess
                        </button>
                        <a
                          className="btn btn-sm"
                          href={`/api/questionnaires/templates-ext/${t.id}/export-csv`}
                          download
                          title="Export Blank Vendor CSV"
                        >
                          <Download size={13} />
                        </a>
                        <button
                          className="btn btn-sm"
                          title="Delete Questionnaire"
                          onClick={() => handleDeleteTemplate(t.id, t.name)}
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
                {filteredTemplates.length === 0 && (
                  <tr>
                    <td colSpan={6} className="muted" style={{ textAlign: 'center', padding: '1.5rem' }}>
                      No questionnaires found. Click <strong>Create Questionnaire</strong> to build one.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* VIEW 2: COUNT-FIRST QUESTIONNAIRE BUILDER WIZARD */}
      {view === 'create' && (
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">
              <Plus size={16} color="#3b82f6" /> Create Questionnaire —{' '}
              {wizardStep === 1 ? 'Step 1: Standards & Question Count' : `Step 2: Fill In ${draftRows.length} Questions`}
            </h3>
            <button className="btn btn-sm" onClick={() => setView('directory')}>
              <ArrowLeft size={13} /> Back to All Questionnaires
            </button>
          </div>

          {wizardStep === 1 && (
            <form onSubmit={handleGenerateSlots} style={{ display: 'flex', flexDirection: 'column', gap: '1rem', maxWidth: '880px' }}>
              <div className="form-grid">
                <input
                  placeholder="Company Name (e.g., Acme Corp, Patelco, Sony)"
                  value={companyName}
                  onChange={(e) => setCompanyName(e.target.value)}
                  required
                />
                <input
                  placeholder="Questionnaire Name (e.g., 2026 Vendor Security SIG)"
                  value={qName}
                  onChange={(e) => setQName(e.target.value)}
                  required
                />
                <input
                  placeholder="Type (e.g., Annual TPRM, AI Governance)"
                  value={qType}
                  onChange={(e) => setQType(e.target.value)}
                />
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.25rem' }}>
                  <label style={{ fontSize: '0.78rem', color: '#94a3b8' }}>Number of Questions (1–200)</label>
                  <input
                    type="number"
                    min={1}
                    max={200}
                    value={qCount}
                    onChange={(e) => setQCount(Number(e.target.value))}
                    required
                  />
                </div>
              </div>

              {/* Formal Compliance Standards Toggle Buttons */}
              <div
                style={{
                  padding: '0.9rem',
                  borderRadius: '8px',
                  border: '1px solid rgba(148,163,184,0.18)',
                  background: 'rgba(15,23,42,0.45)',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.35rem', flexWrap: 'wrap', gap: '0.5rem' }}>
                  <div style={{ fontSize: '0.84rem', fontWeight: 600 }}>
                    Compliance Standards to Assess Against ({selectedStandards.length} of {standardsCatalog.length} selected)
                  </div>
                  <div style={{ display: 'flex', gap: '0.4rem' }}>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => setSelectedStandards(standardsCatalog.map((s) => s.id))}
                    >
                      Select All
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => setSelectedStandards([])}
                    >
                      Clear
                    </button>
                  </div>
                </div>
                <div className="muted" style={{ fontSize: '0.76rem', marginBottom: '0.75rem' }}>
                  Toggle the standards below. These are formally logged in the database and audit trail, and passed to Ollama (qwen3:8b) during automated assessment.
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
                  {standardsCatalog.map((std) => {
                    const active = selectedStandards.includes(std.id);
                    return (
                      <button
                        key={std.id}
                        type="button"
                        onClick={() => toggleStandard(std.id)}
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: '0.35rem',
                          padding: '0.42rem 0.8rem',
                          borderRadius: '999px',
                          fontSize: '0.8rem',
                          fontWeight: 500,
                          cursor: 'pointer',
                          border: active
                            ? '1px solid #3b82f6'
                            : '1px solid rgba(148,163,184,0.25)',
                          background: active
                            ? 'rgba(59,130,246,0.24)'
                            : 'rgba(30,41,59,0.7)',
                          color: active ? '#f8fafc' : '#94a3b8',
                          transition: 'all 0.15s ease',
                        }}
                      >
                        {active && <Check size={13} color="#60a5fa" />}
                        {std.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div>
                <button type="submit" className="btn btn-primary btn-sm">
                  Generate {qCount || 1} Question Slots →
                </button>
              </div>
            </form>
          )}

          {wizardStep === 2 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
                <div className="muted" style={{ fontSize: '0.82rem' }}>
                  <strong>{companyName}</strong> — {qName} • Standards:{' '}
                  <strong style={{ color: '#93c5fd' }}>{selectedStandards.join(', ')}</strong>
                </div>
                <div style={{ display: 'flex', gap: '0.5rem' }}>
                  <button
                    className="btn btn-sm"
                    onClick={() =>
                      setDraftRows((prev) => [
                        ...prev,
                        ...makeBlankSlots(1, selectedStandards[0] || 'SOC2').map((r) => ({
                          ...r,
                          question_number: `Q-${String(prev.length + 1).padStart(3, '0')}`,
                        })),
                      ])
                    }
                  >
                    <Plus size={13} /> Add Slot
                  </button>
                  <button className="btn btn-sm" onClick={() => setWizardStep(1)}>
                    ← Edit Setup
                  </button>
                  <button
                    className="btn btn-primary btn-sm"
                    onClick={handleSaveFullQuestionnaire}
                    disabled={saving}
                  >
                    {saving ? 'Saving...' : 'Save & Log Questionnaire'}
                  </button>
                </div>
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.65rem', maxHeight: '600px', overflowY: 'auto' }}>
                {draftRows.map((row, idx) => (
                  <div
                    key={idx}
                    style={{
                      padding: '0.75rem',
                      borderRadius: '8px',
                      border: '1px solid rgba(148,163,184,0.18)',
                      background: 'rgba(15,23,42,0.5)',
                      display: 'grid',
                      gridTemplateColumns: '85px 150px 1fr 110px 110px',
                      gap: '0.5rem',
                      alignItems: 'center',
                    }}
                  >
                    <input
                      value={row.question_number}
                      onChange={(e) => updateDraftRow(idx, { question_number: e.target.value })}
                      placeholder="Q-001"
                    />
                    <input
                      value={row.section}
                      onChange={(e) => updateDraftRow(idx, { section: e.target.value })}
                      placeholder="Section"
                    />
                    <input
                      value={row.question_text}
                      onChange={(e) => updateDraftRow(idx, { question_text: e.target.value })}
                      placeholder={`Question #${idx + 1} text...`}
                    />
                    <select
                      value={row.severity}
                      onChange={(e) => updateDraftRow(idx, { severity: e.target.value })}
                    >
                      <option>Critical</option>
                      <option>High</option>
                      <option>Medium</option>
                      <option>Low</option>
                    </select>
                    <input
                      value={row.mapped_control_id}
                      onChange={(e) => updateDraftRow(idx, { mapped_control_id: e.target.value })}
                      placeholder="Ctrl (CC6.1)"
                    />

                    <div
                      style={{
                        gridColumn: '1 / -1',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '0.75rem',
                        paddingTop: '0.35rem',
                        borderTop: '1px solid rgba(148,163,184,0.1)',
                      }}
                    >
                      <label style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.8rem', cursor: 'pointer' }}>
                        <input
                          type="checkbox"
                          checked={row.evidence_required}
                          onChange={(e) => updateDraftRow(idx, { evidence_required: e.target.checked })}
                        />
                        <FileCheck2 size={14} color={row.evidence_required ? '#60a5fa' : '#64748b'} />
                        Requires Document Evidence Upload
                      </label>
                      {row.evidence_required && (
                        <input
                          style={{ flex: 1 }}
                          value={row.expected_evidence}
                          onChange={(e) => updateDraftRow(idx, { expected_evidence: e.target.value })}
                          placeholder="Expected document (e.g., SOC 2 Type II PDF, IAM Policy, Screenshot)"
                        />
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* VIEW 3: QUESTIONNAIRE DETAIL, VENDOR CSV & ONE-CLICK LLM ASSESSMENT */}
      {view === 'detail' && activeTemplate && (
        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">
                {activeTemplate.client_org} — {activeTemplate.name}
              </h3>
              <div className="muted" style={{ fontSize: '0.78rem', marginTop: '0.2rem' }}>
                {detailQuestions.length} questions • Bound Standards:{' '}
                <strong style={{ color: '#93c5fd' }}>
                  {(activeTemplate.mapped_standards || []).join(', ') || 'None'}
                </strong>
              </div>
            </div>
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              <a
                className="btn btn-sm"
                href={`/api/questionnaires/templates-ext/${activeTemplate.id}/export-csv`}
                download
              >
                <Download size={14} /> Export Blank Vendor CSV
              </a>
              <button className="btn btn-sm" onClick={() => setView('directory')}>
                <ArrowLeft size={13} /> All Questionnaires
              </button>
            </div>
          </div>

          <div style={{ overflowX: 'auto', marginBottom: '1.25rem' }}>
            <table className="table">
              <thead>
                <tr>
                  <th>Q#</th>
                  <th>Section</th>
                  <th>Question</th>
                  <th>Severity</th>
                  <th>Control</th>
                  <th>Document Evidence Slot</th>
                </tr>
              </thead>
              <tbody>
                {detailQuestions.map((q) => (
                  <tr key={q.id}>
                    <td className="mono">{q.question_number}</td>
                    <td>{q.section}</td>
                    <td>{q.question_text}</td>
                    <td>{q.severity}</td>
                    <td className="mono">{q.mapped_control_id || q.mapped_standard_id}</td>
                    <td>
                      {q.evidence_required ? (
                        <span style={{ color: '#60a5fa', fontSize: '0.8rem' }}>
                          Required: {q.expected_evidence || 'Supporting Document'}
                        </span>
                      ) : (
                        <span className="muted" style={{ fontSize: '0.8rem' }}>
                          Optional
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Step A: Ingest Vendor CSV + Step B: Run LLM Assessment */}
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
            <form
              onSubmit={handleImportResponses}
              style={{
                padding: '0.95rem',
                borderRadius: '8px',
                border: '1px solid rgba(148,163,184,0.18)',
                background: 'rgba(15,23,42,0.45)',
                display: 'flex',
                flexDirection: 'column',
                gap: '0.6rem',
              }}
            >
              <strong style={{ fontSize: '0.86rem' }}>1. Ingest Completed Vendor CSV</strong>
              <select
                value={importVendorId}
                onChange={(e) => setImportVendorId(Number(e.target.value))}
                required
              >
                <option value={0}>Select Vendor...</option>
                {vendors.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name}
                  </option>
                ))}
              </select>
              <input
                placeholder="Responded By"
                value={respondedBy}
                onChange={(e) => setRespondedBy(e.target.value)}
              />
              <input
                type="file"
                accept=".csv"
                onChange={(e) => setCsvFile(e.target.files?.[0] || null)}
                required
              />
              <button type="submit" className="btn btn-sm" disabled={!csvFile || !importVendorId}>
                <Upload size={14} /> Import Vendor Answers
              </button>
            </form>

            <div
              style={{
                padding: '0.95rem',
                borderRadius: '8px',
                border: '1px solid rgba(59,130,246,0.32)',
                background: 'rgba(30,41,59,0.55)',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'space-between',
                gap: '0.65rem',
              }}
            >
              <div>
                <strong style={{ fontSize: '0.86rem', color: '#f8fafc' }}>
                  2. Run Automated LLM Compliance Assessment
                </strong>
                <p className="muted" style={{ fontSize: '0.78rem', margin: '0.35rem 0 0 0' }}>
                  Evaluates the selected vendor&apos;s answers + indexed evidence against{' '}
                  <strong>{(activeTemplate.mapped_standards || []).join(', ')}</strong> using{' '}
                  <code>qwen3:8b</code> (temp=0) and publishes findings across the entire app.
                </p>
              </div>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={handleRunLLMAssessment}
                disabled={assessing || !importVendorId}
              >
                <Sparkles size={14} />{' '}
                {assessing ? 'Analyzing with qwen3:8b...' : 'Run AI Assessment & Publish Findings'}
              </button>
            </div>
          </div>

          {assessResult && (
            <div
              style={{
                marginTop: '1rem',
                padding: '1rem',
                borderRadius: '8px',
                border: '1px solid rgba(34,197,94,0.35)',
                background: 'rgba(20,83,45,0.22)',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
                <strong>
                  Assessment #{assessResult.assessment_id} — {assessResult.vendor_name}
                </strong>
                <span className="mono" style={{ fontSize: '0.8rem', color: '#86efac' }}>
                  Score: {assessResult.overall_score}% • Residual Risk: {assessResult.residual_risk} • {assessResult.findings_count} Findings
                </span>
              </div>
              <p style={{ fontSize: '0.84rem', margin: '0.5rem 0', color: '#e2e8f0' }}>
                {assessResult.analyst_summary}
              </p>
              <div className="mono muted" style={{ fontSize: '0.74rem' }}>
                Decision: {assessResult.decision} | SHA-256: {assessResult.report_hash.slice(0, 20)}…
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
