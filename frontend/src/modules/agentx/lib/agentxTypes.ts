export interface AgentXProfile {
  id: string;
  workspace_id: string;
  user_id: string;
  model_endpoint_id: number | null;
  brief_time: string;
  timezone: string | null;
  check_in_interval_minutes: number;
  paused: boolean;
  created_at: string;
  updated_at: string;
}

export interface AgentXProfilePatch {
  model_endpoint_id?: number | null;
  brief_time?: string;
  timezone?: string | null;
  check_in_interval_minutes?: number;
  paused?: boolean;
}

export interface AgentXModel {
  id: number;
  name: string;
  is_default: boolean;
}

export interface AgentXChannel {
  id: string;
  workspace_id: string;
  user_id: string;
  profile_id: string;
  kind: string;
  name: string;
  created_at: string;
  updated_at: string;
}

export interface AgentXMessage {
  id: string;
  workspace_id: string;
  user_id: string;
  channel_id: string;
  role: string;
  content: string;
  task_id: string | null;
  approval_id: string | null;
  created_at: string;
}

export interface AgentXTask {
  id: string;
  workspace_id: string;
  user_id: string;
  profile_id: string;
  channel_id: string;
  title: string;
  status: string;
  steps: unknown[];
  created_at: string;
  updated_at: string;
}

export interface AgentXTaskCreate {
  title?: string;
  channel_id?: string | null;
  status?: string;
  steps?: unknown[] | null;
}

export interface AgentXTaskPatch {
  title?: string;
  status?: string;
  steps?: unknown[];
}

export interface AgentXApproval {
  id: string;
  workspace_id: string;
  user_id: string;
  task_id: string;
  action: string;
  target: string;
  summary: string;
  status: string;
  created_at: string;
  resolved_at: string | null;
}

export interface AgentXBrief {
  id: string;
  workspace_id: string;
  user_id: string;
  profile_id: string;
  kind: string;
  status: string;
  body: string;
  created_at: string;
}

export interface AgentXRoutine {
  id: string;
  workspace_id: string;
  user_id: string;
  profile_id: string;
  title: string;
  instruction: string;
  schedule: string;
  channel_id: string | null;
  enabled: boolean;
  next_run_at: string | null;
  last_run_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AgentXRoutineCreate {
  title: string;
  instruction: string;
  schedule: string;
  channel_id?: string | null;
  enabled?: boolean;
}

export interface AgentXRoutinePatch {
  title?: string;
  instruction?: string;
  schedule?: string;
  channel_id?: string | null;
  enabled?: boolean;
}

export interface AgentXMemory {
  id: string;
  workspace_id: string;
  user_id: string;
  profile_id: string;
  note: string;
  created_at: string;
  updated_at: string;
}

export type AgentXStreamEvent =
  | { type: 'user'; id: string; content: string }
  | { type: 'assistant'; id: string; content: string }
  | { type: 'tool'; name: string; arguments?: unknown; result?: unknown }
  | {
      type: 'approval';
      id: string;
      task_id: string;
      action: string;
      target: string;
      summary: string;
      status: string;
    }
  | { type: 'error'; content: string; name?: string; status?: number }
  | { type: string; [key: string]: unknown };

export function streamEventContent(event: AgentXStreamEvent): string {
  const content = 'content' in event ? event.content : undefined;
  if (typeof content === 'string') return content;
  if (content == null) return '';
  try {
    return JSON.stringify(content);
  } catch {
    return String(content);
  }
}
