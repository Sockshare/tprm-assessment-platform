import { useEffect, useState } from 'react';
import { Plus, Trash2, Save, ClipboardList, CheckSquare } from 'lucide-react';

interface StandardSummary {
  name: string;
  version?: string;
  category?: string;
}

interface QuestionnaireTemplate {
  id: number;
  name: string;
  client_org: string;
  questionnaire_type: string;
  mapped_standards: string[];
  description: string;
  question_count?: number;
  questions?: QuestionnaireQuestion[];
}

interface QuestionnaireQuestion {
  id: number;
  section: string;
  question_number: string;
  question_text: string;
  response_type: string;
  mapped_standard_id: string;
  mapped_control_id: string;
  expected_evidence: string;
  severity: string;
}

interface VendorAnswer {
  question_id: number;
  answer_status: string;
  answer_text: string;
  evidence_notes: string;
  responded_by: string;
}

interface Props {
  standards: Record<string, StandardSummary>;
  selectedVendorId: number | null;
  vendorName?: string;
}

// Rows that carry column names instead of values (for example id: "id") cannot be opened or edited.
const isReadable = (t: QuestionnaireTemplate) => typeof t.id === 'number' && Array.isArray(t.mapped_standards);

export default function QuestionnairesTab({ standards, selectedVendorId, vendorName }: Props) {
  const [templates, setTemplates] = useState<QuestionnaireTemplate[]>([]);
  const [activeTemplate, setActiveTemplate] = useState<QuestionnaireTemplate | null>(null);
  const [mode, setMode] = useState<'design' | 'respond'>('design');
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [unreadable, setUnreadable] = useState(0);

  // New template form
  const [showNew, setShowNew] = useState(false);
  const [tForm, setTForm] = useState({
    name: '',
    client_org: '',
    questionnaire_type: 'External Vendor',
    mapped_standards: [] as string[],
    description: '',
  });

  // Bulk paste questions
  const [bulkSection, setBulkSection] = useState('General');
  const [bulkStd, setBulkStd] = useState('');
  const [bulkSeverity, setBulkSeverity] = useState('Medium');
  const [bulkText, setBulkText] = useState('');

  // Vendor responses map keyed by question_id
  const [answers, setAnswers] = useState<Record<number, VendorAnswer>>({});
  const [respondedBy, setRespondedBy] = useState('');

  const loadTemplates = async () => {
    const res = await fetch('/api/questionnaires');
    if (res.ok) {
      const rows: QuestionnaireTemplate[] = await res.json();
      const data = rows.filter(isReadable);
      setUnreadable(rows.length - data.length);
      setTemplates(data);
      if (!activeTemplate && data.length > 0) {
        loadTemplateDetail(data[0].id);
      }
    }
  };

  const loadTemplateDetail = async (id: number) => {
    const res = await fetch(`/api/questionnaires/${id}`);
    if (res.ok) {
      const data: QuestionnaireTemplate = await res.json();
      setActiveTemplate(data);
      if (selectedVendorId) {
        loadVendorResponses(id, selectedVendorId);
      }
    }
  };

  const loadVendorResponses = async (templateId: number, vendorId: number) => {
    const res = await fetch(`/api/questionnaires/${templateId}/responses/${vendorId}`);
    if (res.ok) {
      const rows: VendorAnswer[] = await res.json();
      const map: Record<number, VendorAnswer> = {};
      rows.forEach((r) => {
        map[r.question_id] = r;
      });
      setAnswers(map);
    }
  };

  useEffect(() => {
    loadTemplates();
  }, []);

  useEffect(() => {
    if (activeTemplate && selectedVendorId) {
      loadVendorResponses(activeTemplate.id, selectedVendorId);
    }
  }, [selectedVendorId, activeTemplate?.id]);

  const toggleStd = (stdId: string) => {
    setTForm((prev) => ({
      ...prev,
      mapped_standards: prev.mapped_standards.includes(stdId)
        ? prev.mapped_standards.filter((s) => s !== stdId)
        : [...prev.mapped_standards, stdId],
    }));
  };

  const handleCreateTemplate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!tForm.name.trim()) return;
    setLoading(true);
    const res = await fetch('/api/questionnaires', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(tForm),
    });
    setLoading(false);
    if (res.ok) {
      const created: QuestionnaireTemplate = await res.json();
      const name = tForm.name.trim();
      setShowNew(false);
      setTForm({ name: '', client_org: '', questionnaire_type: 'External Vendor', mapped_standards: [], description: '' });
      await loadTemplates();
      if (isReadable(created)) await loadTemplateDetail(created.id);
      setStatusMsg(`Created questionnaire "${name}".`);
    }
  };

  const handleBulkAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTemplate || !bulkText.trim()) return;
    const lines = bulkText
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean);

    // Supports either plain lines OR "Section | Question | Control ID"
    const questions = lines.map((line) => {
      const parts = line.split('|').map((p) => p.trim());
      if (parts.length >= 2) {
        return {
          section: parts[0] || bulkSection,
          question_text: parts[1],
          mapped_standard_id: bulkStd,
          mapped_control_id: parts[2] || '',
          severity: bulkSeverity,
          response_type: 'Yes/No/Partial',
        };
      }
      return {
        section: bulkSection,
        question_text: line,
        mapped_standard_id: bulkStd,
        mapped_control_id: '',
        severity: bulkSeverity,
        response_type: 'Yes/No/Partial',
      };
    });

    setLoading(true);
    const res = await fetch(`/api/questionnaires/${activeTemplate.id}/questions/bulk`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ questions }),
    });
    setLoading(false);
    if (res.ok) {
      setBulkText('');
      await loadTemplateDetail(activeTemplate.id);
      await loadTemplates();
      setStatusMsg(`Added ${questions.length} question(s).`);
    }
  };

  const handleDeleteTemplate = async (id: number) => {
    if (!confirm('Delete this questionnaire template and all its questions?')) return;
    await fetch(`/api/questionnaires/${id}`, { method: 'DELETE' });
    setActiveTemplate(null);
    await loadTemplates();
  };

  const updateAnswer = (qId: number, patch: Partial<VendorAnswer>) => {
    setAnswers((prev) => ({
      ...prev,
      [qId]: {
        question_id: qId,
        answer_status: prev[qId]?.answer_status || 'Pending',
        answer_text: prev[qId]?.answer_text || '',
        evidence_notes: prev[qId]?.evidence_notes || '',
        responded_by: respondedBy || prev[qId]?.responded_by || '',
        ...patch,
      },
    }));
  };

  const handleSaveResponses = async () => {
    if (!activeTemplate || !selectedVendorId) return;
    setLoading(true);
    const payload = Object.values(answers).map((a) => ({
      ...a,
      responded_by: respondedBy || a.responded_by,
    }));
    const res = await fetch(`/api/questionnaires/${activeTemplate.id}/responses/${selectedVendorId}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ responses: payload }),
    });
    setLoading(false);
    if (res.ok) {
      setStatusMsg(`Saved ${payload.length} responses for ${vendorName || 'active vendor'}.`);
    }
  };

  const copyForAssessment = () => {
    if (!activeTemplate?.questions) return;
    const lines = [
      `Questionnaire: ${activeTemplate.name} (${activeTemplate.client_org || 'Internal'})`,
      `Type: ${activeTemplate.questionnaire_type}`,
      `Mapped Standards: ${(activeTemplate.mapped_standards || []).join(', ')}`,
      `Vendor: ${vendorName || 'N/A'}`,
      '',
      ...activeTemplate.questions.map((q) => {
        const a = answers[q.id];
        return `[${q.question_number} | ${q.section}${q.mapped_control_id ? ` | ${q.mapped_standard_id} ${q.mapped_control_id}` : ''}] ${q.question_text}\nAnswer: ${a?.answer_status || 'Pending'} — ${a?.answer_text || 'No response'}\nEvidence: ${a?.evidence_notes || 'None'}\n`;
      }),
    ];
    navigator.clipboard.writeText(lines.join('\n'));
    setStatusMsg('Copied completed Q&A to clipboard — paste it directly into Assessment & Findings to run Ollama against the mapped standards.');
  };

  return (
    <>
      {statusMsg && (
        <div className="card" style={{ borderColor: '#3b82f6', padding: '0.75rem 1rem' }}>
          <span>{statusMsg}</span>
          <button className="btn btn-sm" style={{ marginLeft: '0.75rem' }} onClick={() => setStatusMsg(null)}>Dismiss</button>
        </div>
      )}

      {unreadable > 0 && (
        <div className="alert-banner">
          {unreadable} saved questionnaire(s) cannot be shown because the questionnaires API returned column names instead of values. The saved data is not affected.
        </div>
      )}

      <div className="card">
        <div className="card-header">
          <h3 className="card-title"><ClipboardList size={18} color="#3b82f6" /> Company Questionnaires & Standard Mapping</h3>
          <button className="btn btn-primary btn-sm" onClick={() => setShowNew(!showNew)}>
            <Plus size={14} /> {showNew ? 'Close Form' : 'New Company Questionnaire'}
          </button>
        </div>

        {showNew && (
          <form onSubmit={handleCreateTemplate} style={{ marginBottom: '1rem', paddingBottom: '1rem', borderBottom: '1px solid var(--border)' }}>
            <div className="form-grid">
              <div className="field">
                <label>Questionnaire Name *</label>
                <input required value={tForm.name} onChange={(e) => setTForm({ ...tForm, name: e.target.value })} placeholder="e.g., Company X Vendor Security SIG" />
              </div>
              <div className="field">
                <label>Company / Client Org</label>
                <input value={tForm.client_org} onChange={(e) => setTForm({ ...tForm, client_org: e.target.value })} placeholder="e.g., Acme Corp" />
              </div>
              <div className="field">
                <label>Questionnaire Type</label>
                <select value={tForm.questionnaire_type} onChange={(e) => setTForm({ ...tForm, questionnaire_type: e.target.value })}>
                  <option>External Vendor</option>
                  <option>Internal Business Owner</option>
                  <option>Privacy / DPIA</option>
                  <option>AI Governance</option>
                  <option>Security Architecture</option>
                </select>
              </div>
            </div>
            <div className="field" style={{ marginTop: '0.8rem' }}>
              <label>Intended Compliance Standards to Assess Against</label>
              <div className="chip-group">
                {Object.keys(standards).map((stdId) => (
                  <button
                    type="button"
                    key={stdId}
                    className={`chip ${tForm.mapped_standards.includes(stdId) ? 'selected' : ''}`}
                    onClick={() => toggleStd(stdId)}
                  >
                    {stdId}
                  </button>
                ))}
              </div>
            </div>
            <div className="field" style={{ marginTop: '0.8rem' }}>
              <label>Description / Usage Notes</label>
              <textarea rows={2} value={tForm.description} onChange={(e) => setTForm({ ...tForm, description: e.target.value })} placeholder="When is this questionnaire sent and who completes it?" />
            </div>
            <div style={{ marginTop: '0.8rem' }}>
              <button className="btn btn-primary" disabled={loading}>{loading ? 'Creating...' : 'Save Questionnaire Template'}</button>
            </div>
          </form>
        )}

        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Questionnaire</th><th>Company</th><th>Type</th><th>Mapped Standards</th><th>Questions</th><th></th></tr>
            </thead>
            <tbody>
              {templates.map((t) => (
                <tr
                  key={t.id}
                  style={{ cursor: 'pointer', background: activeTemplate?.id === t.id ? 'rgba(59,130,246,0.12)' : undefined }}
                  onClick={() => loadTemplateDetail(t.id)}
                >
                  <td><strong>{t.name}</strong></td>
                  <td>{t.client_org || '—'}</td>
                  <td><span className="badge badge-info">{t.questionnaire_type}</span></td>
                  <td>
                    <div className="chip-group">
                      {(t.mapped_standards || []).map((s) => (
                        <span key={s} className="badge badge-low">{s}</span>
                      ))}
                    </div>
                  </td>
                  <td>{t.question_count ?? 0}</td>
                  <td>
                    <button
                      className="btn btn-sm"
                      onClick={(e) => { e.stopPropagation(); handleDeleteTemplate(t.id); }}
                      title="Delete template"
                    >
                      <Trash2 size={13} />
                    </button>
                  </td>
                </tr>
              ))}
              {templates.length === 0 && (
                <tr><td colSpan={6} className="muted">{unreadable > 0 ? 'No readable questionnaires.' : 'No custom questionnaires yet. Click "+ New Company Questionnaire" to replicate one.'}</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {activeTemplate && (
        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">{activeTemplate.name}</h3>
              <div className="muted">
                {activeTemplate.client_org && `${activeTemplate.client_org} • `}{activeTemplate.questionnaire_type} • Maps to: {(activeTemplate.mapped_standards || []).join(', ') || 'None selected'}
              </div>
            </div>
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              <button className={`btn btn-sm ${mode === 'design' ? 'btn-primary' : ''}`} onClick={() => setMode('design')}>
                Build / Import Questions
              </button>
              <button className={`btn btn-sm ${mode === 'respond' ? 'btn-primary' : ''}`} onClick={() => setMode('respond')}>
                <CheckSquare size={14} /> Fill for {vendorName || 'Active Vendor'}
              </button>
            </div>
          </div>

          {mode === 'design' && (
            <form onSubmit={handleBulkAdd} style={{ marginBottom: '1.25rem', paddingBottom: '1rem', borderBottom: '1px solid var(--border)' }}>
              <div className="form-grid">
                <div className="field"><label>Default Section</label><input value={bulkSection} onChange={(e) => setBulkSection(e.target.value)} placeholder="Access Control, Privacy, AI..." /></div>
                <div className="field">
                  <label>Default Mapped Standard</label>
                  <select value={bulkStd} onChange={(e) => setBulkStd(e.target.value)}>
                    <option value="">None / General</option>
                    {(activeTemplate.mapped_standards.length > 0 ? activeTemplate.mapped_standards : Object.keys(standards)).map((s) => (
                      <option key={s} value={s}>{s}</option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label>Default Severity</label>
                  <select value={bulkSeverity} onChange={(e) => setBulkSeverity(e.target.value)}>
                    <option>Critical</option><option>High</option><option>Medium</option><option>Low</option>
                  </select>
                </div>
              </div>
              <div className="field" style={{ marginTop: '0.75rem' }}>
                <label>Paste Questions (one per line, or <code>Section | Question | Control ID</code>)</label>
                <textarea
                  rows={5}
                  value={bulkText}
                  onChange={(e) => setBulkText(e.target.value)}
                  placeholder={"Access Control | Do you enforce MFA for all privileged users? | AC-2\nData Protection | Is customer data encrypted at rest with AES-256? | SC-28"}
                />
              </div>
              <div style={{ marginTop: '0.75rem' }}>
                <button className="btn btn-primary btn-sm" disabled={loading}>Add Questions to Template</button>
              </div>
            </form>
          )}

          {mode === 'respond' && (
            <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center', marginBottom: '1rem', flexWrap: 'wrap' }}>
              <input
                style={{ maxWidth: '260px' }}
                placeholder="Completed By (Name / Role)"
                value={respondedBy}
                onChange={(e) => setRespondedBy(e.target.value)}
              />
              <button className="btn btn-primary btn-sm" disabled={!selectedVendorId || loading} onClick={handleSaveResponses}>
                <Save size={14} /> Save Responses for {vendorName || 'Vendor'}
              </button>
              <button className="btn btn-sm" onClick={copyForAssessment}>
                Copy Q&A for Ollama Assessment
              </button>
            </div>
          )}

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>#</th>
                  <th>Section</th>
                  <th>Question</th>
                  <th>Mapped Standard / Control</th>
                  {mode === 'respond' && <th>Response & Evidence</th>}
                </tr>
              </thead>
              <tbody>
                {(activeTemplate.questions || []).map((q) => {
                  const ans = answers[q.id];
                  return (
                    <tr key={q.id}>
                      <td className="mono">{q.question_number}</td>
                      <td>{q.section}</td>
                      <td>{q.question_text}</td>
                      <td className="mono">{q.mapped_standard_id || '—'} {q.mapped_control_id}</td>
                      {mode === 'respond' && (
                        <td style={{ minWidth: '280px' }}>
                          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.35rem' }}>
                            <select
                              value={ans?.answer_status || 'Pending'}
                              onChange={(e) => updateAnswer(q.id, { answer_status: e.target.value })}
                            >
                              <option>Pending</option>
                              <option>Yes</option>
                              <option>Partial</option>
                              <option>No</option>
                              <option>N/A</option>
                            </select>
                            <input
                              placeholder="Vendor / Business Owner response..."
                              value={ans?.answer_text || ''}
                              onChange={(e) => updateAnswer(q.id, { answer_text: e.target.value })}
                            />
                            <input
                              placeholder="Evidence / Notes..."
                              value={ans?.evidence_notes || ''}
                              onChange={(e) => updateAnswer(q.id, { evidence_notes: e.target.value })}
                            />
                          </div>
                        </td>
                      )}
                    </tr>
                  );
                })}
                {(!activeTemplate.questions || activeTemplate.questions.length === 0) && (
                  <tr><td colSpan={mode === 'respond' ? 5 : 4} className="muted">No questions added yet. Paste them above to build out this questionnaire.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}
