import type { Widget } from '@/types/dashboard';

export function getWidgetEmptyMessage(widget: Widget): string | null {
  if (widget.widgetType === 'filter') {
    if (!widget.filterConfig?.field) return 'Choose a field to configure this filter.';
    return null;
  }

  if (widget.widgetType === 'html') {
    const html = (widget.content ?? '').trim();
    if (!html) return 'Add HTML content to display this widget.';
    return null;
  }

  if (widget.widgetType === 'text' || widget.widgetType === 'image') {
    if (!(widget.content ?? '').trim()) return 'Add content to display this widget.';
    return null;
  }

  const cfg = widget.chartConfig;
  if (!cfg?.datasetId) return 'Select a dataset to display this widget.';

  const chartType = cfg.chartType ?? 'bar';
  const hasX = Boolean(cfg.xField);
  const hasY = Boolean(cfg.yFields && cfg.yFields.length > 0);
  const hasY2 = Boolean(cfg.y2Fields && cfg.y2Fields.length > 0);

  if (chartType === 'table') return null;
  if (chartType === 'counter') {
    return hasY ? null : 'Add a metric field to display this counter.';
  }
  if (chartType === 'pivot' || chartType === 'cohort') {
    return hasX && cfg.colorField && hasY
      ? null
      : 'Add row, column, and value fields to display this pivot.';
  }
  if (chartType === 'histogram') {
    return hasX ? null : 'Add a field to display this histogram.';
  }
  if (chartType === 'sankey') {
    return hasX && hasY && hasY2
      ? null
      : 'Add source, target, and value fields to display this chart.';
  }
  if (chartType === 'combo') {
    return hasX && (hasY || hasY2)
      ? null
      : 'Add X and Y fields to display this chart.';
  }
  if (!hasX || !hasY) return 'Add X and Y fields to display this chart.';
  return null;
}
