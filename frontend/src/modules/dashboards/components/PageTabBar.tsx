/**
 * PageTabBar — Databricks-style page tabs with add/rename/clone/delete.
 */

import { useState, useRef, useEffect } from 'react';
import { Plus, MoreVertical, Copy, Trash2, Database } from 'lucide-react';
import { useDashboardStore } from '@/modules/dashboards/stores/dashboardStore';

interface Props {
  activeTab: 'data' | 'page';
  onSelectDataTab: () => void;
  onSelectPageTab: () => void;
}

export default function PageTabBar({ activeTab, onSelectDataTab, onSelectPageTab }: Props) {
  const { activeDashboard, activePageId, editMode } = useDashboardStore();
  const { setActivePageId, addPage, deletePage, renamePage, clonePage } = useDashboardStore();

  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const [openMenuId, setOpenMenuId] = useState<string | null>(null);
  const renameRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (renamingId && renameRef.current) renameRef.current.focus();
  }, [renamingId]);

  if (!activeDashboard) return null;

  function startRename(id: string, currentName: string) {
    setOpenMenuId(null);
    setRenamingId(id);
    setRenameValue(currentName);
  }

  function commitRename() {
    if (renamingId && renameValue.trim()) {
      renamePage(renamingId, renameValue.trim());
    }
    setRenamingId(null);
  }

  return (
    <div className="dbx-dash-tabs">
      {editMode && (
        <button
          type="button"
          className={`dbx-dash-tab${activeTab === 'data' ? ' is-active' : ''}`}
          onClick={onSelectDataTab}
        >
          <Database size={14} />
          <span>Data</span>
        </button>
      )}

      {editMode && <div className="dbx-dash-tab-divider" aria-hidden="true" />}

      {activeDashboard.pages
        .slice()
        .sort((a, b) => a.order - b.order)
        .map((page) => {
          const isActive = activeTab === 'page' && page.id === activePageId;
          return (
            <div
              key={page.id}
              className={`dbx-dash-tab${isActive ? ' is-active' : ''}`}
              onClick={() => {
                if (!renamingId) {
                  onSelectPageTab();
                  setActivePageId(page.id);
                }
              }}
            >
              {renamingId === page.id ? (
                <input
                  ref={renameRef}
                  value={renameValue}
                  onChange={(e) => setRenameValue(e.target.value)}
                  onBlur={commitRename}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') commitRename();
                    if (e.key === 'Escape') setRenamingId(null);
                  }}
                  onClick={(e) => e.stopPropagation()}
                  style={{
                    fontSize: '0.82rem',
                    fontWeight: 500,
                    border: '1px solid #93c5fd',
                    borderRadius: 3,
                    padding: '2px 6px',
                    width: 100,
                    background: '#fff',
                    color: '#111827',
                  }}
                />
              ) : (
                <span
                  onDoubleClick={() => editMode && startRename(page.id, page.name)}
                  style={{ whiteSpace: 'nowrap', userSelect: 'none' }}
                >
                  {page.name}
                </span>
              )}

              {editMode && (
                <div onClick={(e) => e.stopPropagation()} style={{ position: 'relative' }}>
                  <button
                    className="dbx-dash-icon-btn"
                    style={{ width: 22, height: 22, opacity: 0.55 }}
                    onClick={() => setOpenMenuId(openMenuId === page.id ? null : page.id)}
                  >
                    <MoreVertical size={12} />
                  </button>
                  {openMenuId === page.id && (
                    <div className="dropdown-menu" style={{ top: 28, left: 0, minWidth: 140, zIndex: 200 }}>
                      <button className="dropdown-item" onClick={() => startRename(page.id, page.name)}>
                        Rename
                      </button>
                      <button className="dropdown-item" onClick={() => { setOpenMenuId(null); clonePage(page.id); }}>
                        <Copy size={12} style={{ marginRight: 6 }} /> Clone page
                      </button>
                      <div className="dropdown-divider" />
                      <button
                        className="dropdown-item dropdown-item-danger"
                        onClick={() => { setOpenMenuId(null); deletePage(page.id); }}
                        disabled={activeDashboard.pages.length <= 1}
                      >
                        <Trash2 size={12} style={{ marginRight: 6 }} /> Delete
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          );
        })}

      {editMode && (
        <button
          className="dbx-dash-icon-btn"
          style={{ marginLeft: 2 }}
          onClick={() => {
            onSelectPageTab();
            addPage();
          }}
          title="Add page"
        >
          <Plus size={14} />
        </button>
      )}
    </div>
  );
}
