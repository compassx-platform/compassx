import { useEffect, useMemo, useRef, useState } from 'react';
import { Calendar, ChevronLeft, ChevronRight, Clock } from 'lucide-react';
import type { FilterValue } from '@/types/dashboard';
import {
  TIME_RANGE_PRESETS,
  formatTimeExpression,
  matchPreset,
  pad2,
  resolveTimeExpression,
  toLocalDateString,
  toLocalDateTimeString,
  toLocalTimeString,
  type TimeRangeValue,
} from '@/modules/dashboards/utils/timeRange';

interface Props {
  value: TimeRangeValue | null;
  onChange: (value: FilterValue) => void;
  defaultValue?: TimeRangeValue | null;
}

const WEEKDAYS = ['S', 'M', 'T', 'W', 'T', 'F', 'S'];
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

function monthMatrix(year: number, month: number): Array<number | null> {
  const first = new Date(year, month, 1).getDay();
  const days = new Date(year, month + 1, 0).getDate();
  return [...Array(first).fill(null), ...Array.from({ length: days }, (_, i) => i + 1)];
}

export default function TimeRangePicker({ value, onChange, defaultValue }: Props) {
  const rootRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [presetOpen, setPresetOpen] = useState(false);
  const [activeBound, setActiveBound] = useState<'start' | 'end'>('start');
  const [draft, setDraft] = useState<TimeRangeValue>(value ?? ['', '']);
  const resolvedStart = resolveTimeExpression(draft[0]) ?? new Date();
  const [viewYear, setViewYear] = useState(resolvedStart.getFullYear());
  const [viewMonth, setViewMonth] = useState(resolvedStart.getMonth());

  useEffect(() => {
    setDraft(value ?? ['', '']);
  }, [value]);

  useEffect(() => {
    function onDocClick(event: MouseEvent) {
      if (!rootRef.current?.contains(event.target as Node)) {
        setOpen(false);
        setPresetOpen(false);
      }
    }
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, []);

  const startLabel = formatTimeExpression(value?.[0]) || 'Start';
  const endLabel = formatTimeExpression(value?.[1]) || 'End';
  const activeExpr = activeBound === 'start' ? draft[0] : draft[1];
  const activeDate = resolveTimeExpression(activeExpr) ?? new Date();
  const selectedDay = toLocalDateString(activeDate);
  const rangeStart = resolveTimeExpression(draft[0]);
  const rangeEnd = resolveTimeExpression(draft[1]);
  const days = useMemo(() => monthMatrix(viewYear, viewMonth), [viewYear, viewMonth]);
  const years = useMemo(() => Array.from({ length: 16 }, (_, i) => new Date().getFullYear() - 8 + i), []);

  function commit(next: TimeRangeValue | null) {
    onChange(next);
    setDraft(next ?? ['', '']);
  }

  function applyPreset(id: string) {
    if (id === 'default') {
      commit(defaultValue ?? null);
    } else if (id === 'all') {
      commit(null);
    } else {
      const preset = TIME_RANGE_PRESETS.find((item) => item.id === id);
      if (preset?.range) commit(preset.range);
    }
    setPresetOpen(false);
    setOpen(false);
  }

  function updateBound(bound: 'start' | 'end', expression: string) {
    const next: TimeRangeValue = bound === 'start' ? [expression, draft[1]] : [draft[0], expression];
    setDraft(next);
  }

  function pickDay(day: number) {
    const current = resolveTimeExpression(activeBound === 'start' ? draft[0] : draft[1]) ?? new Date();
    const nextDate = new Date(viewYear, viewMonth, day, current.getHours(), current.getMinutes(), current.getSeconds());
    const expression = toLocalDateTimeString(nextDate);
    const next: TimeRangeValue = activeBound === 'start' ? [expression, draft[1] || 'now'] : [draft[0], expression];
    setDraft(next);
    commit(next);
  }

  function pickTime(time: string) {
    const [hours, minutes, seconds] = time.split(':').map((part) => Number(part));
    const current = resolveTimeExpression(activeBound === 'start' ? draft[0] : draft[1]) ?? new Date();
    const nextDate = new Date(current);
    nextDate.setHours(hours || 0, minutes || 0, seconds || 0, 0);
    const expression = toLocalDateTimeString(nextDate);
    const next: TimeRangeValue = activeBound === 'start' ? [expression, draft[1]] : [draft[0], expression];
    setDraft(next);
    commit(next);
  }

  const selectedPreset = matchPreset(value);

  return (
    <div className="dbx-time-range" ref={rootRef} onClick={(e) => e.stopPropagation()}>
      <button
        type="button"
        className="dbx-time-range-trigger"
        onClick={() => {
          setOpen((prev) => !prev);
          setPresetOpen(false);
        }}
      >
        <span>{startLabel}</span>
        <span className="dbx-time-range-sep">→</span>
        <span>{endLabel}</span>
        <Calendar size={13} />
      </button>
      <button
        type="button"
        className="dbx-time-range-presets-btn"
        onClick={() => {
          setPresetOpen((prev) => !prev);
          setOpen(false);
        }}
      >
        {selectedPreset?.label ?? 'Custom'}
      </button>

      {presetOpen && (
        <div className="dbx-time-range-presets">
          {TIME_RANGE_PRESETS.map((preset) => (
            <button
              key={preset.id}
              type="button"
              className={selectedPreset?.id === preset.id ? 'is-active' : ''}
              onClick={() => applyPreset(preset.id)}
            >
              {preset.label}
            </button>
          ))}
        </div>
      )}

      {open && (
        <div className="dbx-time-range-panel">
          <div className="dbx-time-range-title">Time Range</div>
          <div className="dbx-time-range-inputs">
            <input
              value={draft[0]}
              onFocus={() => setActiveBound('start')}
              onChange={(e) => updateBound('start', e.target.value)}
              onBlur={() => commit(draft[0] || draft[1] ? draft : null)}
              placeholder="now-7d"
            />
            <input
              value={draft[1]}
              onFocus={() => setActiveBound('end')}
              onChange={(e) => updateBound('end', e.target.value)}
              onBlur={() => commit(draft[0] || draft[1] ? draft : null)}
              placeholder="now"
            />
            <Calendar size={14} />
          </div>

          <div className="dbx-time-range-cal-head">
            <select value={viewMonth} onChange={(e) => setViewMonth(Number(e.target.value))}>
              {MONTHS.map((month, idx) => <option key={month} value={idx}>{month}</option>)}
            </select>
            <select value={viewYear} onChange={(e) => setViewYear(Number(e.target.value))}>
              {years.map((year) => <option key={year} value={year}>{year}</option>)}
            </select>
            <button type="button" onClick={() => {
              const next = new Date(viewYear, viewMonth - 1, 1);
              setViewYear(next.getFullYear());
              setViewMonth(next.getMonth());
            }}><ChevronLeft size={14} /></button>
            <button type="button" onClick={() => {
              const next = new Date(viewYear, viewMonth + 1, 1);
              setViewYear(next.getFullYear());
              setViewMonth(next.getMonth());
            }}><ChevronRight size={14} /></button>
          </div>

          <div className="dbx-time-range-weekdays">
            {WEEKDAYS.map((day, idx) => <span key={`${day}-${idx}`}>{day}</span>)}
          </div>
          <div className="dbx-time-range-days">
            {days.map((day, idx) => {
              if (!day) return <span key={`e-${idx}`} />;
              const dateStr = `${viewYear}-${pad2(viewMonth + 1)}-${pad2(day)}`;
              const inRange = Boolean(
                rangeStart && rangeEnd
                && dateStr >= toLocalDateString(rangeStart)
                && dateStr <= toLocalDateString(rangeEnd)
              );
              return (
                <button
                  key={dateStr}
                  type="button"
                  className={[
                    dateStr === selectedDay ? 'is-selected' : '',
                    inRange ? 'is-in-range' : '',
                  ].filter(Boolean).join(' ')}
                  onClick={() => pickDay(day)}
                >
                  {day}
                </button>
              );
            })}
          </div>

          <label className="dbx-time-range-time">
            <input
              type="time"
              step={1}
              value={toLocalTimeString(activeDate)}
              onChange={(e) => pickTime(e.target.value.length === 5 ? `${e.target.value}:00` : e.target.value)}
            />
            <Clock size={13} />
          </label>

          <div className="dbx-time-range-actions">
            {activeBound === 'start' ? (
              <button type="button" className="dbx-time-range-primary" onClick={() => setActiveBound('end')}>Next</button>
            ) : (
              <button type="button" className="dbx-time-range-primary" onClick={() => { commit(draft); setOpen(false); }}>Close</button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
