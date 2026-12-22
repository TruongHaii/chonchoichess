import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { type Analysis, api, type GameDetail, type MoveReview, type Preset, type RunEvent } from './client';

export const isActive = (run?: Pick<Analysis, 'status'> | null) => run?.status === 'queued' || run?.status === 'running';

/** Adds one event to a snapshot. Events that the snapshot already contains change nothing. */
export function apply(run: Analysis, event: RunEvent): Analysis {
  if (event.runId !== run.id || event.gameId !== run.gameId || event.seq <= run.lastSeq) return run;
  const next = { ...run, lastSeq: event.seq };
  if (event.type === 'started') return { ...next, status: 'running' };
  if (event.type === 'move') {
    const move = event.payload as unknown as MoveReview;
    return { ...next, status: 'running', moves: [...run.moves.filter((m) => m.ply !== move.ply), move].sort((a, b) => a.ply - b.ply), progress: Math.max(run.progress, move.ply) };
  }
  return next;
}

/**
 * The review of one game. A finished review stays visible while a new one runs,
 * and an event of another game or run can never reach this one.
 */
export function useReview(detail: GameDetail | undefined) {
  const client = useQueryClient();
  const gameId = detail?.game.id;
  const activeId = detail?.activeRunId ?? null;
  // A stored review of the other level that was asked for again. Otherwise the newest one is shown.
  const [picked, setPicked] = useState<Record<string, string | undefined>>({});
  const shownId = (gameId && picked[gameId]) || (detail?.latestRunId ?? null);
  const shown = useQuery({ queryKey: ['analysis', shownId], queryFn: ({ signal }) => api.analysis(shownId!, signal), enabled: !!shownId, staleTime: Infinity });
  const active = useQuery({ queryKey: ['analysis', activeId], queryFn: ({ signal }) => api.analysis(activeId!, signal), enabled: !!activeId, staleTime: Infinity });
  const ready = !!active.data;

  useEffect(() => {
    if (!activeId || !gameId || !ready) return;
    const key = ['analysis', activeId];
    const refresh = () => {
      void client.invalidateQueries({ queryKey: key });
      for (const name of ['game', 'games', 'saved']) void client.invalidateQueries({ queryKey: [name] });
    };
    const start = client.getQueryData<Analysis>(key);
    if (!start || !isActive(start)) return refresh();
    const source = new EventSource(`/api/v1/analyses/${encodeURIComponent(activeId)}/events?after=${start.lastSeq}`);
    const receive = (message: MessageEvent<string>) => {
      const event = JSON.parse(message.data) as RunEvent;
      client.setQueryData<Analysis>(key, (run) => run && apply(run, event));
      if (['completed', 'failed', 'cancelled'].includes(event.type)) {
        source.close();
        refresh();
      }
    };
    for (const type of ['queued', 'started', 'move', 'progress', 'completed', 'failed', 'cancelled']) source.addEventListener(type, receive);
    return () => source.close();
  }, [activeId, gameId, ready, client]);

  // A copy from before the end of this review, for example after a visit to another game.
  const outdated = !!shown.data && isActive(shown.data);
  useEffect(() => {
    if (outdated && shownId !== activeId) void client.invalidateQueries({ queryKey: ['analysis', shownId] });
  }, [outdated, shownId, activeId, client]);

  const start = useMutation({
    mutationFn: ({ id, preset, force }: { id: string; preset: Preset; force: boolean }) => api.analyze(id, preset, force),
    onSuccess: (run, { id }) => {
      setPicked((all) => ({ ...all, [id]: run.cacheHit ? run.id : undefined }));
      void client.invalidateQueries({ queryKey: ['game', id] });
      void client.invalidateQueries({ queryKey: ['games'] });
    },
  });
  const cancel = useMutation({ mutationFn: (id: string) => api.cancel(id), onSuccess: () => { for (const name of ['game', 'games']) void client.invalidateQueries({ queryKey: [name] }); } });

  // What went wrong or is under way for one game says nothing about the next one.
  const { reset: resetStart } = start, { reset: resetCancel } = cancel;
  useEffect(() => { resetStart(); resetCancel(); }, [gameId, resetStart, resetCancel]);

  const finished = shown.data && !outdated && shown.data.gameId === gameId ? shown.data : null;
  const running = active.data && active.data.gameId === gameId && isActive(active.data) ? active.data : null;
  // A review that runs but whose snapshot could not be read stays a running review: it can be cancelled or read again.
  const lost = activeId && active.error ? { id: activeId, error: active.error, retry: () => void active.refetch() } : null;
  return { run: finished ?? running, running, lost, loading: shown.isLoading || (outdated && !running), error: shown.error, start, cancel };
}
