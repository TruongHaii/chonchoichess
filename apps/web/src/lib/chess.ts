import { Chess, type Move, type Square } from 'chess.js';
import type { Category, Color, Evaluation, MoveRow } from '@/api/client';

export const FILES = 'abcdefgh';
export const CATEGORIES: Category[] = ['brilliant', 'great', 'best', 'excellent', 'good', 'book', 'inaccuracy', 'mistake', 'miss', 'blunder'];
export const SYMBOL: Record<Category, string> = { brilliant: '!!', great: '!', best: '★', excellent: '☆', good: '✓', book: 'B', inaccuracy: '?!', mistake: '?', miss: '×', blunder: '??' };
export const MISTAKES: Category[] = ['inaccuracy', 'mistake', 'miss', 'blunder'];

/** Signed from White's point of view: +0.35, −1.20, M3, −M3, # or ½. A missing value is a dash, never 0. */
export function showEval(value?: Evaluation | null, digits = 2): string {
  if (!value || value.kind === 'unavailable') return '—';
  if (value.kind === 'terminal') return value.terminal === 'draw' ? '½' : '#';
  if (value.kind === 'mate') return `${value.mateWhite! < 0 ? '−' : ''}M${Math.abs(value.mateWhite!)}`;
  const pawns = (Math.abs(value.whiteCp!) / 100).toFixed(digits);
  return Number(pawns) === 0 ? pawns : (value.whiteCp! < 0 ? '−' : '+') + pawns;
}

/** Height for the bar and the graph: −1 is all Black, 1 is all White, null is unknown. Only for drawing. */
export function tilt(value?: Evaluation | null): number | null {
  if (!value || value.kind === 'unavailable') return null;
  if (value.kind === 'terminal') return { white_win: 1, black_win: -1, draw: 0 }[value.terminal!];
  if (value.kind === 'mate') return value.mateWhite! > 0 ? 1 : -1;
  const pawns = Math.max(-10, Math.min(10, value.whiteCp! / 100));
  return Math.tanh(pawns / 4) * 0.97;
}

/** "e4" square names by display position, row by row from the top left. */
export function squares(bottom: Color): Square[] {
  const all = [8, 7, 6, 5, 4, 3, 2, 1].flatMap((rank) => [...FILES].map((file) => `${file}${rank}` as Square));
  return bottom === 'white' ? all : all.reverse();
}

export function pieces(fen: string): Map<string, string> {
  const found = new Map<string, string>();
  fen.split(' ')[0]!.split('/').forEach((row, index) => {
    let file = 0;
    for (const sign of row) {
      if (/\d/.test(sign)) file += Number(sign);
      else found.set(`${FILES[file++]}${8 - index}`, (sign === sign.toUpperCase() ? 'w' : 'b') + sign.toUpperCase());
    }
  });
  return found;
}

const VALUE: Record<string, number> = { P: 1, N: 3, B: 3, R: 5, Q: 9, K: 0 };

/** What each side has captured up to a ply, and White's material lead on the board. */
export function material(moves: MoveRow[], ply: number, fen: string) {
  const captured: Record<Color, string[]> = { white: [], black: [] };
  for (const move of moves.slice(0, ply)) {
    const board = pieces(move.fenBefore);
    const target = move.uci.slice(2, 4);
    const passing = board.get(move.uci.slice(0, 2))?.[1] === 'P' && move.uci[0] !== move.uci[2] && !board.has(target);
    const taken = passing ? (move.side === 'white' ? 'bP' : 'wP') : board.get(target);
    if (taken && taken[0] !== move.side[0]) captured[move.side].push(taken);
  }
  for (const list of Object.values(captured)) list.sort((a, b) => VALUE[b[1]!]! - VALUE[a[1]!]!);
  let lead = 0;
  for (const piece of pieces(fen).values()) lead += (piece[0] === 'w' ? 1 : -1) * VALUE[piece[1]!]!;
  return { captured, lead };
}

/** The last known clock of a side at a ply. Null when the game has no clock times. */
export function clock(moves: MoveRow[], ply: number, side: Color): number | null {
  for (let index = Math.min(ply, moves.length) - 1; index >= 0; index--) {
    if (moves[index]!.side === side) return moves[index]!.clockMs ?? null;
  }
  return null;
}

export function showClock(ms: number | null): string {
  if (ms === null) return '—';
  const total = Math.floor(ms / 1000);
  const [hours, minutes, seconds] = [Math.floor(total / 3600), Math.floor(total / 60) % 60, String(total % 60).padStart(2, '0')];
  if (ms < 20_000) return `0:${seconds}.${Math.floor((ms % 1000) / 100)}`;
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${seconds}` : `${minutes}:${seconds}`;
}

export interface Line { base: number; fen: string; moves: Move[]; cursor: number; kind: 'own' | 'best' }

/** Legal targets from one square. */
export function targets(fen: string, from: string): Move[] {
  const board = new Chess(fen);
  return board.moves({ square: from as Square, verbose: true });
}

/** Plays a move given as UCI or SAN. Null when it is not legal. */
export function play(fen: string, text: string): Move | null {
  const board = new Chess(fen);
  try {
    const uci = /^([a-h][1-8])([a-h][1-8])([qrbn])?$/.exec(text);
    return board.move(uci ? { from: uci[1]!, to: uci[2]!, promotion: uci[3] } : text.trim());
  } catch {
    return null;
  }
}

/** A line of UCI moves, cut at the first one that is not legal. */
export function buildLine(base: number, fen: string, ucis: string[], kind: Line['kind']): Line {
  const moves: Move[] = [];
  for (const uci of ucis) {
    const move = play(moves.at(-1)?.after ?? fen, uci);
    if (!move) break;
    moves.push(move);
  }
  return { base, fen, moves, cursor: Math.min(1, moves.length), kind };
}

export function inCheck(fen: string): string | null {
  const board = new Chess(fen);
  return board.inCheck() ? (board.findPiece({ type: 'k', color: board.turn() })[0] ?? null) : null;
}

/** "12." before White's move, "12…" before Black's. */
export const number = (move: Pick<MoveRow, 'fullmove' | 'side'>) => `${move.fullmove}${move.side === 'white' ? '.' : '…'}`;
