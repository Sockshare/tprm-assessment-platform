import type { ReactNode } from "react";
import { LEVELS, type Navigate, type Posture } from "./workspace/client";
import { formatBytes } from "./workspace/format";
import { BarList, DeadlineList, RiskBadge } from "./workspace/ui";
import "./workspace/workspace.css";

const LEDGER_TONE: Record<string, string> = { VERIFIED: "text-emerald-400", NO_ENTRIES: "text-slate-400" };

function Card({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section className="p-4 rounded-xl bg-slate-900 border border-slate-800 min-w-0 text-slate-100">
      <h3 className="text-sm font-semibold text-white">{title}</h3>
      {note && <p className="text-xs text-slate-400 mb-2">{note}</p>}
      {children}
    </section>
  );
}

export default function PostureSummary({ posture, onNavigate }: { posture: Posture; onNavigate: Navigate }) {
  const { open_risks: risks, radar, storage, ledgers } = posture;
  const gapTotal = posture.framework_gaps.reduce((sum, f) => sum + f.gaps, 0);
  const tiles: [string, ReactNode, string][] = [
    ["Open Risks", risks.total, `${risks.Critical + risks.High} High or Critical, ${posture.accepted_risks} accepted`],
    ["90-Day Radar", radar.total, `${radar.overdue} already overdue`],
    ["Framework Controls With Gaps", gapTotal, `Across ${posture.framework_gaps.length} frameworks`],
    ["Evidence Vault", formatBytes(storage.vault_bytes), `${storage.vault_files} files, ${storage.evidence_records} evidence records`],
    ["Database", formatBytes(storage.db_bytes), posture.latest_backup ? `Backup ${posture.latest_backup}` : "No in-app backup yet"],
  ];
  return (
    <div className="max-w-7xl w-full mx-auto px-4 py-6 space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-lg font-bold text-white">Enterprise Posture Summary</h2>
        <div className="text-xs text-slate-400">
          Platform ledger <strong className={LEDGER_TONE[ledgers.platform.status] ?? "text-amber-400"}>{ledgers.platform.status.replace("_", " ")}</strong>
          {" "}({ledgers.platform.entries} entries) | TPRA ledger{" "}
          <strong className={LEDGER_TONE[ledgers.tpra.status] ?? "text-amber-400"}>{ledgers.tpra.status.replace("_", " ")}</strong>
        </div>
      </div>
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        {tiles.map(([label, value, note]) => (
          <div key={label} className="p-4 rounded-xl bg-slate-900 border border-slate-800">
            <div className="text-xs text-slate-400">{label}</div>
            <div className="text-2xl font-bold text-white mt-1">{value}</div>
            <div className="text-xs text-slate-400 mt-1 break-words">{note}</div>
          </div>
        ))}
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card title="Open risks by severity" note="Residual rating, all modules">
          <BarList empty="No open risks." bars={LEVELS.map((l) => ({ key: l, name: l, label: <RiskBadge level={l} />, value: risks[l] }))} />
          <button type="button" className="ws-source" onClick={() => onNavigate({ module: "risk" })}>Open the risk register</button>
        </Card>
        <Card title="Gaps by framework" note="Distinct controls with an open risk, failed test or TPRA gap">
          <BarList empty="No framework gaps." bars={posture.framework_gaps.map((f) => ({ key: f.standard_id, name: f.name, label: f.name, value: f.gaps }))} />
        </Card>
        <Card title="90-day radar" note={radar.total > radar.items.length ? `First ${radar.items.length} of ${radar.total}` : "Overdue or due soon"}>
          <DeadlineList showModule items={radar.items} empty="Nothing overdue or due soon."
            onOpen={(d) => onNavigate(d.module === "tpra" ? { module: "tpra", vendorId: d.record_id } : { module: d.module, recordType: d.record_type, recordId: d.record_id })} />
        </Card>
      </div>
    </div>
  );
}
