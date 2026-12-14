import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { GameCard, GamePage } from '@/api/client';
import { daysOf, parse, query, toText } from '@/features/history/filters';
import { addDays, addMonths, dayIn, isDay, weekday, zoneOf, zones } from '@/lib/dates';
import { copy, failure, gameDetail, gamePage, gameRoutes, id, open, playerReply, type Routes, serve } from './helpers';

const DONE = { complete: true, notLoaded: 0, failed: 0, stale: 0 };
const MISSING = { complete: false, notLoaded: 1, failed: 0, stale: 0 };
const card = (name: string, endTime: string, change: Partial<GameCard> = {}): GameCard => ({ ...copy(gamePage.items[0]!), id: 'g-' + name, white: { name, rating: 1500, result: 'win' }, black: { name: 'Alpha', rating: 1400, result: 'resigned' }, playerColor: 'black', outcome: 'loss', endTime, ...change });
const list = (items: GameCard[], change: Partial<GamePage> = {}): GamePage => ({ items, nextCursor: null, coverage: copy(playerReply.coverage), totals: { total: items.length, wins: 0, draws: 0, losses: items.length }, period: DONE, ...change });
const month = (name: string, counts: Record<number, number> = {}, change = {}, known = true) => ({ month: name, oldestMonth: '2026-10', coverage: known ? DONE : MISSING, ...change,
  days: Array.from({ length: Number(addDays(addMonths(name, 1) + '-01', -1).slice(8)) }, (_, n) => ({ date: `${name}-${String(n + 1).padStart(2, '0')}`, count: counts[n + 1] ?? 0, known, future: `${name}-${String(n + 1).padStart(2, '0')}` > '2026-12-11' })) });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-11T05:00:00Z') });
  localStorage.setItem('cpl.timezone', '"Asia/Ho_Chi_Minh"');
});
afterEach(() => localStorage.clear());

/** A player with games. Every request for games is kept, so that a test can see what was asked. */
function player(routes: Routes = {}) {
  const asked: URLSearchParams[] = [];
  const server = serve({
    'GET /players/alpha/games': (_, url) => { asked.push(url.searchParams); return { body: list([card('Rita', '2026-12-10T10:00:00Z')]) }; },
    'GET /players/alpha/calendar': (_, url) => ({ body: month(url.searchParams.get('month')!, { 9: 3, 10: 1 }) }),
    ...routes,
  });
  return { ...server, asked, last: () => Object.fromEntries([...asked.at(-1)!].filter(([key]) => key !== 'limit')) };
}
const choose = (name: string) => screen.getByRole('combobox', { name });
const day = (name: RegExp) => screen.getByRole('button', { name });

describe('days', () => {
  it('knows months, leap days and Mondays without a clock', () => {
    expect([addDays('2028-02-28', 1), addDays('2026-02-28', 1), addDays('2026-01-01', -1), addDays('2026-04-05', 1)]).toEqual(['2028-02-29', '2026-03-01', '2025-12-31', '2026-04-06']);
    expect([addMonths('2026-12', 1), addMonths('2026-01', -1), addMonths('2026-03', -14)]).toEqual(['2027-01', '2025-12', '2025-01']);
    expect([weekday('2026-12-07'), weekday('2026-12-13')]).toEqual([0, 6]);
    expect(['2026-02-29', '0202-12-10', '2026-13-01', '', null, '2026-1-1', '2028-02-29'].map(isDay)).toEqual([false, false, false, false, false, false, true]);
  });

  it('finds the day of a moment in the chosen zone, also around midnight and when the clocks change', () => {
    expect(dayIn('Asia/Ho_Chi_Minh', '2025-12-31T16:59:59Z')).toBe('2025-12-31');
    expect(dayIn('Asia/Ho_Chi_Minh', '2025-12-31T17:00:00Z')).toBe('2026-01-01');
    expect([dayIn('Australia/Melbourne', '2026-04-05T13:30:00Z'), dayIn('Australia/Melbourne', '2026-10-04T13:30:00Z')]).toEqual(['2026-04-05', '2026-10-05']);
    expect(zoneOf('Mars/Olympus')).toBe(zoneOf(''));
    expect(zones().slice(0, 2)).toEqual(['Asia/Ho_Chi_Minh', 'Australia/Melbourne']);
    expect(new Set(zones()).size).toBe(zones().length);
  });

  it('turns quick periods into inclusive days', () => {
    const of = (when: string) => daysOf(parse(new URLSearchParams({ when })), '2026-03-01');
    expect([of('today'), of('yesterday'), of('7d'), of('30d'), of('month')]).toEqual([{ from: '2026-03-01', to: '2026-03-01' }, { from: '2026-02-28', to: '2026-02-28' }, { from: '2026-02-23', to: '2026-03-01' }, { from: '2026-01-31', to: '2026-03-01' }, { from: '2026-03-01', to: '2026-03-01' }]);
    expect(daysOf({}, '2026-03-01')).toBeNull();
  });

  it('takes only known filters from an address', () => {
    expect(parse(new URLSearchParams('when=x&side=red&timeClass=bullet&from=2026-02-30&to=2026-03-01&opponent=%20Bo%20&sort=newest&game=1'))).toEqual({ timeClass: 'bullet', opponent: 'Bo' });
    expect(parse(new URLSearchParams('from=2026-03-02&to=2026-03-01'))).toEqual({});
    expect(toText({ side: 'white', from: undefined })).toBe('side=white');
    expect(query({ when: 'today', side: 'white' }, 'UTC', { from: 'a', to: 'b' })).toBe('side=white&from=a&to=b&tz=UTC');
  });
});

describe('filters', () => {
  it('offers the time classes next to the refresh button', async () => {
    const server = player();
    const { user, place } = open('/players/alpha');
    await screen.findByText('Rita');
    const box = choose('Loại cờ');
    expect(within(box).getAllByRole('option').map((option) => option.textContent)).toEqual(['Tất cả', 'Bullet', 'Blitz', 'Rapid', 'Daily']);
    expect(box.previousElementSibling).toBe(screen.getByRole('button', { name: 'Tìm ván mới' }));
    expect(server.last()).toEqual({ tz: 'Asia/Ho_Chi_Minh' });
    await user.selectOptions(box, 'Rapid');
    await waitFor(() => expect(server.last()).toEqual({ timeClass: 'rapid', tz: 'Asia/Ho_Chi_Minh' }));
    expect(place()).toBe('/players/alpha?timeClass=rapid');
    await user.selectOptions(box, 'Tất cả');
    expect(place()).toBe('/players/alpha');
  });

  it('combines every filter, keeps them in the address and per player, and resets them together', async () => {
    const server = player({ 'GET /players/beta/games': () => ({ body: list([]) }) });
    const first = open('/players/alpha');
    const { user } = first;
    await screen.findByText('Rita');
    await user.selectOptions(choose('Khoảng thời gian'), '7 ngày qua');
    await user.click(screen.getByRole('button', { name: 'Bộ lọc' }));
    await user.selectOptions(choose('Kết quả'), 'Thua');
    await user.selectOptions(choose('Cầm quân'), 'Đen');
    await user.selectOptions(choose('Phân tích'), 'Chưa phân tích');
    await user.selectOptions(choose('Sắp xếp'), 'Cũ nhất trước');
    await user.type(screen.getByRole('searchbox', { name: 'Tên đối thủ' }), 'be');
    const all = { from: '2026-12-05', to: '2026-12-11', outcome: 'loss', side: 'black', review: 'unreviewed', sort: 'oldest', opponent: 'be', tz: 'Asia/Ho_Chi_Minh' };
    await waitFor(() => expect(server.last()).toEqual(all));
    expect(first.place()).toBe('/players/alpha?when=7d&outcome=loss&side=black&review=unreviewed&sort=oldest&opponent=be');
    first.unmount();
    const second = open('/players/alpha');
    await waitFor(() => expect(second.place()).toContain('opponent=be'));
    await screen.findByText('Rita');
    expect(server.last()).toEqual(all);
    await second.user.click(screen.getByRole('button', { name: 'Đặt lại bộ lọc' }));
    expect(second.place()).toBe('/players/alpha');
    await waitFor(() => expect(server.last()).toEqual({ tz: 'Asia/Ho_Chi_Minh' }));
    second.unmount();
    expect(open('/players/alpha').place()).toBe('/players/alpha');
  });

  it('prefers the filters of a link to the stored ones', async () => {
    localStorage.setItem('cpl.filters.alpha', '"side=black"');
    const server = player();
    open('/players/alpha?from=2026-12-01&to=2026-12-02&side=white');
    await screen.findByText('Rita');
    expect(server.asked.map(String)).toEqual(['limit=30&side=white&from=2026-12-01&to=2026-12-02&tz=Asia%2FHo_Chi_Minh']);
    expect(choose('Khoảng thời gian')).toHaveProperty('selectedOptions.0.textContent', '1/12/2026 – 2/12/2026');
  });

  it('uses the chosen time zone for questions, headings and times', async () => {
    const server = player({ 'GET /players/alpha/games': (_, url) => { server.asked.push(url.searchParams); return { body: list([card('Late', '2026-12-10T17:30:00Z'), card('Early', '2026-12-10T16:30:00Z')]) }; } });
    const { user } = open('/players/alpha');
    await screen.findByText('Late');
    expect(screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent)).toEqual(['Thứ Sáu, 11/12/20261 ván', 'Thứ Năm, 10/12/20261 ván']);
    await user.click(screen.getByRole('button', { name: 'Bộ lọc' }));
    await user.selectOptions(choose('Múi giờ'), 'UTC');
    await waitFor(() => expect(server.last()).toEqual({ tz: 'UTC' }));
    expect(screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent)).toEqual(['Thứ Năm, 10/12/20262 ván']);
    expect(localStorage.getItem('cpl.timezone')).toBe('"UTC"');
  });

  it('says when the open game is outside the filters, and leaves it open', async () => {
    const server = player({ ...gameRoutes(), [`GET /players/alpha/games/${id}/match`]: (_, url) => ({ body: { matches: url.searchParams.get('side') !== 'white' } }) });
    const { user, place } = open(`/players/alpha?game=${id}&ply=3`);
    await screen.findByRole('group', { name: /Bàn cờ/ });
    await screen.findByText('Rita');
    expect(server.count(`GET /players/alpha/games/${id}/match`)).toBe(0);  // without a filter there is nothing to ask
    await user.click(screen.getByRole('button', { name: 'Bộ lọc' }));
    await user.selectOptions(choose('Cầm quân'), 'Trắng');
    await screen.findByText('Ván đang mở không nằm trong bộ lọc hiện tại.');
    expect(place()).toBe(`/players/alpha?game=${id}&ply=3&side=white`);
    expect(screen.getByRole('group', { name: /Bàn cờ/ })).toBeTruthy();
    expect(server.count(`GET /games/${id}`)).toBe(1);
    await user.click(screen.getByRole('button', { name: 'Bỏ lọc' }));
    expect(place()).toBe(`/players/alpha?game=${id}&ply=3`);
    expect(screen.queryByText('Ván đang mở không nằm trong bộ lọc hiện tại.')).toBeNull();
  });
});

describe('totals', () => {
  it('calls a number complete only when every month is there', async () => {
    let period = MISSING;
    player({ 'GET /players/alpha/games': () => ({ body: list([card('Rita', '2026-12-10T10:00:00Z')], { period, totals: { total: 12, wins: 5, draws: 3, losses: 4 } }) }) });
    const first = open('/players/alpha');
    expect((await screen.findByText(/đã tải, có thể còn thiếu/)).parentElement!.textContent).toBe('12 ván đã tải, có thể còn thiếu · 5 thắng · 3 hòa · 4 thua');
    first.unmount();
    period = DONE;
    open('/players/alpha');
    expect((await screen.findByText('12 ván')).parentElement!.textContent).toBe('12 ván · 5 thắng · 3 hòa · 4 thua');
  });

  it('downloads what a period misses, once, and never calls it empty before', async () => {
    let finish: (value: { body: unknown }) => void = () => {}, covered = false;
    const server = player({
      'GET /players/alpha/games': (_, url) => ({ body: url.searchParams.has('from') ? list(covered ? [card('Found', '2026-10-05T10:00:00Z')] : [], { period: covered ? DONE : MISSING }) : list([card('Rita', '2026-12-10T10:00:00Z')]) }),
      'POST /players/alpha/cover': () => new Promise((done) => { finish = done; }),
    });
    open('/players/alpha?from=2026-10-05&to=2026-10-05');
    await screen.findByText('Đang tải các tháng còn thiếu…');
    expect(screen.queryByText(/Không có ván nào|Chưa thấy ván nào/)).toBeNull();
    covered = true;
    finish({ body: { loaded: 1, remaining: 0 } });
    await screen.findByText('Found');
    expect(server.calls.filter((call) => call.key.startsWith('POST'))).toEqual([{ key: 'POST /players/alpha/cover', body: { from: '2026-10-05', to: '2026-10-05', tz: 'Asia/Ho_Chi_Minh' } }]);
    expect(screen.queryByText('Đang tải các tháng còn thiếu…')).toBeNull();
  });

  it('reports a failed download, offers another try and never shows a false zero', async () => {
    let works = false;
    const server = player({
      'GET /players/alpha/games': () => ({ body: list([], { period: works ? DONE : { ...MISSING, notLoaded: 0, failed: 1 } }) }),
      'POST /players/alpha/cover': () => (works ? { body: { loaded: 1, remaining: 0 } } : failure('RATE_LIMITED', 429, { retryAfter: 90 }, true)),
    });
    const { user } = open('/players/alpha?when=today');
    await screen.findByText(/sau 90 giây/);
    await screen.findByText(/Dữ liệu chưa đầy đủ/);
    expect(screen.queryByText('Không có ván nào khớp.')).toBeNull();
    expect(screen.queryByText('0 ván')).toBeNull();
    expect(server.count('POST /players/alpha/cover')).toBe(1);  // a failure waits for the user
    works = true;
    await user.click(screen.getByRole('button', { name: 'Thử lại' }));
    await screen.findByText('Không có ván nào khớp.');
    expect(screen.getByText('0 ván')).toBeTruthy();
  });

  it('opens a linked game once the download of its period brings it', async () => {
    let arrived = false;
    player({
      'GET /players/alpha/games': () => ({ body: list(arrived ? [card('Rita', '2026-10-05T10:00:00Z', { id })] : [], { period: arrived ? DONE : MISSING }) }),
      'POST /players/alpha/cover': () => { arrived = true; return { body: { loaded: 1, remaining: 0 } }; },
      ...gameRoutes(),
      [`GET /games/${id}`]: () => (arrived ? { body: copy(gameDetail) } : failure('GAME_NOT_FOUND', 404)),
    });
    open(`/players/alpha?from=2026-10-05&to=2026-10-05&game=${id}`);
    await waitFor(() => expect(arrived).toBe(true));
    await waitFor(() => expect(screen.queryByText(/Ván này không có trên máy/)).toBeNull());
    expect(screen.queryAllByRole('alert').map((a) => a.textContent).join()).not.toContain('Ván này không có trên máy');
  });

  it('continues a long period only when it is told to', async () => {
    let left = 24;
    const server = player({
      'GET /players/alpha/games': () => ({ body: list([card('Rita', '2026-12-10T10:00:00Z')], { period: left ? MISSING : DONE }) }),
      'POST /players/alpha/cover': () => { left -= 12; return { body: { loaded: 12, remaining: left } }; },
    });
    const { user } = open('/players/alpha?from=2024-01-01&to=2026-12-11');
    await user.click(await screen.findByRole('button', { name: 'Tải tiếp, còn 12 tháng' }));
    await waitFor(() => expect(screen.queryByRole('button', { name: /Tải tiếp/ })).toBeNull());
    expect(server.count('POST /players/alpha/cover')).toBe(2);
  });
});

describe('calendar', () => {
  const show = async (routes: Routes = {}, path = '/players/alpha') => {
    const server = player(routes);
    const view = open(path);
    await screen.findByText('Rita');
    await view.user.click(screen.getByRole('button', { name: 'Lịch' }));
    await screen.findByRole('grid');
    return { ...view, server };
  };

  it('shows the games of each day, begins on Monday and blocks the future', async () => {
    const { user, place, server } = await show();
    await screen.findByRole('button', { name: / 9 tháng 12, 2026, 3 ván/ });
    expect(screen.getByRole('heading', { name: /tháng 12.*2026/i })).toBeTruthy();
    expect(screen.getAllByRole('columnheader').map((head) => head.getAttribute('abbr'))).toEqual(['Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy', 'Chủ Nhật']);
    expect(within(screen.getAllByRole('row')[1]!).getAllByRole('gridcell').map((cell) => cell.textContent)).toEqual(['', '1·', '2·', '3·', '4·', '5·', '6·']);
    expect(day(/ 12 tháng 12, 2026/)).toHaveProperty('disabled', true);
    expect(day(/ 11 tháng 12, 2026/).getAttribute('aria-current')).toBe('date');
    expect(screen.getByRole('button', { name: 'Tháng sau' })).toHaveProperty('disabled', true);
    await user.click(day(/ 9 tháng 12, 2026, 3 ván/));
    expect(place()).toBe('/players/alpha?from=2026-12-09&to=2026-12-09');
    await waitFor(() => expect(server.last()).toMatchObject({ from: '2026-12-09', to: '2026-12-09' }));
    expect(day(/ 9 tháng 12, 2026/).closest('td')!.getAttribute('aria-selected')).toBe('true');
    await user.click(screen.getByRole('button', { name: 'Tất cả các ngày' }));
    expect(place()).toBe('/players/alpha');
  });

  it('counts with the same filters as the list, without its days', async () => {
    const asked: string[] = [];
    await show({ 'GET /players/alpha/calendar': (_, url) => { asked.push(url.search); return { body: month(url.searchParams.get('month')!) }; } }, '/players/alpha?when=today&side=black');
    expect(asked).toEqual(['?month=2026-12&side=black&tz=Asia%2FHo_Chi_Minh']);
  });

  it('leaves the order of the list out, because the calendar refuses what it does not know', async () => {
    const asked: string[] = [];
    await show({ 'GET /players/alpha/calendar': (_, url) => {
      asked.push(url.search);
      return url.searchParams.has('sort') ? failure('INVALID_REQUEST', 422) : { body: month(url.searchParams.get('month')!, { 9: 3 }) };
    } }, '/players/alpha?sort=oldest');
    await screen.findByRole('button', { name: / 9 tháng 12, 2026, 3 ván/ });
    expect(asked).toEqual(['?month=2026-12&tz=Asia%2FHo_Chi_Minh']);
  });

  it('marks days that nobody asked about, loads their month, and stops at the oldest one', async () => {
    const known = new Set(['2026-12', '2026-11']);
    const { user, server } = await show({
      'GET /players/alpha/calendar': (_, url) => ({ body: month(url.searchParams.get('month')!, {}, {}, known.has(url.searchParams.get('month')!)) }),
      'POST /players/alpha/cover': () => failure('OFFLINE', 503, {}, true),
    });
    await user.click(screen.getByRole('button', { name: 'Tháng trước' }));
    await screen.findByRole('button', { name: / 5 tháng 11, 2026, 0 ván/ });
    expect(server.count('POST /players/alpha/cover')).toBe(0);
    await user.click(screen.getByRole('button', { name: 'Tháng trước' }));
    await screen.findByText(/Không kết nối được Chess.com/);
    expect(day(/ 5 tháng 10, 2026, chưa tải/)).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Tháng trước' })).toHaveProperty('disabled', true);
    expect(server.calls.filter((call) => call.key.startsWith('POST')).map((call) => call.body)).toEqual([{ from: '2026-10-01', to: '2026-10-31', tz: 'Asia/Ho_Chi_Minh' }]);
  });

  it('works with the keyboard alone and leaves the board where it is', async () => {
    const { user, place } = await show({ ...gameRoutes(), [`GET /players/alpha/games/${id}/match`]: () => ({ body: { matches: true } }) }, `/players/alpha?game=${id}&ply=2`);
    expect(screen.getAllByRole('gridcell').flatMap((cell) => [...cell.querySelectorAll('button')]).filter((button) => button.tabIndex === 0)).toHaveLength(1);
    day(/ 11 tháng 12, 2026/).focus();
    await user.keyboard('{ArrowLeft}{ArrowUp}');
    expect(document.activeElement).toBe(day(/ 3 tháng 12, 2026/));
    await user.keyboard('{Home}');
    expect(document.activeElement).toBe(day(/ 30 tháng 11, 2026/));
    await user.keyboard('{PageDown}{End}{ArrowDown}{ArrowDown}');  // the last step would be in the future
    expect(document.activeElement).toBe(day(/ 6 tháng 12, 2026/));
    await user.keyboard('{Enter}');
    expect(place()).toBe(`/players/alpha?game=${id}&ply=2&from=2026-12-06&to=2026-12-06`);
    expect(document.activeElement).toBe(day(/ 6 tháng 12, 2026/));  // the list loads, the calendar stays
  });

  it('applies a range only when it is valid and asked for', async () => {
    const { user, place } = await show();
    const set = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
    set('Từ ngày', '2026-12-05');
    set('Đến ngày', '2026-12-01');
    expect(place()).toBe('/players/alpha');
    await user.click(screen.getByRole('button', { name: 'Áp dụng' }));
    expect(screen.getByRole('alert').textContent).toContain('hai ngày hợp lệ');
    await user.click(screen.getByRole('button', { name: 'Hủy' }));
    expect(screen.getByLabelText('Từ ngày')).toHaveProperty('value', '');
    set('Từ ngày', '2026-12-01');
    set('Đến ngày', '2026-12-05');
    await user.click(screen.getByRole('button', { name: 'Áp dụng' }));
    expect(place()).toBe('/players/alpha?from=2026-12-01&to=2026-12-05');
    expect(screen.getAllByRole('gridcell', { selected: true })).toHaveLength(5);
    set('Từ ngày', '2026-10-30');
    set('Đến ngày', '2026-11-03');
    await user.click(screen.getByRole('button', { name: 'Áp dụng' }));
    expect(screen.getByRole('heading', { name: /tháng 11.*2026/i })).toBeTruthy();  // the calendar follows
    expect(screen.getAllByRole('gridcell', { selected: true })).toHaveLength(3);
  });

  it('keeps one day of the shown month reachable with Tab when a range covers two months', async () => {
    const { user } = await show();
    const set = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
    const reachable = () => screen.getAllByRole('gridcell').flatMap((cell) => [...cell.querySelectorAll('button')]).filter((button) => button.tabIndex === 0);
    await user.click(screen.getByRole('button', { name: 'Tháng trước' }));
    await screen.findByRole('heading', { name: /tháng 11.*2026/i });
    set('Từ ngày', '2026-11-15');
    set('Đến ngày', '2026-12-05');
    await user.click(screen.getByRole('button', { name: 'Áp dụng' }));
    expect(screen.getByRole('heading', { name: /tháng 11.*2026/i })).toBeTruthy();
    expect(reachable().map((button) => button.dataset.day)).toEqual(['2026-11-15']);
  });

  it('speaks English too', async () => {
    localStorage.setItem('cpl.lang', '"en"');
    player();
    const { user } = open('/players/alpha');
    await screen.findByText('Rita');
    await user.click(screen.getByRole('button', { name: 'Calendar' }));
    await screen.findByRole('button', { name: /Wednesday, December 9, 2026, 3 games/ });
  });
});
