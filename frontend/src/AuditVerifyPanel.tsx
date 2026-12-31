import { useState } from 'react';
import { ShieldCheck, ShieldAlert, Loader2, ChevronDown, ChevronRight } from 'lucide-react';

interface BrokenLink {
  id: number;
  reason: string;
}

interface VerifiedLink {
  id: number;
  actor: string;
  action: string;
  entity_type: string;
  entity_id: string | number;
  created_at: string;
  hash_prefix: string;
  valid: boolean;
}

interface VerifyResult {
  verified: boolean;
  total_records: number;
  chain_head_hash: string;
  broken_links: BrokenLink[];
  verified_at: string;
  recent_links: VerifiedLink[];
}

interface AuditLogEntry {
  id: number;
  actor?: string;
  action?: string;
  entity_type?: string;
  entity_id?: string | number;
  before_state?: unknown;
  after_state?: unknown;
  created_at?: string;
}

export default function AuditVerifyPanel() {
  const [result, setResult] = useState<VerifyResult | null>(null);
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [expandedId, setExpandedId] = useState<number | null>(null);
  const [checking, setChecking] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const runVerification = async () => {
    setChecking(true);
    setErr(null);
    try {
      const [vRes, lRes] = await Promise.all([
        fetch('/api/audit-logs/verify'),
        fetch('/api/audit-logs'),
      ]);
      if (!vRes.ok) throw new Error(await vRes.text());
      const vData: VerifyResult = await vRes.json();
      setResult(vData);
      if (lRes.ok) {
        const lData = await lRes.json();
        setLogs(Array.isArray(lData) ? lData : lData.logs || []);
      }
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setChecking(false);
    }
  };

  const formatState = (val: unknown) => {
    if (val === null || val === undefined || val === '') return '— (none)';
    if (typeof val === 'string') {
      try {
        return JSON.stringify(JSON.parse(val), null, 2);
      } catch {
        return val;
      }
    }
    return JSON.stringify(val, null, 2);
  };

  return (
    <div className="card" style={{ marginBottom: '1rem' }}>
      <div className="card-header">
        <div>
          <h3 className="card-title">
            <ShieldCheck size={18} color="#22c55e" /> Cryptographic Audit Ledger Verification
          </h3>
          <div className="muted">
            Recomputes the SHA-256 hash chain across all audit_logs entries to confirm tamper-evidence.
          </div>
        </div>
        <button className="btn btn-primary btn-sm" onClick={runVerification} disabled={checking}>
          {checking ? <Loader2 size={14} /> : <ShieldCheck size={14} />}
          {checking ? 'Verifying Chain...' : 'Verify Ledger Integrity'}
        </button>
      </div>

      {err && <div className="alert-banner">{err}</div>}

      {result && (
        <div
          style={{
            padding: '0.85rem 1rem',
            borderRadius: '8px',
            border: `1px solid ${result.verified ? '#22c55e' : '#ef4444'}`,
            background: result.verified ? 'rgba(34, 197, 94, 0.08)' : 'rgba(239, 68, 68, 0.1)',
            marginBottom: '0.85rem',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontWeight: 600 }}>
            {result.verified ? (
              <ShieldCheck size={18} color="#22c55e" />
            ) : (
              <ShieldAlert size={18} color="#ef4444" />
            )}
            <span>
              {result.verified
                ? `Ledger Integrity Verified — ${result.total_records} record(s) intact`
                : `Tampering Detected — ${result.broken_links.length} broken link(s) found`}
            </span>
          </div>
          <div className="mono muted" style={{ marginTop: '0.35rem', fontSize: '0.8rem' }}>
            Chain Head SHA-256: {result.chain_head_hash} • Checked: {new Date(result.verified_at).toLocaleString()}
          </div>
          {result.broken_links.length > 0 && (
            <ul style={{ marginTop: '0.5rem', paddingLeft: '1.2rem', color: 'var(--critical-text)' }}>
              {result.broken_links.map((b) => (
                <li key={b.id}>
                  Record #{b.id}: {b.reason}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {result && result.recent_links.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th></th>
                <th>ID</th>
                <th>Actor</th>
                <th>Action</th>
                <th>Entity</th>
                <th>SHA-256 Prefix</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {result.recent_links.map((link) => {
                const isOpen = expandedId === link.id;
                const fullLog = logs.find((l) => l.id === link.id);
                return (
                  <>
                    <tr
                      key={link.id}
                      style={{ cursor: 'pointer' }}
                      onClick={() => setExpandedId(isOpen ? null : link.id)}
                    >
                      <td>{isOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}</td>
                      <td className="mono">#{link.id}</td>
                      <td>{link.actor}</td>
                      <td><strong>{link.action}</strong></td>
                      <td className="mono">{link.entity_type} #{link.entity_id}</td>
                      <td className="mono">{link.hash_prefix}…</td>
                      <td>
                        <span className={`badge ${link.valid ? 'badge-low' : 'badge-critical'}`}>
                          {link.valid ? 'Valid' : 'Broken'}
                        </span>
                      </td>
                    </tr>
                    {isOpen && fullLog && (
                      <tr key={`${link.id}-diff`}>
                        <td colSpan={7} style={{ background: 'var(--bg-input)', padding: '0.75rem' }}>
                          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem' }}>
                            <div>
                              <div className="muted" style={{ marginBottom: '0.25rem', fontWeight: 600 }}>Before State</div>
                              <pre className="mono" style={{ margin: 0, fontSize: '0.75rem', whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
                                {formatState(fullLog.before_state)}
                              </pre>
                            </div>
                            <div>
                              <div className="muted" style={{ marginBottom: '0.25rem', fontWeight: 600 }}>After State</div>
                              <pre className="mono" style={{ margin: 0, fontSize: '0.75rem', whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
                                {formatState(fullLog.after_state)}
                              </pre>
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
