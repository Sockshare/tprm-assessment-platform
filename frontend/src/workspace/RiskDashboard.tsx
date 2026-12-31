import { LEVELS, type Level, type Navigate, type RiskDashboardData } from './client';
import { MODULE_PREFIX } from './format';
import { BarList, DueBadge, Kpi, RiskBadge } from './ui';

export interface HeatCell { impact: Level; likelihood: string }

interface Props {
  data: RiskDashboardData;
  cell: HeatCell | null;
  sourceModule: string;
  framework: string;
  risk: string;
  onCell: (cell: HeatCell | null) => void;
  onModule: (key: string) => void;
  onFramework: (key: string) => void;
  onRisk: (key: string) => void;
  onNavigate: Navigate;
}

const heatLevel = (n: number) => (n === 0 ? 0 : n === 1 ? 1 : n < 5 ? 2 : n < 10 ? 3 : 4);

export default function RiskDashboard({ data, cell, sourceModule, framework, risk, onCell, onModule, onFramework, onRisk, onNavigate }: Props) {
  const severe = data.by_residual.Critical + data.by_residual.High;
  const overdue = data.expiring_exceptions.filter((e) => e.days_left < 0).length;
  const severeNote = (c: { Critical: number; High: number }) => `${c.Critical + c.High} High or Critical`;
  return (
    <>
      <div className="ws-kpis">
        <Kpi label="Open risks" value={data.open} hint={`${data.total} in register, ${data.closed} closed`} />
        <Kpi label="Residual Critical / High" value={`${data.by_residual.Critical} / ${data.by_residual.High}`} tone={severe ? 'critical' : 'low'} hint={`Inherent: ${data.by_inherent.Critical} / ${data.by_inherent.High}`} />
        <Kpi label="Fed by other modules" value={data.auto_ingested} hint="Synced and not closed" />
        <Kpi label="Accepted risks" value={data.accepted} hint={data.accepted_without_expiry ? `${data.accepted_without_expiry} without an expiry date` : 'All have an expiry date'} tone={data.accepted_without_expiry ? 'high' : undefined} />
        <Kpi label="Exceptions due in 90 days" value={data.expiring_exceptions.length} hint={`${overdue} already expired`} tone={overdue ? 'critical' : undefined} />
      </div>
      <div className="grid-2">
        <section className="card">
          <h3 className="card-title">Risk heatmap</h3>
          <div className="muted" style={{ marginBottom: '0.6rem' }}>Open risks by impact and likelihood, before controls. Select a cell to filter.</div>
          <table className="heatmap ws-heat">
            <thead><tr><th scope="col">Likelihood</th>{LEVELS.map((l) => <th key={l} scope="col">{l}</th>)}</tr></thead>
            <tbody>
              {['High', 'Medium', 'Low'].map((lk) => (
                <tr key={lk}>
                  <th scope="row">{lk}</th>
                  {data.heatmap.filter((h) => h.likelihood === lk).map((h) => {
                    const pressed = cell?.impact === h.impact && cell.likelihood === lk;
                    const label = `${h.count} open, ${h.impact} impact, ${lk} likelihood: inherent ${h.inherent}`;
                    return (
                      <td key={h.impact}><button type="button" className={`heat-cell heat-${heatLevel(h.count)}`} disabled={!h.count} aria-pressed={pressed} aria-label={label} title={label}
                        onClick={() => onCell(pressed ? null : { impact: h.impact, likelihood: lk })}>{h.count}</button></td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
          <div className="heat-legend muted"><span>Open risks</span>{['1', '2–4', '5–9', '10+'].map((l, i) => <span key={l}><span className={`swatch heat-${i + 1}`} /> {l}</span>)}</div>
        </section>
        <section className="card">
          <h3 className="card-title">Expiring exceptions</h3>
          <div className="muted" style={{ marginBottom: '0.6rem' }}>Overdue, or due within 90 days</div>
          <div className="ws-list">
            {data.expiring_exceptions.map((e) => (
              <button key={e.id} type="button" className="ws-list-item" onClick={() => onNavigate({ module: 'risk', recordType: 'risk', recordId: e.id })}>
                <span className="ws-grow"><span className="mono">{e.risk_code}</span> <span className="muted">{e.owner}</span><span className="ws-ellipsis">{e.title}</span></span>
                <RiskBadge level={e.residual_risk} /><DueBadge days={e.days_left} />
              </button>
            ))}
            {!data.expiring_exceptions.length && <div className="muted ws-empty">No exceptions expire in the next 90 days.</div>}
          </div>
        </section>
      </div>
      <div className="ws-grid-3">
        <section className="card"><h3 className="card-title">Open by residual severity</h3>
          <BarList empty="No open risks." selected={risk} onSelect={onRisk} bars={LEVELS.map((l) => ({ key: l, name: l, label: <RiskBadge level={l} />, value: data.by_residual[l] }))} /></section>
        <section className="card"><h3 className="card-title">Open by source module</h3>
          <BarList empty="No open risks." selected={sourceModule} onSelect={onModule} bars={data.by_module.map((m) => ({ key: m.module, name: MODULE_PREFIX[m.module] ?? m.module, label: MODULE_PREFIX[m.module] ?? m.module, value: m.total, note: severeNote(m) }))} /></section>
        <section className="card"><h3 className="card-title">Open by framework</h3>
          <BarList empty="No open risk is mapped to a framework." selected={framework} onSelect={onFramework} bars={data.by_framework.map((f) => ({ key: f.standard_id, name: f.name, label: f.name, value: f.total, note: severeNote(f) }))} /></section>
      </div>
    </>
  );
}
