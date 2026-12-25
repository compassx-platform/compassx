/**
 * ChartConfigPanel — right-side configuration panel for dashboard widgets.
 * Follows SOLID principles with modular, registry-driven visualization configuration sections.
 */

import { useState } from 'react';
import {
  X, BarChart2, LineChart, PieChart, ScatterChart, Table2,
  MoreVertical, Plus, ChevronUp, ChevronDown
} from 'lucide-react';
import { useDashboardStore } from '@/modules/dashboards/stores/dashboardStore';
import type { ChartType, Widget } from '@/types/dashboard';
import DashboardSidePanel from './DashboardSidePanel';
import SectionRow from './config/common/SectionRow';
import Select from './config/common/Select';
import HtmlConfigSection from './config/sections/HtmlConfigSection';
import FilterConfigSection from './config/sections/FilterConfigSection';
import { getVisualizationConfigComponent } from './config/vizConfigRegistry';

const CHART_TYPES: { type: ChartType; label: string }[] = [
  { type: 'bar', label: 'Bar' },
  { type: 'line', label: 'Line' },
  { type: 'area', label: 'Area' },
  { type: 'scatter', label: 'Scatter' },
  { type: 'pie', label: 'Pie' },
  { type: 'counter', label: 'Counter' },
  { type: 'table', label: 'Table' },
  { type: 'pivot', label: 'Pivot' },
  { type: 'heatmap', label: 'Heatmap' },
  { type: 'histogram', label: 'Histogram' },
  { type: 'box', label: 'Box' },
  { type: 'funnel', label: 'Funnel' },
  { type: 'waterfall', label: 'Waterfall' },
  { type: 'combo', label: 'Combo' },
  { type: 'bubble', label: 'Bubble' },
  { type: 'sankey', label: 'Sankey' },
  { type: 'choropleth', label: 'Map' },
  { type: 'point_map', label: 'Point Map' },
  { type: 'cohort', label: 'Cohort' },
];

function getChartIcon(type: ChartType) {
  const size = 13;
  switch (type) {
    case 'bar':
    case 'histogram':
    case 'waterfall':
    case 'combo':
      return <BarChart2 size={size} style={{ color: 'var(--color-primary)' }} />;
    case 'line':
    case 'area':
      return <LineChart size={size} style={{ color: 'var(--color-primary)' }} />;
    case 'pie':
    case 'funnel':
      return <PieChart size={size} style={{ color: 'var(--color-primary)' }} />;
    case 'scatter':
    case 'bubble':
      return <ScatterChart size={size} style={{ color: 'var(--color-primary)' }} />;
    case 'table':
    case 'pivot':
      return <Table2 size={size} style={{ color: 'var(--color-primary)' }} />;
    default:
      return <BarChart2 size={size} style={{ color: 'var(--color-primary)' }} />;
  }
}

interface Props {
  onClose: () => void;
}

export default function ChartConfigPanel({ onClose }: Props) {
  const { activeDashboard, selectedWidgetId, updateWidget, cloneWidget, deleteWidget } = useDashboardStore();

  const [showTitleInput, setShowTitleInput] = useState(true);
  const [showDescInput, setShowDescInput] = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  const [showTableFilters, setShowTableFilters] = useState(true);
  const [showTableFilterFields, setShowTableFilterFields] = useState(false);
  const [showTableParameters, setShowTableParameters] = useState(false);
  const [showWidgetMenu, setShowWidgetMenu] = useState(false);

  const widget: Widget | undefined = activeDashboard?.widgets.find((w) => w.id === selectedWidgetId);
  if (!widget) {
    return (
      <DashboardSidePanel className="dbx-widget-panel" style={{ alignItems: 'center', justifyContent: 'center', padding: 20 }}>
        <span style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)', textAlign: 'center' }}>
          Select a widget to configure
        </span>
      </DashboardSidePanel>
    );
  }

  const datasetOptions = (activeDashboard?.datasets ?? []).map((d) => ({ value: d.id, label: d.name }));

  if (widget.widgetType === 'html') {
    return (
      <DashboardSidePanel className="dbx-widget-panel">
        <HtmlConfigSection
          widget={widget}
          datasetOptions={datasetOptions}
          updateWidget={updateWidget}
          onClose={onClose}
        />
      </DashboardSidePanel>
    );
  }

  if (widget.widgetType === 'filter') {
    return (
      <DashboardSidePanel className="dbx-widget-panel">
        <FilterConfigSection
          widget={widget}
          updateWidget={updateWidget}
          onClose={onClose}
        />
      </DashboardSidePanel>
    );
  }

  if (!widget.chartConfig) {
    return (
      <DashboardSidePanel className="dbx-widget-panel" style={{ alignItems: 'center', justifyContent: 'center', padding: 20 }}>
        <span style={{ fontSize: '0.78rem', color: 'var(--color-text-muted)', textAlign: 'center' }}>
          Select a widget to configure
        </span>
      </DashboardSidePanel>
    );
  }

  const cfg = widget.chartConfig;
  const dataset = activeDashboard?.datasets.find((d) => d.id === cfg.datasetId);
  const fieldOptions = (dataset?.schema ?? []).map((f) => ({ value: f.name, label: f.name }));
  const isTable = cfg.chartType === 'table';

  function patch(p: Partial<typeof cfg>) {
    const currentWidget = useDashboardStore.getState().activeDashboard?.widgets.find((w) => w.id === widget!.id);
    const currentCfg = currentWidget?.chartConfig ?? cfg;
    updateWidget(widget!.id, { chartConfig: { ...currentCfg, ...p } as typeof cfg });
  }

  function patchAxis(axis: 'xAxis' | 'yAxis' | 'y2Axis', p: Record<string, unknown>) {
    const currentWidget = useDashboardStore.getState().activeDashboard?.widgets.find((w) => w.id === widget!.id);
    const currentCfg = currentWidget?.chartConfig ?? cfg;
    updateWidget(widget!.id, {
      chartConfig: {
        ...currentCfg,
        [axis]: {
          ...(currentCfg as any)[axis],
          ...p,
        },
      } as typeof cfg,
    });
  }

  function getFieldType(fieldName: string): string {
    const field = dataset?.schema.find((f) => f.name === fieldName);
    return field?.type || 'string';
  }

  // Get modular configuration component from registry
  const ConfigComponent = getVisualizationConfigComponent(cfg.chartType);

  return (
    <DashboardSidePanel className="dbx-widget-panel">
      <div className="dbx-widget-panel-body">

        <div className="dbx-widget-panel-header">
          <div className="dbx-widget-panel-title-row">
            <span className="dbx-widget-panel-title">Widget</span>
            <div className="dbx-widget-panel-actions" style={{ position: 'relative' }}>
              <button
                type="button"
                className="dbx-widget-icon-btn"
                onClick={() => setShowWidgetMenu(!showWidgetMenu)}
                title="Widget actions"
              >
                <MoreVertical size={14} />
              </button>
              {showWidgetMenu && (
                <>
                  <div style={{ position: 'fixed', inset: 0, zIndex: 998 }} onClick={() => setShowWidgetMenu(false)} />
                  <div className="dbx-widget-menu" onClick={(e) => e.stopPropagation()}>
                    <button
                      type="button"
                      onClick={() => {
                        setShowWidgetMenu(false);
                        cloneWidget(widget.id);
                      }}
                    >
                      Duplicate widget
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setShowWidgetMenu(false);
                        if (widget.chartConfig) {
                          updateWidget(widget.id, {
                            chartConfig: {
                              chartType: widget.chartConfig.chartType,
                              datasetId: widget.chartConfig.datasetId,
                            },
                          });
                        }
                      }}
                    >
                      Reset config
                    </button>
                    <div style={{ height: 1, background: '#e5e7eb', margin: '4px 0' }} />
                    <button
                      type="button"
                      className="is-danger"
                      onClick={() => {
                        setShowWidgetMenu(false);
                        if (confirm('Delete this widget?')) {
                          deleteWidget(widget.id);
                          onClose();
                        }
                      }}
                    >
                      Delete widget
                    </button>
                  </div>
                </>
              )}
              <button type="button" className="dbx-widget-icon-btn" onClick={onClose} aria-label="Close widget panel">
                <X size={14} />
              </button>
            </div>
          </div>
          <div className="dbx-widget-check-row">
            <label className="dbx-widget-check">
              <input
                type="checkbox"
                checked={showTitleInput}
                onChange={(e) => setShowTitleInput(e.target.checked)}
              />
              Title
            </label>
            <label className="dbx-widget-check">
              <input
                type="checkbox"
                checked={showDescInput}
                onChange={(e) => setShowDescInput(e.target.checked)}
              />
              Description
            </label>
          </div>
          {showTitleInput && (
            <div style={{ marginTop: 8 }}>
              <input
                className="dbx-widget-input"
                value={widget.title ?? ''}
                onChange={(e) => updateWidget(widget.id, { title: e.target.value })}
                placeholder="Widget title"
              />
            </div>
          )}
          {showDescInput && (
            <div style={{ marginTop: 8 }}>
              <input
                className="dbx-widget-input"
                value={widget.content ?? ''}
                onChange={(e) => updateWidget(widget.id, { content: e.target.value })}
                placeholder="Widget description"
              />
            </div>
          )}
        </div>

        {!isTable && (
          <>
            <SectionRow
              title="Dataset"
              onPlus={() => setShowFilters(!showFilters)}
              actionText={showFilters ? 'Hide filters' : 'Show filters'}
            >
              <Select
                value={cfg.datasetId ?? ''}
                onChange={(v) => patch({ datasetId: v })}
                options={datasetOptions}
                placeholder="Select dataset..."
              />
              {showFilters && (
                <div style={{ marginTop: 8, padding: '8px', background: '#f3f4f6', borderRadius: 4 }}>
                  <span style={{ fontSize: '0.7rem', color: '#5e6c84', display: 'block', marginBottom: 2 }}>Static Filters</span>
                  {widget.staticFilters && widget.staticFilters.length > 0 ? (
                    widget.staticFilters.map((f) => (
                      <div
                        key={f.id}
                        style={{
                          fontSize: '0.72rem',
                          color: '#172b4d',
                          display: 'flex',
                          justifyContent: 'space-between',
                          padding: '2px 0',
                        }}
                      >
                        <span>{f.field}</span>
                        <span style={{ fontWeight: 600 }}>{String(f.value)}</span>
                      </div>
                    ))
                  ) : (
                    <span style={{ fontSize: '0.72rem', color: 'var(--color-text-muted)', fontStyle: 'italic' }}>
                      No static filters configured
                    </span>
                  )}
                </div>
              )}
            </SectionRow>

            <SectionRow title="Parameters" onPlus={() => {}}>
              {dataset && dataset.params.length > 0 ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                  {dataset.params.map((p) => (
                    <div
                      key={p.keyword}
                      style={{
                        fontSize: '0.72rem',
                        display: 'flex',
                        justifyContent: 'space-between',
                        background: '#f4f5f7',
                        padding: '4px 6px',
                        borderRadius: 4,
                      }}
                    >
                      <span>{p.displayName || p.keyword}</span>
                      <span style={{ color: 'var(--color-text-muted)', fontWeight: 600 }}>{p.type}</span>
                    </div>
                  ))}
                </div>
              ) : (
                <span className="dbx-widget-muted">
                  No parameters in dataset
                </span>
              )}
            </SectionRow>
          </>
        )}

        <SectionRow title="Visualization">
          <div className="dbx-widget-select-wrap">
            <div className="dbx-widget-select-icon">
              {getChartIcon(cfg.chartType)}
            </div>
            <select
              className={`dbx-widget-select has-icon${isTable ? ' is-outline' : ''}`}
              value={cfg.chartType}
              onChange={(e) => patch({ chartType: e.target.value as ChartType })}
            >
              {CHART_TYPES.map((ct) => (
                <option key={ct.type} value={ct.type}>
                  {ct.label}
                </option>
              ))}
            </select>
          </div>
        </SectionRow>

        {isTable && (
          <>
            <div className="dbx-widget-dataset-row">
              <Table2 size={14} />
              <span>{dataset?.name ?? 'No dataset'}</span>
            </div>
            <div className="dbx-widget-filters">
              <button
                type="button"
                className="dbx-widget-filters-toggle"
                onClick={() => setShowTableFilters((open) => !open)}
              >
                Filters
                {showTableFilters ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
              </button>
              {showTableFilters && (
                <div className="dbx-widget-filters-body">
                  <div className="dbx-widget-filter-row">
                    <span>Fields</span>
                    <button
                      type="button"
                      className="dbx-widget-icon-btn"
                      aria-label="Add filter field"
                      onClick={() => setShowTableFilterFields((open) => !open)}
                    >
                      <Plus size={14} />
                    </button>
                  </div>
                  {showTableFilterFields && (
                    <div style={{ padding: '0 16px 8px' }}>
                      {widget.staticFilters && widget.staticFilters.length > 0 ? (
                        widget.staticFilters.map((f) => (
                          <div key={f.id} className="dbx-widget-muted" style={{ padding: '2px 0' }}>
                            {f.field}: {String(f.value)}
                          </div>
                        ))
                      ) : (
                        <span className="dbx-widget-muted">No field filters</span>
                      )}
                    </div>
                  )}
                  <div className="dbx-widget-filter-row">
                    <span>Parameters</span>
                    <button
                      type="button"
                      className="dbx-widget-icon-btn"
                      aria-label="Add parameter"
                      onClick={() => setShowTableParameters((open) => !open)}
                    >
                      <Plus size={14} />
                    </button>
                  </div>
                  {showTableParameters && (
                    <div style={{ padding: '0 16px 8px' }}>
                      {dataset && dataset.params.length > 0 ? (
                        dataset.params.map((p) => (
                          <div key={p.keyword} className="dbx-widget-muted" style={{ padding: '2px 0' }}>
                            {p.displayName || p.keyword}
                          </div>
                        ))
                      ) : (
                        <span className="dbx-widget-muted">No parameters in dataset</span>
                      )}
                    </div>
                  )}
                  <div style={{ padding: '6px 16px 8px' }}>
                    <div className="dbx-widget-muted" style={{ marginBottom: 6 }}>Ignored filters</div>
                    <Select
                      value=""
                      onChange={() => {}}
                      options={[]}
                      placeholder="No filters ignored"
                    />
                  </div>
                </div>
              )}
            </div>
          </>
        )}

        {/* Dynamic Visualization-Specific Configuration (Strategy/Registry) */}
        <ConfigComponent
          widget={widget}
          config={cfg}
          dataset={dataset}
          fieldOptions={fieldOptions}
          getFieldType={getFieldType}
          patch={patch}
          patchAxis={patchAxis}
        />

      </div>
    </DashboardSidePanel>
  );
}
