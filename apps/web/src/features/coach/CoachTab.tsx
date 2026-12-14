import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router';
import { api, type CoachReply, type GameDetail } from '@/api/client';
import { Failure } from '@/components/ui';
import { type Key, useSettings, useStored } from '@/i18n';
import type { Line } from '@/lib/chess';
import { Answer } from './Answer';

type Kind = CoachReply['kind'];
type Level = 'beginner' | 'intermediate' | 'advanced';
const LEVELS: Level[] = ['beginner', 'intermediate', 'advanced'];
const ACTIVE = ['queued', 'running'];

interface Props { detail: GameDetail; runId: string | null; ply: number; onPly: (ply: number) => void; onLine: (line: Line | null) => void }

/** The level a learner starts at: from their rating in this game, and always theirs to change. */
export function startLevel(rating: number | null | undefined): Level {
  if (!rating || rating < 1200) return 'beginner';
  return rating < 1800 ? 'intermediate' : 'advanced';
}

/** Whether an answer belongs to what is selected now: its move, or the position just before it where its lines start.
 * Anything else is shown as an older answer, never as the current one. */
export const current = (answer: CoachReply, runId: string | null, ply: number) =>
  answer.runId === runId && (answer.kind === 'game' || answer.ply === ply || answer.ply === ply + 1);

export function CoachTab({ detail, runId, ply, onPly, onLine }: Props) {
  const { t, lang } = useSettings();
  const { username } = useParams();
  const client = useQueryClient();
  const gameId = detail.game.id;
  const mine = username ? (detail.game.white.name.toLowerCase() === username.toLowerCase() ? detail.game.white : detail.game.black.name.toLowerCase() === username.toLowerCase() ? detail.game.black : null) : null;
  const [level, setLevel] = useStored<Level>('coach.level', startLevel(mine?.rating));
  const [question, setQuestion] = useState('');
  const [waiting, setWaiting] = useState<string | null>(null);
  const [fresh, setFresh] = useState<CoachReply[]>([]);  // answered just now, shown before the history is read again
  const status = useQuery({ queryKey: ['coach'], queryFn: ({ signal }) => api.coach(signal), staleTime: 30_000 });
  // Answers are personal: each player's page reads only that player's, and the study page only those asked without one.
  const history = useQuery({ queryKey: ['coach-history', gameId, username ?? null], queryFn: ({ signal }) => api.coachHistory({ gameId, player: username }, signal) });
  const pending = useQuery({
    queryKey: ['coach-answer', waiting], enabled: !!waiting, queryFn: ({ signal }) => api.answer(waiting!, signal),
    refetchInterval: (query) => (query.state.data && !ACTIVE.includes(query.state.data.status) ? false : 1000),
  });
  useEffect(() => {
    if (pending.data && !ACTIVE.includes(pending.data.status)) {
      const done = pending.data;
      setFresh((old) => [...old.filter((a) => a.id !== done.id), done]);
      void client.invalidateQueries({ queryKey: ['coach-history', gameId] });
      setWaiting(null);
    }
  }, [pending.data, client, gameId]);
  const ask = useMutation({
    mutationFn: (kind: Kind) => api.ask({ kind, gameId, runId: runId ?? undefined, ply: kind === 'game' ? undefined : ply, player: username, language: lang as 'vi' | 'en', level,
      question: kind === 'question' ? question : '' }),
    onSuccess: (reply) => { setWaiting(reply.id); if (reply.kind === 'question') setQuestion(''); },
  });
  const cancel = useMutation({ mutationFn: (id: string) => api.cancelAnswer(id), onSuccess: () => setWaiting(null) });
  const clear = useMutation({ mutationFn: () => api.clearCoach({ gameId, player: username }),
    onSuccess: () => { setFresh([]); void client.invalidateQueries({ queryKey: ['coach-history', gameId] }); } });

  if (!runId) return <p className="muted">{t('coach.needReview')}</p>;
  const stored = history.data?.items ?? [];
  const items = [...stored, ...fresh.filter((a) => a.gameId === gameId && !stored.some((b) => b.id === a.id))];
  const here = items.filter((a) => a.status === 'completed' && current(a, runId, ply));
  const older = items.filter((a) => a.status === 'completed' && !current(a, runId, ply)).reverse();
  const busy = pending.data && ACTIVE.includes(pending.data.status) ? pending.data : ask.isPending ? null : undefined;
  const move = detail.moves[ply - 1];
  const s = status.data;
  return (
    <section className="coach" aria-label={t('coach.title')}>
      <p className={`coach-mode ${s?.mode ?? ''}`} role="note">
        {s ? (s.mode === 'model' ? t('coach.model', { model: s.model ?? '' }) : t('coach.template', { reason: t(`coach.reason.${s.reason}` as Key) || s.reason || '' })) : t('app.loading')}
      </p>
      <div className="coach-controls">
        <label className="field">
          <span>{t('coach.level')}</span>
          <select value={level} onChange={(event) => setLevel(event.target.value as Level)}>
            {LEVELS.map((name) => <option key={name} value={name}>{t(`coach.level.${name}`)}</option>)}
          </select>
        </label>
        <div className="coach-actions">
          <button type="button" className="button" disabled={!move || !!busy || ask.isPending} onClick={() => ask.mutate('move')}>{t('coach.explainMove', { move: move ? `${move.fullmove}${move.side === 'white' ? '.' : '…'}${move.san}` : '' })}</button>
          <button type="button" className="button" disabled={!move || !!busy || ask.isPending} onClick={() => ask.mutate('best')}>{t('coach.explainBest')}</button>
          <button type="button" className="button" disabled={!!busy || ask.isPending} onClick={() => ask.mutate('game')}>{t('coach.reviewGame')}</button>
        </div>
        <form className="coach-ask" onSubmit={(event) => { event.preventDefault(); if (question.trim()) ask.mutate('question'); }}>
          <label htmlFor="coach-question" className="sr-only">{t('coach.question')}</label>
          <textarea id="coach-question" rows={2} maxLength={500} value={question} placeholder={t('coach.placeholder')} onChange={(event) => setQuestion(event.target.value)} disabled={!move} />
          <button type="submit" className="button primary" disabled={!move || !question.trim() || !!busy || ask.isPending}>{t('coach.ask')}</button>
        </form>
        {username && (
          <p className="coach-actions small-text">
            {ply > 0 && <Link className="link" to={`/players/${encodeURIComponent(username)}/practice?game=${encodeURIComponent(gameId)}&ply=${ply}`}>{t('coach.practiceThis')}</Link>}
            <Link className="link" to={`/players/${encodeURIComponent(username)}/practice`}>{t('coach.practiceLink')}</Link>
          </p>
        )}
      </div>
      {ask.error && <Failure error={ask.error} />}
      {(busy || ask.isPending) && (
        <div className="coach-busy" role="status">
          <span className="spinner" aria-hidden="true" /> {t(s?.mode === 'model' ? 'coach.thinking' : 'coach.writing')}
          {busy && <button type="button" className="button small" onClick={() => cancel.mutate(busy.id)}>{t('coach.cancel')}</button>}
        </div>
      )}
      {pending.data?.status === 'failed' && <p className="error-text" role="alert">{t('coach.failed')} {t(`error.${pending.data.errorCode}` as Key) || pending.data.errorCode}</p>}
      {here.length === 0 && !busy && !ask.isPending && <p className="muted">{t('coach.empty')}</p>}
      {here.slice().reverse().map((a) => <Answer key={a.id} reply={a} detail={detail} onPly={onPly} onLine={onLine} />)}
      {older.length > 0 && (
        <details className="coach-older">
          <summary>{t('coach.older', { n: older.length })}</summary>
          {older.map((a) => <Answer key={a.id} reply={a} detail={detail} onPly={onPly} onLine={onLine} stale />)}
        </details>
      )}
      {items.length > 0 && <button type="button" className="link small-text" onClick={() => { if (window.confirm(t('coach.clearConfirm'))) clear.mutate(); }}>{t('coach.clear')}</button>}
    </section>
  );
}
