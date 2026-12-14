import type { CoachReply, GameDetail } from '@/api/client';
import { useMarks } from '@/features/board/marks';
import { type Key, useSettings } from '@/i18n';
import { buildLine, type Line } from '@/lib/chess';

interface Claim { text: string; evidenceIds: string[] }
interface Recommendation { san: string; uci: string; pvId: string; why: string; ply?: number | null; line: { fen: string; uci: string[]; san: string[] } }
interface Annotation { from: string; to: string | null; evidenceId: string }
interface Shown {
  summary: string; claims: Claim[]; recommendations: Recommendation[]; boardAnnotations: Annotation[]; uncertainties: string[];
  provider: { name: string; model: string | null; fallback?: boolean }; evidencePlies: Record<string, number>;
}

interface Props { reply: CoachReply; detail: GameDetail; onPly: (ply: number) => void; onLine: (line: Line | null) => void; stale?: boolean }

/** A validated answer. Text only: the model's words are never read as HTML. */
export function Answer({ reply, detail, onPly, onLine, stale }: Props) {
  const { t } = useSettings();
  const { setMarks } = useMarks();
  const a = reply.answer as unknown as Shown | null;
  if (!a) return null;
  const label = (ply: number) => { const m = detail.moves[ply - 1]; return m ? `${m.fullmove}${m.side === 'white' ? '.' : '…'}${m.san}` : String(ply); };
  const plyOf = (id: string) => a.evidencePlies[id] ?? (/^ply(\d+):/.exec(id) ? Number(/^ply(\d+):/.exec(id)![1]) : null);
  const base = reply.ply ?? null;
  // The squares of one move: the answer's own, or in a whole-game answer the move of its first annotated record.
  const markPly = base ?? (a.boardAnnotations[0] ? plyOf(a.boardAnnotations[0].evidenceId) : null);
  const marked = markPly && a.boardAnnotations.length > 0
    ? { ply: markPly, squares: [...new Set(a.boardAnnotations.filter((n) => base || plyOf(n.evidenceId) === markPly).flatMap((n) => [n.from, n.to ?? n.from]))] }
    : null;
  const badge = reply.validation === 'valid' ? 'coach.valid' : reply.validation === 'repaired' ? 'coach.repaired' : reply.validation === 'fallback' ? 'coach.fallback' : 'coach.templated';
  return (
    <article className={`coach-answer${stale ? ' stale' : ''}`} aria-label={t(`coach.kind.${reply.kind}` as Key)}>
      <header>
        <strong>{t(`coach.kind.${reply.kind}` as Key)}{base ? ` · ${label(base)}` : ''}</strong>
        <span className={`badge ${reply.validation ?? ''}`}>{t(badge as Key)}{reply.model ? ` · ${reply.model}` : ''}</span>
        {stale && base && <button type="button" className="link small-text" onClick={() => onPly(base)}>{t('coach.goTo', { move: label(base) })}</button>}
      </header>
      {reply.question && <p className="coach-q">“{reply.question}”</p>}
      <p className="coach-summary">{a.summary}</p>
      {a.claims.length > 0 && (
        <ul className="coach-claims">
          {a.claims.map((c, i) => (
            <li key={i}>
              {c.text}{' '}
              {c.evidenceIds.map((id) => { const ply = plyOf(id); return ply ? <button key={id} type="button" className="chip" onClick={() => onPly(ply)} title={id}>{label(ply)}</button> : <span key={id} className="chip quiet" title={id}>{t('coach.record')}</span>; })}
            </li>
          ))}
        </ul>
      )}
      {a.recommendations.map((r) => {
        const from = r.ply ?? base;  // a whole-game answer has no move of its own: each line names the move it replaces
        return (
          <div key={r.pvId} className="coach-rec">
            <p><strong>{r.san}</strong> — {r.why}</p>
            <p className="muted small-text">{t('coach.line')}: {r.line.san.slice(0, 8).join(' ')}</p>
            {from && <button type="button" className="button small" onClick={() => { onPly(from - 1); onLine(buildLine(from - 1, r.line.fen, r.line.uci, 'best')); }}>{t('coach.replay')}</button>}
          </div>
        );
      })}
      {marked && (
        <button type="button" className="button small" onClick={() => { onLine(null); onPly(marked.ply - 1); setMarks({ ply: marked.ply - 1, squares: marked.squares, label: t('coach.marks') }); }}>
          {t('coach.showOnBoard')}
        </button>
      )}
      {a.uncertainties.length > 0 && <ul className="coach-unsure muted small-text">{a.uncertainties.map((u, i) => <li key={i}>{u}</li>)}</ul>}
      {reply.validation === 'fallback' && <p className="muted small-text">{t('coach.fallbackWhy', { codes: [...new Set(reply.problems.map((p) => String(p.code)))].join(', ') })}</p>}
    </article>
  );
}
