/**
 * DashboardCanvas — react-grid-layout surface.
 * 12-col grid, rowHeight=40, drag+resize in edit mode.
 * react-grid-layout v2 reads size from gridConfig. Top-level cols,
 * rowHeight, and margin are ignored and fall back to a 150px row.
 */

import { useCallback, useRef, useState, useEffect } from 'react';
import GridLayout from 'react-grid-layout';
import type { Layout } from 'react-grid-layout';
import { useDashboardStore } from '@/modules/dashboards/stores/dashboardStore';
import WidgetCard from './WidgetCard';
import PlotlyWidget from './widgets/PlotlyWidget';
import CounterWidget from './widgets/CounterWidget';
import TableWidget from './widgets/TableWidget';
import PivotWidget from './widgets/PivotWidget';
import HtmlWidget from './widgets/HtmlWidget';
import FilterWidget from './filters/FilterWidget';
import type { Widget } from '@/types/dashboard';
import { mergeDashboardTheme, themePaint } from '@/modules/dashboards/utils/dashboardTheme';
import { getWidgetEmptyMessage } from '@/modules/dashboards/utils/widgetReady';
import WidgetEmptyState from './WidgetEmptyState';

import 'react-grid-layout/css/styles.css';
import 'react-resizable/css/styles.css';

const RESIZE_HANDLES: Array<'n' | 's' | 'e' | 'w' | 'ne' | 'nw' | 'se' | 'sw'> = ['n', 's', 'e', 'w', 'ne', 'nw', 'se', 'sw'];

function useContainerWidth(ref: React.RefObject<HTMLDivElement | null>, editMode: boolean) {
  const [width, setWidth] = useState(1200);
  useEffect(() => {
    if (!ref.current) return;
    const padding = 8;
    const ro = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect.width;
      if (w) setWidth(w);
    });
    ro.observe(ref.current);
    setWidth((ref.current.offsetWidth - padding) || 1200);
    return () => ro.disconnect();
  }, [ref, editMode]);
  return width;
}

function WidgetRenderer({ widget }: { widget: Widget }) {
  const emptyMessage = getWidgetEmptyMessage(widget);
  if (emptyMessage) {
    return <WidgetEmptyState widgetId={widget.id} message={emptyMessage} />;
  }
  if (widget.widgetType === 'filter') {
    return <FilterWidget widget={widget} />;
  }
  if (widget.widgetType === 'html') {
    return <HtmlWidget widget={widget} />;
  }
  if (widget.widgetType !== 'chart') {
    return (
      <div style={{ padding: 12, fontSize: '0.82rem', color: 'var(--color-text-muted)' }}>
        {widget.content ?? 'Widget'}
      </div>
    );
  }

  const ct = widget.chartConfig?.chartType;
  if (ct === 'counter') return <CounterWidget widget={widget} />;
  if (ct === 'table') return <TableWidget widget={widget} />;
  if (ct === 'pivot') return <PivotWidget widget={widget} />;
  return <PlotlyWidget widget={widget} />;
}

export default function DashboardCanvas() {
  const { activeDashboard, activePageId, editMode, updateLayout } = useDashboardStore();
  const containerRef = useRef<HTMLDivElement>(null);
  const containerWidth = useContainerWidth(containerRef, editMode);

  const gridCols = activeDashboard?.settings?.gridCols ?? 12;
  const gridRowHeight = activeDashboard?.settings?.gridRowHeight ?? 40;
  const minWidgetH = activeDashboard?.settings?.minWidgetHeight ?? 1;

  const page = activeDashboard?.pages.find((p) => p.id === activePageId);
  const widgets = (activeDashboard?.widgets ?? []).filter(
    (w) => w.pageId === activePageId && (w.widgetType !== 'filter' || w.filterConfig?.placement !== 'bar')
  );

  const layout = widgets.map((w) => ({
    i: w.id,
    x: w.gridItem.x,
    y: w.gridItem.y,
    w: w.gridItem.w,
    h: w.gridItem.h,
    minW: w.gridItem.minW ?? 1,
    minH: minWidgetH,
  }));

  const handleLayoutChange = useCallback((newLayout: Layout) => {
    if (!activePageId) return;
    updateLayout(activePageId, newLayout as any);
  }, [activePageId, updateLayout]);

  if (!page) {
    return (
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--color-text-muted)' }}>
        No page selected
      </div>
    );
  }

  if (widgets.length === 0 && editMode) {
    return (
      <div ref={containerRef} style={{
        flex: 1,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        color: 'var(--color-text-muted)',
        gap: 8,
      }}>
        <div style={{ fontSize: '2rem', opacity: 0.15 }}>+</div>
        <div style={{ fontSize: '0.85rem' }}>Start by adding a chart or filter to this page</div>
      </div>
    );
  }

  const theme = mergeDashboardTheme(activeDashboard?.settings?.theme);
  const canvasBackground = themePaint(theme.canvasBg, '#FAFAF8');

  const marginX = theme.margin !== undefined ? theme.margin : 8;
  const marginY = theme.margin !== undefined ? theme.margin : 8;
  const containerPaddingX = 4;
  const containerPaddingY = 4;

  return (
    <div
      ref={containerRef}
      style={{
        flex: 1,
        minWidth: 0,
        width: '100%',
        overflowY: 'auto',
        background: canvasBackground,
        padding: '4px 8px 8px',
        transition: 'background-color 0.15s',
        ['--dbx-widget-radius' as string]: `${theme.cornerRadius ?? 4}px`,
      }}
    >
      <GridLayout
        layout={layout}
        width={containerWidth}
        gridConfig={{
          cols: gridCols,
          rowHeight: gridRowHeight,
          margin: [marginX, marginY],
          containerPadding: [containerPaddingX, containerPaddingY],
        }}
        dragConfig={{
          enabled: editMode,
          handle: '.widget-drag-handle',
          cancel: '.widget-content-interactive, .js-plotly-plot, .plot-container, .modebar, .html-report-interactive, input, textarea, button, select, a',
        }}
        resizeConfig={{
          enabled: editMode,
          handles: RESIZE_HANDLES,
          handleComponent: (axis, ref) => (
            <span
              ref={ref}
              className={`react-resizable-handle react-resizable-handle-${axis}`}
            />
          ),
        }}
        onLayoutChange={handleLayoutChange}
      >
        {widgets.map((widget) => (
          <div
            key={widget.id}
            style={{
              overflow: 'visible',
              boxSizing: 'border-box',
              padding: 0,
            }}
          >
            <WidgetCard widget={widget}>
              <WidgetRenderer widget={widget} />
            </WidgetCard>
          </div>
        ))}
      </GridLayout>
    </div>
  );
}

