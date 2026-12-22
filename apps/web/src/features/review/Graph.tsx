import { type PointerEvent, useMemo, useState } from 'react';
import type { Analysis, Evaluation, MoveRow } from '@/api/client';
import { useSettings } from '@/i18n';
import { MISTAKES, number, showEval, SYMBOL, tilt } from '@/lib/chess';

const [WIDTH, HEIGHT, PAD] = [360, 120, 8];

/** Position evaluations P0 to PN around the zero line. Gaps stay gaps. */
export function Graph({ run, moves, ply, onPly }: { run: Analysis; moves: MoveRow[]; ply: number; onPly: (ply: number) => void }) {
  const { t } = useSettings();
  const [hover, setHover] = useState<number | null>(null);
  const total = moves.length;
  const values = useMemo(() => {
    const found: (Evaluation | null)[] = Array(total + 1).fill(null);
    for (const row of run.moves) {
      found[row.ply - 1] ??= row.positionBefore;
      found[row.ply] = row.positionAfter;
    }
    return found;
  }, [run.moves, total]);
  const x = (index: number) => PAD + (index / Math.max(1, total)) * (WIDTH - 2 * PAD);
  const y = (height: number) => HEIGHT / 2 - height * (HEIGHT / 2 - PAD);

  const parts = useMemo(() => {
    const lines: string[][] = [];
    values.forEach((value, index) => {
      const height = tilt(value);
      if (height === null) return;
      const joined = index > 0 && tilt(values[index - 1]) !== null;
      if (!joined) lines.push([]);
      lines.at(-1)!.push(`${x(index).toFixed(1)},${y(height).toFixed(1)}`);
    });
    return lines;
  }, [values]);
  const mistakes = run.moves.filter((row) => row.classification && MISTAKES.slice(1).includes(row.classification));
  const locate = (event: PointerEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const share = ((event.clientX - box.left) / box.width) * WIDTH;
    return Math.max(0, Math.min(total, Math.round(((share - PAD) / (WIDTH - 2 * PAD)) * total)));
  };
  const name = (index: number) => { const move = moves[index - 1]; return move ? `${number(move)} ${move.san}` : t('board.start'); };
  const shown = hover ?? ply;
  const marker = tilt(values[shown]);

  return (
    <figure className="graph">
      <figcaption>{t('graph.title')}</figcaption>
      <div className="graph-box">
        <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={t('graph.label', { ply, value: showEval(values[ply]) })}
          onPointerMove={(event) => setHover(locate(event))} onPointerLeave={() => setHover(null)} onClick={(event) => onPly(locate(event as unknown as PointerEvent<SVGSVGElement>))}>
          <line className="zero" x1={PAD} x2={WIDTH - PAD} y1={HEIGHT / 2} y2={HEIGHT / 2} />
          {parts.map((points, index) => {
            const [first, last] = [points[0]!.split(',')[0], points.at(-1)!.split(',')[0]];
            return <g key={index}><polygon points={`${first},${HEIGHT / 2} ${points.join(' ')} ${last},${HEIGHT / 2}`} /><polyline points={points.join(' ')} /></g>;
          })}
          <line className="cursor" x1={x(shown)} x2={x(shown)} y1={PAD / 2} y2={HEIGHT - PAD / 2} />
          {mistakes.map((row) => { const height = tilt(row.positionAfter); return height !== null && <circle key={row.ply} className={`dot ${row.classification}`} cx={x(row.ply)} cy={y(height)} r="4" />; })}
          {marker !== null && <circle className="dot here" cx={x(shown)} cy={y(marker)} r="4.5" />}
        </svg>
        {hover !== null && (
          <div className="tip" style={{ left: `${Math.min(82, Math.max(18, (x(hover) / WIDTH) * 100))}%` }}>
            <strong className="number">{showEval(values[hover])}</strong> {name(hover)} {(() => { const grade = run.moves.find((row) => row.ply === hover)?.classification; return grade && <>{SYMBOL[grade]} {t(`cat.${grade}`)}</>; })()}
          </div>
        )}
      </div>
      <p className="muted small-text">{t('graph.help')}</p>
    </figure>
  );
}
