import { useMemo } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ChevronRight } from 'lucide-react';
import { useScopedNavigate } from '@/lib/appNavigation';
import { extractApiError } from '@/lib/toast';
import * as jobsApi from '../lib/jobsApi';
import StatusPill from '../components/StatusPill';
import RunNotebookOutput from '../components/RunNotebookOutput';

export default function RunNotebookOutputPage() {
  const { jobId, runId } = useParams<{ jobId: string; runId: string }>();
  const [searchParams] = useSearchParams();
  const navigate = useScopedNavigate();

  const { data: run, isLoading: runLoading } = useQuery({
    queryKey: ['job-run', runId],
    queryFn: () => jobsApi.getRun(runId!),
    enabled: !!runId,
    refetchInterval: (q) => {
      const state = q.state.data?.state;
      return state === 'running' || state === 'queued' ? 4000 : false;
    },
  });

  const { data: job } = useQuery({
    queryKey: ['job', jobId],
    queryFn: () => jobsApi.getJob(jobId!),
    enabled: !!jobId,
  });

  const notebookTaskKeys = useMemo(() => {
    const fromJob = (job?.task_definitions ?? [])
      .filter((task) => task.task_type === 'notebook')
      .map((task) => task.task_key);
    if (fromJob.length) return fromJob;
    return [...new Set((run?.task_runs ?? []).map((task) => task.task_key))];
  }, [job, run]);

  const taskKey = useMemo(() => {
    const requested = searchParams.get('task');
    if (requested) return requested;
    return notebookTaskKeys[0] ?? null;
  }, [searchParams, notebookTaskKeys]);

  const selectedTaskRun = [...(run?.task_runs ?? [])]
    .filter((tr) => tr.task_key === taskKey)
    .sort((a, b) => b.try_number - a.try_number)[0];

  const {
    data: taskOutput,
    isLoading: outputLoading,
    error: outputError,
  } = useQuery({
    queryKey: ['job-run-output', runId, taskKey, selectedTaskRun?.try_number, selectedTaskRun?.state],
    queryFn: () => jobsApi.getTaskOutput(runId!, taskKey!),
    enabled: !!runId && !!taskKey,
    refetchInterval: () => {
      const state = selectedTaskRun?.state;
      return state === 'running' || state === 'queued' ? 4000 : false;
    },
  });

  if (runLoading) {
    return <div style={{ padding: '2rem 1.5rem', color: 'var(--color-text-muted)' }}>Loading notebook output…</div>;
  }

  if (!run) {
    return <div style={{ padding: '2rem 1.5rem', color: 'var(--color-danger)' }}>Run could not be loaded.</div>;
  }

  return (
    <div className="job-detail-shell" style={{ display: 'flex', flexDirection: 'column', height: '100%', overflow: 'hidden' }}>
      <div style={{
        display: 'flex', alignItems: 'center', gap: 6,
        padding: '0.625rem 1.5rem 0', fontSize: '0.8rem',
      }}>
        <button className="jd-bc-link" onClick={() => navigate('/jobs')}>Jobs</button>
        <ChevronRight size={12} style={{ color: 'var(--color-text-subtle)' }} />
        <button className="jd-bc-link" onClick={() => navigate(`/jobs/${jobId}`)}>
          {job?.name ?? jobId}
        </button>
        <ChevronRight size={12} style={{ color: 'var(--color-text-subtle)' }} />
        <button className="jd-bc-link" onClick={() => navigate(`/jobs/${jobId}/runs/${runId}`)}>
          Run {run.job_run_id.slice(0, 8)}…
        </button>
        <ChevronRight size={12} style={{ color: 'var(--color-text-subtle)' }} />
        <span style={{ color: 'var(--color-text-muted)' }}>Notebook output</span>
      </div>

      <div style={{
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        padding: '0.5rem 1.5rem', gap: 12, borderBottom: '1px solid var(--color-border)',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <StatusPill state={selectedTaskRun?.state ?? run.state} size="lg" />
          <div>
            <div style={{ fontWeight: 600, fontSize: '0.9rem' }}>
              {taskKey ?? 'Notebook output'}
            </div>
            <div style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)', marginTop: 2 }}>
              Read-only executed notebook for this run
            </div>
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          {notebookTaskKeys.length > 1 && (
            <select
              value={taskKey ?? ''}
              onChange={(event) => navigate(`/jobs/${jobId}/runs/${runId}/notebook?task=${encodeURIComponent(event.target.value)}`)}
            >
              {notebookTaskKeys.map((key) => (
                <option key={key} value={key}>{key}</option>
              ))}
            </select>
          )}
          <button className="btn btn-secondary" onClick={() => navigate(`/jobs/${jobId}/runs/${runId}`)}>
            Back to run
          </button>
        </div>
      </div>

      <div style={{ flex: 1, minHeight: 0 }}>
        <RunNotebookOutput
          output={taskOutput}
          loading={outputLoading}
          error={outputError ? extractApiError(outputError) : null}
        />
      </div>
    </div>
  );
}
