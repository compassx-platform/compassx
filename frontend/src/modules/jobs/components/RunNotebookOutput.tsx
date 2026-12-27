import { useMemo } from 'react';
import ReactCodeMirror from '@uiw/react-codemirror';
import { python } from '@codemirror/lang-python';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import CellOutput from '@/modules/notebooks/components/Cell/CellOutput';
import { deserialize } from '@/modules/notebooks/lib/nbformat';
import type { Cell } from '@/modules/notebooks/store/notebookStore';
import type { TaskRunOutput } from '../lib/jobsApi';

interface Props {
  output: TaskRunOutput | undefined;
  loading: boolean;
  error: string | null;
}

function ReadOnlyCodeCell({ cell }: { cell: Cell }) {
  return (
    <div className="notebook-cell">
      <div className="notebook-cell-toolbar">
        <div className="notebook-cell-toolbar-left">
          <span className="notebook-cell-exec-count-chip">
            [{cell.executionCount ?? ' '}]
          </span>
          <span style={{ fontSize: '0.72rem', color: 'var(--color-text-muted)' }}>Python</span>
        </div>
      </div>
      <div className="notebook-cell-body">
        <div className="notebook-editor-container">
          <div className="notebook-cell-editor">
            <ReactCodeMirror
              value={cell.source}
              extensions={[python()]}
              readOnly
              editable={false}
              basicSetup={{
                lineNumbers: true,
                foldGutter: false,
                highlightActiveLine: false,
                highlightActiveLineGutter: false,
              }}
            />
          </div>
        </div>
        <CellOutput outputs={cell.outputs} />
      </div>
    </div>
  );
}

function ReadOnlyMarkdownCell({ cell }: { cell: Cell }) {
  return (
    <div className="notebook-cell notebook-cell-markdown">
      <div className="notebook-cell-body">
        <div className="notebook-markdown-preview">
          {cell.source ? (
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{cell.source}</ReactMarkdown>
          ) : (
            <em className="notebook-markdown-placeholder">Empty markdown cell</em>
          )}
        </div>
      </div>
    </div>
  );
}

export default function RunNotebookOutput({ output, loading, error }: Props) {
  const parsed = useMemo(() => {
    if (!output?.notebook?.cells?.length) return { cells: [] as Cell[], parseError: null as string | null };
    try {
      return {
        cells: deserialize(output.notebook as unknown as Parameters<typeof deserialize>[0]),
        parseError: null as string | null,
      };
    } catch {
      return { cells: [] as Cell[], parseError: 'Notebook output could not be parsed.' };
    }
  }, [output]);
  const cells = parsed.cells;

  if (loading) {
    return <div style={{ padding: '1.25rem', color: 'var(--color-text-muted)' }}>Loading notebook output…</div>;
  }

  if (error && !output) {
    return <div style={{ padding: '1.25rem', color: 'var(--color-danger)' }}>{error}</div>;
  }

  if (!output) {
    return (
      <div style={{ padding: '1.25rem', color: 'var(--color-text-muted)' }}>
        Select a task to view this run’s notebook output.
      </div>
    );
  }

  return (
    <div className="notebook-container">
      <div className="notebook-scroll-area">
        <div className="notebook-cells">
          {output.error && (
            <pre style={{
              whiteSpace: 'pre-wrap',
              background: 'rgba(220,38,38,0.08)',
              color: 'var(--color-danger)',
              padding: '0.75rem',
              borderRadius: 6,
              fontSize: '0.78rem',
              marginBottom: 12,
            }}>
              {output.error}
            </pre>
          )}

          {error && (
            <div style={{ color: 'var(--color-danger)', fontSize: '0.8rem', marginBottom: 12 }}>{error}</div>
          )}

          {parsed.parseError && (
            <div style={{ color: 'var(--color-danger)', fontSize: '0.875rem' }}>{parsed.parseError}</div>
          )}

          {cells.length === 0 && !parsed.parseError ? (
            <div style={{ color: 'var(--color-text-muted)', fontSize: '0.875rem' }}>
              {output.state === 'running' || output.state === 'queued'
                ? 'This task is still running. Output will appear when the notebook finishes.'
                : 'No notebook output was saved for this run.'}
            </div>
          ) : (
            cells.map((cell) => (
              cell.type === 'markdown'
                ? <ReadOnlyMarkdownCell key={cell.id} cell={cell} />
                : <ReadOnlyCodeCell key={cell.id} cell={cell} />
            ))
          )}

          {output.logs && (
            <details style={{ marginTop: 16 }}>
              <summary style={{ cursor: 'pointer', fontWeight: 600, fontSize: '0.85rem' }}>
                Execution logs
              </summary>
              <pre style={{
                whiteSpace: 'pre-wrap',
                marginTop: 8,
                padding: '0.75rem',
                background: 'var(--color-bg-secondary, #f8fafc)',
                borderRadius: 6,
                fontSize: '0.75rem',
              }}>
                {output.logs}
              </pre>
            </details>
          )}
        </div>
      </div>
    </div>
  );
}
