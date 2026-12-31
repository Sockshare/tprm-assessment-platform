import { useState } from 'react';
import { errorText, ws, type Framework, type MappingInput, type Options, type TypeSchema } from './client';
import { blankValues, lower, toPayload } from './format';
import { FormFields, MappingPicker, PendingMappings } from './RecordForm';

export default function CreateRecord({ schema, parentId, options, frameworks, onCreated, onCancel }: {
  schema: TypeSchema; parentId?: number; options: Options | null; frameworks: Framework[]; onCreated: (id: number) => void; onCancel?: () => void;
}) {
  const fields = schema.fields.filter((f) => f.create);
  const [values, setValues] = useState(() => blankValues(fields));
  const [mappings, setMappings] = useState<MappingInput[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const path = schema.create_path.replace('{parent}', String(parentId ?? ''));
      const row = await ws.create(path, { ...toPayload(fields, values), compliance_mappings: mappings });
      setValues(blankValues(fields));
      setMappings([]);
      onCreated(row.id);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={submit}>
      {error && <div className="alert-banner" role="alert">{error}</div>}
      <div className="ws-form">
        <FormFields fields={fields} values={values} options={options} onChange={setValues} />
        <div className="ws-wide">
          <div className="muted" style={{ marginBottom: '0.3rem' }}>Compliance scope</div>
          <MappingPicker frameworks={frameworks}
            onAdd={(m) => setMappings((prev) => (prev.some((p) => p.standard_id === m.standard_id && p.control_ref === m.control_ref) ? prev : [...prev, m]))} />
          <PendingMappings items={mappings} frameworks={frameworks} onRemove={(i) => setMappings((prev) => prev.filter((_, n) => n !== i))} />
        </div>
      </div>
      <div className="ws-inline" style={{ marginTop: '1rem' }}>
        <button type="submit" className="btn btn-primary" disabled={saving}>{saving ? 'Saving…' : `Create ${lower(schema.label)}`}</button>
        {onCancel && <button type="button" className="btn" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}
