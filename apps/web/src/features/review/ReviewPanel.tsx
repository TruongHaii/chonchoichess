import { type KeyboardEvent, useState } from 'react';
import type { Analysis, Category, GameDetail, Preset } from '@/api/client';
import type { useReview } from '@/api/useReview';
import { Failure, Notice } from '@/components/ui';
import { type Key, useSettings, useStored } from '@/i18n';
import type { Line } from '@/lib/chess';
import { Detail } from './Detail';
import { MoveTable } from './MoveTable';
import { Overview } from './Overview';
import { Saved } from './Saved';
import { ToolsTab } from '@/features/tools/ToolsTab';
import { CoachTab } from '@/features/coach/CoachTab';
import { usePublic } from '@/lib/site';

const ALL = ['overview', 'moves', 'tools', 'coach', 'saved'] as const;

interface Props {
  detail: GameDetail;
  review: ReturnType<typeof useReview>;
  ply: number;
  onPly: (ply: number) => void;
  onLine: (line: Line | null) => void;
}

export function ReviewPanel({ detail, review, ply, onPly, onLine }: Props) {
  const { t } = useSettings();
  const [tab, setTab] = useState<(typeof ALL)[number]>('overview');
  const open = usePublic();
  const TABS: readonly (typeof ALL)[number][] = open ? ALL.filter((name) => name !== 'coach') : ALL;  // no AI guide on the public site
  const [filter, setFilter] = useState<Category | null>(null);
  const { run, running } = review;
  const total = detail.moves.length;

  const choose = (category: Category) => {
    setFilter(category);
    setTab('moves');
    const first = run?.moves.find((row) => row.classification === category);
    if (first) onPly(first.ply);
  };
  const arrows = (event: KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step) return;
    event.preventDefault();  // the arrows move between tabs here, not through the game
    const next = TABS[(TABS.indexOf(tab) + step + TABS.length) % TABS.length]!;
    setTab(next);
    document.getElementById(`tab-${next}`)?.focus();
  };

  return (
    <div className="review">
      <Start detail={detail} review={review} />
      {!running && detail.failedRun && <Notice tone="error">{t('analysis.failed')}. {t(`error.${detail.failedRun.errorCode}` as Key) ?? ''}</Notice>}
      {run && run !== running && running && <Notice>{t('analysis.older')}</Notice>}
      {review.loading && <p role="status" className="muted">{t('app.loading')}</p>}
      {review.error && <Failure error={review.error} />}
      {run && run !== running && run.status !== 'completed' && <Stopped run={run} />}
      {run ? <Detail row={run.moves.find((item) => item.ply === ply)} move={detail.moves[ply - 1]} gameId={detail.game.id} onLine={onLine} />
        : !running && !review.loading && <div className="blank"><h2>{t('analysis.empty')}</h2><p className="muted">{t('analysis.emptyHint')}</p></div>}
      <div role="tablist" aria-label={t('analysis.title')} className="tabs" onKeyDown={arrows}>
        {TABS.map((name) => <button type="button" key={name} id={`tab-${name}`} role="tab" aria-selected={tab === name} aria-controls="tab-panel" tabIndex={tab === name ? 0 : -1} onClick={() => setTab(name)}>{t(`tab.${name}`)}</button>)}
      </div>
      <div role="tabpanel" id="tab-panel" aria-labelledby={`tab-${tab}`}>
        {tab === 'overview' && (run ? <Overview run={run} detail={detail} ply={ply} onPly={onPly} onCategory={choose} /> : <p className="muted">{t('analysis.empty')}</p>)}
        {tab === 'moves' && <MoveTable moves={detail.moves} run={run} ply={ply} total={total} onPly={onPly} filter={filter} onFilter={setFilter} />}
        {tab === 'tools' && <ToolsTab detail={detail} ply={ply} onPly={onPly} onLine={onLine} />}
        {tab === 'coach' && !open && <CoachTab detail={detail} runId={run?.status === 'completed' && !run.summary?.provisional ? run.id : null} ply={ply} onPly={onPly} onLine={onLine} />}
        {tab === 'saved' && <Saved gameId={detail.game.id} onPly={onPly} />}
      </div>
    </div>
  );
}

function Start({ detail, review }: Pick<Props, 'detail' | 'review'>) {
  const { t } = useSettings();
  const [preset, setPreset] = useStored<Preset>('preset', 'standard');
  const [deep, setDeep] = useState(false);  // a deep review of the whole game is asked for each time, never remembered
  const { run, running, lost, start, cancel } = review;
  const finished = run?.status === 'completed' && run.preset === preset;
  if (lost && !running) {
    return (
      <section className="start">
        <Failure error={lost.error} retry={lost.retry} />
        <div className="row">
          <button type="button" className="button small" onClick={() => cancel.mutate(lost.id)} disabled={cancel.isPending}>{t('analysis.cancel')}</button>
        </div>
        {cancel.error && <Failure error={cancel.error} />}
      </section>
    );
  }
  if (running) {
    return (
      <section className="start">
        <div className="row">
          <span role="status">{running.status === 'queued' ? t('analysis.queued') : t('analysis.progress', { done: running.progress, total: running.total })}</span>
          <button type="button" className="button small" onClick={() => cancel.mutate(running.id)} disabled={cancel.isPending}>{t('analysis.cancel')}</button>
        </div>
        <progress value={running.progress} max={running.total} aria-label={t('analysis.title')} />
        {cancel.error && <Failure error={cancel.error} />}
      </section>
    );
  }
  return (
    <section className="start">
      <div className="row">
        <select aria-label={t('analysis.preset')} value={preset} onChange={(event) => setPreset(event.target.value as Preset)}>
          <option value="quick">{t('analysis.quick')}</option>
          <option value="standard">{t('analysis.standard')}</option>
          <option value="deep">{t('analysis.deep')}</option>
        </select>
        <button type="button" className={`button ${finished ? '' : 'primary'}`} disabled={start.isPending || !detail.moves.length || (preset === 'deep' && !deep)}
          onClick={() => { start.mutate({ id: detail.game.id, preset, force: finished }); setDeep(false); }}>
          {t(finished ? 'analysis.again' : 'analysis.start')}
        </button>
      </div>
      {preset === 'deep' && (
        <div className="deep-choice">
          <label className="check"><input type="checkbox" checked={deep} onChange={(event) => setDeep(event.target.checked)} /> {t('analysis.deepConfirm')}</label>
          <p className="muted small-text">{t('analysis.deepHint')}</p>
        </div>
      )}
      {start.error && <Failure error={start.error} retry={() => start.variables && start.mutate(start.variables)} />}
    </section>
  );
}

function Stopped({ run }: { run: Analysis }) {
  const { t } = useSettings();
  const reason = `error.${run.errorCode}` as Key;
  return (
    <Notice tone={run.status === 'failed' ? 'error' : 'info'}>
      {run.status === 'cancelled' ? t('review.cancelled') : `${t('analysis.failed')}. ${t(reason) ?? ''}`} {run.moves.length > 0 && t('analysis.partialKept')}
    </Notice>
  );
}
