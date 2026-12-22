import { act, fireEvent, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { GameDetail } from '@/api/client';
import { buildLine, clock, material, pieces, play, showClock, showEval, squares } from '@/lib/chess';
import { gameRoutes, golden, open, serve } from './helpers';

const shown = () => new Map([...document.querySelectorAll<HTMLElement>('[data-square]')].filter((s) => s.dataset.piece).map((s) => [s.dataset.square!, s.dataset.piece!]));
const start = async (name: string, ply = 0) => {
  const detail = golden[name]!;
  serve(gameRoutes(detail));
  const view = open(`/study?game=${detail.game.id}&ply=${ply}`);
  await screen.findByRole('group', { name: /Bàn cờ/ });
  return { ...view, detail, ply: () => Number(new URLSearchParams(view.place().split('?')[1]).get('ply')) };
};
const key = (name: string) => fireEvent.keyDown(window, { key: name });
const fenAt = (detail: GameDetail, ply: number) => (ply ? detail.moves[ply - 1]!.fenAfter : detail.initialFen);

describe('golden games', () => {
  it.each(Object.keys(golden))('%s: every position on the board is the one python-chess computed', async (name) => {
    const { detail, ply } = await start(name);
    for (let index = 0; index <= detail.moves.length; index++) {
      expect(ply(), name).toBe(index);
      expect(shown()).toEqual(pieces(fenAt(detail, index)));
      key('ArrowRight');
    }
    for (let index = detail.moves.length - 1; index >= 0; index--) {
      key('ArrowLeft');
      expect(shown()).toEqual(pieces(fenAt(detail, index)));
    }
  });

  it.each(Object.keys(golden))('%s: the rules used for variations agree with the server', (name) => {
    for (const move of golden[name]!.moves) {
      const played = play(move.fenBefore, move.uci)!;
      expect(played.san).toBe(move.san);
      expect(played.after.split(' ').slice(0, 3)).toEqual(move.fenAfter.split(' ').slice(0, 3));
      expect(play(move.fenBefore, move.san)!.lan).toBe(move.uci);
    }
  });
});

describe('navigation', () => {
  it('goes to both ends, stops there and never leaves the game', async () => {
    const { detail, ply } = await start('mate');
    key('End'); expect(ply()).toBe(detail.moves.length);
    key('ArrowRight'); expect(ply()).toBe(detail.moves.length);
    key('Home'); expect(ply()).toBe(0);
    key('ArrowLeft'); expect(ply()).toBe(0);
  });

  it.each([['3', 3], ['999', 7], ['-4', 0], ['x', 0], ['1.5', 0]])('opens ?ply=%s at a real position', async (text, expected) => {
    serve(gameRoutes(golden.mate!));
    open(`/study?game=${golden.mate!.game.id}&ply=${text}`);
    await screen.findByRole('group', { name: /Bàn cờ/ });
    expect(shown()).toEqual(pieces(fenAt(golden.mate!, Number(expected))));
  });

  it('leaves the keys alone while somebody types or uses a shortcut', async () => {
    const { user, ply } = await start('mate', 2);
    await user.type(screen.getByRole('textbox', { name: /Nhập nước/ }), 'f{ArrowLeft}{Home}');
    expect(ply()).toBe(2);
    fireEvent.keyDown(window, { key: 'ArrowRight', metaKey: true });
    expect(ply()).toBe(2);
    expect(document.querySelector<HTMLElement>('[data-square]')!.dataset.square).toBe('a8');
  });

  it('plays by itself, stops at the end and stops on a manual move', async () => {
    localStorage.setItem('cpl.speed', '500');
    const { ply } = await start('timeout');
    expect(screen.queryByRole('combobox', { name: /Tốc độ|Playback speed/i })).toBeNull();
    vi.useFakeTimers();
    key(' ');
    act(() => { vi.advanceTimersByTime(999); });
    expect(ply()).toBe(0);
    act(() => { vi.advanceTimersByTime(1); });
    expect(ply()).toBe(1);
    key('ArrowLeft');
    act(() => { vi.advanceTimersByTime(5000); });
    expect(ply()).toBe(0);
    key(' ');
    for (let i = 0; i < 8; i++) act(() => { vi.advanceTimersByTime(1000); });
    expect(ply()).toBe(4);
    expect(screen.getByRole('button', { name: 'Tự động chạy' })).toHaveProperty('disabled', true);
  });

  it('flips the squares and keeps the pieces on them', async () => {
    const { detail } = await start('castling', 12);
    key('f');
    expect(document.querySelector<HTMLElement>('[data-square]')!.dataset.square).toBe('h1');
    expect(shown()).toEqual(pieces(fenAt(detail, 12)));
  });

  it('has the clocks of the PGN, and dashes when there are none', async () => {
    await start('resigned', 3);
    expect([...document.querySelectorAll('.clock')].map((c) => c.textContent)).toEqual(['2:58', '2:55']);
    expect(clock(golden.resigned!.moves, 0, 'white')).toBeNull();
    expect([showClock(null), showClock(9400), showClock(3_725_000)]).toEqual(['—', '0:09.4', '1:02:05']);
  });

  it('copies the position on the board and the whole game', async () => {
    const { detail, user } = await start('black first', 1);
    const write = vi.spyOn(navigator.clipboard, 'writeText');
    await user.click(screen.getByRole('button', { name: 'Chép FEN' }));
    expect(write).toHaveBeenLastCalledWith(fenAt(detail, 1));
    await user.click(screen.getByRole('button', { name: 'Chép PGN' }));
    expect(write).toHaveBeenLastCalledWith(detail.pgn);
    await screen.findByText('Đã chép');
  });
});

describe('variations', () => {
  const square = (name: string) => document.querySelector(`[data-square="${name}"]`)!;

  it('has its own cursor and gives the game back unchanged', async () => {
    const { detail, ply, user } = await start('mate', 1);
    await user.click(square('c7')); await user.click(square('c5'));
    const region = screen.getByRole('region', { name: 'Biến thử' });
    expect(shown().get('c5')).toBe('bP');
    await user.type(screen.getByRole('textbox', { name: /Nhập nước/ }), 'Nf3{Enter}');
    expect(within(region).getAllByRole('listitem').map((i) => i.textContent)).toEqual(['c5', 'Nf3']);
    act(() => (document.activeElement as HTMLElement).blur());
    key('ArrowLeft');
    expect(shown().get('g1')).toBe('wN');
    expect(ply()).toBe(1);
    await user.click(screen.getByRole('button', { name: 'Về ván chính' }));
    expect(shown()).toEqual(pieces(fenAt(detail, 1)));
    expect(screen.queryByRole('region', { name: 'Biến thử' })).toBeNull();
  });

  it('follows the game when the same move is played, and refuses illegal ones', async () => {
    const { ply, user } = await start('mate', 1);
    await user.click(square('e7')); await user.click(square('e5'));
    expect(ply()).toBe(2);
    await user.type(screen.getByRole('textbox', { name: /Nhập nước/ }), 'Ke4{Enter}');
    await screen.findByText('Nước này không hợp lệ ở đây.');
    expect(ply()).toBe(2);
    await user.click(square('a7'));  // Black's pawn while White is to move
    expect(square('a7').className).not.toContain('from');
  });

  it('asks for the piece when a pawn promotes', async () => {
    const { user } = await start('promotion', 2);
    await user.click(square('g7')); await user.click(square('g8'));
    await user.click(within(screen.getByRole('dialog', { name: 'Phong cấp thành' })).getByRole('button', { name: 'Xe' }));
    expect(shown().get('g8')).toBe('wR');
  });

  it('cuts a line at the first move that is not legal', () => {
    const line = buildLine(0, golden.mate!.initialFen, ['e2e4', 'e7e5', 'e1e5', 'a2a3'], 'best');
    expect(line.moves.map((m) => m.san)).toEqual(['e4', 'e5']);
  });
});

describe('drawing helpers', () => {
  it('counts captures, en passant included, and promotions as material', () => {
    const passing = golden['en passant']!;
    expect(material(passing.moves, 6, passing.moves[5]!.fenAfter)).toEqual({ captured: { white: ['bP'], black: ['wP'] }, lead: 0 });
    const promoted = golden.promotion!;
    expect(material(promoted.moves, 4, promoted.moves[3]!.fenAfter).lead).toBe(3 - 9);
  });
  it('shows signs from White’s side and never invents a number', () => {
    const value = { kind: 'cp', whiteCp: null, mateWhite: null, terminal: null } as never as Parameters<typeof showEval>[0] & object;
    expect(showEval({ ...value, whiteCp: -120 })).toBe('−1.20');
    expect(showEval({ ...value, whiteCp: 35 })).toBe('+0.35');
    expect(showEval({ ...value, whiteCp: -3 }, 1)).toBe('0.0');
    expect(showEval({ ...value, kind: 'mate', mateWhite: -3 })).toBe('−M3');
    expect(showEval({ ...value, kind: 'terminal', terminal: 'draw' })).toBe('½');
    expect([showEval(null), showEval({ ...value, kind: 'unavailable' })]).toEqual(['—', '—']);
    expect([squares('white')[0], squares('black')[0]]).toEqual(['a8', 'h1']);
  });
});
