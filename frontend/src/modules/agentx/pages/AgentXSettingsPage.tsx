import { useEffect, useRef, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { extractApiError, useToast } from '@/lib/toast';
import { useAgentXModels, useAgentXProfile, usePatchAgentXProfile } from '../hooks/useAgentX';

export default function AgentXSettingsPage() {
  const toast = useToast();
  const profileQuery = useAgentXProfile();
  const modelsQuery = useAgentXModels();
  const patchProfile = usePatchAgentXProfile();

  const [modelId, setModelId] = useState('');
  const [briefTime, setBriefTime] = useState('08:00');
  const [timezone, setTimezone] = useState('');
  const [intervalMinutes, setIntervalMinutes] = useState('180');
  const [paused, setPaused] = useState(false);
  const hydratedProfileId = useRef<string | null>(null);
  const dirtyRef = useRef(false);

  function markDirty() {
    dirtyRef.current = true;
  }

  useEffect(() => {
    const profile = profileQuery.data;
    if (!profile) return;
    if (hydratedProfileId.current === profile.id && dirtyRef.current) return;
    setModelId(profile.model_endpoint_id != null ? String(profile.model_endpoint_id) : '');
    setBriefTime(profile.brief_time || '08:00');
    setTimezone(profile.timezone ?? '');
    setIntervalMinutes(String(profile.check_in_interval_minutes ?? 180));
    setPaused(Boolean(profile.paused));
    hydratedProfileId.current = profile.id;
    dirtyRef.current = false;
  }, [profileQuery.data]);

  async function handleSave() {
    const minutes = Number(intervalMinutes);
    if (!Number.isInteger(minutes) || minutes < 1) {
      toast.error('Check-in interval must be a positive number of minutes.');
      return;
    }
    try {
      const profile = await patchProfile.mutateAsync({
        model_endpoint_id: modelId ? Number(modelId) : null,
        brief_time: briefTime,
        timezone: timezone.trim() || null,
        check_in_interval_minutes: minutes,
        paused,
      });
      setModelId(profile.model_endpoint_id != null ? String(profile.model_endpoint_id) : '');
      setBriefTime(profile.brief_time || '08:00');
      setTimezone(profile.timezone ?? '');
      setIntervalMinutes(String(profile.check_in_interval_minutes ?? 180));
      setPaused(Boolean(profile.paused));
      dirtyRef.current = false;
      toast.success('AgentX settings saved.');
    } catch (error) {
      toast.error(extractApiError(error));
    }
  }

  const loading = profileQuery.isLoading;
  const loadError = profileQuery.error;
  const modelsError = modelsQuery.error ? extractApiError(modelsQuery.error) : null;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      <div style={{ padding: '1rem 1.5rem 0.75rem' }}>
        <h1 className="page-title" style={{ margin: 0 }}>Settings</h1>
        <p className="page-subtitle" style={{ marginTop: 2 }}>
          Model, brief time, timezone, check-in interval, and background pause.
        </p>
      </div>

      {loading && (
        <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8 }}>
          <Loader2 size={18} className="spin" />
          <span style={{ color: 'var(--color-text-muted)' }}>Loading settings…</span>
        </div>
      )}

      {!loading && loadError && (
        <div className="table-empty" style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '2rem' }}>
          <div style={{ textAlign: 'center' }}>
            <div style={{ fontWeight: 600 }}>Could not load settings</div>
            <div style={{ color: 'var(--color-text-subtle)', marginTop: 4 }}>{extractApiError(loadError)}</div>
          </div>
        </div>
      )}

      {!loading && !loadError && profileQuery.data && (
        <div style={{ padding: '0 1.5rem 1.5rem' }}>
          <div className="glass" style={{ borderRadius: 10, padding: '1rem', maxWidth: 560, display: 'grid', gap: 12 }}>
            <div>
              <label className="label" htmlFor="agentx-settings-model">Model</label>
              <select
                id="agentx-settings-model"
                className="form-input"
                value={modelId}
                onChange={(event) => {
                  markDirty();
                  setModelId(event.target.value);
                }}
              >
                <option value="">{modelId ? 'No model selected' : 'Select a model'}</option>
                {(modelsQuery.data ?? []).map((model) => (
                  <option key={model.id} value={model.id}>
                    {model.name}
                    {model.is_default ? ' (default)' : ''}
                  </option>
                ))}
              </select>
              {modelsQuery.isLoading && (
                <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)', marginTop: 4 }}>Loading models…</div>
              )}
              {modelsError && (
                <div style={{ fontSize: '0.75rem', color: 'var(--color-danger)', marginTop: 4 }}>{modelsError}</div>
              )}
            </div>
            <div>
              <label className="label" htmlFor="agentx-settings-brief-time">Brief time</label>
              <input
                id="agentx-settings-brief-time"
                className="form-input"
                type="time"
                value={briefTime}
                onChange={(event) => {
                  markDirty();
                  setBriefTime(event.target.value);
                }}
              />
            </div>
            <div>
              <label className="label" htmlFor="agentx-settings-timezone">Timezone</label>
              <input
                id="agentx-settings-timezone"
                className="form-input"
                value={timezone}
                onChange={(event) => {
                  markDirty();
                  setTimezone(event.target.value);
                }}
                placeholder="UTC if empty, e.g. Asia/Kolkata"
              />
            </div>
            <div>
              <label className="label" htmlFor="agentx-settings-interval">Check-in interval (minutes)</label>
              <input
                id="agentx-settings-interval"
                className="form-input"
                type="number"
                min={1}
                value={intervalMinutes}
                onChange={(event) => {
                  markDirty();
                  setIntervalMinutes(event.target.value);
                }}
              />
            </div>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.875rem' }}>
              <input
                type="checkbox"
                checked={paused}
                onChange={(event) => {
                  markDirty();
                  setPaused(event.target.checked);
                }}
              />
              Pause background work
            </label>
            <div>
              <button
                type="button"
                className="btn-primary"
                onClick={() => void handleSave()}
                disabled={patchProfile.isPending}
              >
                {patchProfile.isPending ? <Loader2 size={14} className="spin" /> : null}
                Save settings
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
