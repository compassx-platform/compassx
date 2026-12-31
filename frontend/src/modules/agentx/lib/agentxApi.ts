import api from '@/lib/api';
import { getToken } from '@/lib/auth';
import type {
  AgentXApproval,
  AgentXBrief,
  AgentXChannel,
  AgentXMemory,
  AgentXMessage,
  AgentXModel,
  AgentXProfile,
  AgentXProfilePatch,
  AgentXRoutine,
  AgentXRoutineCreate,
  AgentXRoutinePatch,
  AgentXStreamEvent,
  AgentXTask,
  AgentXTaskCreate,
  AgentXTaskPatch,
} from './agentxTypes';

function apiBaseUrl(): string {
  return (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '');
}

function workspaceSlug(): string | null {
  const match = window.location.pathname.match(/^\/w\/([^/]+)/);
  return match ? match[1] : null;
}

function streamHeaders(): Record<string, string> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  const token = getToken();
  if (token) {
    headers.Authorization = `Bearer ${token}`;
    headers.authkey = token;
  }
  const slug = workspaceSlug();
  if (slug) headers['X-Workspace-Slug'] = slug;
  return headers;
}

async function readErrorDetail(response: Response, fallback: string): Promise<string> {
  try {
    const body = await response.json();
    if (typeof body?.detail === 'string' && body.detail) return body.detail;
    if (typeof body?.error === 'string' && body.error) return body.error;
  } catch {
    // The status line is enough when the body is empty.
  }
  return fallback;
}

function parseSseLine(line: string): AgentXStreamEvent | null {
  if (!line.startsWith('data:')) return null;
  const raw = line.slice(5).trim();
  if (!raw) return null;
  try {
    return JSON.parse(raw) as AgentXStreamEvent;
  } catch {
    return null;
  }
}

export async function getProfile(): Promise<AgentXProfile> {
  const { data } = await api.get<AgentXProfile>('/agentx/profile');
  return data;
}

export async function patchProfile(body: AgentXProfilePatch): Promise<AgentXProfile> {
  const { data } = await api.patch<AgentXProfile>('/agentx/profile', body);
  return data;
}

export async function listModels(): Promise<AgentXModel[]> {
  const { data } = await api.get<AgentXModel[]>('/agentx/models');
  return data ?? [];
}

export async function listChannels(): Promise<AgentXChannel[]> {
  const { data } = await api.get<AgentXChannel[]>('/agentx/channels');
  return data ?? [];
}

export async function createChannel(name: string): Promise<AgentXChannel> {
  const { data } = await api.post<AgentXChannel>('/agentx/channels', { name });
  return data;
}

export async function listMessages(channelId: string): Promise<AgentXMessage[]> {
  const { data } = await api.get<AgentXMessage[]>(`/agentx/channels/${channelId}/messages`);
  return data ?? [];
}

export async function sendMessage(
  channelId: string,
  content: string,
  onEvent: (event: AgentXStreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(`${apiBaseUrl()}/agentx/channels/${channelId}/messages`, {
    method: 'POST',
    headers: streamHeaders(),
    body: JSON.stringify({ content }),
    signal,
  });

  if (!response.ok) {
    throw new Error(await readErrorDetail(response, `AgentX request failed with status ${response.status}`));
  }

  const reader = response.body?.getReader();
  if (!reader) throw new Error('AgentX did not return a stream.');

  const decoder = new TextDecoder();
  let buffer = '';
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split('\n');
    buffer = lines.pop() ?? '';
    for (const line of lines) {
      const event = parseSseLine(line);
      if (event) onEvent(event);
    }
  }
  if (buffer.trim()) {
    const event = parseSseLine(buffer);
    if (event) onEvent(event);
  }
}

export async function listTasks(): Promise<AgentXTask[]> {
  const { data } = await api.get<AgentXTask[]>('/agentx/tasks');
  return data ?? [];
}

export async function createTask(body: AgentXTaskCreate): Promise<AgentXTask> {
  const { data } = await api.post<AgentXTask>('/agentx/tasks', body);
  return data;
}

export async function patchTask(taskId: string, body: AgentXTaskPatch): Promise<AgentXTask> {
  const { data } = await api.patch<AgentXTask>(`/agentx/tasks/${taskId}`, body);
  return data;
}

export async function listApprovals(): Promise<AgentXApproval[]> {
  const { data } = await api.get<AgentXApproval[]>('/agentx/approvals');
  return data ?? [];
}

const APPROVAL_RESOLVE_TIMEOUT_MS = 300000;

export async function approveApproval(approvalId: string): Promise<AgentXApproval> {
  const { data } = await api.post<AgentXApproval>(`/agentx/approvals/${approvalId}/approve`, undefined, {
    timeout: APPROVAL_RESOLVE_TIMEOUT_MS,
  });
  return data;
}

export async function denyApproval(approvalId: string): Promise<AgentXApproval> {
  const { data } = await api.post<AgentXApproval>(`/agentx/approvals/${approvalId}/deny`, undefined, {
    timeout: APPROVAL_RESOLVE_TIMEOUT_MS,
  });
  return data;
}

export async function listBriefs(): Promise<AgentXBrief[]> {
  const { data } = await api.get<AgentXBrief[]>('/agentx/briefs');
  return data ?? [];
}

export async function listRoutines(): Promise<AgentXRoutine[]> {
  const { data } = await api.get<AgentXRoutine[]>('/agentx/routines');
  return data ?? [];
}

export async function createRoutine(body: AgentXRoutineCreate): Promise<AgentXRoutine> {
  const { data } = await api.post<AgentXRoutine>('/agentx/routines', body);
  return data;
}

export async function patchRoutine(routineId: string, body: AgentXRoutinePatch): Promise<AgentXRoutine> {
  const { data } = await api.patch<AgentXRoutine>(`/agentx/routines/${routineId}`, body);
  return data;
}

export async function deleteRoutine(routineId: string): Promise<void> {
  await api.delete(`/agentx/routines/${routineId}`);
}

export async function listMemory(): Promise<AgentXMemory[]> {
  const { data } = await api.get<AgentXMemory[]>('/agentx/memory');
  return data ?? [];
}
