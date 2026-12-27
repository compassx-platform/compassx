import { useState, useMemo, useRef, useEffect, useLayoutEffect } from 'react';
import { ChevronLeft, ChevronRight, ChevronDown, ChevronUp, Calendar } from 'lucide-react';
import type { JobRun, TaskDefinition } from '../lib/jobsTypes';
import { formatDuration } from '../lib/cronUtils';

interface Props {
  runs: JobRun[];
  tasks?: TaskDefinition[];
  onRunClick: (runId: string) => void;
}

const STATE_COLORS: Record<string, string> = {
  success: '#22c55e',
  failed: '#ef4444',
  running: '#3b82f6',
  queued: '#6b7280',
  up_for_retry: '#f59e0b',
  upstream_failed: '#ef4444',
  cancelled: '#6b7280',
  skipped: '#9ca3af',
};

const LABEL_COL_WIDTH = 168;
const MAX_COLUMN_WIDTH = 28;
const MAX_GAP = 6;
const MAX_BAR_WIDTH = 16;
const MIN_COLUMN_WIDTH = 7;
const MIN_GAP = 2;
const MIN_BAR_WIDTH = 5;
const COLLAPSED_TASK_ROWS = 5;
const EXPANDED_TASK_ROWS = 16;
const CHART_HEIGHT = 92;

const MAX_LAYOUT = {
  columnWidth: MAX_COLUMN_WIDTH,
  gap: MAX_GAP,
  barWidth: MAX_BAR_WIDTH,
  pillHeight: MAX_BAR_WIDTH,
};

function packedWidth(runCount: number, columnWidth: number, gap: number) {
  return runCount * columnWidth + Math.max(0, runCount - 1) * gap;
}

function layoutForRuns(runCount: number, availableWidth: number) {
  if (runCount <= 0 || availableWidth <= 0) return MAX_LAYOUT;
  if (packedWidth(runCount, MAX_COLUMN_WIDTH, MAX_GAP) <= availableWidth) return MAX_LAYOUT;

  const slot = availableWidth / runCount;
  const gap = Math.max(MIN_GAP, Math.min(MAX_GAP, Math.round(slot * 0.22)));
  const columnWidth = Math.max(
    MIN_COLUMN_WIDTH,
    Math.min(
      MAX_COLUMN_WIDTH,
      Math.floor((availableWidth - Math.max(0, runCount - 1) * gap) / runCount),
    ),
  );
  const barWidth = Math.max(
    MIN_BAR_WIDTH,
    Math.min(MAX_BAR_WIDTH, columnWidth - (columnWidth >= 14 ? 4 : 2)),
  );
  return {
    columnWidth,
    gap,
    barWidth,
    pillHeight: barWidth,
  };
}

export default function JobRunsTimelineChart({ runs, tasks = [], onRunClick }: Props) {
  const [dateFilter, setDateFilter] = useState<string>('');
  const [page, setPage] = useState<number>(0);
  const [tasksExpanded, setTasksExpanded] = useState(false);
  const chartAreaRef = useRef<HTMLDivElement | null>(null);
  const [chartAreaWidth, setChartAreaWidth] = useState(0);

  useLayoutEffect(() => {
    const node = chartAreaRef.current;
    if (!node) return;
    const update = () => setChartAreaWidth(node.clientWidth);
    update();
    const observer = new ResizeObserver(update);
    observer.observe(node);
    return () => observer.disconnect();
  }, [runs.length]);

  const getRunTime = (r: JobRun) => {
    if (r.started_at) return new Date(r.started_at).getTime();
    if ((r as any).created_at) return new Date((r as any).created_at).getTime();
    return Date.now();
  };

  const filteredRuns = useMemo(() => {
    let list = [...runs];
    if (dateFilter) {
      const endOfDay = new Date(dateFilter);
      endOfDay.setHours(23, 59, 59, 999);
      const filterTime = endOfDay.getTime();
      list = list.filter((r) => getRunTime(r) <= filterTime);
    }
    list.sort((a, b) => getRunTime(a) - getRunTime(b));
    return list;
  }, [runs, dateFilter]);

  const plotWidth = Math.max(0, chartAreaWidth - LABEL_COL_WIDTH - 8);
  const minSlot = MIN_COLUMN_WIDTH + MIN_GAP;
  const pageSize = Math.max(
    30,
    plotWidth > 0 ? Math.floor((plotWidth + MIN_GAP) / minSlot) : 30,
  );
  const totalPages = Math.ceil(filteredRuns.length / pageSize) || 1;

  useEffect(() => {
    if (page > totalPages - 1) setPage(Math.max(0, totalPages - 1));
  }, [page, totalPages]);
  const visibleRuns = useMemo(() => {
    const start = page * pageSize;
    return filteredRuns.slice(start, start + pageSize);
  }, [filteredRuns, page, pageSize]);
  const layout = layoutForRuns(visibleRuns.length, plotWidth);
  const taskRowHeight = Math.max(16, layout.pillHeight + 2);
  const taskRowGap = 3;

  const taskKeys = useMemo(() => {
    if (tasks.length > 0) return tasks.map((t) => ({ key: t.task_key, name: t.name || t.task_key }));
    const set = new Map<string, string>();
    runs.forEach((r) => {
      r.task_runs.forEach((tr) => {
        if (!set.has(tr.task_key)) set.set(tr.task_key, tr.task_key);
      });
    });
    return Array.from(set.entries()).map(([key, name]) => ({ key, name }));
  }, [tasks, runs]);

  const canToggleTasks = taskKeys.length > COLLAPSED_TASK_ROWS;
  const visibleTaskRows = tasksExpanded ? EXPANDED_TASK_ROWS : COLLAPSED_TASK_ROWS;
  const taskViewportHeight = Math.min(taskKeys.length, visibleTaskRows) * taskRowHeight
    + Math.max(0, Math.min(taskKeys.length, visibleTaskRows) - 1) * taskRowGap;
  const taskListScrollable = canToggleTasks;

  const maxDuration = useMemo(() => {
    const max = Math.max(...visibleRuns.map((r) => r.duration_seconds ?? 0), 10);
    return Math.ceil(max);
  }, [visibleRuns]);

  if (runs.length === 0) return null;

  return (
    <div className="jd-chart-card jd-chart-card-compact" style={{ marginBottom: '1rem' }}>
      <div className="jd-chart-header">
        <div className="jd-chart-title">Runs</div>
        <div className="jd-chart-header-controls">
          <div className="jd-chart-date-filter">
            <span>Started before</span>
            <div className="search-bar-wrapper jd-chart-date-input">
              <Calendar size={13} className="search-icon" />
              <input
                type="date"
                className="search-input"
                value={dateFilter}
                onChange={(e) => { setDateFilter(e.target.value); setPage(0); }}
              />
              {dateFilter && (
                <button
                  type="button"
                  className="jd-chart-date-clear"
                  onClick={() => setDateFilter('')}
                  title="Clear filter"
                >
                  ✕
                </button>
              )}
            </div>
          </div>

          {totalPages > 1 && (
            <div className="jd-chart-pager">
              <span>{page + 1} / {totalPages}</span>
              <button
                className="btn btn-secondary btn-sm"
                disabled={page === 0}
                onClick={() => setPage((p) => Math.max(0, p - 1))}
              >
                <ChevronLeft size={14} /> Previous
              </button>
              <button
                className="btn btn-secondary btn-sm"
                disabled={page >= totalPages - 1}
                onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
              >
                Next <ChevronRight size={14} />
              </button>
            </div>
          )}
        </div>
      </div>

      <div className="jd-run-chart-shell" ref={chartAreaRef}>
        <div className="jd-run-chart-scroll-x">
          <div style={{ minWidth: visibleRuns.length * layout.columnWidth + Math.max(0, visibleRuns.length - 1) * layout.gap + LABEL_COL_WIDTH }}>
            <div className="jd-run-chart-dates">
              <div style={{ width: LABEL_COL_WIDTH, flexShrink: 0 }} />
              <div style={{ display: 'flex', gap: layout.gap }}>
                {visibleRuns.map((run, idx) => {
                  const d = run.started_at ? new Date(run.started_at) : null;
                  const dateStr = d ? d.toLocaleDateString('en-US', { month: 'short', day: '2-digit' }) : '';
                  const labelStep = Math.max(1, Math.ceil(52 / Math.max(1, layout.columnWidth + layout.gap)));
                  const showLabel = idx === 0 || idx % Math.max(labelStep, Math.ceil(visibleRuns.length / 6)) === 0;
                  return (
                    <div
                      key={run.job_run_id}
                      className="jd-run-chart-date"
                      style={{
                        width: layout.columnWidth,
                        visibility: showLabel ? 'visible' : 'hidden',
                      }}
                    >
                      {dateStr}
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="jd-run-chart-duration">
              <div className="jd-run-chart-duration-axis" style={{ width: LABEL_COL_WIDTH, height: CHART_HEIGHT }}>
                <div className="jd-run-chart-axis-title">Run total duration</div>
                <div className="jd-run-chart-duration-ticks" style={{ height: CHART_HEIGHT }}>
                  <span>{formatDuration(maxDuration)}</span>
                  <span>{formatDuration(Math.round(maxDuration / 2))}</span>
                  <span>0s</span>
                </div>
              </div>

              <div
                className="jd-run-chart-duration-plot"
                style={{ display: 'flex', gap: layout.gap, height: CHART_HEIGHT }}
              >
                <div className="jd-run-chart-gridline" style={{ top: 0 }} />
                <div className="jd-run-chart-gridline" style={{ top: CHART_HEIGHT / 2 }} />

                {visibleRuns.map((run) => {
                  const dur = run.duration_seconds ?? 5;
                  const heightPercent = Math.max(6, Math.min(100, (dur / maxDuration) * 100));
                  const barColor = STATE_COLORS[run.state] ?? 'var(--color-primary)';
                  return (
                    <div
                      key={run.job_run_id}
                      onClick={() => onRunClick(run.job_run_id)}
                      title={`Run ${run.job_run_id.slice(0, 8)} (${run.state}) - ${formatDuration(dur)}`}
                      className="jd-run-chart-duration-col"
                      style={{ width: layout.columnWidth }}
                    >
                      <div
                        className="jd-run-chart-duration-bar"
                        style={{
                          width: layout.barWidth,
                          height: `${heightPercent}%`,
                          background: run.state === 'failed' ? 'repeating-linear-gradient(45deg, #ef4444, #ef4444 5px, #dc2626 5px, #dc2626 10px)' : barColor,
                        }}
                        onMouseEnter={(e) => { e.currentTarget.style.opacity = '0.82'; }}
                        onMouseLeave={(e) => { e.currentTarget.style.opacity = '1'; }}
                      />
                    </div>
                  );
                })}
              </div>
            </div>

            {taskKeys.length > 0 && (
              <>
                <div className="jd-run-chart-tasks">
                  <div className="jd-run-chart-task-axis" style={{ height: taskViewportHeight }}>
                    <div className="jd-run-chart-task-axis-title">Tasks</div>
                  </div>

                  <div
                    className={`jd-run-chart-task-list${taskListScrollable ? ' jd-run-chart-task-scroll' : ''}${taskListScrollable && !tasksExpanded ? ' is-collapsed' : ''}`}
                    style={{
                      gap: taskRowGap,
                      maxHeight: taskListScrollable ? taskViewportHeight : undefined,
                    }}
                  >
                    {taskKeys.map(({ key, name }) => (
                      <div
                        key={key}
                        className="jd-run-chart-task-row"
                        style={{ minHeight: taskRowHeight }}
                      >
                        <div
                          title={name}
                          className="jd-run-chart-task-name"
                          style={{ width: LABEL_COL_WIDTH - 22 }}
                        >
                          {name}
                        </div>

                        <div style={{ display: 'flex', gap: layout.gap }}>
                          {visibleRuns.map((run) => {
                            const tr = run.task_runs.find((t) => t.task_key === key);
                            const pillColor = tr ? (STATE_COLORS[tr.state] ?? '#9ca3af') : 'rgba(156,163,175,0.25)';
                            return (
                              <div
                                key={`${run.job_run_id}-${key}`}
                                className="jd-run-chart-task-cell-wrap"
                                style={{ width: layout.columnWidth }}
                              >
                                <div
                                  onClick={() => onRunClick(run.job_run_id)}
                                  title={`${name}: ${tr?.state ?? 'not run'}`}
                                  className="jd-run-chart-task-marker"
                                  style={{
                                    width: layout.barWidth,
                                    height: layout.barWidth,
                                    background: pillColor,
                                  }}
                                  onMouseEnter={(e) => { e.currentTarget.style.transform = 'scale(1.12)'; }}
                                  onMouseLeave={(e) => { e.currentTarget.style.transform = 'scale(1)'; }}
                                />
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
                {canToggleTasks && (
                  <div className="jd-run-chart-task-toggle-wrap">
                    <button
                      type="button"
                      className="jd-run-chart-task-toggle"
                      onClick={() => setTasksExpanded((open) => !open)}
                      title={tasksExpanded ? 'Collapse tasks' : 'Expand tasks'}
                      aria-expanded={tasksExpanded}
                    >
                      {tasksExpanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                    </button>
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
