export type TimeRangeValue = [string, string];

export interface TimeRangePreset {
  id: string;
  label: string;
  range: TimeRangeValue | null;
}

const UNIT_MS: Record<string, number> = {
  s: 1000,
  m: 60_000,
  h: 3_600_000,
  d: 86_400_000,
  w: 604_800_000,
};

export const TIME_RANGE_PRESETS: TimeRangePreset[] = [
  { id: 'default', label: 'Default', range: null },
  { id: 'all', label: 'All', range: null },
  { id: '10s', label: 'Last 10 seconds', range: ['now-10s', 'now'] },
  { id: '15s', label: 'Last 15 seconds', range: ['now-15s', 'now'] },
  { id: '30s', label: 'Last 30 seconds', range: ['now-30s', 'now'] },
  { id: 'this-minute', label: 'This minute', range: ['now/m', 'now'] },
  { id: '1m', label: 'Last minute', range: ['now-1m', 'now'] },
  { id: 'since-minute', label: 'Since last minute', range: ['now-1m/m', 'now'] },
  { id: '5m', label: 'Last 5 minutes', range: ['now-5m', 'now'] },
  { id: '10m', label: 'Last 10 minutes', range: ['now-10m', 'now'] },
  { id: '15m', label: 'Last 15 minutes', range: ['now-15m', 'now'] },
  { id: '30m', label: 'Last 30 minutes', range: ['now-30m', 'now'] },
  { id: 'this-hour', label: 'This hour', range: ['now/h', 'now'] },
  { id: '1h', label: 'Last hour', range: ['now-1h', 'now'] },
  { id: 'since-hour', label: 'Since last hour', range: ['now-1h/h', 'now'] },
  { id: '3h', label: 'Last 3 hours', range: ['now-3h', 'now'] },
  { id: '6h', label: 'Last 6 hours', range: ['now-6h', 'now'] },
  { id: '12h', label: 'Last 12 hours', range: ['now-12h', 'now'] },
  { id: '24h', label: 'Last 24 hours', range: ['now-24h', 'now'] },
  { id: 'today', label: 'Today', range: ['now/d', 'now'] },
  { id: 'yesterday', label: 'Yesterday', range: ['now-1d/d', 'now/d'] },
  { id: '7d', label: 'Last 7 days', range: ['now-7d', 'now'] },
  { id: '30d', label: 'Last 30 days', range: ['now-30d', 'now'] },
  { id: '90d', label: 'Last 90 days', range: ['now-90d', 'now'] },
  { id: 'this-week', label: 'This week', range: ['now/w', 'now'] },
  { id: 'this-month', label: 'This month', range: ['now/M', 'now'] },
  { id: 'this-year', label: 'This year', range: ['now/y', 'now'] },
];

export function pad2(value: number): string {
  return String(value).padStart(2, '0');
}

export function toLocalDateString(date: Date): string {
  return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}`;
}

export function toLocalTimeString(date: Date): string {
  return `${pad2(date.getHours())}:${pad2(date.getMinutes())}:${pad2(date.getSeconds())}`;
}

export function toLocalDateTimeString(date: Date): string {
  return `${toLocalDateString(date)} ${toLocalTimeString(date)}`;
}

function startOfUnit(date: Date, unit: string): Date {
  const next = new Date(date);
  if (unit === 's') next.setMilliseconds(0);
  if (unit === 'm') next.setSeconds(0, 0);
  if (unit === 'h') next.setMinutes(0, 0, 0);
  if (unit === 'd') next.setHours(0, 0, 0, 0);
  if (unit === 'w') {
    const day = next.getDay();
    next.setDate(next.getDate() - day);
    next.setHours(0, 0, 0, 0);
  }
  if (unit === 'M') {
    next.setDate(1);
    next.setHours(0, 0, 0, 0);
  }
  if (unit === 'y') {
    next.setMonth(0, 1);
    next.setHours(0, 0, 0, 0);
  }
  return next;
}

export function resolveTimeExpression(expression: string | undefined, now = new Date()): Date | null {
  if (!expression) return null;
  const text = expression.trim();
  if (!text) return null;

  const relative = text.match(/^now(?:([+-])(\d+)([smhdwMy]))?(?:\/([smhdwMy]))?$/i);
  if (relative) {
    const next = new Date(now);
    if (relative[1] && relative[2] && relative[3]) {
      const amount = Number(relative[2]) * (relative[1] === '-' ? -1 : 1);
      const unit = relative[3];
      if (unit === 'M') next.setMonth(next.getMonth() + amount);
      else if (unit === 'y') next.setFullYear(next.getFullYear() + amount);
      else next.setTime(next.getTime() + amount * (UNIT_MS[unit] ?? 0));
    }
    return relative[4] ? startOfUnit(next, relative[4]) : next;
  }

  const dateOnly = text.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (dateOnly) {
    return new Date(Number(dateOnly[1]), Number(dateOnly[2]) - 1, Number(dateOnly[3]), 0, 0, 0, 0);
  }

  const localDateTime = text.match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?$/);
  if (localDateTime) {
    return new Date(
      Number(localDateTime[1]),
      Number(localDateTime[2]) - 1,
      Number(localDateTime[3]),
      Number(localDateTime[4]),
      Number(localDateTime[5]),
      Number(localDateTime[6] ?? 0),
      0,
    );
  }

  const parsed = new Date(text);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

export function formatTimeExpression(expression: string | undefined, now = new Date()): string {
  if (!expression) return '';
  const text = expression.trim();
  if (!text) return '';
  if (text === 'now') return 'Now';

  const relative = text.match(/^now-(\d+)([smhdwMy])$/i);
  if (relative) {
    const amount = Number(relative[1]);
    const unit = relative[2];
    const labels: Record<string, [string, string]> = {
      s: ['second', 'seconds'],
      m: ['minute', 'minutes'],
      h: ['hour', 'hours'],
      d: ['day', 'days'],
      w: ['week', 'weeks'],
      M: ['month', 'months'],
      y: ['year', 'years'],
    };
    const pair = labels[unit];
    if (pair) return `${amount} ${amount === 1 ? pair[0] : pair[1]} ago`;
  }

  const resolved = resolveTimeExpression(text, now);
  if (!resolved) return text;
  if (/^\d{4}-\d{2}-\d{2}$/.test(text)) {
    return resolved.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
  }
  return resolved.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function matchPreset(value: TimeRangeValue | null | undefined): TimeRangePreset | undefined {
  if (!value) return TIME_RANGE_PRESETS.find((preset) => preset.id === 'all');
  return TIME_RANGE_PRESETS.find((preset) => (
    preset.range && preset.range[0] === value[0] && preset.range[1] === value[1]
  ));
}

export function rowOverlapsRange(rowValue: unknown, startExpr?: string, endExpr?: string, now = new Date()): boolean {
  const raw = String(rowValue ?? '');
  if (!raw) return false;

  const start = resolveTimeExpression(startExpr, now);
  const end = resolveTimeExpression(endExpr, now);
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(raw.split('T')[0]) && !raw.includes(':') && !raw.includes(' ');

  if (dateOnly) {
    const rowDate = raw.split('T')[0];
    if (start && rowDate < toLocalDateString(start)) return false;
    if (end && rowDate > toLocalDateString(end)) return false;
    return true;
  }

  const rowDate = resolveTimeExpression(raw.replace('T', ' ').slice(0, 19), now) ?? new Date(raw);
  if (Number.isNaN(rowDate.getTime())) return false;
  if (start && rowDate < start) return false;
  if (end && rowDate > end) return false;
  return true;
}
