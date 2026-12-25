/**
 * Utility functions for evaluating and applying dashboard filters across dataset rows.
 */

import type { Widget, FilterValue } from '@/types/dashboard';
import { rowOverlapsRange } from '@/modules/dashboards/utils/timeRange';

export function buildDefaultFilterState(widgets: Widget[] | undefined): Record<string, FilterValue> {
  const state: Record<string, FilterValue> = {};
  for (const widget of widgets ?? []) {
    if (widget.widgetType !== 'filter' || !widget.filterConfig) continue;
    const defaultValue = widget.filterConfig.defaultValue;
    if (defaultValue === undefined || defaultValue === null || defaultValue === '') continue;
    if (Array.isArray(defaultValue) && defaultValue.every((value) => value === '' || value == null)) continue;
    state[widget.id] = defaultValue as FilterValue;
  }
  return state;
}

function resolveFilterValue(
  widget: Widget,
  filterState: Record<string, FilterValue> | undefined,
): FilterValue | undefined {
  if (filterState && Object.prototype.hasOwnProperty.call(filterState, widget.id)) {
    return filterState[widget.id];
  }
  return widget.filterConfig?.defaultValue as FilterValue | undefined;
}

export function filterRows(
  rows: Record<string, unknown>[] | undefined,
  widgets: Widget[] | undefined,
  filterState: Record<string, FilterValue> | undefined,
  targetDatasetId?: string,
  targetPageId?: string,
): Record<string, unknown>[] {
  if (!rows || rows.length === 0) return [];
  if (!widgets || widgets.length === 0) return rows;

  // Identify all active filter widgets applicable to this dataset
  const activeFilterWidgets = widgets.filter((w) => {
    if (w.widgetType !== 'filter' || !w.filterConfig?.field) return false;
    const cfg = w.filterConfig;

    // Page-scoped filters only affect widgets on the same page.
    if (targetPageId && cfg.scope !== 'global' && w.pageId !== targetPageId) return false;

    // If targetDatasetId is provided, check if filter is linked to it (empty datasetIds = applies to all)
    if (targetDatasetId && cfg.datasetIds && cfg.datasetIds.length > 0) {
      if (!cfg.datasetIds.includes(targetDatasetId)) return false;
    }

    const val = resolveFilterValue(w, filterState);
    if (val === null || val === undefined || val === '') return false;
    if (Array.isArray(val) && val.length === 0) return false;
    return true;
  });

  if (activeFilterWidgets.length === 0) return rows;

  return rows.filter((row) => {
    return activeFilterWidgets.every((fw) => {
      const cfg = fw.filterConfig!;
      const field = cfg.field!;
      const filterVal = resolveFilterValue(fw, filterState);
      const rowVal = row[field];

      if (rowVal === undefined || rowVal === null) return false;

      switch (cfg.filterType) {
        case 'single_value': {
          if (!filterVal) return true;
          return String(rowVal).trim().toLowerCase() === String(filterVal).trim().toLowerCase();
        }

        case 'multi_value': {
          if (!Array.isArray(filterVal) || filterVal.length === 0) return true;
          const rowStr = String(rowVal).trim().toLowerCase();
          return filterVal.some((v) => String(v).trim().toLowerCase() === rowStr);
        }

        case 'date_picker': {
          if (!filterVal || typeof filterVal !== 'string') return true;
          const rowDateStr = String(rowVal).split('T')[0];
          return rowDateStr === filterVal;
        }

        case 'date_range': {
          if (!Array.isArray(filterVal) || filterVal.length < 2) return true;
          const [start, end] = filterVal as [string, string];
          return rowOverlapsRange(rowVal, start, end);
        }

        case 'text_entry': {
          if (!filterVal || typeof filterVal !== 'string') return true;
          const search = filterVal.trim().toLowerCase();
          const target = String(rowVal).toLowerCase();
          if (cfg.matchMode === 'exact') return target === search;
          if (cfg.matchMode === 'starts_with') return target.startsWith(search);
          return target.includes(search);
        }

        case 'range_slider': {
          if (!Array.isArray(filterVal) || filterVal.length < 2) return true;
          const [min, max] = filterVal as [number, number];
          const num = Number(rowVal);
          if (isNaN(num)) return true;
          return num >= min && num <= max;
        }

        default:
          return true;
      }
    });
  });
}
