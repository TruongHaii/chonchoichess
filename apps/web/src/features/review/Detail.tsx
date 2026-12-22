import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { type FormEvent, useEffect, useState } from 'react';
import { api, type MoveReview, type MoveRow, type SavedMove } from '@/api/client';
import { Failure } from '@/components/ui';
import { bestLine } from '@/features/board/BoardPanel';
import { type Key, useSettings } from '@/i18n';
import { type Line, number, showEval, SYMBOL } from '@/lib/chess';

export function Detail({ row, move, gameId, onLine }: { row?: MoveReview; move?: MoveRow; gameId: string; onLine: (line: Line | null) => void }) {
  const { t, lang } = useSettings();
  const saved = useQuery({ queryKey: ['saved', gameId], queryFn: ({ signal }) => api.savedMoves(gameId, signal) });  // here, so that moving through the game asks only once
  if (!move) return <section className="detail"><p className="muted">{t('detail.start')}</p></section>;
  const loss = row?.lossWinPct;
  const proof = (row?.evidence as { sacrifice?: { san?: string[] } } | undefined)?.sacrifice?.san;
  const line = row && bestLine(row);
  const decimal = (value: number) => value.toLocaleString(lang, { maximumFractionDigits: 1 });
  return (
    <section className="detail" aria-label={t('detail.title')}>
      <div className="row">
        <h2><span className="number muted">{number(move)}</span> {move.san}</h2>
        {row?.classification && <span className="grade-name"><span className={`grade ${row.classification}`} aria-hidden="true">{SYMBOL[row.classification]}</span>{t(`cat.${row.classification}`)}</span>}
      </div>
      {row ? (
        <>
          <dl>
            <div><dt>{t('detail.evaluation')}</dt><dd className="number">{showEval(row.positionBefore)} → {showEval(row.positionAfter)}</dd></div>
            <div><dt>{t('detail.best')}</dt><dd>{row.best ? <><strong>{row.best.san}</strong> <span className="number">{showEval(row.best.eval)}</span></> : '—'}</dd></div>
            <div><dt>{t('detail.played')}</dt><dd><strong>{row.san}</strong> <span className="number">{showEval(row.played.eval)}</span></dd></div>
            <div><dt>{t('detail.loss')}</dt><dd>{loss === null || loss === undefined ? '—' : t('detail.points', { n: decimal(loss) })}{row.lossCp !== null && <span className="muted"> · {t('detail.cp', { n: row.lossCp })}</span>}</dd></div>
            <div><dt>{t('detail.depth')}</dt><dd className="number">{row.best?.eval.depth ?? '—'}</dd></div>
            <div><dt>{t('detail.confidence')}</dt><dd>{t(`confidence.${row.confidence}`)}</dd></div>
          </dl>
          <p className="small-text"><span className="muted">{t('detail.why')}:</span> {row.reasonCodes.map((code) => t(`why.${code}` as Key)).filter(Boolean).join('. ')}</p>
          {proof && <p className="small-text">{t('detail.sacrifice', { line: proof.join(' ') })}</p>}
          {row.best && row.best.pvSan.length > 0 && <p className="pv small-text">{row.best.pvSan.join(' ')}</p>}
        </>
      ) : <p className="muted">{t('detail.waiting')}</p>}
      <div className="row detail-tools">
        {line && <button type="button" className="button small" onClick={() => onLine(line)}>{t('detail.line')}</button>}
        <Bookmark key={`${gameId}-${move.ply}`} gameId={gameId} ply={move.ply} mine={saved.data?.items.find((item) => item.ply === move.ply && item.kind === 'manual')} />
      </div>
    </section>
  );
}

function Bookmark({ gameId, ply, mine }: { gameId: string; ply: number; mine?: SavedMove }) {
  const { t } = useSettings();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState('');
  useEffect(() => setNote(mine?.note ?? ''), [mine?.note]);
  const done = () => { setOpen(false); return client.invalidateQueries({ queryKey: ['saved', gameId] }); };
  const save = useMutation({ mutationFn: () => api.saveMove(gameId, ply, note), onSuccess: done });
  const remove = useMutation({ mutationFn: (id: number) => api.removeSaved(id), onSuccess: done });
  if (!open) {
    return (
      <>
        <button type="button" className="button small quiet" onClick={() => setOpen(true)}>{t(mine ? 'saved.edit' : 'saved.add')}</button>
        {mine && <button type="button" className="button small quiet" onClick={() => remove.mutate(mine.id)}>{t('saved.remove')}</button>}
      </>
    );
  }
  return (
    <form className="bookmark" onSubmit={(event: FormEvent) => { event.preventDefault(); save.mutate(); }}>
      <input autoFocus value={note} maxLength={2000} onChange={(event) => setNote(event.target.value)} aria-label={t('saved.note')} placeholder={t('saved.note')} />
      <button type="submit" className="button small primary" disabled={save.isPending}>{t('saved.save')}</button>
      <button type="button" className="button small quiet" onClick={() => setOpen(false)}>{t('pgn.cancel')}</button>
      {save.error && <Failure error={save.error} />}
    </form>
  );
}
