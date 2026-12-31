import { useMemo, useState } from 'react';
import { CheckSquare, Loader2 } from 'lucide-react';
import { useScopedNavigate } from '@/lib/appNavigation';
import { extractApiError, useToast } from '@/lib/toast';
import { sendMessage } from '../lib/agentxApi';
import type { AgentXTask } from '../lib/agentxTypes';
import { useAgentXTasks, usePatchAgentXTask } from '../hooks/useAgentX';

const STATUS_ORDER = ['active', 'waiting', 'saved', 'done', 'failed'] as const;

const STATUS_LABEL: Record<string, string> = {
  active: 'Active',
  waiting: 'Waiting for approval',
  saved: 'Saved',
  done: 'Done',
  failed: 'Failed',
};

function formatStep(step: unknown): string {
  if (typeof step === 'string') return step;
  if (step && typeof step === 'object') {
    const record = step as Record<string, unknown>;
    const parts = [record.kind, record.action, record.status, record.summary, record.error, record.content]
      .filter((value) => typeof value === 'string' && value)
      .map(String);
    if (parts.length > 0) return parts.join(' · ');
    try {
      return JSON.stringify(step);
    } catch {
      return String(step);
    }
  }
  return String(step ?? '');
}

export default function AgentXTasksPage() {
  const toast = useToast();
  const navigate = useScopedNavigate();
  const tasksQuery = useAgentXTasks();
  const patchTask = usePatchAgentXTask();
  const [openTaskId, setOpenTaskId] = useState<string | null>(null);
  const [steerByTask, setSteerByTask] = useState<Record<string, string>>({});
  const [steeringId, setSteeringId] = useState<string | null>(null);

  const grouped = useMemo(() => {
    const tasks = tasksQuery.data ?? [];
    return STATUS_ORDER.map((status) => ({
      status,
      tasks: tasks.filter((task) => task.status === status),
    }));
  }, [tasksQuery.data]);

  const otherTasks = (tasksQuery.data ?? []).filter(
    (task) => !STATUS_ORDER.includes(task.status as (typeof STATUS_ORDER)[number]),
  );

  async function handleSave(task: AgentXTask) {
    try {
      await patchTask.mutateAsync({ taskId: task.id, body: { status: 'saved' } });
      toast.success('Task saved.');
    } catch (error) {
      toast.error(extractApiError(error));
    }
  }

  async function handleSteer(task: AgentXTask) {
    const content = (steerByTask[task.id] ?? '').trim();
    if (!content) {
      toast.error('Enter a steering message.');
      return;
    }
    setSteeringId(task.id);
    try {
      await sendMessage(task.channel_id, content, () => undefined);
      setSteerByTask((current) => ({ ...current, [task.id]: '' }));
      toast.success('Steering message sent.');
      navigate(task.channel_id ? `/home?channel=${encodeURIComponent(task.channel_id)}` : '/home');
    } catch (error) {
      toast.error(error instanceof Error ? error.message : extractApiError(error));
    } finally {
      setSteeringId(null);
    }
  }

  function renderTask(task: AgentXTask) {
    const open = openTaskId === task.id;
    const canSave = task.status === 'active' || task.status === 'waiting';
    const canSteer = task.status === 'active' || task.status === 'waiting' || task.status === 'saved';
    return (
      <div key={task.id} className="glass" style={{ borderRadius: 10, padding: '0.85rem 1rem' }}>
        <button
          type="button"
          onClick={() => setOpenTaskId(open ? null : task.id)}
          style={{
            width: '100%',
            background: 'none',
            border: 'none',
            padding: 0,
            textAlign: 'left',
            cursor: 'pointer',
            color: 'inherit',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, alignItems: 'center' }}>
            <div style={{ fontWeight: 600 }}>{task.title || 'Untitled task'}</div>
            <span className={`badge ${task.status === 'waiting' ? 'badge-medium' : task.status === 'failed' ? 'badge-high' : 'badge-open'}`}>
              {STATUS_LABEL[task.status] ?? task.status}
            </span>
          </div>
        </button>
        {open && (
          <div style={{ marginTop: 10, display: 'flex', flexDirection: 'column', gap: 10 }}>
            {task.steps.length === 0 ? (
              <div style={{ fontSize: '0.8125rem', color: 'var(--color-text-muted)' }}>No steps recorded yet.</div>
            ) : (
              <ol style={{ margin: 0, paddingLeft: 18, fontSize: '0.8125rem', color: 'var(--color-text)' }}>
                {task.steps.map((step, index) => (
                  <li key={`${task.id}-step-${index}`} style={{ marginBottom: 4 }}>
                    {formatStep(step)}
                  </li>
                ))}
              </ol>
            )}
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {canSave && (
                <button
                  type="button"
                  className="btn-outline"
                  disabled={patchTask.isPending}
                  onClick={() => void handleSave(task)}
                >
                  Save
                </button>
              )}
              <button
                type="button"
                className="btn-outline"
                onClick={() => navigate(`/home?channel=${encodeURIComponent(task.channel_id)}`)}
              >
                Open thread
              </button>
            </div>
            {canSteer && (
              <div style={{ display: 'flex', gap: 8 }}>
                <input
                  className="form-input"
                  value={steerByTask[task.id] ?? ''}
                  placeholder="Steer this task…"
                  onChange={(event) =>
                    setSteerByTask((current) => ({ ...current, [task.id]: event.target.value }))
                  }
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') void handleSteer(task);
                  }}
                />
                <button
                  type="button"
                  className="btn-primary"
                  disabled={steeringId === task.id}
                  onClick={() => void handleSteer(task)}
                >
                  {steeringId === task.id ? <Loader2 size={14} className="spin" /> : null}
                  Steer
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      <div style={{ padding: '1rem 1.5rem 0.75rem' }}>
        <h1 className="page-title" style={{ margin: 0 }}>Tasks</h1>
        <p className="page-subtitle" style={{ marginTop: 2 }}>
          Active, waiting, saved, and completed AgentX work.
        </p>
      </div>

      {tasksQuery.isLoading && (
        <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8 }}>
          <Loader2 size={18} className="spin" />
          <span style={{ color: 'var(--color-text-muted)' }}>Loading tasks…</span>
        </div>
      )}

      {!tasksQuery.isLoading && tasksQuery.error && (
        <div className="table-empty" style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '2rem' }}>
          <div style={{ textAlign: 'center' }}>
            <div style={{ fontWeight: 600 }}>Could not load tasks</div>
            <div style={{ color: 'var(--color-text-subtle)', marginTop: 4 }}>{extractApiError(tasksQuery.error)}</div>
          </div>
        </div>
      )}

      {!tasksQuery.isLoading && !tasksQuery.error && (tasksQuery.data ?? []).length === 0 && (
        <div
          className="table-empty"
          style={{
            flex: 1,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '4rem 1.5rem',
            textAlign: 'center',
          }}
        >
          <CheckSquare size={40} style={{ opacity: 0.25, marginBottom: 8 }} />
          <div style={{ fontWeight: 600, fontSize: '1rem' }}>No tasks yet</div>
          <div style={{ color: 'var(--color-text-subtle)', marginTop: 4, maxWidth: 360 }}>
            Tasks AgentX is working on will show up here.
          </div>
        </div>
      )}

      {!tasksQuery.isLoading && !tasksQuery.error && (tasksQuery.data ?? []).length > 0 && (
        <div style={{ flex: 1, overflowY: 'auto', padding: '0 1.5rem 1.5rem', display: 'flex', flexDirection: 'column', gap: 18 }}>
          {grouped.map((group) =>
            group.tasks.length === 0 ? null : (
              <section key={group.status}>
                <div style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--color-text-muted)', marginBottom: 8, textTransform: 'uppercase' }}>
                  {STATUS_LABEL[group.status]}
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>{group.tasks.map(renderTask)}</div>
              </section>
            ),
          )}
          {otherTasks.length > 0 && (
            <section>
              <div style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--color-text-muted)', marginBottom: 8, textTransform: 'uppercase' }}>
                Other
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>{otherTasks.map(renderTask)}</div>
            </section>
          )}
        </div>
      )}
    </div>
  );
}
