import { Mic } from 'lucide-react';
import { useWorkspaceContext } from '@/lib/workspaceContext';
import { useCurrentWorkspaceSlug } from '@/lib/appNavigation';
import { useUpdateWorkspaceSettings, useWorkspaceSettings } from '@/lib/workspaceSettingsApi';
import { useToast } from '@/lib/toast';
import './workspace-settings.css';

export default function PreviewsPage() {
  const workspaceCtx = useWorkspaceContext();
  const workspaceSlug = useCurrentWorkspaceSlug() || workspaceCtx?.slug || 'default';
  const { data: settings, isLoading } = useWorkspaceSettings(workspaceSlug);
  const updateSettings = useUpdateWorkspaceSettings(workspaceSlug);
  const toast = useToast();
  const voiceOn = settings?.voice_enabled !== false;
  const canEdit = Boolean(
    workspaceCtx?.is_account_admin
    || workspaceCtx?.current_user_role === 'workspace_admin'
    || workspaceCtx?.current_user_role === 'admin',
  );

  const setVoice = (enabled: boolean) => {
    updateSettings.mutate(
      { voice_enabled: enabled },
      {
        onSuccess: () => toast.success(enabled ? 'Voice is on for this workspace.' : 'Voice is off for this workspace.'),
        onError: () => toast.error('Could not update Voice.'),
      },
    );
  };

  return (
    <div className="ws-settings-page animate-fade-in">
      <div className="ws-settings-header">
        <h1 className="ws-settings-title">Previews</h1>
        <p className="ws-settings-subtitle">
          Turn preview features on or off for this workspace. The choice applies to everyone here.
        </p>
      </div>
      <div className="ws-settings-container">
        <section className="ws-section">
          <h2 className="ws-section-header">Available previews</h2>
          <div className="ws-setting-item">
            <div className="ws-setting-info">
              <div className="ws-setting-label">
                <Mic size={15} style={{ marginRight: 6, verticalAlign: 'text-bottom' }} />
                Voice
              </div>
              <p className="ws-setting-desc">
                Speak or type a command from the microphone on every page. Navigation and questions use the voice model chosen in Workspace settings.
              </p>
            </div>
            <div className="ws-setting-control">
              <button
                type="button"
                role="switch"
                aria-checked={voiceOn}
                aria-label="Voice"
                disabled={!canEdit || isLoading || updateSettings.isPending}
                onClick={() => setVoice(!voiceOn)}
                style={{
                  width: 44,
                  height: 26,
                  borderRadius: 999,
                  border: 'none',
                  padding: 3,
                  cursor: canEdit ? 'pointer' : 'not-allowed',
                  background: voiceOn ? 'var(--color-primary, #4f46e5)' : 'var(--color-border, #d1d5db)',
                  opacity: !canEdit || updateSettings.isPending ? 0.6 : 1,
                }}
              >
                <span
                  style={{
                    display: 'block',
                    width: 20,
                    height: 20,
                    borderRadius: 999,
                    background: '#fff',
                    transform: voiceOn ? 'translateX(18px)' : 'translateX(0)',
                    transition: 'transform 0.15s ease',
                  }}
                />
              </button>
            </div>
          </div>
          {!canEdit && (
            <p className="ws-setting-desc" style={{ padding: '0 4px 12px' }}>
              A workspace admin can change previews.
            </p>
          )}
        </section>
      </div>
    </div>
  );
}
