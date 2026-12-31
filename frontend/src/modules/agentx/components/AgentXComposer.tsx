import { useLayoutEffect, useRef } from 'react';
import { ArrowRight, Loader2 } from 'lucide-react';
import type { AgentXModel } from '../lib/agentxTypes';

interface AgentXComposerProps {
  input: string;
  onInputChange: (value: string) => void;
  onSend: () => void;
  disabled?: boolean;
  sending?: boolean;
  models: AgentXModel[];
  selectedModelId: number | null;
  onSelectModel: (modelId: number) => void;
  modelsLoading?: boolean;
  modelsError?: string | null;
}

export default function AgentXComposer({
  input,
  onInputChange,
  onSend,
  disabled = false,
  sending = false,
  models,
  selectedModelId,
  onSelectModel,
  modelsLoading = false,
  modelsError = null,
}: AgentXComposerProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const canSend = Boolean(input.trim()) && !disabled && !sending && selectedModelId != null;

  useLayoutEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) return;
    textarea.style.height = 'auto';
    const nextHeight = Math.min(textarea.scrollHeight, 160);
    textarea.style.height = `${nextHeight}px`;
    textarea.style.overflowY = textarea.scrollHeight > 160 ? 'auto' : 'hidden';
  }, [input]);

  return (
    <div
      style={{
        padding: '0 1.5rem 1rem',
        width: '100%',
        display: 'flex',
        justifyContent: 'center',
        flexShrink: 0,
        boxSizing: 'border-box',
      }}
    >
      <div
        style={{
          width: '100%',
          maxWidth: 780,
          display: 'flex',
          flexDirection: 'column',
          background: 'var(--color-surface)',
          border: '1px solid var(--color-border)',
          borderRadius: 16,
          overflow: 'hidden',
          boxShadow: 'var(--shadow-sm)',
        }}
      >
        <div style={{ display: 'flex', flexDirection: 'column', padding: '10px 14px', gap: 8 }}>
          <textarea
            ref={textareaRef}
            className="form-input"
            style={{
              width: '100%',
              border: 'none',
              outline: 'none',
              boxShadow: 'none',
              resize: 'none',
              minHeight: 36,
              maxHeight: 160,
              fontSize: '0.88rem',
              lineHeight: 1.5,
              background: 'transparent',
              padding: '2px 0',
            }}
            rows={1}
            placeholder="Message AgentX… (Enter to send, Shift+Enter for newline)"
            value={input}
            disabled={disabled || sending}
            onChange={(event) => onInputChange(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey) {
                event.preventDefault();
                if (canSend) onSend();
              }
            }}
          />
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 10,
              paddingTop: 4,
              borderTop: '1px solid var(--color-border)',
            }}
          >
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
              <span style={{ fontSize: '0.74rem', color: 'var(--color-text-muted)', fontWeight: 600 }}>
                Model
              </span>
              <select
                className="form-input"
                value={selectedModelId ?? ''}
                disabled={disabled || sending || modelsLoading || models.length === 0}
                onChange={(event) => {
                  const next = Number(event.target.value);
                  if (Number.isInteger(next)) onSelectModel(next);
                }}
                title="AI Gateway model"
                style={{ width: 'auto', minWidth: 160, maxWidth: 280, padding: '0.25rem 0.5rem' }}
              >
                {(selectedModelId == null || models.length === 0) && (
                  <option value="">
                    {modelsLoading ? 'Loading models…' : models.length === 0 ? 'No gateway models' : 'Select a model'}
                  </option>
                )}
                {models.map((model) => (
                  <option key={model.id} value={model.id}>
                    {model.name}
                    {model.is_default ? ' (default)' : ''}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              className="btn-primary"
              onClick={onSend}
              disabled={!canSend}
              title="Send"
              aria-label="Send"
              style={{ padding: '0.35rem 0.75rem' }}
            >
              {sending ? <Loader2 size={14} className="spin" /> : <ArrowRight size={15} />}
              Send
            </button>
          </div>
          {modelsError && (
            <div style={{ color: 'var(--color-danger)', fontSize: '0.75rem' }}>{modelsError}</div>
          )}
        </div>
      </div>
    </div>
  );
}
