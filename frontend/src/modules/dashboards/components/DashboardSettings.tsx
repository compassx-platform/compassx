/**
 * DashboardSettings panel — Databricks-style Theme / General settings.
 */

import { useRef, useState } from 'react';
import {
  X, Sun, Moon, AlignLeft, AlignCenter, AlignRight,
  Plus, Trash2, Upload, Download, RotateCcw,
} from 'lucide-react';
import { useDashboardStore } from '@/modules/dashboards/stores/dashboardStore';
import type { DashboardTheme, FontSettings } from '@/types/dashboard';
import {
  applyPreviewMode,
  applyThemePreset,
  mergeDashboardTheme,
} from '@/modules/dashboards/utils/dashboardTheme';
import DashboardSidePanel from './DashboardSidePanel';

const AlignTopIcon = ({ size = 14 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
    <line x1="2" y1="3" x2="14" y2="3" />
    <path d="M8 13V6" />
    <path d="M5 9l3-3 3 3" />
  </svg>
);

const AlignCenterVertIcon = ({ size = 14 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
    <line x1="2" y1="8" x2="14" y2="8" />
    <path d="M5 5l3-3 3 3" />
    <path d="M5 11l3 3 3-3" />
  </svg>
);

const AlignBottomIcon = ({ size = 14 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
    <line x1="2" y1="13" x2="14" y2="13" />
    <path d="M8 3v7" />
    <path d="M5 7l3 3 3-3" />
  </svg>
);

interface Props {
  onClose: () => void;
}

const PRESET_THEMES = [
  { value: 'Default', label: 'Default' },
  { value: 'Custom', label: 'Custom' },
  { value: 'Dark', label: 'Dark' },
  { value: 'Light', label: 'Light' },
  { value: 'Ocean', label: 'Ocean' },
  { value: 'Forest', label: 'Forest' },
  { value: 'Sunset', label: 'Sunset' },
];

const LOCALES = [
  { value: 'en-US', label: 'English (US)' },
  { value: 'en-GB', label: 'English (UK)' },
  { value: 'de-DE', label: 'German' },
  { value: 'fr-FR', label: 'French' },
  { value: 'ja-JP', label: 'Japanese' },
];

const FONT_FAMILIES = [
  { value: 'Auto', label: 'Auto' },
  { value: 'Inter', label: 'Inter' },
  { value: 'system-ui', label: 'System' },
  { value: 'Georgia', label: 'Georgia' },
  { value: 'ui-monospace', label: 'Mono' },
];

const FONT_SIZES = [11, 12, 13, 14, 16, 18, 20, 24];

const FONT_WEIGHTS = [
  { value: 'Regular', label: 'Regular' },
  { value: 'Medium', label: 'Medium' },
  { value: 'Semibold', label: 'Semibold' },
  { value: 'Bold', label: 'Bold' },
];

const FONT_TARGETS = [
  { value: 'default', label: 'Default' },
  { value: 'title', label: 'Title' },
  { value: 'description', label: 'Description' },
  { value: 'field_title', label: 'Field title' },
  { value: 'field_value', label: 'Field value' },
] as const;

const COLOR_PALETTES = [
  { name: 'Databricks Blue', colors: ['#1B6EF3', '#2C82F5', '#559BF7', '#80B5F9', '#ABD0FB'] },
  { name: 'Emerald Forest', colors: ['#059669', '#10B981', '#34D399', '#6EE7B7', '#A7F3D0'] },
  { name: 'Warm Sunset', colors: ['#DC2626', '#EA580C', '#F59E0B', '#FBBF24', '#FDE68A'] },
  { name: 'Deep Purple', colors: ['#7C3AED', '#8B5CF6', '#A78BFA', '#C4B5FD', '#DDD6FE'] },
  { name: 'Slate Gray', colors: ['#334155', '#475569', '#64748B', '#94A3B8', '#CBD5E1'] },
];

function ColorRow({
  label,
  value,
  onChange,
}: {
  label: string;
  value?: string;
  onChange: (val: string) => void;
}) {
  const isAuto = !value || value === 'Auto';
  const hexVal = isAuto ? '#ffffff' : value;
  const displayText = isAuto ? 'Auto' : value.toUpperCase();

  return (
    <div className="dbx-settings-row">
      <span className="dbx-settings-label">{label}</span>
      <div className="dbx-settings-color">
        <label className="dbx-settings-swatch" style={{ background: isAuto ? '#ffffff' : hexVal }}>
          <input
            type="color"
            value={hexVal}
            onChange={(e) => onChange(e.target.value)}
          />
        </label>
        <input
          type="text"
          className="dbx-settings-hex"
          value={displayText}
          onChange={(e) => onChange(e.target.value)}
        />
      </div>
    </div>
  );
}

function SliderRow({
  label,
  value,
  min = 0,
  max = 24,
  onChange,
}: {
  label: string;
  value?: number | string;
  min?: number;
  max?: number;
  onChange: (val: number) => void;
}) {
  const numericVal = typeof value === 'number' ? value : min;

  return (
    <div className="dbx-settings-row">
      <span className="dbx-settings-label">{label}</span>
      <div className="dbx-settings-slider">
        <input
          type="range"
          min={min}
          max={max}
          value={numericVal}
          onChange={(e) => onChange(Number(e.target.value))}
        />
        <span className="dbx-settings-slider-value">{numericVal}</span>
      </div>
    </div>
  );
}

function SegmentedRow({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value?: string;
  options: Array<{ value: string; icon: React.ReactNode }>;
  onChange: (val: string) => void;
}) {
  return (
    <div className="dbx-settings-row">
      <span className="dbx-settings-label">{label}</span>
      <div className="dbx-settings-segment">
        {options.map((opt) => (
          <button
            key={opt.value}
            type="button"
            className={`dbx-settings-segment-btn${value === opt.value ? ' is-active' : ''}`}
            onClick={() => onChange(opt.value)}
            aria-label={opt.value}
          >
            {opt.icon}
          </button>
        ))}
      </div>
    </div>
  );
}

function SectionTitle({ title }: { title: string }) {
  return <div className="dbx-settings-section">{title}</div>;
}

export default function DashboardSettings({ onClose }: Props) {
  const { activeDashboard, updateSettings } = useDashboardStore();
  const settings = activeDashboard?.settings ?? {};
  const theme: DashboardTheme = mergeDashboardTheme(settings.theme);
  const importRef = useRef<HTMLInputElement>(null);

  const [topTab, setTopTab] = useState<'theme' | 'general'>('theme');
  const [themeSubTab, setThemeSubTab] = useState<'interface' | 'palette'>('interface');
  const [fontTarget, setFontTarget] = useState<NonNullable<DashboardTheme['fontTarget']>>(theme.fontTarget ?? 'default');

  const [tags, setTags] = useState(settings.tags ?? []);
  const [newTagKey, setNewTagKey] = useState('');
  const [newTagVal, setNewTagVal] = useState('');

  const currentFont: FontSettings = {
    family: 'Auto',
    size: 13,
    weight: 'Regular',
    color: 'Auto',
    ...(theme.fonts?.[fontTarget] ?? {}),
  };

  function patchTheme(patch: Partial<DashboardTheme>) {
    updateSettings({ theme: { ...theme, ...patch, preset: patch.preset ?? 'Custom' } });
  }

  function patchFont(patch: Partial<FontSettings>) {
    patchTheme({
      fonts: {
        ...(theme.fonts ?? {}),
        [fontTarget]: { ...currentFont, ...patch },
      },
      fontTarget,
    });
  }

  function addTag() {
    if (!newTagKey.trim()) return;
    const updated = [...tags, { key: newTagKey.trim(), value: newTagVal.trim() }];
    setTags(updated);
    updateSettings({ tags: updated });
    setNewTagKey('');
    setNewTagVal('');
  }

  function removeTag(i: number) {
    const updated = tags.filter((_, idx) => idx !== i);
    setTags(updated);
    updateSettings({ tags: updated });
  }

  function exportTheme() {
    const blob = new Blob([JSON.stringify(theme, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'dashboard-theme.json';
    a.click();
    URL.revokeObjectURL(url);
  }

  function importTheme(file: File) {
    const reader = new FileReader();
    reader.onload = () => {
      try {
        const parsed = JSON.parse(String(reader.result));
        if (parsed && typeof parsed === 'object') {
          updateSettings({ theme: { ...theme, ...parsed, preset: 'Custom' } });
        }
      } catch {
        /* ignore invalid theme files */
      }
    };
    reader.readAsText(file);
  }

  return (
    <DashboardSidePanel className="dbx-settings-panel">
      <div className="dbx-settings-header">
        <span>Settings</span>
        <button type="button" className="dbx-settings-close" onClick={onClose} aria-label="Close settings">
          <X size={16} />
        </button>
      </div>

      <div className="dbx-settings-tabs">
        <button type="button" className={topTab === 'theme' ? 'is-active' : ''} onClick={() => setTopTab('theme')}>Theme</button>
        <button type="button" className={topTab === 'general' ? 'is-active' : ''} onClick={() => setTopTab('general')}>General</button>
      </div>

      <div className="dbx-settings-body">
        {topTab === 'theme' && (
          <>
            <div className="dbx-settings-theme-head">
              <span>Theme</span>
              <div className="dbx-settings-theme-actions">
                <button type="button" title="Import theme" onClick={() => importRef.current?.click()}>
                  <Upload size={14} />
                </button>
                <button type="button" title="Export theme" onClick={exportTheme}>
                  <Download size={14} />
                </button>
                <input
                  ref={importRef}
                  type="file"
                  accept="application/json"
                  hidden
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) importTheme(file);
                    e.target.value = '';
                  }}
                />
              </div>
            </div>
            <select
              className="dbx-settings-select"
              value={theme.preset ?? 'Default'}
              onChange={(e) => updateSettings({ theme: applyThemePreset(theme, e.target.value) })}
            >
              {PRESET_THEMES.map((t) => (
                <option key={t.value} value={t.value}>{t.label}</option>
              ))}
            </select>

            <div className="dbx-settings-field-label">Preview colors in</div>
            <div className="dbx-settings-preview-modes">
              <button
                type="button"
                className={(theme.previewMode ?? 'light') === 'light' ? 'is-active' : ''}
                onClick={() => updateSettings({ theme: applyPreviewMode(theme, 'light') })}
              >
                <Sun size={13} /> Light mode
              </button>
              <button
                type="button"
                className={theme.previewMode === 'dark' ? 'is-active' : ''}
                onClick={() => updateSettings({ theme: applyPreviewMode(theme, 'dark') })}
              >
                <Moon size={13} /> Dark mode
              </button>
            </div>

            <div className="dbx-settings-subtabs">
              <button type="button" className={themeSubTab === 'interface' ? 'is-active' : ''} onClick={() => setThemeSubTab('interface')}>Interface</button>
              <button type="button" className={themeSubTab === 'palette' ? 'is-active' : ''} onClick={() => setThemeSubTab('palette')}>Color palette</button>
            </div>

            {themeSubTab === 'interface' && (
              <>
                <SectionTitle title="CANVAS" />
                <ColorRow
                  label="Background"
                  value={theme.canvasBg ?? '#FAFAF8'}
                  onChange={(val) => patchTheme({ canvasBg: val })}
                />

                <SectionTitle title="WIDGET" />
                <ColorRow label="Background" value={theme.widgetBg ?? '#FFFFFF'} onChange={(val) => patchTheme({ widgetBg: val })} />
                <ColorRow label="Border" value={theme.widgetBorder ?? 'Auto'} onChange={(val) => patchTheme({ widgetBorder: val })} />
                <ColorRow label="Selection" value={theme.selectionColor ?? '#2272B4'} onChange={(val) => patchTheme({ selectionColor: val })} />
                <SliderRow label="Corner radius" value={theme.cornerRadius ?? 4} min={0} max={24} onChange={(val) => patchTheme({ cornerRadius: val })} />
                <SliderRow label="Padding" value={theme.padding ?? 8} min={0} max={24} onChange={(val) => patchTheme({ padding: val })} />
                <SliderRow label="Margin" value={theme.margin ?? 8} min={0} max={24} onChange={(val) => patchTheme({ margin: val })} />
                <SliderRow label="Shadow" value={theme.shadow ?? 0} min={0} max={12} onChange={(val) => patchTheme({ shadow: val })} />
                <SegmentedRow
                  label="Title alignment"
                  value={theme.titleAlignment ?? 'left'}
                  options={[
                    { value: 'left', icon: <AlignLeft size={14} /> },
                    { value: 'center', icon: <AlignCenter size={14} /> },
                    { value: 'right', icon: <AlignRight size={14} /> },
                  ]}
                  onChange={(val) => patchTheme({ titleAlignment: val as DashboardTheme['titleAlignment'] })}
                />

                <SectionTitle title="FONTS" />
                <div className="dbx-settings-font-targets">
                  {FONT_TARGETS.map((target) => (
                    <button
                      key={target.value}
                      type="button"
                      className={fontTarget === target.value ? 'is-active' : ''}
                      onClick={() => {
                        setFontTarget(target.value);
                        patchTheme({ fontTarget: target.value });
                      }}
                    >
                      {target.label}
                    </button>
                  ))}
                </div>
                <div className="dbx-settings-font-row">
                  <select
                    className="dbx-settings-select"
                    value={currentFont.family ?? 'Auto'}
                    onChange={(e) => patchFont({ family: e.target.value })}
                  >
                    {FONT_FAMILIES.map((f) => (
                      <option key={f.value} value={f.value}>{f.label}</option>
                    ))}
                  </select>
                  <select
                    className="dbx-settings-select dbx-settings-select-sm"
                    value={String(currentFont.size ?? 13)}
                    onChange={(e) => patchFont({ size: Number(e.target.value) })}
                  >
                    {FONT_SIZES.map((size) => (
                      <option key={size} value={size}>{size}</option>
                    ))}
                  </select>
                </div>
                <div className="dbx-settings-font-row">
                  <select
                    className="dbx-settings-select"
                    value={currentFont.weight ?? 'Regular'}
                    onChange={(e) => patchFont({ weight: e.target.value })}
                  >
                    {FONT_WEIGHTS.map((w) => (
                      <option key={w.value} value={w.value}>{w.label}</option>
                    ))}
                  </select>
                  <label className="dbx-settings-font-color" title="Font color">
                    <span>A</span>
                    <input
                      type="color"
                      value={!currentFont.color || currentFont.color === 'Auto' ? '#111827' : currentFont.color}
                      onChange={(e) => patchFont({ color: e.target.value })}
                    />
                  </label>
                  <button
                    type="button"
                    className="dbx-settings-icon-btn"
                    title="Reset font"
                    onClick={() => patchFont({ family: 'Auto', size: 13, weight: 'Regular', color: 'Auto' })}
                  >
                    <RotateCcw size={13} />
                  </button>
                </div>

                <SectionTitle title="VISUALIZATION" />
                <ColorRow label="Axis color" value={theme.axisColor ?? 'Auto'} onChange={(val) => patchTheme({ axisColor: val })} />
                <ColorRow label="Grid color" value={theme.gridColor ?? 'Auto'} onChange={(val) => patchTheme({ gridColor: val })} />

                <SectionTitle title="TEXTBOX" />
                <SegmentedRow
                  label="Vertical alignment"
                  value={theme.verticalAlignment ?? 'top'}
                  options={[
                    { value: 'top', icon: <AlignTopIcon /> },
                    { value: 'center', icon: <AlignCenterVertIcon /> },
                    { value: 'bottom', icon: <AlignBottomIcon /> },
                  ]}
                  onChange={(val) => patchTheme({ verticalAlignment: val as DashboardTheme['verticalAlignment'] })}
                />
              </>
            )}

            {themeSubTab === 'palette' && (
              <div className="dbx-settings-palettes">
                {COLOR_PALETTES.map((p) => (
                  <button
                    key={p.name}
                    type="button"
                    className="dbx-settings-palette"
                    onClick={() => patchTheme({ palette: p.colors })}
                  >
                    <span>{p.name}</span>
                    <span className="dbx-settings-palette-swatches">
                      {p.colors.map((c) => (
                        <span key={c} style={{ background: c }} />
                      ))}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </>
        )}

        {topTab === 'general' && (
          <>
            <div className="dbx-settings-field-label">Locale</div>
            <select
              className="dbx-settings-select"
              value={settings.locale ?? 'en-US'}
              onChange={(e) => updateSettings({ locale: e.target.value })}
            >
              {LOCALES.map((l) => (
                <option key={l.value} value={l.value}>{l.label}</option>
              ))}
            </select>

            <SectionTitle title="CANVAS GRID" />
            <label className="dbx-settings-check">
              <input
                type="checkbox"
                checked={settings.showGridLines ?? true}
                onChange={(e) => updateSettings({ showGridLines: e.target.checked })}
              />
              Show grid lines while editing
            </label>
            <SliderRow label="Grid columns" value={settings.gridCols ?? 12} min={6} max={24} onChange={(val) => updateSettings({ gridCols: val })} />
            <SliderRow label="Row height (px)" value={settings.gridRowHeight ?? 40} min={10} max={80} onChange={(val) => updateSettings({ gridRowHeight: val })} />
            <SliderRow label="Min widget rows" value={settings.minWidgetHeight ?? 1} min={1} max={10} onChange={(val) => updateSettings({ minWidgetHeight: val })} />

            <SectionTitle title="FILTERS" />
            {(['instant', 'button'] as const).map((mode) => (
              <label key={mode} className="dbx-settings-check">
                <input
                  type="radio"
                  name="filterMode"
                  value={mode}
                  checked={(settings.filterApplyMode ?? 'instant') === mode}
                  onChange={() => updateSettings({ filterApplyMode: mode })}
                />
                {mode === 'instant' ? 'Apply instantly on change' : 'Apply with explicit button'}
              </label>
            ))}

            <SectionTitle title="TAGS" />
            {tags.map((tag, i) => (
              <div key={i} className="dbx-settings-tag">
                <span>{tag.key}: <strong>{tag.value}</strong></span>
                <button type="button" onClick={() => removeTag(i)} aria-label={`Remove ${tag.key}`}>
                  <Trash2 size={12} />
                </button>
              </div>
            ))}
            <div className="dbx-settings-tag-form">
              <input placeholder="Key" value={newTagKey} onChange={(e) => setNewTagKey(e.target.value)} />
              <input placeholder="Value" value={newTagVal} onChange={(e) => setNewTagVal(e.target.value)} />
              <button type="button" className="dbx-dash-primary-btn" onClick={addTag} aria-label="Add tag">
                <Plus size={12} />
              </button>
            </div>

            <SectionTitle title="GENIE" />
            <label className="dbx-settings-check">
              <input
                type="checkbox"
                checked={settings.genieEnabled ?? false}
                onChange={(e) => updateSettings({ genieEnabled: e.target.checked })}
              />
              Enable Genie natural language queries
            </label>
            {settings.genieEnabled && (
              <input
                className="dbx-settings-text"
                value={settings.genieSpaceUrl ?? ''}
                onChange={(e) => updateSettings({ genieSpaceUrl: e.target.value })}
                placeholder="Genie Space URL (https://...)"
              />
            )}
          </>
        )}
      </div>
    </DashboardSidePanel>
  );
}
