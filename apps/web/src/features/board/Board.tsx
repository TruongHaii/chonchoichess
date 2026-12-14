import { type Move } from 'chess.js';
import { useEffect, useMemo, useState } from 'react';
import type { Category, Color } from '@/api/client';
import { useSettings } from '@/i18n';
import { inCheck, pieces, squares, SYMBOL, targets } from '@/lib/chess';

export function Piece({ name, className }: { name: string; className?: string }) {
  return <svg viewBox="0 0 45 45" className={className} aria-hidden="true"><use href={`/pieces.svg#${name}`} /></svg>;
}

interface Props {
  fen: string;
  bottom: Color;
  last?: { from: string; to: string } | null;
  grade?: Category | null;
  marked?: string[];
  onMove: (uci: string) => void;
}

/** Click a piece, then a target. Keyboard users type the move below the board instead. */
export function Board({ fen, bottom, last, grade, marked = [], onMove }: Props) {
  const { t } = useSettings();
  const [from, setFrom] = useState<string | null>(null);
  const [promotion, setPromotion] = useState<Move[] | null>(null);
  useEffect(() => { setFrom(null); setPromotion(null); }, [fen]);
  const placed = useMemo(() => pieces(fen), [fen]);
  const order = useMemo(() => squares(bottom), [bottom]);
  const check = useMemo(() => inCheck(fen), [fen]);
  const open = useMemo(() => (from ? targets(fen, from) : []), [fen, from]);
  const turn = fen.split(' ')[1];

  const click = (square: string) => {
    const moves = open.filter((move) => move.to === square);
    if (moves.length > 1) return setPromotion(moves);
    if (moves[0]) return onMove(moves[0].from + moves[0].to);
    setFrom(square !== from && placed.get(square)?.[0] === turn ? square : null);
  };

  return (
    <div className="board" role="group" aria-label={t('board.label', { side: t(`side.${bottom}`) })}>
      {order.map((square, index) => {
        const piece = placed.get(square);
        const [file, rank] = [square[0]!, square[1]!];
        const dark = (file.charCodeAt(0) + Number(rank)) % 2 === 0;
        const marks = [dark ? 'dark' : 'light', square === last?.from || square === last?.to ? 'last' : '', square === from ? 'from' : '', square === check ? 'check' : '',
          open.some((move) => move.to === square) ? (piece ? 'take' : 'open') : '', marked.includes(square) ? 'marked' : ''].join(' ');
        return (
          <button type="button" key={square} tabIndex={-1} data-square={square} data-piece={piece ?? ''} aria-label={[piece ? `${square} ${piece}` : square, marked.includes(square) ? t('marks.marked') : ''].filter(Boolean).join(', ')} className={`square ${marks}`} onClick={() => click(square)}>
            {piece && <Piece name={piece} className="piece" />}
            {index % 8 === 0 && <span className="rank" aria-hidden="true">{rank}</span>}
            {index >= 56 && <span className="file" aria-hidden="true">{file}</span>}
            {grade && square === last?.to && <span className={`grade on-board ${grade}`} title={t(`cat.${grade}`)}>{SYMBOL[grade]}</span>}
          </button>
        );
      })}
      {promotion && (
        <div className="promotion" role="dialog" aria-label={t('promotion.title')}>
          {(['q', 'r', 'b', 'n'] as const).map((kind) => (
            <button type="button" key={kind} autoFocus={kind === 'q'} aria-label={t(`piece.${kind}`)} onClick={() => onMove(promotion[0]!.from + promotion[0]!.to + kind)}><Piece name={`${turn}${kind.toUpperCase()}`} /></button>
          ))}
        </div>
      )}
    </div>
  );
}
