import React, { useCallback, useEffect, useState } from "react";

interface OpsWorkspaceProps {
  apiBase?: string;
}

const DEFAULT_API = "http://127.0.0.1:8000";

const OPS_STATUSES = [
  "Submitted",
  "In Review",
  "Pending Info",
  "Approved",
  "Rejected",
  "Implemented",
  "Closed",
];

// ============================================================================
// 1. Internal App & Data Security Reviews (APP)
// ============================================================================

export const AppSecurityWorkspace: React.FC<OpsWorkspaceProps> = ({ apiBase = DEFAULT_API }) => {
  const [reviews, setReviews] = useState<any[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [error, setError] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [reviewType, setReviewType] = useState("Architecture Review");
  const [frameworks, setFrameworks] = useState<string[]>(["SOC 2"]);
  const [dataFlowDoc, setDataFlowDoc] = useState(false);
  const [riskRating, setRiskRating] = useState("Medium");
  const [summary, setSummary] = useState("");

  const load = useCallback(() => {
    const qs = statusFilter ? `?status=${encodeURIComponent(statusFilter)}` : "";
    fetch(`${apiBase}/api/ops/app-reviews${qs}`)
      .then((r) => r.json())
      .then((d) => {
        setReviews(d.reviews || []);
        setError(null);
      })
      .catch((e) => setError(e.message || "Failed to load app reviews"));
  }, [apiBase, statusFilter]);

  useEffect(() => {
    load();
  }, [load]);

  const toggleFramework = (fw: string) =>
    setFrameworks((prev) => (prev.includes(fw) ? prev.filter((x) => x !== fw) : [...prev, fw]));

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    const res = await fetch(`${apiBase}/api/ops/app-reviews`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: title.trim(),
        review_type: reviewType,
        frameworks,
        data_flow_documented: dataFlowDoc,
        risk_rating: riskRating,
        summary: summary.trim(),
      }),
    });
    if (!res.ok) {
      setError(`Create failed (HTTP ${res.status})`);
      return;
    }
    setTitle("");
    setSummary("");
    setDataFlowDoc(false);
    load();
  };

  const handleStatus = async (id: number, status: string) => {
    await fetch(`${apiBase}/api/ops/app-reviews/${id}/status`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    load();
  };

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6 text-slate-100">
      <div>
        <h1 className="text-2xl font-bold text-white">Internal App & Data Security Reviews</h1>
        <p className="text-xs text-slate-400 mt-1">
          Track architecture reviews, API/DB integrations, data-flow documentation, and framework readiness.
        </p>
      </div>
      {error && <div className="p-3 rounded-lg bg-red-950/60 border border-red-800 text-xs text-red-200">{error}</div>}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <form onSubmit={handleCreate} className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3 h-fit">
          <h2 className="text-sm font-semibold text-cyan-300">New App Security Review</h2>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Application or feature name..."
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
            required
          />
          <div className="grid grid-cols-2 gap-2">
            <select
              value={reviewType}
              onChange={(e) => setReviewType(e.target.value)}
              className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
            >
              <option value="Architecture Review">Architecture Review</option>
              <option value="API Integration">API Integration</option>
              <option value="Database Change">Database Change</option>
              <option value="Threat Model">Threat Model</option>
            </select>
            <select
              value={riskRating}
              onChange={(e) => setRiskRating(e.target.value)}
              className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
            >
              <option value="Critical">Critical Risk</option>
              <option value="High">High Risk</option>
              <option value="Medium">Medium Risk</option>
              <option value="Low">Low Risk</option>
            </select>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {["SOC 2", "NIST 800-53", "ISO 27001", "PCI-DSS", "CMMC"].map((fw) => (
              <button
                type="button"
                key={fw}
                onClick={() => toggleFramework(fw)}
                className={`px-2 py-0.5 rounded text-[11px] border cursor-pointer ${
                  frameworks.includes(fw)
                    ? "bg-cyan-950 border-cyan-500 text-cyan-200"
                    : "bg-slate-950 border-slate-700 text-slate-400"
                }`}
              >
                {fw}
              </button>
            ))}
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input type="checkbox" checked={dataFlowDoc} onChange={(e) => setDataFlowDoc(e.target.checked)} />
            Data-Flow Diagram Documented
          </label>
          <textarea
            value={summary}
            onChange={(e) => setSummary(e.target.value)}
            rows={3}
            placeholder="Scope, auth boundaries, or findings..."
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
          />
          <button type="submit" className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white cursor-pointer">
            Create App Review
          </button>
        </form>

        <div className="lg:col-span-2 rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">Reviews ({reviews.length})</h2>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="px-2.5 py-1 rounded bg-slate-950 border border-slate-700 text-xs text-white"
            >
              <option value="">All Statuses</option>
              {OPS_STATUSES.map((st) => (
                <option key={st} value={st}>{st}</option>
              ))}
            </select>
          </div>
          {reviews.length === 0 ? (
            <div className="text-xs text-slate-500 py-10 text-center border border-dashed border-slate-800 rounded-lg">
              No app security reviews yet.
            </div>
          ) : (
            <div className="space-y-2.5">
              {reviews.map((r) => (
                <div key={r.id} className="p-4 rounded-lg bg-slate-950 border border-slate-800 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono px-2 py-0.5 rounded bg-cyan-950 text-cyan-300 border border-cyan-800">
                        {r.review_code}
                      </span>
                      <span className="text-sm font-semibold text-white">{r.title}</span>
                      <span className="text-[11px] px-2 py-0.5 rounded bg-slate-800 text-amber-300">{r.risk_rating}</span>
                    </div>
                    <select
                      value={r.status}
                      onChange={(e) => handleStatus(r.id, e.target.value)}
                      className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-xs text-emerald-300"
                    >
                      {OPS_STATUSES.map((st) => (
                        <option key={st} value={st}>{st}</option>
                      ))}
                    </select>
                  </div>
                  <div className="text-xs text-slate-400">
                    {r.review_type} | Data-Flow: {r.data_flow_documented ? "Documented" : "Missing"} | Frameworks: {(r.frameworks || []).join(", ") || "None"}
                  </div>
                  {r.summary && <p className="text-xs text-slate-300">{r.summary}</p>}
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
// 2. Privacy & Data Protection (PRIV)
// ============================================================================

export const PrivacyWorkspace: React.FC<OpsWorkspaceProps> = ({ apiBase = DEFAULT_API }) => {
  const [items, setItems] = useState<any[]>([]);
  const [title, setTitle] = useState("");
  const [assessmentType, setAssessmentType] = useState("DPIA");
  const [regulations, setRegulations] = useState<string[]>(["GDPR"]);
  const [dataSubjects, setDataSubjects] = useState("");
  const [legalBasis, setLegalBasis] = useState("Legitimate Interest");
  const [crossBorder, setCrossBorder] = useState(false);
  const [riskLevel, setRiskLevel] = useState("Medium");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    fetch(`${apiBase}/api/ops/privacy`)
      .then((r) => r.json())
      .then((d) => {
        setItems(d.assessments || []);
        setError(null);
      })
      .catch((e) => setError(e.message || "Failed to load privacy assessments"));
  }, [apiBase]);

  useEffect(() => {
    load();
  }, [load]);

  const toggleReg = (reg: string) =>
    setRegulations((prev) => (prev.includes(reg) ? prev.filter((x) => x !== reg) : [...prev, reg]));

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    const res = await fetch(`${apiBase}/api/ops/privacy`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: title.trim(),
        assessment_type: assessmentType,
        regulations,
        data_subjects: dataSubjects.trim(),
        legal_basis: legalBasis,
        cross_border_transfer: crossBorder,
        risk_level: riskLevel,
      }),
    });
    if (!res.ok) {
      setError(`Create failed (HTTP ${res.status})`);
      return;
    }
    setTitle("");
    setDataSubjects("");
    setCrossBorder(false);
    load();
  };

  const handleStatus = async (id: number, status: string) => {
    await fetch(`${apiBase}/api/ops/privacy/${id}/status`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    load();
  };

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6 text-slate-100">
      <div>
        <h1 className="text-2xl font-bold text-white">Privacy & Data Protection</h1>
        <p className="text-xs text-slate-400 mt-1">
          Manage GDPR/CCPA/CPRA reviews, DPIAs, Records of Processing Activities (RoPA), and cross-border transfer approvals.
        </p>
      </div>
      {error && <div className="p-3 rounded-lg bg-red-950/60 border border-red-800 text-xs text-red-200">{error}</div>}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <form onSubmit={handleCreate} className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3 h-fit">
          <h2 className="text-sm font-semibold text-cyan-300">New Privacy Assessment</h2>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Processing activity or DPIA title..."
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
            required
          />
          <div className="grid grid-cols-2 gap-2">
            <select value={assessmentType} onChange={(e) => setAssessmentType(e.target.value)} className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white">
              <option value="DPIA">DPIA</option>
              <option value="RoPA">RoPA</option>
              <option value="Transfer Review">Transfer Review</option>
            </select>
            <select value={riskLevel} onChange={(e) => setRiskLevel(e.target.value)} className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white">
              <option value="Critical">Critical</option>
              <option value="High">High</option>
              <option value="Medium">Medium</option>
              <option value="Low">Low</option>
            </select>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {["GDPR", "CCPA/CPRA", "HIPAA", "GLBA"].map((reg) => (
              <button
                type="button"
                key={reg}
                onClick={() => toggleReg(reg)}
                className={`px-2 py-0.5 rounded text-[11px] border cursor-pointer ${
                  regulations.includes(reg)
                    ? "bg-cyan-950 border-cyan-500 text-cyan-200"
                    : "bg-slate-950 border-slate-700 text-slate-400"
                }`}
              >
                {reg}
              </button>
            ))}
          </div>
          <input
            value={dataSubjects}
            onChange={(e) => setDataSubjects(e.target.value)}
            placeholder="Data subjects (e.g., EU Customers, Employees)"
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
          />
          <input
            value={legalBasis}
            onChange={(e) => setLegalBasis(e.target.value)}
            placeholder="Legal basis (e.g., Consent, Contract)"
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
          />
          <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input type="checkbox" checked={crossBorder} onChange={(e) => setCrossBorder(e.target.checked)} />
            Involves Cross-Border Data Transfer
          </label>
          <button type="submit" className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white cursor-pointer">
            Log Privacy Assessment
          </button>
        </form>

        <div className="lg:col-span-2 rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3">
          <h2 className="text-sm font-semibold text-white">Assessments ({items.length})</h2>
          {items.length === 0 ? (
            <div className="text-xs text-slate-500 py-10 text-center border border-dashed border-slate-800 rounded-lg">
              No privacy assessments logged yet.
            </div>
          ) : (
            <div className="space-y-2.5">
              {items.map((p) => (
                <div key={p.id} className="p-4 rounded-lg bg-slate-950 border border-slate-800 space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono px-2 py-0.5 rounded bg-cyan-950 text-cyan-300 border border-cyan-800">{p.privacy_code}</span>
                      <span className="text-sm font-semibold text-white">{p.title}</span>
                      <span className="text-[11px] px-2 py-0.5 rounded bg-slate-800 text-amber-300">{p.assessment_type}</span>
                    </div>
                    <select
                      value={p.status}
                      onChange={(e) => handleStatus(p.id, e.target.value)}
                      className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-xs text-emerald-300"
                    >
                      {OPS_STATUSES.map((st) => (
                        <option key={st} value={st}>{st}</option>
                      ))}
                    </select>
                  </div>
                  <div className="text-xs text-slate-400">
                    Regulations: {(p.regulations || []).join(", ") || "None"} | Legal Basis: {p.legal_basis || "TBD"} | Cross-Border: {p.cross_border_transfer ? "Yes" : "No"}
                  </div>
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
// 3. Change Management (CHG)
// ============================================================================

export const ChangeMgmtWorkspace: React.FC<OpsWorkspaceProps> = ({ apiBase = DEFAULT_API }) => {
  const [changes, setChanges] = useState<any[]>([]);
  const [title, setTitle] = useState("");
  const [changeType, setChangeType] = useState("Normal");
  const [blastRadius, setBlastRadius] = useState("Low");
  const [windowText, setWindowText] = useState("");
  const [rollback, setRollback] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    fetch(`${apiBase}/api/ops/changes`)
      .then((r) => r.json())
      .then((d) => {
        setChanges(d.changes || []);
        setError(null);
      })
      .catch((e) => setError(e.message || "Failed to load change requests"));
  }, [apiBase]);

  useEffect(() => {
    load();
  }, [load]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    const res = await fetch(`${apiBase}/api/ops/changes`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: title.trim(),
        change_type: changeType,
        blast_radius: blastRadius,
        maintenance_window: windowText.trim(),
        rollback_plan: rollback.trim(),
      }),
    });
    if (!res.ok) {
      setError(`Create failed (HTTP ${res.status})`);
      return;
    }
    setTitle("");
    setWindowText("");
    setRollback("");
    load();
  };

  const handlePatch = async (id: number, patch: { status?: string; cab_approval?: string }) => {
    await fetch(`${apiBase}/api/ops/changes/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    });
    load();
  };

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6 text-slate-100">
      <div>
        <h1 className="text-2xl font-bold text-white">Change Management</h1>
        <p className="text-xs text-slate-400 mt-1">
          Track Standard, Normal, and Emergency changes with maintenance windows, blast radius, rollback plans, and CAB approvals.
        </p>
      </div>
      {error && <div className="p-3 rounded-lg bg-red-950/60 border border-red-800 text-xs text-red-200">{error}</div>}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <form onSubmit={handleCreate} className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3 h-fit">
          <h2 className="text-sm font-semibold text-cyan-300">Submit Change Request</h2>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Change title..."
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
            required
          />
          <div className="grid grid-cols-2 gap-2">
            <select value={changeType} onChange={(e) => setChangeType(e.target.value)} className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white">
              <option value="Standard">Standard</option>
              <option value="Normal">Normal</option>
              <option value="Emergency">Emergency</option>
            </select>
            <select value={blastRadius} onChange={(e) => setBlastRadius(e.target.value)} className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white">
              <option value="Low">Low Blast Radius</option>
              <option value="Medium">Medium Blast Radius</option>
              <option value="High">High Blast Radius</option>
            </select>
          </div>
          <input
            value={windowText}
            onChange={(e) => setWindowText(e.target.value)}
            placeholder="Maintenance window (e.g., Sun 02:00-04:00 PST)"
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
          />
          <textarea
            value={rollback}
            onChange={(e) => setRollback(e.target.value)}
            rows={3}
            placeholder="Rollback plan..."
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
            required
          />
          <button type="submit" className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white cursor-pointer">
            Create Change Request
          </button>
        </form>

        <div className="lg:col-span-2 rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3">
          <h2 className="text-sm font-semibold text-white">Change Queue ({changes.length})</h2>
          {changes.length === 0 ? (
            <div className="text-xs text-slate-500 py-10 text-center border border-dashed border-slate-800 rounded-lg">
              No change requests submitted yet.
            </div>
          ) : (
            <div className="space-y-2.5">
              {changes.map((c) => (
                <div key={c.id} className="p-4 rounded-lg bg-slate-950 border border-slate-800 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono px-2 py-0.5 rounded bg-cyan-950 text-cyan-300 border border-cyan-800">{c.change_code}</span>
                      <span className="text-sm font-semibold text-white">{c.title}</span>
                      <span className="text-[11px] px-2 py-0.5 rounded bg-slate-800 text-amber-300">{c.change_type}</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <select
                        value={c.cab_approval}
                        onChange={(e) => handlePatch(c.id, { cab_approval: e.target.value })}
                        className="px-2 py-1 rounded bg-slate-900 border border-amber-700 text-xs text-amber-300"
                      >
                        <option value="Pending">CAB: Pending</option>
                        <option value="Approved">CAB: Approved</option>
                        <option value="Rejected">CAB: Rejected</option>
                        <option value="Emergency Waived">CAB: Waived</option>
                      </select>
                      <select
                        value={c.status}
                        onChange={(e) => handlePatch(c.id, { status: e.target.value })}
                        className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-xs text-emerald-300"
                      >
                        {OPS_STATUSES.map((st) => (
                          <option key={st} value={st}>{st}</option>
                        ))}
                      </select>
                    </div>
                  </div>
                  <div className="text-xs text-slate-400">
                    Blast Radius: {c.blast_radius} | Window: {c.maintenance_window || "TBD"}
                  </div>
                  <div className="text-xs text-slate-300">Rollback: {c.rollback_plan}</div>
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
// 4. Network & Firewall Requests (FW)
// ============================================================================

export const FirewallWorkspace: React.FC<OpsWorkspaceProps> = ({ apiBase = DEFAULT_API }) => {
  const [rules, setRules] = useState<any[]>([]);
  const [title, setTitle] = useState("");
  const [sourceCidr, setSourceCidr] = useState("");
  const [destCidr, setDestCidr] = useState("");
  const [port, setPort] = useState("443");
  const [protocol, setProtocol] = useState("TCP");
  const [direction, setDirection] = useState("Outbound");
  const [expiresOn, setExpiresOn] = useState("");
  const [justification, setJustification] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    fetch(`${apiBase}/api/ops/firewall`)
      .then((r) => r.json())
      .then((d) => {
        setRules(d.firewall_requests || []);
        setError(null);
      })
      .catch((e) => setError(e.message || "Failed to load firewall requests"));
  }, [apiBase]);

  useEffect(() => {
    load();
  }, [load]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || !sourceCidr.trim() || !destCidr.trim()) return;
    const res = await fetch(`${apiBase}/api/ops/firewall`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: title.trim(),
        source_cidr: sourceCidr.trim(),
        dest_cidr: destCidr.trim(),
        port: port.trim(),
        protocol,
        direction,
        expires_on: expiresOn || null,
        justification: justification.trim(),
      }),
    });
    if (!res.ok) {
      setError(`Create failed (HTTP ${res.status})`);
      return;
    }
    setTitle("");
    setSourceCidr("");
    setDestCidr("");
    setExpiresOn("");
    setJustification("");
    load();
  };

  const handleStatus = async (id: number, status: string) => {
    await fetch(`${apiBase}/api/ops/firewall/${id}/status`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    load();
  };

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6 text-slate-100">
      <div>
        <h1 className="text-2xl font-bold text-white">Network & Firewall Requests</h1>
        <p className="text-xs text-slate-400 mt-1">
          Submit source/destination CIDRs, ports, and temporary rule expirations with automatic deterministic NIST SC-7 baseline checks.
        </p>
      </div>
      {error && <div className="p-3 rounded-lg bg-red-950/60 border border-red-800 text-xs text-red-200">{error}</div>}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <form onSubmit={handleCreate} className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3 h-fit">
          <h2 className="text-sm font-semibold text-cyan-300">New Firewall Rule Request</h2>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Rule title..."
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
            required
          />
          <div className="grid grid-cols-2 gap-2">
            <input
              value={sourceCidr}
              onChange={(e) => setSourceCidr(e.target.value)}
              placeholder="Source CIDR (10.0.1.0/24)"
              className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white font-mono"
              required
            />
            <input
              value={destCidr}
              onChange={(e) => setDestCidr(e.target.value)}
              placeholder="Dest CIDR (198.51.100.1/32)"
              className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white font-mono"
              required
            />
          </div>
          <div className="grid grid-cols-3 gap-2">
            <input
              value={port}
              onChange={(e) => setPort(e.target.value)}
              placeholder="Port"
              className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white font-mono"
              required
            />
            <select value={protocol} onChange={(e) => setProtocol(e.target.value)} className="px-2 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white">
              <option value="TCP">TCP</option>
              <option value="UDP">UDP</option>
              <option value="ICMP">ICMP</option>
            </select>
            <select value={direction} onChange={(e) => setDirection(e.target.value)} className="px-2 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white">
              <option value="Outbound">Outbound</option>
              <option value="Inbound">Inbound</option>
            </select>
          </div>
          <div className="space-y-1">
            <label className="text-[11px] text-slate-400">Temporary Rule Expiration (Optional)</label>
            <input
              type="date"
              value={expiresOn}
              onChange={(e) => setExpiresOn(e.target.value)}
              className="w-full px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
            />
          </div>
          <textarea
            value={justification}
            onChange={(e) => setJustification(e.target.value)}
            rows={2}
            placeholder="Business justification..."
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
          />
          <button type="submit" className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white cursor-pointer">
            Submit & Evaluate Rule
          </button>
        </form>

        <div className="lg:col-span-2 rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3">
          <h2 className="text-sm font-semibold text-white">Firewall Queue ({rules.length})</h2>
          {rules.length === 0 ? (
            <div className="text-xs text-slate-500 py-10 text-center border border-dashed border-slate-800 rounded-lg">
              No firewall requests yet.
            </div>
          ) : (
            <div className="space-y-2.5">
              {rules.map((r) => {
                const flagged = (r.rule_check_status || "").startsWith("Flagged");
                return (
                  <div key={r.id} className="p-4 rounded-lg bg-slate-950 border border-slate-800 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-mono px-2 py-0.5 rounded bg-cyan-950 text-cyan-300 border border-cyan-800">{r.fw_code}</span>
                        <span className="text-sm font-semibold text-white">{r.title}</span>
                        <span
                          className={`text-[10px] px-2 py-0.5 rounded border ${
                            flagged
                              ? "bg-red-950 text-red-300 border-red-800"
                              : "bg-emerald-950 text-emerald-300 border-emerald-800"
                          }`}
                        >
                          {r.rule_check_status}
                        </span>
                      </div>
                      <select
                        value={r.status}
                        onChange={(e) => handleStatus(r.id, e.target.value)}
                        className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-xs text-emerald-300"
                      >
                        {OPS_STATUSES.map((st) => (
                          <option key={st} value={st}>{st}</option>
                        ))}
                      </select>
                    </div>
                    <div className="text-xs font-mono text-slate-300">
                      {r.direction} | {r.source_cidr} -&gt; {r.dest_cidr} ({r.protocol}/{r.port}) | Expires: {r.expires_on || "Permanent"}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

// ============================================================================
// 5. User Access & Identity (IAM)
// ============================================================================

export const IamWorkspace: React.FC<OpsWorkspaceProps> = ({ apiBase = DEFAULT_API }) => {
  const [requests, setRequests] = useState<any[]>([]);
  const [targetUser, setTargetUser] = useState("");
  const [targetSystem, setTargetSystem] = useState("");
  const [accessLevel, setAccessLevel] = useState("Standard");
  const [justification, setJustification] = useState("");
  const [recertDue, setRecertDue] = useState("");
  const [approver, setApprover] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    fetch(`${apiBase}/api/ops/iam`)
      .then((r) => r.json())
      .then((d) => {
        setRequests(d.iam_requests || []);
        setError(null);
      })
      .catch((e) => setError(e.message || "Failed to load IAM requests"));
  }, [apiBase]);

  useEffect(() => {
    load();
  }, [load]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!targetUser.trim() || !targetSystem.trim()) return;
    const res = await fetch(`${apiBase}/api/ops/iam`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        target_user: targetUser.trim(),
        target_system: targetSystem.trim(),
        access_level: accessLevel,
        justification: justification.trim(),
        recert_due_date: recertDue || null,
        approver: approver.trim(),
      }),
    });
    if (!res.ok) {
      setError(`Create failed (HTTP ${res.status})`);
      return;
    }
    setTargetUser("");
    setTargetSystem("");
    setJustification("");
    setRecertDue("");
    setApprover("");
    load();
  };

  const handleStatus = async (id: number, status: string) => {
    await fetch(`${apiBase}/api/ops/iam/${id}/status`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    load();
  };

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6 text-slate-100">
      <div>
        <h1 className="text-2xl font-bold text-white">User Access & Identity (IAM)</h1>
        <p className="text-xs text-slate-400 mt-1">
          Manage standard, privileged, and break-glass access requests with least-privilege justification and recertification tracking.
        </p>
      </div>
      {error && <div className="p-3 rounded-lg bg-red-950/60 border border-red-800 text-xs text-red-200">{error}</div>}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <form onSubmit={handleCreate} className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3 h-fit">
          <h2 className="text-sm font-semibold text-cyan-300">New Access Request</h2>
          <input
            value={targetUser}
            onChange={(e) => setTargetUser(e.target.value)}
            placeholder="Target user (e.g., j.analyst)"
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
            required
          />
          <input
            value={targetSystem}
            onChange={(e) => setTargetSystem(e.target.value)}
            placeholder="Target system / role"
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
            required
          />
          <div className="grid grid-cols-2 gap-2">
            <select value={accessLevel} onChange={(e) => setAccessLevel(e.target.value)} className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white">
              <option value="Standard">Standard</option>
              <option value="Privileged">Privileged</option>
              <option value="Break-Glass">Break-Glass</option>
            </select>
            <input
              value={approver}
              onChange={(e) => setApprover(e.target.value)}
              placeholder="Approver"
              className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
            />
          </div>
          <div className="space-y-1">
            <label className="text-[11px] text-slate-400">Recertification Due Date</label>
            <input
              type="date"
              value={recertDue}
              onChange={(e) => setRecertDue(e.target.value)}
              className="w-full px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
            />
          </div>
          <textarea
            value={justification}
            onChange={(e) => setJustification(e.target.value)}
            rows={2}
            placeholder="Least-privilege justification..."
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
            required
          />
          <button type="submit" className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white cursor-pointer">
            Submit IAM Request
          </button>
        </form>

        <div className="lg:col-span-2 rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3">
          <h2 className="text-sm font-semibold text-white">IAM Queue ({requests.length})</h2>
          {requests.length === 0 ? (
            <div className="text-xs text-slate-500 py-10 text-center border border-dashed border-slate-800 rounded-lg">
              No IAM access requests yet.
            </div>
          ) : (
            <div className="space-y-2.5">
              {requests.map((r) => (
                <div key={r.id} className="p-4 rounded-lg bg-slate-950 border border-slate-800 space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono px-2 py-0.5 rounded bg-cyan-950 text-cyan-300 border border-cyan-800">{r.iam_code}</span>
                      <span className="text-sm font-semibold text-white">{r.target_user} -&gt; {r.target_system}</span>
                      <span className="text-[11px] px-2 py-0.5 rounded bg-slate-800 text-amber-300">{r.access_level}</span>
                    </div>
                    <select
                      value={r.status}
                      onChange={(e) => handleStatus(r.id, e.target.value)}
                      className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-xs text-emerald-300"
                    >
                      {OPS_STATUSES.map((st) => (
                        <option key={st} value={st}>{st}</option>
                      ))}
                    </select>
                  </div>
                  <div className="text-xs text-slate-400">
                    Approver: {r.approver || "Pending"} | Recert Due: {r.recert_due_date || "None"}
                  </div>
                  <div className="text-xs text-slate-300">{r.justification}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
