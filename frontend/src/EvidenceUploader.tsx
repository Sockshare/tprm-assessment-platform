import { useRef, useState } from 'react';
import { Upload, FileCheck2, Loader2 } from 'lucide-react';

export interface ParsedEvidence {
  filename: string;
  doc_type: string;
  sha256_hash: string;
  char_count: number;
  content_text: string;
}

interface Props {
  onParsed: (data: ParsedEvidence) => void;
}

export default function EvidenceUploader({ onParsed }: Props) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [uploaded, setUploaded] = useState<ParsedEvidence[]>([]);

  const handleFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setErr(null);
    setUploading(true);
    try {
      for (const file of Array.from(files)) {
        const fd = new FormData();
        fd.append('file', file);
        const res = await fetch('/api/evidence/parse', {
          method: 'POST',
          body: fd,
        });
        if (!res.ok) {
          const msg = await res.text();
          throw new Error(msg || `Failed to parse ${file.name}`);
        }
        const data: ParsedEvidence = await res.json();
        setUploaded((prev) => [...prev, data]);
        onParsed(data);
      }
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setUploading(false);
      if (inputRef.current) inputRef.current.value = '';
    }
  };

  return (
    <div style={{ marginBottom: '0.9rem' }}>
      <div
        onClick={() => inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          handleFiles(e.dataTransfer.files);
        }}
        style={{
          border: `1px dashed ${dragging ? '#3b82f6' : 'var(--border-strong)'}`,
          background: dragging ? 'rgba(59, 130, 246, 0.1)' : 'var(--bg-input)',
          borderRadius: '8px',
          padding: '1rem',
          textAlign: 'center',
          cursor: 'pointer',
          transition: 'all 0.15s ease',
        }}
      >
        <input
          ref={inputRef}
          type="file"
          multiple
          accept=".pdf,.docx,.xlsx,.csv,.txt,.md"
          style={{ display: 'none' }}
          onChange={(e) => handleFiles(e.target.files)}
        />
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '0.5rem', fontWeight: 500 }}>
          {uploading ? <Loader2 size={16} /> : <Upload size={16} color="#3b82f6" />}
          <span>
            {uploading
              ? 'Extracting text & computing SHA-256...'
              : 'Drop SOC 2 PDF, SIG/CAIQ Excel (.xlsx), DPA (.docx), or click to browse'}
          </span>
        </div>
        <div className="muted" style={{ marginTop: '0.25rem' }}>
          Supports multiple files — extracted text is automatically appended to the assessment packet below.
        </div>
      </div>

      {err && <div className="alert-banner" style={{ marginTop: '0.6rem', marginBottom: 0 }}>{err}</div>}

      {uploaded.length > 0 && (
        <div className="chip-group" style={{ marginTop: '0.6rem' }}>
          {uploaded.map((u, i) => (
            <span key={`${u.sha256_hash}-${i}`} className="badge badge-low" style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}>
              <FileCheck2 size={12} />
              {u.filename} ({u.doc_type} • {(u.char_count / 1000).toFixed(1)}k chars • SHA-256: {u.sha256_hash.slice(0, 10)}…)
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
