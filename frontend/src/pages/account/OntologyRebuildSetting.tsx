import { useEffect, useState } from 'react';
import { useAccountSettings, useUpdateAccountSettings } from '@/lib/accountSettingsApi';

export default function OntologyRebuildSetting() {
  const { data } = useAccountSettings();
  const update = useUpdateAccountSettings();
  const stored = data?.settings?.ontology?.rebuild_interval_minutes;
  const [minutes, setMinutes] = useState('60');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (typeof stored === 'number') setMinutes(String(stored));
  }, [stored]);

  const save = () => {
    const value = Number(minutes);
    if (!Number.isInteger(value) || value < 15 || value > 1440) {
      setError('Enter a whole number from 15 to 1440.');
      return;
    }
    setError(null);
    update.mutate(
      { ontology: { rebuild_interval_minutes: value } },
      {
        onError: (err: any) => {
          setError(err?.response?.data?.detail || 'Could not save the interval.');
        },
      },
    );
  };

  return (
    <div className="ws-section">
      <h2 className="ws-section-header">Ontology</h2>
      <div style={{ fontSize: '0.85rem', color: 'var(--color-text-muted)', marginTop: 4, marginBottom: 12 }}>
        How often learned snippets are rebuilt from tables, queries, dashboards, and notebooks.
      </div>
      <label style={{ display: 'block', fontSize: '0.85rem', marginBottom: 6 }}>
        Ontology rebuild interval (minutes)
      </label>
      <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
        <input
          type="number"
          min={15}
          max={1440}
          step={1}
          value={minutes}
          onChange={(event) => setMinutes(event.target.value)}
          style={{ width: 120, height: 32, padding: '0 8px' }}
        />
        <button type="button" onClick={save} disabled={update.isPending}>
          {update.isPending ? 'Saving…' : 'Save'}
        </button>
      </div>
      {error && <div style={{ color: 'var(--color-danger, #ef4444)', marginTop: 8, fontSize: '0.85rem' }}>{error}</div>}
    </div>
  );
}
