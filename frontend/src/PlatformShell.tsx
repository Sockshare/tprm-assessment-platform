import React, { lazy, Suspense, useEffect, useLayoutEffect, useState } from "react";
import LoadBoundary from "./LoadBoundary";
import ModuleLauncher, { type PlatformModule } from "./ModuleLauncher";
import type { Target } from "./workspace/client";
import "./workspace/workspace.css";
import { MODULE_PREFIX } from "./workspace/format";

// Each screen is its own download, so opening the launcher does not pull in TPRA and its charts.
const App = lazy(() => import("./App"));
const AdminHub = lazy(() => import("./AdminHub"));
const ModuleWorkspace = lazy(() => import("./workspace/ModuleWorkspace"));

const Screen = ({ children }: { children: React.ReactNode }) => (
  <LoadBoundary>
    <Suspense fallback={<div className="p-6 text-sm text-slate-400" role="status">Loading...</div>}>{children}</Suspense>
  </LoadBoundary>
);

type View = { screen: "launcher" } | { screen: "admin" } | { screen: "module"; target: Target };

// Same-origin: Vite proxies /api to the backend, so the port is configured in one place (vite.config.ts).
const API_BASE = "";

const viewLabel = (view: View) =>
  view.screen === "launcher" ? "Main Screen" : view.screen === "admin" ? "Admin Panel" : MODULE_PREFIX[view.target.module] ?? view.target.module;

export const PlatformShell: React.FC = () => {
  const [view, setView] = useState<View>({ screen: "launcher" });
  // Screens the user came from, so following a risk to its source module can be undone.
  const [trail, setTrail] = useState<View[]>([]);
  const [catalog, setCatalog] = useState<PlatformModule[]>([]);

  useEffect(() => {
    fetch(`${API_BASE}/api/admin/modules`)
      .then((res) => (res.ok ? res.json() : { modules: [] }))
      .then((data) => setCatalog(data.modules || []))
      .catch(() => setCatalog([]));
  }, []);

  // The launcher and Admin Panel are always dark; workspaces follow the theme chosen in TPRA.
  useLayoutEffect(() => {
    let theme = "dark";
    try {
      if (view.screen === "module" && localStorage.getItem("tprm-theme") === "light") theme = "light";
    } catch {
      // storage unavailable: stay dark
    }
    document.documentElement.dataset.theme = theme;
  }, [view.screen]);

  const go = (next: View) => {
    const sameModule = view.screen === "module" && next.screen === "module" && view.target.module === next.target.module;
    if (!sameModule) {
      setTrail((prev) => [...prev, view].slice(-20));
      window.scrollTo(0, 0);
    }
    setView(next);
  };
  const navigate = (target: Target) => go({ screen: "module", target });
  const openModule = (module: string) => navigate({ module });
  const openAdmin = () => go({ screen: "admin" });
  const goHome = () => {
    setTrail([]);
    setView({ screen: "launcher" });
  };
  const goBack = () => {
    setView(trail.at(-1) ?? { screen: "launcher" });
    setTrail(trail.slice(0, -1));
  };

  if (view.screen === "launcher") {
    return <ModuleLauncher apiBase={API_BASE} onSelectModule={openModule} onOpenAdmin={openAdmin} />;
  }
  if (view.screen === "admin") {
    return (
      <Screen key="admin">
        <AdminHub apiBase={API_BASE} onBackToHub={goHome} onOpenModule={openModule} onNavigate={navigate} />
      </Screen>
    );
  }

  const { target } = view;
  const mod = catalog.find((m) => m.key === target.module);
  const previous = trail.at(-1);

  return (
    <div className="min-h-screen flex flex-col bg-slate-950">
      <div className="sticky top-0 z-40 h-11 px-4 bg-slate-900 border-b border-slate-800 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-3 min-w-0">
          <button
            onClick={goHome}
            className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200 transition cursor-pointer whitespace-nowrap"
          >
            &lt;- Back to Main Screen
          </button>
          {previous && previous.screen !== "launcher" && (
            <button
              onClick={goBack}
              className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-cyan-300 transition cursor-pointer whitespace-nowrap"
            >
              &lt;- Back to {viewLabel(previous)}
            </button>
          )}
          <span className="text-xs font-mono px-2 py-0.5 rounded bg-cyan-950 text-cyan-300 border border-cyan-800">
            {MODULE_PREFIX[target.module] ?? target.module.toUpperCase()}
          </span>
          <span className="text-xs font-semibold text-slate-300 truncate">{mod?.name}</span>
        </div>
        <button
          onClick={openAdmin}
          className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-amber-300 transition cursor-pointer whitespace-nowrap"
        >
          Admin Panel
        </button>
      </div>
      <div className={`flex-1 min-h-0 ${target.module === "tpra" ? "ws-tpra" : ""}`}>
        <Screen key={target.module}>
          {target.module === "tpra" ? (
            <App initialVendorId={target.vendorId} />
          ) : (
            <ModuleWorkspace
              key={target.module}
              module={target.module}
              title={mod?.name ?? ""}
              description={mod?.description}
              focus={target}
              onNavigate={navigate}
              onCloseRecord={() => setView({ screen: "module", target: { module: target.module } })}
            />
          )}
        </Screen>
      </div>
    </div>
  );
};

export default PlatformShell;
