/**
 * TableWidget — interactive data table component with pagination, live search, sorting, column filtering, and custom header titles.
 */

import { useState, useMemo, useEffect, useRef } from 'react';
import { useTableSearch } from '@/modules/dashboards/components/widgets/TableSearchContext';
import { useDashboardStore } from '@/modules/dashboards/stores/dashboardStore';
import { useDatasetQuery } from '@/modules/dashboards/hooks/useDashboard';
import { filterRows } from '@/modules/dashboards/utils/filterUtils';
import type { Widget } from '@/types/dashboard';
import { Search, ChevronLeft, ChevronRight } from 'lucide-react';
import {
  isDarkTheme,
  mergeDashboardTheme,
  themeMutedColor,
  themePaint,
  themeTextColor,
} from '@/modules/dashboards/utils/dashboardTheme';

interface Props {
  widget: Widget;
}

function getColumnTitle(col: string, cfg: any): string {
  const found = cfg?.seriesTitles?.find((st: any) => st.field === col);
  if (found?.title) return found.title;
  return col;
}

function getContrastColor(colorStr?: string): string {
  if (!colorStr) return '#334155';
  const str = colorStr.trim().toLowerCase();
  if (str === 'transparent' || str === 'inherit' || str === 'initial') return '#334155';
  if (str === 'white' || str === '#fff' || str === '#ffffff') return '#334155';
  if (str === 'black' || str === '#000' || str === '#000000') return '#ffffff';

  const rgbMatch = str.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
  if (rgbMatch) {
    const r = parseInt(rgbMatch[1], 10);
    const g = parseInt(rgbMatch[2], 10);
    const b = parseInt(rgbMatch[3], 10);
    const yiq = (r * 299 + g * 587 + b * 114) / 1000;
    return yiq >= 135 ? '#334155' : '#ffffff';
  }

  const cleanHex = str.replace('#', '').trim();
  let r = 241, g = 245, b = 249;
  if (cleanHex.length === 3 || cleanHex.length === 4) {
    r = parseInt(cleanHex[0] + cleanHex[0], 16);
    g = parseInt(cleanHex[1] + cleanHex[1], 16);
    b = parseInt(cleanHex[2] + cleanHex[2], 16);
  } else if (cleanHex.length >= 6) {
    r = parseInt(cleanHex.substring(0, 2), 16);
    g = parseInt(cleanHex.substring(2, 4), 16);
    b = parseInt(cleanHex.substring(4, 6), 16);
  } else {
    return '#334155';
  }

  if (isNaN(r) || isNaN(g) || isNaN(b)) return '#334155';
  const yiq = (r * 299 + g * 587 + b * 114) / 1000;
  return yiq >= 135 ? '#334155' : '#ffffff';
}

export default function TableWidget({ widget }: Props) {
  const { activeDashboard, filterState, paramState } = useDashboardStore();
  const theme = mergeDashboardTheme(activeDashboard?.settings?.theme);
  const dark = isDarkTheme(theme);
  const surface = themePaint(theme.widgetBg, '#ffffff');
  const text = themeTextColor(theme, '#1e293b');
  const muted = themeMutedColor(theme);
  const chromeBg = dark ? '#1E293B' : '#f8fafc';
  const border = dark ? '#334155' : '#e2e8f0';
  const hoverBg = dark ? '#334155' : '#f8fafc';
  const cfg = widget.chartConfig;
  const dataset = activeDashboard?.datasets.find((d) => d.id === cfg?.datasetId);
  const [searchTerm, setSearchTerm] = useState('');
  const [currentPage, setCurrentPage] = useState(1);
  const tableSearch = useTableSearch();
  const searchInputRef = useRef<HTMLInputElement>(null);
  const searchOpen = tableSearch?.open ?? false;

  const { data: queryResult, isLoading } = useDatasetQuery(
    cfg?.datasetId,
    paramState as any,
    filterState as any,
    !!cfg?.datasetId,
    dataset?.sql
  );

  const rawCols = queryResult?.columns ?? [];
  const selectedCols = (cfg?.yFields && cfg.yFields.length > 0) ? cfg.yFields : rawCols;
  const visibleCols = useMemo(() => {
    return selectedCols.filter((c) => rawCols.includes(c));
  }, [selectedCols, rawCols]);

  const sortedRows = useMemo(() => {
    if (!queryResult?.rows) return [];
    const baseRows = filterRows(queryResult.rows, activeDashboard?.widgets, filterState, cfg?.datasetId, widget.pageId);
    const rows = [...baseRows];
    const sortField = cfg?.xAxis?.sortByField;
    const sortOrder = cfg?.xAxis?.sortByOrder ?? 'asc';

    if (!sortField) return rows;

    return rows.sort((a, b) => {
      const valA = a[sortField];
      const valB = b[sortField];
      if (valA === valB) return 0;
      if (valA === null || valA === undefined) return 1;
      if (valB === null || valB === undefined) return -1;
      const numA = Number(valA);
      const numB = Number(valB);
      if (!isNaN(numA) && !isNaN(numB)) {
        return sortOrder === 'desc' ? numB - numA : numA - numB;
      }
      const comp = String(valA).localeCompare(String(valB), undefined, { numeric: true, sensitivity: 'base' });
      return sortOrder === 'desc' ? -comp : comp;
    });
  }, [queryResult?.rows, cfg?.xAxis?.sortByField, cfg?.xAxis?.sortByOrder, activeDashboard?.widgets, filterState, cfg?.datasetId, widget.pageId]);

  const filteredRows = useMemo(() => {
    if (!searchTerm.trim()) return sortedRows;
    const term = searchTerm.toLowerCase();
    return sortedRows.filter((r) =>
      visibleCols.some((col) => String(r[col] ?? '').toLowerCase().includes(term))
    );
  }, [sortedRows, visibleCols, searchTerm]);

  const pageSize = cfg?.pageSize ?? 25;
  const totalPages = Math.max(1, Math.ceil(filteredRows.length / pageSize));
  const activePage = Math.min(currentPage, totalPages);

  const paginatedRows = useMemo(() => {
    const start = (activePage - 1) * pageSize;
    return filteredRows.slice(start, start + pageSize);
  }, [filteredRows, activePage, pageSize]);

  useEffect(() => {
    if (searchOpen) searchInputRef.current?.focus();
    if (!searchOpen && searchTerm) {
      setSearchTerm('');
      setCurrentPage(1);
    }
  }, [searchOpen]);

  if (isLoading) {
    return <div style={{ padding: 16, fontSize: '0.8rem', color: 'var(--color-text-muted)' }}>Loading table data…</div>;
  }

  if (!queryResult) {
    return <div style={{ padding: 16, fontSize: '0.78rem', color: 'var(--color-text-muted)' }}>No data</div>;
  }

  const showSearch = (cfg?.showSearch ?? true) && searchOpen;
  const showRowNumbers = cfg?.showRowNumbers ?? false;
  const wrapText = cfg?.wrapText ?? false;

  const titleRowBg = cfg?.titleRowBg ?? cfg?.headerBg ?? cfg?.headerBackgroundColor;
  const headerBg = titleRowBg || (dark ? '#334155' : '#f1f5f9');
  const autoTextColor = titleRowBg ? getContrastColor(titleRowBg) : (dark ? '#F8FAFC' : '#334155');
  const headerTextColor = cfg?.titleRowColor ?? cfg?.headerColor ?? autoTextColor;
  const isDarkHeader = autoTextColor === '#ffffff' || dark;
  const rowNumberHeaderColor = isDarkHeader ? 'rgba(255, 255, 255, 0.75)' : '#64748b';

  const headerFontSize =
    cfg?.headerFontSize === 'small' ? '0.70rem' : cfg?.headerFontSize === 'large' ? '0.84rem' : '0.76rem';
  const headerFontWeight =
    cfg?.headerFontWeight === 'normal' ? 400 : cfg?.headerFontWeight === 'medium' ? 500 : 600;
  const headerTextTransform = cfg?.headerTextTransform ?? 'none';
  const headerAlignment = cfg?.headerAlignment ?? 'left';

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', overflow: 'hidden', background: surface }}>
      {/* Search Bar */}
      {showSearch && (
        <div style={{ padding: '0 0 2px', display: 'flex', alignItems: 'center', flexShrink: 0 }}>
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 4,
              width: 156,
              maxWidth: '100%',
              height: 22,
              padding: '0 6px',
              border: `1px solid ${border}`,
              borderRadius: 4,
              background: chromeBg,
            }}
          >
            <Search size={11} style={{ color: muted, flexShrink: 0 }} />
            <input
              ref={searchInputRef}
              type="text"
              value={searchTerm}
              onChange={(e) => {
                setSearchTerm(e.target.value);
                setCurrentPage(1);
              }}
              placeholder="Search..."
              style={{
                width: '100%',
                border: 'none',
                background: 'transparent',
                fontSize: '0.70rem',
                color: text,
                outline: 'none',
              }}
            />
          </div>
        </div>
      )}

      {/* Table Surface */}
      <div style={{ flex: 1, overflow: 'auto', minHeight: 0 }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.76rem', color: text }}>
          <thead style={{ position: 'sticky', top: 0, background: headerBg, zIndex: 2 }}>
            <tr>
              {showRowNumbers && (
                <th style={{
                  padding: '6px 8px',
                  width: 36,
                  textAlign: 'center',
                  fontWeight: headerFontWeight,
                  fontSize: headerFontSize,
                  borderBottom: 'none',
                  color: rowNumberHeaderColor,
                  background: headerBg,
                }}>
                  #
                </th>
              )}
              {visibleCols.map((col) => (
                <th key={col} style={{
                  padding: '6px 10px',
                  textAlign: headerAlignment,
                  fontWeight: headerFontWeight,
                  fontSize: headerFontSize,
                  textTransform: headerTextTransform,
                  borderBottom: 'none',
                  color: headerTextColor,
                  background: headerBg,
                  whiteSpace: 'nowrap',
                }}>
                  {getColumnTitle(col, cfg)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {paginatedRows.map((row, i) => {
              const rowIndex = (activePage - 1) * pageSize + i + 1;
              return (
                <tr
                  key={i}
                  style={{ borderBottom: `1px solid ${border}` }}
                  onMouseEnter={(e) => (e.currentTarget.style.background = hoverBg)}
                  onMouseLeave={(e) => (e.currentTarget.style.background = '')}
                >
                  {showRowNumbers && (
                    <td style={{ padding: '5px 8px', textAlign: 'center', color: '#94a3b8', fontSize: '0.7rem' }}>
                      {rowIndex}
                    </td>
                  )}
                  {visibleCols.map((col) => (
                    <td key={col} style={{
                      padding: '5px 10px',
                      whiteSpace: wrapText ? 'normal' : 'nowrap',
                      maxWidth: wrapText ? undefined : 220,
                      overflow: wrapText ? undefined : 'hidden',
                      textOverflow: wrapText ? undefined : 'ellipsis',
                      wordBreak: wrapText ? 'break-word' : undefined,
                    }}>
                      {String(row[col] ?? '')}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Pagination Footer */}
      <div style={{
        padding: '4px 10px',
        borderTop: `1px solid ${border}`,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        background: chromeBg,
        fontSize: '0.71rem',
        color: muted,
        flexShrink: 0,
      }}>
        <span>
          Showing {filteredRows.length > 0 ? (activePage - 1) * pageSize + 1 : 0} to {Math.min(activePage * pageSize, filteredRows.length)} of {filteredRows.length} rows
        </span>
        <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
          <button
            onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
            disabled={activePage <= 1}
            style={{
              padding: '2px 4px',
              border: `1px solid ${border}`,
              borderRadius: 4,
              background: activePage <= 1 ? chromeBg : surface,
              color: activePage <= 1 ? muted : text,
              cursor: activePage <= 1 ? 'not-allowed' : 'pointer',
              display: 'flex',
              alignItems: 'center',
            }}
          >
            <ChevronLeft size={13} />
          </button>
          <span style={{ fontWeight: 600, color: text }}>
            {activePage} / {totalPages}
          </span>
          <button
            onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
            disabled={activePage >= totalPages}
            style={{
              padding: '2px 4px',
              border: `1px solid ${border}`,
              borderRadius: 4,
              background: activePage >= totalPages ? chromeBg : surface,
              color: activePage >= totalPages ? muted : text,
              cursor: activePage >= totalPages ? 'not-allowed' : 'pointer',
              display: 'flex',
              alignItems: 'center',
            }}
          >
            <ChevronRight size={13} />
          </button>
        </div>
      </div>
    </div>
  );
}
