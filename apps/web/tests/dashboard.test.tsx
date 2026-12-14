import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { ToolRun } from '@/api/client';
import { copy, gamePage, open, playerReply, serve } from './helpers';

const interval = (mean: number, low: number | null, high: number | null, n: number) => ({ mean, low, high, n });
const share = (value: number, low: number, high: number, hits: number, n: number) => ({ share: value, low, high, hits, n });
const reply = (tool: string, status: ToolRun['status'], data: object, more: object = {}): { body: ToolRun } => ({ body: {
  id: `run-${tool}`, toolId: tool, toolVersion: '1', gameId: null, reviewId: null, ply: null, settings: {}, status, errorCode: status === 'unavailable' ? 'TOO_FEW_GAMES' : null,
  createdAt: '2026-12-13T08:00:00Z', finishedAt: '2026-12-13T08:00:00Z', seconds: 0.1, cacheHit: false,
  result: { metrics: [], data, coverage: { games: 3 }, warnings: [], reason: null, evidence: [], ...more } as unknown as ToolRun['result'] } });

const TRENDS = {
  games: [{ gameId: 'g2', endTime: 1767300000, accuracy: 70, outcome: 'win' }, { gameId: 'g1', endTime: 1767200000, accuracy: 60.25, outcome: 'loss' }],
  accuracy: interval(65.1, 60.2, 70.0, 2), acpl: interval(48.4, null, null, 2), errorsPerGame: interval(3, null, null, 2),
  phases: { opening: interval(80, null, null, 2), middlegame: interval(55.5, null, null, 2), endgame: null },
  openings: [{ family: 'Italian Game', games: 2, score: 0.5, accuracy: 65.1 }],
  selection: { reviewed: { win: 1, draw: 0, loss: 1 }, all: { win: 20, draw: 2, loss: 18 }, stored: 40 },
  motifs: { games: 1, played: { pin: 1 }, missed: { fork: 2, 'hanging-piece': 1 } },
};
const STYLE = {
  moves: { checks: interval(10.04, 8.1, 12, 40), captures: interval(24.8, 21.9, 27.7, 40), pawns: interval(33, 30, 36, 40), flank: interval(2.3, 1.8, 2.8, 40),
           enPrise: share(0.86, 0.72, 0.93, 34, 40), castled: share(0.52, 0.38, 0.67, 21, 40), castleMove: interval(11.4, 10.2, 12.7, 21), long: share(0.41, 0.23, 0.61, 9, 21),
           opposite: share(0.32, 0.16, 0.53, 7, 21), queensEarly: share(0.26, 0.15, 0.41, 10, 40), endgame: share(0.36, 0.23, 0.51, 14, 40), length: interval(32.6, 27.5, 37.8, 40),
           openings: { families: 22, top: [{ family: "Queen's Pawn Game", games: 6 }] } },
  quality: null, games: 40, reviewed: 2,
};
const TIME = { games: 40, think: interval(11, 9.7, 12.3, 40), pressure: interval(2.2, -0.3, 4.6, 40), usedByTen: interval(15.7, 13.1, 18.4, 40), leftAtEnd: interval(45, 37.1, 53, 40),
               lostOnTime: share(0.04, 0.01, 0.2, 1, 24), wonOnTime: null };

function routes(time: object = reply('time-use', 'completed', TIME)) {
  return serve({
    'POST /tools/performance-trends/runs': () => reply('performance-trends', 'completed', TRENDS, { warnings: ['ANALYZED_GAMES_ONLY'] }),
    'POST /tools/playing-style/runs': () => reply('playing-style', 'partial', STYLE, { warnings: ['DESCRIPTIVE_NOT_PERSONALITY'] }),
    'POST /tools/time-use/runs': () => time as { body: ToolRun },
    'POST /players/import': () => ({ body: copy(playerReply) }), 'GET /players/alpha/games': () => ({ body: copy(gamePage) }),
  });
}
const card = (name: string) => screen.findByRole('region', { name });

describe('player overview', () => {
  it('shows every part with its sample size and interval', async () => {
    routes();
    open('/players/alpha/dashboard');
    const trends = await card('Phong độ');
    expect(await within(trends).findByText('65,1% (60,2–70%)')).toBeTruthy();
    expect(within(trends).getByText('Tính trên 3 ván đã phân tích trong 40 ván đã lưu. Ván đã phân tích: 1 thắng, 0 hòa, 1 thua; tất cả ván: 20 thắng, 2 hòa, 18 thua.', { exact: false })).toBeTruthy();
    expect(within(trends).getByText('Chỉ tính các ván đã phân tích, có thể không đại diện cho mọi ván.')).toBeTruthy();
    expect(within(trends).getByRole('img', { name: 'Độ chính xác từng ván đã phân tích, theo thời gian' }).querySelectorAll('circle')).toHaveLength(2);
    expect(within(await card('Độ chính xác theo giai đoạn')).getByText('chưa có dữ liệu')).toBeTruthy();
    expect(within(await card('Khai cuộc')).getByRole('row', { name: /Italian Game/ }).textContent).toContain('50%');
    const time = await card('Sử dụng thời gian');
    expect(within(time).getByText('2,2% (0–4,6%)')).toBeTruthy();  // never below zero
    expect(within(time).getByText('trong 24 ván thua')).toBeTruthy();
    const mistakes = await card('Lỗi lặp lại');
    expect(mistakes.textContent).toContain('đòn đôi (2), quân treo (1)');
    expect(mistakes.textContent).toContain('cần ít nhất 10 ván đã phân tích');
    const style = await card('Phong cách chơi');
    expect(within(style).getByText('86% (72–93%)')).toBeTruthy();
    expect(within(style).getByText('Chỉ mô tả các nước đã đi, không phải tính cách hay xếp hạng.')).toBeTruthy();
  });

  it('says what is missing instead of a number', async () => {
    routes(reply('time-use', 'unavailable', { games: 4, minGames: 10, skipped: {} }));
    open('/players/alpha/dashboard');
    const time = await card('Sử dụng thời gian');
    expect(await within(time).findByText('Chưa đủ số ván. (có 4 ván, cần 10).')).toBeTruthy();
    expect(within(time).queryByText(/ s$/)).toBeNull();
  });

  it('keeps its filters in the address and sends them to the tools', async () => {
    const server = routes();
    const { user, place } = open('/players/alpha/dashboard');
    await card('Phong độ');
    await user.selectOptions(screen.getByRole('combobox', { name: 'Loại cờ' }), 'blitz');
    await user.selectOptions(screen.getByRole('combobox', { name: 'Cầm quân' }), 'white');
    expect(place()).toBe('/players/alpha/dashboard?timeClass=blitz&color=white');
    expect(screen.getByText('Màu quân áp dụng cho phong cách và thời gian. Phong độ, giai đoạn và khai cuộc tính cả hai màu.')).toBeTruthy();
    const last = (key: string) => server.calls.filter((c) => c.key === key).at(-1)!.body;
    expect(last('POST /tools/playing-style/runs')).toEqual({ player: 'alpha', settings: { timeClass: 'blitz', color: 'white' } });
    expect(last('POST /tools/performance-trends/runs')).toEqual({ player: 'alpha', settings: { timeClass: 'blitz' } });
  });

  it('is one click from the games of the player', async () => {
    routes();
    const { user, place } = open('/players/alpha');
    await user.click(await screen.findByRole('link', { name: 'Tổng quan người chơi' }));
    expect(place()).toBe('/players/alpha/dashboard');
    await user.click(await screen.findByRole('link', { name: 'Về danh sách ván' }));
    expect(place()).toBe('/players/alpha');
  });
});

describe('player overview range', () => {
  it('sends days with the chosen time zone and a rating band, only when they make sense', async () => {
    localStorage.setItem('cpl.timezone', '"Asia/Ho_Chi_Minh"');
    const server = routes();
    const { user, place } = open('/players/alpha/dashboard');
    await card('Phong độ');
    const last = (key: string) => server.calls.filter((c) => c.key === key).at(-1)!.body as { settings: Record<string, unknown> };
    fireEvent.change(screen.getByLabelText('Từ ngày'), { target: { value: '2026-03-01' } });
    fireEvent.change(screen.getByLabelText('Đến ngày'), { target: { value: '2026-03-31' } });
    await user.type(screen.getByLabelText('Hệ số từ'), '1400');
    await waitFor(() => expect(last('POST /tools/time-use/runs').settings).toEqual({ timeClass: 'all', color: 'both', from: '2026-03-01', to: '2026-03-31', ratingFrom: 1400, tz: 'Asia/Ho_Chi_Minh' }));
    expect(last('POST /tools/performance-trends/runs').settings).toMatchObject({ from: '2026-03-01', to: '2026-03-31', ratingFrom: 1400, tz: 'Asia/Ho_Chi_Minh' });
    expect(place()).toBe('/players/alpha/dashboard?from=2026-03-01&to=2026-03-31&ratingFrom=1400');
    expect(screen.getByText(/Ván không có hệ số bị loại/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Đến ngày'), { target: { value: '2026-02-01' } });  // before the start: the end is left out
    await waitFor(() => expect(last('POST /tools/playing-style/runs').settings).not.toHaveProperty('to'));
    expect(last('POST /tools/playing-style/runs').settings).not.toHaveProperty('from');
    await user.click(screen.getByRole('button', { name: 'Bỏ lọc' }));
    expect(place()).toBe('/players/alpha/dashboard');
    localStorage.clear();
  });
});

describe('resources', () => {
  it('shows what this Mac gives the analysis and how each value is changed', async () => {
    serve({ 'GET /resources': () => ({ body: {
      engine: { available: true, version: 'Stockfish 19', reason: null }, enginePath: '/opt/homebrew/bin/stockfish',
      settings: [{ name: 'threads', value: 2, unit: null, env: 'CHESS_LAB_THREADS' }, { name: 'hash', value: 128, unit: 'MB', env: 'CHESS_LAB_HASH_MB' }],
      presets: [{ name: 'deep', depth: 24, seconds: 30, multipv: 5 }], jobs: { reviewsQueued: 1, reviewsRunning: 0, toolsQueued: 0, toolsRunning: 0 },
      storage: { games: 314, reviews: 9, toolRuns: 40, databaseBytes: 5 * 1024 * 1024 }, optional: [{ name: 'lc0', installed: false, env: 'CHESS_LAB_LC0' }],
    } }) });
    open('/resources');
    const engine = await screen.findByRole('region', { name: 'Engine' });
    expect(engine.textContent).toContain('Stockfish 19');
    expect(screen.getByRole('region', { name: 'Cấu hình' }).textContent).toContain('Bộ nhớ hash128 MB CHESS_LAB_HASH_MB');
    expect(screen.getByRole('region', { name: 'Mức phân tích' }).textContent).toContain('Sâu (độ sâu 24, 5 phương án, rất chậm): độ sâu 24, 5 phương án, tối đa 30 giây mỗi thế cờ');
    expect(screen.getByRole('region', { name: 'Dữ liệu' }).textContent).toContain('5 MB');
    expect(screen.getByRole('region', { name: 'Phần tùy chọn' }).textContent).toContain('Chưa cài');
    expect(screen.queryByRole('button', { name: /Lưu|Save/ })).toBeNull();  // read-only
  });
});
