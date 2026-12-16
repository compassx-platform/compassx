import { Fragment, useEffect, useState } from 'react';
import { useScopedNavigate } from '@/lib/appNavigation';
import { searchVoiceTraces, type VoiceTurnRecord } from './voiceApi';

const OUTCOMES = ['', 'navigated', 'opened', 'asked', 'refused', 'failed', 'completed'];
const MODEL_STATUSES = ['', 'skipped', 'calling', 'ok', 'failed'];

function when(value: string): string {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

export default function VoiceTracesPage() {
  const goScoped = useScopedNavigate();
  const [q, setQ] = useState('');
  const [outcome, setOutcome] = useState('');
  const [modelStatus, setModelStatus] = useState('');
  const [model, setModel] = useState('');
  const [models, setModels] = useState<string[]>([]);
  const [turns, setTurns] = useState<VoiceTurnRecord[]>([]);
  const [openId, setOpenId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    const handle = window.setTimeout(() => {
      setLoading(true);
      searchVoiceTraces({
        q: q.trim(),
        outcome,
        model_status: modelStatus,
        model,
      })
        .then((result) => {
          setTurns(result.turns);
          setModels(result.models);
          setError('');
        })
        .catch(() => setError('Voice traces could not be loaded.'))
        .finally(() => setLoading(false));
    }, 200);
    return () => window.clearTimeout(handle);
  }, [q, outcome, modelStatus, model]);

  return (
    <div style={{ padding: '20px 24px', display: 'flex', flexDirection: 'column', gap: 16 }}>
      <nav className="dbx-header-breadcrumbs" aria-label="Breadcrumb" style={{ margin: 0 }}>
        <button type="button" className="dbx-breadcrumb-item" onClick={() => goScoped('/settings')}>
          Workspace settings
        </button>
        <span className="dbx-breadcrumb-sep">/</span>
        <span className="dbx-breadcrumb-current">Voice traces</span>
      </nav>
      <div>
        <h1 style={{ margin: 0, fontSize: '1.25rem' }}>Voice traces</h1>
        <p style={{ margin: '6px 0 0', color: 'var(--color-text-muted)' }}>
          Every voice turn in this workspace for you. Filter by what you said, the outcome, or the model.
        </p>
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
        <input
          aria-label="Search utterances"
          value={q}
          placeholder="Search what you said"
          onChange={(event) => setQ(event.target.value)}
          style={fieldStyle}
        />
        <select aria-label="Outcome" value={outcome} onChange={(event) => setOutcome(event.target.value)} style={fieldStyle}>
          {OUTCOMES.map((item) => (
            <option key={item || 'all-outcomes'} value={item}>{item || 'All outcomes'}</option>
          ))}
        </select>
        <select aria-label="Model status" value={modelStatus} onChange={(event) => setModelStatus(event.target.value)} style={fieldStyle}>
          {MODEL_STATUSES.map((item) => (
            <option key={item || 'all-statuses'} value={item}>{item || 'All model statuses'}</option>
          ))}
        </select>
        <select aria-label="Model" value={model} onChange={(event) => setModel(event.target.value)} style={fieldStyle}>
          <option value="">All models</option>
          {models.map((item) => (
            <option key={item} value={item}>{item}</option>
          ))}
        </select>
      </div>
      {error && <div role="alert" style={{ color: '#b42318' }}>{error}</div>}
      {loading && <div style={{ color: 'var(--color-text-muted)' }}>Loading traces…</div>}
      {!loading && !error && turns.length === 0 && (
        <div style={{ color: 'var(--color-text-muted)' }}>No traces match these filters.</div>
      )}
      {!loading && turns.length > 0 && (
        <div style={{ overflowX: 'auto', border: '1px solid var(--color-border)', borderRadius: 12 }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.88rem' }}>
            <thead>
              <tr style={{ textAlign: 'left', color: 'var(--color-text-muted)' }}>
                <th style={cellStyle}>When</th>
                <th style={cellStyle}>Utterance</th>
                <th style={cellStyle}>Outcome</th>
                <th style={cellStyle}>Model</th>
                <th style={cellStyle}>Model status</th>
              </tr>
            </thead>
            <tbody>
              {turns.map((turn) => (
                <Fragment key={turn.id}>
                  <tr
                    onClick={() => setOpenId((current) => (current === turn.id ? null : turn.id))}
                    style={{ cursor: 'pointer', background: openId === turn.id ? 'var(--color-surface, transparent)' : 'transparent' }}
                  >
                    <td style={cellStyle}>{when(turn.created_at)}</td>
                    <td style={cellStyle}>{turn.utterance}</td>
                    <td style={cellStyle}>{turn.outcome}</td>
                    <td style={cellStyle}>{turn.model || '—'}</td>
                    <td style={{ ...cellStyle, color: turn.model_status === 'failed' ? '#b42318' : undefined }}>{turn.model_status}</td>
                  </tr>
                  {openId === turn.id && (
                    <tr>
                      <td colSpan={5} style={{ ...cellStyle, background: 'var(--color-surface, transparent)' }}>
                        <div style={{ marginBottom: 6, color: 'var(--color-text-muted)' }}>
                          {turn.model_host ? `Host ${turn.model_host}` : 'No model host'}{turn.route ? ` · ${turn.route}` : ''}
                        </div>
                        {turn.steps.length === 0 && <div>No steps were stored.</div>}
                        <ul style={{ margin: 0, paddingLeft: 18 }}>
                          {turn.steps.map((step, index) => (
                            <li key={`${turn.id}-${index}`} style={{ color: step.status === 'failed' ? '#b42318' : undefined }}>
                              {step.model ? `${step.model} · ` : ''}{step.status}. {step.detail}
                            </li>
                          ))}
                        </ul>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

const fieldStyle = {
  height: 36,
  border: '1px solid var(--color-border)',
  borderRadius: 8,
  padding: '0 10px',
  background: 'var(--color-bg)',
  color: 'var(--color-text)',
};

const cellStyle = {
  padding: '10px 12px',
  borderTop: '1px solid var(--color-border)',
  verticalAlign: 'top' as const,
};
