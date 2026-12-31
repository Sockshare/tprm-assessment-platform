import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  BookOpen,
  Download,
  FileText,
  GitCompare,
  HardDrive,
  Plus,
  Search,
  ShieldCheck,
  Upload,
} from 'lucide-react';

interface VendorItem {
  id: number;
  name: string;
}

interface Props {
  vendors: VendorItem[];
  selectedVendorId: number | null;
}

export default function AnalystWorkbench({ vendors, selectedVendorId }: Props) {
  const [subTab, setSubTab] = useState<'radar' | 'notebook' | 'diff' | 'vault' | 'reports'>('radar');
  const [vendorId, setVendorId] = useState<number>(selectedVendorId || (vendors[0]?.id ?? 0));
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  // Radar & Global Search
  const [radar, setRadar] = useState<any>(null);
  const [searchQ, setSearchQ] = useState('');
  const [searchRes, setSearchRes] = useState<any>(null);

  // Notebook & Lineage
  const [notes, setNotes] = useState<any[]>([]);
  const [lineage, setLineage] = useState<any[]>([]);
  const [noteTitle, setNoteTitle] = useState('');
  const [noteCat, setNoteCat] = useState('Meeting Note');
  const [noteBody, setNoteBody] = useState('');
  const [linType, setLinType] = useState('Contact Change');
  const [linSummary, setLinSummary] = useState('');
  const [linContact, setLinContact] = useState('');
  const [tagsInput, setTagsInput] = useState('');

  // YoY Diff
  const [diffData, setDiffData] = useState<any>(null);

  // Vault
  const [vaultFiles, setVaultFiles] = useState<any[]>([]);
  const [vaultFile, setVaultFile] = useState<File | null>(null);
  const [vaultCat, setVaultCat] = useState('SOC 2 Type II');
  const [vaultYear, setVaultYear] = useState<number>(new Date().getFullYear());
  const [vaultExp, setVaultExp] = useState('');

  // Reports & Backup
  const [reportMd, setReportMd] = useState('');
  useEffect(() => {
    if (selectedVendorId) setVendorId(selectedVendorId);
  }, [selectedVendorId]);

  const loadRadar = async () => {
    const r = await fetch('/api/workbench/radar?days_ahead=90');
    if (r.ok) setRadar(await r.json());
  };

  const loadVendorData = async (vid: number) => {
    if (!vid) return;
    const [nRes, lRes, dRes, vRes] = await Promise.all([
      fetch(`/api/workbench/notes/${vid}`),
      fetch(`/api/workbench/lineage/${vid}`),
      fetch(`/api/workbench/diff/${vid}`),
      fetch(`/api/workbench/vault/${vid}`),
    ]);
    if (nRes.ok) setNotes(await nRes.json());
    if (lRes.ok) setLineage(await lRes.json());
    if (dRes.ok) setDiffData(await dRes.json());
    if (vRes.ok) setVaultFiles(await vRes.json());
  };

  useEffect(() => {
    loadRadar();
  }, []);

  useEffect(() => {
    if (vendorId) loadVendorData(vendorId);
  }, [vendorId]);

  const handleGlobalSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (searchQ.trim().length < 2) return;
    const r = await fetch(`/api/workbench/search?q=${encodeURIComponent(searchQ.trim())}`);
    if (r.ok) setSearchRes(await r.json());
  };

  const handleAddNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!vendorId || !noteTitle.trim() || !noteBody.trim()) return;
    const r = await fetch(`/api/workbench/notes/${vendorId}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ category: noteCat, title: noteTitle, body: noteBody, tags: [] }),
    });
    if (r.ok) {
      setNoteTitle('');
      setNoteBody('');
      await loadVendorData(vendorId);
      setStatusMsg('Analyst note saved.');
    }
  };

  const handleAddLineage = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!vendorId || !linSummary.trim()) return;
    const r = await fetch(`/api/workbench/lineage/${vendorId}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ event_type: linType, summary: linSummary, contact_name: linContact }),
    });
    if (r.ok) {
      setLinSummary('');
      setLinContact('');
      await loadVendorData(vendorId);
      setStatusMsg('Vendor lineage event logged.');
    }
  };

  const handleSaveTags = async () => {
    if (!vendorId) return;
    const tags = tagsInput.split(',').map((t) => t.trim()).filter(Boolean);
    const r = await fetch(`/api/workbench/vendors/${vendorId}/tags`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tags }),
    });
    if (r.ok) setStatusMsg(`Saved tags: ${tags.join(', ') || 'none'}`);
  };

  const handleVaultUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!vendorId || !vaultFile) return;
    const fd = new FormData();
    fd.append('doc_category', vaultCat);
    fd.append('evidence_year', String(vaultYear));
    if (vaultExp) fd.append('expiration_date', vaultExp);
    fd.append('file', vaultFile);
    const r = await fetch(`/api/workbench/vault/${vendorId}`, { method: 'POST', body: fd });
    if (r.ok) {
      setVaultFile(null);
      await loadVendorData(vendorId);
      await loadRadar();
      setStatusMsg('Original binary file vaulted with SHA-256 hash.');
    }
  };

  const handleGenerateReport = async (tpl: 'executive' | 'findings') => {
    if (!vendorId) return;
    const r = await fetch(`/api/workbench/report/${vendorId}?template=${tpl}`);
    if (r.ok) setReportMd(await r.text());
  };

  const handleLocalBackup = async () => {
    const r = await fetch('/api/workbench/backup', { method: 'POST' });
    if (r.ok) {
      const d = await r.json();
      setStatusMsg(`Local backup created: ${d.backup_file} (${Math.round(d.size_bytes / 1024)} KB)`);
    }
  };

  const handleVerifyAudit = async () => {
    const r = await fetch('/api/workbench/audit/verify', { method: 'POST' });
    if (r.ok) {
      const d = await r.json();
      setStatusMsg(`Audit Ledger ${d.integrity_status}: ${d.total_entries} entries verified (${d.missing_hashes} missing hashes).`);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
      {/* Top Controls */}
      <div className="card">
        <div className="card-header">
          <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
            <button className={`btn btn-sm ${subTab === 'radar' ? 'btn-primary' : ''}`} onClick={() => setSubTab('radar')}>
              <AlertTriangle size={14} /> Radar & Global Search
            </button>
            <button className={`btn btn-sm ${subTab === 'notebook' ? 'btn-primary' : ''}`} onClick={() => setSubTab('notebook')}>
              <BookOpen size={14} /> Notebook & Lineage
            </button>
            <button className={`btn btn-sm ${subTab === 'diff' ? 'btn-primary' : ''}`} onClick={() => setSubTab('diff')}>
              <GitCompare size={14} /> YoY Diff
            </button>
            <button className={`btn btn-sm ${subTab === 'vault' ? 'btn-primary' : ''}`} onClick={() => setSubTab('vault')}>
              <Archive size={14} /> Evidence Vault & Dossier
            </button>
            <button className={`btn btn-sm ${subTab === 'reports' ? 'btn-primary' : ''}`} onClick={() => setSubTab('reports')}>
              <FileText size={14} /> Reports & Backup
            </button>
          </div>
          <select value={vendorId} onChange={(e) => setVendorId(Number(e.target.value))} style={{ minWidth: '220px' }}>
            {vendors.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
              </option>
            ))}
          </select>
        </div>

        {statusMsg && (
          <div style={{ padding: '0.55rem 0.85rem', borderRadius: '6px', background: 'rgba(59,130,246,0.12)', color: '#93c5fd', fontSize: '0.82rem' }}>
            {statusMsg}
          </div>
        )}
      </div>

      {/* 1. RADAR & CROSS-YEAR GLOBAL SEARCH */}
      {subTab === 'radar' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          <div className="card">
            <h3 className="card-title"><Search size={16} color="#3b82f6" /> Cross-Year Global Search (Notes + Findings + pgvector RAG)</h3>
            <form onSubmit={handleGlobalSearch} style={{ display: 'flex', gap: '0.5rem', marginTop: '0.75rem' }}>
              <input
                style={{ flex: 1 }}
                placeholder="Search across all years (e.g., Okta, API key rotation, encryption, SOC 2)..."
                value={searchQ}
                onChange={(e) => setSearchQ(e.target.value)}
              />
              <button type="submit" className="btn btn-primary btn-sm">Search</button>
            </form>
            {searchRes && (
              <div style={{ marginTop: '1rem', display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
                <div>
                  <strong>Findings Matches ({searchRes.findings?.length || 0})</strong>
                  {(searchRes.findings || []).map((f: any) => (
                    <div key={f.id} style={{ padding: '0.5rem', marginTop: '0.4rem', borderRadius: '6px', background: 'rgba(15,23,42,0.5)', fontSize: '0.8rem' }}>
                      <strong>{f.vendor_name}</strong> ({f.control_id}): {f.control_title} [{f.verdict}]
                    </div>
                  ))}
                </div>
                <div>
                  <strong>Notes ({searchRes.notes?.length || 0}) & Evidence Chunks ({searchRes.evidence_chunks?.length || 0})</strong>
                  {(searchRes.notes || []).map((n: any) => (
                    <div key={n.id} style={{ padding: '0.5rem', marginTop: '0.4rem', borderRadius: '6px', background: 'rgba(15,23,42,0.5)', fontSize: '0.8rem' }}>
                      <strong>[{n.vendor_name}] {n.title}:</strong> {n.body}
                    </div>
                  ))}
                  {(searchRes.evidence_chunks || []).map((c: any, idx: number) => (
                    <div key={idx} style={{ padding: '0.5rem', marginTop: '0.4rem', borderRadius: '6px', background: 'rgba(30,41,59,0.5)', fontSize: '0.78rem' }}>
                      <strong>{c.filename}</strong>: {String(c.chunk_text || '').slice(0, 160)}...
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div className="card">
            <h3 className="card-title"><AlertTriangle size={16} color="#f59e0b" /> 90-Day Expiration & SLA Radar ({radar?.total_alerts ?? 0} alerts)</h3>
            <table className="table" style={{ marginTop: '0.75rem' }}>
              <thead>
                <tr>
                  <th>Urgency</th>
                  <th>Type</th>
                  <th>Vendor</th>
                  <th>Item</th>
                  <th>Due Date</th>
                </tr>
              </thead>
              <tbody>
                {(radar?.alerts || []).map((a: any, i: number) => (
                  <tr key={i}>
                    <td style={{ color: a.urgency === 'Overdue' ? '#f87171' : '#fbbf24' }}>{a.urgency}</td>
                    <td>{a.type}</td>
                    <td><strong>{a.vendor_name}</strong></td>
                    <td>{a.item}</td>
                    <td className="mono">{a.due_date} ({a.days_left}d)</td>
                  </tr>
                ))}
                {(radar?.alerts || []).length === 0 && (
                  <tr><td colSpan={5} className="muted" style={{ textAlign: 'center', padding: '1rem' }}>No overdue or expiring items in the next 90 days.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* 2. ANALYST NOTEBOOK, LINEAGE & TAGS */}
      {subTab === 'notebook' && (
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
          <div className="card">
            <h3 className="card-title"><BookOpen size={16} color="#3b82f6" /> Timestamped Analyst Notebook</h3>
            <form onSubmit={handleAddNote} style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem', margin: '0.75rem 0' }}>
              <div style={{ display: 'flex', gap: '0.5rem' }}>
                <select value={noteCat} onChange={(e) => setNoteCat(e.target.value)}>
                  <option>Meeting Note</option>
                  <option>Red Flag</option>
                  <option>Vendor Promise</option>
                  <option>Annual Review</option>
                </select>
                <input style={{ flex: 1 }} placeholder="Note title..." value={noteTitle} onChange={(e) => setNoteTitle(e.target.value)} required />
              </div>
              <textarea rows={3} placeholder="Capture context, call takeaways, or follow-up items..." value={noteBody} onChange={(e) => setNoteBody(e.target.value)} required />
              <button type="submit" className="btn btn-primary btn-sm"><Plus size={14} /> Add Note</button>
            </form>
            {notes.map((n) => (
              <div key={n.id} style={{ padding: '0.65rem', marginBottom: '0.5rem', borderRadius: '6px', background: 'rgba(15,23,42,0.5)', border: '1px solid rgba(148,163,184,0.15)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.82rem' }}>
                  <strong>[{n.category}] {n.title}</strong>
                  <span className="muted">{String(n.created_at).slice(0, 10)}</span>
                </div>
                <p style={{ margin: '0.35rem 0 0 0', fontSize: '0.8rem', color: '#cbd5e1' }}>{n.body}</p>
              </div>
            ))}
          </div>

          <div className="card">
            <h3 className="card-title">Vendor Lineage & Tags</h3>
            <div style={{ display: 'flex', gap: '0.5rem', margin: '0.75rem 0' }}>
              <input style={{ flex: 1 }} placeholder="Tags (comma-separated: ai-vendor, pci-scope, watch-list)" value={tagsInput} onChange={(e) => setTagsInput(e.target.value)} />
              <button className="btn btn-sm" onClick={handleSaveTags}>Save Tags</button>
            </div>
            <form onSubmit={handleAddLineage} style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem', marginBottom: '0.85rem' }}>
              <select value={linType} onChange={(e) => setLinType(e.target.value)}>
                <option>Contact Change</option>
                <option>M&A / Acquisition</option>
                <option>Rebrand</option>
                <option>Scope Expansion</option>
              </select>
              <input placeholder="Security Contact Name (optional)" value={linContact} onChange={(e) => setLinContact(e.target.value)} />
              <input placeholder="Summary of change..." value={linSummary} onChange={(e) => setLinSummary(e.target.value)} required />
              <button type="submit" className="btn btn-primary btn-sm"><Plus size={14} /> Log Lineage Event</button>
            </form>
            {lineage.map((l) => (
              <div key={l.id} style={{ padding: '0.55rem', marginBottom: '0.45rem', borderRadius: '6px', background: 'rgba(15,23,42,0.5)', fontSize: '0.8rem' }}>
                <strong>{l.event_date} | {l.event_type}:</strong> {l.summary} {l.contact_name ? `(${l.contact_name})` : ''}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* 3. YEAR-OVER-YEAR DIFF */}
      {subTab === 'diff' && (
        <div className="card">
          <h3 className="card-title"><GitCompare size={16} color="#3b82f6" /> Year-over-Year Assessment Diff</h3>
          {!diffData?.diff ? (
            <p className="muted" style={{ marginTop: '0.75rem' }}>Run at least 2 assessments for this vendor to compare changes over time.</p>
          ) : (
            <div style={{ marginTop: '0.75rem', display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
              <div style={{ display: 'flex', gap: '1.5rem', fontSize: '0.86rem' }}>
                <span><strong>Baseline:</strong> {diffData.diff.baseline.version_label} ({diffData.diff.baseline.overall_score}%)</span>
                <span><strong>Current:</strong> {diffData.diff.current.version_label} ({diffData.diff.current.overall_score}%)</span>
                <span style={{ color: diffData.diff.score_delta >= 0 ? '#4ade80' : '#f87171' }}>
                  <strong>Delta:</strong> {diffData.diff.score_delta >= 0 ? '+' : ''}{diffData.diff.score_delta}%
                </span>
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '0.75rem' }}>
                <div>
                  <strong style={{ color: '#f87171' }}>New Gaps ({diffData.diff.new_gaps.length})</strong>
                  {diffData.diff.new_gaps.map((g: any) => <div key={g.key} style={{ fontSize: '0.8rem', marginTop: '0.35rem' }}>{g.key}: {g.control_title}</div>)}
                </div>
                <div>
                  <strong style={{ color: '#4ade80' }}>Closed Gaps ({diffData.diff.closed_gaps.length})</strong>
                  {diffData.diff.closed_gaps.map((g: any) => <div key={g.key} style={{ fontSize: '0.8rem', marginTop: '0.35rem' }}>{g.key}: {g.control_title}</div>)}
                </div>
                <div>
                  <strong style={{ color: '#fbbf24' }}>Persistent Gaps ({diffData.diff.persistent_gaps.length})</strong>
                  {diffData.diff.persistent_gaps.map((g: any) => <div key={g.key} style={{ fontSize: '0.8rem', marginTop: '0.35rem' }}>{g.key}: {g.control_title}</div>)}
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* 4. RAW BINARY EVIDENCE VAULT & PORTABLE ZIP DOSSIER */}
      {subTab === 'vault' && (
        <div className="card">
          <div className="card-header">
            <h3 className="card-title"><Archive size={16} color="#3b82f6" /> Raw Binary Evidence Vault</h3>
            <a className="btn btn-primary btn-sm" href={`/api/workbench/dossier/${vendorId}`} download>
              <Download size={14} /> Export Portable Vendor Dossier (.zip)
            </a>
          </div>
          <form onSubmit={handleVaultUpload} style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '1rem', alignItems: 'center' }}>
            <input placeholder="Category (SOC 2, Pen Test, Policy)" value={vaultCat} onChange={(e) => setVaultCat(e.target.value)} />
            <input type="number" style={{ width: '90px' }} value={vaultYear} onChange={(e) => setVaultYear(Number(e.target.value))} />
            <input type="date" title="Expiration Date (optional)" value={vaultExp} onChange={(e) => setVaultExp(e.target.value)} />
            <input type="file" onChange={(e) => setVaultFile(e.target.files?.[0] || null)} required />
            <button type="submit" className="btn btn-primary btn-sm" disabled={!vaultFile}><Upload size={14} /> Vault File</button>
          </form>
          <table className="table">
            <thead>
              <tr><th>Year</th><th>Filename</th><th>Category</th><th>Expiration</th><th>SHA-256</th><th></th></tr>
            </thead>
            <tbody>
              {vaultFiles.map((vf) => (
                <tr key={vf.id}>
                  <td className="mono">{vf.evidence_year}</td>
                  <td>{vf.original_filename}</td>
                  <td>{vf.doc_category}</td>
                  <td className="mono">{vf.expiration_date || '-'}</td>
                  <td className="mono" style={{ fontSize: '0.74rem' }}>{String(vf.sha256_hash).slice(0, 14)}...</td>
                  <td><a className="btn btn-sm" href={`/api/workbench/vault/download/${vf.id}`} download><Download size={13} /></a></td>
                </tr>
              ))}
              {vaultFiles.length === 0 && (
                <tr><td colSpan={6} className="muted" style={{ textAlign: 'center', padding: '1rem' }}>No raw binary files vaulted for this vendor yet.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* 5. REPORTS, LOCAL BACKUP & AUDIT VERIFICATION */}
      {subTab === 'reports' && (
        <div className="card">
          <div className="card-header">
            <h3 className="card-title"><FileText size={16} color="#3b82f6" /> Reusable Reports & 10-Year Durability</h3>
            <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
              <button className="btn btn-sm" onClick={() => handleGenerateReport('executive')}>Executive Briefing (.md)</button>
              <button className="btn btn-sm" onClick={() => handleGenerateReport('findings')}>Open Findings Tracker (.md)</button>
              <button className="btn btn-sm" onClick={handleLocalBackup}><HardDrive size={14} /> Run Local Backup</button>
              <button className="btn btn-sm" onClick={handleVerifyAudit}><ShieldCheck size={14} /> Verify Audit Ledger</button>
            </div>
          </div>
          {reportMd && (
            <textarea
              readOnly
              rows={16}
              value={reportMd}
              style={{ width: '100%', fontFamily: 'monospace', fontSize: '0.82rem', marginTop: '0.75rem' }}
            />
          )}
        </div>
      )}
    </div>
  );
}
