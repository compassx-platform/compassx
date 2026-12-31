import { useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Loader2, MessageSquare } from 'lucide-react';
import { extractApiError, useToast } from '@/lib/toast';
import AgentXComposer from '../components/AgentXComposer';
import ApprovalCard from '../components/ApprovalCard';
import { sendMessage } from '../lib/agentxApi';
import { streamEventContent, type AgentXApproval, type AgentXMessage, type AgentXStreamEvent } from '../lib/agentxTypes';
import {
  useAgentXApprovals,
  useAgentXBriefs,
  useAgentXChannels,
  useAgentXMessages,
  useAgentXModels,
  useAgentXProfile,
  useAgentXTasks,
  useApproveAgentX,
  useDenyAgentX,
  useInvalidateAgentXThread,
  usePatchAgentXProfile,
} from '../hooks/useAgentX';

type ThreadItem =
  | { kind: 'message'; message: AgentXMessage }
  | { kind: 'approval'; approval: Pick<AgentXApproval, 'id' | 'action' | 'target' | 'summary' | 'status'> }
  | { kind: 'note'; id: string; text: string };

function formatTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
}

function asApproval(event: AgentXStreamEvent): Pick<AgentXApproval, 'id' | 'action' | 'target' | 'summary' | 'status'> | null {
  if (event.type !== 'approval' || typeof event.id !== 'string') return null;
  return {
    id: event.id,
    action: typeof event.action === 'string' ? event.action : '',
    target: typeof event.target === 'string' ? event.target : '',
    summary: typeof event.summary === 'string' ? event.summary : 'Approve this action',
    status: typeof event.status === 'string' ? event.status : 'pending',
  };
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError';
}

export default function AgentXHomePage() {
  const toast = useToast();
  const [searchParams] = useSearchParams();
  const requestedChannelId = searchParams.get('channel');

  const profileQuery = useAgentXProfile(true);
  const modelsQuery = useAgentXModels();
  const channelsQuery = useAgentXChannels();
  const approvalsQuery = useAgentXApprovals(true);
  const tasksQuery = useAgentXTasks(true);
  const briefsQuery = useAgentXBriefs(true);
  const patchProfile = usePatchAgentXProfile();
  const approveMutation = useApproveAgentX();
  const denyMutation = useDenyAgentX();

  const channels = channelsQuery.data ?? [];
  const mainChannel = channels.find((channel) => channel.kind === 'main') ?? null;
  const selectedChannel = requestedChannelId
    ? channels.find((channel) => channel.id === requestedChannelId) ?? null
    : mainChannel;
  const channelId = selectedChannel?.id ?? null;

  const messagesQuery = useAgentXMessages(channelId, true);
  const invalidateThread = useInvalidateAgentXThread(channelId);

  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [liveItems, setLiveItems] = useState<ThreadItem[]>([]);
  const [streamError, setStreamError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const channelIdRef = useRef(channelId);
  channelIdRef.current = channelId;

  const approvalsById = useMemo(() => {
    const map = new Map<string, AgentXApproval>();
    for (const approval of approvalsQuery.data ?? []) {
      map.set(approval.id, approval);
    }
    return map;
  }, [approvalsQuery.data]);

  const channelApprovals = useMemo(() => {
    const tasksById = new Map((tasksQuery.data ?? []).map((task) => [task.id, task]));
    return (approvalsQuery.data ?? [])
      .filter((approval) => {
        const task = tasksById.get(approval.task_id);
        return Boolean(channelId && task && task.channel_id === channelId);
      })
      .slice()
      .sort((left, right) => left.created_at.localeCompare(right.created_at) || left.id.localeCompare(right.id));
  }, [approvalsQuery.data, tasksQuery.data, channelId]);

  const persistedItems = useMemo<ThreadItem[]>(() => {
    const items: ThreadItem[] = [];
    const shownApprovalIds = new Set<string>();
    for (const message of messagesQuery.data ?? []) {
      items.push({ kind: 'message', message });
      if (message.approval_id) {
        const approval = approvalsById.get(message.approval_id);
        if (approval) {
          items.push({ kind: 'approval', approval });
          shownApprovalIds.add(approval.id);
        }
      }
    }
    for (const approval of channelApprovals) {
      if (shownApprovalIds.has(approval.id)) continue;
      items.push({ kind: 'approval', approval });
      shownApprovalIds.add(approval.id);
    }
    return items;
  }, [messagesQuery.data, approvalsById, channelApprovals]);

  const threadItems = useMemo<ThreadItem[]>(() => {
    if (liveItems.length === 0) return persistedItems;
    const persistedMessageIds = new Set(
      persistedItems.filter((item) => item.kind === 'message').map((item) => item.message.id),
    );
    const shownApprovalIds = new Set(
      persistedItems.filter((item) => item.kind === 'approval').map((item) => item.approval.id),
    );
    const liveWithoutDuplicates = liveItems.filter((item) => {
      if (item.kind === 'message') return !persistedMessageIds.has(item.message.id);
      if (item.kind !== 'approval') return true;
      if (shownApprovalIds.has(item.approval.id)) return false;
      shownApprovalIds.add(item.approval.id);
      return true;
    });
    return [...persistedItems, ...liveWithoutDuplicates];
  }, [persistedItems, liveItems]);

  useEffect(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setLiveItems([]);
    setStreamError(null);
    setSending(false);
  }, [channelId]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [threadItems.length, sending]);

  const loading =
    profileQuery.isLoading ||
    channelsQuery.isLoading ||
    approvalsQuery.isLoading ||
    tasksQuery.isLoading ||
    (Boolean(channelId) && messagesQuery.isLoading);
  const loadError =
    profileQuery.error ||
    channelsQuery.error ||
    messagesQuery.error ||
    approvalsQuery.error ||
    tasksQuery.error;

  async function handleSelectModel(modelId: number) {
    try {
      await patchProfile.mutateAsync({ model_endpoint_id: modelId });
    } catch (error) {
      toast.error(extractApiError(error));
    }
  }

  async function handleSend() {
    const content = input.trim();
    if (!content || !channelId || sending || profileQuery.data?.model_endpoint_id == null) return;
    const streamChannelId = channelId;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setSending(true);
    setStreamError(null);
    setInput('');
    const nextLive: ThreadItem[] = [];
    setLiveItems([]);
    let sawUserEvent = false;

    const appendLive = (item: ThreadItem) => {
      if (channelIdRef.current !== streamChannelId) return;
      nextLive.push(item);
      setLiveItems([...nextLive]);
    };

    try {
      await sendMessage(
        streamChannelId,
        content,
        (event) => {
          if (channelIdRef.current !== streamChannelId) return;
          if (event.type === 'user' && typeof event.id === 'string') {
            sawUserEvent = true;
            appendLive({
              kind: 'message',
              message: {
                id: event.id,
                workspace_id: '',
                user_id: '',
                channel_id: streamChannelId,
                role: 'user',
                content: streamEventContent(event),
                task_id: null,
                approval_id: null,
                created_at: new Date().toISOString(),
              },
            });
            return;
          }
          if (event.type === 'assistant' && typeof event.id === 'string') {
            appendLive({
              kind: 'message',
              message: {
                id: event.id,
                workspace_id: '',
                user_id: '',
                channel_id: streamChannelId,
                role: 'assistant',
                content: streamEventContent(event),
                task_id: null,
                approval_id: null,
                created_at: new Date().toISOString(),
              },
            });
            return;
          }
          if (event.type === 'tool') {
            const name = typeof event.name === 'string' ? event.name : 'tool';
            appendLive({ kind: 'note', id: `tool-${nextLive.length}`, text: `Used ${name}` });
            return;
          }
          const approval = asApproval(event);
          if (approval) {
            appendLive({ kind: 'approval', approval });
            return;
          }
          if (event.type === 'error') {
            const text = streamEventContent(event) || 'AgentX could not finish this turn.';
            setStreamError(text);
            appendLive({ kind: 'note', id: `error-${nextLive.length}`, text });
          }
        },
        controller.signal,
      );
      if (channelIdRef.current !== streamChannelId) return;
      setLiveItems([]);
      await invalidateThread();
    } catch (error) {
      if (isAbortError(error) || channelIdRef.current !== streamChannelId) return;
      const message = error instanceof Error ? error.message : extractApiError(error);
      setStreamError(message);
      toast.error(message);
      await invalidateThread();
      setLiveItems([]);
      if (!sawUserEvent) setInput(content);
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      if (channelIdRef.current === streamChannelId) setSending(false);
    }
  }

  async function handleApprove(approvalId: string) {
    try {
      await approveMutation.mutateAsync(approvalId);
      await invalidateThread();
      setLiveItems([]);
    } catch (error) {
      toast.error(extractApiError(error));
    }
  }

  async function handleDeny(approvalId: string) {
    try {
      await denyMutation.mutateAsync(approvalId);
      await invalidateThread();
      setLiveItems([]);
    } catch (error) {
      toast.error(extractApiError(error));
    }
  }

  const approvalBusy = approveMutation.isPending || denyMutation.isPending;
  const title = selectedChannel?.kind === 'topic' ? selectedChannel.name : 'Thread';
  const subtitle =
    selectedChannel?.kind === 'topic'
      ? 'A named AgentX work stream that shares private memory with the main thread.'
      : 'Your ongoing AgentX conversation.';
  const modelsError = modelsQuery.error ? extractApiError(modelsQuery.error) : null;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      <div style={{ padding: '1rem 1.5rem 0.75rem' }}>
        <h1 className="page-title" style={{ margin: 0 }}>{title}</h1>
        <p className="page-subtitle" style={{ marginTop: 2 }}>{subtitle}</p>
        {profileQuery.data?.paused && (
          <p style={{ margin: '8px 0 0', fontSize: '0.8125rem', color: 'var(--color-text-muted)' }}>
            Background work is paused. The thread still accepts messages.
          </p>
        )}
      </div>

      {loading && (
        <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8 }}>
          <Loader2 size={18} className="spin" />
          <span style={{ color: 'var(--color-text-muted)' }}>Loading thread…</span>
        </div>
      )}

      {!loading && loadError && (
        <div className="table-empty" style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '2rem' }}>
          <div style={{ textAlign: 'center', maxWidth: 420 }}>
            <div style={{ fontWeight: 600 }}>Could not load the thread</div>
            <div style={{ color: 'var(--color-text-subtle)', marginTop: 4 }}>{extractApiError(loadError)}</div>
          </div>
        </div>
      )}

      {!loading && !loadError && requestedChannelId && !selectedChannel && (
        <div className="table-empty" style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '2rem' }}>
          <div style={{ textAlign: 'center' }}>
            <div style={{ fontWeight: 600 }}>Channel not found</div>
            <div style={{ color: 'var(--color-text-subtle)', marginTop: 4 }}>Open Channels and pick a work stream.</div>
          </div>
        </div>
      )}

      {!loading && !loadError && selectedChannel && (
        <>
          <div style={{ flex: 1, overflowY: 'auto', padding: '0.5rem 1.5rem 1rem' }}>
            {threadItems.length === 0 && !sending && channelApprovals.length === 0 ? (
              <div
                className="table-empty"
                style={{
                  minHeight: 280,
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  justifyContent: 'center',
                  textAlign: 'center',
                }}
              >
                <MessageSquare size={40} style={{ opacity: 0.25, marginBottom: 8 }} />
                <div style={{ fontWeight: 600, fontSize: '1rem' }}>No messages yet</div>
                <div style={{ color: 'var(--color-text-subtle)', marginTop: 4, maxWidth: 360 }}>
                  Briefs, check-ins, and task results will appear in this thread.
                </div>
              </div>
            ) : (
              <div style={{ maxWidth: 780, margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 12 }}>
                {threadItems.map((item, index) => {
                  if (item.kind === 'approval') {
                    return (
                      <ApprovalCard
                        key={`approval-${item.approval.id}-${index}`}
                        approval={item.approval}
                        busy={approvalBusy}
                        onApprove={handleApprove}
                        onDeny={handleDeny}
                      />
                    );
                  }
                  if (item.kind === 'note') {
                    return (
                      <div key={item.id} style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)' }}>
                        {item.text}
                      </div>
                    );
                  }
                  const mine = item.message.role === 'user';
                  return (
                    <div
                      key={item.message.id}
                      style={{
                        alignSelf: mine ? 'flex-end' : 'flex-start',
                        maxWidth: '85%',
                        background: mine ? 'var(--color-primary-bg)' : 'var(--color-surface)',
                        border: '1px solid var(--color-border)',
                        borderRadius: 12,
                        padding: '0.7rem 0.85rem',
                      }}
                    >
                      <div style={{ fontSize: '0.7rem', color: 'var(--color-text-muted)', marginBottom: 4 }}>
                        {item.message.role === 'user' ? 'You' : item.message.role === 'system' ? 'System' : 'AgentX'}
                        {item.message.created_at ? ` · ${formatTime(item.message.created_at)}` : ''}
                      </div>
                      <div style={{ whiteSpace: 'pre-wrap', fontSize: '0.875rem', lineHeight: 1.5 }}>
                        {item.message.content}
                      </div>
                    </div>
                  );
                })}
                {sending && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, color: 'var(--color-text-muted)', fontSize: '0.8125rem' }}>
                    <Loader2 size={14} className="spin" />
                    AgentX is working…
                  </div>
                )}
                {streamError && (
                  <div style={{ color: 'var(--color-danger)', fontSize: '0.8125rem' }}>{streamError}</div>
                )}
                <div ref={bottomRef} />
              </div>
            )}
          </div>
          <AgentXComposer
            input={input}
            onInputChange={setInput}
            onSend={() => void handleSend()}
            sending={sending}
            disabled={!channelId}
            models={modelsQuery.data ?? []}
            selectedModelId={profileQuery.data?.model_endpoint_id ?? null}
            onSelectModel={(modelId) => void handleSelectModel(modelId)}
            modelsLoading={modelsQuery.isLoading}
            modelsError={modelsError}
          />
        </>
      )}
    </div>
  );
}
