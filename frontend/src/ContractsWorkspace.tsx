import React, { useCallback, useEffect, useState } from "react";

interface ContractsWorkspaceProps {
  apiBase?: string;
}

const DEFAULT_API = "http://127.0.0.1:8000";

const DOC_TYPES = ["DPA", "MSA", "InfoSec Exhibit", "BAA", "NDA"];
const CONTRACT_STATUSES = [
  "Draft",
  "In Review",
  "Redlining",
  "Pending Legal",
  "Executed",
  "Archived",
];
const SIGNOFF_STATES = [
  "Pending",
  "In Legal Review",
  "Approved",
  "Rejected",
  "Waived",
];
const CLAUSE_CATEGORIES = [
  "Breach Notification",
  "Subprocessors",
  "Audit Rights",
  "Liability Cap",
  "Data Deletion",
  "Encryption",
  "Indemnification",
  "Other",
];
const REDLINE_STATUSES = [
  "Open",
  "Proposed",
  "Vendor Accepted",
  "Fallback Accepted",
  "Escalated",
  "Resolved",
];

export const ContractsWorkspace: React.FC<ContractsWorkspaceProps> = ({
  apiBase = DEFAULT_API,
}) => {
  const [contracts, setContracts] = useState<any[]>([]);
  const [selectedContract, setSelectedContract] = useState<any | null>(null);
  const [redlines, setRedlines] = useState<any[]>([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [error, setError] = useState<string | null>(null);

  // New contract form
  const [vendorName, setVendorName] = useState("");
  const [docType, setDocType] = useState("DPA");
  const [title, setTitle] = useState("");
  const [effectiveDate, setEffectiveDate] = useState("");
  const [renewalDate, setRenewalDate] = useState("");
  const [uploading, setUploading] = useState(false);

  // New redline form
  const [clauseCategory, setClauseCategory] = useState("Breach Notification");
  const [riskLevel, setRiskLevel] = useState("High");
  const [vendorLanguage, setVendorLanguage] = useState("");
  const [fallbackClause, setFallbackClause] = useState("");
  const [analystNotes, setAnalystNotes] = useState("");

  const loadContracts = useCallback(() => {
    const params = new URLSearchParams();
    if (search.trim()) params.set("q", search.trim());
    if (statusFilter) params.set("status", statusFilter);
    fetch(`${apiBase}/api/contracts?${params.toString()}`)
      .then((r) => r.json())
      .then((d) => {
        const list = d.contracts || [];
        setContracts(list);
        setSelectedContract((prev: any) =>
          prev ? list.find((c: any) => c.id === prev.id) || prev : null
        );
        setError(null);
      })
      .catch((e) => setError(e.message || "Failed to load contracts"));
  }, [apiBase, search, statusFilter]);

  useEffect(() => {
    loadContracts();
  }, [loadContracts]);

  const loadRedlines = useCallback(
    (contractId: number) => {
      fetch(`${apiBase}/api/contracts/${contractId}/redlines`)
        .then((r) => r.json())
        .then((d) => setRedlines(d.redlines || []))
        .catch(() => setRedlines([]));
    },
    [apiBase]
  );

  const handleSelectContract = (c: any) => {
    setSelectedContract(c);
    loadRedlines(c.id);
  };

  const handleCreateContract = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!vendorName.trim() || !title.trim()) return;
    setError(null);
    const res = await fetch(`${apiBase}/api/contracts`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        vendor_name: vendorName.trim(),
        doc_type: docType,
        title: title.trim(),
        effective_date: effectiveDate || null,
        renewal_date: renewalDate || null,
      }),
    });
    if (!res.ok) {
      setError(`Failed to create contract (HTTP ${res.status})`);
      return;
    }
    const created = await res.json();
    setVendorName("");
    setTitle("");
    setEffectiveDate("");
    setRenewalDate("");
    loadContracts();
    handleSelectContract(created);
  };

  const handleUpdateContract = async (
    contractId: number,
    patch: { status?: string; legal_signoff?: string }
  ) => {
    const res = await fetch(`${apiBase}/api/contracts/${contractId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    });
    if (res.ok) {
      const updated = await res.json();
      setSelectedContract((prev: any) => ({ ...prev, ...updated }));
      loadContracts();
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!selectedContract || !e.target.files || e.target.files.length === 0) return;
    const file = e.target.files[0];
    const form = new FormData();
    form.append("file", file);
    setUploading(true);
    setError(null);
    try {
      const res = await fetch(`${apiBase}/api/contracts/${selectedContract.id}/upload`, {
        method: "POST",
        body: form,
      });
      if (!res.ok) throw new Error(`Upload failed (HTTP ${res.status})`);
      const updated = await res.json();
      setSelectedContract((prev: any) => ({ ...prev, ...updated }));
      loadContracts();
    } catch (err: any) {
      setError(err.message || "Failed to upload contract file");
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  };

  const handleCreateRedline = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedContract || !vendorLanguage.trim()) return;
    const res = await fetch(`${apiBase}/api/contracts/${selectedContract.id}/redlines`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        clause_category: clauseCategory,
        risk_level: riskLevel,
        vendor_language: vendorLanguage.trim(),
        fallback_clause: fallbackClause.trim(),
        analyst_notes: analystNotes.trim(),
      }),
    });
    if (!res.ok) {
      setError(`Failed to add redline (HTTP ${res.status})`);
      return;
    }
    setVendorLanguage("");
    setFallbackClause("");
    setAnalystNotes("");
    loadRedlines(selectedContract.id);
    loadContracts();
  };

  const handleUpdateRedlineStatus = async (redlineId: number, status: string) => {
    const res = await fetch(`${apiBase}/api/contracts/redlines/${redlineId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    if (res.ok && selectedContract) {
      loadRedlines(selectedContract.id);
      loadContracts();
    }
  };

  const handleDeleteRedline = async (redlineId: number) => {
    const res = await fetch(`${apiBase}/api/contracts/redlines/${redlineId}`, {
      method: "DELETE",
    });
    if (res.ok && selectedContract) {
      loadRedlines(selectedContract.id);
      loadContracts();
    }
  };

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6 text-slate-100">
      <div>
        <h1 className="text-2xl font-bold text-white">
          Contract & Security Addendum Redlining
        </h1>
        <p className="text-xs text-slate-400 mt-1">
          Track vendor MSAs, DPAs, and InfoSec Exhibits, vault raw documents with SHA-256 hashes, and manage clause-by-clause fallback negotiations.
        </p>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-red-950/60 border border-red-800 text-xs text-red-200">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left: Create Contract + List */}
        <div className="space-y-6">
          <form
            onSubmit={handleCreateContract}
            className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3"
          >
            <h2 className="text-sm font-semibold text-cyan-300">New Contract Review</h2>
            <input
              value={vendorName}
              onChange={(e) => setVendorName(e.target.value)}
              placeholder="Vendor name (e.g., Acme Cloud)"
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white"
              required
            />
            <div className="grid grid-cols-2 gap-2">
              <select
                value={docType}
                onChange={(e) => setDocType(e.target.value)}
                className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
              >
                {DOC_TYPES.map((dt) => (
                  <option key={dt} value={dt}>
                    {dt}
                  </option>
                ))}
              </select>
              <input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Document title"
                className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
                required
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div className="space-y-1">
                <label className="text-[11px] text-slate-400">Effective Date</label>
                <input
                  type="date"
                  value={effectiveDate}
                  onChange={(e) => setEffectiveDate(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
                />
              </div>
              <div className="space-y-1">
                <label className="text-[11px] text-slate-400">Renewal Date</label>
                <input
                  type="date"
                  value={renewalDate}
                  onChange={(e) => setRenewalDate(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
                />
              </div>
            </div>
            <button
              type="submit"
              className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white cursor-pointer"
            >
              Create Contract Review
            </button>
          </form>

          <div className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-white">
                Contracts ({contracts.length})
              </h2>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-[11px] text-white"
              >
                <option value="">All Statuses</option>
                {CONTRACT_STATUSES.map((st) => (
                  <option key={st} value={st}>
                    {st}
                  </option>
                ))}
              </select>
            </div>
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search vendor, title, or code..."
              className="w-full px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
            />
            {contracts.length === 0 ? (
              <div className="text-xs text-slate-500 py-6 text-center border border-dashed border-slate-800 rounded-lg">
                No contract reviews yet.
              </div>
            ) : (
              <div className="space-y-2 max-h-[420px] overflow-y-auto">
                {contracts.map((c) => (
                  <button
                    key={c.id}
                    onClick={() => handleSelectContract(c)}
                    className={`w-full text-left p-3 rounded-lg border transition space-y-1 cursor-pointer ${
                      selectedContract?.id === c.id
                        ? "bg-cyan-950/40 border-cyan-500"
                        : "bg-slate-950 border-slate-800 hover:border-slate-700"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] font-mono text-cyan-300">
                        {c.contract_code}
                      </span>
                      <span className="text-[10px] px-2 py-0.5 rounded bg-slate-800 text-amber-300">
                        {c.doc_type}
                      </span>
                    </div>
                    <div className="text-sm font-semibold text-white truncate">
                      {c.vendor_name} - {c.title}
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-slate-400">
                      <span>{c.status}</span>
                      <span>
                        {c.open_redline_count ?? 0} open / {c.redline_count ?? 0} redlines
                      </span>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Right: Selected Contract Detail & Clause Redlines */}
        <div className="lg:col-span-2 space-y-6">
          {!selectedContract ? (
            <div className="min-h-[360px] rounded-xl bg-slate-900 border border-dashed border-slate-800 flex flex-col items-center justify-center p-8 text-center">
              <div className="text-sm font-semibold text-slate-200">
                No Contract Selected
              </div>
              <p className="text-xs text-slate-400 max-w-md mt-1">
                Select a contract review on the left or create a new one to upload source documents and track clause-level redlines.
              </p>
            </div>
          ) : (
            <>
              <div className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono px-2 py-0.5 rounded bg-cyan-950 text-cyan-300 border border-cyan-800">
                        {selectedContract.contract_code}
                      </span>
                      <span className="text-xs px-2 py-0.5 rounded bg-slate-800 text-amber-300">
                        {selectedContract.doc_type}
                      </span>
                    </div>
                    <h2 className="text-xl font-bold text-white mt-1">
                      {selectedContract.vendor_name} - {selectedContract.title}
                    </h2>
                    <div className="text-xs text-slate-400 mt-1">
                      Effective: {selectedContract.effective_date || "TBD"} | Renewal:{" "}
                      {selectedContract.renewal_date || "TBD"}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      value={selectedContract.status}
                      onChange={(e) =>
                        handleUpdateContract(selectedContract.id, { status: e.target.value })
                      }
                      className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-cyan-600 text-xs text-white"
                    >
                      {CONTRACT_STATUSES.map((st) => (
                        <option key={st} value={st}>
                          Status: {st}
                        </option>
                      ))}
                    </select>
                    <select
                      value={selectedContract.legal_signoff}
                      onChange={(e) =>
                        handleUpdateContract(selectedContract.id, {
                          legal_signoff: e.target.value,
                        })
                      }
                      className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-amber-600 text-xs text-white"
                    >
                      {SIGNOFF_STATES.map((sg) => (
                        <option key={sg} value={sg}>
                          Legal: {sg}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                {/* Binary Vault Upload */}
                <div className="p-3.5 rounded-lg bg-slate-950 border border-slate-800 flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-slate-200">
                      Vaulted Source Document
                    </div>
                    {selectedContract.original_filename ? (
                      <div className="text-[11px] text-emerald-300 font-mono truncate mt-0.5">
                        {selectedContract.original_filename} (SHA-256:{" "}
                        {selectedContract.sha256_hash?.slice(0, 16)}...)
                      </div>
                    ) : (
                      <div className="text-[11px] text-slate-500 mt-0.5">
                        No document vaulted yet (PDF, DOCX, TXT).
                      </div>
                    )}
                  </div>
                  <label className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-cyan-300 cursor-pointer">
                    {uploading ? "Uploading..." : "Upload to Vault"}
                    <input
                      type="file"
                      accept=".pdf,.docx,.txt,.md"
                      onChange={handleFileUpload}
                      className="hidden"
                      disabled={uploading}
                    />
                  </label>
                </div>
              </div>

              {/* Add Redline Form */}
              <form
                onSubmit={handleCreateRedline}
                className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3"
              >
                <h3 className="text-sm font-semibold text-cyan-300">Log Clause Redline</h3>
                <div className="grid grid-cols-2 gap-3">
                  <select
                    value={clauseCategory}
                    onChange={(e) => setClauseCategory(e.target.value)}
                    className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
                  >
                    {CLAUSE_CATEGORIES.map((cat) => (
                      <option key={cat} value={cat}>
                        {cat}
                      </option>
                    ))}
                  </select>
                  <select
                    value={riskLevel}
                    onChange={(e) => setRiskLevel(e.target.value)}
                    className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
                  >
                    <option value="Critical">Critical Risk</option>
                    <option value="High">High Risk</option>
                    <option value="Medium">Medium Risk</option>
                    <option value="Low">Low Risk</option>
                  </select>
                </div>
                <textarea
                  value={vendorLanguage}
                  onChange={(e) => setVendorLanguage(e.target.value)}
                  rows={2}
                  placeholder="Vendor's original clause language..."
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
                  required
                />
                <textarea
                  value={fallbackClause}
                  onChange={(e) => setFallbackClause(e.target.value)}
                  rows={2}
                  placeholder="Proposed redline / approved fallback language..."
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
                />
                <input
                  value={analystNotes}
                  onChange={(e) => setAnalystNotes(e.target.value)}
                  placeholder="Negotiation notes or regulatory rationale..."
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
                />
                <button
                  type="submit"
                  className="px-4 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white cursor-pointer"
                >
                  Add Clause Redline
                </button>
              </form>

              {/* Redlines List */}
              <div className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3">
                <h3 className="text-sm font-semibold text-white">
                  Clause Redlines ({redlines.length})
                </h3>
                {redlines.length === 0 ? (
                  <p className="text-xs text-slate-500">
                    No redlines logged for this contract yet.
                  </p>
                ) : (
                  <div className="space-y-3">
                    {redlines.map((rl) => (
                      <div
                        key={rl.id}
                        className="p-4 rounded-lg bg-slate-950 border border-slate-800 space-y-2"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <span className="text-xs font-semibold text-white">
                              {rl.clause_category}
                            </span>
                            <span className="text-[10px] px-2 py-0.5 rounded bg-red-950 text-red-300 border border-red-800/60">
                              {rl.risk_level}
                            </span>
                          </div>
                          <div className="flex items-center gap-2">
                            <select
                              value={rl.status}
                              onChange={(e) =>
                                handleUpdateRedlineStatus(rl.id, e.target.value)
                              }
                              className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-[11px] text-emerald-300"
                            >
                              {REDLINE_STATUSES.map((st) => (
                                <option key={st} value={st}>
                                  {st}
                                </option>
                              ))}
                            </select>
                            <button
                              onClick={() => handleDeleteRedline(rl.id)}
                              className="text-[11px] px-2 py-1 rounded bg-red-950 hover:bg-red-900 text-red-300 cursor-pointer"
                            >
                              Delete
                            </button>
                          </div>
                        </div>
                        <div className="text-xs text-slate-400">
                          <span className="text-slate-500 font-semibold">Vendor:</span>{" "}
                          {rl.vendor_language}
                        </div>
                        {rl.fallback_clause && (
                          <div className="text-xs text-cyan-200">
                            <span className="text-cyan-400 font-semibold">Fallback:</span>{" "}
                            {rl.fallback_clause}
                          </div>
                        )}
                        {rl.analyst_notes && (
                          <div className="text-[11px] text-slate-500">
                            Notes: {rl.analyst_notes}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};

export default ContractsWorkspace;
