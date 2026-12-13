import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, ChevronDown, ChevronRight, File, Folder, FolderOpen, GitCompare, Globe, LayoutDashboard, ListChecks, LucideIcon, Maximize2, Minimize2, MoreHorizontal, Plus, RotateCw, Search, Terminal, X } from 'lucide-react';
import { computeApi } from '@/modules/compute/computeApi';
import { SandboxTerminal } from '@/components/sandbox/SandboxTerminal';
import {
  agentRuntimeApi,
  type AgentChatMessage,
  type ChangeEntry,
  type CommitEntry,
  type WorkspaceEntry,
} from '@/modules/agents/agentRuntimeApi';
import { WorkspaceFileEditor } from '@/modules/agents/components/WorkspaceFileEditor';
import { CanvasPanel } from '@/modules/agents/canvas/CanvasPanel';
import { PlanPanel, type RuntimePlanDoc } from '@/modules/agents/components/PlanPanel';
import { canvasPathForName, isCanvasFile } from '@/modules/agents/canvas/canvasSourceGate';

type EditorKind = 'files' | 'file' | 'changes' | 'browser' | 'terminal' | 'canvas' | 'plan';
type MenuKind = 'files' | 'terminal' | 'browser' | 'changes' | 'canvas' | 'plan';
type ChangeView = 'files' | 'unstaged' | 'uncommitted' | 'diff' | 'commits';

const CHANGE_VIEWS: { id: ChangeView; label: string }[] = [
  { id: 'files', label: 'File changes' },
  { id: 'unstaged', label: 'Unstaged' },
  { id: 'uncommitted', label: 'Uncommitted' },
  { id: 'diff', label: 'All diff' },
  { id: 'commits', label: 'Commits' },
];

interface EditorTab {
  id: string;
  kind: EditorKind;
  title: string;
  path?: string;
  initialUrl?: string;
}

interface AgentRuntimeRailProps {
  sessionId: string;
  sandboxId?: string;
  sandboxReady?: boolean;
  onResume?: () => void;
  refreshToken: number;
  width: number;
  fullscreen: boolean;
  collapsed?: boolean;
  onWidthChange: (width: number) => void;
  onToggleFullscreen: () => void;
  onClose: () => void;
  onOpen?: () => void;
  onNote?: (message: AgentChatMessage) => void;
  showTerminal?: boolean;
  overlay?: boolean;
  openRequest?: { kind: MenuKind; nonce: number; canvasName?: string; url?: string } | null;
  plan?: RuntimePlanDoc | null;
  onBuildPlan?: (content: string) => void;
  agentWorking?: boolean;
  onStop?: () => void;
}

const EDITOR_ACTIONS: { kind: MenuKind; label: string; Icon: LucideIcon }[] = [
  { kind: 'files', label: 'File', Icon: File },
  { kind: 'terminal', label: 'Terminal', Icon: Terminal },
  { kind: 'browser', label: 'Browser', Icon: Globe },
  { kind: 'changes', label: 'Changes', Icon: GitCompare },
  { kind: 'canvas', label: 'Canvas', Icon: LayoutDashboard },
  { kind: 'plan', label: 'Plan', Icon: ListChecks },
];

function filesExplorerTab(): EditorTab {
  return { id: 'files', kind: 'files', title: 'Files' };
}

interface TreeNode {
  name: string;
  path: string;
  type: 'file' | 'dir';
  children: TreeNode[];
}

export function AgentRuntimeRail({
  sessionId,
  sandboxId,
  sandboxReady = false,
  onResume,
  refreshToken,
  width,
  fullscreen,
  collapsed = false,
  onWidthChange,
  onToggleFullscreen,
  onClose,
  onOpen,
  onNote,
  showTerminal = true,
  overlay = false,
  openRequest = null,
  plan = null,
  onBuildPlan,
  agentWorking = false,
  onStop,
}: AgentRuntimeRailProps) {
  const [tabs, setTabs] = useState<EditorTab[]>([]);
  const [activeId, setActiveId] = useState('');
  const [menuOpen, setMenuOpen] = useState(false);
  const [menuQuery, setMenuQuery] = useState('');
  const menuRef = useRef<HTMLDivElement | null>(null);
  const tabStripRef = useRef<HTMLDivElement | null>(null);
  const [entries, setEntries] = useState<WorkspaceEntry[]>([]);
  const [changes, setChanges] = useState<ChangeEntry[]>([]);
  const [changeBranch, setChangeBranch] = useState('');
  const [commits, setCommits] = useState<CommitEntry[]>([]);
  const [changeView, setChangeView] = useState<ChangeView>('uncommitted');
  const [changeMenu, setChangeMenu] = useState(false);
  const [patchText, setPatchText] = useState('');
  const [patchLoading, setPatchLoading] = useState(false);
  const changeMenuRef = useRef<HTMLDivElement | null>(null);
  const seenRailRequest = useRef(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [fileBodies, setFileBodies] = useState<Record<string, { text: string; saved: string; loading: boolean; saving: boolean; truncated: boolean; missing: boolean; error: string }>>({});
  const editorActions = EDITOR_ACTIONS.filter((action) => showTerminal || action.kind !== 'terminal');
  const [openChange, setOpenChange] = useState<string | null>(null);
  const [diffText, setDiffText] = useState('');
  const [diffLoading, setDiffLoading] = useState(false);
  const [canvasChoice, setCanvasChoice] = useState('');
  const [pendingCanvasName, setPendingCanvasName] = useState('');
  const knownCanvases = useRef<Set<string> | null>(null);
  const onOpenRef = useRef(onOpen);
  onOpenRef.current = onOpen;

  const load = useCallback(async () => {
    try {
      const [files, changeList] = await Promise.all([
        agentRuntimeApi.listFiles(sessionId),
        agentRuntimeApi.listChanges(sessionId),
      ]);
      setEntries(files.entries || []);
      setChanges(changeList.entries || []);
      setChangeBranch(changeList.branch || '');
      setCommits(changeList.commits || []);
      setError('');
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Workspace is not ready yet.');
    } finally {
      setLoading(false);
    }
  }, [sessionId]);

  useEffect(() => {
    setLoading(true);
    load();
  }, [load, refreshToken]);

  useEffect(() => {
    const timer = window.setInterval(load, 5000);
    return () => window.clearInterval(timer);
  }, [load]);

  useEffect(() => {
    if (changeView !== 'diff') return undefined;
    let cancelled = false;
    setPatchLoading(true);
    agentRuntimeApi.readPatch(sessionId)
      .then((result) => {
        if (!cancelled) setPatchText(result.diff || '');
      })
      .catch(() => {
        if (!cancelled) setPatchText('');
      })
      .finally(() => {
        if (!cancelled) setPatchLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [changeView, sessionId, refreshToken]);

  useEffect(() => {
    if (!changeMenu) return undefined;
    const close = (event: MouseEvent) => {
      if (!changeMenuRef.current?.contains(event.target as Node)) setChangeMenu(false);
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [changeMenu]);

  const tree = useMemo(() => buildTree(entries), [entries]);
  const shownChanges = useMemo(() => {
    if (changeView === 'unstaged') return changes.filter((change) => change.unstaged !== false);
    return changes;
  }, [changes, changeView]);

  const openWorkspaceFile = async (path: string) => {
    const existing = tabs.find((item) => item.kind === 'file' && item.path === path);
    if (existing) {
      setActiveId(existing.id);
      return;
    }
    const name = path.split('/').pop() || path;
    const created: EditorTab = { id: `doc-${path}`, kind: 'file', title: name, path };
    setTabs((current) => (current.some((item) => item.kind === 'file' && item.path === path) ? current : [...current, created]));
    setActiveId(created.id);
    setFileBodies((current) => ({
      ...current,
      [path]: {
        text: current[path]?.text || '',
        saved: current[path]?.saved || '',
        loading: true,
        saving: false,
        truncated: false,
        missing: false,
        error: '',
      },
    }));
    try {
      const result = await agentRuntimeApi.readFile(sessionId, path);
      const text = result.missing ? '' : result.content || '';
      setFileBodies((current) => ({
        ...current,
        [path]: {
          text,
          saved: text,
          loading: false,
          saving: false,
          truncated: Boolean(result.truncated),
          missing: Boolean(result.missing),
          error: result.missing ? 'File not found.' : '',
        },
      }));
    } catch (err: any) {
      setFileBodies((current) => ({
        ...current,
        [path]: {
          text: '',
          saved: '',
          loading: false,
          saving: false,
          truncated: false,
          missing: false,
          error: err?.response?.data?.detail || 'Failed to read file.',
        },
      }));
    }
  };

  const saveWorkspaceFile = async (path: string) => {
    const body = fileBodies[path];
    if (!body || body.loading || body.saving || body.truncated || body.missing || body.text === body.saved) return;
    const text = body.text;
    setFileBodies((current) => ({ ...current, [path]: { ...current[path], saving: true, error: '' } }));
    try {
      await agentRuntimeApi.writeFile(sessionId, path, text);
      setFileBodies((current) => {
        const latest = current[path];
        if (!latest) return current;
        return { ...current, [path]: { ...latest, saved: text, saving: false, error: latest.text === text ? '' : latest.error } };
      });
      load();
    } catch (err: any) {
      setFileBodies((current) => ({
        ...current,
        [path]: { ...current[path], saving: false, error: err?.response?.data?.detail || 'Failed to save file.' },
      }));
    }
  };

  const openDiff = async (path: string) => {
    setOpenChange(path);
    setDiffLoading(true);
    try {
      const result = await agentRuntimeApi.readDiff(sessionId, path);
      setDiffText(result.diff || 'No diff.');
    } catch (err: any) {
      setDiffText(err?.response?.data?.detail || 'Failed to load diff.');
    } finally {
      setDiffLoading(false);
    }
  };

  useEffect(() => {
    if (!menuOpen) return undefined;
    const close = (event: MouseEvent) => {
      const target = event.target;
      if (target instanceof Element && menuRef.current?.contains(target)) return;
      setMenuOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMenuOpen(false);
    };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', onKey);
    };
  }, [menuOpen]);

  useEffect(() => {
    const strip = tabStripRef.current;
    const active = strip?.querySelector('.agent-runtime-editor-tab.is-active');
    if (!strip || !(active instanceof HTMLElement)) return;
    const stripRect = strip.getBoundingClientRect();
    const tabRect = active.getBoundingClientRect();
    if (tabRect.right > stripRect.right) strip.scrollLeft += tabRect.right - stripRect.right + 8;
    else if (tabRect.left < stripRect.left) strip.scrollLeft -= stripRect.left - tabRect.left + 8;
  }, [activeId, tabs.length]);

  const startResize = (event: React.MouseEvent) => {
    event.preventDefault();
    const startX = event.clientX;
    const startWidth = width;
    const move = (ev: MouseEvent) => {
      const maxWidth = Math.max(320, window.innerWidth - 980);
      const next = Math.min(Math.max(320, startWidth - (ev.clientX - startX)), maxWidth);
      onWidthChange(next);
    };
    const up = () => {
      window.removeEventListener('mousemove', move);
      window.removeEventListener('mouseup', up);
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
    };
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
  };

  const openTab = (kind: MenuKind, initialUrl?: string) => {
    if (kind === 'terminal' && !showTerminal) return;
    onOpen?.();
    setMenuOpen(false);
    setMenuQuery('');
    if (kind === 'files' || kind === 'changes' || kind === 'canvas' || kind === 'plan') {
      const existing = tabs.find((item) => item.kind === kind);
      if (existing) {
        setActiveId(existing.id);
        return;
      }
      const created: EditorTab = kind === 'files'
        ? filesExplorerTab()
        : kind === 'changes'
          ? { id: 'changes', kind: 'changes', title: 'Changes' }
          : kind === 'canvas'
            ? { id: 'canvas', kind: 'canvas', title: 'Canvas' }
            : { id: 'plan', kind: 'plan', title: plan?.title || 'Plan' };
      setTabs((current) => (current.some((item) => item.kind === kind) ? current : [...current, created]));
      setActiveId(created.id);
      return;
    }
    const same = tabs.filter((item) => item.kind === kind).length;
    const base = kind === 'browser' ? 'Browser' : 'Terminal';
    let title = same === 0 ? base : `${base} ${same + 1}`;
    const normalized = initialUrl ? normalizeUrl(initialUrl) : '';
    if (kind === 'browser' && normalized) {
      try {
        title = new URL(normalized).host || title;
      } catch {
        title = normalized;
      }
    }
    const created: EditorTab = {
      id: `${kind}-${Date.now()}-${same}`,
      kind,
      title,
      initialUrl: normalized || undefined,
    };
    setTabs((current) => [...current, created]);
    setActiveId(created.id);
  };

  useEffect(() => {
    if (!openRequest || openRequest.nonce === seenRailRequest.current) return;
    seenRailRequest.current = openRequest.nonce;
    if (openRequest.canvasName) setPendingCanvasName(openRequest.canvasName);
    openTab(openRequest.kind, openRequest.url);
  }, [openRequest]);

  const closeTab = (id: string) => {
    const index = tabs.findIndex((item) => item.id === id);
    const next = tabs.filter((item) => item.id !== id);
    setTabs(next);
    if (activeId === id) {
      setActiveId((next[index] || next[index - 1])?.id || '');
    }
  };

  const submitMenu = (value: string) => {
    const query = value.trim().toLowerCase();
    const matches = editorActions.filter((action) => !query || action.label.toLowerCase().includes(query) || action.kind.includes(query));
    if (matches.length === 1 && (!query || matches[0].label.toLowerCase().startsWith(query) || matches[0].kind.startsWith(query))) {
      openTab(matches[0].kind);
      return;
    }
    if (value.trim()) openTab('browser', value.trim());
  };

  const query = menuQuery.trim().toLowerCase();
  const menuActions = editorActions.filter((action) => !query || action.label.toLowerCase().includes(query) || action.kind.includes(query));
  const activeTab = tabs.find((item) => item.id === activeId) || null;
  const showFiles = tabs.some((item) => item.kind === 'files');
  const showChanges = tabs.some((item) => item.kind === 'changes');
  const showCanvas = tabs.some((item) => item.kind === 'canvas');
  const showPlan = tabs.some((item) => item.kind === 'plan');
  const canvasPaths = useMemo(
    () => entries.map((entry) => entry.path).filter((path) => isCanvasFile(path)).sort(),
    [entries],
  );
  const activeCanvas = canvasPaths.includes(canvasChoice) ? canvasChoice : canvasPaths[0] || '';

  useEffect(() => {
    if (!pendingCanvasName) return;
    const match = canvasPathForName(canvasPaths, pendingCanvasName);
    if (!match) return;
    setCanvasChoice(match);
    setPendingCanvasName('');
  }, [canvasPaths, pendingCanvasName]);

  useEffect(() => {
    if (loading) return;
    if (knownCanvases.current === null) {
      knownCanvases.current = new Set(canvasPaths);
      return;
    }
    const fresh = canvasPaths.filter((path) => !knownCanvases.current?.has(path));
    knownCanvases.current = new Set(canvasPaths);
    if (!fresh.length) return;
    setCanvasChoice(fresh[fresh.length - 1]);
    onOpenRef.current?.();
    setTabs((current) => (current.some((item) => item.kind === 'canvas') ? current : [...current, { id: 'canvas', kind: 'canvas', title: 'Canvas' }]));
    setActiveId('canvas');
  }, [canvasPaths, loading]);

  useEffect(() => {
    if (!plan?.title) return;
    setTabs((current) => current.map((item) => (item.kind === 'plan' ? { ...item, title: plan.title } : item)));
  }, [plan?.title]);
  const collapsedIcon = (kind: MenuKind) => {
    const match = tabs.find((item) => item.kind === kind);
    return Boolean(match && match.id === activeId);
  };

  if (overlay && collapsed && !fullscreen) return null;

  if (collapsed && !fullscreen) {
    return (
      <aside
        aria-label="Editor"
        style={{
          width: 40,
          minWidth: 40,
          flex: '0 0 40px',
          background: '#f8fafc',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: 4,
          padding: '8px 0',
          minHeight: 0,
          borderLeft: '1px solid #e2e8f0',
        }}
      >
        {editorActions.map((action) => {
          const selected = collapsedIcon(action.kind);
          return (
            <button
              key={action.kind}
              type="button"
              aria-label={action.label}
              title={action.label}
              onClick={() => openTab(action.kind)}
              style={{
                width: 28,
                height: 28,
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
                border: 'none',
                borderRadius: 6,
                background: selected ? '#e2e8f0' : 'transparent',
                color: selected ? '#0f172a' : '#475569',
                cursor: 'pointer',
                padding: 0,
              }}
            >
              <action.Icon size={16} />
            </button>
          );
        })}
      </aside>
    );
  }

  return (
    <aside
      style={overlay ? {
        position: 'absolute',
        inset: 0,
        zIndex: 30,
        width: '100%',
        minWidth: 0,
        background: '#ffffff',
        display: 'flex',
        flexDirection: 'column',
        minHeight: 0,
      } : {
        width: fullscreen ? undefined : width,
        minWidth: fullscreen ? 0 : 280,
        maxWidth: fullscreen ? undefined : '100%',
        flex: fullscreen ? 1 : '1 1 auto',
        background: '#ffffff',
        display: 'flex',
        flexDirection: 'column',
        minHeight: 0,
        borderLeft: '1px solid #e2e8f0',
        position: 'relative',
      }}
    >
      {!fullscreen && !overlay && (
        <div
          className="agent-runtime-rail-resize"
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize panel"
          tabIndex={0}
          onMouseDown={startResize}
        />
      )}
      <div style={{ display: 'flex', alignItems: 'stretch', height: 35, borderBottom: '1px solid #e2e8f0', background: '#f3f4f6', flexShrink: 0, position: 'relative', zIndex: 20 }}>
        <div ref={menuRef} style={{ position: 'relative', display: 'flex', alignItems: 'stretch', minWidth: 0, flex: 1 }}>
          <div ref={tabStripRef} className="agent-runtime-tab-strip" style={{ display: 'flex', alignItems: 'stretch', overflowX: 'auto', minWidth: 0 }}>
            {tabs.map((item) => (
              <EditorTabButton
                key={item.id}
                tab={item}
                active={item.id === activeId}
                dirty={Boolean(item.path && fileBodies[item.path] && !fileBodies[item.path].loading && fileBodies[item.path].text !== fileBodies[item.path].saved)}
                onSelect={() => setActiveId(item.id)}
                onClose={() => closeTab(item.id)}
              />
            ))}
          </div>
          <button
            type="button"
            aria-label="New tab"
            onClick={() => {
              setMenuOpen((open) => !open);
              setMenuQuery('');
            }}
            style={{
              width: 26,
              height: 26,
              alignSelf: 'center',
              flexShrink: 0,
              display: 'inline-flex',
              alignItems: 'center',
              justifyContent: 'center',
              border: 'none',
              borderRadius: 6,
              background: menuOpen ? '#e5e7eb' : 'transparent',
              color: '#475569',
              cursor: 'pointer',
            }}
          >
            <Plus size={15} />
          </button>
          {menuOpen && (
            <div
              role="menu"
              style={{
                position: 'absolute',
                top: 32,
                left: 0,
                width: 240,
                zIndex: 30,
                background: '#ffffff',
                border: '1px solid #e2e8f0',
                borderRadius: 10,
                boxShadow: '0 12px 32px rgba(15, 23, 42, 0.16)',
                padding: 6,
              }}
            >
              <form
                onSubmit={(event) => {
                  event.preventDefault();
                  submitMenu(menuQuery);
                }}
              >
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '6px 8px' }}>
                  <Search size={14} color="#94a3b8" />
                  <input
                    autoFocus
                    value={menuQuery}
                    onChange={(event) => setMenuQuery(event.target.value)}
                    placeholder="Open any file, URL…"
                    aria-label="Open any file, URL"
                    style={{ flex: 1, border: 'none', outline: 'none', background: 'transparent', fontSize: '0.8rem', color: '#0f172a' }}
                  />
                </label>
              </form>
              {menuActions.map((action) => {
                const singletonOpen = (action.kind === 'files' || action.kind === 'changes' || action.kind === 'canvas' || action.kind === 'plan') && tabs.some((item) => item.kind === action.kind);
                return (
                  <button
                    key={action.kind}
                    type="button"
                    role="menuitem"
                    onClick={() => openTab(action.kind)}
                    style={{ ...rowButton, borderRadius: 8, padding: '7px 8px' }}
                  >
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                      <action.Icon size={15} color="#475569" />
                      {action.label}
                    </span>
                    {singletonOpen && <span style={{ color: '#94a3b8', fontSize: '0.7rem' }}>Open</span>}
                  </button>
                );
              })}
            </div>
          )}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', flexShrink: 0, paddingRight: 4 }}>
          {fullscreen && agentWorking && (
            <button
              type="button"
              aria-label="Stop"
              title="Stop"
              onClick={onStop}
              style={{ ...panelIconButton, width: 'auto', padding: '0 8px', fontWeight: 600, color: '#18181b' }}
            >
              Stop
            </button>
          )}
          <button
            type="button"
            aria-label={fullscreen ? 'Exit full screen' : 'Full screen'}
            title={fullscreen ? 'Exit full screen' : 'Full screen'}
            onClick={onToggleFullscreen}
            style={panelIconButton}
          >
            {fullscreen ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
          </button>
          <button type="button" aria-label="Close panel" title="Close panel" onClick={onClose} style={panelIconButton}>
            <X size={14} />
          </button>
        </div>
      </div>
      <div style={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column', position: 'relative' }}>
      {!tabs.length && <EditorPicker onOpen={openTab} showTerminal={showTerminal} />}
      {showPlan && (
      <section style={{ flex: 1, minHeight: 0, display: activeTab?.kind === 'plan' ? 'flex' : 'none', flexDirection: 'column' }}>
        <PlanPanel
          plan={plan}
          sandboxReady={sandboxReady}
          building={false}
          onBuild={(content) => onBuildPlan?.(content)}
        />
      </section>
      )}
      {showCanvas && (
      <section style={{ flex: 1, minHeight: 0, display: activeTab?.kind === 'canvas' ? 'flex' : 'none', flexDirection: 'column' }}>
        <CanvasPanel
          sessionId={sessionId}
          paths={canvasPaths}
          activePath={activeCanvas}
          onSelect={setCanvasChoice}
        />
      </section>
      )}
      {showFiles && (
      <section style={{ flex: 1, minHeight: 0, display: activeTab?.kind === 'files' ? 'flex' : 'none', flexDirection: 'column' }}>
        <div style={{ flex: 1, overflow: 'auto', padding: '6px 8px 10px' }}>
          {error && !entries.length ? (
            <EmptyText>{error}</EmptyText>
          ) : tree.length ? (
            <FileTree nodes={tree} depth={0} onOpen={openWorkspaceFile} />
          ) : (
            <EmptyText>{loading ? 'Loading workspace…' : 'No files in /workspace yet.'}</EmptyText>
          )}
        </div>
      </section>
      )}
      {tabs.filter((item) => item.kind === 'file').map((item) => {
        const path = item.path || '';
        const body = fileBodies[path];
        const dirty = Boolean(body && !body.loading && body.text !== body.saved);
        return (
        <section key={item.id} style={{ flex: 1, minHeight: 0, display: activeId === item.id ? 'flex' : 'none', flexDirection: 'column' }}>
          <div style={{ height: 32, padding: '0 8px 0 12px', borderBottom: '1px solid #f1f5f9', display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
            <span style={{ flex: 1, minWidth: 0, fontSize: '0.72rem', color: '#64748b', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{path}</span>
            {body?.error && <span style={{ fontSize: '0.72rem', color: '#b91c1c', flexShrink: 0 }}>{body.error}</span>}
            <button
              type="button"
              disabled={!dirty || Boolean(body?.saving)}
              onClick={() => saveWorkspaceFile(path)}
              style={{
                border: 'none',
                borderRadius: 6,
                background: dirty ? '#18181b' : 'transparent',
                color: dirty ? '#ffffff' : '#94a3b8',
                fontSize: '0.72rem',
                fontWeight: 600,
                padding: '4px 8px',
                cursor: dirty ? 'pointer' : 'default',
              }}
            >
              {body?.saving ? 'Saving…' : dirty ? 'Save' : 'Saved'}
            </button>
          </div>
          <div style={{ flex: 1, minHeight: 0, overflow: 'hidden' }}>
            {body?.loading ? (
              <div style={{ padding: 12, fontSize: '0.78rem', color: '#64748b' }}>Loading…</div>
            ) : (
              <WorkspaceFileEditor
                path={path}
                value={body?.text || ''}
                readOnly={Boolean(body?.truncated || body?.missing)}
                onChange={(text) => setFileBodies((current) => ({ ...current, [path]: { ...current[path], text } }))}
                onSave={() => saveWorkspaceFile(path)}
              />
            )}
          </div>
        </section>
        );
      })}
      {showChanges && (
      <section style={{ flex: 1, minHeight: 0, display: activeTab?.kind === 'changes' ? 'flex' : 'none', flexDirection: 'column' }}>
        <ChangesHeader
          menuRef={changeMenuRef}
          open={changeMenu}
          view={changeView}
          branch={changeBranch}
          additions={shownChanges.reduce((sum, change) => sum + (change.additions || 0), 0)}
          deletions={shownChanges.reduce((sum, change) => sum + (change.deletions || 0), 0)}
          onToggle={() => setChangeMenu((value) => !value)}
          onSelect={(view) => {
            setChangeView(view);
            setChangeMenu(false);
            setOpenChange(null);
          }}
        />
        <div style={{ flex: 1, overflow: 'auto', padding: '6px 8px 10px' }}>
          {openChange ? (
            <Viewer title={openChange} loading={diffLoading} text={diffText} diff onBack={() => setOpenChange(null)} />
          ) : changeView === 'diff' ? (
            patchLoading ? <EmptyText>Loading diff…</EmptyText> : patchText ? <DiffText text={patchText} /> : <EmptyText>No uncommitted diff.</EmptyText>
          ) : changeView === 'commits' ? (
            commits.length ? commits.map((commit) => (
              <div key={commit.hash} style={{ ...rowButton, cursor: 'default' }}>
                <span style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', minWidth: 0, flex: 1, gap: 2 }}>
                  <span style={{ fontSize: '0.78rem', color: '#0f172a', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: '100%' }}>{commit.subject || commit.hash}</span>
                  <span style={{ fontSize: '0.7rem', color: '#64748b' }}>{commit.hash} · {commit.author} · {commit.date}</span>
                </span>
              </div>
            )) : <EmptyText>No commits yet. These files are still uncommitted.</EmptyText>
          ) : shownChanges.length ? (
            shownChanges.map((change) => (
              <button
                key={`${change.status}-${change.path}`}
                type="button"
                onClick={() => openDiff(change.path)}
                style={rowButton}
              >
                <span style={{ minWidth: 0, flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', textAlign: 'left' }}>
                  {change.path}
                </span>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexShrink: 0, fontSize: '0.7rem', fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace' }}>
                  <span style={{ color: '#64748b' }}>{change.status}</span>
                  <span style={{ color: '#15803d' }}>+{change.additions}</span>
                  <span style={{ color: '#b91c1c' }}>-{change.deletions}</span>
                </span>
              </button>
            ))
          ) : (
            <EmptyText>{loading ? 'Looking for changes…' : 'No code changes yet.'}</EmptyText>
          )}
        </div>
      </section>
      )}
      {tabs.filter((item) => item.kind === 'browser').map((item) => (
        <div key={item.id} style={{ flex: 1, minHeight: 0, width: '100%', display: activeId === item.id ? 'flex' : 'none', flexDirection: 'column' }}>
          <BrowserPanel
            sessionId={sessionId}
            tabId={item.id}
            active={activeId === item.id}
            sandboxId={sandboxId}
            initialUrl={item.initialUrl}
            onSent={onNote}
            onTitle={(title) => {
              setTabs((current) => {
                const match = current.find((tab) => tab.id === item.id);
                if (!match || match.title === title) return current;
                return current.map((tab) => (tab.id === item.id ? { ...tab, title } : tab));
              });
            }}
          />
        </div>
      ))}
      {tabs.filter((item) => item.kind === 'terminal').map((item) => (
        <div key={item.id} style={{ flex: 1, minHeight: 0, display: activeId === item.id ? 'flex' : 'none', flexDirection: 'column', background: '#ffffff' }}>
          {sandboxId ? (
            <SandboxTerminal
              sandboxId={sandboxId}
              sandboxName={item.title}
              workingDir="/workspace"
              isRunning={sandboxReady}
              onResume={onResume}
              isDark={false}
              embedded
              fullHeight
            />
          ) : (
            <EmptyText>Sandbox is not ready yet.</EmptyText>
          )}
        </div>
      ))}
      </div>
    </aside>
  );
}

const panelIconButton: React.CSSProperties = {
  width: 26,
  height: 26,
  display: 'inline-flex',
  alignItems: 'center',
  justifyContent: 'center',
  border: 'none',
  borderRadius: 6,
  background: 'transparent',
  color: '#475569',
  cursor: 'pointer',
};

function EditorTabButton({
  tab,
  active,
  dirty,
  onSelect,
  onClose,
}: {
  tab: EditorTab;
  active: boolean;
  dirty?: boolean;
  onSelect: () => void;
  onClose: () => void;
}) {
  const Icon = tab.kind === 'changes' ? GitCompare : tab.kind === 'browser' ? Globe : tab.kind === 'terminal' ? Terminal : tab.kind === 'files' ? Folder : tab.kind === 'plan' ? ListChecks : tab.kind === 'canvas' ? LayoutDashboard : File;
  const iconColor = tab.kind === 'files' ? '#b45309' : tab.kind === 'changes' ? '#64748b' : tab.kind === 'browser' ? '#2563eb' : tab.kind === 'terminal' ? '#0f766e' : tab.kind === 'plan' ? '#7c3aed' : '#64748b';
  return (
    <div
      className={`agent-runtime-editor-tab${active ? ' is-active' : ''}`}
      title={tab.path || tab.title}
      onClick={onSelect}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 6,
        maxWidth: 180,
        flexShrink: 0,
        height: 35,
        padding: '0 4px 0 10px',
        cursor: 'pointer',
        userSelect: 'none',
      }}
    >
      <span
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: 6,
          minWidth: 0,
          fontSize: '13px',
          fontWeight: 400,
          lineHeight: 1,
        }}
      >
        <Icon size={15} color={iconColor} style={{ flexShrink: 0 }} />
        <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{tab.title}</span>
      </span>
      <span style={{ position: 'relative', width: 18, height: 18, flexShrink: 0 }}>
        {dirty && (
          <span
            data-tab-dirty
            style={{ position: 'absolute', top: 5, left: 5, width: 8, height: 8, borderRadius: 8, background: '#71717a' }}
          />
        )}
        <button
          type="button"
          data-tab-close
          aria-label={`Close ${tab.title}`}
          onClick={(event) => {
            event.stopPropagation();
            onClose();
          }}
          style={{
            position: 'absolute',
            inset: 0,
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            border: 'none',
            borderRadius: 4,
            background: 'transparent',
            color: 'inherit',
            cursor: 'pointer',
            padding: 0,
          }}
        >
          <X size={13} />
        </button>
      </span>
    </div>
  );
}

function EditorPicker({ onOpen, showTerminal = true }: { onOpen: (kind: MenuKind) => void; showTerminal?: boolean }) {
  const tiles = [
    EDITOR_ACTIONS.find((action) => action.kind === 'canvas')!,
    EDITOR_ACTIONS.find((action) => action.kind === 'changes')!,
    EDITOR_ACTIONS.find((action) => action.kind === 'browser')!,
    showTerminal ? EDITOR_ACTIONS.find((action) => action.kind === 'terminal') : null,
    EDITOR_ACTIONS.find((action) => action.kind === 'files')!,
  ].filter(Boolean) as typeof EDITOR_ACTIONS;
  return (
    <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', background: '#f8fafc' }}>
      <div style={{ display: 'grid', gridTemplateColumns: '112px 112px', gap: 12 }}>
        {tiles.map((action) => (
          <button
            key={action.kind}
            type="button"
            onClick={() => onOpen(action.kind)}
            style={{
              height: 92,
              borderRadius: 12,
              border: '1px solid #e2e8f0',
              background: '#ffffff',
              color: '#334155',
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              gap: 8,
              cursor: 'pointer',
              fontSize: '0.78rem',
              fontWeight: 600,
            }}
          >
            <action.Icon size={18} color="#64748b" />
            {action.label}
          </button>
        ))}
      </div>
    </div>
  );
}

const BROWSER_RECENTS_KEY = 'agent-runtime-browser-recents';

function readRecents(): string[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(BROWSER_RECENTS_KEY) || '[]');
    return Array.isArray(parsed) ? parsed.filter((item) => typeof item === 'string') : [];
  } catch {
    return [];
  }
}

function normalizeUrl(value: string) {
  const raw = value.trim();
  if (!raw) return '';
  if (/^https?:\/\//i.test(raw)) return raw;
  if (/^(localhost|127\.0\.0\.1|\d+\.\d+\.\d+\.\d+)(:\d+)?(\/|$)/i.test(raw)) return `http://${raw}`;
  return `https://${raw}`;
}

function chromeButton(disabled: boolean): React.CSSProperties {
  return {
    width: 22,
    height: 22,
    display: 'inline-flex',
    alignItems: 'center',
    justifyContent: 'center',
    border: 'none',
    borderRadius: 6,
    background: 'transparent',
    color: disabled ? '#cbd5e1' : '#3f3f46',
    cursor: disabled ? 'default' : 'pointer',
    flexShrink: 0,
    padding: 0,
  };
}

function cacheBust(url: string) {
  try {
    const next = new URL(url);
    next.searchParams.set('_cxreload', String(Date.now()));
    return next.toString();
  } catch {
    const join = url.includes('?') ? '&' : '?';
    return `${url}${join}_cxreload=${Date.now()}`;
  }
}

function frameDocument(frame: HTMLIFrameElement | null) {
  try {
    return frame?.contentDocument ?? null;
  } catch {
    return null;
  }
}

function BrowserPanel({
  sandboxId,
  initialUrl = '',
  onTitle,
}: {
  sessionId: string;
  tabId: string;
  active: boolean;
  sandboxId?: string;
  initialUrl?: string;
  onTitle?: (title: string) => void;
  onSent?: (message: AgentChatMessage) => void;
}) {
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const indexRef = useRef(initialUrl ? 0 : -1);
  const [draft, setDraft] = useState(initialUrl);
  const [currentUrl, setCurrentUrl] = useState(initialUrl);
  const [frameSrc, setFrameSrc] = useState(initialUrl);
  const [frameKey, setFrameKey] = useState(0);
  const [entries, setEntries] = useState<string[]>(() => (initialUrl ? [initialUrl] : []));
  const [index, setIndex] = useState(() => (initialUrl ? 0 : -1));
  const [menuOpen, setMenuOpen] = useState(false);
  const [notice, setNotice] = useState('');
  const [addressHover, setAddressHover] = useState(false);
  const [addressFocus, setAddressFocus] = useState(false);
  const addressActive = addressHover || addressFocus;
  const [recents, setRecents] = useState<string[]>(() => readRecents());
  const [sandboxUrls, setSandboxUrls] = useState<string[]>([]);

  useEffect(() => {
    indexRef.current = index;
  }, [index]);

  useEffect(() => {
    if (!notice) return undefined;
    const timer = window.setTimeout(() => setNotice(''), 4000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    if (!menuOpen) return undefined;
    const close = (event: MouseEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setMenuOpen(false);
    };
    window.addEventListener('mousedown', close);
    return () => window.removeEventListener('mousedown', close);
  }, [menuOpen]);

  useEffect(() => {
    if (!sandboxId) return undefined;
    let cancelled = false;
    computeApi.getSandbox(sandboxId).then((sandbox: any) => {
      if (cancelled) return;
      const urls = Object.values(sandbox?.endpoints || {}).filter((url) => typeof url === 'string' && url);
      setSandboxUrls(urls as string[]);
    }).catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [sandboxId]);

  const remember = (url: string) => {
    try {
      onTitle?.(new URL(url).host || url);
    } catch {
      onTitle?.(url);
    }
    setRecents((current) => {
      const next = [url, ...current.filter((item) => item !== url)].slice(0, 12);
      localStorage.setItem(BROWSER_RECENTS_KEY, JSON.stringify(next));
      return next;
    });
  };

  const show = (url: string) => {
    setCurrentUrl(url);
    setDraft(url);
    setFrameSrc(url);
    remember(url);
  };

  const visit = (value: string) => {
    const url = normalizeUrl(value);
    if (!url) return;
    const base = entries.slice(0, indexRef.current + 1);
    const next = base[base.length - 1] === url ? base : [...base, url];
    setEntries(next);
    setIndex(next.length - 1);
    show(url);
  };

  const go = (nextIndex: number) => {
    const url = entries[nextIndex];
    if (!url) return;
    setIndex(nextIndex);
    show(url);
  };

  const reload = (hard: boolean) => {
    if (!currentUrl) return;
    setFrameSrc(hard ? cacheBust(currentUrl) : currentUrl);
    setFrameKey((key) => key + 1);
  };

  const copyUrl = async () => {
    if (!currentUrl) return;
    try {
      await navigator.clipboard.writeText(currentUrl);
      setNotice('Copied the page address.');
    } catch {
      setNotice('The page address could not be copied.');
    }
  };

  const clearHistory = () => {
    localStorage.removeItem(BROWSER_RECENTS_KEY);
    setRecents([]);
    const kept = currentUrl ? [currentUrl] : [];
    setEntries(kept);
    setIndex(kept.length ? 0 : -1);
    setNotice('Browsing history cleared.');
  };

  const clearCookies = () => {
    const doc = frameDocument(iframeRef.current);
    if (!doc) {
      setNotice('This page is on another address, so its cookies stay in the browser.');
      return;
    }
    const cookies = doc.cookie ? doc.cookie.split(';') : [];
    cookies.forEach((cookie) => {
      const name = cookie.split('=')[0]?.trim();
      if (name) doc.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`;
    });
    setNotice(cookies.length ? 'Cookies cleared for this page.' : 'No cookies on this page.');
    reload(true);
  };

  const takeScreenshot = () => {
    const frame = iframeRef.current;
    const doc = frameDocument(frame);
    if (!frame || !doc?.documentElement) {
      setNotice('This page is on another address, so it cannot be captured from here.');
      return;
    }
    const width = Math.max(1, Math.round(frame.clientWidth));
    const height = Math.max(1, Math.round(frame.clientHeight));
    const serialized = new XMLSerializer().serializeToString(doc.documentElement);
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}"><foreignObject width="100%" height="100%">${serialized}</foreignObject></svg>`;
    const image = new Image();
    const objectUrl = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' }));
    image.onload = () => {
      const canvas = document.createElement('canvas');
      canvas.width = width;
      canvas.height = height;
      canvas.getContext('2d')?.drawImage(image, 0, 0);
      URL.revokeObjectURL(objectUrl);
      const link = document.createElement('a');
      link.href = canvas.toDataURL('image/png');
      link.download = 'browser.png';
      link.click();
      setNotice('Screenshot saved.');
    };
    image.onerror = () => {
      URL.revokeObjectURL(objectUrl);
      setNotice('Could not capture this page.');
    };
    image.src = objectUrl;
  };

  const suggestions = [...sandboxUrls, ...recents.filter((url) => !sandboxUrls.includes(url))];
  const canBack = index > 0;
  const canForward = index >= 0 && index < entries.length - 1;
  const menuActions = [
    { id: 'shot', label: 'Take Screenshot', disabled: !currentUrl, run: takeScreenshot },
    { id: 'hard', label: 'Hard Reload', disabled: !currentUrl, run: () => reload(true) },
    { id: 'copy', label: 'Copy Current URL', disabled: !currentUrl, run: () => void copyUrl() },
    { id: 'history', label: 'Clear Browsing History', disabled: !recents.length && entries.length < 2, run: clearHistory },
    { id: 'cookies', label: 'Clear Cookies', disabled: !currentUrl, run: clearCookies },
    { id: 'cache', label: 'Clear Cache', disabled: !currentUrl, run: () => { reload(true); setNotice('Cache bypassed. The page reloaded.'); } },
  ];

  const addressBar = (
    <>
      <button type="button" aria-label="Back" title="Back" disabled={!canBack} onClick={() => go(index - 1)} style={chromeButton(!canBack)}><ArrowLeft size={14} /></button>
      <button type="button" aria-label="Forward" title="Forward" disabled={!canForward} onClick={() => go(index + 1)} style={chromeButton(!canForward)}><ArrowRight size={14} /></button>
      <button type="button" aria-label="Reload" title="Reload" disabled={!currentUrl} onClick={() => reload(false)} style={chromeButton(!currentUrl)}><RotateCw size={13} /></button>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          visit(draft);
        }}
        style={{ flex: 1, minWidth: 0 }}
      >
        <label
          onMouseEnter={() => setAddressHover(true)}
          onMouseLeave={() => setAddressHover(false)}
          style={{ display: 'flex', alignItems: 'center', gap: 6, height: 24, background: addressActive ? '#ffffff' : 'transparent', border: addressActive ? '1px solid #e4e4e7' : '1px solid transparent', borderRadius: 4, padding: '0 8px' }}
        >
          <Search size={12} color="#a1a1aa" />
          <input
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onFocus={() => setAddressFocus(true)}
            onBlur={() => setAddressFocus(false)}
            placeholder="Search or enter URL"
            aria-label="Search or enter URL"
            style={{ flex: 1, minWidth: 0, border: 'none', outline: 'none', background: 'transparent', fontSize: '12px', color: '#18181b' }}
          />
        </label>
      </form>
      <div ref={menuRef} style={{ position: 'relative', flexShrink: 0 }}>
        <button type="button" aria-label="Browser options" title="Browser options" aria-expanded={menuOpen} onClick={() => setMenuOpen((open) => !open)} style={chromeButton(false)}><MoreHorizontal size={14} /></button>
        {menuOpen && (
          <div style={{ position: 'absolute', top: 'calc(100% + 6px)', right: 0, zIndex: 40, minWidth: 196, padding: '4px 0', background: '#2a2a2a', borderRadius: 8, boxShadow: '0 8px 24px rgba(0,0,0,0.28)' }}>
            {menuActions.map((action, actionIndex) => (
              <React.Fragment key={action.id}>
                {actionIndex === 3 && <div style={{ height: 1, background: '#3f3f46', margin: '4px 0' }} />}
                <button
                  type="button"
                  disabled={action.disabled}
                  onClick={() => {
                    setMenuOpen(false);
                    action.run();
                  }}
                  style={{ display: 'block', width: '100%', textAlign: 'left', border: 'none', background: 'transparent', padding: '6px 12px', cursor: action.disabled ? 'default' : 'pointer', fontSize: '13px', color: action.disabled ? '#71717a' : '#f4f4f5' }}
                >
                  {action.label}
                </button>
              </React.Fragment>
            ))}
          </div>
        )}
      </div>
    </>
  );

  return (
    <section style={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column', background: '#f8fafc' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 2, height: 32, padding: '0 6px', borderBottom: '1px solid #e4e4e7', background: '#f3f4f6', flexShrink: 0 }}>{addressBar}</div>
      {notice && <div style={{ padding: '4px 10px 0', fontSize: '0.72rem', color: '#64748b' }}>{notice}</div>}
      {currentUrl ? (
        <iframe
          key={frameKey}
          ref={iframeRef}
          title="App preview"
          src={frameSrc || currentUrl}
          style={{ flex: 1, width: '100%', minHeight: 0, border: 'none', background: '#ffffff' }}
        />
      ) : (
        <div style={{ flex: 1, overflow: 'auto', padding: '4px 8px 12px' }}>
          <div style={{ padding: '8px 8px 4px', fontSize: '0.72rem', color: '#94a3b8', fontWeight: 650 }}>Recents</div>
          {suggestions.length ? (
            suggestions.map((url) => (
              <button key={url} type="button" onClick={() => visit(url)} style={{ ...rowButton, justifyContent: 'flex-start', gap: 8 }}>
                <Globe size={14} color="#64748b" />
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{url.replace(/^https?:\/\//, '')}</span>
              </button>
            ))
          ) : (
            <EmptyText>No recent pages. Enter a URL to open the sandbox app.</EmptyText>
          )}
        </div>
      )}
    </section>
  );
}

function ChangesHeader({
  menuRef,
  open,
  view,
  branch,
  additions,
  deletions,
  onToggle,
  onSelect,
}: {
  menuRef: React.Ref<HTMLDivElement>;
  open: boolean;
  view: ChangeView;
  branch: string;
  additions: number;
  deletions: number;
  onToggle: () => void;
  onSelect: (view: ChangeView) => void;
}) {
  const label = CHANGE_VIEWS.find((item) => item.id === view)?.label || 'Uncommitted';
  return (
    <div ref={menuRef} style={{ position: 'relative', display: 'flex', alignItems: 'center', gap: 8, padding: '8px 10px', borderBottom: '1px solid #e4e4e7' }}>
      <button
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        style={{ display: 'inline-flex', alignItems: 'center', gap: 4, border: 'none', background: 'transparent', padding: 0, cursor: 'pointer', fontSize: '0.82rem', fontWeight: 650, color: '#18181b' }}
      >
        {label}
        <ChevronDown size={14} color="#71717a" />
      </button>
      <span style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace', fontSize: '0.72rem', color: '#15803d' }}>+{additions}</span>
      <span style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace', fontSize: '0.72rem', color: '#b91c1c' }}>-{deletions}</span>
      <span style={{ marginLeft: 'auto', fontSize: '0.75rem', color: '#52525b' }}>{branch || 'main'}</span>
      {open && (
        <div style={{ position: 'absolute', top: '100%', left: 8, zIndex: 5, minWidth: 180, padding: 4, background: '#ffffff', border: '1px solid #e4e4e7', borderRadius: 8, boxShadow: '0 8px 24px rgba(0,0,0,0.08)' }}>
          {CHANGE_VIEWS.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => onSelect(item.id)}
              style={{ display: 'block', width: '100%', textAlign: 'left', border: 'none', background: item.id === view ? '#f4f4f5' : 'transparent', borderRadius: 6, padding: '7px 8px', cursor: 'pointer', fontSize: '0.8rem', color: '#18181b' }}
            >
              {item.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function DiffText({ text }: { text: string }) {
  return (
    <pre style={{ margin: 0, padding: 8, background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: 8, fontSize: '0.72rem', lineHeight: 1.45, overflow: 'auto', whiteSpace: 'pre', fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace' }}>
      {text.split('\n').map((line, index) => {
        const color = line.startsWith('+') && !line.startsWith('+++') ? '#15803d' : line.startsWith('-') && !line.startsWith('---') ? '#b91c1c' : '#3f3f46';
        return <div key={index} style={{ color }}>{line || ' '}</div>;
      })}
    </pre>
  );
}

function EmptyText({ children }: { children: React.ReactNode }) {
  return <div style={{ padding: '12px 10px', color: '#64748b', fontSize: '0.78rem', lineHeight: 1.45 }}>{children}</div>;
}

function Viewer({
  title,
  text,
  loading,
  diff = false,
  onBack,
}: {
  title: string;
  text: string;
  loading: boolean;
  diff?: boolean;
  onBack: () => void;
}) {
  return (
    <div>
      <button type="button" onClick={onBack} style={{ ...rowButton, fontWeight: 650, marginBottom: 6 }}>
        Back to {diff ? 'changes' : 'files'}
      </button>
      <div style={{ fontSize: '0.75rem', fontWeight: 650, color: '#0f172a', margin: '0 4px 8px', wordBreak: 'break-all' }}>{title}</div>
      {loading ? (
        <EmptyText>Loading…</EmptyText>
      ) : (
        <pre
          style={{
            margin: 0,
            padding: 8,
            background: '#f8fafc',
            border: '1px solid #e2e8f0',
            borderRadius: 8,
            fontSize: '0.72rem',
            lineHeight: 1.45,
            overflow: 'auto',
            whiteSpace: 'pre',
            fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
          }}
        >
          {diff
            ? text.split('\n').map((line, index) => (
                <div key={`${index}-${line.slice(0, 12)}`} style={{ color: diffColor(line) }}>
                  {line || ' '}
                </div>
              ))
            : text}
        </pre>
      )}
    </div>
  );
}

function FileTree({ nodes, depth, onOpen }: { nodes: TreeNode[]; depth: number; onOpen: (path: string) => void }) {
  return (
    <>
      {nodes.map((node) => (
        <TreeRow key={node.path || node.name} node={node} depth={depth} onOpen={onOpen} />
      ))}
    </>
  );
}

function TreeRow({ node, depth, onOpen }: { node: TreeNode; depth: number; onOpen: (path: string) => void }) {
  const [open, setOpen] = useState(depth < 1);
  if (node.type === 'dir') {
    return (
      <div>
        <button type="button" onClick={() => setOpen((value) => !value)} style={{ ...rowButton, justifyContent: 'flex-start', paddingLeft: 8 + depth * 12 }}>
          <ChevronRight size={12} style={{ transform: open ? 'rotate(90deg)' : undefined, color: '#94a3b8', flexShrink: 0 }} />
          {open ? <FolderOpen size={14} color="#64748b" /> : <Folder size={14} color="#64748b" />}
          <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{node.name}</span>
        </button>
        {open && <FileTree nodes={node.children} depth={depth + 1} onOpen={onOpen} />}
      </div>
    );
  }
  return (
    <button type="button" onClick={() => onOpen(node.path)} style={{ ...rowButton, justifyContent: 'flex-start', paddingLeft: 8 + depth * 12 }}>
      <File size={14} color="#64748b" />
      <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{node.name}</span>
    </button>
  );
}

function buildTree(entries: WorkspaceEntry[]): TreeNode[] {
  const root: TreeNode = { name: '', path: '', type: 'dir', children: [] };
  const dirs = new Map<string, TreeNode>([['', root]]);
  const ensureDir = (path: string) => {
    if (dirs.has(path)) return dirs.get(path)!;
    const parentPath = path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '';
    const parent = ensureDir(parentPath);
    const node: TreeNode = { name: path.slice(path.lastIndexOf('/') + 1), path, type: 'dir', children: [] };
    parent.children.push(node);
    dirs.set(path, node);
    return node;
  };
  entries.forEach((entry) => {
    if (!entry.path) return;
    if (entry.type === 'dir') {
      ensureDir(entry.path);
      return;
    }
    const parentPath = entry.path.includes('/') ? entry.path.slice(0, entry.path.lastIndexOf('/')) : '';
    const parent = ensureDir(parentPath);
    parent.children.push({
      name: entry.path.slice(entry.path.lastIndexOf('/') + 1),
      path: entry.path,
      type: 'file',
      children: [],
    });
  });
  const sortNodes = (nodes: TreeNode[]) => {
    nodes.sort((a, b) => {
      if (a.type !== b.type) return a.type === 'dir' ? -1 : 1;
      return a.name.localeCompare(b.name);
    });
    nodes.forEach((node) => sortNodes(node.children));
  };
  sortNodes(root.children);
  return root.children;
}

function diffColor(line: string) {
  if (line.startsWith('+++') || line.startsWith('---')) return '#64748b';
  if (line.startsWith('@@')) return '#1d4ed8';
  if (line.startsWith('+')) return '#15803d';
  if (line.startsWith('-')) return '#b91c1c';
  return '#334155';
}

const rowButton: React.CSSProperties = {
  width: '100%',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'space-between',
  gap: 8,
  border: 'none',
  background: 'transparent',
  borderRadius: 6,
  padding: '5px 8px',
  cursor: 'pointer',
  color: '#0f172a',
  fontSize: '0.78rem',
  textAlign: 'left',
};
