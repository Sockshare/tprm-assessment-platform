import React, { useCallback, useEffect, useState } from "react";

interface GovWorkspaceProps {
  apiBase?: string;
}

const DEFAULT_API = "http://127.0.0.1:8000";

// ============================================================================
// 1. Unified Risk Register & Exceptions (RISK)
// ============================================================================

export const RiskRegisterWorkspace: React.FC<GovWorkspaceProps> = ({ apiBase = DEFAULT_API }) => {
  const [risks, setRisks] = useState<any[]>([]);
  const [title, setTitle] = useState("");
  const [sourceModule, setSourceModule] = useState("risk");
  const [severity, setSeverity] = useState("High");
  const [treatment, setTreatment] = useState("Mitigate");
  const [controls, setControls] = useState("");
  const [expiresOn, setExpiresOn] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    fetch(`${apiBase}/api/gov/risks`)
      .then((r) => r.json())
      .then((d) => {
        setRisks(d.risks || []);
        setError(null);
      })
      .catch((e) => setError(e.message || "Failed to load risks"));
  }, [apiBase]);

  useEffect(() => {
    load();
  }, [load]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    const res = await fetch(`${apiBase}/api/gov/risks`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: title.trim(),
        source_module: sourceModule,
        severity,
        treatment,
        compensating_controls: controls.trim(),
        exception_expires_on: expiresOn || null,
      }),
    });
    if (!res.ok) {
      setError(`Create failed (HTTP ${res.status})`);
      return;
    }
    setTitle("");
    setControls("");
    setExpiresOn("");
    load();
  };

  const handleStatus = async (id: number, status: string) => {
    await fetch(`${apiBase}/api/gov/risks/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    load();
  };

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6 text-slate-100">
      <div>
        <h1 className="text-2xl font-bold text-white">Unified Risk Register & Exceptions</h1>
        <p className="text-xs text-slate-400 mt-1">
          Track open security gaps, risk treatments, compensating controls, and expiring exceptions across all modules.
        </p>
      </div>
      {error && <div className="p-3 rounded-lg bg-red-950/60 border border-red-800 text-xs text-red-200">{error}</div>}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <form onSubmit={handleCreate} className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3 h-fit">
          <h2 className="text-sm font-semibold text-cyan-300">Log Risk or Exception</h2>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Risk or exception title..."
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
            required
          />
          <div className="grid grid-cols-3 gap-2">
            <select value={sourceModule} onChange={(e) => setSourceModule(e.target.value)} className="px-2 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white">
              <option value="risk">RISK</option>
              <option value="tpra">TPRA</option>
              <option value="app">APP</option>
              <option value="fw">FW</option>
              <option value="iam">IAM</option>
            </select>
            <select value={severity} onChange={(e) => setSeverity(e.target.value)} className="px-2 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white">
              <option value="Critical">Critical</option>
              <option value="High">High</option>
              <option value="Medium">Medium</option>
              <option value="Low">Low</option>
            </select>
            <select value={treatment} onChange={(e) => setTreatment(e.target.value)} className="px-2 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white">
              <option value="Mitigate">Mitigate</option>
              <option value="Accept">Accept</option>
              <option value="Transfer">Transfer</option>
              <option value="Avoid">Avoid</option>
            </select>
          </div>
          <textarea
            value={controls}
            onChange={(e) => setControls(e.target.value)}
            rows={3}
            placeholder="Compensating controls or mitigation plan..."
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
          />
          <div className="space-y-1">
            <label className="text-[11px] text-slate-400">Exception Expiration Date (Optional)</label>
            <input
              type="date"
              value={expiresOn}
              onChange={(e) => setExpiresOn(e.target.value)}
              className="w-full px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
            />
          </div>
          <button type="submit" className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white cursor-pointer">
            Add to Risk Register
          </button>
        </form>

        <div className="lg:col-span-2 rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3">
          <h2 className="text-sm font-semibold text-white">Risk Register ({risks.length})</h2>
          {risks.length === 0 ? (
            <div className="text-xs text-slate-500 py-10 text-center border border-dashed border-slate-800 rounded-lg">
              No risk items logged yet.
            </div>
          ) : (
            <div className="space-y-2.5">
              {risks.map((r) => (
                <div key={r.id} className="p-4 rounded-lg bg-slate-950 border border-slate-800 space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono px-2 py-0.5 rounded bg-cyan-950 text-cyan-300 border border-cyan-800">{r.risk_code}</span>
                      <span className="text-sm font-semibold text-white">{r.title}</span>
                      <span className="text-[11px] px-2 py-0.5 rounded bg-red-950 text-red-300 border border-red-800/60">{r.severity}</span>
                    </div>
                    <select
                      value={r.status}
                      onChange={(e) => handleStatus(r.id, e.target.value)}
                      className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-xs text-emerald-300"
                    >
                      <option value="Open">Open</option>
                      <option value="In Mitigation">In Mitigation</option>
                      <option value="Accepted">Accepted</option>
                      <option value="Closed">Closed</option>
                    </select>
                  </div>
                  <div className="text-xs text-slate-400">
                    Source: {r.source_module.toUpperCase()} | Treatment: {r.treatment} | Expires: {r.exception_expires_on || "None"}
                  </div>
                  {r.compensating_controls && <div className="text-xs text-slate-300">{r.compensating_controls}</div>}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

// ============================================================================
// 2. Policy, Standards & Control Crosswalk (POL)
// ============================================================================

export const PolicyCrosswalkWorkspace: React.FC<GovWorkspaceProps> = ({ apiBase = DEFAULT_API }) => {
  const [policies, setPolicies] = useState<any[]>([]);
  const [controls, setControls] = useState<any[]>([]);
  const [polTitle, setPolTitle] = useState("");
  const [polVersion, setPolVersion] = useState("1.0");
  const [nextReview, setNextReview] = useState("");

  const [ctrlTitle, setCtrlTitle] = useState("");
  const [soc2Ref, setSoc2Ref] = useState("");
  const [nistRef, setNistRef] = useState("");
  const [isoRef, setIsoRef] = useState("");
  const [cmmcRef, setCmmcRef] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    fetch(`${apiBase}/api/gov/policies`)
      .then((r) => r.json())
      .then((d) => {
        setPolicies(d.policies || []);
        setControls(d.controls || []);
        setError(null);
      })
      .catch((e) => setError(e.message || "Failed to load policies"));
  }, [apiBase]);

  useEffect(() => {
    load();
  }, [load]);

  const handleCreatePolicy = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!polTitle.trim()) return;
    await fetch(`${apiBase}/api/gov/policies`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: polTitle.trim(),
        version: polVersion.trim() || "1.0",
        next_review_date: nextReview || null,
      }),
    });
    setPolTitle("");
    setNextReview("");
    load();
  };

  const handleCreateControl = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ctrlTitle.trim()) return;
    await fetch(`${apiBase}/api/gov/controls`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        control_title: ctrlTitle.trim(),
        soc2_ref: soc2Ref.trim(),
        nist_800_53_ref: nistRef.trim(),
        iso_27001_ref: isoRef.trim(),
        cmmc_ref: cmmcRef.trim(),
      }),
    });
    setCtrlTitle("");
    setSoc2Ref("");
    setNistRef("");
    setIsoRef("");
    setCmmcRef("");
    load();
  };

  const handleControlStatus = async (id: number, status: string) => {
    await fetch(`${apiBase}/api/gov/controls/${id}/status`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    load();
  };

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6 text-slate-100">
      <div>
        <h1 className="text-2xl font-bold text-white">Policy, Standards & Control Crosswalk</h1>
        <p className="text-xs text-slate-400 mt-1">
          Manage versioned security policies and test-once-comply-many control mappings across SOC 2, NIST 800-53, ISO 27001, and CMMC.
        </p>
      </div>
      {error && <div className="p-3 rounded-lg bg-red-950/60 border border-red-800 text-xs text-red-200">{error}</div>}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="space-y-4">
          <form onSubmit={handleCreatePolicy} className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3">
            <h2 className="text-sm font-semibold text-cyan-300">Register Policy</h2>
            <input
              value={polTitle}
              onChange={(e) => setPolTitle(e.target.value)}
              placeholder="Policy title (e.g., Access Control Policy)"
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
              required
            />
            <div className="grid grid-cols-2 gap-2">
              <input value={polVersion} onChange={(e) => setPolVersion(e.target.value)} placeholder="Version" className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white" />
              <input type="date" value={nextReview} onChange={(e) => setNextReview(e.target.value)} className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white" />
            </div>
            <button type="submit" className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white cursor-pointer">
              Save Policy
            </button>
          </form>

          <div className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-2.5">
            <h2 className="text-sm font-semibold text-white">Policies ({policies.length})</h2>
            {policies.length === 0 ? (
              <p className="text-xs text-slate-500">No policies registered yet.</p>
            ) : (
              policies.map((p) => (
                <div key={p.id} className="p-3 rounded-lg bg-slate-950 border border-slate-800 flex items-center justify-between">
                  <div>
                    <span className="text-xs font-mono text-cyan-300 mr-2">{p.policy_code}</span>
                    <span className="text-sm font-semibold text-white">{p.title}</span>
                    <div className="text-[11px] text-slate-400">v{p.version} | Review: {p.next_review_date || "TBD"}</div>
                  </div>
                  <span className="text-xs px-2 py-0.5 rounded bg-slate-800 text-emerald-300">{p.status}</span>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="space-y-4">
          <form onSubmit={handleCreateControl} className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3">
            <h2 className="text-sm font-semibold text-amber-300">Map Control Crosswalk</h2>
            <input
              value={ctrlTitle}
              onChange={(e) => setCtrlTitle(e.target.value)}
              placeholder="Control objective (e.g., MFA for privileged accounts)"
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
              required
            />
            <div className="grid grid-cols-2 gap-2">
              <input value={soc2Ref} onChange={(e) => setSoc2Ref(e.target.value)} placeholder="SOC 2 (e.g., CC6.1)" className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white" />
              <input value={nistRef} onChange={(e) => setNistRef(e.target.value)} placeholder="NIST 800-53 (e.g., IA-2)" className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white" />
              <input value={isoRef} onChange={(e) => setIsoRef(e.target.value)} placeholder="ISO 27001 (e.g., A.8.5)" className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white" />
              <input value={cmmcRef} onChange={(e) => setCmmcRef(e.target.value)} placeholder="CMMC (e.g., IA.L2-3.5.3)" className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white" />
            </div>
            <button type="submit" className="w-full py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-amber-300 cursor-pointer">
              Add Control Mapping
            </button>
          </form>

          <div className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-2.5">
            <h2 className="text-sm font-semibold text-white">Control Crosswalk ({controls.length})</h2>
            {controls.length === 0 ? (
              <p className="text-xs text-slate-500">No controls mapped yet.</p>
            ) : (
              controls.map((c) => (
                <div key={c.id} className="p-3 rounded-lg bg-slate-950 border border-slate-800 space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <div>
                      <span className="text-xs font-mono text-amber-300 mr-2">{c.control_code}</span>
                      <span className="text-sm font-semibold text-white">{c.control_title}</span>
                    </div>
                    <select
                      value={c.test_status}
                      onChange={(e) => handleControlStatus(c.id, e.target.value)}
                      className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-xs text-emerald-300"
                    >
                      <option value="Untested">Untested</option>
                      <option value="Pass">Pass</option>
                      <option value="Partial">Partial</option>
                      <option value="Fail">Fail</option>
                    </select>
                  </div>
                  <div className="text-[11px] font-mono text-slate-400">
                    SOC2: {c.soc2_ref || "-"} | NIST: {c.nist_800_53_ref || "-"} | ISO: {c.iso_27001_ref || "-"} | CMMC: {c.cmmc_ref || "-"}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
};

// ============================================================================
// 3. Audit & Evidence Management (AUD)
// ============================================================================

export const AuditWorkspace: React.FC<GovWorkspaceProps> = ({ apiBase = DEFAULT_API }) => {
  const [audits, setAudits] = useState<any[]>([]);
  const [selected, setSelected] = useState<any | null>(null);
  const [evidence, setEvidence] = useState<any[]>([]);
  const [title, setTitle] = useState("");
  const [framework, setFramework] = useState("SOC 2");
  const [auditor, setAuditor] = useState("");
  const [targetEnd, setTargetEnd] = useState("");
  const [evControl, setEvControl] = useState("");
  const [evTitle, setEvTitle] = useState("");
  const [error, setError] = useState<string | null>(null);

  const loadAudits = useCallback(() => {
    fetch(`${apiBase}/api/gov/audits`)
      .then((r) => r.json())
      .then((d) => {
        setAudits(d.audits || []);
        setError(null);
      })
      .catch((e) => setError(e.message || "Failed to load audits"));
  }, [apiBase]);

  useEffect(() => {
    loadAudits();
  }, [loadAudits]);

  const loadEvidence = useCallback(
    (auditId: number) => {
      fetch(`${apiBase}/api/gov/audits/${auditId}/evidence`)
        .then((r) => r.json())
        .then((d) => setEvidence(d.evidence_requests || []))
        .catch(() => setEvidence([]));
    },
    [apiBase]
  );

  const handleCreateAudit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    const res = await fetch(`${apiBase}/api/gov/audits`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: title.trim(),
        framework,
        auditor: auditor.trim(),
        target_end_date: targetEnd || null,
      }),
    });
    if (res.ok) {
      const created = await res.json();
      setTitle("");
      setAuditor("");
      setTargetEnd("");
      loadAudits();
      setSelected(created);
      loadEvidence(created.id);
    }
  };

  const handleCreateEvidence = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected || !evControl.trim() || !evTitle.trim()) return;
    await fetch(`${apiBase}/api/gov/audits/${selected.id}/evidence`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ control_ref: evControl.trim(), request_title: evTitle.trim() }),
    });
    setEvControl("");
    setEvTitle("");
    loadEvidence(selected.id);
    loadAudits();
  };

  const handleEvidenceStatus = async (reqId: number, status: string) => {
    await fetch(`${apiBase}/api/gov/audits/evidence/${reqId}/status`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    if (selected) {
      loadEvidence(selected.id);
      loadAudits();
    }
  };

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6 text-slate-100">
      <div>
        <h1 className="text-2xl font-bold text-white">Audit & Evidence Management</h1>
        <p className="text-xs text-slate-400 mt-1">
          Coordinate internal and external audit engagements and track control evidence collection requests.
        </p>
      </div>
      {error && <div className="p-3 rounded-lg bg-red-950/60 border border-red-800 text-xs text-red-200">{error}</div>}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="space-y-4">
          <form onSubmit={handleCreateAudit} className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3">
            <h2 className="text-sm font-semibold text-cyan-300">New Audit Engagement</h2>
            <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Audit title (e.g., FY27 SOC 2 Type II)" className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white" required />
            <div className="grid grid-cols-2 gap-2">
              <select value={framework} onChange={(e) => setFramework(e.target.value)} className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white">
                <option value="SOC 2">SOC 2</option>
                <option value="ISO 27001">ISO 27001</option>
                <option value="CMMC">CMMC</option>
                <option value="PCI-DSS">PCI-DSS</option>
                <option value="NIST 800-53">NIST 800-53</option>
              </select>
              <input value={auditor} onChange={(e) => setAuditor(e.target.value)} placeholder="Auditor / Firm" className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white" />
            </div>
            <input type="date" value={targetEnd} onChange={(e) => setTargetEnd(e.target.value)} className="w-full px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white" />
            <button type="submit" className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white cursor-pointer">
              Create Engagement
            </button>
          </form>

          <div className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-2">
            <h2 className="text-sm font-semibold text-white">Engagements ({audits.length})</h2>
            {audits.map((a) => (
              <button
                key={a.id}
                onClick={() => {
                  setSelected(a);
                  loadEvidence(a.id);
                }}
                className={`w-full text-left p-3 rounded-lg border transition cursor-pointer ${
                  selected?.id === a.id ? "bg-cyan-950/40 border-cyan-500" : "bg-slate-950 border-slate-800 hover:border-slate-700"
                }`}
              >
                <div className="text-xs font-mono text-cyan-300">{a.audit_code} | {a.framework}</div>
                <div className="text-sm font-semibold text-white">{a.title}</div>
                <div className="text-[11px] text-slate-400">{a.status} | {a.evidence_open ?? 0} open / {a.evidence_total ?? 0} PBCs</div>
              </button>
            ))}
          </div>
        </div>

        <div className="lg:col-span-2 rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-4">
          {!selected ? (
            <div className="text-xs text-slate-500 py-16 text-center">Select or create an audit engagement to manage evidence requests (PBCs).</div>
          ) : (
            <>
              <div className="border-b border-slate-800 pb-3">
                <span className="text-xs font-mono text-cyan-400">{selected.audit_code}</span>
                <h2 className="text-lg font-bold text-white">{selected.title}</h2>
              </div>
              <form onSubmit={handleCreateEvidence} className="flex flex-wrap gap-2">
                <input value={evControl} onChange={(e) => setEvControl(e.target.value)} placeholder="Control (CC6.1)" className="w-36 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white font-mono" required />
                <input value={evTitle} onChange={(e) => setEvTitle(e.target.value)} placeholder="Evidence request title..." className="flex-1 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white" required />
                <button type="submit" className="px-4 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white cursor-pointer">Add PBC</button>
              </form>
              <div className="space-y-2">
                {evidence.map((ev) => (
                  <div key={ev.id} className="p-3 rounded-lg bg-slate-950 border border-slate-800 flex items-center justify-between gap-2">
                    <div>
                      <span className="text-xs font-mono text-amber-300 mr-2">{ev.control_ref}</span>
                      <span className="text-xs text-white">{ev.request_title}</span>
                    </div>
                    <select value={ev.status} onChange={(e) => handleEvidenceStatus(ev.id, e.target.value)} className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-xs text-emerald-300">
                      <option value="Open">Open</option>
                      <option value="Collected">Collected</option>
                      <option value="Verified">Verified</option>
                      <option value="Waived">Waived</option>
                    </select>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};

// ============================================================================
// 4. Business Continuity & Disaster Recovery (BCDR)
// ============================================================================

export const BcdrWorkspace: React.FC<GovWorkspaceProps> = ({ apiBase = DEFAULT_API }) => {
  const [plans, setPlans] = useState<any[]>([]);
  const [systemName, setSystemName] = useState("");
  const [biaTier, setBiaTier] = useState("Tier 1");
  const [rto, setRto] = useState(4);
  const [rpo, setRpo] = useState(1);
  const [nextTest, setNextTest] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    fetch(`${apiBase}/api/gov/bcdr`)
      .then((r) => r.json())
      .then((d) => {
        setPlans(d.plans || []);
        setError(null);
      })
      .catch((e) => setError(e.message || "Failed to load BCDR plans"));
  }, [apiBase]);

  useEffect(() => {
    load();
  }, [load]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!systemName.trim()) return;
    await fetch(`${apiBase}/api/gov/bcdr`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        system_name: systemName.trim(),
        bia_tier: biaTier,
        rto_hours: Number(rto),
        rpo_hours: Number(rpo),
        next_dr_test_date: nextTest || null,
      }),
    });
    setSystemName("");
    setNextTest("");
    load();
  };

  const handleStatus = async (id: number, failover_status: string) => {
    await fetch(`${apiBase}/api/gov/bcdr/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ failover_status }),
    });
    load();
  };

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6 text-slate-100">
      <div>
        <h1 className="text-2xl font-bold text-white">Business Continuity & Disaster Recovery</h1>
        <p className="text-xs text-slate-400 mt-1">
          Track BIA criticality tiers, RTO/RPO recovery objectives, DR test schedules, and failover readiness.
        </p>
      </div>
      {error && <div className="p-3 rounded-lg bg-red-950/60 border border-red-800 text-xs text-red-200">{error}</div>}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <form onSubmit={handleCreate} className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3 h-fit">
          <h2 className="text-sm font-semibold text-cyan-300">Register BCDR Plan</h2>
          <input value={systemName} onChange={(e) => setSystemName(e.target.value)} placeholder="System or service name..." className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white" required />
          <select value={biaTier} onChange={(e) => setBiaTier(e.target.value)} className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white">
            <option value="Tier 0">Tier 0 (Mission Critical)</option>
            <option value="Tier 1">Tier 1 (Critical)</option>
            <option value="Tier 2">Tier 2 (Important)</option>
            <option value="Tier 3">Tier 3 (Deferrable)</option>
          </select>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="text-[11px] text-slate-400">RTO (Hours)</label>
              <input type="number" min={0} value={rto} onChange={(e) => setRto(Number(e.target.value))} className="w-full px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white" />
            </div>
            <div>
              <label className="text-[11px] text-slate-400">RPO (Hours)</label>
              <input type="number" min={0} value={rpo} onChange={(e) => setRpo(Number(e.target.value))} className="w-full px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white" />
            </div>
          </div>
          <div>
            <label className="text-[11px] text-slate-400">Next DR Test Date</label>
            <input type="date" value={nextTest} onChange={(e) => setNextTest(e.target.value)} className="w-full px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white" />
          </div>
          <button type="submit" className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white cursor-pointer">Save BCDR Plan</button>
        </form>

        <div className="lg:col-span-2 rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3">
          <h2 className="text-sm font-semibold text-white">Recovery Plans ({plans.length})</h2>
          {plans.length === 0 ? (
            <div className="text-xs text-slate-500 py-10 text-center border border-dashed border-slate-800 rounded-lg">No BCDR plans registered yet.</div>
          ) : (
            <div className="space-y-2.5">
              {plans.map((p) => (
                <div key={p.id} className="p-4 rounded-lg bg-slate-950 border border-slate-800 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="text-xs font-mono text-cyan-300 mr-2">{p.bcdr_code}</span>
                    <span className="text-sm font-semibold text-white">{p.system_name}</span>
                    <div className="text-xs text-slate-400 mt-0.5">
                      {p.bia_tier} | RTO: {p.rto_hours}h | RPO: {p.rpo_hours}h | Next Test: {p.next_dr_test_date || "TBD"}
                    </div>
                  </div>
                  <select value={p.failover_status} onChange={(e) => handleStatus(p.id, e.target.value)} className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-xs text-emerald-300">
                    <option value="Pending Test">Pending Test</option>
                    <option value="Passed">Passed</option>
                    <option value="Partial">Partial</option>
                    <option value="Failed">Failed</option>
                  </select>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

// ============================================================================
// 5. Security Incidents & AI Governance (INC/AI)
// ============================================================================

export const IncidentsAiWorkspace: React.FC<GovWorkspaceProps> = ({ apiBase = DEFAULT_API }) => {
  const [incidents, setIncidents] = useState<any[]>([]);
  const [models, setModels] = useState<any[]>([]);
  const [incTitle, setIncTitle] = useState("");
  const [incSeverity, setIncSeverity] = useState("High");
  const [incSummary, setIncSummary] = useState("");

  const [aiName, setAiName] = useState("");
  const [aiProvider, setAiProvider] = useState("Local (Ollama)");
  const [aiHosting, setAiHosting] = useState("Air-Gapped Local");
  const [aiGuardrails, setAiGuardrails] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    Promise.all([
      fetch(`${apiBase}/api/gov/incidents`).then((r) => r.json()),
      fetch(`${apiBase}/api/gov/ai-registry`).then((r) => r.json()),
    ])
      .then(([incData, aiData]) => {
        setIncidents(incData.incidents || []);
        setModels(aiData.models || []);
        setError(null);
      })
      .catch((e) => setError(e.message || "Failed to load INC/AI data"));
  }, [apiBase]);

  useEffect(() => {
    load();
  }, [load]);

  const handleCreateIncident = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!incTitle.trim()) return;
    await fetch(`${apiBase}/api/gov/incidents`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: incTitle.trim(), severity: incSeverity, containment_summary: incSummary.trim() }),
    });
    setIncTitle("");
    setIncSummary("");
    load();
  };

  const handleCreateAi = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!aiName.trim()) return;
    await fetch(`${apiBase}/api/gov/ai-registry`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        model_name: aiName.trim(),
        provider: aiProvider,
        hosting_mode: aiHosting,
        guardrails_summary: aiGuardrails.trim(),
      }),
    });
    setAiName("");
    setAiGuardrails("");
    load();
  };

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6 text-slate-100">
      <div>
        <h1 className="text-2xl font-bold text-white">Security Incidents & AI Governance</h1>
        <p className="text-xs text-slate-400 mt-1">
          Log internal or vendor security incidents alongside the AI Model Registry tracking data boundaries and guardrails.
        </p>
      </div>
      {error && <div className="p-3 rounded-lg bg-red-950/60 border border-red-800 text-xs text-red-200">{error}</div>}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Left: Incidents */}
        <div className="space-y-4">
          <form onSubmit={handleCreateIncident} className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3">
            <h2 className="text-sm font-semibold text-red-300">Log Security Incident</h2>
            <input value={incTitle} onChange={(e) => setIncTitle(e.target.value)} placeholder="Incident title..." className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white" required />
            <select value={incSeverity} onChange={(e) => setIncSeverity(e.target.value)} className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white">
              <option value="Critical">Critical</option>
              <option value="High">High</option>
              <option value="Medium">Medium</option>
              <option value="Low">Low</option>
            </select>
            <textarea value={incSummary} onChange={(e) => setIncSummary(e.target.value)} rows={2} placeholder="Containment & response notes..." className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white" />
            <button type="submit" className="w-full py-2 rounded-lg bg-red-700 hover:bg-red-600 text-xs font-semibold text-white cursor-pointer">Log Incident</button>
          </form>

          <div className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-2.5">
            <h2 className="text-sm font-semibold text-white">Incidents ({incidents.length})</h2>
            {incidents.map((inc) => (
              <div key={inc.id} className="p-3 rounded-lg bg-slate-950 border border-slate-800 flex items-center justify-between gap-2">
                <div>
                  <span className="text-xs font-mono text-red-300 mr-2">{inc.incident_code}</span>
                  <span className="text-sm font-semibold text-white">{inc.title}</span>
                  <div className="text-[11px] text-slate-400">{inc.severity} | {inc.containment_summary || "Investigating"}</div>
                </div>
                <select
                  value={inc.status}
                  onChange={async (e) => {
                    await fetch(`${apiBase}/api/gov/incidents/${inc.id}/status`, {
                      method: "PATCH",
                      headers: { "Content-Type": "application/json" },
                      body: JSON.stringify({ status: e.target.value }),
                    });
                    load();
                  }}
                  className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-xs text-amber-300"
                >
                  <option value="Investigating">Investigating</option>
                  <option value="Contained">Contained</option>
                  <option value="Eradicated">Eradicated</option>
                  <option value="Recovered">Recovered</option>
                  <option value="Closed">Closed</option>
                </select>
              </div>
            ))}
          </div>
        </div>

        {/* Right: AI Model Registry */}
        <div className="space-y-4">
          <form onSubmit={handleCreateAi} className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3">
            <h2 className="text-sm font-semibold text-cyan-300">Register AI Model / Agent</h2>
            <input value={aiName} onChange={(e) => setAiName(e.target.value)} placeholder="Model or agent name..." className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white" required />
            <div className="grid grid-cols-2 gap-2">
              <input value={aiProvider} onChange={(e) => setAiProvider(e.target.value)} placeholder="Provider" className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white" />
              <select value={aiHosting} onChange={(e) => setAiHosting(e.target.value)} className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white">
                <option value="Air-Gapped Local">Air-Gapped Local</option>
                <option value="Private VPC">Private VPC</option>
                <option value="External SaaS">External SaaS</option>
              </select>
            </div>
            <textarea value={aiGuardrails} onChange={(e) => setAiGuardrails(e.target.value)} rows={2} placeholder="Data boundaries, deterministic prompts, guardrails..." className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white" />
            <button type="submit" className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white cursor-pointer">Register AI Model</button>
          </form>

          <div className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-2.5">
            <h2 className="text-sm font-semibold text-white">AI Model Registry ({models.length})</h2>
            {models.map((m) => (
              <div key={m.id} className="p-3 rounded-lg bg-slate-950 border border-slate-800 flex items-center justify-between gap-2">
                <div>
                  <span className="text-xs font-mono text-cyan-300 mr-2">{m.ai_code}</span>
                  <span className="text-sm font-semibold text-white">{m.model_name}</span>
                  <div className="text-[11px] text-slate-400">{m.provider} | {m.hosting_mode}</div>
                </div>
                <select
                  value={m.approval_status}
                  onChange={async (e) => {
                    await fetch(`${apiBase}/api/gov/ai-registry/${m.id}/status`, {
                      method: "PATCH",
                      headers: { "Content-Type": "application/json" },
                      body: JSON.stringify({ status: e.target.value }),
                    });
                    load();
                  }}
                  className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-xs text-emerald-300"
                >
                  <option value="In Review">In Review</option>
                  <option value="Approved">Approved</option>
                  <option value="Restricted">Restricted</option>
                  <option value="Rejected">Rejected</option>
                  <option value="Retired">Retired</option>
                </select>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
