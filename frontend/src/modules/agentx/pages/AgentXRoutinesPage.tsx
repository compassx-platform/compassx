import { useState } from 'react';
import { Loader2, Plus, Repeat } from 'lucide-react';
import { extractApiError, useToast } from '@/lib/toast';
import {
  useAgentXChannels,
  useAgentXRoutines,
  useCreateAgentXRoutine,
  useDeleteAgentXRoutine,
  usePatchAgentXRoutine,
} from '../hooks/useAgentX';

function formatTime(value: string | null): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

export default function AgentXRoutinesPage() {
  const toast = useToast();
  const routinesQuery = useAgentXRoutines();
  const channelsQuery = useAgentXChannels();
  const createRoutine = useCreateAgentXRoutine();
  const patchRoutine = usePatchAgentXRoutine();
  const deleteRoutine = useDeleteAgentXRoutine();

  const [title, setTitle] = useState('');
  const [instruction, setInstruction] = useState('');
  const [schedule, setSchedule] = useState('0 8 * * 1-5');
  const [channelId, setChannelId] = useState('');

  const routines = routinesQuery.data ?? [];
  const channels = channelsQuery.data ?? [];

  async function handleCreate() {
    if (!title.trim() || !instruction.trim() || !schedule.trim()) {
      toast.error('Title, instruction, and schedule are required.');
      return;
    }
    try {
      await createRoutine.mutateAsync({
        title: title.trim(),
        instruction: instruction.trim(),
        schedule: schedule.trim(),
        channel_id: channelId || null,
        enabled: true,
      });
      setTitle('');
      setInstruction('');
      toast.success('Routine created.');
    } catch (error) {
      toast.error(extractApiError(error));
    }
  }

  async function handleToggle(routineId: string, enabled: boolean) {
    try {
      await patchRoutine.mutateAsync({ routineId, body: { enabled } });
    } catch (error) {
      toast.error(extractApiError(error));
    }
  }

  async function handleDelete(routineId: string, routineTitle: string) {
    if (!confirm(`Delete routine "${routineTitle}"?`)) return;
    try {
      await deleteRoutine.mutateAsync(routineId);
      toast.success('Routine deleted.');
    } catch (error) {
      toast.error(extractApiError(error));
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      <div style={{ padding: '1rem 1.5rem 0.75rem' }}>
        <h1 className="page-title" style={{ margin: 0 }}>Routines</h1>
        <p className="page-subtitle" style={{ marginTop: 2 }}>
          Repeating work you asked AgentX to run.
        </p>
      </div>

      <div className="glass" style={{ margin: '0 1.5rem 1rem', borderRadius: 10, padding: '1rem', maxWidth: 780 }}>
        <div style={{ display: 'grid', gap: 10 }}>
          <div>
            <label className="label" htmlFor="agentx-routine-title">Title</label>
            <input
              id="agentx-routine-title"
              className="form-input"
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="Weekday job summary"
            />
          </div>
          <div>
            <label className="label" htmlFor="agentx-routine-instruction">Instruction</label>
            <textarea
              id="agentx-routine-instruction"
              className="form-input"
              value={instruction}
              onChange={(event) => setInstruction(event.target.value)}
              placeholder="Summarize failed jobs"
            />
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
            <div>
              <label className="label" htmlFor="agentx-routine-schedule">Schedule</label>
              <input
                id="agentx-routine-schedule"
                className="form-input"
                value={schedule}
                onChange={(event) => setSchedule(event.target.value)}
                placeholder="0 8 * * 1-5 or every day"
              />
            </div>
            <div>
              <label className="label" htmlFor="agentx-routine-channel">Channel</label>
              <select
                id="agentx-routine-channel"
                className="form-input"
                value={channelId}
                onChange={(event) => setChannelId(event.target.value)}
              >
                <option value="">Main thread</option>
                {channels
                  .filter((channel) => channel.kind !== 'main')
                  .map((channel) => (
                    <option key={channel.id} value={channel.id}>
                      {channel.name}
                    </option>
                  ))}
              </select>
            </div>
          </div>
          <div>
            <button
              type="button"
              className="btn-primary"
              onClick={() => void handleCreate()}
              disabled={createRoutine.isPending}
            >
              {createRoutine.isPending ? <Loader2 size={14} className="spin" /> : <Plus size={14} />}
              Create routine
            </button>
          </div>
        </div>
      </div>

      {routinesQuery.isLoading && (
        <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8 }}>
          <Loader2 size={18} className="spin" />
          <span style={{ color: 'var(--color-text-muted)' }}>Loading routines…</span>
        </div>
      )}

      {!routinesQuery.isLoading && routinesQuery.error && (
        <div className="table-empty" style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '2rem' }}>
          <div style={{ textAlign: 'center' }}>
            <div style={{ fontWeight: 600 }}>Could not load routines</div>
            <div style={{ color: 'var(--color-text-subtle)', marginTop: 4 }}>{extractApiError(routinesQuery.error)}</div>
          </div>
        </div>
      )}

      {!routinesQuery.isLoading && !routinesQuery.error && routines.length === 0 && (
        <div
          className="table-empty"
          style={{
            flex: 1,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '2rem 1.5rem 4rem',
            textAlign: 'center',
          }}
        >
          <Repeat size={40} style={{ opacity: 0.25, marginBottom: 8 }} />
          <div style={{ fontWeight: 600, fontSize: '1rem' }}>No routines yet</div>
          <div style={{ color: 'var(--color-text-subtle)', marginTop: 4, maxWidth: 360 }}>
            Repeating requests such as weekday job summaries will appear here.
          </div>
        </div>
      )}

      {!routinesQuery.isLoading && !routinesQuery.error && routines.length > 0 && (
        <div style={{ flex: 1, overflowY: 'auto', padding: '0 1.5rem 1.5rem' }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 780 }}>
            {routines.map((routine) => (
              <div key={routine.id} className="glass" style={{ borderRadius: 10, padding: '0.9rem 1rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, alignItems: 'flex-start' }}>
                  <div>
                    <div style={{ fontWeight: 600 }}>{routine.title}</div>
                    <div style={{ fontSize: '0.8125rem', color: 'var(--color-text-muted)', marginTop: 4 }}>
                      {routine.schedule}
                    </div>
                  </div>
                  <span className={`badge ${routine.enabled ? 'badge-open' : 'badge-closed'}`}>
                    {routine.enabled ? 'enabled' : 'paused'}
                  </span>
                </div>
                <div style={{ whiteSpace: 'pre-wrap', marginTop: 8, fontSize: '0.875rem' }}>{routine.instruction}</div>
                <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)', marginTop: 8 }}>
                  Next run {formatTime(routine.next_run_at)} · Last run {formatTime(routine.last_run_at)}
                </div>
                <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
                  <button
                    type="button"
                    className="btn-outline"
                    disabled={patchRoutine.isPending}
                    onClick={() => void handleToggle(routine.id, !routine.enabled)}
                  >
                    {routine.enabled ? 'Disable' : 'Enable'}
                  </button>
                  <button
                    type="button"
                    className="btn-danger"
                    disabled={deleteRoutine.isPending}
                    onClick={() => void handleDelete(routine.id, routine.title)}
                  >
                    Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
