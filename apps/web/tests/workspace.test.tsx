import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { dayRange } from '@/features/history/History';
import { describe, expect, it } from 'vitest';
import type { GameCard, GamePage } from '@/api/client';
import { en, vi as vietnamese } from '@/i18n/messages';
import { copy, failure, gamePage, gameRoutes, id, open, playerReply, type Routes, serve } from './helpers';
import { resize } from './setup';

const page = (names: string[], nextCursor: string | null = null, hasOlder = false): GamePage => ({
  items: names.map((name, index): GameCard => ({ ...copy(gamePage.items[0]!), id: `g-${name}-${index}`, white: { name, rating: 1500, result: 'win' }, black: { name: 'Alpha', rating: 1400, result: 'resigned' }, playerColor: 'black', outcome: 'loss', termination: 'resigned' })),
  nextCursor, coverage: { ...copy(playerReply.coverage), hasOlder },
});
const reply = (username: string, offline = false) => ({ ...copy(playerReply), offline, player: { ...copy(playerReply.player), username } });
const name = () => screen.getByRole('textbox', { name: 'USERNAME CHESS.COM' });

describe('entry', () => {
  it('speaks Vietnamese first, remembers English and never asks for a password', async () => {
    serve({});
    const first = open('/');
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Phân tích cờ vua');
    expect(document.querySelector('.entry-brand')!.textContent).toBe('Chốn Chơi Chess');
    expect(document.querySelector('input[type=password]')).toBeNull();
    await first.user.click(screen.getByRole('button', { name: 'Switch to English' }));
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Chess analysis');
    first.unmount();
    open('/');
    expect(screen.getByRole('button', { name: 'Show games' })).toBeTruthy();
    expect(document.documentElement.lang).toBe('en');
  });

  it('checks the name before it asks the server', async () => {
    const server = serve({});
    const { user } = open('/');
    await user.type(name(), 'not a name{Enter}');
    expect((await screen.findByRole('alert')).textContent).toContain('2 đến 30 ký tự');
    expect(name().getAttribute('aria-invalid')).toBe('true');
    expect(server.calls).toEqual([]);
  });

  it('cleans the name, loads once while waiting, and opens the games', async () => {
    let finish: (value: { body: unknown }) => void = () => {};
    const server = serve({ 'POST /players/import': () => new Promise((done) => { finish = done; }), 'GET /players/alpha/games': () => ({ body: page(['Beta']) }) });
    const { user, place } = open('/');
    await user.type(name(), '  Alpha {Enter}');
    const button = screen.getByRole('button', { name: 'Đang tải ván đấu…' });
    expect(button).toHaveProperty('disabled', true);
    await user.click(button);
    finish({ body: reply('alpha') });
    await screen.findByText('Beta');
    expect(place()).toBe('/players/alpha');
    expect(server.calls[0]).toEqual({ key: 'POST /players/import', body: { username: 'alpha' } });
    expect(server.count('POST /players/import')).toBe(1);
  });

  it.each([
    [failure('PLAYER_NOT_FOUND', 404), 'không có người chơi này', false],
    [failure('RATE_LIMITED', 429, { retryAfter: 90 }, true), 'sau 90 giây', true],
    [failure('OFFLINE', 503, {}, true), 'Không kết nối được Chess.com', true],
    [failure('SOMETHING_NEW', 500, {}, true), 'SOMETHING_NEW', true],
  ])('explains %o', async (answer, text, retry) => {
    serve({ 'POST /players/import': () => answer });
    const { user } = open('/');
    await user.type(name(), 'alpha{Enter}');
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain(text);
    expect(!!within(alert).queryByRole('button', { name: 'Thử lại' })).toBe(retry);
  });

  it('keeps recent names until they are cleared', async () => {
    serve({ 'POST /players/import': () => ({ body: reply('alpha') }), 'GET /players/alpha/games': () => ({ body: page([]) }) });
    const { user } = open('/');
    await user.type(name(), 'alpha{Enter}');
    await screen.findByText('Chưa có ván cờ tiêu chuẩn nào đã kết thúc.');
    await user.click(screen.getByRole('link', { name: 'Đổi tài khoản' }));
    expect(screen.getByRole('button', { name: 'alpha' })).toBeTruthy();
    await user.click(screen.getByRole('button', { name: 'Xóa danh sách' }));
    expect(screen.queryByRole('button', { name: 'alpha' })).toBeNull();
    expect(localStorage.getItem('cpl.recent')).toBe('[]');
  });
});

describe('history', () => {
  it('loads more, shows each game once and then offers older months', async () => {
    let older = true;
    const server = serve({
      'GET /players/alpha/games': (_, url) => ({ body: url.searchParams.get('cursor') ? { ...page(['Beta', 'Gamma'], null, older) } : page(['Beta'], 'next', older) }),
      'POST /players/alpha/sync': () => { older = false; return { body: { coverage: playerReply.coverage, added: 0 } }; },
    });
    const { user } = open('/players/alpha');
    await user.click(await screen.findByRole('button', { name: 'Tải thêm ván cũ' }));
    await screen.findByText('Gamma');
    expect(screen.getAllByRole('listitem')).toHaveLength(2);
    await user.click(screen.getByRole('button', { name: 'Tìm ở tháng cũ hơn' }));
    await screen.findByText('Đã hiển thị tất cả ván.');
    expect(server.calls.find((c) => c.key === 'POST /players/alpha/sync')!.body).toEqual({ older: 1 });
  });

  it('imports a player first when the link was opened directly', async () => {
    let known = false;
    const server = serve({
      'GET /players/alpha/games': () => (known ? { body: page(['Beta']) } : failure('PLAYER_NOT_IMPORTED', 404)),
      'POST /players/import': () => { known = true; return { body: reply('alpha') }; },
    });
    open('/players/Alpha');
    await screen.findByText('Beta');
    expect(server.count('POST /players/import')).toBe(1);
  });

  it('shows nothing of the last player after a switch', async () => {
    serve({
      'POST /players/import': (body) => ({ body: reply((body as { username: string }).username) }),
      'GET /players/alpha/games': () => ({ body: page(['OnlyAlphaPlayedThis']) }), 'GET /players/omega/games': () => ({ body: page(['OnlyOmegaPlayedThis']) }),
    });
    const { user, place } = open('/players/alpha?game=gone');
    await screen.findByText('OnlyAlphaPlayedThis');
    await user.click(screen.getByRole('link', { name: 'Đổi tài khoản' }));
    await user.type(name(), 'omega{Enter}');
    await screen.findByText('OnlyOmegaPlayedThis');
    expect(screen.queryByText('OnlyAlphaPlayedThis')).toBeNull();
    expect(place()).toBe('/players/omega');
  });

  it('says so when Chess.com is away and the saved games are shown', async () => {
    serve({ 'POST /players/import': () => ({ body: reply('alpha', true) }), 'GET /players/alpha/games': () => ({ body: page(['Beta']) }) });
    const { user } = open('/');
    await user.type(name(), 'alpha{Enter}');
    await screen.findByText(/Đang hiện các ván đã lưu/);
  });

  it('stops saying so after the next import that works', async () => {
    let away = true;
    serve({ 'POST /players/import': () => ({ body: reply('alpha', away) }), 'GET /players/alpha/games': () => ({ body: page(['Beta']) }) });
    const { user } = open('/');
    await user.type(name(), 'alpha{Enter}');
    await screen.findByText(/Đang hiện các ván đã lưu/);
    away = false;
    await user.click(screen.getByRole('link', { name: 'Đổi tài khoản' }));
    await user.type(name(), 'alpha{Enter}');
    await screen.findByText('Beta');
    expect(screen.queryByText(/Đang hiện các ván đã lưu/)).toBeNull();
  });

  it('does not bring the offline notice back after a refresh that worked', async () => {
    serve({
      'POST /players/import': () => ({ body: reply('alpha', true) }), 'GET /players/alpha/games': () => ({ body: page(['Beta']) }),
      'POST /players/alpha/sync': () => ({ body: { months: [], coverage: playerReply.coverage } }),
    });
    const { user } = open('/');
    await user.type(name(), 'alpha{Enter}');
    await screen.findByText(/Đang hiện các ván đã lưu/);
    await user.click(screen.getByRole('button', { name: 'Tìm ván mới' }));
    await waitFor(() => expect(screen.queryByText(/Đang hiện các ván đã lưu/)).toBeNull());
    const menu = document.querySelector<HTMLElement>('header button')!;
    await user.click(menu); await user.click(menu);
    await screen.findByText('Beta');
    expect(screen.queryByText(/Đang hiện các ván đã lưu/)).toBeNull();
  });

  it('explains a failed load and tries again', async () => {
    let broken = true;
    serve({ 'GET /players/alpha/games': () => (broken ? failure('HTTP_ERROR', 500) : { body: page(['Beta']) }) });
    const { user } = open('/players/alpha');
    broken = false;
    await user.click(await screen.findByRole('button', { name: 'Thử lại' }));
    await screen.findByText('Beta');
  });

  it('says why a card shows a win or a loss in words, not only in colour', async () => {
    serve({ 'GET /players/alpha/games': () => ({ body: page(['Beta']) }) });
    open('/players/alpha');
    const card = (await screen.findByText('Beta')).closest('.card') as HTMLElement;
    for (const text of ['Thua', 'đầu hàng', 'Cầm quân Đen', 'Chưa phân tích']) expect(within(card).getByText(text)).toBeTruthy();
    expect(within(card).getByRole('link', { name: 'Mở ván trên Chess.com' }).getAttribute('rel')).toContain('noopener');
  });
});

describe('data on this computer', () => {
  it('deletes a player only after a confirmation', async () => {
    localStorage.setItem('cpl.recent', '["alpha","omega"]');
    const server = serve({ 'GET /players/alpha/games': () => ({ body: page(['Beta']) }), 'DELETE /players/alpha': () => ({ body: { deleted: 1 } }) });
    const { user, place } = open('/players/alpha');
    expect((await screen.findByText('Xuất tất cả dữ liệu (JSON)')).getAttribute('href')).toBe('/api/v1/export');
    await user.click(screen.getByText('Xóa dữ liệu của alpha'));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Hủy' }));
    expect(server.count('DELETE /players/alpha')).toBe(0);
    await user.click(screen.getByText('Xóa dữ liệu của alpha'));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Xóa' }));
    await waitFor(() => expect(place()).toBe('/'));
    expect(server.count('DELETE /players/alpha')).toBe(1);
    expect(screen.queryByRole('button', { name: 'alpha' })).toBeNull();
    expect(screen.getByRole('button', { name: 'omega' })).toBeTruthy();
  });

  it('deletes the open imported game', async () => {
    let gone = false;
    serve({ ...gameRoutes(), 'GET /games/imported': () => ({ body: { ...gamePage, items: gone ? [] : [gamePage.items[0]], nextCursor: null, coverage: null } }), [`DELETE /games/${id}`]: () => { gone = true; return { body: { deleted: 1 } }; } });
    const { user, place } = open(`/study?game=${id}`);
    await user.click(await screen.findByText('Xóa ván đang mở'));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Xóa' }));
    await screen.findByText('Chưa có ván nào được nhập.');
    expect(place()).toBe('/study');
  });
});

describe('PGN import', () => {
  it('opens the imported game', async () => {
    const server = serve({ ...gameRoutes(), 'POST /games/import-pgn': () => ({ body: { id, created: true } }) });
    const { user, place } = open('/');
    await user.click(screen.getByRole('button', { name: 'Nhập một ván PGN' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'Nội dung PGN' }), { target: { value: '1. e4 1-0' } });
    await user.click(screen.getByRole('button', { name: 'Nhập ván' }));
    await screen.findByRole('group', { name: /Bàn cờ/ });
    expect(place()).toContain(`game=${id}`);
    expect(server.calls[0]!.body).toEqual({ pgn: '1. e4 1-0' });
  });

  it('keeps the text when it is refused and says why', async () => {
    const server = serve({ 'POST /games/import-pgn': () => failure('PGN_ILLEGAL_MOVE', 422) });
    const { user } = open('/');
    await user.click(screen.getByRole('button', { name: 'Nhập một ván PGN' }));
    await user.click(screen.getByRole('button', { name: 'Nhập ván' }));
    expect((await screen.findByRole('alert')).textContent).toContain('Hãy dán nội dung PGN');
    expect(server.calls).toEqual([]);
    const box = screen.getByRole('textbox', { name: 'Nội dung PGN' }) as HTMLTextAreaElement;
    fireEvent.change(box, { target: { value: '1. e5 1-0' } });
    await user.click(screen.getByRole('button', { name: 'Nhập ván' }));
    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('nước đi không hợp lệ'));
    expect(box.value).toBe('1. e5 1-0');
  });
});

describe('shell', () => {
  const routes = (): Routes => ({ ...gameRoutes() });
  it('hides the list on request and remembers it', async () => {
    serve(routes());
    const first = open('/study');
    await screen.findByText('Alpha – Beta');
    await first.user.click(screen.getByRole('button', { name: 'Ẩn hoặc hiện lịch sử ván đấu' }));
    expect(screen.queryByText('Alpha – Beta')).toBeNull();
    first.unmount();
    open('/study');
    expect(screen.queryByRole('complementary', { name: 'Lịch sử ván đấu' })).toBeNull();
  });

  it('uses a dialog on a phone, which closes after a choice', async () => {
    resize(375);
    serve(routes());
    const { user, place } = open('/study');
    expect(screen.queryByText('Alpha – Beta')).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Lịch sử ván đấu' }));
    await user.click(within(screen.getByRole('dialog', { name: 'Lịch sử ván đấu' })).getByText('Alpha – Beta'));
    await screen.findByRole('group', { name: /Bàn cờ/ });
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(place()).toBe(`/study?game=${id}&ply=0`);
  });

  it('remembers the theme', async () => {
    serve(routes());
    const { user } = open('/study');
    await user.click(screen.getByRole('button', { name: 'Đổi giao diện sáng/tối' }));
    expect(document.documentElement.dataset.theme).toBe('dark');
    expect(localStorage.getItem('cpl.theme')).toBe('"dark"');
  });

  it('explains a game that does not exist', async () => {
    serve({ ...routes(), 'GET /games/nope': () => failure('GAME_NOT_FOUND', 404) });
    open('/study?game=nope');
    expect((await screen.findByRole('alert')).textContent).toContain('Ván này không có trên máy');
  });

  it('survives a browser without storage', () => {
    serve({});
    const broken = () => { throw new Error('denied'); };
    const original = Object.getOwnPropertyDescriptor(window, 'localStorage')!;
    Object.defineProperty(window, 'localStorage', { configurable: true, value: { getItem: broken, setItem: broken, clear() {} } });
    try { open('/'); expect(screen.getByRole('heading', { level: 1 })).toBeTruthy(); } finally { Object.defineProperty(window, 'localStorage', original); }
  });

  it('has every text in both languages with the same placeholders', () => {
    const marks = (text: string) => [...text.matchAll(/\{\w+\}/g)].map((m) => m[0]).sort();
    for (const [key, text] of Object.entries(vietnamese)) {
      expect(en[key as keyof typeof en], key).toBeTruthy();
      expect(marks(en[key as keyof typeof en]), key).toEqual(marks(text));
    }
    expect(Object.keys(en).sort()).toEqual(Object.keys(vietnamese).sort());
  });
});

describe('sidebar', () => {
  it('switches the single sidebar and restores the selected player day', async () => {
    serve({ 'GET /players/alpha/games': () => ({ body: page(['Beta']) }),
      'GET /games/imported': () => ({ body: { items: [], nextCursor: null, coverage: null } }) });
    const { user } = open('/players/alpha');
    await screen.findByText('Beta');
    fireEvent.change(screen.getByLabelText('Ngày xem lại'), { target: { value: '2026-12-10' } });
    await user.click(screen.getByRole('button', { name: 'PGN đã nhập' }));
    await screen.findByText('Chưa có ván nào được nhập.');
    expect(screen.queryByText('Beta')).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Lịch sử người chơi' }));
    await screen.findByText('Beta');
    expect(screen.getByLabelText('Ngày xem lại')).toHaveProperty('value', '2026-12-10');
  });

  it('opens a sidebar import in the PGN list, outside the player profile', async () => {
    serve({ ...gameRoutes(), 'GET /players/alpha/games': () => ({ body: page(['PlayerListOpponent']) }),
      'POST /games/import-pgn': () => ({ body: { id, created: true } }) });
    const { user, place } = open('/players/alpha');
    await screen.findByText('PlayerListOpponent');
    expect(screen.queryByRole('button', { name: 'Nhập một ván PGN' })).toBeNull();
    expect(screen.queryByRole('textbox', { name: 'USERNAME CHESS.COM' })).toBeNull();
    await user.click(screen.getByRole('button', { name: 'PGN đã nhập' }));
    await user.click(await screen.findByRole('button', { name: 'Nhập một ván PGN' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'Nội dung PGN' }), { target: { value: '1. e4 1-0' } });
    await user.click(screen.getByRole('button', { name: 'Nhập ván' }));
    await screen.findByRole('group', { name: /Bàn cờ/ });
    expect(place()).toBe('/study?game=' + id + '&ply=0');
    expect(screen.getByRole('button', { name: 'PGN đã nhập' }).getAttribute('aria-pressed')).toBe('true');
    expect(screen.queryByText('PlayerListOpponent')).toBeNull();
  });

  it('asks for one local day, also when the clocks change, and not for half a date', async () => {
    const zone = process.env.TZ;
    try {
      process.env.TZ = 'Australia/Melbourne';
      const hours = (day: string) => { const range = dayRange(day)!; return (range.end - range.start) / 3600; };
      expect([hours('2026-04-05'), hours('2026-10-04'), hours('2028-02-29'), hours('2026-12-31')]).toEqual([25, 23, 24, 24]);
      expect(dayRange('2026-12-10')!.start).toBe(Date.UTC(2026, 11, 9, 13) / 1000);
    } finally {
      if (zone === undefined) delete process.env.TZ; else process.env.TZ = zone;
    }
    expect(['', '0002-12-10', '0202-12-10', 'x', '1969-12-31'].map(dayRange)).toEqual([undefined, undefined, undefined, undefined, undefined]);
    const asked: (string | null)[] = [];
    serve({ 'GET /players/alpha/games': (_, url) => { asked.push(url.searchParams.get('start')); return { body: page(url.searchParams.get('start') ? [] : ['Beta']) }; } });
    const { user } = open('/players/alpha');
    await screen.findByText('Beta');
    fireEvent.change(screen.getByLabelText('Ngày xem lại'), { target: { value: '0002-12-10' } });
    fireEvent.change(screen.getByLabelText('Ngày xem lại'), { target: { value: '2026-12-10' } });
    await screen.findByText('Không có ván nào trong ngày này.');
    expect(asked).toEqual([null, String(dayRange('2026-12-10')!.start)]);
    await user.click(screen.getByRole('button', { name: 'Tất cả các ngày' }));
    await screen.findByText('Beta');
  });

  it('says that a day could not be loaded, and never that it has no games', async () => {
    serve({ 'GET /players/alpha/games': (_, url) => (url.searchParams.get('start') ? failure('OFFLINE', 503, {}, true) : { body: page(['Beta']) }) });
    open('/players/alpha');
    await screen.findByText('Beta');
    fireEvent.change(screen.getByLabelText('Ngày xem lại'), { target: { value: '2026-12-10' } });
    await screen.findByText(/Không kết nối được Chess.com/);
    expect(screen.queryByText('Không có ván nào trong ngày này.')).toBeNull();
  });

  it('shows an imported game on a phone and not the list above it', async () => {
    resize(375);
    serve({ ...gameRoutes(), 'GET /players/alpha/games': () => ({ body: page(['Beta']) }), 'POST /games/import-pgn': () => ({ body: { id, created: true } }) });
    const { user } = open('/players/alpha');
    await user.click(await screen.findByRole('button', { name: 'Ẩn hoặc hiện lịch sử ván đấu' }));
    await user.click(await screen.findByRole('button', { name: 'PGN đã nhập' }));
    await user.click(await screen.findByRole('button', { name: 'Nhập một ván PGN' }));  // the list is still open after the switch
    fireEvent.change(screen.getByRole('textbox', { name: 'Nội dung PGN' }), { target: { value: '1. e4 1-0' } });
    await user.click(screen.getByRole('button', { name: 'Nhập ván' }));
    await screen.findByRole('group', { name: /Bàn cờ/ });
    expect(document.querySelector('dialog[open]')).toBeNull();
  });

  it('forgets the last player with the player and with the list of names', async () => {
    serve({ 'GET /players/alpha/games': () => ({ body: page(['Beta']) }), 'DELETE /players/alpha': () => ({ body: { deleted: 1 } }), 'GET /games/imported': () => ({ body: { items: [], nextCursor: null, coverage: null } }) });
    const { user, place } = open('/players/alpha');
    await screen.findByText('Beta');
    await waitFor(() => expect(localStorage.getItem('cpl.lastHistoryPlayer')).toBe('"alpha"'));
    await user.click(screen.getByText('Dữ liệu trên máy này'));
    await user.click(screen.getByRole('button', { name: /alpha/ }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Xóa' }));
    await waitFor(() => expect(place()).toBe('/'));
    expect(localStorage.getItem('cpl.lastHistoryPlayer')).toBe('""');
  });
});
