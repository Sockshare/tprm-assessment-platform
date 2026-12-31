import React, { useEffect, useState } from "react";

export interface PlatformModule {
  key: string;
  prefix: string;
  name: string;
  layer: string;
  status: "active" | "planned" | string;
  description: string;
}

interface ModuleLauncherProps {
  apiBase?: string;
  onSelectModule: (moduleKey: string) => void;
  onOpenAdmin: () => void;
}

export const ModuleLauncher: React.FC<ModuleLauncherProps> = ({
  apiBase = "http://127.0.0.1:8000",
  onSelectModule,
  onOpenAdmin,
}) => {
  const [modules, setModules] = useState<PlatformModule[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    fetch(`${apiBase}/api/admin/modules`)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then((data) => {
        if (!cancelled) {
          setModules(data.modules || []);
          setError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || "Failed to load module catalog");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [apiBase]);

  const layers = Array.from(new Set(modules.map((m) => m.layer)));

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 p-6 md:p-10">
      <div className="max-w-7xl mx-auto space-y-8">
        {/* Top Header */}
        <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 border-b border-slate-800 pb-6">
          <div>
            <div className="text-xs font-semibold uppercase tracking-widest text-cyan-400">
              Local Air-Gapped GRC & Security Workbench
            </div>
            <h1 className="text-3xl font-bold tracking-tight text-white mt-1">
              Module Launcher
            </h1>
            <p className="text-sm text-slate-400 mt-1">
              Select an operational module to enter its workspace, or open the Admin Panel for module-scoped telemetry.
            </p>
          </div>
          <button
            onClick={onOpenAdmin}
            className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-sm font-medium text-cyan-300 transition cursor-pointer"
          >
            <span>Admin Panel</span>
          </button>
        </div>

        {loading && (
          <div className="text-sm text-slate-400 py-12 text-center">
            Loading 16-module catalog...
          </div>
        )}

        {error && (
          <div className="p-4 rounded-lg bg-red-950/60 border border-red-800 text-red-200 text-sm">
            Failed to load module catalog from {apiBase}/api/admin/modules: {error}
          </div>
        )}

        {!loading &&
          !error &&
          layers.map((layerName) => {
            const layerMods = modules.filter((m) => m.layer === layerName);
            return (
              <section key={layerName} className="space-y-4">
                <div className="flex items-center justify-between">
                  <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-300">
                    {layerName}
                  </h2>
                  <span className="text-xs text-slate-400">
                    {layerMods.length} modules
                  </span>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                  {layerMods.map((mod) => {
                    const isActive = mod.status === "active";
                    return (
                      <button
                        key={mod.key}
                        onClick={() => onSelectModule(mod.key)}
                        className={`text-left p-5 rounded-xl border transition flex flex-col justify-between gap-3 cursor-pointer ${
                          isActive
                            ? "bg-slate-900 border-cyan-500/60 hover:border-cyan-400 shadow-lg shadow-cyan-950/30"
                            : "bg-slate-900/50 border-slate-800 hover:border-slate-600"
                        }`}
                      >
                        <div className="space-y-2">
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-xs font-mono font-semibold px-2 py-0.5 rounded bg-slate-800 text-cyan-300 border border-slate-700">
                              {mod.prefix}
                            </span>
                            <span
                              className={`text-xs font-medium px-2 py-0.5 rounded-full ${
                                isActive
                                  ? "bg-emerald-950 text-emerald-300 border border-emerald-700/60"
                                  : "bg-slate-800 text-slate-400 border border-slate-700"
                              }`}
                            >
                              {isActive ? "Active" : "Planned"}
                            </span>
                          </div>
                          <h3 className="text-base font-semibold text-white">
                            {mod.name}
                          </h3>
                          <p className="text-xs text-slate-400 leading-relaxed">
                            {mod.description}
                          </p>
                        </div>

                        <div className="text-xs font-medium text-cyan-400 pt-2 border-t border-slate-800/80">
                          {isActive ? "Open Workspace ->" : "View Scaffold ->"}
                        </div>
                      </button>
                    );
                  })}
                </div>
              </section>
            );
          })}
      </div>
    </div>
  );
};

export default ModuleLauncher;
