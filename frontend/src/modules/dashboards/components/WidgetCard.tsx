/**
 * WidgetCard — wrapper for every widget on the canvas.
 * Provides drag handle, title, context menu, selection border.
 * Reference: Databricks dashboard widget card with kebab menu.
 */

import { useState } from 'react';
import { MoreVertical, Copy, Trash2, GripVertical, Download, Search } from 'lucide-react';
import { useDashboardStore } from '@/modules/dashboards/stores/dashboardStore';
import type { DashboardTheme, Widget } from '@/types/dashboard';
import { mergeDashboardTheme, themePaint, themeTextColor } from '@/modules/dashboards/utils/dashboardTheme';
import { TableSearchContext } from '@/modules/dashboards/components/widgets/TableSearchContext';

interface Props {
  widget: Widget;
  children: React.ReactNode;
}

const FONT_WEIGHTS: Record<string, number> = {
  Regular: 400,
  Medium: 500,
  Semibold: 600,
  Bold: 700,
};

function widgetTitleFontStyle(theme?: DashboardTheme): React.CSSProperties {
  const font = theme?.fonts?.title ?? theme?.fonts?.default;
  if (!font) return {};
  return {
    fontFamily: font.family && font.family !== 'Auto' ? font.family : undefined,
    fontSize: typeof font.size === 'number' ? font.size : undefined,
    fontWeight: font.weight ? FONT_WEIGHTS[font.weight] : undefined,
    color: font.color && font.color !== 'Auto' ? font.color : undefined,
  };
}

export default function WidgetCard({ widget, children }: Props) {
  const { activeDashboard, editMode, selectedWidgetId, setSelectedWidget, deleteWidget, cloneWidget } = useDashboardStore();
  const [openMenu, setOpenMenu] = useState(false);
  const [tableSearchOpen, setTableSearchOpen] = useState(false);
  const theme = mergeDashboardTheme(activeDashboard?.settings?.theme);

  const isSelected = selectedWidgetId === widget.id;
  function stopDragPropagation(e: React.MouseEvent | React.TouchEvent) {
    e.stopPropagation();
  }

  const isCounter = widget.chartConfig?.chartType === 'counter';
  const isTable = widget.chartConfig?.chartType === 'table';
  const showTableSearch = isTable && (widget.chartConfig?.showSearch ?? true);
  const cardClass = [
    'dbx-widget-card',
    editMode ? 'is-edit' : 'is-view',
    isSelected && editMode ? 'is-selected' : '',
  ].filter(Boolean).join(' ');

  return (
    <TableSearchContext.Provider value={{ open: tableSearchOpen, setOpen: setTableSearchOpen }}>
    <div
      className={cardClass}
      style={{
        background: themePaint(theme.widgetBg, '#fff'),
        borderRadius: `${theme.cornerRadius ?? 0}px`,
        borderColor: isSelected && editMode
          ? (theme.selectionColor ?? '#2272B4')
          : themePaint(theme.widgetBorder, 'transparent'),
        borderWidth: isSelected && editMode ? 2 : (theme.widgetBorder && theme.widgetBorder !== 'Auto' ? 1 : 0),
        boxShadow: theme.shadow ? `0 ${theme.shadow}px ${theme.shadow * 2 + 1}px rgba(0,0,0,0.12)` : 'none',
      }}
      onClick={() => editMode && setSelectedWidget(widget.id)}
    >
      {editMode && (
        <>
          <div className="widget-drag-handle" style={{
            position: 'absolute',
            top: 0,
            left: 24,
            right: 24,
            height: 8,
            cursor: 'grab',
            zIndex: 5,
          }} />
          <div className="widget-drag-handle" style={{
            position: 'absolute',
            bottom: 0,
            left: 24,
            right: 24,
            height: 8,
            cursor: 'grab',
            zIndex: 5,
          }} />
          <div className="widget-drag-handle" style={{
            position: 'absolute',
            left: 0,
            top: 24,
            bottom: 24,
            width: 8,
            cursor: 'grab',
            zIndex: 5,
          }} />
          <div className="widget-drag-handle" style={{
            position: 'absolute',
            right: 0,
            top: 24,
            bottom: 24,
            width: 8,
            cursor: 'grab',
            zIndex: 5,
          }} />
        </>
      )}

      {/* Card header */}
      {(editMode || (widget.title && widget.title.trim() !== '')) && (
        <div style={{
          display: 'flex',
          alignItems: 'center',
          gap: 6,
          padding: '6px 10px 4px',
          flexShrink: 0,
          minHeight: 30,
        }}>
          {editMode && isSelected && (
            <div
              className="widget-drag-handle"
              style={{
                cursor: 'grab',
                color: 'var(--color-text-subtle)',
                display: 'flex',
                alignItems: 'center',
                flexShrink: 0,
              }}
            >
              <GripVertical size={13} />
            </div>
          )}

          <div style={{ display: 'flex', alignItems: 'center', gap: 4, flex: 1, minWidth: 0 }}>
            <span
              className="dbx-widget-title"
              style={{
                textAlign: theme.titleAlignment ?? (isCounter ? 'center' : 'left'),
                color: themeTextColor(theme),
                ...widgetTitleFontStyle(theme),
              }}
            >
              {widget.title ?? ''}
            </span>
            {showTableSearch && (
              <button
                type="button"
                className={`dbx-table-search-btn${tableSearchOpen ? ' is-open' : ''}`}
                title="Search table"
                onClick={(e) => {
                  e.stopPropagation();
                  setTableSearchOpen((open) => !open);
                }}
              >
                <Search size={13} />
              </button>
            )}
          </div>

          {editMode && isSelected && (
            <div style={{ position: 'relative', flexShrink: 0 }} onClick={(e) => e.stopPropagation()}>
              <button
                className="btn-icon"
                style={{ opacity: 0.5, padding: '2px' }}
                onClick={() => setOpenMenu(!openMenu)}
              >
                <MoreVertical size={13} />
              </button>
              {openMenu && (
                <div className="dropdown-menu" style={{ right: 0, top: 26, minWidth: 140, zIndex: 300 }}>
                  <button className="dropdown-item" onClick={() => { setOpenMenu(false); cloneWidget(widget.id); }}>
                    <Copy size={12} style={{ marginRight: 6 }} /> Clone widget
                  </button>
                  <button className="dropdown-item" onClick={() => { setOpenMenu(false); }}>
                    <Download size={12} style={{ marginRight: 6 }} /> Download PNG
                  </button>
                  <div className="dropdown-divider" />
                  <button className="dropdown-item dropdown-item-danger" onClick={() => { setOpenMenu(false); deleteWidget(widget.id); }}>
                    <Trash2 size={12} style={{ marginRight: 6 }} /> Delete
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Widget content */}
      <div
        className="widget-content-interactive"
        style={{
          flex: 1,
          overflow: 'hidden',
          position: 'relative',
          borderRadius: theme?.cornerRadius !== undefined ? `0 0 ${theme.cornerRadius}px ${theme.cornerRadius}px` : '0 0 var(--radius-lg) var(--radius-lg)',
          padding: isTable ? '2px 4px 0' : (theme?.padding !== undefined ? `${theme.padding}px` : undefined),
        }}
        onMouseDown={stopDragPropagation}
        onTouchStart={stopDragPropagation}
        onPointerDown={stopDragPropagation as any}
      >
        {children}
      </div>

    </div>
    </TableSearchContext.Provider>
  );
}

