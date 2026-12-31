import { useMemo, useState } from 'react';
import { Calculator, ChevronDown, ChevronRight, Sparkles } from 'lucide-react';

interface TierResult {
  score: number;
  tier: string;
  badgeClass: string;
  cadence: string;
  frameworks: string[];
}

const DATA_OPTIONS = [
  { id: 'PII', label: 'PII / Customer Personal Data', weight: 15, frameworks: ['GDPR', 'SOC2'] },
  { id: 'PHI', label: 'PHI / Health Records', weight: 25, frameworks: ['HIPAA', 'SOC2'] },
  { id: 'PCI', label: 'PCI / Payment Card Data', weight: 25, frameworks: ['PCI_DSS'] },
  { id: 'CUI', label: 'CUI / Federal Defense Data', weight: 30, frameworks: ['CMMC', 'NIST_800_171'] },
  { id: 'Source Code', label: 'Source Code / Confidential IP', weight: 20, frameworks: ['SOC2', 'ISO_27001'] },
  { id: 'Financial', label: 'Corporate Financial / Payroll', weight: 15, frameworks: ['SOC2'] },
];

export default function InherentRiskScorer() {
  const [open, setOpen] = useState(false);
  const [selectedData, setSelectedData] = useState<string[]>(['PII']);
  const [accessLevel, setAccessLevel] = useState<number>(20);
  const [criticality, setCriticality] = useState<number>(20);
  const [aiExposure, setAiExposure] = useState<number>(15);
  const [volume, setVolume] = useState<number>(10);

  const toggleData = (id: string) => {
    setSelectedData((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const result: TierResult = useMemo(() => {
    const dataWeight = Math.min(
      35,
      selectedData.reduce((acc, id) => {
        const opt = DATA_OPTIONS.find((o) => o.id === id);
        return acc + (opt ? opt.weight : 0);
      }, 0)
    );

    const score = Math.min(100, dataWeight + accessLevel + criticality + aiExposure + volume);

    let tier = 'Tier 4 - Low';
    let badgeClass = 'badge-low';
    let cadence = 'Every 36 Months';
    if (score >= 75) {
      tier = 'Tier 1 - Critical';
      badgeClass = 'badge-critical';
      cadence = 'Annual (12 Months) + Continuous Monitoring';
    } else if (score >= 50) {
      tier = 'Tier 2 - High';
      badgeClass = 'badge-high';
      cadence = 'Every 18 Months';
    } else if (score >= 25) {
      tier = 'Tier 3 - Medium';
      badgeClass = 'badge-medium';
      cadence = 'Every 24 Months';
    }

    const fw = new Set<string>(['TPRM_BASELINE']);
    if (score >= 50) fw.add('SOC2');
    if (score >= 75) fw.add('NIST_800_53');
    selectedData.forEach((id) => {
      const opt = DATA_OPTIONS.find((o) => o.id === id);
      opt?.frameworks.forEach((f) => fw.add(f));
    });
    if (aiExposure >= 15) fw.add('AI_GOVERNANCE');

    return {
      score,
      tier,
      badgeClass,
      cadence,
      frameworks: Array.from(fw),
    };
  }, [selectedData, accessLevel, criticality, aiExposure, volume]);

  return (
    <div className="card" style={{ marginBottom: '1rem' }}>
      <div
        className="card-header"
        style={{ cursor: 'pointer', marginBottom: open ? '0.85rem' : 0 }}
        onClick={() => setOpen(!open)}
      >
        <div className="card-title">
          {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
          <Calculator size={17} color="#3b82f6" />
          <span>Automated Inherent Risk Tiering Calculator</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          <span className={`badge ${result.badgeClass}`}>{result.tier} ({result.score}/100)</span>
        </div>
      </div>

      {open && (
        <div>
          <div className="field" style={{ marginBottom: '0.85rem' }}>
            <label>1. Data Classification in Scope</label>
            <div className="chip-group">
              {DATA_OPTIONS.map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  className={`chip ${selectedData.includes(opt.id) ? 'selected' : ''}`}
                  onClick={() => toggleData(opt.id)}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div className="form-grid" style={{ marginBottom: '1rem' }}>
            <div className="field">
              <label>2. System & Network Access</label>
              <select value={accessLevel} onChange={(e) => setAccessLevel(Number(e.target.value))}>
                <option value={25}>Production Admin / Bi-directional Write API (25 pts)</option>
                <option value={20}>SSO / SCIM + Read/Write Integration (20 pts)</option>
                <option value={10}>Read-Only API / Batch SFTP (10 pts)</option>
                <option value={0}>Standalone Portal / No Integration (0 pts)</option>
              </select>
            </div>

            <div className="field">
              <label>3. Business Criticality (RTO)</label>
              <select value={criticality} onChange={(e) => setCriticality(Number(e.target.value))}>
                <option value={20}>Mission Critical — &lt; 4 hr RTO (20 pts)</option>
                <option value={12}>Important Operational — &lt; 24 hr RTO (12 pts)</option>
                <option value={5}>Standard — &lt; 72 hr RTO (5 pts)</option>
                <option value={0}>Low / Easily Replaceable (0 pts)</option>
              </select>
            </div>

            <div className="field">
              <label>4. AI & Model Training Exposure</label>
              <select value={aiExposure} onChange={(e) => setAiExposure(Number(e.target.value))}>
                <option value={15}>GenAI / LLM Processing Customer Data (15 pts)</option>
                <option value={8}>Embedded ML Analytics (No LLM) (8 pts)</option>
                <option value={0}>No AI / Traditional SaaS (0 pts)</option>
              </select>
            </div>

            <div className="field">
              <label>5. Record / User Volume</label>
              <select value={volume} onChange={(e) => setVolume(Number(e.target.value))}>
                <option value={10}>High (&gt; 100,000 records or enterprise-wide) (10 pts)</option>
                <option value={5}>Moderate (10,000 – 100,000 records) (5 pts)</option>
                <option value={0}>Low (&lt; 10,000 records / single team) (0 pts)</option>
              </select>
            </div>
          </div>

          <div
            style={{
              padding: '0.85rem 1rem',
              borderRadius: '8px',
              background: 'var(--bg-input)',
              border: '1px solid var(--border)',
              display: 'flex',
              flexWrap: 'wrap',
              gap: '1.25rem',
              alignItems: 'center',
              justifyContent: 'space-between',
            }}
          >
            <div>
              <div className="muted" style={{ fontSize: '0.78rem' }}>Calculated Inherent Tier</div>
              <div style={{ fontSize: '1.05rem', fontWeight: 700, marginTop: '0.15rem' }}>
                {result.tier} <span className="mono muted">({result.score}/100)</span>
              </div>
              <div className="muted" style={{ fontSize: '0.8rem', marginTop: '0.15rem' }}>
                Recommended Review Cadence: <strong>{result.cadence}</strong>
              </div>
            </div>

            <div>
              <div className="muted" style={{ fontSize: '0.78rem', marginBottom: '0.3rem', display: 'flex', alignItems: 'center', gap: '0.3rem' }}>
                <Sparkles size={13} color="#3b82f6" /> Recommended Assessment Frameworks
              </div>
              <div className="chip-group">
                {result.frameworks.map((f) => (
                  <span key={f} className="badge badge-info">{f}</span>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
