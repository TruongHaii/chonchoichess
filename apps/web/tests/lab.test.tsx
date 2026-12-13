import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { GameDetail, ToolCard, ToolRun } from '@/api/client';
import { analysis, copy, gameDetail, gameRoutes, id, open, type Routes, serve } from './helpers';

const card = (changes: Partial<ToolCard>): ToolCard => ({
  id: 'critical-moments', version: '1', priority: 'P0', scope: ['game'], requires: [], needsReview: true, usesReview: false, needsGames: false,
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
