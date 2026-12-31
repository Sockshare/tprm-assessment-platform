import { useEffect, useState } from 'react';
import { Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts';
import { Grid3x3, PieChart as PieIcon } from 'lucide-react';
import { api } from './api';
import type { Finding, Vendor } from './types';

const SEVERITIES = ['Critical', 'High', 'Medium', 'Low'] as const;
const TIERS = ['Tier 1 - Critical', 'Tier 2 - High', 'Tier 3 - Medium', 'Tier 4 - Low'];

// Segment order is chosen so neighbouring colours stay distinguishable with colour-vision deficiency.
const POSTURE = [
  { key: 'met', name: 'Met', fill: 'var(--viz-met)' },
  { key: 'accepted', name: 'Risk Accepted', fill: 'var(--viz-accepted)' },
  { key: 'partial', name: 'Partial', fill: 'var(--viz-partial)' },
  { key: 'gap', name: 'Gap', fill: 'var(--viz-gap)' },
] as const;

type PostureCounts = Record<(typeof POSTURE)[number]['key'] | 'notApplicable', number>;

function countPosture(findings: Finding[]): PostureCounts {
  const counts: PostureCounts = { met: 0, accepted: 0, partial: 0, gap: 0, notApplicable: 0 };
  for (const f of findings) {
    if (f.final_verdict === 'N/A') counts.notApplicable += 1;
    else if (f.final_verdict === 'Met') counts.met += 1;
    else if (f.exception_approved) counts.accepted += 1;
    else if (f.final_verdict === 'Partial') counts.partial += 1;
    else counts.gap += 1;
  }
  return counts;
}

async function loadLatestFindings(vendorIds: number[]): Promise<Finding[]> {
  const perVendor = await Promise.all(vendorIds.map(async (id) => {
    const latest = (await api.getVendorDetail(id)).assessments[0];
    return latest ? (await api.getAssessmentDetail(latest.id)).findings : [];
  }));
  return perVendor.flat();
}

interface Props {
  vendors: Vendor[];
  /** The register with no severity filter applied, so the matrix never shrinks as the user filters. */
  register: Finding[];
  tierFilter: string;
  severityFilter: string;
  onSelectCell: (tier: string, severity: string) => void;
}

export default function ExecutiveCharts({ vendors, register, tierFilter, severityFilter, onSelectCell }: Props) {
  return (
    <div className="grid-2">
      <PostureDonut vendors={vendors} />
      <RiskMatrix vendors={vendors} register={register} tierFilter={tierFilter} severityFilter={severityFilter} onSelectCell={onSelectCell} />
    </div>
  );
}

function PostureDonut({ vendors }: { vendors: Vendor[] }) {
  const [counts, setCounts] = useState<PostureCounts | null>(null);
  const [error, setError] = useState<string | null>(null);

  const assessed = vendors.filter((v) => v.latest_score != null);
  const score = assessed.length
    ? Math.round(assessed.reduce((sum, v) => sum + Number(v.latest_score), 0) / assessed.length)
    : null;

  // Refetch only when an assessment outcome changes, not on every dashboard refresh or filter click.
  const signature = JSON.stringify(assessed.map((v) => [v.id, v.latest_score, v.open_gaps, v.latest_residual_risk]));

  useEffect(() => {
    let current = true;
    const ids = (JSON.parse(signature) as [number][]).map(([id]) => id);
    loadLatestFindings(ids)
      .then((findings) => { if (current) { setCounts(countPosture(findings)); setError(null); } })
      .catch((e: unknown) => { if (current) setError(e instanceof Error ? e.message : String(e)); });
    return () => { current = false; };
  }, [signature]);

  const segments = POSTURE.map((p) => ({ ...p, value: counts?.[p.key] ?? 0 }));
  const total = segments.reduce((sum, s) => sum + s.value, 0);

  return (
    <section className="card">
      <div className="card-header">
        <div>
          <h3 className="card-title"><PieIcon size={16} color="var(--accent)" /> Compliance Posture & Findings</h3>
          <div className="muted">Latest assessment per vendor • {assessed.length} of {vendors.length} vendors assessed</div>
        </div>
      </div>
      {error ? <div className="alert-banner">Could not load findings: {error}</div>
        : !counts ? <div className="muted chart-placeholder">Loading findings…</div>
        : total === 0 ? <div className="muted chart-placeholder">No assessed controls yet. Run an assessment to see posture.</div>
        : (
          <div className="donut-layout">
            <div className="donut">
              <div className="donut-center">
                <div className="donut-score">{score}%</div>
                <div className="muted">Avg. score</div>
              </div>
              <ResponsiveContainer width="100%" height="100%">
                <PieChart accessibilityLayer={false}>
                  <Pie
                    data={segments.filter((s) => s.value > 0)}
                    dataKey="value"
                    nameKey="name"
                    innerRadius="70%"
                    outerRadius="96%"
                    startAngle={90}
                    endAngle={-270}
                    stroke="var(--bg-panel)"
                    strokeWidth={2}
                    isAnimationActive={false}
                  />
                  <Tooltip
                    formatter={(value, name) => [`${value} (${Math.round((Number(value) / total) * 100)}%)`, name]}
                    contentStyle={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-strong)', borderRadius: 8, fontSize: '0.8rem' }}
                    itemStyle={{ color: 'var(--text-main)' }}
                    wrapperStyle={{ zIndex: 2 }}
                  />
                </PieChart>
              </ResponsiveContainer>
            </div>
            <table className="donut-legend">
              <thead><tr><th>Status</th><th>Controls</th><th>Share</th></tr></thead>
              <tbody>
                {segments.map((s) => (
                  <tr key={s.key}>
                    <td><span className="swatch" style={{ background: s.fill }} /> {s.name}</td>
                    <td>{s.value}</td>
                    <td>{Math.round((s.value / total) * 100)}%</td>
                  </tr>
                ))}
              </tbody>
              {counts.notApplicable > 0 && <caption className="muted">{counts.notApplicable} not applicable, excluded</caption>}
            </table>
          </div>
        )}
    </section>
  );
}

const heatLevel = (count: number) => (count === 0 ? 0 : count === 1 ? 1 : count < 5 ? 2 : count < 10 ? 3 : 4);

function RiskMatrix({ vendors, register, tierFilter, severityFilter, onSelectCell }: Props) {
  const tierByVendor = new Map(vendors.map((v) => [v.id, v.inherent_risk_tier]));
  const open = register.filter((f) => !f.exception_approved);
  // Any tier label outside the standard four still gets a row, so no open risk is hidden.
  const extraTiers = [...new Set(open.map((f) => tierByVendor.get(f.vendor_id ?? -1)))]
    .filter((t): t is string => !!t && !TIERS.includes(t));

  return (
    <section className="card">
      <div className="card-header">
        <div>
          <h3 className="card-title"><Grid3x3 size={16} color="var(--accent)" /> Inherent Tier vs. Open Severity</h3>
          <div className="muted">Open findings, excluding accepted risks • Select a cell to filter the register</div>
        </div>
      </div>
      <table className="heatmap">
        <thead><tr><th scope="col">Inherent tier</th>{SEVERITIES.map((s) => <th scope="col" key={s}>{s}</th>)}</tr></thead>
        <tbody>
          {[...TIERS, ...extraTiers].map((tier) => (
            <tr key={tier}>
              <th scope="row">{tier}</th>
              {SEVERITIES.map((severity) => {
                const hits = open.filter((f) => f.severity === severity && tierByVendor.get(f.vendor_id ?? -1) === tier);
                const names = [...new Set(hits.map((f) => f.vendor_name))].join(', ');
                const label = `${hits.length} open ${severity} finding${hits.length === 1 ? '' : 's'}, ${tier}${names ? `: ${names}` : ''}`;
                return (
                  <td key={severity}>
                    <button
                      type="button"
                      className={`heat-cell heat-${heatLevel(hits.length)}`}
                      disabled={hits.length === 0}
                      aria-pressed={tierFilter === tier && (!severityFilter || severityFilter === severity)}
                      aria-label={label}
                      title={label}
                      onClick={() => onSelectCell(tier, severity)}
                    >
                      {hits.length}
                    </button>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="heat-legend muted">
        <span>Open findings</span>
        {['1', '2–4', '5–9', '10+'].map((label, i) => <span key={label}><span className={`swatch heat-${i + 1}`} /> {label}</span>)}
      </div>
    </section>
  );
}
