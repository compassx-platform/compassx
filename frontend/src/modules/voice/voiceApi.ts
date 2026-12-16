import api from '@/lib/api';
import { getToken } from '@/lib/auth';
import type { VoiceAction } from './actions';

export interface VoiceTrace {
  step: string;
  status: string;
  detail: string;
  model: string;
}

export interface VoiceTurnRecord {
  id: number;
  utterance: string;
  route: string;
  model: string;
  model_host: string;
  model_status: string;
  outcome: string;
  created_at: string;
  steps: VoiceTrace[];
}

export async function streamVoicePlan(
  text: string,
  route: string,
  asset: string,
  signal: AbortSignal,
  onAction: (action: VoiceAction) => void | Promise<void>,
  onTrace?: (trace: VoiceTrace) => void,
): Promise<void> {
  const baseUrl = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '');
  const match = window.location.pathname.match(/^\/w\/([^/]+)/);
  const workspaceSlug = match ? match[1] : null;
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  const token = getToken();
  if (token) {
    headers.Authorization = `Bearer ${token}`;
    headers.authkey = token;
  }
  if (workspaceSlug) headers['X-Workspace-Slug'] = workspaceSlug;

  const response = await fetch(`${baseUrl}/voice/plan`, {
    method: 'POST',
    headers,
    body: JSON.stringify({ text, route, asset }),
    signal,
  });
  if (!response.ok) {
    let detail = 'Voice could not plan that.';
    try {
      const body = await response.json();
      if (typeof body?.detail === 'string' && body.detail) detail = body.detail;
    } catch {
      // The status line is enough when the body is empty.
    }
    throw new Error(detail);
  }

  const reader = response.body?.getReader();
  if (!reader) throw new Error('Voice could not plan that.');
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
      if (!raw) continue;
      const event = JSON.parse(raw) as { type?: string; message?: string; action?: VoiceAction } & VoiceTrace;
      if (event.type === 'error') throw new Error(event.message || 'Voice could not plan that.');
      if (event.type === 'trace') onTrace?.(event);
      if (event.type === 'line' && event.action) await onAction(event.action);
    }
  }
}

export async function searchVoiceTraces(filters: {
  q?: string;
  outcome?: string;
  model_status?: string;
  model?: string;
}): Promise<{ turns: VoiceTurnRecord[]; models: string[] }> {
  const res = await api.get<{ turns: VoiceTurnRecord[]; models?: string[] }>('/voice/traces', {
    params: { limit: 200, ...filters },
  });
  return { turns: res.data.turns || [], models: res.data.models || [] };
}

export async function listVoiceTraces(): Promise<VoiceTurnRecord[]> {
  const res = await api.get<{ turns: VoiceTurnRecord[] }>('/voice/traces');
  return res.data.turns || [];
}

export async function recordVoiceTrace(
  utterance: string,
  route: string,
  detail: string,
  outcomeVerbs: string[],
  refused = false,
): Promise<void> {
  await api.post('/voice/traces', {
    utterance,
    route,
    steps: [{ step: 'model', status: 'skipped', detail, model: '' }],
    verbs: outcomeVerbs,
    refused,
  });
}
