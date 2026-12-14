import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { GameDetail, ToolCard, ToolRun } from '@/api/client';
import { analysis, copy, gameDetail, gameRoutes, id, open, type Routes, serve } from './helpers';

const card = (changes: Partial<ToolCard>): ToolCard => ({
  id: 'critical-moments', version: '1', priority: 'P0', scope: ['game'], requires: [], needsReview: true, usesReview: false, needsGames: false, needsEngine: false,
  algorithm: 'Moves ranked by their drop in winning chance.', cost: 'instant', settings: { limit: 5, threshold: 10 }, available: true, reason: null, setup: null, ...changes,
});
const CATALOG = [
  card({}),
  card({ id: 'candidate-lines', scope: ['move', 'game'], settings: {} }),
  card({ id: 'engine-comparison', priority: 'P1', cost: 'heavy', settings: { nodes: 800, limit: 20 }, available: false, reason: 'NO_LC0', setup: 'docs/analysis/optional-engines.md' }),
  card({ id: 'tablebase', priority: 'P1', settings: { limit: 300 }, needsReview: false }),
];
const toolRun = (changes: Partial<ToolRun>): ToolRun => ({
  id: 'tr-1', toolId: 'critical-moments', toolVersion: '1', gameId: id, reviewId: 'run-1', ply: null, settings: { limit: 5, threshold: 10 }, status: 'completed', errorCode: null,
  createdAt: '2026-12-13T08:00:00Z', finishedAt: '2026-12-13T08:00:01Z', seconds: 0.1, cacheHit: false,
  result: { metrics: [{ name: 'moments', value: 2, unit: 'count' }, { name: 'acpl.white', value: 12.34, unit: 'cp' }], data: { moments: [{ ply: 3, san: 'Bc4', best: 'Nf3', drop: 22.5, mate: null, kind: 'mistake', plies: [3] }] },
            coverage: { analyzed: 4, total: 4 }, warnings: ['QUICK_PRESET'], reason: null, evidence: [] } as unknown as ToolRun['result'],
  ...changes,
});
const detail = (): GameDetail => ({ ...copy(gameDetail), latestRunId: 'run-1' });
const routes = (more: Routes = {}, catalog = CATALOG, stored: ToolRun[] = []): Routes => ({
  ...gameRoutes(detail()), 'GET /analyses/run-1': () => ({ body: { ...copy(analysis), id: 'run-1' } }),
  'GET /tools': () => ({ body: { tools: catalog } }), [`GET /games/${id}/tool-runs`]: () => ({ body: { items: stored } }), ...more,
});
const ply = (place: string) => Number(new URLSearchParams(place.split('?')[1]).get('ply'));

async function tools(path = `/study?game=${id}`) {
  const view = open(path);
  await view.user.click(await screen.findByRole('tab', { name: 'Công cụ' }));
  await screen.findByRole('article', { name: 'Thời điểm then chốt' });
  return view;
}

describe('analysis tools', () => {
  it('names each tool with its method, cost and why it cannot run', async () => {
    serve(routes());
    await tools();
    const moments = screen.getByRole('article', { name: 'Thời điểm then chốt' });
    expect(within(moments).getByText('Tức thì')).toBeTruthy();
    expect(within(moments).getByText('Cần phân tích ván trước')).toBeTruthy();
    expect(within(moments).getByText('Moves ranked by their drop in winning chance.')).toBeTruthy();
    const lc0 = screen.getByRole('article', { name: 'So sánh với LCZero' });
    expect(lc0.textContent).toContain('Chưa cài LCZero. Hướng dẫn cài: docs/analysis/optional-engines.md.');
    expect(within(lc0).getByText('Nặng')).toBeTruthy();
    expect(within(lc0).getByRole('button', { name: 'Chạy' })).toHaveProperty('disabled', true);
    expect(screen.getByRole('heading', { name: 'Công cụ mở rộng (cần cài thêm)' })).toBeTruthy();
  });

  it('runs an instant tool, shows its numbers in Vietnamese and jumps to its moves', async () => {
    const server = serve(routes({ 'POST /tools/critical-moments/runs': () => ({ body: toolRun({}) }) }));
    const { user, place } = await tools();
    const moments = screen.getByRole('article', { name: 'Thời điểm then chốt' });
    await user.clear(within(moments).getByRole('spinbutton', { name: 'Giới hạn' }));
    await user.type(within(moments).getByRole('spinbutton', { name: 'Giới hạn' }), '3');
    await user.click(within(moments).getByRole('button', { name: 'Chạy' }));
    expect(server.calls.find((c) => c.key === 'POST /tools/critical-moments/runs')!.body).toEqual({ gameId: id, ply: null, settings: { limit: 3 } });
    expect((await within(moments).findByText('Mất tốt TB · Trắng')).nextSibling!.textContent).toBe('12,3');
    expect(within(moments).getByText('sai lầm')).toBeTruthy();
    expect(within(moments).getByText('Phân tích nhanh: số liệu thô hơn.')).toBeTruthy();
    await user.click(within(moments).getByRole('button', { name: /Bc4/ }));
    expect(ply(place())).toBe(3);
  });

  it('follows a queued tool until it ends and can cancel it', async () => {
    let polls = 0;
    const catalog = CATALOG.map((c) => (c.id === 'engine-comparison' ? { ...c, available: true, reason: null } : c));
    const done = toolRun({ id: 'tr-2', toolId: 'engine-comparison', status: 'completed', result: { metrics: [{ name: 'agreement', value: 0.5, unit: 'share' }], data: { positions: [{ ply: 2, played: 'e5', stockfish: 'e5', agree: true, lc0: { san: 'e5', pv: ['e5', 'Nf3'], cp: 20 } }] }, coverage: {}, warnings: [], reason: null } as unknown as ToolRun['result'] });
    const server = serve(routes({
      'POST /tools/engine-comparison/runs': () => ({ status: 202, body: toolRun({ id: 'tr-2', toolId: 'engine-comparison', status: 'queued', result: null }) }),
      'GET /tool-runs/tr-2': () => ({ body: ++polls < 2 ? toolRun({ id: 'tr-2', toolId: 'engine-comparison', status: 'running', result: null }) : done }),
      'POST /tool-runs/tr-2/cancel': () => ({ body: toolRun({ id: 'tr-2', toolId: 'engine-comparison', status: 'running', result: null }) }),
    }, catalog));
    const { user, place } = await tools();
    const lc0 = screen.getByRole('article', { name: 'So sánh với LCZero' });
    await user.click(within(lc0).getByRole('button', { name: 'Chạy' }));
    await user.click(await within(lc0).findByRole('button', { name: 'Hủy' }));
    expect(server.count('POST /tool-runs/tr-2/cancel')).toBe(1);
    await waitFor(() => expect(within(lc0).getByText('50%')).toBeTruthy(), { timeout: 4000 });
    expect(within(lc0).getByText('giống nhau')).toBeTruthy();
    await user.click(within(lc0).getByRole('button', { name: 'Xem đường đi' }));
    expect(ply(place())).toBe(1);
  });

  it('says why a run ended without an answer', async () => {
    serve(routes({ 'POST /tools/tablebase/runs': () => ({ body: toolRun({ toolId: 'tablebase', status: 'unavailable', errorCode: 'NOT_COVERED', result: null }) }) }));
    const { user } = await tools();
    const tb = screen.getByRole('article', { name: 'Bảng tàn cuộc Syzygy' });
    await user.click(within(tb).getByRole('button', { name: 'Chạy' }));
    expect(await within(tb).findByText('Không dùng được: Bảng tàn cuộc không có thế cờ nào của ván này.')).toBeTruthy();
  });

  it('offers move tools only for a selected move', async () => {
    serve(routes());
    const { user } = await tools(`/study?game=${id}&ply=2`);
    await user.click(screen.getByRole('radio', { name: 'Nước đang chọn' }));
    expect(screen.getByRole('article', { name: 'Các phương án ứng viên' })).toBeTruthy();
    expect(screen.queryByRole('article', { name: 'Thời điểm then chốt' })).toBeNull();
  });

  it('compares two stored runs of one tool', async () => {
    const stored = [toolRun({ id: 'a', settings: { limit: 5, threshold: 10 } }),
      toolRun({ id: 'b', settings: { limit: 5, threshold: 20 }, result: { ...(toolRun({}).result as object), metrics: [{ name: 'moments', value: 1, unit: 'count' }] } as unknown as ToolRun['result'] })];
    serve(routes({}, CATALOG, stored));
    const { user } = await tools();
    const section = await screen.findByRole('region', { name: 'Các lần chạy đã lưu' });
    for (const box of within(section).getAllByRole('checkbox')) await user.click(box);
    const table = within(section).getByRole('table', { name: 'So sánh hai lần chạy' });
    expect(within(table).getByRole('row', { name: /Số thời điểm/ }).textContent).toContain('21');
  });
});

describe('deeper analysis', () => {
  const POSITIONAL = card({ id: 'positional', scope: ['move', 'game'], needsReview: false, settings: {} });
  const result = (data: object, metrics: object[] = []) => ({ metrics, data, coverage: {}, warnings: [], reason: null, evidence: [] }) as unknown as ToolRun['result'];
  const square = (name: string) => document.querySelector<HTMLButtonElement>(`[data-square="${name}"]`)!;

  it('says what each card asks and gives an example that is marked as one', async () => {
    serve(routes());
    await tools();
    const moments = screen.getByRole('article', { name: 'Thời điểm then chốt' });
    expect(moments.textContent).toContain('Câu hỏi: Ván cờ đổi chiều ở đâu, và vì sao?');
    expect(moments.textContent).toContain('Ví dụ minh họa, không phải ván của bạn: Nước 23');
  });

  it('asks for a deep review of the whole game each time', async () => {
    const server = serve(routes({ [`POST /games/${id}/analyses`]: () => ({ status: 202, body: { id: 'run-9', gameId: id, status: 'queued', cacheHit: false } }) }));
    const { user } = open(`/study?game=${id}`);
    await user.selectOptions(await screen.findByRole('combobox', { name: 'Mức phân tích' }), 'deep');
    const start = screen.getByRole('button', { name: /Phân tích/ });
    expect(start).toHaveProperty('disabled', true);
    expect(screen.getByText(/Dùng “Kiểm tra sâu” trong tab Công cụ/)).toBeTruthy();
    await user.click(screen.getByRole('checkbox', { name: /Tôi muốn phân tích sâu cả ván/ }));
    await user.click(start);
    expect(server.calls.find((c) => c.key === `POST /games/${id}/analyses`)!.body).toMatchObject({ preset: 'deep' });
    expect(screen.queryByRole('checkbox', { name: /Tôi muốn phân tích sâu cả ván/ })?.getAttribute('checked') ?? null).toBeNull();
  });

  it('groups tools into sets and runs the installed ones of a set', async () => {
    const server = serve(routes({ 'POST /tools/tablebase/runs': () => ({ body: toolRun({ toolId: 'tablebase', status: 'unavailable', errorCode: 'NOT_COVERED', result: null }) }) }));
    const { user } = await tools();
    await user.selectOptions(screen.getByRole('combobox', { name: 'Bộ công cụ' }), 'multi');
    expect(screen.getAllByRole('article').map((a) => a.getAttribute('aria-label'))).toEqual(['So sánh với LCZero', 'Bảng tàn cuộc Syzygy']);
    expect(screen.getByText('Chưa cài: So sánh với LCZero. Xem hướng dẫn trong từng thẻ.')).toBeTruthy();
    await user.click(screen.getByRole('button', { name: 'Chạy cả bộ' }));
    await waitFor(() => expect(server.count('POST /tools/tablebase/runs')).toBe(1));
    expect(server.count('POST /tools/engine-comparison/runs')).toBe(0);  // not installed, so not asked
    await user.selectOptions(screen.getByRole('combobox', { name: 'Bộ công cụ' }), 'all');  // only a change of the filter
    await screen.findByRole('article', { name: 'Thời điểm then chốt' });
    await new Promise((done) => setTimeout(done, 50));
    expect(server.count('POST /tools/tablebase/runs')).toBe(1);
  });

  it('keeps a cancel control for a run that is still going after a change of move', async () => {
    let cancelled = 0;
    const going = toolRun({ id: 'tr-9', toolId: 'tablebase', ply: 3, status: 'running', result: null, finishedAt: null, seconds: null });
    serve(routes({ 'POST /tool-runs/tr-9/cancel': () => { cancelled++; return { body: { ...going, status: 'cancelled' } }; } }, CATALOG, [going]));
    const { user } = await tools();
    const stored = await screen.findByRole('region', { name: 'Các lần chạy đã lưu' });
    await user.click(within(stored).getByRole('button', { name: 'Hủy' }));
    expect(cancelled).toBe(1);
  });

  it('shows positional features on the board, only on their own position', async () => {
    const before = { development: 0, center: 1, passed: 0 }, after = { development: 1, center: 2, passed: 0 };
    serve(routes({ 'POST /tools/positional/runs': () => ({ body: toolRun({ toolId: 'positional', ply: 3, result: result({
      ply: 3, side: 'white', before: { white: before, black: before }, after: { white: after, black: before }, changed: { development: { before: 0, after: 1 } },
      definitions: { development: 'Knights and bishops off their squares.' }, marks: { white: { development: ['c4'], center: ['d5', 'f5'], passed: [] }, black: {} } }) }) }) }, [...CATALOG, POSITIONAL]));
    const { user, place } = await tools(`/study?game=${id}&ply=3`);
    await user.click(screen.getByRole('radio', { name: 'Nước đang chọn' }));
    const positional = screen.getByRole('article', { name: 'Đặc điểm thế cờ' });
    await user.click(within(positional).getByRole('button', { name: 'Chạy' }));
    const row = await within(positional).findByRole('row', { name: /Quân nhẹ đã ra/ });
    expect(within(positional).getByRole('row', { name: /Tốt thông/ }).querySelector('button')).toBeNull();  // nothing to show
    await user.click(within(row).getByRole('button', { name: 'Hiện trên bàn cờ' }));
    expect(square('c4').className).toContain('marked');
    expect(square('c4').getAttribute('aria-label')).toContain('đang đánh dấu');
    expect(screen.getByText(/Đang đánh dấu: Quân nhẹ đã ra · Trắng/)).toBeTruthy();
    await user.click(screen.getByRole('button', { name: 'Nước sau' }));
    expect(ply(place())).toBe(4);
    expect(square('c4').className).not.toContain('marked');
    await user.click(screen.getByRole('button', { name: 'Nước trước' }));
    expect(square('c4').className).toContain('marked');
    await user.click(screen.getByRole('button', { name: 'Ẩn đánh dấu' }));
    expect(square('c4').className).not.toContain('marked');
  });

  it('lists what the opponent can answer after a tactic', async () => {
    const tactic = { ply: 7, side: 'white', kind: 'played', san: 'Qxf7#', motifs: [{ motif: 'checkmate', squares: ['f7', 'e8'] }], verified: true, gain: 0, mate: true, proof: ['Qxf7#'],
      counterplay: { checks: [], captures: [{ san: 'Kxf7', value: 9 }], undefended: ['f7'], mateInOne: false } };
    serve(routes({ 'POST /tools/tactics/runs': () => ({ body: toolRun({ toolId: 'tactics', result: result({ events: [tactic], played: {}, missed: {} }) }) }) },
      [...CATALOG, card({ id: 'tactics', scope: ['move', 'game'], settings: { threshold: 10 } })]));
    const { user } = await tools();
    const tactics = screen.getByRole('article', { name: 'Chiến thuật' });
    await user.click(within(tactics).getByRole('button', { name: 'Chạy' }));
    expect(await within(tactics).findByText('Ăn quân: Kxf7 (+9)')).toBeTruthy();
    expect(within(tactics).getByText('Quân bị tấn công mà không được bảo vệ: f7')).toBeTruthy();
    await user.click(within(tactics).getByRole('button', { name: 'Hiện các ô' }));
    expect(square('f7').className).toContain('marked');
  });

  it('sets the stored search and the deeper one side by side', async () => {
    const moment = { ply: 3, side: 'white', played: 'Bc4', sameBest: false, stored: { best: 'Nf3', drop: 22.5, depth: 18 },
      deep: { best: 'd4', pv: ['d4', 'exd4'], drop: 25, depth: 24, playedRank: 3, eval: {}, played: {} } };
    serve(routes({ 'POST /tools/deep-check/runs': () => ({ body: toolRun({ toolId: 'deep-check', result: result({ moments: [moment], threshold: 10 }, [{ name: 'held', value: 1, unit: 'count' }]) }) }) },
      [...CATALOG, card({ id: 'deep-check', cost: 'engine', needsEngine: true, requires: ['critical-moments'], settings: { limit: 3, depth: 24, seconds: 20 } })]));
    const { user } = await tools();
    const deep = screen.getByRole('article', { name: 'Kiểm tra sâu' });
    await user.click(within(deep).getByRole('button', { name: 'Chạy' }));
    expect(await within(deep).findByText('Nhận định đứng vững')).toBeTruthy();
    expect(deep.textContent).toContain('Đã lưu: độ sâu 18, mất 22,5%, nước tốt nhất Nf3');
    expect(deep.textContent).toContain('Kiểm tra sâu: độ sâu 24, mất 25%, nước tốt nhất d4 (nước tốt nhất khác), nước đã đi đứng thứ 3');
    expect(within(deep).getByText('Vẫn là thời điểm then chốt')).toBeTruthy();
  });
});
