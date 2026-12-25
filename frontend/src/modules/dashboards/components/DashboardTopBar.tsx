/**
 * DashboardTopBar — Databricks-style dashboard title row.
 * Name on the left, clean actions on the right, no divider under the title.
 */

import { useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import {
  Settings,
  Share2,
  RotateCcw,
  Pencil,
  Plus,
  BarChart2,
  Filter,
  FileText,
  RefreshCw,
  MoreVertical,
} from 'lucide-react';
import { useDashboardStore } from '@/modules/dashboards/stores/dashboardStore';
import { usePublishDashboard, useDiscardDraft } from '@/modules/dashboards/hooks/useDashboard';
import { useToast } from '@/lib/toast';

interface Props {
  onOpenSettings: () => void;
  onAddChart: () => void;
  onAddFilter: () => void;
  onAddHtmlReport: () => void;
  onEnterEdit: () => void;
  onExitEdit: () => void;
  saveStatus?: 'idle' | 'saving' | 'saved' | 'error';
  readOnly?: boolean;
}

export default function DashboardTopBar({
  onOpenSettings,
  onAddChart,
  onAddFilter,
  onAddHtmlReport,
  onEnterEdit,
  onExitEdit,
  saveStatus = 'idle',
  readOnly = false,
}: Props) {
  const cancelRenameRef = useRef(false);
  const toast = useToast();
  const queryClient = useQueryClient();
  const { activeDashboard, editMode } = useDashboardStore();
  const publishMutation = usePublishDashboard();
  const discardMutation = useDiscardDraft();
  const [editingName, setEditingName] = useState(false);
  const [nameValue, setNameValue] = useState('');
  const [showAddMenu, setShowAddMenu] = useState(false);
  const [showMoreMenu, setShowMoreMenu] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  if (!activeDashboard) return null;

  async function handlePublish() {
    try {
      await publishMutation.mutateAsync(activeDashboard!.id);
      toast.success('Dashboard published');
    } catch {
      toast.error('Publish failed');
    }
  }

  async function handleDiscard() {
    if (!confirm('Discard all draft changes and restore last published version?')) return;
    try {
      await discardMutation.mutateAsync(activeDashboard!.id);
      toast.success('Draft discarded');
    } catch {
      toast.error('Discard failed');
    }
  }

  async function handleRefresh() {
    setRefreshing(true);
    try {
      await queryClient.invalidateQueries({ queryKey: ['dataset-query'] });
    } finally {
      setRefreshing(false);
    }
  }

  function startEditName() {
    cancelRenameRef.current = false;
    setNameValue(activeDashboard!.name);
    setEditingName(true);
  }

  function commitName() {
    if (cancelRenameRef.current) {
      cancelRenameRef.current = false;
      setEditingName(false);
      return;
    }
    const next = nameValue.trim();
    if (next && next !== activeDashboard!.name) {
      useDashboardStore.setState((state) =>
        state.activeDashboard
          ? { activeDashboard: { ...state.activeDashboard, name: next } }
          : state
      );
    }
    setEditingName(false);
  }

  return (
    <div className="dbx-dash-header">
      {editingName ? (
        <input
          autoFocus
          className="dbx-dash-title-input"
          value={nameValue}
          onChange={(e) => setNameValue(e.target.value)}
          onBlur={commitName}
          onKeyDown={(e) => {
            if (e.key === 'Enter') commitName();
            if (e.key === 'Escape') {
              cancelRenameRef.current = true;
              setEditingName(false);
            }
          }}
        />
      ) : (
        <h1 className="dbx-dash-title">{activeDashboard.name}</h1>
      )}

      {!readOnly && (editMode ? (
        <button className="dbx-dash-edit-link" onClick={startEditName} title="Rename">
          <Pencil size={13} />
        </button>
      ) : (
        <button className="dbx-dash-edit-link" onClick={onEnterEdit} title={activeDashboard.isDraft ? 'Edit draft' : 'Edit'}>
          <Pencil size={13} />
          {activeDashboard.isDraft ? 'Edit draft' : 'Edit'}
        </button>
      ))}

      {activeDashboard.isDraft && (
        <span style={{ fontSize: '0.72rem', fontWeight: 600, color: '#6b7280' }}>Draft</span>
      )}

      <div className="dbx-dash-actions">
        {editMode && saveStatus !== 'idle' && (
          <span
            className="dbx-dash-status"
            style={{
              color:
                saveStatus === 'error' ? 'var(--color-danger)' : saveStatus === 'saving' ? '#6b7280' : '#1f8f4c',
            }}
          >
            {saveStatus === 'saving' ? 'Saving...' : saveStatus === 'saved' ? 'Saved' : 'Save failed'}
          </span>
        )}

        <button className="dbx-dash-icon-btn" title="Refresh" onClick={handleRefresh}>
          <RefreshCw size={15} className={refreshing ? 'spin' : undefined} />
        </button>

        {editMode && !readOnly && (
          <div style={{ position: 'relative' }}>
            <button className="dbx-dash-text-btn" onClick={() => setShowAddMenu((open) => !open)}>
              <Plus size={14} />
              Add
            </button>
            {showAddMenu && (
              <div className="dropdown-menu" style={{ right: 0, top: 28, minWidth: 180, zIndex: 300 }}>
                <button className="dropdown-item" onClick={() => { setShowAddMenu(false); onAddChart(); }}>
                  <BarChart2 size={13} style={{ marginRight: 6 }} /> Add chart
                </button>
                <button className="dropdown-item" onClick={() => { setShowAddMenu(false); onAddFilter(); }}>
                  <Filter size={13} style={{ marginRight: 6 }} /> Add filter
                </button>
                <button className="dropdown-item" onClick={() => { setShowAddMenu(false); onAddHtmlReport(); }}>
                  <FileText size={13} style={{ marginRight: 6 }} /> Add HTML widget
                </button>
              </div>
            )}
          </div>
        )}

        {editMode && !readOnly && (
          <button
            className="dbx-dash-outline-btn"
            onClick={handlePublish}
            disabled={publishMutation.isPending}
          >
            Publish
          </button>
        )}

        {!readOnly && (
          <button className="dbx-dash-primary-btn" onClick={() => toast.info('Share coming soon')}>
            <Share2 size={12} />
            Share
          </button>
        )}

        {!readOnly && (
        <div style={{ position: 'relative' }}>
          <button
            className="dbx-dash-icon-btn"
            title="More"
            onClick={() => setShowMoreMenu((open) => !open)}
          >
            <MoreVertical size={16} />
          </button>
          {showMoreMenu && (
            <div className="dropdown-menu" style={{ right: 0, top: 28, minWidth: 170, zIndex: 300 }}>
              {editMode && (
                <button className="dropdown-item" onClick={() => { setShowMoreMenu(false); onExitEdit(); }}>
                  View dashboard
                </button>
              )}
              <button className="dropdown-item" onClick={() => { setShowMoreMenu(false); onOpenSettings(); }}>
                <Settings size={13} style={{ marginRight: 6 }} /> Settings
              </button>
              {editMode && activeDashboard.isDraft && (
                <button
                  className="dropdown-item"
                  onClick={() => { setShowMoreMenu(false); handleDiscard(); }}
                  disabled={discardMutation.isPending}
                >
                  <RotateCcw size={13} style={{ marginRight: 6 }} /> Discard draft
                </button>
              )}
            </div>
          )}
        </div>
        )}
      </div>
    </div>
  );
}
