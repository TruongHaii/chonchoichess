import { useEffect, useRef } from 'react';
import type { Analysis, Category, MoveRow } from '@/api/client';
import { useSettings } from '@/i18n';
import { CATEGORIES, MISTAKES, number, showEval, SYMBOL } from '@/lib/chess';

interface Props {
  moves: MoveRow[];
  run: Analysis | null;
  ply: number;
  total: number;
  onPly: (ply: number) => void;
  filter: Category | null;
  onFilter: (filter: Category | null) => void;
}

export function MoveTable({ moves, run, ply, onPly, filter, onFilter }: Props) {
  const { t } = useSettings();
  const current = useRef<HTMLTableRowElement>(null);
  useEffect(() => { current.current?.scrollIntoView?.({ block: 'nearest' }); }, [ply, filter]);
  const reviews = new Map(run?.moves.map((row) => [row.ply, row]));
  const mistakes = (run?.moves ?? []).filter((row) => row.classification && MISTAKES.includes(row.classification)).map((row) => row.ply);
  const next = mistakes.find((other) => other > ply);
  const previous = mistakes.findLast((other) => other < ply);
  const shown = filter ? moves.filter((move) => reviews.get(move.ply)?.classification === filter) : moves;

  return (
    <div className="moves">
      {run && (
        <div className="row moves-tools">
          <select aria-label={t('moves.filter')} value={filter ?? ''} onChange={(event) => onFilter((event.target.value || null) as Category | null)}>
            <option value="">{t('moves.all')}</option>
            {CATEGORIES.map((category) => <option key={category} value={category}>{SYMBOL[category]} {t(`cat.${category}`)}</option>)}
          </select>
          <button type="button" className="button small quiet" disabled={!previous} onClick={() => previous && onPly(previous)}>{t('moves.previousMistake')}</button>
          <button type="button" className="button small quiet" disabled={!next} onClick={() => next && onPly(next)}>{t('moves.nextMistake')}</button>
        </div>
      )}
      <div className="table-scroll">
        <table>
          <thead><tr><th scope="col">{t('moves.ply')}</th><th scope="col">{t('moves.move')}</th><th scope="col">{t('moves.eval')}</th><th scope="col">{t('moves.grade')}</th><th scope="col">{t('moves.best')}</th></tr></thead>
          <tbody>
            {shown.map((move) => {
              const review = reviews.get(move.ply);
              const grade = review?.classification;
              return (
                <tr key={move.ply} ref={move.ply === ply ? current : undefined} className={move.ply === ply ? 'current' : ''} onClick={() => onPly(move.ply)}>
                  <td className="number muted">{number(move)}</td>
                  <td><button type="button" aria-current={move.ply === ply || undefined}><i className={`disc ${move.side}`} aria-hidden="true" /><span className="sr">{t(`side.${move.side}`)} </span>{move.san}</button></td>
                  <td className="number">{showEval(review?.positionAfter)}</td>
                  <td>{grade ? <><span className={`grade ${grade}`} aria-hidden="true">{SYMBOL[grade]}</span> {t(`cat.${grade}`)}</> : '—'}</td>
                  <td className="muted">{review?.best && review.best.uci !== move.uci ? review.best.san : ''}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {shown.length === 0 && <p className="muted">{t('moves.none')}</p>}
      </div>
    </div>
  );
}
