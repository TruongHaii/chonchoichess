import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { api, type ToolRun, type ToolRunRequest } from '@/api/client';

export const ACTIVE: ToolRun['status'][] = ['queued', 'running'];

/** Starts a tool, follows a queued or running one until it ends, and cancels it. Instant tools answer at once. */
export function useToolRun(tool: string, onDone?: (run: ToolRun) => void) {
  const client = useQueryClient();
  const [id, setId] = useState<string | null>(null);
  const follow = useQuery({
    queryKey: ['tool-run', id],
    queryFn: async ({ signal }) => {
      const run = await api.toolRun(id!, signal);
      if (!ACTIVE.includes(run.status)) finish(run);
      return run;
    },
    enabled: !!id,
    refetchInterval: (query) => (query.state.data && !ACTIVE.includes(query.state.data.status) ? false : 1000),
  });
  const finish = (run: ToolRun) => {
    if (run.gameId) void client.invalidateQueries({ queryKey: ['tool-runs', run.gameId] });
    onDone?.(run);
  };
  const start = useMutation({
    mutationFn: (body: ToolRunRequest) => api.runTool(tool, body),
    onSuccess: (run) => {
      client.setQueryData(['tool-run', run.id], run);
      setId(run.id);
      if (!ACTIVE.includes(run.status)) finish(run);
    },
  });
  const cancel = useMutation({ mutationFn: (run: string) => api.cancelTool(run), onSuccess: (run) => client.setQueryData(['tool-run', run.id], run) });
  const run = follow.data ?? start.data ?? null;
  return { run: run && run.id === id ? run : null, start, cancel, error: start.error ?? follow.error ?? cancel.error, reset: () => setId(null) };
}
