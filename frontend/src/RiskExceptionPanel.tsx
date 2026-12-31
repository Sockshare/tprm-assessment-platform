import { useState } from 'react';
import { ShieldAlert } from 'lucide-react';
import { api } from './api';
import type { Finding } from './types';

interface Props {
  finding: Finding;
  onClose: () => void;
  onSaved: () => Promise<void>;
}

export default function RiskExceptionPanel({ finding, onClose, onSaved }: Props) {
  const [owner, setOwner] = useState(finding.exception_owner || '');
  const [control, setControl] = useState(finding.compensating_control || '');
  const [expiresAt, setExpiresAt] = useState(finding.exception_expires_at || '');
  const [actor, setActor] = useState('Julian Morrisette');
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setErr(null);
    try {
      await api.grantException(finding.id, {
        exception_approved: true,
        exception_owner: owner.trim(),
        compensating_control: control.trim(),
        exception_expires_at: expiresAt || null,
        actor: actor.trim() || 'Analyst',
      });
      await onSaved();
      onClose();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="card" style={{ borderColor: '#f97316' }}>
      <div className="card-header">
        <h3 className="card-title">
          <ShieldAlert size={16} color="#f97316" />
          Risk Exception & Compensating Control — {finding.standard_id} {finding.control_id}
        </h3>
        <button className="btn btn-sm" onClick={onClose}>Cancel</button>
      </div>

      {err && <div className="alert-banner">{err}</div>}

      <form onSubmit={handleSubmit} className="form-grid">
        <div className="field">
          <label>Risk Acceptance Owner (Exec / Business Sponsor) *</label>
          <input
            required
            value={owner}
            onChange={(e) => setOwner(e.target.value)}
            placeholder="e.g., VP of Engineering / CISO"
          />
        </div>
        <div className="field">
          <label>Exception Expiration Date *</label>
          <input
            type="date"
            required
            value={expiresAt}
            onChange={(e) => setExpiresAt(e.target.value)}
          />
        </div>
        <div className="field">
          <label>Recorded By</label>
          <input
            required
            value={actor}
            onChange={(e) => setActor(e.target.value)}
          />
        </div>
        <div className="field" style={{ gridColumn: '1 / -1' }}>
          <label>Compensating Controls & Risk Acceptance Rationale *</label>
          <textarea
            required
            rows={3}
            value={control}
            onChange={(e) => setControl(e.target.value)}
            placeholder="Document the compensating controls (e.g., network segmentation, read-only API token, DLP monitoring) that reduce residual risk until remediation..."
          />
        </div>
        <div>
          <button className="btn btn-primary" disabled={saving}>
            {saving ? 'Recording Exception...' : 'Approve Auditable Risk Exception'}
          </button>
        </div>
      </form>
    </div>
  );
}
