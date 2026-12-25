import type { DashboardTheme } from '@/types/dashboard';

export const DEFAULT_CHART_PALETTE = [
  '#1B6EF3', '#10B981', '#8B5CF6', '#F59E0B', '#EF4444',
  '#06B6D4', '#EC4899', '#64748B', '#F97316', '#14B8A6',
];

export const DEFAULT_DASHBOARD_THEME: DashboardTheme = {
  preset: 'Default',
  previewMode: 'light',
  canvasBg: '#FAFAF8',
  widgetBg: '#FFFFFF',
  widgetBorder: 'Auto',
  selectionColor: '#2272B4',
  cornerRadius: 4,
  padding: 8,
  margin: 8,
  shadow: 0,
  titleAlignment: 'left',
  axisColor: 'Auto',
  gridColor: 'Auto',
  verticalAlignment: 'top',
  fontTarget: 'default',
  fonts: {
    default: { family: 'Auto', size: 13, weight: 'Regular', color: 'Auto' },
    title: { family: 'Auto', size: 13, weight: 'Semibold', color: 'Auto' },
  },
  palette: DEFAULT_CHART_PALETTE,
};

const DARK_INTERFACE: Partial<DashboardTheme> = {
  previewMode: 'dark',
  canvasBg: '#0F172A',
  widgetBg: '#1E293B',
  widgetBorder: '#334155',
  selectionColor: '#38BDF8',
  axisColor: '#94A3B8',
  gridColor: '#334155',
  fonts: {
    default: { family: 'Auto', size: 13, weight: 'Regular', color: '#E5E7EB' },
    title: { family: 'Auto', size: 13, weight: 'Semibold', color: '#F8FAFC' },
  },
};

const LIGHT_INTERFACE: Partial<DashboardTheme> = {
  previewMode: 'light',
  canvasBg: '#FAFAF8',
  widgetBg: '#FFFFFF',
  widgetBorder: 'Auto',
  selectionColor: '#2272B4',
  axisColor: 'Auto',
  gridColor: 'Auto',
  fonts: {
    default: { family: 'Auto', size: 13, weight: 'Regular', color: 'Auto' },
    title: { family: 'Auto', size: 13, weight: 'Semibold', color: 'Auto' },
  },
};

export const THEME_PRESETS: Record<string, DashboardTheme> = {
  Default: { ...DEFAULT_DASHBOARD_THEME, preset: 'Default' },
  Light: { ...DEFAULT_DASHBOARD_THEME, preset: 'Light', canvasBg: '#FFFFFF' },
  Dark: {
    ...DEFAULT_DASHBOARD_THEME,
    ...DARK_INTERFACE,
    preset: 'Dark',
    palette: ['#38BDF8', '#34D399', '#A78BFA', '#FBBF24', '#FB7185', '#22D3EE', '#F472B6', '#94A3B8'],
  },
  Ocean: {
    ...DEFAULT_DASHBOARD_THEME,
    preset: 'Ocean',
    canvasBg: '#E8F4FC',
    widgetBg: '#FFFFFF',
    selectionColor: '#0284C7',
    palette: ['#0284C7', '#0EA5E9', '#06B6D4', '#14B8A6', '#0369A1', '#67E8F9'],
  },
  Forest: {
    ...DEFAULT_DASHBOARD_THEME,
    preset: 'Forest',
    canvasBg: '#F0FDF4',
    widgetBg: '#FFFFFF',
    selectionColor: '#059669',
    palette: ['#059669', '#10B981', '#34D399', '#65A30D', '#047857', '#A3E635'],
  },
  Sunset: {
    ...DEFAULT_DASHBOARD_THEME,
    preset: 'Sunset',
    canvasBg: '#FFF7ED',
    widgetBg: '#FFFFFF',
    selectionColor: '#EA580C',
    palette: ['#EA580C', '#F59E0B', '#DC2626', '#F97316', '#FB7185', '#FBBF24'],
  },
};

export function mergeDashboardTheme(theme?: DashboardTheme | null): DashboardTheme {
  return { ...DEFAULT_DASHBOARD_THEME, ...(theme ?? {}) };
}

export function applyThemePreset(current: DashboardTheme, preset: string): DashboardTheme {
  if (preset === 'Custom') {
    return { ...current, preset: 'Custom' };
  }
  const next = THEME_PRESETS[preset] ?? THEME_PRESETS.Default;
  return {
    ...current,
    ...next,
    titleAlignment: current.titleAlignment ?? next.titleAlignment,
    cornerRadius: current.cornerRadius ?? next.cornerRadius,
    padding: current.padding ?? next.padding,
    margin: current.margin ?? next.margin,
    preset,
  };
}

export function applyPreviewMode(current: DashboardTheme, mode: 'light' | 'dark'): DashboardTheme {
  return {
    ...current,
    ...(mode === 'dark' ? DARK_INTERFACE : LIGHT_INTERFACE),
    previewMode: mode,
    preset: current.preset === 'Custom'
      ? 'Custom'
      : mode === 'dark'
        ? 'Dark'
        : current.preset === 'Dark'
          ? 'Default'
          : current.preset,
    palette: current.palette ?? DEFAULT_CHART_PALETTE,
  };
}

export function themePaint(value: string | undefined, fallback: string): string {
  return !value || value === 'Auto' ? fallback : value;
}

export function isDarkTheme(theme?: DashboardTheme | null): boolean {
  return theme?.previewMode === 'dark' || theme?.preset === 'Dark';
}

export function themeTextColor(theme: DashboardTheme | undefined, fallback = '#111827'): string {
  const color = theme?.fonts?.title?.color && theme.fonts.title.color !== 'Auto'
    ? theme.fonts.title.color
    : theme?.fonts?.default?.color;
  return themePaint(color, isDarkTheme(theme) ? '#F8FAFC' : fallback);
}

export function themeMutedColor(theme: DashboardTheme | undefined, fallback = '#64748B'): string {
  return themePaint(theme?.axisColor, isDarkTheme(theme) ? '#94A3B8' : fallback);
}

export function themePalette(theme?: DashboardTheme | null): string[] {
  return theme?.palette && theme.palette.length > 0 ? theme.palette : DEFAULT_CHART_PALETTE;
}
