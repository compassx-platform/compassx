import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  approveApproval,
  createChannel,
  createRoutine,
  deleteRoutine,
  denyApproval,
  getProfile,
  listApprovals,
  listBriefs,
  listChannels,
  listMemory,
  listMessages,
  listModels,
  listRoutines,
  listTasks,
  patchProfile,
  patchRoutine,
  patchTask,
} from '../lib/agentxApi';
import type { AgentXProfilePatch, AgentXRoutineCreate, AgentXRoutinePatch, AgentXTaskPatch } from '../lib/agentxTypes';

export const agentxKeys = {
  profile: ['agentx', 'profile'] as const,
  models: ['agentx', 'models'] as const,
  channels: ['agentx', 'channels'] as const,
  messages: (channelId: string | null) => ['agentx', 'channels', channelId, 'messages'] as const,
  tasks: ['agentx', 'tasks'] as const,
  approvals: ['agentx', 'approvals'] as const,
  briefs: ['agentx', 'briefs'] as const,
  routines: ['agentx', 'routines'] as const,
  memory: ['agentx', 'memory'] as const,
};

const HOME_POLL_MS = 5000;

export function useAgentXProfile(poll = false) {
  return useQuery({
    queryKey: agentxKeys.profile,
    queryFn: getProfile,
    refetchInterval: poll ? HOME_POLL_MS : false,
  });
}

export function useAgentXModels() {
  return useQuery({
    queryKey: agentxKeys.models,
    queryFn: listModels,
  });
}

export function useAgentXChannels() {
  return useQuery({
    queryKey: agentxKeys.channels,
    queryFn: listChannels,
  });
}

export function useAgentXMessages(channelId: string | null, poll = false) {
  return useQuery({
    queryKey: agentxKeys.messages(channelId),
    queryFn: () => listMessages(channelId as string),
    enabled: Boolean(channelId),
    refetchInterval: poll ? HOME_POLL_MS : false,
  });
}

export function useAgentXTasks(poll = false) {
  return useQuery({
    queryKey: agentxKeys.tasks,
    queryFn: listTasks,
    refetchInterval: poll ? HOME_POLL_MS : false,
  });
}

export function useAgentXApprovals(poll = false) {
  return useQuery({
    queryKey: agentxKeys.approvals,
    queryFn: listApprovals,
    refetchInterval: poll ? HOME_POLL_MS : false,
  });
}

export function useAgentXBriefs(poll = false) {
  return useQuery({
    queryKey: agentxKeys.briefs,
    queryFn: listBriefs,
    refetchInterval: poll ? HOME_POLL_MS : false,
  });
}

export function useAgentXRoutines() {
  return useQuery({
    queryKey: agentxKeys.routines,
    queryFn: listRoutines,
  });
}

export function useAgentXMemory() {
  return useQuery({
    queryKey: agentxKeys.memory,
    queryFn: listMemory,
  });
}

export function usePatchAgentXProfile() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: AgentXProfilePatch) => patchProfile(body),
    onSuccess: (profile) => {
      queryClient.setQueryData(agentxKeys.profile, profile);
    },
  });
}

export function useCreateAgentXChannel() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (name: string) => createChannel(name),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: agentxKeys.channels });
    },
  });
}

export function usePatchAgentXTask() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ taskId, body }: { taskId: string; body: AgentXTaskPatch }) => patchTask(taskId, body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: agentxKeys.tasks });
    },
  });
}

export function useApproveAgentX() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (approvalId: string) => approveApproval(approvalId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['agentx'] });
    },
  });
}

export function useDenyAgentX() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (approvalId: string) => denyApproval(approvalId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['agentx'] });
    },
  });
}

export function useCreateAgentXRoutine() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: AgentXRoutineCreate) => createRoutine(body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: agentxKeys.routines });
    },
  });
}

export function usePatchAgentXRoutine() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ routineId, body }: { routineId: string; body: AgentXRoutinePatch }) =>
      patchRoutine(routineId, body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: agentxKeys.routines });
    },
  });
}

export function useDeleteAgentXRoutine() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (routineId: string) => deleteRoutine(routineId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: agentxKeys.routines });
    },
  });
}

export function useInvalidateAgentXThread(channelId: string | null) {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: agentxKeys.messages(channelId) }),
      queryClient.invalidateQueries({ queryKey: agentxKeys.approvals }),
      queryClient.invalidateQueries({ queryKey: agentxKeys.tasks }),
      queryClient.invalidateQueries({ queryKey: agentxKeys.briefs }),
    ]);
}
