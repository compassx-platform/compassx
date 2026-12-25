/**
 * DashboardEditorPage — top-level editor/viewer page.
 * Composes: TopBar, PageTabBar, FilterBar, DataPanel, Canvas, ConfigPanel.
 * Keyboard shortcuts: Ctrl+Z undo, Ctrl+Y redo, Ctrl+C/V copy/paste, Delete.
 * Reference: Databricks AI/BI dashboard editor full layout.
 */

import { useEffect, useState, useRef } from 'react';
import { useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { useDashboard, useSaveDashboard } from '@/modules/dashboards/hooks/useDashboard';
import { useDashboardStore } from '@/modules/dashboards/stores/dashboardStore';
import { useToast } from '@/lib/toast';
import { randomUUID } from '@/lib/utils';
import DashboardTopBar from '@/modules/dashboards/components/DashboardTopBar';
import PageTabBar from '@/modules/dashboards/components/PageTabBar';
import FilterBar from '@/modules/dashboards/components/FilterBar';
import DataPanel from '@/modules/dashboards/components/DataPanel';
import DashboardCanvas from '@/modules/dashboards/components/DashboardCanvas';
import ChartConfigPanel from '@/modules/dashboards/components/ChartConfigPanel';
import DashboardSettings from '@/modules/dashboards/components/DashboardSettings';
import type { Widget } from '@/types/dashboard';

type EditorTab = 'data' | 'page';
type SaveStatus = 'idle' | 'saving' | 'saved' | 'error';
const AUTOSAVE_DELAY_MS = 1200;

const DEFAULT_WIDGET_SIZE = {
  chart: { w: 6, h: 6, minW: 3, minH: 4 },
  filter: { w: 3, h: 2, minW: 2, minH: 2 },
  html: { w: 6, h: 6, minW: 3, minH: 4 },
} as const;

function nextWidgetPosition(widgets: Widget[], pageId: string) {
  return widgets
    .filter((widget) => widget.pageId === pageId)
    .reduce((maxY, widget) => Math.max(maxY, widget.gridItem.y + widget.gridItem.h), 0);
}

interface Props {
  dashboardId?: string;
  embedded?: boolean;
  readOnly?: boolean;
}

export default function DashboardEditorPage({ dashboardId: dashboardIdProp, embedded = false, readOnly = false }: Props) {
  const { dashboardId: routeDashboardId } = useParams<{ dashboardId: string }>();
  const dashboardId = dashboardIdProp ?? routeDashboardId;
  const location = useLocation();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const toast = useToast();
  const isEditRoute = !readOnly && location.pathname.endsWith('/edit');

  const { data: dashboard, isLoading, error, refetch: refetchDashboard } = useDashboard(dashboardId);
  const saveDashboardMutation = useSaveDashboard();
  const {
    activeDashboard,
    editMode,
    selectedWidgetId,
    setActiveDashboard,
    setEditMode,
    undo,
    redo,
    addWidget,
    activePageId,
    deleteWidget,
  } = useDashboardStore();
  const canUseDataTab = !readOnly && (editMode || isEditRoute);


  const [activeTab, setActiveTab] = useState<EditorTab>(
    () => (isEditRoute && searchParams.get('tab') === 'data' ? 'data' : 'page')
  );
  const [showSettings, setShowSettings] = useState(false);
  const [saveStatus, setSaveStatus] = useState<SaveStatus>('idle');
  const copiedWidget = useRef<Widget | null>(null);
  const autosaveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const saveStatusTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastSavedSnapshotRef = useRef<string>('');
  const latestDashboardRef = useRef<typeof activeDashboard>(null);
  const isHydratedRef = useRef(false);
  const isAutosavingRef = useRef(false);
  const initializedDashboardIdRef = useRef<string | null>(null);

  const activeDashboardSnapshot = activeDashboard ? JSON.stringify(activeDashboard) : '';

  function clearSaveStatusTimer() {
    if (saveStatusTimerRef.current) {
      clearTimeout(saveStatusTimerRef.current);
      saveStatusTimerRef.current = null;
    }
  }

  function markSaved() {
    clearSaveStatusTimer();
    setSaveStatus('saved');
    saveStatusTimerRef.current = setTimeout(() => {
      setSaveStatus('idle');
    }, 1600);
  }

  async function flushAutosave() {
    const dashboardToSave = latestDashboardRef.current;
    if (!dashboardToSave) return;

    const snapshot = JSON.stringify(dashboardToSave);
    if (snapshot === lastSavedSnapshotRef.current) return;
    if (isAutosavingRef.current) return;

    isAutosavingRef.current = true;
    clearSaveStatusTimer();
    setSaveStatus('saving');

    try {
      await saveDashboardMutation.mutateAsync(dashboardToSave);
      lastSavedSnapshotRef.current = snapshot;
      markSaved();
    } catch {
      setSaveStatus('error');
    } finally {
      isAutosavingRef.current = false;
    }
  }

  useEffect(() => {
    setEditMode(isEditRoute);
  }, [dashboardId, isEditRoute, setEditMode]);

  // Listen for the signal emitted by AppNovaSidebar after a mutating
  // dashboard_manager tool call. Explicitly refetches the dashboard from the server
  // and directly updates the Zustand store so the UI updates live.
  useEffect(() => {
    async function handleAgentMutation(e: Event) {
      const detail = (e as CustomEvent<{ dashboardId: string }>).detail;
      if (detail?.dashboardId === dashboardId) {
        const { data: freshDashboard } = await refetchDashboard();
        if (freshDashboard) {
          setActiveDashboard(freshDashboard);
          lastSavedSnapshotRef.current = JSON.stringify(freshDashboard);
          latestDashboardRef.current = freshDashboard;
          setSaveStatus('idle');
        }
      }
    }
    window.addEventListener('dashboard:agent-mutation', handleAgentMutation);
    return () => window.removeEventListener('dashboard:agent-mutation', handleAgentMutation);
  }, [dashboardId, refetchDashboard, setActiveDashboard]);

  useEffect(() => {
    if (dashboard) {
      const serverSnapshot = JSON.stringify(dashboard);
      const isDifferentDashboard = initializedDashboardIdRef.current !== dashboard.id;
      const isFreshServerContent =
        isDifferentDashboard ||
        (!useDashboardStore.getState().editMode && serverSnapshot !== lastSavedSnapshotRef.current) ||
        (dashboard.widgets?.length ?? 0) !== (useDashboardStore.getState().activeDashboard?.widgets?.length ?? 0);

      if (!isDifferentDashboard && !isFreshServerContent) return;

      initializedDashboardIdRef.current = dashboard.id;
      setActiveDashboard(dashboard);
      if (isDifferentDashboard) {
        setEditMode(isEditRoute);
      }
      setActiveTab((isEditRoute || useDashboardStore.getState().editMode) && searchParams.get('tab') === 'data' ? 'data' : 'page');

      // Sync active page from URL query parameter on page load / refresh
      const urlPageParam = searchParams.get('page');
      if (urlPageParam && dashboard.pages.length > 0) {
        const targetPage = dashboard.pages.find(
          (p) => p.id === urlPageParam || p.name.toLowerCase() === urlPageParam.toLowerCase()
        );
        if (targetPage) {
          useDashboardStore.getState().setActivePageId(targetPage.id);
        }
      }

      lastSavedSnapshotRef.current = serverSnapshot;
      latestDashboardRef.current = dashboard;
      isHydratedRef.current = true;
      setSaveStatus('idle');
    }
  }, [dashboard, setActiveDashboard, setEditMode, isEditRoute]);


  // Restore Data tab / page from the URL after refresh or browser navigation
  useEffect(() => {
    if (!dashboard || !isHydratedRef.current) return;

    const urlPageParam = searchParams.get('page');
    if (urlPageParam && dashboard.pages.length > 0) {
      const targetPage = dashboard.pages.find(
        (p) => p.id === urlPageParam || p.name.toLowerCase() === urlPageParam.toLowerCase()
      );
      if (targetPage && targetPage.id !== useDashboardStore.getState().activePageId) {
        useDashboardStore.getState().setActivePageId(targetPage.id);
      }
    }

    const nextTab: EditorTab = canUseDataTab && searchParams.get('tab') === 'data' ? 'data' : 'page';
    setActiveTab((current) => (current === nextTab ? current : nextTab));
  }, [dashboard, canUseDataTab, searchParams]);


  // Keep URL query parameters in sync with the current dashboard location
  useEffect(() => {
    if (!activePageId || !isHydratedRef.current) return;

    const nextTab = canUseDataTab && activeTab === 'data' ? 'data' : null;
    const currentUrlPage = searchParams.get('page');
    const currentUrlTab = searchParams.get('tab');
    const shouldClearDataset = nextTab !== 'data' && searchParams.has('dataset');

    if (currentUrlPage === activePageId && currentUrlTab === nextTab && !shouldClearDataset) return;

    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.set('page', activePageId);
        if (nextTab) {
          next.set('tab', nextTab);
        } else {
          next.delete('tab');
          next.delete('dataset');
        }
        return next;
      },
      { replace: true }
    );
  }, [activePageId, activeTab, canUseDataTab, searchParams, setSearchParams]);


  useEffect(() => {
    latestDashboardRef.current = activeDashboard;
  }, [activeDashboard]);

  useEffect(() => {
    if (!canUseDataTab && activeTab === 'data') {
      setActiveTab('page');
    }
  }, [canUseDataTab, activeTab]);

  useEffect(() => {
    if (!activeDashboard || !isHydratedRef.current) return;
    if (activeDashboardSnapshot === lastSavedSnapshotRef.current) return;

    if (autosaveTimerRef.current) {
      clearTimeout(autosaveTimerRef.current);
    }

    setSaveStatus('saving');
    autosaveTimerRef.current = setTimeout(() => {
      flushAutosave();
    }, AUTOSAVE_DELAY_MS);

    return () => {
      if (autosaveTimerRef.current) {
        clearTimeout(autosaveTimerRef.current);
        autosaveTimerRef.current = null;
      }
    };
  }, [activeDashboard, activeDashboardSnapshot]);

  useEffect(() => {
    if (editMode) return;
    if (activeDashboardSnapshot !== lastSavedSnapshotRef.current) {
      void flushAutosave();
    }
  }, [editMode, activeDashboardSnapshot]);

  useEffect(() => {
    function handlePageHide() {
      if (activeDashboardSnapshot !== lastSavedSnapshotRef.current) {
        void flushAutosave();
      }
    }

    window.addEventListener('pagehide', handlePageHide);
    return () => window.removeEventListener('pagehide', handlePageHide);
  }, [activeDashboardSnapshot]);

  useEffect(() => {
    function handler(e: KeyboardEvent) {
      const ctrl = e.ctrlKey || e.metaKey;
      if (!ctrl && e.key !== 'Delete' && e.key !== 'Backspace') return;

      if (ctrl && e.key === 'z') { e.preventDefault(); undo(); return; }
      if (ctrl && (e.key === 'y' || (e.shiftKey && e.key === 'Z'))) { e.preventDefault(); redo(); return; }
      if (ctrl && e.key === 'c' && selectedWidgetId) {
        const w = activeDashboard?.widgets.find((widget) => widget.id === selectedWidgetId);
        if (w) {
          copiedWidget.current = w;
          toast.info('Widget copied');
        }
        return;
      }
      if (ctrl && e.key === 'v' && copiedWidget.current && activePageId) {
        const src = copiedWidget.current;
        const newId = randomUUID();
        const newW: Widget = {
          ...src,
          id: newId,
          pageId: activePageId,
          gridItem: { ...src.gridItem, i: newId, y: src.gridItem.y + src.gridItem.h + 1 },
        };
        addWidget(newW);
        return;
      }
      if ((e.key === 'Delete' || e.key === 'Backspace') && selectedWidgetId) {
        const tag = (e.target as HTMLElement).tagName;
        if (tag === 'INPUT' || tag === 'TEXTAREA') return;
        deleteWidget(selectedWidgetId);
      }
    }
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [selectedWidgetId, activePageId, activeDashboard, undo, redo, addWidget, deleteWidget, toast]);

  useEffect(() => {
    if (selectedWidgetId) {
      setShowSettings(false);
    }
  }, [selectedWidgetId]);

  function handleAddChart() {
    if (!activePageId || !activeDashboard) return;
    const id = randomUUID();
    const size = DEFAULT_WIDGET_SIZE.chart;
    const widget: Widget = {
      id,
      pageId: activePageId,
      widgetType: 'chart',
      title: 'New chart',
      gridItem: { i: id, x: 0, y: nextWidgetPosition(activeDashboard.widgets, activePageId), ...size },
      chartConfig: {
        chartType: 'bar',
        datasetId: activeDashboard.datasets[0]?.id,
        showGridlines: true,
        legend: { show: true, position: 'bottom' },
      },
    };
    addWidget(widget);
    useDashboardStore.getState().setSelectedWidget(id);
    setActiveTab('page');
  }

  function handleAddFilter() {
    if (!activePageId || !activeDashboard) return;
    const id = randomUUID();
    const defaultDataset = activeDashboard.datasets[0];
    const defaultField = defaultDataset?.schema[0]?.name;
    const widget: Widget = {
      id,
      pageId: activePageId,
      widgetType: 'filter',
      title: 'Filter',
      gridItem: { i: id, x: 0, y: nextWidgetPosition(activeDashboard.widgets, activePageId), ...DEFAULT_WIDGET_SIZE.filter },
      filterConfig: {
        scope: 'page',
        filterType: 'single_value',
        placement: 'both',
        field: defaultField,
        datasetIds: defaultDataset ? [defaultDataset.id] : [],
        allowAll: true,
      },
    };
    addWidget(widget);
    useDashboardStore.getState().setSelectedWidget(id);
    setActiveTab('page');
    toast.info('Filter added');
  }

  function handleAddHtmlWidget() {
    if (!activePageId || !activeDashboard) return;
    const id = randomUUID();
    const widget: Widget = {
      id,
      pageId: activePageId,
      widgetType: 'html',
      title: 'HTML widget',
      gridItem: { i: id, x: 0, y: nextWidgetPosition(activeDashboard.widgets, activePageId), ...DEFAULT_WIDGET_SIZE.html },
      content: '',
      htmlConfig: {
        title: 'Custom HTML widget',
        subtitle: 'Write HTML/CSS to create a reusable dashboard component',
      },
    };
    addWidget(widget);
    setActiveTab('page');
    toast.info('HTML widget added');
  }

  if (isLoading) {
    return (
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 10, color: 'var(--color-text-muted)' }}>
        <Loader2 size={20} className="spin" /> Loading dashboard...
      </div>
    );
  }

  if (error || !activeDashboard) {
    return (
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--color-danger)' }}>
        Failed to load dashboard.
      </div>
    );
  }

  const effectiveTab: EditorTab = editMode ? activeTab : 'page';

  function handleToggleSettings() {
    if (readOnly) return;
    if (!editMode) {
      setEditMode(true);
    }
    if (!showSettings) {
      useDashboardStore.getState().setSelectedWidget(null);
    }
    setShowSettings((prev) => !prev);
  }

  function editorPath(edit: boolean) {
    const base = location.pathname.replace(/\/edit$/, '');
    return edit ? `${base}/edit` : base;
  }

  function handleEnterEdit() {
    if (readOnly) return;
    setEditMode(true);
    if (!embedded && !isEditRoute) {
      navigate({ pathname: editorPath(true), search: location.search }, { replace: true });
    }
  }

  function handleExitEdit() {
    setEditMode(false);
    setShowSettings(false);
    setActiveTab('page');
    useDashboardStore.getState().setSelectedWidget(null);
    if (!embedded && isEditRoute) {
      const next = new URLSearchParams(location.search);
      next.delete('tab');
      next.delete('dataset');
      navigate({ pathname: editorPath(false), search: next.toString() ? `?${next.toString()}` : '' }, { replace: true });
    }
  }

  return (
    <div className="dashboard-editor-page" style={{ display: 'flex', flexDirection: 'column', height: '100%', overflow: 'hidden', background: '#fff' }}>
      <DashboardTopBar
        onOpenSettings={handleToggleSettings}
        onAddChart={handleAddChart}
        onAddFilter={handleAddFilter}
        onAddHtmlReport={handleAddHtmlWidget}
        onEnterEdit={handleEnterEdit}
        onExitEdit={handleExitEdit}
        saveStatus={saveStatus}
        readOnly={readOnly}
      />

      <PageTabBar
        activeTab={effectiveTab}
        onSelectDataTab={() => setActiveTab('data')}
        onSelectPageTab={() => setActiveTab('page')}
      />

      <FilterBar />

      <div style={{ flex: 1, minHeight: 0, display: 'flex', alignItems: 'stretch', overflow: 'hidden' }}>
        {effectiveTab === 'data' ? (
          <DataPanel />
        ) : (
          <DashboardCanvas />
        )}

        {editMode && effectiveTab === 'page' && (
          showSettings ? (
            <DashboardSettings onClose={() => setShowSettings(false)} />
          ) : selectedWidgetId ? (
            <ChartConfigPanel onClose={() => useDashboardStore.getState().setSelectedWidget(null)} />
          ) : null
        )}
      </div>
    </div>
  );
}

