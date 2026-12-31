import { Loader2, XCircle, CheckCircle2, AlertTriangle } from 'lucide-react';

export interface AssessmentJobState {
  job_id: string;
  status: 'queued' | 'running' | 'completed' | 'cancelled' | 'failed';
  total_controls: number;
  completed_controls: number;
  current_control: string;
  assessment_id: number | null;
  error: string | null;
}

interface Props {
  job: AssessmentJobState | null;
  onCancel: () => void;
  onDismiss: () => void;
}

export default function AsyncJobProgress({ job, onCancel, onDismiss }: Props) {
  if (!job) return null;

  const pct =
    job.total_controls > 0
      ? Math.min(100, Math.round((job.completed_controls / job.total_controls) * 100))
      : 0;

  const isRunning = job.status === 'queued' || job.status === 'running';

  return (
    <div
      className="card"
      style={{
        borderColor:
          job.status === 'failed'
            ? '#ef4444'
            : job.status === 'completed'
            ? '#22c55e'
            : '#3b82f6',
      }}
    >
      <div className="card-header" style={{ marginBottom: '0.6rem' }}>
        <div className="card-title">
          {isRunning && <Loader2 size={16} color="#3b82f6" />}
          {job.status === 'completed' && <CheckCircle2 size={16} color="#22c55e" />}
          {(job.status === 'failed' || job.status === 'cancelled') && (
            <AlertTriangle size={16} color="#f97316" />
          )}
          <span>
            {job.status === 'queued' && 'Queued Ollama Assessment...'}
            {job.status === 'running' &&
              `Evaluating ${job.completed_controls} of ${job.total_controls} controls (${pct}%)`}
            {job.status === 'completed' &&
              `Assessment Complete (${job.total_controls} controls evaluated)`}
            {job.status === 'cancelled' && 'Assessment Cancelled'}
            {job.status === 'failed' && 'Assessment Failed'}
          </span>
        </div>

        <div style={{ display: 'flex', gap: '0.5rem' }}>
          {isRunning ? (
            <button className="btn btn-sm" onClick={onCancel}>
              <XCircle size={14} /> Cancel
            </button>
          ) : (
            <button className="btn btn-sm" onClick={onDismiss}>
              Dismiss
            </button>
          )}
        </div>
      </div>

      <div
        style={{
          width: '100%',
          height: '8px',
          background: 'var(--bg-input)',
          borderRadius: '999px',
          overflow: 'hidden',
          marginBottom: '0.5rem',
        }}
      >
        <div
          style={{
            width: `${job.status === 'completed' ? 100 : pct}%`,
            height: '100%',
            background:
              job.status === 'failed'
                ? '#ef4444'
                : job.status === 'completed'
                ? '#22c55e'
                : '#3b82f6',
            transition: 'width 0.3s ease',
          }}
        />
      </div>

      <div className="mono muted">
        {job.error ? `Error: ${job.error}` : job.current_control}
      </div>
    </div>
  );
}
