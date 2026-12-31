import React, { useCallback, useEffect, useState } from "react";

interface WorkspaceProps {
  apiBase?: string;
}

const DEFAULT_API = "http://127.0.0.1:8000";

const REQUEST_STATES = [
  "Submitted",
  "In Review",
  "Pending Info",
  "Approved",
  "Rejected",
  "Implemented",
  "Closed",
];

const DATA_CLASSES = ["PII", "PHI", "PCI", "CUI", "Confidential", "Internal"];

// ============================================================================
// 1. Security Intake & Triage Gate (INTK)
// ============================================================================

export const IntakeWorkspace: React.FC<WorkspaceProps> = ({ apiBase = DEFAULT_API }) => {
  const [intakes, setIntakes] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [requester, setRequester] = useState("Analyst");
  const [scopeType, setScopeType] = useState("Internal");
  const [touchesData, setTouchesData] = useState(true);
  const [usesAi, setUsesAi] = useState(false);
  const [selectedClasses, setSelectedClasses] = useState<string[]>([]);
  const [summary, setSummary] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadIntakes = useCallback(() => {
    setLoading(true);
    fetch(`${apiBase}/api/core/intake`)
      .then((r) => r.json())
      .then((d) => {
        setIntakes(d.intakes || []);
        setError(null);
      })
      .catch((e) => setError(e.message || "Failed to load intakes"))
      .finally(() => setLoading(false));
  }, [apiBase]);

  useEffect(() => {
    loadIntakes();
  }, [loadIntakes]);

  const toggleClass = (cls: string) => {
    setSelectedClasses((prev) =>
      prev.includes(cls) ? prev.filter((c) => c !== cls) : [...prev, cls]
    );
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      const res = await fetch(`${apiBase}/api/core/intake`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: title.trim(),
          requester: requester.trim() || "Analyst",
          scope_type: scopeType,
          touches_company_data: touchesData,
          data_classifications: selectedClasses,
          uses_ai: usesAi,
          summary: summary.trim(),
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setTitle("");
      setSummary("");
      setSelectedClasses([]);
      setUsesAi(false);
      loadIntakes();
    } catch (err: any) {
      setError(err.message || "Failed to submit intake");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6 text-slate-100">
      <div>
        <h1 className="text-2xl font-bold text-white">Security Intake & Triage Gate</h1>
        <p className="text-xs text-slate-400 mt-1">
          Submit new initiatives, tools, or vendor requests. The triage engine automatically routes and spawns linked tickets in the Universal Request Engine.
        </p>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-red-950/60 border border-red-800 text-xs text-red-200">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <form
          onSubmit={handleSubmit}
          className="lg:col-span-1 rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-4 h-fit"
        >
          <h2 className="text-sm font-semibold text-cyan-300">New Intake Submission</h2>

          <div className="space-y-1">
            <label className="text-xs text-slate-400">Title *</label>
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., Onboard External AI Analytics SaaS"
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
              required
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-xs text-slate-400">Requester</label>
              <input
                value={requester}
                onChange={(e) => setRequester(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs text-slate-400">Scope</label>
              <select
                value={scopeType}
                onChange={(e) => setScopeType(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
              >
                <option value="Internal">Internal</option>
                <option value="External">External</option>
                <option value="Hybrid">Hybrid</option>
              </select>
            </div>
          </div>

          <div className="flex items-center gap-5 pt-1">
            <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={touchesData}
                onChange={(e) => setTouchesData(e.target.checked)}
              />
              Touches Company Data
            </label>
            <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={usesAi}
                onChange={(e) => setUsesAi(e.target.checked)}
              />
              Uses AI / LLM
            </label>
          </div>

          <div className="space-y-1.5">
            <label className="text-xs text-slate-400">Data Classifications</label>
            <div className="flex flex-wrap gap-1.5">
              {DATA_CLASSES.map((cls) => {
                const active = selectedClasses.includes(cls);
                return (
                  <button
                    type="button"
                    key={cls}
                    onClick={() => toggleClass(cls)}
                    className={`px-2.5 py-1 rounded text-xs border transition cursor-pointer ${
                      active
                        ? "bg-cyan-950 border-cyan-500 text-cyan-200"
                        : "bg-slate-950 border-slate-700 text-slate-400 hover:border-slate-500"
                    }`}
                  >
                    {cls}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="space-y-1">
            <label className="text-xs text-slate-400">Summary</label>
            <textarea
              value={summary}
              onChange={(e) => setSummary(e.target.value)}
              rows={3}
              placeholder="Business justification, data flows, or vendor context..."
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 text-xs font-semibold text-white transition cursor-pointer"
          >
            {submitting ? "Triaging..." : "Submit & Auto-Route Intake"}
          </button>
        </form>

        <div className="lg:col-span-2 rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">
              Triage History ({intakes.length})
            </h2>
            <button
              onClick={loadIntakes}
              className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-300 cursor-pointer"
            >
              Refresh
            </button>
          </div>

          {loading ? (
            <div className="text-xs text-slate-400 py-8 text-center">Loading intakes...</div>
          ) : intakes.length === 0 ? (
            <div className="text-xs text-slate-500 py-10 text-center border border-dashed border-slate-800 rounded-lg">
              No intake records yet. Submit one on the left to test auto-routing.
            </div>
          ) : (
            <div className="space-y-3">
              {intakes.map((item) => (
                <div
                  key={item.id}
                  className="p-4 rounded-lg bg-slate-950 border border-slate-800 space-y-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono px-2 py-0.5 rounded bg-cyan-950 text-cyan-300 border border-cyan-800">
                        {item.intake_code}
                      </span>
                      <span className="text-sm font-semibold text-white">{item.title}</span>
                    </div>
                    <span className="text-xs text-slate-400">
                      {item.scope_type} | {item.requester || "Analyst"}
                    </span>
                  </div>
                  {item.summary && <p className="text-xs text-slate-400">{item.summary}</p>}
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <span className="text-[11px] text-slate-500">Routed:</span>
                    {(item.routed_modules || []).map((m: string) => (
                      <span
                        key={m}
                        className="text-[11px] font-mono px-2 py-0.5 rounded bg-slate-800 text-amber-300"
                      >
                        {m.toUpperCase()}
                      </span>
                    ))}
                    <span className="text-[11px] text-slate-500 ml-2">Spawned Tickets:</span>
                    {(item.spawned_tickets || []).map((t: string) => (
                      <span
                        key={t}
                        className="text-[11px] font-mono px-2 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-800/60"
                      >
                        {t}
                      </span>
                    ))}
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
// 2. Local CMDB & Data Asset Inventory (CMDB)
// ============================================================================

export const CmdbWorkspace: React.FC<WorkspaceProps> = ({ apiBase = DEFAULT_API }) => {
  const [assets, setAssets] = useState<any[]>([]);
  const [relationships, setRelationships] = useState<any[]>([]);
  const [search, setSearch] = useState("");
  const [tierFilter, setTierFilter] = useState("");
  const [error, setError] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [assetType, setAssetType] = useState("Application");
  const [tier, setTier] = useState("Tier 2");
  const [owner, setOwner] = useState("");
  const [environment, setEnvironment] = useState("Production");
  const [selectedClasses, setSelectedClasses] = useState<string[]>([]);

  const [parentId, setParentId] = useState("");
  const [childId, setChildId] = useState("");
  const [relType, setRelType] = useState("depends_on");

  const loadCmdb = useCallback(() => {
    const params = new URLSearchParams();
    if (search.trim()) params.set("q", search.trim());
    if (tierFilter) params.set("tier", tierFilter);
    fetch(`${apiBase}/api/core/cmdb/assets?${params.toString()}`)
      .then((r) => r.json())
      .then((d) => {
        setAssets(d.assets || []);
        setRelationships(d.relationships || []);
        setError(null);
      })
      .catch((e) => setError(e.message || "Failed to load CMDB"));
  }, [apiBase, search, tierFilter]);

  useEffect(() => {
    loadCmdb();
  }, [loadCmdb]);

  const handleCreateAsset = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setError(null);
    const res = await fetch(`${apiBase}/api/core/cmdb/assets`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: name.trim(),
        asset_type: assetType,
        criticality_tier: tier,
        owner: owner.trim(),
        environment,
        data_classification: selectedClasses,
      }),
    });
    if (!res.ok) {
      setError(`Failed to create asset (HTTP ${res.status})`);
      return;
    }
    setName("");
    setOwner("");
    setSelectedClasses([]);
    loadCmdb();
  };

  const handleCreateRelationship = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!parentId || !childId) return;
    setError(null);
    const res = await fetch(`${apiBase}/api/core/cmdb/relationships`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        parent_asset_id: Number(parentId),
        child_asset_id: Number(childId),
        relationship_type: relType,
      }),
    });
    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      setError(errData.detail || `Failed to link assets (HTTP ${res.status})`);
      return;
    }
    setParentId("");
    setChildId("");
    loadCmdb();
  };

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6 text-slate-100">
      <div>
        <h1 className="text-2xl font-bold text-white">Local CMDB & Data Asset Inventory</h1>
        <p className="text-xs text-slate-400 mt-1">
          Register internal applications, databases, servers, and firewalls with criticality tiers and dependency mappings.
        </p>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-red-950/60 border border-red-800 text-xs text-red-200">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="space-y-6">
          <form
            onSubmit={handleCreateAsset}
            className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3"
          >
            <h2 className="text-sm font-semibold text-cyan-300">Register Asset</h2>
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Asset name (e.g., Core Billing API)"
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
              required
            />
            <div className="grid grid-cols-2 gap-2">
              <select
                value={assetType}
                onChange={(e) => setAssetType(e.target.value)}
                className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
              >
                <option value="Application">Application</option>
                <option value="Database">Database</option>
                <option value="Server">Server</option>
                <option value="Firewall">Firewall</option>
                <option value="SaaS">SaaS</option>
              </select>
              <select
                value={tier}
                onChange={(e) => setTier(e.target.value)}
                className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
              >
                <option value="Tier 0">Tier 0 (Crown Jewel)</option>
                <option value="Tier 1">Tier 1 (Critical)</option>
                <option value="Tier 2">Tier 2 (Standard)</option>
                <option value="Tier 3">Tier 3 (Low)</option>
              </select>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <input
                value={owner}
                onChange={(e) => setOwner(e.target.value)}
                placeholder="Owner / Team"
                className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
              />
              <select
                value={environment}
                onChange={(e) => setEnvironment(e.target.value)}
                className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
              >
                <option value="Production">Production</option>
                <option value="Staging">Staging</option>
                <option value="Development">Development</option>
              </select>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {DATA_CLASSES.map((cls) => {
                const active = selectedClasses.includes(cls);
                return (
                  <button
                    type="button"
                    key={cls}
                    onClick={() =>
                      setSelectedClasses((prev) =>
                        prev.includes(cls) ? prev.filter((c) => c !== cls) : [...prev, cls]
                      )
                    }
                    className={`px-2 py-0.5 rounded text-[11px] border cursor-pointer ${
                      active
                        ? "bg-cyan-950 border-cyan-500 text-cyan-200"
                        : "bg-slate-950 border-slate-700 text-slate-400"
                    }`}
                  >
                    {cls}
                  </button>
                );
              })}
            </div>
            <button
              type="submit"
              className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white cursor-pointer"
            >
              Add to CMDB
            </button>
          </form>

          <form
            onSubmit={handleCreateRelationship}
            className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3"
          >
            <h2 className="text-sm font-semibold text-amber-300">Link Dependency</h2>
            <select
              value={parentId}
              onChange={(e) => setParentId(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
              required
            >
              <option value="">Select Parent Asset...</option>
              {assets.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.asset_code} - {a.name}
                </option>
              ))}
            </select>
            <select
              value={relType}
              onChange={(e) => setRelType(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
            >
              <option value="depends_on">depends_on</option>
              <option value="hosted_on">hosted_on</option>
              <option value="sends_data_to">sends_data_to</option>
            </select>
            <select
              value={childId}
              onChange={(e) => setChildId(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
              required
            >
              <option value="">Select Target Asset...</option>
              {assets.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.asset_code} - {a.name}
                </option>
              ))}
            </select>
            <button
              type="submit"
              className="w-full py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-amber-300 cursor-pointer"
            >
              Save Dependency
            </button>
          </form>
        </div>

        <div className="lg:col-span-2 space-y-6">
          <div className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-white">Assets ({assets.length})</h2>
              <div className="flex items-center gap-2">
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search assets..."
                  className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
                />
                <select
                  value={tierFilter}
                  onChange={(e) => setTierFilter(e.target.value)}
                  className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
                >
                  <option value="">All Tiers</option>
                  <option value="Tier 0">Tier 0</option>
                  <option value="Tier 1">Tier 1</option>
                  <option value="Tier 2">Tier 2</option>
                  <option value="Tier 3">Tier 3</option>
                </select>
              </div>
            </div>

            {assets.length === 0 ? (
              <div className="text-xs text-slate-500 py-8 text-center border border-dashed border-slate-800 rounded-lg">
                No assets registered yet.
              </div>
            ) : (
              <div className="space-y-2.5">
                {assets.map((a) => (
                  <div
                    key={a.id}
                    className="p-3.5 rounded-lg bg-slate-950 border border-slate-800 flex flex-wrap items-center justify-between gap-2"
                  >
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-mono px-2 py-0.5 rounded bg-cyan-950 text-cyan-300 border border-cyan-800">
                          {a.asset_code}
                        </span>
                        <span className="text-sm font-semibold text-white">{a.name}</span>
                        <span className="text-[11px] px-2 py-0.5 rounded bg-slate-800 text-slate-300">
                          {a.asset_type}
                        </span>
                      </div>
                      <div className="text-xs text-slate-400 mt-1">
                        {a.criticality_tier} | {a.environment} | Owner: {a.owner || "Unassigned"}
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {(a.data_classification || []).map((c: string) => (
                        <span
                          key={c}
                          className="text-[10px] px-2 py-0.5 rounded bg-amber-950 text-amber-300 border border-amber-800/60"
                        >
                          {c}
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3">
            <h2 className="text-sm font-semibold text-white">
              Dependency Map ({relationships.length})
            </h2>
            {relationships.length === 0 ? (
              <p className="text-xs text-slate-500">No asset dependencies mapped yet.</p>
            ) : (
              <div className="space-y-2">
                {relationships.map((r) => (
                  <div
                    key={r.id}
                    className="text-xs p-2.5 rounded-lg bg-slate-950 border border-slate-800 flex items-center gap-2"
                  >
                    <span className="font-mono text-cyan-300">{r.parent_code}</span>
                    <span className="text-slate-300">{r.parent_name}</span>
                    <span className="px-2 py-0.5 rounded bg-slate-800 text-amber-300 font-mono text-[10px]">
                      {r.relationship_type}
                    </span>
                    <span className="font-mono text-cyan-300">{r.child_code}</span>
                    <span className="text-slate-300">{r.child_name}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};

// ============================================================================
// 3. Universal Request & Task Engine (REQ)
// ============================================================================

export const RequestsWorkspace: React.FC<WorkspaceProps> = ({ apiBase = DEFAULT_API }) => {
  const [requests, setRequests] = useState<any[]>([]);
  const [selectedReq, setSelectedReq] = useState<any | null>(null);
  const [activity, setActivity] = useState<any[]>([]);
  const [stateFilter, setStateFilter] = useState("");
  const [moduleFilter, setModuleFilter] = useState("");
  const [error, setError] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [moduleKey, setModuleKey] = useState("req");
  const [priority, setPriority] = useState("Medium");
  const [requester, setRequester] = useState("Analyst");
  const [slaDueDate, setSlaDueDate] = useState("");
  const [comment, setComment] = useState("");

  const loadRequests = useCallback(() => {
    const params = new URLSearchParams();
    if (stateFilter) params.set("state", stateFilter);
    if (moduleFilter) params.set("module_key", moduleFilter);
    fetch(`${apiBase}/api/core/requests?${params.toString()}`)
      .then((r) => r.json())
      .then((d) => {
        setRequests(d.requests || []);
        setError(null);
      })
      .catch((e) => setError(e.message || "Failed to load requests"));
  }, [apiBase, stateFilter, moduleFilter]);

  useEffect(() => {
    loadRequests();
  }, [loadRequests]);

  const loadActivity = useCallback(
    (reqId: number) => {
      fetch(`${apiBase}/api/core/requests/${reqId}/activity`)
        .then((r) => r.json())
        .then((d) => setActivity(d.activity || []))
        .catch(() => setActivity([]));
    },
    [apiBase]
  );

  const handleSelectRequest = (rq: any) => {
    setSelectedReq(rq);
    loadActivity(rq.id);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    const res = await fetch(`${apiBase}/api/core/requests`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        module_key: moduleKey,
        title: title.trim(),
        priority,
        requester: requester.trim() || "Analyst",
        sla_due_date: slaDueDate || null,
      }),
    });
    if (!res.ok) {
      setError(`Failed to create request (HTTP ${res.status})`);
      return;
    }
    setTitle("");
    setSlaDueDate("");
    loadRequests();
  };

  const handleStateChange = async (reqId: number, newState: string) => {
    const res = await fetch(`${apiBase}/api/core/requests/${reqId}/state`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ state: newState, actor: "Analyst" }),
    });
    if (res.ok) {
      const updated = await res.json();
      setSelectedReq(updated);
      loadRequests();
      loadActivity(reqId);
    }
  };

  const handleAddComment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedReq || !comment.trim()) return;
    const res = await fetch(`${apiBase}/api/core/requests/${selectedReq.id}/activity`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actor: "Analyst", details: comment.trim() }),
    });
    if (res.ok) {
      setComment("");
      loadActivity(selectedReq.id);
    }
  };

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6 text-slate-100">
      <div>
        <h1 className="text-2xl font-bold text-white">Universal Request & Task Engine</h1>
        <p className="text-xs text-slate-400 mt-1">
          Unified ticket queue across all modules with lifecycle state transitions, SLA dates, and chronological audit trails.
        </p>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-red-950/60 border border-red-800 text-xs text-red-200">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <form
          onSubmit={handleCreate}
          className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3 h-fit"
        >
          <h2 className="text-sm font-semibold text-cyan-300">Create Ticket</h2>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Ticket title..."
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
            required
          />
          <div className="grid grid-cols-2 gap-2">
            <select
              value={moduleKey}
              onChange={(e) => setModuleKey(e.target.value)}
              className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
            >
              <option value="req">REQ (General)</option>
              <option value="tpra">TPRA</option>
              <option value="cont">CONT</option>
              <option value="app">APP</option>
              <option value="priv">PRIV</option>
              <option value="chg">CHG</option>
              <option value="fw">FW</option>
              <option value="iam">IAM</option>
            </select>
            <select
              value={priority}
              onChange={(e) => setPriority(e.target.value)}
              className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
            >
              <option value="Critical">Critical</option>
              <option value="High">High</option>
              <option value="Medium">Medium</option>
              <option value="Low">Low</option>
            </select>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <input
              value={requester}
              onChange={(e) => setRequester(e.target.value)}
              placeholder="Requester"
              className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
            />
            <input
              type="date"
              value={slaDueDate}
              onChange={(e) => setSlaDueDate(e.target.value)}
              className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
            />
          </div>
          <button
            type="submit"
            className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white cursor-pointer"
          >
            Create Ticket
          </button>
        </form>

        <div className="lg:col-span-2 space-y-4">
          <div className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-white">
                Ticket Queue ({requests.length})
              </h2>
              <div className="flex items-center gap-2">
                <select
                  value={moduleFilter}
                  onChange={(e) => setModuleFilter(e.target.value)}
                  className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
                >
                  <option value="">All Modules</option>
                  <option value="req">REQ</option>
                  <option value="tpra">TPRA</option>
                  <option value="cont">CONT</option>
                  <option value="app">APP</option>
                  <option value="priv">PRIV</option>
                  <option value="fw">FW</option>
                  <option value="chg">CHG</option>
                  <option value="iam">IAM</option>
                  <option value="inc_ai">INC/AI</option>
                </select>
                <select
                  value={stateFilter}
                  onChange={(e) => setStateFilter(e.target.value)}
                  className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
                >
                  <option value="">All States</option>
                  {REQUEST_STATES.map((st) => (
                    <option key={st} value={st}>
                      {st}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {requests.length === 0 ? (
              <div className="text-xs text-slate-500 py-8 text-center border border-dashed border-slate-800 rounded-lg">
                No tickets match the current filter.
              </div>
            ) : (
              <div className="space-y-2">
                {requests.map((rq) => (
                  <button
                    key={rq.id}
                    onClick={() => handleSelectRequest(rq)}
                    className={`w-full text-left p-3.5 rounded-lg border transition flex flex-wrap items-center justify-between gap-2 cursor-pointer ${
                      selectedReq?.id === rq.id
                        ? "bg-cyan-950/40 border-cyan-500"
                        : "bg-slate-950 border-slate-800 hover:border-slate-700"
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono px-2 py-0.5 rounded bg-slate-800 text-cyan-300">
                        {rq.ticket_code}
                      </span>
                      <span className="text-sm font-medium text-white">{rq.title}</span>
                    </div>
                    <div className="flex items-center gap-2 text-xs">
                      <span className="px-2 py-0.5 rounded bg-slate-800 text-amber-300">
                        {rq.priority}
                      </span>
                      <span className="px-2 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-800/50">
                        {rq.state}
                      </span>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>

          {selectedReq && (
            <div className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
                <div>
                  <span className="text-xs font-mono text-cyan-400">
                    {selectedReq.ticket_code}
                  </span>
                  <h3 className="text-base font-bold text-white">{selectedReq.title}</h3>
                </div>
                <select
                  value={selectedReq.state}
                  onChange={(e) => handleStateChange(selectedReq.id, e.target.value)}
                  className="px-3 py-1.5 rounded-lg bg-slate-950 border border-cyan-600 text-xs text-white"
                >
                  {REQUEST_STATES.map((st) => (
                    <option key={st} value={st}>
                      {st}
                    </option>
                  ))}
                </select>
              </div>

              <form onSubmit={handleAddComment} className="flex gap-2">
                <input
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                  placeholder="Log an update or review note..."
                  className="flex-1 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
                />
                <button
                  type="submit"
                  className="px-3 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white cursor-pointer"
                >
                  Post
                </button>
              </form>

              <div className="space-y-2 max-h-56 overflow-y-auto">
                {activity.map((a) => (
                  <div
                    key={a.id}
                    className="text-xs p-2.5 rounded bg-slate-950 border border-slate-800"
                  >
                    <div className="flex items-center justify-between text-slate-400">
                      <span className="font-semibold text-cyan-300">
                        {a.actor} ({a.action})
                      </span>
                      <span>{new Date(a.created_at).toLocaleString()}</span>
                    </div>
                    <div className="text-slate-200 mt-1">{a.details}</div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

// ============================================================================
// 4. Global Analyst Notes & Knowledge Hub (NOTE)
// ============================================================================

export const NotesWorkspace: React.FC<WorkspaceProps> = ({ apiBase = DEFAULT_API }) => {
  const [notes, setNotes] = useState<any[]>([]);
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [error, setError] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [category, setCategory] = useState("General");
  const [tagsRaw, setTagsRaw] = useState("");

  const loadNotes = useCallback(() => {
    const params = new URLSearchParams();
    if (search.trim()) params.set("q", search.trim());
    if (categoryFilter) params.set("category", categoryFilter);
    fetch(`${apiBase}/api/core/notes?${params.toString()}`)
      .then((r) => r.json())
      .then((d) => {
        setNotes(d.notes || []);
        setError(null);
      })
      .catch((e) => setError(e.message || "Failed to load notes"));
  }, [apiBase, search, categoryFilter]);

  useEffect(() => {
    loadNotes();
  }, [loadNotes]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || !body.trim()) return;
    const tags = tagsRaw
      .split(",")
      .map((t) => t.trim())
      .filter(Boolean);
    const res = await fetch(`${apiBase}/api/core/notes`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: title.trim(),
        body: body.trim(),
        category,
        tags,
      }),
    });
    if (!res.ok) {
      setError(`Failed to save note (HTTP ${res.status})`);
      return;
    }
    setTitle("");
    setBody("");
    setTagsRaw("");
    loadNotes();
  };

  const handleTogglePin = async (noteId: number) => {
    await fetch(`${apiBase}/api/core/notes/${noteId}/pin`, { method: "PATCH" });
    loadNotes();
  };

  const handleDelete = async (noteId: number) => {
    await fetch(`${apiBase}/api/core/notes/${noteId}`, { method: "DELETE" });
    loadNotes();
  };

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6 text-slate-100">
      <div>
        <h1 className="text-2xl font-bold text-white">Global Analyst Notes & Knowledge Hub</h1>
        <p className="text-xs text-slate-400 mt-1">
          Capture meeting minutes, red flags, and architectural scratchpads searchable across the platform.
        </p>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-red-950/60 border border-red-800 text-xs text-red-200">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <form
          onSubmit={handleCreate}
          className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3 h-fit"
        >
          <h2 className="text-sm font-semibold text-cyan-300">New Analyst Note</h2>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Note title..."
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
            required
          />
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
          >
            <option value="General">General</option>
            <option value="Meeting">Meeting Minutes</option>
            <option value="Red Flag">Red Flag</option>
            <option value="Architecture">Architecture</option>
            <option value="Audit">Audit Prep</option>
          </select>
          <textarea
            value={body}
            onChange={(e) => setBody(e.target.value)}
            rows={5}
            placeholder="Write note details..."
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
            required
          />
          <input
            value={tagsRaw}
            onChange={(e) => setTagsRaw(e.target.value)}
            placeholder="Tags (comma-separated, e.g., soc2, firewall)"
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
          />
          <button
            type="submit"
            className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white cursor-pointer"
          >
            Save Note
          </button>
        </form>

        <div className="lg:col-span-2 rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-white">Notes ({notes.length})</h2>
            <div className="flex items-center gap-2">
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search notes..."
                className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
              />
              <select
                value={categoryFilter}
                onChange={(e) => setCategoryFilter(e.target.value)}
                className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
              >
                <option value="">All Categories</option>
                <option value="General">General</option>
                <option value="Meeting">Meeting</option>
                <option value="Red Flag">Red Flag</option>
                <option value="Architecture">Architecture</option>
                <option value="Audit">Audit</option>
              </select>
            </div>
          </div>

          {notes.length === 0 ? (
            <div className="text-xs text-slate-500 py-10 text-center border border-dashed border-slate-800 rounded-lg">
              No notes saved yet.
            </div>
          ) : (
            <div className="space-y-3">
              {notes.map((n) => (
                <div
                  key={n.id}
                  className={`p-4 rounded-lg border space-y-2 ${
                    n.pinned
                      ? "bg-amber-950/20 border-amber-600/60"
                      : "bg-slate-950 border-slate-800"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono px-2 py-0.5 rounded bg-slate-800 text-cyan-300">
                        {n.note_code}
                      </span>
                      <span className="text-sm font-semibold text-white">{n.title}</span>
                      <span className="text-[11px] px-2 py-0.5 rounded bg-slate-800 text-slate-300">
                        {n.category}
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => handleTogglePin(n.id)}
                        className="text-xs px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-amber-300 cursor-pointer"
                      >
                        {n.pinned ? "Unpin" : "Pin"}
                      </button>
                      <button
                        onClick={() => handleDelete(n.id)}
                        className="text-xs px-2 py-0.5 rounded bg-red-950 hover:bg-red-900 text-red-300 cursor-pointer"
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                  <p className="text-xs text-slate-300 whitespace-pre-wrap">{n.body}</p>
                  {(n.tags || []).length > 0 && (
                    <div className="flex flex-wrap gap-1 pt-1">
                      {n.tags.map((t: string) => (
                        <span
                          key={t}
                          className="text-[10px] px-2 py-0.5 rounded bg-slate-800 text-slate-400"
                        >
                          #{t}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
