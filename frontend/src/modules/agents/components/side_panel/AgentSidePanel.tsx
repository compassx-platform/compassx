import React, { useState, useRef, useEffect, useCallback, useMemo } from 'react';
import {
  Bot,
  Plus,
  X,
  Maximize2,
  ChevronDown,
  Sparkles,
  MessageSquare,
  SquarePen,
  History,
  MoreVertical,
  Trash2,
  SlidersHorizontal,
  FileCode,
  LayoutDashboard,
  Database,
  ExternalLink,
  Check,
} from 'lucide-react';
import { useQueryClient } from '@tanstack/react-query';
import { useScopedNavigate } from '@/lib/appNavigation';
import { useToast } from '@/lib/toast';
import { getToken } from '@/lib/auth';
import api from '@/lib/api';

import { useAgents, type AgentListItem } from '@/modules/agents/hooks/useAgents';
import { fetchAIGatewayModels } from '@/modules/ai_gateway/api';
import { chooseChatModel, readChatModelChoice, writeChatModelChoice } from '@/modules/agents/lib/chatModelChoice';
import {
  useChatSessions,
  useChatMessages,
  useSessionPlans,
  useCreateSession,
  useDeleteSession,
  type ChatSession,
} from '@/modules/agents/hooks/useChat';
import { useChatStore } from '@/modules/agents/stores/chatStore';
import { useAgentSidePanelStore } from '@/modules/agents/stores/agentSidePanelStore';
import { useCurrentPageContext } from '@/modules/agents/hooks/useCurrentPageContext';

import { ChatMessageList } from '@/modules/agents/components/chat/ChatMessageList';
import { ChatComposer } from '@/modules/agents/components/chat/ChatComposer';
import { messageWithAttachments } from '@/modules/agents/components/chat/MessageBubble';
import { ChatPlanDock, planTitle } from '@/modules/agents/components/PlanPanel';
import { parseThoughtContent } from '@/modules/agents/components/chat/ThoughtAccordion';
import { useNotebookStore } from '@/modules/notebooks/store/notebookStore';

export default function AgentSidePanel() {
  const queryClient = useQueryClient();
  const navigate = useScopedNavigate();
  const toast = useToast();

  const {
    isOpen,
    setOpen,
    selectedAgentId,
    setSelectedAgentId,
    activeSessionPerAgent,
    setActiveSession,
    panelWidth,
    setPanelWidth,
  } = useAgentSidePanelStore();

  const { scopedPathname, buildPageContextPayload } = useCurrentPageContext();

  // Queries
  const { data: agents = [] } = useAgents();
  const [gatewayModels, setGatewayModels] = useState<{ id: string; label: string }[]>([]);
  const activeAgents = useMemo(() => agents.filter((a) => a.is_active), [agents]);

  // Ensure an agent is selected if none chosen
  useEffect(() => {
    if (activeAgents.length > 0 && (selectedAgentId == null || !activeAgents.some((a) => a.id === selectedAgentId))) {
      setSelectedAgentId(activeAgents[0].id);
    }
  }, [activeAgents, selectedAgentId, setSelectedAgentId]);

  const currentAgent = useMemo(
    () => activeAgents.find((a) => a.id === selectedAgentId) || activeAgents[0] || null,
    [activeAgents, selectedAgentId]
  );

  const effectiveAgentId = currentAgent?.id ?? null;

  // Sessions for active agent
  const { data: sessions = [] } = useChatSessions(effectiveAgentId);
  const createSession = useCreateSession();
  const deleteSession = useDeleteSession();

  const activeSessionId = effectiveAgentId ? activeSessionPerAgent[effectiveAgentId] ?? null : null;

  // Auto-select or create session when agent is selected
  useEffect(() => {
    if (!effectiveAgentId) return;
    const currentSession = activeSessionPerAgent[effectiveAgentId];
    if (currentSession && sessions.some((s) => s.id === currentSession)) {
      return;
    }
    if (sessions.length > 0) {
      setActiveSession(effectiveAgentId, sessions[0].id);
      return;
    }
    if (!createSession.isPending) {
      createSession.mutate(
        { agentId: effectiveAgentId },
        {
          onSuccess: (newSession) => {
            setActiveSession(effectiveAgentId, newSession.id);
          },
        }
      );
    }
  }, [effectiveAgentId, sessions, activeSessionPerAgent, setActiveSession, createSession]);

  // Messages & Plans for current active session
  const { data: messages = [] } = useChatMessages(effectiveAgentId, activeSessionId);
  const { data: storedPlans = [] } = useSessionPlans(effectiveAgentId, activeSessionId);

  // Chat Store for streaming
  const {
    streamingText,
    isStreaming,
    streamingSessionId,
    activeToolName,
    activeToolArgs,
    streamingSteps,
    appendStreamingText,
    setStreaming,
    setActiveTool,
    addStreamingTimelineItem,
    setStreamingAgent,
    resetStream,
  } = useChatStore();

  const isCurrentSessionStreaming = isStreaming && (streamingSessionId == null || streamingSessionId === activeSessionId);

  // Form / Composer state
  const [input, setInput] = useState('');
  const [chatMode, setChatMode] = useState<'agent' | 'plan'>('agent');
  const [selectedModel, setSelectedModel] = useState(() => readChatModelChoice(effectiveAgentId));
  const handleSelectModel = useCallback((modelId: string) => {
    setSelectedModel(modelId);
    writeChatModelChoice(effectiveAgentId, modelId);
  }, [effectiveAgentId]);
  useEffect(() => {
    let cancelled = false;
    fetchAIGatewayModels()
      .then((models) => {
        if (cancelled) return;
        const options = (models || []).map((model) => ({ id: model.id, label: model.id, isDefault: Boolean(model.is_default) }));
        setGatewayModels(options);
        setSelectedModel(chooseChatModel(options, effectiveAgentId, currentAgent?.model));
      })
      .catch(() => {
        if (!cancelled) setGatewayModels([]);
      });
    return () => {
      cancelled = true;
    };
  }, [currentAgent?.model, effectiveAgentId]);
  const [optimisticUserMsg, setOptimisticUserMsg] = useState<{ sessionId: number; content: string } | null>(null);

  // File upload state
  const [attachedFiles, setAttachedFiles] = useState<File[]>([]);
  const [uploadedDocIds, setUploadedDocIds] = useState<number[]>([]);

  // Dropdown toggles
  const [agentDropdownOpen, setAgentDropdownOpen] = useState(false);
  const [sessionDropdownOpen, setSessionDropdownOpen] = useState(false);
  const [moreMenuOpen, setMoreMenuOpen] = useState(false);
  const agentDropdownRef = useRef<HTMLDivElement>(null);
  const sessionDropdownRef = useRef<HTMLDivElement>(null);
  const moreMenuRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const streamIdRef = useRef<string | null>(null);

  // Close dropdowns on outside click
  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (agentDropdownRef.current && !agentDropdownRef.current.contains(e.target as Node)) {
        setAgentDropdownOpen(false);
      }
      if (sessionDropdownRef.current && !sessionDropdownRef.current.contains(e.target as Node)) {
        setSessionDropdownOpen(false);
      }
      if (moreMenuRef.current && !moreMenuRef.current.contains(e.target as Node)) {
        setMoreMenuOpen(false);
      }
    }
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  // Resizable left border
  const [isResizing, setIsResizing] = useState(false);
  const handleMouseDownResize = useCallback(
    (e: React.MouseEvent) => {
      e.preventDefault();
      setIsResizing(true);
      const startX = e.clientX;
      const startW = panelWidth;

      const onMouseMove = (moveEvent: MouseEvent) => {
        const delta = startX - moveEvent.clientX;
        const newW = Math.max(300, Math.min(800, startW + delta));
        setPanelWidth(newW);
      };

      const onMouseUp = () => {
        setIsResizing(false);
        window.removeEventListener('mousemove', onMouseMove);
        window.removeEventListener('mouseup', onMouseUp);
      };

      window.addEventListener('mousemove', onMouseMove);
      window.addEventListener('mouseup', onMouseUp);
    },
    [panelWidth, setPanelWidth]
  );

  // Upload files handler
  const handleUploadFiles = useCallback(
    async (incomingFiles: File[]) => {
      if (!incomingFiles.length || !effectiveAgentId || !activeSessionId) return;
      setAttachedFiles((prev) => [...prev, ...incomingFiles]);

      for (const file of incomingFiles) {
        const formData = new FormData();
        formData.append('files', file);
        try {
          const res = await api.post(
            `/agents/${effectiveAgentId}/sessions/${activeSessionId}/documents`,
            formData,
            { headers: { 'Content-Type': 'multipart/form-data' } }
          );
          const uploaded = res.data?.uploaded;
          if (Array.isArray(uploaded)) {
            const ids = uploaded.filter((u: any) => u.ok && u.doc_id).map((u: any) => u.doc_id);
            if (ids.length > 0) {
              setUploadedDocIds((prev) => [...prev, ...ids]);
            }
          }
        } catch {
          toast.error(`Failed to upload file ${file.name}`);
        }
      }
    },
    [effectiveAgentId, activeSessionId, toast]
  );

  const handleRemoveFile = useCallback((idx: number) => {
    setAttachedFiles((prev) => prev.filter((_, i) => i !== idx));
  }, []);

  // Expand to Full Page
  const handleExpandToFullPage = useCallback(() => {
    if (!effectiveAgentId) return;
    setOpen(false);
    if (activeSessionId) {
      navigate(`/agents/${effectiveAgentId}/chat/${activeSessionId}`);
    } else {
      navigate(`/agents/${effectiveAgentId}/chat`);
    }
  }, [effectiveAgentId, activeSessionId, navigate, setOpen]);

  // Create new session
  const handleNewSession = useCallback(() => {
    if (!effectiveAgentId) return;
    createSession.mutate(
      { agentId: effectiveAgentId },
      {
        onSuccess: (newSession) => {
          setActiveSession(effectiveAgentId, newSession.id);
          setSessionDropdownOpen(false);
          toast.success('Started new conversation');
        },
      }
    );
  }, [effectiveAgentId, createSession, setActiveSession, toast]);

  // Send message turn
  const handleSendMessage = async (textOverride?: string, modeOverride?: 'agent' | 'plan') => {
    const textToSend = textOverride !== undefined ? textOverride : input.trim();
    const filesForMessage = textOverride !== undefined ? [] : attachedFiles;
    const contentToSend = messageWithAttachments(textToSend, filesForMessage);
    const documentIds = textOverride !== undefined ? [] : uploadedDocIds;
    if (!contentToSend || !effectiveAgentId || !activeSessionId || isStreaming) return;

    if (textOverride === undefined) {
      setInput('');
      setAttachedFiles([]);
      setUploadedDocIds([]);
    }

    setOptimisticUserMsg({ sessionId: activeSessionId, content: contentToSend });
    resetStream();
    setStreaming(true, activeSessionId);

    requestAnimationFrame(() => {
      scrollToBottom('smooth');
    });

    const pageContext = buildPageContextPayload();
    const token = getToken();

    const baseUrl = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '');
    const match = window.location.pathname.match(/^\/w\/([^/]+)/);
    const workspaceSlug = match ? match[1] : null;
    const url = `${baseUrl}/agents/${effectiveAgentId}/sessions/${activeSessionId}/stream${workspaceSlug ? `?workspace=${workspaceSlug}` : ''}`;

    const controller = new AbortController();
    abortRef.current = controller;
    streamIdRef.current = null;

    try {
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (token) {
        headers['authkey'] = token;
        headers['Authorization'] = `Bearer ${token}`;
      }
      if (workspaceSlug) headers['X-Workspace-Slug'] = workspaceSlug;

      const resp = await fetch(url, {
        method: 'POST',
        headers,
        body: JSON.stringify({
          content: contentToSend,
          sandbox: false,
          mode: modeOverride || chatMode,
          gateway_model: selectedModel || undefined,
          context: pageContext,
          document_ids: documentIds.length > 0 ? documentIds : undefined,
        }),
        signal: controller.signal,
      });

      setUploadedDocIds([]);

      if (!resp.ok) {
        throw new Error(`Chat request failed with status ${resp.status}`);
      }

      const reader = resp.body?.getReader();
      if (!reader) throw new Error('No readable stream body');

      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() ?? '';

        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          const raw = line.slice(6).trim();
          if (!raw || raw === '[DONE]') continue;

          try {
            const ev = JSON.parse(raw);

            if (ev.type === 'stream_started' && ev.stream_id) {
              streamIdRef.current = ev.stream_id;
            }

            // Swarm: update which agent is currently streaming
            if (ev.agent_name !== undefined) {
              setStreamingAgent(
                ev.agent_name ?? null,
                ev.agent_color ?? null,
                ev.invocation_depth ?? 0
              );
            }

            if (ev.type === 'text' && ev.delta) {
              appendStreamingText(ev.delta);
            } else if (ev.type === 'tool_start') {
              const currentText = useChatStore.getState().streamingText;
              if (currentText) {
                const { thought } = parseThoughtContent(currentText);
                if (thought) {
                  const items = thought
                    .split(/\n+/)
                    .map((item) => item.trim().replace(/^[-*•]\s*/, ''))
                    .filter((item) => item.length > 0);
                  items.forEach((txt) => addStreamingTimelineItem({ type: 'thought', text: txt }));
                }
                useChatStore.setState({ streamingText: '' });
              }
              setActiveTool(ev.tool_name ?? 'tool', ev.args);
            } else if (ev.type === 'tool_end') {
              addStreamingTimelineItem({
                type: 'tool',
                name: ev.tool_name ?? 'tool',
                args: ev.args,
                result: ev.result,
                error: ev.error,
                ok: ev.ok,
              });
              setActiveTool(null);

              // Apply live notebook cell operations if returned
              if (ev.ok && ev.tool_name === 'notebook_manager') {
                const operation = typeof ev.args?.operation === 'string' ? ev.args.operation : undefined;
                const payload = (ev.args?.payload as Record<string, unknown> | undefined) ?? {};
                const data = (ev.result?.data as Record<string, unknown> | undefined) ?? (ev.result as Record<string, unknown> | undefined);

                if (operation === 'edit_cell' || operation === 'propose_cell_edit' || operation === 'apply_notebook_edit') {
                  const code = (payload.code as string | undefined) ?? (data?.code as string | undefined);
                  const cellIndex = Number(payload.cell_index ?? data?.cell_index);
                  const cellType = (payload.cell_type as string | undefined) === 'markdown' ? 'markdown' : 'code';
                  const explanation = (payload.explanation as string | undefined) ?? (data?.explanation as string | undefined);

                  if (code) {
                    const currentCells = useNotebookStore.getState().cells;
                    const targetId = Number.isInteger(cellIndex) && cellIndex >= 0 ? currentCells[cellIndex]?.id : undefined;
                    useNotebookStore.getState().proposeAgentCellEdit({
                      action: 'replace_cell',
                      cellType,
                      proposedSource: code,
                      targetId,
                      explanation,
                    });
                  }
                } else if (operation === 'add_multiple_cells' || operation === 'add_cells') {
                  const cellsList = Array.isArray(payload.cells) ? payload.cells : Array.isArray(data?.cells) ? data.cells : [];
                  const insertAfterIndex = Number(payload.insert_after_cell_index ?? data?.insert_after_cell_index);
                  const currentCells = useNotebookStore.getState().cells;
                  let afterId = Number.isInteger(insertAfterIndex) && insertAfterIndex >= 0 ? currentCells[insertAfterIndex]?.id : undefined;

                  cellsList.forEach((c: any) => {
                    const code = c?.code?.trim();
                    if (!code) return;
                    const cellType = c?.cell_type === 'markdown' || c?.cell_type === 'raw' ? c.cell_type : 'code';
                    const createdId = useNotebookStore.getState().proposeAgentCellEdit({
                      action: 'insert_below',
                      cellType,
                      proposedSource: code,
                      afterId,
                      explanation: c?.explanation || (payload.explanation as string | undefined),
                    });
                    afterId = createdId ?? afterId;
                  });
                } else if (operation === 'run_cell') {
                  const cellIndex = Number(payload.cell_index ?? data?.cell_index);
                  const cell = Number.isInteger(cellIndex) ? useNotebookStore.getState().cells[cellIndex] : undefined;
                  if (cell && cell.type === 'code' && data?.outputs) {
                    useNotebookStore.getState().clearOutput(cell.id);
                    const outputs = Array.isArray(data.outputs) ? data.outputs : [];
                    outputs.forEach((out: any) => {
                      useNotebookStore.getState().appendOutput(cell.id, {
                        type: out.output_type === 'stream' ? 'stream'
                          : out.output_type === 'execute_result' ? 'result'
                          : out.output_type === 'display_data' ? 'display'
                          : 'error',
                        name: out.name === 'stderr' ? 'stderr' : 'stdout',
                        text: Array.isArray(out.text) ? out.text.join('') : (out.text || ''),
                        execution_count: out.execution_count ?? null,
                        data: out.data || {},
                        metadata: out.metadata || {},
                        ename: out.ename || '',
                        evalue: out.evalue || '',
                        traceback: out.traceback || [],
                      } as any);
                    });
                    if (data.execution_count !== undefined) {
                      useNotebookStore.getState().setExecutionCount(cell.id, data.execution_count as number);
                    }
                  }
                } else if (operation === 'approve_cell_edit' && data) {
                  const cellIndex = Number(data.cell_index);
                  const cell = Number.isInteger(cellIndex) ? useNotebookStore.getState().cells[cellIndex] : undefined;
                  if (cell) {
                    useNotebookStore.getState().acceptAgentCellEdit(cell.id);
                  }
                } else if (operation === 'reject_cell_edit' && data) {
                  const cellIndex = Number(data.cell_index);
                  const cell = Number.isInteger(cellIndex) ? useNotebookStore.getState().cells[cellIndex] : undefined;
                  if (cell) {
                    useNotebookStore.getState().rejectAgentCellEdit(cell.id);
                  }
                }
              }

              queryClient.invalidateQueries({
                queryKey: ['agents', effectiveAgentId, 'sessions', activeSessionId, 'changes'],
              });
              queryClient.invalidateQueries({
                queryKey: ['agents', effectiveAgentId, 'sessions', activeSessionId, 'plans'],
              });
            } else if (ev.tool_name === 'create_plan' || ev.tool_name === 'mark_step' || ev.tool_name === 'approve_plan') {
              queryClient.invalidateQueries({
                queryKey: ['agents', effectiveAgentId, 'sessions', activeSessionId, 'plans'],
              });
            } else if (ev.type === 'handoff') {
              addStreamingTimelineItem({
                type: 'tool',
                name: 'handoff',
                args: { target_agent: ev.target_agent, reason: ev.reason },
                result: { success: true },
                ok: true,
              });
            } else if (ev.type === 'error') {
              const errMsg = ev.message ?? 'Agent error';
              toast.error(errMsg);
              appendStreamingText(`\n\n> ⚠️ **Error**: ${errMsg}`);
              setActiveTool(null);
            } else if (ev.type === 'done') {
              queryClient.invalidateQueries({
                queryKey: ['agents', effectiveAgentId, 'sessions', activeSessionId, 'messages'],
              }).then(() => setOptimisticUserMsg(null));
              queryClient.invalidateQueries({
                queryKey: ['agents', effectiveAgentId, 'sessions'],
              });
            }
          } catch {
            // skip malformed JSON chunk
          }
        }
      }
    } catch (err: any) {
      if (err?.name !== 'AbortError') {
        toast.error(`Stream error: ${err?.message || 'Connection failed'}`);
        appendStreamingText(`\n\n> ⚠️ **Stream Error**: ${err?.message || 'Connection failed'}`);
      }
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        streamIdRef.current = null;
      }
      setStreaming(false);
      setActiveTool(null);
      queryClient.invalidateQueries({
        queryKey: ['agents', effectiveAgentId, 'sessions', activeSessionId, 'messages'],
      }).then(() => setOptimisticUserMsg(null));
      queryClient.invalidateQueries({
        queryKey: ['agents', effectiveAgentId, 'sessions', activeSessionId, 'changes'],
      });
      queryClient.invalidateQueries({
        queryKey: ['agents', effectiveAgentId, 'sessions', activeSessionId, 'context'],
      });
      queryClient.invalidateQueries({
        queryKey: ['agents', effectiveAgentId, 'sessions', activeSessionId, 'plans'],
      });
      queryClient.invalidateQueries({
        queryKey: ['agents', effectiveAgentId, 'sessions'],
      });
    }
  };

  const stopStreaming = () => {
    const streamId = streamIdRef.current;
    // Closing the connection alone leaves the turn running server-side; cancel it explicitly.
    if (streamId) {
      api.post(`/streams/${streamId}/cancel`).catch(() => {});
    }
    abortRef.current?.abort();
  };

  const messagesContainerRef = useRef<HTMLDivElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const latestUserMsgRef = useRef<HTMLDivElement>(null);
  const isUserScrolledUpRef = useRef(false);
  const initialScrollDoneRef = useRef<number | null>(null);

  const scrollToBottom = useCallback((behavior: ScrollBehavior = 'smooth') => {
    messagesEndRef.current?.scrollIntoView({ behavior, block: 'end' });
  }, []);

  const handleMessagesScroll = useCallback(() => {
    const container = messagesContainerRef.current;
    if (!container) return;
    const threshold = 120;
    const distanceFromBottom = container.scrollHeight - container.scrollTop - container.clientHeight;
    isUserScrolledUpRef.current = distanceFromBottom > threshold;
  }, []);

  useEffect(() => {
    if (activeSessionId == null) {
      initialScrollDoneRef.current = null;
      return;
    }
    if (messages.length > 0 && initialScrollDoneRef.current !== activeSessionId) {
      initialScrollDoneRef.current = activeSessionId;
      isUserScrolledUpRef.current = false;
      requestAnimationFrame(() => scrollToBottom('auto'));
    }
  }, [activeSessionId, messages.length, scrollToBottom]);

  useEffect(() => {
    if (isCurrentSessionStreaming && !isUserScrolledUpRef.current) {
      scrollToBottom('smooth');
    }
  }, [isCurrentSessionStreaming, streamingText, streamingSteps, activeToolName, scrollToBottom]);

  // Context pill indicator based on active route
  const contextIndicator = useMemo(() => {
    if (scopedPathname.startsWith('/notebooks/open') || scopedPathname.endsWith('.ipynb')) {
      return { icon: FileCode, label: 'Notebook Context Active', color: '#2563eb', bg: '#eff6ff' };
    }
    if (scopedPathname.startsWith('/dashboards')) {
      return { icon: LayoutDashboard, label: 'Dashboard Context Active', color: '#7c3aed', bg: '#f5f3ff' };
    }
    if (scopedPathname.startsWith('/catalog') || scopedPathname.startsWith('/data-catalog')) {
      return { icon: Database, label: 'Catalog Context Active', color: '#059669', bg: '#ecfdf5' };
    }
    return null;
  }, [scopedPathname]);

  const activeSessionTitle = useMemo(() => {
    const s = sessions.find((item) => item.id === activeSessionId);
    return s?.title || (activeSessionId ? `Session #${activeSessionId}` : 'New Session');
  }, [sessions, activeSessionId]);

  return (
    <div
      style={{
        width: panelWidth,
        height: '100%',
        display: 'flex',
        flexDirection: 'column',
        background: '#ffffff',
        position: 'relative',
        zIndex: 50,
      }}
    >
      {/* 1. Left Resize Handle */}
      <div
        onMouseDown={handleMouseDownResize}
        title="Drag to resize panel"
        style={{
          position: 'absolute',
          left: 0,
          top: 0,
          bottom: 0,
          width: 6,
          cursor: 'ew-resize',
          zIndex: 60,
          background: isResizing ? 'var(--color-primary)' : 'transparent',
          transition: 'background 0.15s ease',
        }}
      />

      {/* 2. Top Header Bar with Agent Switcher & Session Controls */}
      <div
        style={{
          padding: '10px 14px',
          borderBottom: '1px solid #f1f5f9',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 8,
          background: '#ffffff',
          flexShrink: 0,
          minHeight: 48,
        }}
      >
        {/* Left: Agent Switcher Dropdown (Databricks clean typography style) */}
        <div ref={agentDropdownRef} style={{ position: 'relative', minWidth: 0 }}>
          <button
            type="button"
            onClick={() => setAgentDropdownOpen((prev) => !prev)}
            title="Switch Agent"
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '4px 6px',
              borderRadius: 6,
              border: 'none',
              background: agentDropdownOpen ? '#f1f5f9' : 'transparent',
              cursor: 'pointer',
              textAlign: 'left',
              transition: 'background 0.12s ease',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.background = '#f1f5f9';
            }}
            onMouseLeave={(e) => {
              if (!agentDropdownOpen) e.currentTarget.style.background = 'transparent';
            }}
          >
            <span
              style={{
                fontSize: '0.88rem',
                fontWeight: 600,
                color: '#0f172a',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
                maxWidth: 220,
              }}
            >
              {currentAgent?.name || 'Select Agent'}
            </span>
            <ChevronDown size={13} color="#64748b" style={{ flexShrink: 0 }} />
          </button>

          {/* Agent Switcher Menu Popover */}
          {agentDropdownOpen && (
            <div
              style={{
                position: 'absolute',
                top: 'calc(100% + 4px)',
                left: 0,
                width: 240,
                maxHeight: 280,
                overflowY: 'auto',
                background: '#ffffff',
                border: '1px solid #e2e8f0',
                borderRadius: 8,
                boxShadow: '0 8px 24px rgba(0,0,0,0.1)',
                zIndex: 100,
                padding: '4px',
              }}
            >
              <div style={{ padding: '6px 8px 4px', fontSize: '0.68rem', fontWeight: 600, color: '#94a3b8', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
                Agents
              </div>
              {activeAgents.map((ag) => {
                const isSelected = ag.id === effectiveAgentId;
                return (
                  <button
                    key={ag.id}
                    type="button"
                    onClick={() => {
                      setSelectedAgentId(ag.id);
                      setAgentDropdownOpen(false);
                    }}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 8,
                      width: '100%',
                      padding: '7px 8px',
                      borderRadius: 6,
                      border: 'none',
                      background: isSelected ? '#f1f5f9' : 'transparent',
                      cursor: 'pointer',
                      textAlign: 'left',
                      transition: 'background 0.12s ease',
                    }}
                    onMouseEnter={(e) => {
                      if (!isSelected) e.currentTarget.style.background = '#f8fafc';
                    }}
                    onMouseLeave={(e) => {
                      if (!isSelected) e.currentTarget.style.background = 'transparent';
                    }}
                  >
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ fontSize: '0.8rem', fontWeight: isSelected ? 600 : 500, color: '#0f172a', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {ag.name}
                      </div>
                      {ag.model && (
                        <div style={{ fontSize: '0.69rem', color: '#64748b', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {ag.model}
                        </div>
                      )}
                    </div>
                    {isSelected && <Check size={14} color="#0f172a" style={{ flexShrink: 0 }} />}
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Right Action Icons: New Chat, History, More (with Full Screen), Close */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
          {/* 1. New Chat Button */}
          <button
            type="button"
            onClick={handleNewSession}
            title="New conversation"
            style={{
              width: 28,
              height: 28,
              padding: 0,
              borderRadius: 4,
              border: '1.5px solid transparent',
              background: 'transparent',
              color: '#5f6368',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              transition: 'all 0.15s ease',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.background = '#f1f5f9';
              e.currentTarget.style.color = '#0f172a';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.background = 'transparent';
              e.currentTarget.style.color = '#5f6368';
            }}
          >
            <SquarePen size={16} />
          </button>

          {/* 2. History / Sessions Dropdown */}
          <div ref={sessionDropdownRef} style={{ position: 'relative' }}>
            <button
              type="button"
              onClick={() => setSessionDropdownOpen((prev) => !prev)}
              title={`Chat History (${sessions.length})`}
              style={{
                width: 28,
                height: 28,
                padding: 0,
                borderRadius: 4,
                border: sessionDropdownOpen ? '1.5px solid #2563eb' : '1.5px solid transparent',
                background: sessionDropdownOpen ? '#eff6ff' : 'transparent',
                color: sessionDropdownOpen ? '#2563eb' : '#5f6368',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                cursor: 'pointer',
                transition: 'all 0.15s ease',
              }}
              onMouseEnter={(e) => {
                if (!sessionDropdownOpen) {
                  e.currentTarget.style.background = '#f1f5f9';
                  e.currentTarget.style.color = '#0f172a';
                }
              }}
              onMouseLeave={(e) => {
                if (!sessionDropdownOpen) {
                  e.currentTarget.style.background = 'transparent';
                  e.currentTarget.style.color = '#5f6368';
                }
              }}
            >
              <History size={16} />
            </button>

            {sessionDropdownOpen && (
              <div
                style={{
                  position: 'absolute',
                  top: 'calc(100% + 4px)',
                  right: 0,
                  width: 260,
                  maxHeight: 320,
                  overflowY: 'auto',
                  background: '#ffffff',
                  border: '1px solid #e2e8f0',
                  borderRadius: 10,
                  boxShadow: '0 10px 24px rgba(0,0,0,0.12)',
                  zIndex: 100,
                  padding: 4,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '6px 8px', borderBottom: '1px solid #f1f5f9' }}>
                  <span style={{ fontSize: '0.74rem', fontWeight: 600, color: '#0f172a' }}>Chat History</span>
                  <button
                    type="button"
                    onClick={handleNewSession}
                    title="Start new conversation"
                    style={{
                      width: 22,
                      height: 22,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      color: '#2563eb',
                      background: 'none',
                      border: 'none',
                      borderRadius: 4,
                      cursor: 'pointer',
                      transition: 'background 0.15s ease',
                    }}
                    onMouseEnter={(e) => (e.currentTarget.style.background = '#eff6ff')}
                    onMouseLeave={(e) => (e.currentTarget.style.background = 'none')}
                  >
                    <Plus size={14} />
                  </button>
                </div>

                <div style={{ display: 'flex', flexDirection: 'column', gap: 2, padding: '4px 0' }}>
                  {sessions.length === 0 ? (
                    <div style={{ padding: '12px 8px', fontSize: '0.74rem', color: '#94a3b8', textAlign: 'center' }}>
                      No previous sessions
                    </div>
                  ) : (
                    sessions.map((s) => {
                      const isActive = s.id === activeSessionId;
                      return (
                        <div
                          key={s.id}
                          onClick={() => {
                            if (effectiveAgentId) {
                              setActiveSession(effectiveAgentId, s.id);
                              setSessionDropdownOpen(false);
                            }
                          }}
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'space-between',
                            padding: '6px 8px',
                            borderRadius: 6,
                            background: isActive ? '#f1f5f9' : 'transparent',
                            cursor: 'pointer',
                          }}
                          onMouseEnter={(e) => {
                            if (!isActive) e.currentTarget.style.background = '#f8fafc';
                          }}
                          onMouseLeave={(e) => {
                            if (!isActive) e.currentTarget.style.background = 'transparent';
                          }}
                        >
                          <span
                            style={{
                              fontSize: '0.76rem',
                              fontWeight: isActive ? 600 : 500,
                              color: isActive ? '#0f172a' : '#475569',
                              overflow: 'hidden',
                              textOverflow: 'ellipsis',
                              whiteSpace: 'nowrap',
                              flex: 1,
                            }}
                          >
                            {s.title || `Session #${s.id}`}
                          </span>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              if (effectiveAgentId) {
                                deleteSession.mutate({ agentId: effectiveAgentId, sessionId: s.id });
                              }
                            }}
                            title="Delete session"
                            style={{
                              background: 'none',
                              border: 'none',
                              cursor: 'pointer',
                              color: '#94a3b8',
                              padding: '2px 4px',
                            }}
                            onMouseEnter={(e) => (e.currentTarget.style.color = '#dc2626')}
                            onMouseLeave={(e) => (e.currentTarget.style.color = '#94a3b8')}
                          >
                            <Trash2 size={11} />
                          </button>
                        </div>
                      );
                    })
                  )}
                </div>
              </div>
            )}
          </div>

          {/* 3. Full Screen Workspace Button */}
          <button
            type="button"
            onClick={handleExpandToFullPage}
            title="Full screen workspace"
            style={{
              width: 28,
              height: 28,
              padding: 0,
              borderRadius: 4,
              border: '1.5px solid transparent',
              background: 'transparent',
              color: '#5f6368',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              transition: 'all 0.15s ease',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.background = '#f1f5f9';
              e.currentTarget.style.color = '#0f172a';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.background = 'transparent';
              e.currentTarget.style.color = '#5f6368';
            }}
          >
            <Maximize2 size={15} />
          </button>

          {/* 4. Settings & Options Dropdown (Three dots) */}
          <div ref={moreMenuRef} style={{ position: 'relative' }}>
            <button
              type="button"
              onClick={() => setMoreMenuOpen((prev) => !prev)}
              title="Settings & Options"
              style={{
                width: 28,
                height: 28,
                padding: 0,
                borderRadius: 4,
                border: moreMenuOpen ? '1.5px solid #2563eb' : '1.5px solid transparent',
                background: moreMenuOpen ? '#eff6ff' : 'transparent',
                color: moreMenuOpen ? '#2563eb' : '#5f6368',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                cursor: 'pointer',
                transition: 'all 0.15s ease',
              }}
              onMouseEnter={(e) => {
                if (!moreMenuOpen) {
                  e.currentTarget.style.background = '#f1f5f9';
                  e.currentTarget.style.color = '#0f172a';
                }
              }}
              onMouseLeave={(e) => {
                if (!moreMenuOpen) {
                  e.currentTarget.style.background = 'transparent';
                  e.currentTarget.style.color = '#5f6368';
                }
              }}
            >
              <MoreVertical size={16} />
            </button>

            {moreMenuOpen && (
              <div
                style={{
                  position: 'absolute',
                  top: 'calc(100% + 4px)',
                  right: 0,
                  width: 190,
                  background: '#ffffff',
                  border: '1px solid #e2e8f0',
                  borderRadius: 8,
                  boxShadow: '0 8px 20px rgba(0,0,0,0.1)',
                  zIndex: 100,
                  padding: '4px',
                }}
              >
                <button
                  type="button"
                  onClick={() => {
                    setMoreMenuOpen(false);
                    if (effectiveAgentId) {
                      navigate(`/platform/agents/${effectiveAgentId}`);
                    }
                  }}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 8,
                    width: '100%',
                    padding: '6px 8px',
                    border: 'none',
                    background: 'none',
                    fontSize: '0.78rem',
                    color: '#1e293b',
                    cursor: 'pointer',
                    borderRadius: 4,
                    textAlign: 'left',
                  }}
                  onMouseEnter={(e) => (e.currentTarget.style.background = '#f1f5f9')}
                  onMouseLeave={(e) => (e.currentTarget.style.background = 'none')}
                >
                  <SlidersHorizontal size={13} color="#475569" />
                  <span>Agent Settings</span>
                </button>

                <button
                  type="button"
                  onClick={() => {
                    setMoreMenuOpen(false);
                    if (effectiveAgentId) {
                      navigate(`/platform/agents/${effectiveAgentId}`);
                    }
                  }}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 8,
                    width: '100%',
                    padding: '6px 8px',
                    border: 'none',
                    background: 'none',
                    fontSize: '0.78rem',
                    color: '#1e293b',
                    cursor: 'pointer',
                    borderRadius: 4,
                    textAlign: 'left',
                  }}
                  onMouseEnter={(e) => (e.currentTarget.style.background = '#f1f5f9')}
                  onMouseLeave={(e) => (e.currentTarget.style.background = 'none')}
                >
                  <FileCode size={13} color="#475569" />
                  <span>Session Logs</span>
                </button>
              </div>
            )}
          </div>

          {/* 5. Close Button */}
          <button
            type="button"
            onClick={() => setOpen(false)}
            title="Close"
            style={{
              width: 28,
              height: 28,
              padding: 0,
              borderRadius: 4,
              border: '1.5px solid transparent',
              background: 'transparent',
              color: '#5f6368',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              transition: 'all 0.15s ease',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.background = '#f1f5f9';
              e.currentTarget.style.color = '#0f172a';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.background = 'transparent';
              e.currentTarget.style.color = '#5f6368';
            }}
          >
            <X size={16} />
          </button>
        </div>
      </div>

      {/* 3. In-Context Banner Indicator */}
      {contextIndicator && (
        <div
          style={{
            padding: '5px 14px',
            background: contextIndicator.bg,
            borderBottom: '1px solid rgba(0,0,0,0.05)',
            display: 'flex',
            alignItems: 'center',
            gap: 6,
            fontSize: '0.72rem',
            color: contextIndicator.color,
            fontWeight: 600,
          }}
        >
          <contextIndicator.icon size={12} />
          <span>{contextIndicator.label}</span>
        </div>
      )}

      {/* 4. Chat Messages List Area */}
      <div style={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        <ChatMessageList
          messages={messages}
          optimisticUserMsg={optimisticUserMsg}
          activeSessionId={activeSessionId}
          isStreaming={isCurrentSessionStreaming}
          streamingSteps={streamingSteps}
          streamingText={streamingText}
          activeToolName={activeToolName}
          activeToolArgs={activeToolArgs}
          agentId={effectiveAgentId}
          messagesContainerRef={messagesContainerRef}
          messagesEndRef={messagesEndRef}
          latestUserMsgRef={latestUserMsgRef}
          onMessagesScroll={handleMessagesScroll}
          onOpenDiff={() => {}}
        />
      </div>

      {(() => {
        const latest = [...storedPlans].reverse().find((plan) => typeof plan?.content === 'string' && plan.content.trim());
        if (!latest) return null;
        return (
          <ChatPlanDock
            plan={{
              id: String(latest.id || latest.name || 'plan'),
              title: latest.title || planTitle(latest.content),
              content: latest.content,
            }}
            building={isCurrentSessionStreaming}
            onBuild={(content) => {
              setChatMode('agent');
              void handleSendMessage(`Build this plan. Carry it out with the tools you have.\n\n${content}`, 'agent');
            }}
          />
        );
      })()}
      {/* 5. Bottom Composer Area */}
      <div style={{ flexShrink: 0, borderTop: '1px solid #f1f5f9', background: '#ffffff', padding: '8px 12px 10px' }}>
        <ChatComposer
          input={input}
          onInputChange={setInput}
          mode={chatMode}
          onModeChange={setChatMode}
          onSend={() => handleSendMessage()}
          onStop={stopStreaming}
          isStreaming={isCurrentSessionStreaming}
          attachedFiles={attachedFiles}
          onUploadFiles={handleUploadFiles}
          onRemoveFile={handleRemoveFile}
          agentId={effectiveAgentId}
          sessionId={activeSessionId}
          messagesCount={messages.length}
          selectedModel={selectedModel}
          onSelectModel={handleSelectModel}
          models={gatewayModels}
        />
      </div>
    </div>
  );
}
