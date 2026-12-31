import { useState } from 'react';
import { Hash, Loader2, Plus } from 'lucide-react';
import { useScopedNavigate } from '@/lib/appNavigation';
import { extractApiError, useToast } from '@/lib/toast';
import { useAgentXChannels, useCreateAgentXChannel } from '../hooks/useAgentX';

export default function AgentXChannelsPage() {
  const toast = useToast();
  const navigate = useScopedNavigate();
  const channelsQuery = useAgentXChannels();
  const createChannel = useCreateAgentXChannel();
  const [name, setName] = useState('');

  const channels = channelsQuery.data ?? [];
  const topicChannels = channels.filter((channel) => channel.kind !== 'main');

  async function handleCreate() {
    const trimmed = name.trim();
    if (!trimmed) {
      toast.error('Channel name is required.');
      return;
    }
    try {
      const channel = await createChannel.mutateAsync(trimmed);
      setName('');
      toast.success(`Created ${channel.name}.`);
      navigate(`/home?channel=${encodeURIComponent(channel.id)}`);
    } catch (error) {
      toast.error(extractApiError(error));
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      <div style={{ padding: '1rem 1.5rem 0.75rem' }}>
        <h1 className="page-title" style={{ margin: 0 }}>Channels</h1>
        <p className="page-subtitle" style={{ marginTop: 2 }}>
          Named work streams that share the same private memory as the main thread.
        </p>
      </div>

      <div style={{ padding: '0 1.5rem 1rem', display: 'flex', gap: 8, maxWidth: 640 }}>
        <input
          className="form-input"
          value={name}
          onChange={(event) => setName(event.target.value)}
          placeholder="New channel name"
          onKeyDown={(event) => {
            if (event.key === 'Enter') void handleCreate();
          }}
        />
        <button
          type="button"
          className="btn-primary"
          onClick={() => void handleCreate()}
          disabled={createChannel.isPending}
        >
          {createChannel.isPending ? <Loader2 size={14} className="spin" /> : <Plus size={14} />}
          Create
        </button>
      </div>

      {channelsQuery.isLoading && (
        <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8 }}>
          <Loader2 size={18} className="spin" />
          <span style={{ color: 'var(--color-text-muted)' }}>Loading channels…</span>
        </div>
      )}

      {!channelsQuery.isLoading && channelsQuery.error && (
        <div className="table-empty" style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '2rem' }}>
          <div style={{ textAlign: 'center' }}>
            <div style={{ fontWeight: 600 }}>Could not load channels</div>
            <div style={{ color: 'var(--color-text-subtle)', marginTop: 4 }}>{extractApiError(channelsQuery.error)}</div>
          </div>
        </div>
      )}

      {!channelsQuery.isLoading && !channelsQuery.error && (
        <div style={{ flex: 1, overflowY: 'auto', padding: '0 1.5rem 1.5rem' }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 720 }}>
            {channels
              .filter((channel) => channel.kind === 'main')
              .map((channel) => (
                <button
                  key={channel.id}
                  type="button"
                  className="glass"
                  onClick={() => navigate('/home')}
                  style={{
                    textAlign: 'left',
                    borderRadius: 10,
                    padding: '0.85rem 1rem',
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: 10,
                  }}
                >
                  <Hash size={16} style={{ color: 'var(--color-primary)' }} />
                  <div>
                    <div style={{ fontWeight: 600 }}>{channel.name || 'Main thread'}</div>
                    <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)' }}>Main thread</div>
                  </div>
                </button>
              ))}

            {topicChannels.length === 0 ? (
              <div
                className="table-empty"
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  justifyContent: 'center',
                  padding: '3rem 1.5rem',
                  textAlign: 'center',
                }}
              >
                <Hash size={40} style={{ opacity: 0.25, marginBottom: 8 }} />
                <div style={{ fontWeight: 600, fontSize: '1rem' }}>No channels yet</div>
                <div style={{ color: 'var(--color-text-subtle)', marginTop: 4, maxWidth: 360 }}>
                  Create a channel when you want a separate work stream. The main thread always exists.
                </div>
              </div>
            ) : (
              topicChannels.map((channel) => (
                <button
                  key={channel.id}
                  type="button"
                  className="glass"
                  onClick={() => navigate(`/home?channel=${encodeURIComponent(channel.id)}`)}
                  style={{
                    textAlign: 'left',
                    borderRadius: 10,
                    padding: '0.85rem 1rem',
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: 10,
                  }}
                >
                  <Hash size={16} style={{ color: 'var(--color-primary)' }} />
                  <div>
                    <div style={{ fontWeight: 600 }}>{channel.name}</div>
                    <div style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)' }}>Topic channel</div>
                  </div>
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
