import React, { useEffect, useState } from 'react';
import { agentRuntimeApi, type RuntimeAppView } from '@/modules/agents/agentRuntimeApi';

interface AgentRuntimeAppPanelProps {
  sessionId: string;
  onContinue: (finding: string) => void;
  continuing?: boolean;
}

export function AgentRuntimeAppPanel({ sessionId, onContinue, continuing = false }: AgentRuntimeAppPanelProps) {
  const [view, setView] = useState<RuntimeAppView | null>(null);
  const [error, setError] = useState('');
  const [command, setCommand] = useState('');
  const [output, setOutput] = useState('');
  const [busy, setBusy] = useState(false);

  const load = () => {
    setError('');
    agentRuntimeApi.appView(sessionId).then(setView).catch((err) => {
      setError(err?.response?.data?.detail || err?.message || 'The container status is unavailable.');
    });
  };

  useEffect(() => {
    load();
  }, [sessionId]);

  const run = async () => {
    const text = command.trim();
    if (!text || busy) return;
    setBusy(true);
    setOutput('');
    try {
      const result = await agentRuntimeApi.execApp(sessionId, text);
      setOutput(`exit ${result.exit_code}\n${result.output || ''}`);
      load();
    } catch (err: any) {
      setOutput(err?.response?.data?.detail || err?.message || 'The command failed.');
    } finally {
      setBusy(false);
    }
  };

  const restart = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const result = await agentRuntimeApi.restartApp(sessionId);
      setOutput(result.message);
      load();
    } catch (err: any) {
      setOutput(err?.response?.data?.detail || err?.message || 'Restart failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <section style={{ borderBottom: '1px solid #e4e4e7', background: '#f8fafc', padding: '10px 14px', display: 'flex', flexDirection: 'column', gap: 8, maxHeight: 280, overflow: 'auto' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
        <strong style={{ fontSize: 13, color: '#0f172a' }}>{view ? `${view.name} container` : 'Container'}</strong>
        <span style={{ fontSize: 12, color: '#64748b' }}>{view?.status || '…'}{view?.phase ? ` · ${view.phase}` : ''}</span>
        <span style={{ flex: 1 }} />
        <button type="button" onClick={load} style={quietButton}>Refresh</button>
        <button type="button" onClick={restart} disabled={busy} style={quietButton}>Restart</button>
        <button type="button" onClick={() => onContinue(output || (view?.logs || []).slice(-8).join('\n'))} disabled={continuing} style={quietButton}>
          Continue in a sandbox
        </button>
      </div>
      {error && <div style={{ fontSize: 12, color: '#b91c1c' }}>{error}</div>}
      {view?.message && <div style={{ fontSize: 12, color: '#475569' }}>{view.message}</div>}
      <pre style={logStyle}>{(view?.logs || []).join('\n') || 'No logs yet.'}</pre>
      {!!view?.env?.length && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
          {view.env.map((item) => (
            <span key={item.name} style={{ fontSize: 11, color: '#334155', background: '#e2e8f0', borderRadius: 6, padding: '2px 6px' }}>
              {item.name}={item.value}
            </span>
          ))}
        </div>
      )}
      <form onSubmit={(event) => { event.preventDefault(); void run(); }} style={{ display: 'flex', gap: 8 }}>
        <input
          value={command}
          aria-label="Command in the app container"
          placeholder="Command in this container"
          onChange={(event) => setCommand(event.target.value)}
          style={{ flex: 1, border: '1px solid #e4e4e7', borderRadius: 8, padding: '6px 8px', fontSize: 13 }}
        />
        <button type="submit" disabled={busy || !command.trim()} style={quietButton}>Run</button>
      </form>
      {output && <pre style={logStyle}>{output}</pre>}
    </section>
  );
}

const quietButton: React.CSSProperties = {
  border: '1px solid #e4e4e7',
  background: '#ffffff',
  color: '#334155',
  borderRadius: 8,
  padding: '4px 8px',
  fontSize: 12,
  cursor: 'pointer',
};

const logStyle: React.CSSProperties = {
  margin: 0,
  maxHeight: 96,
  overflow: 'auto',
  background: '#0f172a',
  color: '#e2e8f0',
  borderRadius: 8,
  padding: 8,
  fontSize: 11,
  lineHeight: 1.45,
  whiteSpace: 'pre-wrap',
};
