import { useEffect, useMemo, useRef, useState } from 'react';
import type { Analysis, Color, GameDetail, MoveReview } from '@/api/client';
import { IconButton } from '@/components/ui';
import { useSettings, useStored } from '@/i18n';
import { buildLine, clock, type Line, material, number, play, showClock } from '@/lib/chess';
import { Board, Piece } from './Board';
import { EvalBar } from './EvalBar';
import { useMarks } from './marks';

export const SPEEDS = [500, 1000, 2000];
const typing = (target: EventTarget | null) => target instanceof HTMLElement && (target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName));

interface Props {
  detail: GameDetail;
  run: Analysis | null;
  ply: number;
  onPly: (ply: number) => void;
  line: Line | null;
  onLine: (line: Line | null) => void;
}

export function BoardPanel({ detail, run, ply, onPly, line, onLine }: Props) {
  const { t } = useSettings();
  const { game, moves } = detail;
  const total = moves.length;
  const [bottom, setBottom] = useState<Color>(game.playerColor ?? 'white');
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useStored('speed', 1000);
  const [note, setNote] = useState('');
  const [typed, setTyped] = useState('');
  const [illegal, setIllegal] = useState(false);

  const move = moves[ply - 1];
  const mainFen = move?.fenAfter ?? detail.initialFen;
  const step = line && line.cursor > 0 ? line.moves[line.cursor - 1] : null;
  const fen = line ? (step?.after ?? line.fen) : mainFen;
  const reviewed = run?.moves.find((row) => row.ply === ply);
  const evaluation = line ? null : (reviewed?.positionAfter ?? run?.moves.find((row) => row.ply === ply + 1)?.positionBefore ?? null);
  const { captured, lead } = useMemo(() => material(moves, ply, mainFen), [moves, ply, mainFen]);

  const go = (next: number) => {
    const last = line ? line.moves.length : total;
    const bounded = Math.max(0, Math.min(last, next));
    if (line) onLine({ ...line, cursor: bounded });
    else if (bounded !== ply) onPly(bounded);
  };
  const at = line ? line.cursor : ply;
  const end = line ? line.moves.length : total;

  const tryMove = (text: string) => {
    const next = play(fen, text);
    setIllegal(!next);
    if (!next) return;
    setTyped('');
    const uci = next.from + next.to + (next.promotion ?? '');
    if (!line && moves[ply]?.uci === uci) return onPly(ply + 1);  // the move that was played anyway
    if (!line) return onLine({ base: ply, fen: mainFen, moves: [next], cursor: 1, kind: 'own' });
    if (line.moves[line.cursor]?.lan === next.lan) return onLine({ ...line, cursor: line.cursor + 1 });
    onLine({ ...line, moves: [...line.moves.slice(0, line.cursor), next], cursor: line.cursor + 1, kind: 'own' });
  };

  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setNote(t('board.copied'));
    } catch {
      setNote(t('board.copyFailed'));
    }
  };
  useEffect(() => {
    if (!note) return;
    const timer = setTimeout(() => setNote(''), 2000);
    return () => clearTimeout(timer);
  }, [note]);

  // The timer starts again only for a new position. A running review renders this panel several times a second.
  const next = useRef(() => {});
  next.current = () => go(at + 1);
  useEffect(() => {
    if (!playing) return;
    if (at >= end) return setPlaying(false);
    const timer = setTimeout(() => next.current(), speed);
    return () => clearTimeout(timer);
  }, [playing, at, end, speed]);

  // One listener that always calls the newest handler, so quick key presses never use an old position.
  const keys = useRef<(event: KeyboardEvent) => void>(() => {});
  keys.current = (event) => {
    if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || typing(event.target) || document.querySelector('dialog[open]')) return;
    const onButton = event.target instanceof HTMLElement && event.target.closest('button, a, [role=tab]');
    const action = { ArrowLeft: () => go(at - 1), ArrowRight: () => go(at + 1), Home: () => go(0), End: () => go(end), f: () => setBottom(bottom === 'white' ? 'black' : 'white'), ' ': onButton ? undefined : () => setPlaying(!playing) }[event.key];
    if (!action) return;
    event.preventDefault();
    if (event.key !== ' ' && event.key !== 'f') setPlaying(false);
    action();
  };
  useEffect(() => {
    const listen = (event: KeyboardEvent) => keys.current(event);
    window.addEventListener('keydown', listen);
    return () => window.removeEventListener('keydown', listen);
  }, []);

  const player = (side: Color) => {
    const person = game[side];
    const difference = side === 'white' ? lead : -lead;
    return (
      <div className="player">
        <i className={`disc ${side}`} aria-hidden="true" />
        <strong className="name">{person.name}</strong>
        <span className="muted number">{person.rating ?? '—'}</span>
        <span className="captured" aria-hidden="true">{captured[side].map((piece, index) => <Piece key={index} name={piece} />)}{difference > 0 && <span className="number">+{difference}</span>}</span>
        <span className="clock number" aria-label={t('clock.label')}>{showClock(clock(moves, ply, side))}</span>
      </div>
    );
  };
  const other: Color = bottom === 'white' ? 'black' : 'white';
  const manual = (next: number) => { setPlaying(false); go(next); };
  const { marks, setMarks } = useMarks();
  const shown = marks && !line && marks.ply === ply && marks.squares.length ? marks : null;  // only on the position they were made for
  useEffect(() => () => setMarks(null), [setMarks]);  // another game starts without them

  return (
    <section className="board-panel" id="board" aria-label={`${game.white.name} – ${game.black.name}`}>
      {player(other)}
      <div className="board-row">
        <EvalBar value={evaluation} bottom={bottom} />
        <Board fen={fen} bottom={bottom} last={step ? { from: step.from, to: step.to } : line ? null : move ? { from: move.uci.slice(0, 2), to: move.uci.slice(2, 4) } : null}
          grade={line ? null : reviewed?.classification} marked={shown?.squares} onMove={tryMove} />
      </div>
      {shown && <p className="marks-note small-text" role="status">{t('marks.shown', { label: shown.label })} <button type="button" className="link" onClick={() => setMarks(null)}>{t('marks.hide')}</button></p>}
      {player(bottom)}
      <div className="controls" role="group" aria-label={t('board.keys')} title={t('board.keys')}>
        <IconButton icon="first" label={t('board.first')} onClick={() => manual(0)} disabled={at === 0} />
        <IconButton icon="previous" label={t('board.previous')} onClick={() => manual(at - 1)} disabled={at === 0} />
        <output className="position" aria-live="polite">
          <span className="number">{line ? `${line.cursor} / ${end}` : t('board.position', { ply, total })}</span>
          <strong>{line ? (step?.san ?? '·') : move ? `${number(move)} ${move.san}` : t('board.start')}</strong>
        </output>
        <IconButton icon="next" label={t('board.next')} onClick={() => manual(at + 1)} disabled={at === end} />
        <IconButton icon="last" label={t('board.last')} onClick={() => manual(end)} disabled={at === end} />
        <IconButton icon={playing ? 'pause' : 'play'} label={t(playing ? 'board.pause' : 'board.play')} onClick={() => setPlaying(!playing)} disabled={at === end && !playing} />
        <select aria-label={t('board.speed')} value={speed} onChange={(event) => setSpeed(Number(event.target.value))}>{SPEEDS.map((ms) => <option key={ms} value={ms}>{ms / 1000}s</option>)}</select>
        <IconButton icon="flip" label={t('board.flip')} onClick={() => setBottom(other)} />
      </div>
      {line ? (
        <div className="variation" role="region" aria-label={t(line.kind === 'best' ? 'variation.best' : 'variation.title')}>
          <strong>{t(line.kind === 'best' ? 'variation.best' : 'variation.title')}</strong>
          <ol>{line.moves.map((item, index) => <li key={index}><button type="button" className={index + 1 === line.cursor ? 'current' : ''} aria-current={index + 1 === line.cursor || undefined} onClick={() => go(index + 1)}>{item.san}</button></li>)}</ol>
          <button type="button" className="button small" onClick={() => onLine(null)}>{t('variation.back')}</button>
        </div>
      ) : <p className="muted small-text hint">{t('variation.hint')}</p>}
      <div className="board-tools">
        <form onSubmit={(event) => { event.preventDefault(); if (typed.trim()) tryMove(typed); }}>
          <input value={typed} onChange={(event) => { setTyped(event.target.value); setIllegal(false); }} aria-label={t('variation.input')} placeholder={t('variation.input')} aria-invalid={illegal} autoComplete="off" spellCheck={false} />
          <button type="submit" className="button small">{t('variation.go')}</button>
        </form>
        <button type="button" className="button quiet small" onClick={() => void copy(fen)}>{t('board.fen')}</button>
        <button type="button" className="button quiet small" onClick={() => void copy(detail.pgn)}>{t('board.pgn')}</button>
        <span role="status" className="small-text">{illegal ? t('variation.illegal') : note}</span>
      </div>
    </section>
  );
}

/** The best line before a move, ready to step through on the board. */
export const bestLine = (row: MoveReview): Line | null => (row.best && row.best.pv.length ? buildLine(row.ply - 1, row.fenBefore, row.best.pv, 'best') : null);
