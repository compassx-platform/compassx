const STORAGE_KEY = 'agent_chat_model';

export interface ChatModelOption {
  id: string;
  isDefault?: boolean;
}

function storageKey(agentId: number | string): string {
  return `${STORAGE_KEY}:${agentId}`;
}

export function readChatModelChoice(agentId: number | string | null | undefined): string {
  if (agentId == null || agentId === '') return '';
  try {
    return localStorage.getItem(storageKey(agentId)) || '';
  } catch {
    return '';
  }
}

export function writeChatModelChoice(agentId: number | string | null | undefined, modelId: string): void {
  if (agentId == null || agentId === '' || !modelId) return;
  try {
    localStorage.setItem(storageKey(agentId), modelId);
  } catch {
    // The browser may block storage. The in-memory choice still applies for this view.
  }
}

export function chooseChatModel(
  options: ChatModelOption[],
  agentId: number | string | null | undefined,
  agentModel?: string | null,
): string {
  const stored = readChatModelChoice(agentId);
  if (stored && options.some((item) => item.id === stored)) return stored;
  if (agentModel) {
    const preferred = options.find((item) => item.id === agentModel);
    if (preferred) return preferred.id;
  }
  return options.find((item) => item.isDefault)?.id || options[0]?.id || '';
}
