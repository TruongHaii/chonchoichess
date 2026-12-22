import type { Analysis, Category, GameDetail } from '@/api/client';
import { Notice } from '@/components/ui';
import { useSettings } from '@/i18n';
import { CATEGORIES, SYMBOL } from '@/lib/chess';
import { Graph } from './Graph';

const SIDES = ['white', 'black'] as const;
const PHASES = ['opening', 'middlegame', 'endgame'] as const;

/** Every number comes from the server. Missing ones are dashes. */
export function Overview({ run, detail, ply, onPly, onCategory }: { run: Analysis; detail: GameDetail; ply: number; onPly: (ply: number) => void; onCategory: (category: Category) => void }) {
  const { t, lang } = useSettings();
  const { summary } = run;
  const show = (value: number | null | undefined, digits = 1) => (value === null || value === undefined ? '—' : value.toLocaleString(lang, { minimumFractionDigits: digits, maximumFractionDigits: digits }));
  const graph = <Graph run={run} moves={detail.moves} ply={ply} onPly={onPly} />;
  if (!summary) return graph;
  const { opening, coverage } = summary;
  const seconds = run.startedAt && run.finishedAt ? Math.round((Date.parse(run.finishedAt) - Date.parse(run.startedAt)) / 1000) : null;
  const took = seconds === null ? '—' : seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
  const { profile, versions } = run as unknown as { profile: Record<string, number>; versions: Record<string, string> };

  return (
    <div className="overview">
      {summary.provisional && <Notice>{t('analysis.provisional', { done: coverage.scored, total: coverage.total })}</Notice>}
      <table className="scores">
        <thead><tr><td />{SIDES.map((side) => <th key={side} scope="col"><i className={`disc ${side}`} aria-hidden="true" />{detail.game[side].name}<span className="muted number">{detail.game[side].rating ?? '—'}</span></th>)}</tr></thead>
        <tbody>
          <tr className="hero"><th scope="row">{t('score.accuracy')}</th>{SIDES.map((side) => <td key={side}>{show(summary[side].accuracy)}</td>)}</tr>
          <tr title={t('score.acplHint')}><th scope="row">{t('score.acpl')}</th>{SIDES.map((side) => <td key={side}>{show(summary[side].acpl, 0)}</td>)}</tr>
          <tr className="foot" title={t('score.acplMovesHint')}><th scope="row">{t('score.acplMoves')}</th>{SIDES.map((side) => <td key={side} className="number">{`${summary[side].acplMoves}/${summary[side].moves}`}</td>)}</tr>
          <tr><th scope="row">{t('score.performance')}</th>{SIDES.map((side) => { const p = summary[side].performance; return <td key={side}>{p.available ? `${p.low}–${p.high}` : '—'}</td>; })}</tr>
          {!summary.white.performance.available && <tr className="foot"><td colSpan={3}>{t('score.noModel')}</td></tr>}
        </tbody>
      </table>
      {graph}
      <table className="scores counts">
        <caption>{t('score.counts')}</caption>
        <thead className="sr"><tr><th scope="col">{t('moves.grade')}</th>{SIDES.map((side) => <th key={side} scope="col">{t(`side.${side}`)}</th>)}</tr></thead>
        <tbody>
          {CATEGORIES.map((category) => (
            <tr key={category}>
              <th scope="row"><button type="button" onClick={() => onCategory(category)} disabled={!SIDES.some((side) => summary[side].counts[category])}><span className={`grade ${category}`} aria-hidden="true">{SYMBOL[category]}</span>{t(`cat.${category}`)}</button></th>
              {SIDES.map((side) => <td key={side} className={summary[side].counts[category] ? '' : 'zero'}>{summary[side].counts[category]}</td>)}
            </tr>
          ))}
          {SIDES.some((side) => summary[side].pending) && <tr><th scope="row">{t('score.pending')}</th>{SIDES.map((side) => <td key={side}>{summary[side].pending}</td>)}</tr>}
        </tbody>
      </table>
      <table className="scores">
        <caption>{t('score.phases')}</caption>
        <tbody>{PHASES.map((phase) => <tr key={phase}><th scope="row">{t(`phase.${phase}`)}</th>{SIDES.map((side) => <td key={side}>{show(summary[side].phases[phase])}</td>)}</tr>)}</tbody>
      </table>
      <section className="opening">
        <h3>{t('opening.title')}</h3>
        {opening.name ? <p><strong className="number">{opening.eco}</strong> {opening.name}</p> : <p className="muted">{t('opening.unknown')}</p>}
        {opening.available && <p className="muted small-text">{opening.exitPly ? t('opening.exit', { ply: opening.exitPly }) : t('opening.stay')}</p>}
      </section>
      <details className="source">
        <summary>{t('source.title')}</summary>
        <p>{t('source.text', { engine: String(run.engine.name ?? 'Stockfish'), depth: profile.depth ?? '—', multipv: profile.multipv ?? '—', threads: profile.threads ?? '—', hash: profile.hashMb ?? '—', time: took })}</p>
        <p>{t('source.methods', versions)}</p>
      </details>
    </div>
  );
}
