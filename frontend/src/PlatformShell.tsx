import React, { useEffect, useState } from "react";
import App from "./App";
import AdminHub from "./AdminHub";
import ContractsWorkspace from "./ContractsWorkspace";
import {
  AppSecurityWorkspace,
  ChangeMgmtWorkspace,
  FirewallWorkspace,
  IamWorkspace,
  PrivacyWorkspace,
} from "./InternalOpsModules";
import {
  AuditWorkspace,
  BcdrWorkspace,
  IncidentsAiWorkspace,
  PolicyCrosswalkWorkspace,
  RiskRegisterWorkspace,
} from "./GovernanceModules";
import {
  CmdbWorkspace,
  IntakeWorkspace,
  NotesWorkspace,
  RequestsWorkspace,
} from "./CoreModules";
import ModuleLauncher, { type PlatformModule } from "./ModuleLauncher";

type ShellView = "launcher" | "admin" | "module";

const API_BASE = "http://127.0.0.1:8000";

export const PlatformShell: React.FC = () => {
  const [view, setView] = useState<ShellView>("launcher");
  const [activeModuleKey, setActiveModuleKey] = useState<string | null>(null);
  const [catalog, setCatalog] = useState<PlatformModule[]>([]);

  useEffect(() => {
    fetch(`${API_BASE}/api/admin/modules`)
      .then((res) => (res.ok ? res.json() : { modules: [] }))
      .then((data) => setCatalog(data.modules || []))
      .catch(() => setCatalog([]));
  }, []);

  const handleSelectModule = (moduleKey: string) => {
    setActiveModuleKey(moduleKey);
    setView("module");
  };

  const handleOpenAdmin = () => {
    setView("admin");
  };

  const handleBackToHub = () => {
    setActiveModuleKey(null);
    setView("launcher");
  };

  if (view === "launcher") {
    return (
      <ModuleLauncher
        apiBase={API_BASE}
        onSelectModule={handleSelectModule}
        onOpenAdmin={handleOpenAdmin}
      />
    );
  }

  if (view === "admin") {
    return (
      <AdminHub
        apiBase={API_BASE}
        onBackToHub={handleBackToHub}
        onOpenModule={handleSelectModule}
      />
    );
  }

  const mod = catalog.find((m) => m.key === activeModuleKey);

  const renderTopBar = (prefix: string, name: string) => (
    <div className="h-11 px-4 bg-slate-900 border-b border-slate-800 flex items-center justify-between shrink-0">
      <div className="flex items-center gap-3">
        <button
          onClick={handleBackToHub}
          className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200 transition cursor-pointer"
        >
          &lt;- Back to Main Screen
        </button>
        <span className="text-xs font-mono px-2 py-0.5 rounded bg-cyan-950 text-cyan-300 border border-cyan-800">
          {prefix}
        </span>
        <span className="text-xs font-semibold text-slate-300">{name}</span>
      </div>
      <button
        onClick={handleOpenAdmin}
        className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-amber-300 transition cursor-pointer"
      >
        Admin Panel
      </button>
    </div>
  );

  // Active TPRA Module (wraps existing App.tsx untouched)
  if (activeModuleKey === "tpra") {
    return (
      <div className="min-h-screen flex flex-col bg-slate-950">
        {renderTopBar("TPRA", "Third-Party Risk Assessments")}
        <div className="flex-1 min-h-0">
          <App />
        </div>
      </div>
    );
  }

  // Active Layer 1 Core Modules
  if (activeModuleKey === "intk") {
    return (
      <div className="min-h-screen flex flex-col bg-slate-950">
        {renderTopBar("INTK", "Security Intake & Triage Gate")}
        <div className="flex-1">
          <IntakeWorkspace apiBase={API_BASE} />
        </div>
      </div>
    );
  }

  if (activeModuleKey === "cmdb") {
    return (
      <div className="min-h-screen flex flex-col bg-slate-950">
        {renderTopBar("CMDB", "Local CMDB & Data Asset Inventory")}
        <div className="flex-1">
          <CmdbWorkspace apiBase={API_BASE} />
        </div>
      </div>
    );
  }

  if (activeModuleKey === "req") {
    return (
      <div className="min-h-screen flex flex-col bg-slate-950">
        {renderTopBar("REQ", "Universal Request & Task Engine")}
        <div className="flex-1">
          <RequestsWorkspace apiBase={API_BASE} />
        </div>
      </div>
    );
  }

  if (activeModuleKey === "note") {
    return (
      <div className="min-h-screen flex flex-col bg-slate-950">
        {renderTopBar("NOTE", "Global Analyst Notes & Knowledge Hub")}
        <div className="flex-1">
          <NotesWorkspace apiBase={API_BASE} />
        </div>
      </div>
    );
  }

  // Active Layer 2: Contract & Security Addendum Redlining
  if (activeModuleKey === "cont") {
    return (
      <div className="min-h-screen flex flex-col bg-slate-950">
        {renderTopBar("CONT", "Contract & Security Addendum Redlining")}
        <div className="flex-1">
          <ContractsWorkspace apiBase={API_BASE} />
        </div>
      </div>
    );
  }

  // Active Layer 3: Internal Security & Operations Queues
  if (activeModuleKey === "app") {
    return (
      <div className="min-h-screen flex flex-col bg-slate-950">
        {renderTopBar("APP", "Internal App & Data Security Reviews")}
        <div className="flex-1"><AppSecurityWorkspace apiBase={API_BASE} /></div>
      </div>
    );
  }
  if (activeModuleKey === "priv") {
    return (
      <div className="min-h-screen flex flex-col bg-slate-950">
        {renderTopBar("PRIV", "Privacy & Data Protection")}
        <div className="flex-1"><PrivacyWorkspace apiBase={API_BASE} /></div>
      </div>
    );
  }
  if (activeModuleKey === "chg") {
    return (
      <div className="min-h-screen flex flex-col bg-slate-950">
        {renderTopBar("CHG", "Change Management")}
        <div className="flex-1"><ChangeMgmtWorkspace apiBase={API_BASE} /></div>
      </div>
    );
  }
  if (activeModuleKey === "fw") {
    return (
      <div className="min-h-screen flex flex-col bg-slate-950">
        {renderTopBar("FW", "Network & Firewall Requests")}
        <div className="flex-1"><FirewallWorkspace apiBase={API_BASE} /></div>
      </div>
    );
  }
  if (activeModuleKey === "iam") {
    return (
      <div className="min-h-screen flex flex-col bg-slate-950">
        {renderTopBar("IAM", "User Access & Identity (IAM)")}
        <div className="flex-1"><IamWorkspace apiBase={API_BASE} /></div>
      </div>
    );
  }

  // Active Layer 4: Governance, Risk, Resilience & Audit
  if (activeModuleKey === "risk") {
    return (
      <div className="min-h-screen flex flex-col bg-slate-950">
        {renderTopBar("RISK", "Unified Risk Register & Exceptions")}
        <div className="flex-1"><RiskRegisterWorkspace apiBase={API_BASE} /></div>
      </div>
    );
  }
  if (activeModuleKey === "pol") {
    return (
      <div className="min-h-screen flex flex-col bg-slate-950">
        {renderTopBar("POL", "Policy, Standards & Control Crosswalk")}
        <div className="flex-1"><PolicyCrosswalkWorkspace apiBase={API_BASE} /></div>
      </div>
    );
  }
  if (activeModuleKey === "aud") {
    return (
      <div className="min-h-screen flex flex-col bg-slate-950">
        {renderTopBar("AUD", "Audit & Evidence Management")}
        <div className="flex-1"><AuditWorkspace apiBase={API_BASE} /></div>
      </div>
    );
  }
  if (activeModuleKey === "bcdr") {
    return (
      <div className="min-h-screen flex flex-col bg-slate-950">
        {renderTopBar("BCDR", "Business Continuity & Disaster Recovery")}
        <div className="flex-1"><BcdrWorkspace apiBase={API_BASE} /></div>
      </div>
    );
  }
  if (activeModuleKey === "inc_ai") {
    return (
      <div className="min-h-screen flex flex-col bg-slate-950">
        {renderTopBar("INC/AI", "Security Incidents & AI Governance")}
        <div className="flex-1"><IncidentsAiWorkspace apiBase={API_BASE} /></div>
      </div>
    );
  }

  // Planned Module Scaffold View
  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      {renderTopBar(mod?.prefix || activeModuleKey?.toUpperCase() || "MOD", mod?.name || "Planned Module")}

      <main className="flex-1 flex items-center justify-center p-6">
        <div className="max-w-xl w-full rounded-2xl bg-slate-900 border border-slate-800 p-8 space-y-4">
          <div className="flex items-center justify-between">
            <span className="text-xs font-mono text-cyan-400">
              {mod?.layer || "Platform Module"}
            </span>
            <span className="text-xs px-2.5 py-0.5 rounded-full bg-slate-800 text-slate-300 border border-slate-700">
              Planned
            </span>
          </div>
          <h1 className="text-2xl font-bold text-white">
            {mod?.name || activeModuleKey}
          </h1>
          <p className="text-sm text-slate-400 leading-relaxed">
            {mod?.description ||
              "This module is registered in the 16-module platform catalog and ready for its build phase."}
          </p>
          <div className="pt-4 border-t border-slate-800 flex items-center gap-3">
            <button
              onClick={handleBackToHub}
              className="px-4 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white transition cursor-pointer"
            >
              Return to Module Launcher
            </button>
            <button
              onClick={handleOpenAdmin}
              className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200 transition cursor-pointer"
            >
              Inspect in Admin Panel
            </button>
          </div>
        </div>
      </main>
    </div>
  );
};

export default PlatformShell;
