import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router';
import { api, type CoachReply, type PracticeItem, type PracticeVerdict } from '@/api/client';
import { Failure, Preferences, SITE } from '@/components/ui';
import { Board } from '@/features/board/Board';
import { type Key, useSettings } from '@/i18n';
import { bareName } from '@/lib/players';
import { usePublic } from '@/lib/site';

interface Weakness { kind: string; detail?: string; value: number; games: number }
interface Day { day: number; focus: string; task: string }

/** The study plan and the practice positions of one player, from their own reviewed games. */
export function Practice() {
  const { t } = useSettings();
  const { username = '' } = useParams();
  const name = username.toLowerCase();
  return (
    <div className="dashboard">
      <header className="top">
        <Link to="/" className="brand"><img src="/mark.svg" alt="" width="26" height="26" /><span>{SITE}</span></Link>
        <span className="who">@{bareName(name)}</span>
        <span className="spacer" />
        <Link to={`/players/${encodeURIComponent(name)}`} className="button quiet">{t('dash.back')}</Link>
        <Preferences />
      </header>
      <main className="dash-main practice-page">
        <h1>{t('practice.title')}</h1>
        <p className="muted">{t('practice.lead')}</p>
        <Plan name={name} />
        <Drill name={name} />
        <DataTools name={name} />
      </main>
    </div>
  );
}

function focusText(t: ReturnType<typeof useSettings>['t'], focus: string) {
  const [kind, detail] = focus.split(':');
  const what = detail ? (t(`phase.${detail}` as Key) || t(`motif.${detail}` as Key) || detail) : '';
  return t(`plan.focus.${kind}` as Key, { detail: what });
}

function Plan({ name }: { name: string }) {
  const { t, lang } = useSettings();
  const publicSite = usePublic();  // the AI guide is the owner's
  const plan = useQuery({ queryKey: ['plan', name], queryFn: ({ signal }) => api.plan(name, signal) });
  const [asked, setAsked] = useState<string | null>(null);
  const prose = useQuery({ queryKey: ['coach-answer', asked], enabled: !!asked, queryFn: ({ signal }) => api.answer(asked!, signal),
    refetchInterval: (q) => (q.state.data && !['queued', 'running'].includes(q.state.data.status) ? false : 1000) });
  const ask = useMutation({ mutationFn: () => api.ask({ kind: 'plan', player: name, language: lang as 'vi' | 'en', level: 'beginner', question: '' }), onSuccess: (r) => setAsked(r.id) });
  if (plan.error) return <Failure error={plan.error} />;
  const p = plan.data;
  if (!p) return <p role="status" className="muted">{t('app.loading')}</p>;
  const sample = p.sample as { reviewed: number; stored: number; enough: boolean; minimum: number };
  const weaknesses = p.weaknesses as unknown as Weakness[];
  const progress = p.progress as { earlier: number; later: number; games: number } | null;
  return (
    <section className="dash-card plan" aria-label={t('plan.title')}>
      <h2>{t('plan.title')}</h2>
      <p>{t('plan.sample', { reviewed: sample.reviewed, stored: sample.stored })}</p>
      {!sample.enough && <p className="notice">{t('plan.limited', { n: sample.minimum })}</p>}
      {weaknesses.length > 0 && (
        <ol className="weaknesses">
          {weaknesses.map((w, i) => <li key={i}>{t(`plan.weak.${w.kind}` as Key, { detail: w.detail ? (t(`phase.${w.detail}` as Key) || t(`motif.${w.detail}` as Key) || w.detail) : '', value: w.value, games: w.games })}</li>)}
        </ol>
      )}
      <h3>{t('plan.week')}</h3>
      <ol className="week">
        {(p.days as unknown as Day[]).map((d) => <li key={d.day}><strong>{t('plan.day', { n: d.day })}</strong> {focusText(t, d.focus)} — {t(`plan.task.${d.task}` as Key)}</li>)}
      </ol>
      {progress && <p className="muted">{t('plan.progress', { earlier: progress.earlier, later: progress.later, n: progress.games })}</p>}
      <p className="muted small-text">{t('plan.noRating')}</p>
      {!publicSite && <button type="button" className="button" disabled={ask.isPending || (!!prose.data && ['queued', 'running'].includes(prose.data.status))} onClick={() => ask.mutate()}>{t('plan.explain')}</button>}
      {prose.data && ['queued', 'running'].includes(prose.data.status) && <p role="status" className="muted">{t('coach.thinking')}</p>}
      {prose.data?.status === 'completed' && <PlanAnswer reply={prose.data} />}
    </section>
  );
}

function PlanAnswer({ reply }: { reply: CoachReply }) {
  const { t } = useSettings();
  const a = reply.answer as { summary: string; claims: { text: string }[]; uncertainties: string[] } | null;
  if (!a) return null;
  return (
    <div className="coach-answer" aria-label={t('coach.kind.plan')}>
      <span className="badge">{t(reply.validation === 'valid' || reply.validation === 'repaired' ? 'coach.valid' : reply.validation === 'fallback' ? 'coach.fallback' : 'coach.templated')}{reply.model ? ` · ${reply.model}` : ''}</span>
      <p className="coach-summary">{a.summary}</p>
      <ul className="coach-claims">{a.claims.map((c, i) => <li key={i}>{c.text}</li>)}</ul>
      <ul className="coach-unsure muted small-text">{a.uncertainties.map((u, i) => <li key={i}>{u}</li>)}</ul>
    </div>
  );
}

function Drill({ name }: { name: string }) {
  const { t } = useSettings();
  const client = useQueryClient();
  const list = useQuery({ queryKey: ['practice', name], queryFn: ({ signal }) => api.practice(name, signal) });
  const build = useMutation({ mutationFn: () => api.buildPractice(name), onSuccess: (data) => client.setQueryData(['practice', name], data) });
  const items = list.data?.items ?? [];
  const open = items.filter((i) => i.state === 'new' || i.state === 'tried');
  const [chosen, setChosen] = useState<string | null>(null);
  // A position chosen in the guide: select it, making the positions once if it is not there yet.
  const [params] = useSearchParams();
  const wanted = params.get('game') && params.get('ply') ? { game: params.get('game')!, ply: Number(params.get('ply')) } : null;
  const asked = useRef(false);
  const target = wanted ? items.find((i) => i.gameId === wanted.game && i.ply === wanted.ply) : undefined;
  useEffect(() => {
    if (!wanted || !list.data) return;
    if (target) setChosen((old) => old ?? target.id);
    else if (!asked.current) { asked.current = true; build.mutate(); }
  }, [wanted?.game, wanted?.ply, list.data, target?.id]);  // build is stable enough: it runs at most once
  const item = items.find((i) => i.id === chosen) ?? open[0] ?? items[0] ?? null;
  return (
    <section className="dash-card drill" aria-label={t('practice.positions')}>
      <h2>{t('practice.positions')}</h2>
      <p className="muted">{t('practice.counts', { open: open.length, all: items.length, solved: items.filter((i) => i.state === 'solved').length })}</p>
      <button type="button" className="button" disabled={build.isPending} onClick={() => build.mutate()}>{t('practice.build')}</button>
      {build.data && <p className="muted small-text">{t('practice.added', { n: build.data.added })}{items.length === 0 ? ` ${t('practice.none')}` : ''}</p>}
      {wanted && !target && build.isSuccess && <p className="notice">{t('practice.notThis')}</p>}
      {list.error && <Failure error={list.error} />}
      {build.error && <Failure error={build.error} />}
      {items.length > 0 && (
        <label className="field">
          <span>{t('practice.choose')}</span>
          <select value={item?.id ?? ''} onChange={(event) => setChosen(event.target.value)}>
            {items.map((i, n) => <option key={i.id} value={i.id}>{t('practice.option', { n: n + 1, state: t(`practice.state.${i.state}` as Key) })}</option>)}
          </select>
        </label>
      )}
      {item && <Exercise key={item.id} item={item} name={name} onDone={(next) => { setChosen(next.id); client.setQueryData(['practice', name], (old: typeof list.data) => old && { ...old, items: old.items.map((i) => (i.id === next.id ? next : i)) }); }} />}
    </section>
  );
}

function Exercise({ item, name, onDone }: { item: PracticeItem; name: string; onDone: (item: PracticeItem) => void }) {
  const { t } = useSettings();
  const [verdict, setVerdict] = useState<PracticeVerdict | null>(null);
  const [hints, setHints] = useState<{ kind: string; value: unknown }[]>([]);
  useEffect(() => { setVerdict(null); setHints([]); }, [item.id]);
  const attempt = useMutation({ mutationFn: (move: string) => api.attempt(item.id, move), onSuccess: (v) => { setVerdict(v); onDone(v.item); } });
  const hint = useMutation({ mutationFn: () => api.hint(item.id), onSuccess: (h) => setHints(h.hints as { kind: string; value: unknown }[]) });
  const reveal = useMutation({ mutationFn: () => api.reveal(item.id), onSuccess: onDone });
  const open = item.state === 'solved' || item.state === 'revealed';
  const solutions = (item.solutions ?? []) as { san: string; line: string[]; winChance: number; verifiedBy: string }[];
  const hintText = (h: { kind: string; value: unknown }) =>
    h.kind === 'motif' ? t('practice.hint.motif', { motif: (h.value as string[]).map((m) => (m === 'none' ? t('practice.hint.quiet') : t(`motif.${m}` as Key) || m)).join(', ') })
      : h.kind === 'piece' ? t('practice.hint.piece', { piece: t(`pieceName.${h.value as string}` as Key) }) : t('practice.hint.from', { square: String(h.value) });
  return (
    <div className="exercise">
      <p><strong>{t('practice.toMove', { side: t(`side.${item.side}` as Key) })}</strong> {t('practice.task')}</p>
      <div className="practice-board">
        <Board fen={item.fen} bottom={item.side} last={null} marked={[]} onMove={(uci) => { if (!open || item.state === 'revealed') attempt.mutate(uci); }} />
      </div>
      {attempt.isPending && <p role="status" className="muted">{t('practice.checking')}</p>}
      {attempt.error && <Failure error={attempt.error} />}
      {verdict && <p role="status" className={`verdict ${verdict.verdict}`}>{t(`practice.verdict.${verdict.verdict}` as Key, { san: verdict.san })} {verdict.verifiedBy === 'engine' ? t('practice.byEngine') : ''}</p>}
      {!open && (
        <div className="coach-actions">
          <button type="button" className="button small" disabled={hint.isPending || item.hints >= 3} onClick={() => hint.mutate()}>{t('practice.hint')}</button>
          <button type="button" className="button small" onClick={() => { if (window.confirm(t('practice.revealConfirm'))) reveal.mutate(); }}>{t('practice.reveal')}</button>
        </div>
      )}
      {hints.length > 0 && !open && <ul className="hints">{hints.map((h, i) => <li key={i}>{hintText(h)}</li>)}</ul>}
      {open && (
        <div className="solutions">
          <p>{t('practice.played', { san: item.played ?? '' })}</p>
          <ul>{solutions.map((s) => <li key={s.san}><strong>{s.san}</strong> — {s.line.slice(0, 6).join(' ')} ({t('practice.chance', { value: s.winChance })}{s.verifiedBy === 'engine' ? `, ${t('practice.byEngine')}` : ''})</li>)}</ul>
          <Link className="link" to={`/players/${encodeURIComponent(name)}?game=${encodeURIComponent(item.gameId)}&ply=${item.ply}`}>{t('practice.openGame')}</Link>
        </div>
      )}
    </div>
  );
}

function DataTools({ name }: { name: string }) {
  const { t } = useSettings();
  const open = usePublic();
  const client = useQueryClient();
  const clear = useMutation({ mutationFn: () => api.clearPractice(name), onSuccess: () => client.invalidateQueries({ queryKey: ['practice', name] }) });
  const save = async () => {
    const data = await api.coachExport();
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 1)], { type: 'application/json' }));
    link.download = 'chon-choi-chess-coach.json';
    link.click();
    URL.revokeObjectURL(link.href);
  };
  return (
    <section className="dash-card" aria-label={t('practice.data')}>
      <h2>{t('practice.data')}</h2>
      <p className="muted small-text">{t(open ? 'practice.dataLeadPublic' : 'practice.dataLead')}</p>
      <div className="coach-actions">
        {!open && <button type="button" className="button small" onClick={() => void save()}>{t('practice.export')}</button>}
        <button type="button" className="button small" onClick={() => { if (window.confirm(t('practice.clearConfirm'))) clear.mutate(); }}>{t('practice.clear')}</button>
      </div>
    </section>
  );
}
