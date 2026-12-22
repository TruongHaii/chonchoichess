import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { apply } from '@/api/useReview';
import type { Analysis, GameDetail, MoveReview, RunEvent } from '@/api/client';
import { analysis, copy, events, failure, gameDetail, gameRoutes, id, open, type Routes, savedMoves, serve, Stream } from './helpers';

const detail = (changes: Partial<GameDetail>): GameDetail => ({ ...copy(gameDetail), ...changes });
const run = (changes: Partial<Analysis> = {}): Analysis => ({ ...copy(analysis), id: 'run-1', ...changes });
const event = (type: RunEvent['type'], seq: number, payload: object = {}, changes: Partial<RunEvent> = {}): RunEvent => ({ runId: 'run-1', gameId: id, seq, type, payload: payload as RunEvent['payload'], ...changes });
const grade = (data: Analysis, ply: number, classification: MoveReview['classification']) => { data.moves.find((m) => m.ply === ply)!.classification = classification; return data; };
const reviewed = (data = run()): Routes => ({ ...gameRoutes(detail({ latestRunId: 'run-1' })), 'GET /analyses/run-1': () => ({ body: data }) });
const ply = (place: string) => Number(new URLSearchParams(place.split('?')[1]).get('ply'));
const cells = (row: HTMLElement) => within(row).getAllByRole('cell').map((c) => c.textContent);

describe('finished review', () => {
  it('shows the numbers of the server as they are', async () => {
    const data = run();
    data.summary!.white.accuracy = 91.26; data.summary!.white.acpl = 12.6; data.summary!.black.accuracy = null; data.summary!.black.acpl = null;
    data.summary!.white.counts.brilliant = 42;
    serve(reviewed(data));
    open(`/study?game=${id}`);
    expect(cells(await screen.findByRole('row', { name: /^Độ chính xác/ }))).toEqual(['91,3', '—']);
    expect(cells(screen.getByRole('row', { name: /Mất tốt trung bình/ }))).toEqual(['13', '—']);
    expect(cells(screen.getByRole('row', { name: /Thiên tài/ }))).toEqual(['42', String(data.summary!.black.counts.brilliant)]);
  });

  it('never makes up a performance rating', async () => {
    serve(reviewed());
    open(`/study?game=${id}`);
    expect(cells(await screen.findByRole('row', { name: /Elo hiệu suất ước tính/ }))).toEqual(['—', '—']);
    expect(screen.getByText('Chưa có mô hình Elo hiệu suất đã hiệu chỉnh')).toBeTruthy();
  });

  it('names its engine, settings and methods', async () => {
    serve(reviewed());
    open(`/study?game=${id}`);
    await screen.findByText('Nguồn kết quả');
    const source = document.querySelector('.source')!.textContent!;
    expect(source).toContain('Scripted 1');
    for (const version of Object.values(pick(analysis.versions, ['scoring', 'classifier', 'phase', 'book']))) expect(source).toContain(version);
    expect(source).toContain('không phải điểm của Chess.com');
  });

  it('has one selected move for board, table, graph and details', async () => {
    serve(reviewed());
    const { user, place } = open(`/study?game=${id}`);
    await user.click(await screen.findByRole('tab', { name: 'Các nước' }));
    const rows = screen.getAllByRole('row').slice(1);
    expect(rows).toHaveLength(7);
    await user.click(within(rows[4]!).getByRole('button'));
    expect(ply(place())).toBe(5);
    expect(screen.getByRole('region', { name: 'Nước đang chọn' }).textContent).toContain('Qh5');
    expect(document.querySelector('[data-square="h5"]')!.getAttribute('data-piece')).toBe('wQ');
    fireEvent.keyDown(window, { key: 'ArrowRight' });
    expect(document.querySelector('tr.current')!.textContent).toContain('Nf6');
    await user.click(screen.getByRole('tab', { name: 'Tổng quan' }));
    expect(screen.getByRole('img', { name: /Biểu đồ đánh giá, nửa nước 6/ })).toBeTruthy();
    const graph = document.querySelector('.graph svg')!;
    graph.getBoundingClientRect = () => ({ left: 0, width: 360 }) as DOMRect;
    fireEvent.click(graph, { clientX: 355 });
    expect(ply(place())).toBe(7);
  });

  it('draws one point per position, also before the first move', async () => {
    serve(reviewed());
    open(`/study?game=${id}`);
    const line = await waitFor(() => { const found = document.querySelector('.graph polyline'); expect(found).toBeTruthy(); return found!; });
    expect(line.getAttribute('points')!.split(' ')).toHaveLength(8);
  });

  it('leaves a gap where the engine had no answer', async () => {
    const data = run();
    const nothing = { ...data.moves[3]!.positionAfter, kind: 'unavailable' as const, whiteCp: null, mateWhite: null };
    data.moves[3]!.positionAfter = nothing; data.moves[4]!.positionBefore = nothing;
    serve(reviewed(data));
    open(`/study?game=${id}&ply=4`);
    await waitFor(() => expect(document.querySelectorAll('.graph polyline')).toHaveLength(2));
    expect(screen.getByRole('img', { name: 'Chưa có đánh giá' })).toBeTruthy();
  });

  it('turns the bar with the board but keeps the sign', async () => {
    const data = run();
    data.moves[1]!.positionAfter = { ...data.moves[1]!.positionAfter, kind: 'cp', whiteCp: 150, mateWhite: null };
    serve(reviewed(data));
    open(`/study?game=${id}&ply=2`);
    const bar = await screen.findByRole('img', { name: 'Đánh giá +1.50, theo phía Trắng' });
    expect(bar.className).toContain('white');
    fireEvent.keyDown(window, { key: 'f' });
    expect(screen.getByRole('img', { name: 'Đánh giá +1.50, theo phía Trắng' }).className).toContain('black');
  });

  it('filters by grade from the counts and jumps between mistakes', async () => {
    const data = grade(grade(run(), 4, 'blunder'), 6, 'mistake');
    data.summary!.black.counts.blunder = 1;
    for (const move of data.moves) if (![4, 6].includes(move.ply)) move.classification = 'best';
    serve(reviewed(data));
    const { user, place } = open(`/study?game=${id}`);
    await user.click(await screen.findByRole('button', { name: 'Sai nặng' }));
    expect(ply(place())).toBe(4);
    expect(screen.getAllByRole('row')).toHaveLength(2);
    await user.click(screen.getByRole('button', { name: 'Lỗi tiếp theo' }));
    expect(ply(place())).toBe(6);
    expect(screen.getByRole('button', { name: 'Lỗi tiếp theo' })).toHaveProperty('disabled', true);
    await user.selectOptions(screen.getByRole('combobox', { name: 'Lọc theo loại' }), 'miss');
    expect(screen.getByText('Không có nước nào thuộc loại này.')).toBeTruthy();
  });

  it('replays the best line of the engine on the board', async () => {
    const data = run();
    data.moves[2]!.best!.pv = ['d2d4', 'e5d4', 'd1d4'];
    serve(reviewed(data));
    const { user, place } = open(`/study?game=${id}&ply=3`);
    await user.click(await screen.findByRole('button', { name: 'Xem biến tốt nhất trên bàn cờ' }));
    expect(within(screen.getByRole('region', { name: 'Biến tốt nhất' })).getAllByRole('listitem').map((i) => i.textContent)).toEqual(['d4', 'exd4', 'Qxd4']);
    fireEvent.keyDown(window, { key: 'End' });
    expect(document.querySelector('[data-square="d4"]')!.getAttribute('data-piece')).toBe('wQ');
    expect(ply(place())).toBe(3);
  });

  it('moves between its tabs with the arrow keys without moving the board', async () => {
    serve(reviewed());
    const { user, place } = open(`/study?game=${id}&ply=2`);
    const tab = await screen.findByRole('tab', { name: 'Tổng quan' });
    act(() => tab.focus());
    await user.keyboard('{ArrowRight}');
    expect(screen.getByRole('tab', { name: 'Các nước' }).getAttribute('aria-selected')).toBe('true');
    expect(ply(place())).toBe(2);
  });
});

const pick = (from: Record<string, string>, names: string[]) => Object.fromEntries(names.map((name) => [name, from[name]!]));

describe('running review', () => {
  const live = (latest: string | null = null): Routes & { finish: () => void } => {
    let state = detail({ latestRunId: latest, activeRunId: null });
    let current = run({ status: 'queued', progress: 0, moves: [], summary: null, lastSeq: 1, finishedAt: null });
    return {
      ...gameRoutes(),
      [`GET /games/${id}`]: () => ({ body: state }),
      [`POST /games/${id}/analyses`]: () => { state = detail({ latestRunId: latest, activeRunId: 'run-1' }); return { body: { id: 'run-1', gameId: id, status: 'queued', cacheHit: false } }; },
      'GET /analyses/run-1': () => ({ body: current }),
      'POST /analyses/run-1/cancel': () => ({ body: { id: 'run-1', status: 'cancelled' } }),
      finish: () => { state = detail({ latestRunId: 'run-1', activeRunId: null }); current = run(); },
    } as unknown as Routes & { finish: () => void };
  };
  const begin = async (routes: Routes) => {
    const server = serve(routes);
    const view = open(`/study?game=${id}&ply=1`);
    await view.user.click(await screen.findByRole('button', { name: 'Phân tích ván đấu' }));
    await waitFor(() => expect(Stream.all).toHaveLength(1));
    return { ...view, server, stream: Stream.all[0]! };
  };

  it('starts once, follows the events and ends with the stored result', async () => {
    const routes = live();
    const { server, stream } = await begin(routes);
    expect(server.calls.find((c) => c.key.startsWith('POST'))!.body).toEqual({ preset: 'standard', force: false });
    expect(stream.url).toBe('/api/v1/analyses/run-1/events?after=1');
    const moves = events.filter((e) => e.type === 'move');
    act(() => { stream.send(event('started', 2)); stream.send(event('move', 3, moves[0]!.payload)); stream.send(event('move', 4, moves[1]!.payload)); });
    await screen.findByText(/Đã chấm 2 \/ 7 nửa nước. Kết quả tạm thời/);
    expect(screen.getByRole('progressbar').getAttribute('value')).toBe('2');
    expect(screen.queryByRole('row', { name: /^Độ chính xác/ })).toBeNull();  // no aggregate before the server has one
    routes.finish();
    act(() => stream.send(event('completed', 5)));
    await screen.findByRole('row', { name: /^Độ chính xác/ });
    expect(stream.closed).toBe(true);
    expect(screen.queryByRole('progressbar')).toBeNull();
    expect(server.unexpected).toEqual([]);
  });

  it('keeps the earlier result on the screen while a new one runs', async () => {
    const routes = live('old');
    routes['GET /analyses/old'] = () => ({ body: run({ id: 'old', preset: 'quick' }) });
    await begin(routes);
    expect(screen.getByRole('row', { name: /^Độ chính xác/ })).toBeTruthy();
    expect(screen.getByText('Đang hiện kết quả trước đó trong khi phân tích lại.')).toBeTruthy();
  });

  it('asks the server to stop', async () => {
    const { user, server } = await begin(live());
    await user.click(screen.getByRole('button', { name: 'Hủy' }));
    expect(server.count('POST /analyses/run-1/cancel')).toBe(1);
  });

  it('closes the stream when another page opens', async () => {
    const { unmount, stream } = await begin(live());
    unmount();
    expect(stream.closed).toBe(true);
  });

  it('ignores events that are old or belong to another run or game', () => {
    const before = run({ status: 'running', moves: [], progress: 0, lastSeq: 5 });
    const move = events.find((e) => e.type === 'move')!.payload;
    for (const other of [event('move', 5, move), event('move', 6, move, { runId: 'run-2' }), event('move', 6, move, { gameId: 'other' })]) expect(apply(before, other)).toBe(before);
    const after = apply(before, event('move', 6, move));
    expect([after.moves.length, after.progress, after.lastSeq]).toEqual([1, 1, 6]);
    expect(apply(after, event('move', 7, move)).moves).toHaveLength(1);
  });

  it.each([['ENGINE_UNAVAILABLE', 'brew install stockfish'], ['QUEUE_FULL', 'Hàng đợi đã đầy']])('explains %s', async (code, text) => {
    serve({ ...gameRoutes(), [`POST /games/${id}/analyses`]: () => failure(code, 503, {}, true) });
    const { user } = open(`/study?game=${id}`);
    await user.click(await screen.findByRole('button', { name: 'Phân tích ván đấu' }));
    expect((await screen.findByRole('alert')).textContent).toContain(text);
  });

  it('keeps what a stopped run had found', async () => {
    const data = run({ status: 'failed', errorCode: 'ENGINE_FAILED' });
    data.summary!.provisional = true; data.summary!.coverage = { ...data.summary!.coverage, scored: 3, total: 7 };
    serve(reviewed(data));
    open(`/study?game=${id}`);
    expect((await screen.findByRole('alert')).textContent).toMatch(/Stockfish dừng đột ngột.*vẫn được giữ lại/);
    expect(screen.getByText('Kết quả tạm thời: mới chấm 3 / 7 nửa nước.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Phân tích ván đấu' })).toBeTruthy();
  });

  it('replays a game without a review and shows no numbers for it', async () => {
    serve(gameRoutes());
    open(`/study?game=${id}&ply=3`);
    expect(await screen.findByRole('heading', { name: 'Ván này chưa được phân tích.' })).toBeTruthy();
    expect(screen.queryByRole('img', { name: /Biểu đồ/ })).toBeNull();
    expect(screen.getByRole('img', { name: 'Chưa có đánh giá' })).toBeTruthy();
  });
});

describe('saved moves', () => {
  it('saves a move with a note and opens it again', async () => {
    let items: unknown[] = [];
    const server = serve({ ...reviewed(), 'GET /saved-moves': () => ({ body: { items } }), 'POST /saved-moves': () => { items = savedMoves.items; return { body: savedMoves.items[0] }; } });
    const { user, place } = open(`/study?game=${id}&ply=7`);
    await user.click(await screen.findByRole('button', { name: 'Lưu nước này' }));
    await user.type(screen.getByRole('textbox', { name: 'Ghi chú' }), 'Mate{Enter}');
    expect(server.calls.find((c) => c.key === 'POST /saved-moves')!.body).toEqual({ gameId: id, ply: 7, note: 'Mate' });
    fireEvent.keyDown(window, { key: 'Home' });
    await user.click(screen.getByRole('tab', { name: 'Đã lưu' }));
    await user.click(await screen.findByRole('button', { name: /Qxf7#.*Mate/ }));
    expect(ply(place())).toBe(7);
  });

  it('asks for them once, however fast somebody moves through the game', async () => {
    const server = serve({ ...reviewed(), 'GET /saved-moves': () => new Promise((done) => setTimeout(() => done({ body: { items: [] } }), 50)) });
    open(`/study?game=${id}&ply=1`);
    await screen.findByRole('region', { name: 'Nước đang chọn' });
    for (let i = 0; i < 6; i++) fireEvent.keyDown(window, { key: 'ArrowRight' });
    await act(() => new Promise((done) => setTimeout(done, 80)));
    expect(server.count('GET /saved-moves')).toBe(1);
  });

  it('shows notes as text, never as markup', async () => {
    const item = { ...savedMoves.items[0]!, note: '<img src=x onerror=alert(1)>' };
    serve({ ...reviewed(), 'GET /saved-moves': () => ({ body: { items: [item] } }) });
    const { user } = open(`/study?game=${id}`);
    await user.click(await screen.findByRole('tab', { name: 'Đã lưu' }));
    expect(await screen.findByText(item.note)).toBeTruthy();
    expect(document.querySelector('img[src=x]')).toBeNull();
  });
});

describe('findings of the eighth review round', () => {
  it('keeps the cancel control when the running review cannot be read', async () => {
    let cancelled = 0;
    serve({ ...gameRoutes(detail({ activeRunId: 'run-1' })), 'GET /analyses/run-1': () => failure('INTERNAL', 500),
      'POST /analyses/run-1/cancel': () => { cancelled++; return { body: run({ status: 'cancelled' }) }; } });
    const { user } = open(`/study?game=${id}`);
    await user.click(await screen.findByRole('button', { name: 'Hủy' }));
    expect(cancelled).toBe(1);
    expect(screen.queryByRole('button', { name: 'Phân tích ván đấu' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Thử lại' })).toBeTruthy();
  });

  it('says how many moves the average loss rests on', async () => {
    const data = run();
    data.summary!.white.acplMoves = 1; data.summary!.white.moves = 20; data.summary!.black.acplMoves = 0; data.summary!.black.moves = 19;
    serve(reviewed(data));
    open(`/study?game=${id}`);
    expect(cells(await screen.findByRole('row', { name: /Số nước tính mất tốt/ }))).toEqual(['1/20', '0/19']);
  });
});

describe('findings of the first review round', () => {
  it('keeps playing by itself while a review sends results', async () => {
    const going = run({ status: 'running', moves: [], progress: 0, lastSeq: 1, summary: null });
    serve({ ...gameRoutes(detail({ activeRunId: 'run-1' })), 'GET /analyses/run-1': () => ({ body: going }) });
    const { place } = open(`/study?game=${id}`);
    await waitFor(() => expect(Stream.all).toHaveLength(1));
    await screen.findByRole('progressbar');
    vi.useFakeTimers();
    fireEvent.keyDown(window, { key: ' ' });
    for (let seq = 2; seq < 8; seq++) {  // a result every 0.3 s, the board moves every second
      act(() => { vi.advanceTimersByTime(300); });
      act(() => Stream.all[0]!.send(event('move', seq, analysis.moves[seq - 2]!)));
    }
    expect(ply(place())).toBe(1);
  });

  it('asks again when its copy of a finished review is from before the end', async () => {
    let asked = 0;
    const early = run({ status: 'running', moves: analysis.moves.slice(0, 2), progress: 2, summary: null });
    serve({ ...reviewed(), 'GET /analyses/run-1': () => ({ body: asked++ ? run() : early }) });
    open(`/study?game=${id}`);
    await screen.findByRole('row', { name: /^Độ chính xác/ });
    expect(asked).toBe(2);
    expect(screen.queryByText(/Phân tích bị dừng/)).toBeNull();
  });

  it('numbers saved moves like the board', async () => {
    const item = { ...copy(savedMoves.items[0]!), gameId: id, ply: 2, side: 'white' as const, fullmove: 31 };
    serve({ ...reviewed(), 'GET /saved-moves': () => ({ body: { items: [item] } }) });
    const { user } = open(`/study?game=${id}`);
    await user.click(await screen.findByRole('tab', { name: 'Đã lưu' }));
    await screen.findByText('31.');
  });

  it.each([null, 'run-1'])('says why the newest attempt failed (older review: %s)', async (latestRunId) => {
    const failedRun = { id: 'run-2', errorCode: 'ENGINE_FAILED' };
    serve({ ...reviewed(), ...gameRoutes(detail({ latestRunId, failedRun })) });
    open(`/study?game=${id}`);
    await screen.findByText(/Stockfish dừng đột ngột/);
    if (latestRunId) await screen.findByRole('row', { name: /^Độ chính xác/ });
    expect(screen.getByRole('button', { name: latestRunId ? /Phân tích/ : 'Phân tích ván đấu' })).toBeTruthy();
  });
});

describe('findings of the second review round', () => {
  it('shows the stored review of the other level when it is asked for', async () => {
    const standard = run({ preset: 'standard' }), quick = run({ id: 'run-0', preset: 'quick' });
    quick.summary!.white.accuracy = 11.1;
    const server = serve({
      ...reviewed(standard), 'GET /analyses/run-0': () => ({ body: quick }),
      [`POST /games/${id}/analyses`]: () => ({ status: 200, body: { id: 'run-0', gameId: id, status: 'completed', cacheHit: true } }),
    });
    const { user } = open(`/study?game=${id}`);
    await screen.findByRole('row', { name: /^Độ chính xác/ });
    await user.selectOptions(screen.getByLabelText('Mức phân tích'), 'quick');
    await user.click(screen.getByRole('button', { name: 'Phân tích ván đấu' }));
    await waitFor(() => expect(cells(screen.getByRole('row', { name: /^Độ chính xác/ }))[0]).toBe('11,1'));
    await user.click(await screen.findByRole('button', { name: 'Phân tích lại' }));  // now this level can be forced
    expect(server.calls.filter((c) => c.key.startsWith('POST')).map((c) => (c.body as { force: boolean }).force)).toEqual([false, true]);
  });

  it('keeps the cards of games that are reviewed in the background up to date', async () => {
    const other = { ...copy(gameDetail.game), id: 'other', review: 'running' as 'running' | 'completed' };
    serve({ ...reviewed(), 'GET /games/imported': () => ({ body: { items: [copy(gameDetail.game), copy(other)], nextCursor: null, coverage: null } }) });
    open(`/study?game=${id}`);
    await screen.findByText(/Đang phân tích/);
    other.review = 'completed';
    await waitFor(() => expect(screen.queryByText(/Đang phân tích/)).toBeNull(), { timeout: 4000 });
  });

  it('updates the card when a waiting review is cancelled', async () => {
    let waiting = true;
    const queued = run({ status: 'queued', moves: [], progress: 0, lastSeq: 1, summary: null });
    const server = serve({
      ...gameRoutes(), [`GET /games/${id}`]: () => ({ body: detail({ activeRunId: waiting ? 'run-1' : null }) }), 'GET /analyses/run-1': () => ({ body: queued }),
      'POST /analyses/run-1/cancel': () => { waiting = false; return { body: { id: 'run-1', status: 'cancelled' } }; },
    });
    const { user } = open(`/study?game=${id}`);
    await user.click(await screen.findByRole('button', { name: 'Hủy' }));
    await waitFor(() => expect(server.count('GET /games/imported')).toBe(2));
  });
});

describe('findings of the third review round', () => {
  it('leaves the error of one game behind when another one is opened', async () => {
    const other = { ...copy(gameDetail), game: { ...copy(gameDetail.game), id: 'other', black: { ...gameDetail.game.black, name: 'SomebodyElse' } } };
    const server = serve({
      ...gameRoutes(), 'GET /games/imported': () => ({ body: { items: [gameDetail.game, other.game], nextCursor: null, coverage: null } }),
      'GET /games/other': () => ({ body: other }), [`POST /games/${id}/analyses`]: () => failure('QUEUE_FULL', 429, {}, true),
    });
    const { user, place } = open(`/study?game=${id}`);
    await user.click(await screen.findByRole('button', { name: 'Phân tích ván đấu' }));
    await screen.findByText(/Hàng đợi đã đầy/);
    await user.click(document.querySelectorAll<HTMLElement>('.card-main')[1]!);
    await waitFor(() => expect(place()).toContain('game=other'));
    await waitFor(() => expect(screen.queryByText(/Hàng đợi đã đầy/)).toBeNull());
    expect(server.unexpected).toEqual([]);
  });
});
