import React, { useEffect, useRef, useState } from "react";
import type { PlatformModule } from "./ModuleLauncher";
import PostureSummary from "./PostureSummary";
import { formatBytes } from "./workspace/format";
import type { Navigate, Posture } from "./workspace/client";

interface ModuleMetricsResponse {
  module: PlatformModule;
  checked_at: string;
  record_counts: Record<string, number>;
  storage: {
    db_bytes: number;
    vault_files: number;
    vault_bytes: number;
  };
  health: {
    audit_ledger_status: string;
    audit_entries: number;
    missing_hashes?: number;
    radar_alerts_90d: number;
    latest_backup: string | null;
  };
  notes: string;
  open_risks_count: number;
  high_critical_risks_count: number;
  compliance_gaps_count: number;
}

interface AdminHubProps {
  apiBase?: string;
  onBackToHub: () => void;
  onOpenModule: (moduleKey: string) => void;
  onNavigate: Navigate;
}

export const AdminHub: React.FC<AdminHubProps> = ({
  apiBase = "http://127.0.0.1:8000",
  onBackToHub,
  onOpenModule,
  onNavigate,
}) => {
  const [modules, setModules] = useState<PlatformModule[]>([]);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [metrics, setMetrics] = useState<ModuleMetricsResponse | null>(null);
  const [loadingMetrics, setLoadingMetrics] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [posture, setPosture] = useState<Posture | null>(null);
  const [postureError, setPostureError] = useState<string | null>(null);

  useEffect(() => {
    fetch(`${apiBase}/api/admin/modules`)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then((data) => setModules(data.modules || []))
      .catch((err) => setError(err.message || "Failed to load modules"));
  }, [apiBase]);

  useEffect(() => {
    fetch(`${apiBase}/api/admin/posture`)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then(setPosture)
      .catch((err) => setPostureError(err.message || "Failed to load posture"));
  }, [apiBase]);

  // Only the latest click may fill the panel; slower earlier responses are dropped.
  const metricsRequest = useRef(0);
  const handleSelectModule = (moduleKey: string) => {
    const id = ++metricsRequest.current;
    const latest = () => id === metricsRequest.current;
    setSelectedKey(moduleKey);
    setMetrics(null);
    setError(null);
    setLoadingMetrics(true);

    fetch(`${apiBase}/api/admin/modules/${moduleKey}/metrics`)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then((data: ModuleMetricsResponse) => latest() && setMetrics(data))
      .catch((err) => latest() && setError(err.message || "Failed to load module metrics"))
      .finally(() => latest() && setLoadingMetrics(false));
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      {/* Top Bar */}
      <header className="border-b border-slate-800 px-6 py-4 flex items-center justify-between bg-slate-900/60">
        <div>
          <div className="text-xs font-semibold uppercase tracking-widest text-amber-400">
            Platform Administration
          </div>
          <h1 className="text-xl font-bold text-white">
            Enterprise Admin Panel
          </h1>
        </div>
        <button
          onClick={onBackToHub}
          className="px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200 transition cursor-pointer"
        >
          &lt;- Back to Main Screen
        </button>
      </header>

      {postureError && (
        <div className="max-w-7xl w-full mx-auto mt-6 p-4 rounded-lg bg-red-950/60 border border-red-800 text-red-200 text-sm">
          Could not load the posture summary: {postureError}
        </div>
      )}
      {!posture && !postureError && (
        <div className="max-w-7xl w-full mx-auto px-4 pt-6 text-sm text-slate-400">Loading posture summary...</div>
      )}
      {posture && <PostureSummary posture={posture} onNavigate={onNavigate} />}

      <div className="flex-1 flex flex-col md:flex-row max-w-7xl w-full mx-auto">
        {/* Left Module Selector */}
        <aside className="w-full md:w-80 border-b md:border-b-0 md:border-r border-slate-800 p-4 space-y-2 overflow-y-auto">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-400 px-2 pb-1">
            Select Module to Inspect ({modules.length})
          </div>
          {modules.map((mod) => {
            const isSelected = selectedKey === mod.key;
            const isActive = mod.status === "active";
            const stats = posture?.modules.find((m) => m.key === mod.key);
            return (
              <button
                key={mod.key}
                onClick={() => handleSelectModule(mod.key)}
                className={`w-full text-left px-3 py-2.5 rounded-lg border transition flex items-center justify-between gap-2 cursor-pointer ${
                  isSelected
                    ? "bg-cyan-950/50 border-cyan-500 text-white"
                    : "bg-slate-900/40 border-slate-800/80 text-slate-300 hover:border-slate-700"
                }`}
              >
                <div className="min-w-0">
                  <div className="text-xs font-mono text-cyan-400">
                    {mod.prefix}
                  </div>
                  <div className="text-sm font-medium truncate">{mod.name}</div>
                  {stats && (
                    <div className="text-[11px] text-slate-400">
                      Records {stats.records} | Open risks {stats.open_risks_count} | Gaps {stats.compliance_gaps_count}
                    </div>
                  )}
                </div>
                <span
                  className={`text-[10px] px-2 py-0.5 rounded-full shrink-0 ${
                    isActive
                      ? "bg-emerald-950 text-emerald-300 border border-emerald-700/50"
                      : "bg-slate-800 text-slate-400"
                  }`}
                >
                  {isActive ? "Active" : "Planned"}
                </span>
              </button>
            );
          })}
        </aside>

        {/* Right Telemetry Pane (On-Demand Only) */}
        <main className="flex-1 p-6 md:p-8">
          {!selectedKey && (
            <div className="h-full min-h-[360px] flex flex-col items-center justify-center text-center border border-dashed border-slate-800 rounded-xl p-8">
              <div className="text-sm font-semibold text-slate-200">
                No Module Selected
              </div>
              <p className="text-xs text-slate-400 max-w-md mt-2">
                Admin telemetry is scoped per module and loaded on demand. Select any module on the left to inspect its database footprint, evidence vault usage, SLA radar alerts, and SHA-256 audit ledger status.
              </p>
            </div>
          )}

          {loadingMetrics && (
            <div className="text-sm text-slate-400 py-12 text-center">
              Querying live PostgreSQL & vault telemetry for {selectedKey?.toUpperCase()}...
            </div>
          )}

          {error && (
            <div className="p-4 rounded-lg bg-red-950/60 border border-red-800 text-red-200 text-sm">
              {error}
            </div>
          )}

          {!loadingMetrics && metrics && (
            <div className="space-y-6">
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 border-b border-slate-800 pb-4">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-mono px-2 py-0.5 rounded bg-slate-800 text-cyan-300 border border-slate-700">
                      {metrics.module.prefix}
                    </span>
                    <span className="text-xs text-slate-400">
                      {metrics.module.layer}
                    </span>
                  </div>
                  <h2 className="text-2xl font-bold text-white mt-1">
                    {metrics.module.name}
                  </h2>
                  <p className="text-xs text-slate-400 mt-1">
                    Checked at {metrics.checked_at} | {metrics.notes}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => handleSelectModule(metrics.module.key)}
                    className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200 cursor-pointer"
                  >
                    Refresh
                  </button>
                  <button
                    onClick={() => onOpenModule(metrics.module.key)}
                    className="px-3 py-1.5 rounded-lg bg-cyan-700 hover:bg-cyan-600 text-xs font-medium text-white cursor-pointer"
                  >
                    Open Module -&gt;
                  </button>
                </div>
              </div>

              {/* Health & Storage Cards */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                <div className="p-4 rounded-xl bg-slate-900 border border-slate-800">
                  <div className="text-xs text-slate-400">Open Risks</div>
                  <div className={`text-lg font-bold mt-1 ${metrics.high_critical_risks_count ? "text-red-300" : "text-white"}`}>
                    {metrics.open_risks_count}
                  </div>
                  <div className="text-xs text-slate-400 mt-1">{metrics.high_critical_risks_count} High or Critical</div>
                </div>

                <div className="p-4 rounded-xl bg-slate-900 border border-slate-800">
                  <div className="text-xs text-slate-400">Compliance Gaps</div>
                  <div className={`text-lg font-bold mt-1 ${metrics.compliance_gaps_count ? "text-amber-300" : "text-white"}`}>
                    {metrics.compliance_gaps_count}
                  </div>
                  <div className="text-xs text-slate-400 mt-1">Mappings on open risks or failing controls</div>
                </div>

                <div className="p-4 rounded-xl bg-slate-900 border border-slate-800">
                  <div className="text-xs text-slate-400">Audit Ledger</div>
                  <div
                    className={`text-lg font-bold mt-1 ${
                      metrics.health.audit_ledger_status === "VERIFIED"
                        ? "text-emerald-400"
                        : ["WARNING", "BROKEN", "UNVERIFIED"].includes(metrics.health.audit_ledger_status)
                        ? "text-amber-400"
                        : "text-slate-400"
                    }`}
                  >
                    {metrics.health.audit_ledger_status.replace("_", " ")}
                  </div>
                  <div className="text-xs text-slate-400 mt-1">
                    {metrics.health.audit_entries} entries logged
                  </div>
                </div>

                <div className="p-4 rounded-xl bg-slate-900 border border-slate-800">
                  <div className="text-xs text-slate-400">90-Day Radar Alerts</div>
                  <div className="text-lg font-bold text-white mt-1">
                    {metrics.health.radar_alerts_90d}
                  </div>
                  <div className="text-xs text-slate-400 mt-1">
                    Reviews, SLAs, renewals and evidence
                  </div>
                </div>

                <div className="p-4 rounded-xl bg-slate-900 border border-slate-800">
                  <div className="text-xs text-slate-400">Database Footprint</div>
                  <div className="text-lg font-bold text-white mt-1">
                    {formatBytes(metrics.storage.db_bytes)}
                  </div>
                  <div className="text-xs text-slate-400 mt-1">
                    PostgreSQL tables
                  </div>
                </div>

                <div className="p-4 rounded-xl bg-slate-900 border border-slate-800">
                  <div className="text-xs text-slate-400">Evidence Vault</div>
                  <div className="text-lg font-bold text-white mt-1">
                    {formatBytes(metrics.storage.vault_bytes)}
                  </div>
                  <div className="text-xs text-slate-400 mt-1">
                    {metrics.storage.vault_files} raw files on disk
                  </div>
                </div>
              </div>

              {/* Record Counts Table */}
              <div className="rounded-xl bg-slate-900 border border-slate-800 p-5 space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-white">
                    Module Record Counts
                  </h3>
                  <span className="text-xs text-slate-400">
                    Latest Backup: {metrics.health.latest_backup || "None yet"}
                  </span>
                </div>

                {Object.keys(metrics.record_counts).length === 0 ? (
                  <p className="text-xs text-slate-400">
                    No database tables initialized for this module yet.
                  </p>
                ) : (
                  <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
                    {Object.entries(metrics.record_counts).map(([k, v]) => (
                      <div
                        key={k}
                        className="p-3 rounded-lg bg-slate-950 border border-slate-800"
                      >
                        <div className="text-[11px] font-mono text-slate-400 truncate">
                          {k}
                        </div>
                        <div className="text-base font-bold text-cyan-300 mt-0.5">
                          {v}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  );
};

export default AdminHub;
