import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { CoachReply, GameDetail, PracticeItem } from '@/api/client';
import { startLevel } from '@/features/coach/CoachTab';
import { analysis, copy, gameDetail, gamePage, gameRoutes, id, open, type Routes, serve } from './helpers';

const MODEL = { provider: 'ollama', model: 'qwen3:4b', endpoint: 'http://127.0.0.1:11434', remote: false, available: true, reason: null, mode: 'model' as const };
const TEMPLATE = { provider: 'template', model: null, endpoint: null, remote: false, available: false, reason: 'TEMPLATE_ONLY', mode: 'template' as const };
const detail = (): GameDetail => ({ ...copy(gameDetail), latestRunId: 'run-1' });
const ply = (place: string) => Number(new URLSearchParams(place.split('?')[1]).get('ply'));

const reply = (changes: Partial<CoachReply>): CoachReply => ({
  id: 'c1', kind: 'move', gameId: id, runId: 'run-1', ply: 3, language: 'vi', level: 'beginner', question: '', status: 'completed', validation: 'valid', problems: [],
  provider: 'ollama', model: 'qwen3:4b', errorCode: null, createdAt: '2026-12-14T08:00:00Z', finishedAt: '2026-12-14T08:00:20Z', seconds: 20,
  answer: {
    language: 'vi', scope: 'move', kind: 'move', summary: '2.Bc4 chưa phải nước tốt nhất <b>đâu</b>.',
    claims: [{ text: 'Cơ hội thắng giảm 4,2%.', evidenceIds: ['ply3:played'] }, { text: 'Stockfish chọn Nf3.', evidenceIds: ['ply3:best'] }],
    recommendations: [{ san: 'Nf3', uci: 'g1f3', pvId: 'pv:ply3:best', why: 'Phát triển Mã và tấn công e5.', line: { fen: copy(gameDetail).moves[2]!.fenBefore, uci: ['g1f3', 'b8c6'], san: ['Nf3', 'Nc6'] } }],
    boardAnnotations: [{ from: 'g1', to: 'f3', evidenceId: 'ply3:best' }], uncertainties: ['Đây là diễn giải.'],
    provider: { name: 'ollama', model: 'qwen3:4b' }, evidencePlies: { 'ply3:played': 3, 'ply3:best': 3 },
  },
  ...changes,
});

const routes = (more: Routes = {}, status: object = MODEL, history: CoachReply[] = []): Routes => ({
  ...gameRoutes(detail()), 'GET /analyses/run-1': () => ({ body: { ...copy(analysis), id: 'run-1' } }),
  'GET /coach': () => ({ body: status }), 'GET /coach/history': () => ({ body: { items: history } }), ...more,
});

async function coach(path = `/study?game=${id}&ply=3`) {
  const view = open(path);
  await view.user.click(await screen.findByRole('tab', { name: 'Trợ lý AI' }));
  await screen.findByRole('region', { name: 'Trợ lý AI' });
  return view;
}

describe('AI guide', () => {
  it('says plainly when answers come from templates and not from AI', async () => {
    serve(routes({}, TEMPLATE));
    await coach();
    expect(await screen.findByText(/Chế độ mẫu cố định, không phải AI \(chưa cấu hình AI\)/)).toBeTruthy();
  });

  it('asks about the selected move of the completed review and shows the checked answer as text', async () => {
    let polls = 0;
    const server = serve(routes({
      'POST /coach/questions': () => ({ status: 202, body: reply({ status: 'queued', answer: null, validation: null }) }),
      'GET /coach/questions/c1': () => ({ body: ++polls < 2 ? reply({ status: 'running', answer: null, validation: null }) : reply({}) }),
    }));
    const { user, place } = await coach();
    expect(await screen.findByText(/AI chạy trên máy này: qwen3:4b/)).toBeTruthy();
    await user.click(screen.getByRole('button', { name: /Giải thích 2\.Bc4/ }));
    expect(server.calls.find((c) => c.key === 'POST /coach/questions')!.body).toEqual({ kind: 'move', gameId: id, runId: 'run-1', ply: 3, language: 'vi', level: 'beginner', question: '' });
    expect(await screen.findByText(/AI đang suy nghĩ trên máy này/)).toBeTruthy();
    const answer = await screen.findByRole('article', { name: 'Giải thích nước đi' }, { timeout: 4000 });
    expect(within(answer).getByText('2.Bc4 chưa phải nước tốt nhất <b>đâu</b>.')).toBeTruthy();  // never read as HTML
    expect(answer.querySelector('b')).toBeNull();
    expect(within(answer).getByText('AI · đã kiểm tra · qwen3:4b')).toBeTruthy();
    await user.click(within(answer).getByRole('button', { name: 'Xem biến trên bàn cờ' }));
    expect(ply(place())).toBe(2);
    await user.click(within(answer).getByRole('button', { name: 'Hiện trên bàn cờ' }));
    expect(document.querySelector('[data-square="f3"]')!.className).toContain('marked');
  });

  it('replays a line recommended in a review of the whole game from its own move', async () => {
    const game = reply({ id: 'g1', kind: 'game', ply: null });
    (game.answer as unknown as { recommendations: { ply?: number }[] }).recommendations[0]!.ply = 3;
    serve(routes({}, MODEL, [game]));
    const { user, place } = await coach(`/study?game=${id}&ply=0`);
    const answer = await screen.findByRole('article', { name: 'Nhận xét cả ván' });
    await user.click(within(answer).getByRole('button', { name: 'Xem biến trên bàn cờ' }));
    expect(ply(place())).toBe(2);
  });

  it('forgets the answers of this visit when the history is cleared', async () => {
    let cleared = false;
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    serve(routes({
      'POST /coach/questions': () => ({ status: 202, body: reply({ status: 'queued', answer: null, validation: null }) }),
      'GET /coach/questions/c1': () => ({ body: reply({}) }),
      'DELETE /coach/history': () => { cleared = true; return { body: { deleted: 1 } }; },
    }, MODEL, []));
    const { user } = await coach();
    await user.click(await screen.findByRole('button', { name: /Giải thích 2\.Bc4/ }));
    await screen.findByRole('article', { name: 'Giải thích nước đi' }, { timeout: 4000 });
    await user.click(screen.getByRole('button', { name: 'Xóa lịch sử trợ lý của ván này' }));
    await waitFor(() => expect(cleared).toBe(true));
    await waitFor(() => expect(screen.queryByRole('article', { name: 'Giải thích nước đi' })).toBeNull());
    vi.restoreAllMocks();
  });

  it('reads and clears only the history of the player whose page this is', async () => {
    const asked: string[] = [];
    serve({
      ...routes({ 'GET /coach/history': (_, url) => { asked.push(url.search); return { body: { items: [] } }; } }, MODEL, []),
      'GET /players/alpha/games': () => ({ body: { ...copy(gamePage), period: { complete: true, notLoaded: 0, failed: 0, stale: 0 } } }),
    });
    await coach(`/players/alpha?game=${id}&ply=3`);
    await waitFor(() => expect(asked.length).toBeGreaterThan(0));
    expect(new URLSearchParams(asked[0]).get('player')).toBe('alpha');
  });

  it('never shows an answer about another move as the current one', async () => {
    serve(routes({}, MODEL, [reply({ id: 'old', ply: 5 })]));
    await coach();
    expect(await screen.findByText('Chưa có câu trả lời cho nước này.')).toBeTruthy();
    const older = screen.getByText('Câu trả lời khác của ván này (1)');
    fireEvent.click(older);
    const stale = screen.getByRole('article', { name: 'Giải thích nước đi' });
    expect(stale.className).toContain('stale');
    expect(within(stale).getByRole('button', { name: 'Tới 3.Qh5' })).toBeTruthy();
  });

  it('sends a question and keeps a fallback labelled with its reasons', async () => {
    const server = serve(routes({
      'POST /coach/questions': () => ({ status: 202, body: reply({ kind: 'question', question: 'Nếu tôi đi Nf3?', status: 'queued', answer: null, validation: null }) }),
      'GET /coach/questions/c1': () => ({ body: reply({ kind: 'question', question: 'Nếu tôi đi Nf3?', validation: 'fallback', provider: 'ollama', problems: [{ code: 'NUMBER_MISMATCH', detail: '' }, { code: 'NUMBER_MISMATCH', detail: '' }, { code: 'UNKNOWN_MOVE', detail: '' }] }) }),
    }));
    const { user } = await coach();
    const ask = screen.getByRole('button', { name: 'Hỏi' });
    expect(ask).toHaveProperty('disabled', true);
    await user.type(screen.getByLabelText('Câu hỏi về thế cờ này'), 'Nếu tôi đi Nf3?');
    await user.selectOptions(screen.getByRole('combobox', { name: 'Trình độ' }), 'advanced');
    await user.click(ask);
    expect(server.calls.find((c) => c.key === 'POST /coach/questions')!.body).toMatchObject({ kind: 'question', question: 'Nếu tôi đi Nf3?', level: 'advanced', ply: 3 });
    const answer = await screen.findByRole('article', { name: 'Câu hỏi' }, { timeout: 4000 });
    expect(within(answer).getByText(/Mẫu cố định \(câu trả lời của AI không qua kiểm tra\)/)).toBeTruthy();
    expect(within(answer).getByText('Lý do: NUMBER_MISMATCH, UNKNOWN_MOVE')).toBeTruthy();
  });

  it('cancels a question the model is still thinking about', async () => {
    const server = serve(routes({
      'POST /coach/questions': () => ({ status: 202, body: reply({ kind: 'game', ply: null, status: 'queued', answer: null, validation: null }) }),
      'GET /coach/questions/c1': () => ({ body: reply({ kind: 'game', ply: null, status: 'running', answer: null, validation: null }) }),
      'POST /coach/questions/c1/cancel': () => ({ body: reply({ kind: 'game', ply: null, status: 'cancelled', answer: null, validation: null }) }),
    }));
    const { user } = await coach();
    await user.click(screen.getByRole('button', { name: 'Nhận xét cả ván' }));
    await user.click(await screen.findByRole('button', { name: 'Hủy' }));
    expect(server.count('POST /coach/questions/c1/cancel')).toBe(1);
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Hủy' })).toBeNull());
  });

  it('starts at a level from the rating and asks for a review first', async () => {
    expect([startLevel(null), startLevel(900), startLevel(1500), startLevel(2100)]).toEqual(['beginner', 'beginner', 'intermediate', 'advanced']);
    serve({ ...gameRoutes(copy(gameDetail)), 'GET /coach': () => ({ body: MODEL }), 'GET /coach/history': () => ({ body: { items: [] } }) });
    const { user } = open(`/study?game=${id}`);
    await user.click(await screen.findByRole('tab', { name: 'Trợ lý AI' }));
    expect(await screen.findByText(/Hãy phân tích ván này trước/)).toBeTruthy();
  });
});

const item = (changes: Partial<PracticeItem>): PracticeItem => ({
  id: 'p1', gameId: id, runId: 'run-1', ply: 5, fen: copy(gameDetail).moves[4]!.fenBefore, side: 'white', state: 'new', hints: 0, motifs: [],
  dueAt: '2026-12-14T08:00:00Z', createdAt: '2026-12-14T08:00:00Z', attempts: [], solutions: null, played: null, bestChance: null, margin: null, ...changes,
});
const PLAN = {
  sample: { reviewed: 3, stored: 44, enough: false, minimum: 5, first: null, last: null }, phases: { opening: 90, middlegame: 70, endgame: null },
  mistakes: { perGame: 1.3, byPhase: {}, categories: { mistake: 4 } }, weaknesses: [], practice: { items: 1, solved: 0, attempts: 0, due: 1 },
  days: [1, 2, 3, 4, 5, 6, 7].map((day) => ({ day, focus: 'review', task: day % 2 ? 'practice' : 'replay' })), progress: null,
};

describe('plan and practice', () => {
  it('holds back weaknesses below five reviewed games and says what it is based on', async () => {
    serve({ 'GET /players/alpha/plan': () => ({ body: PLAN }), 'GET /players/alpha/practice': () => ({ body: { items: [], added: 0 } }) });
    open('/players/alpha/practice');
    const plan = await screen.findByRole('region', { name: 'Kế hoạch 7 ngày' });
    expect(plan.textContent).toContain('Dựa trên 3 ván đã phân tích trong 44 ván đã lưu.');
    expect(plan.textContent).toContain('Cần ít nhất 5 ván đã phân tích');
    expect(within(plan).getAllByRole('listitem')).toHaveLength(7);
    expect(plan.textContent).toContain('Kế hoạch không ước tính hay hứa hẹn hệ số.');
  });

  it('plays a practice position on the board, with hints, and shows the answer only after it is solved', async () => {
    let hints = 0;
    const solved = item({ state: 'solved', played: 'Qh5', solutions: [{ uci: 'g1f3', san: 'Nf3', winChance: 52.1, line: ['Nf3', 'Nf6'], verifiedBy: 'stored' }], attempts: [{ uci: 'g1f3', verdict: 'correct' }] });
    const server = serve({
      'GET /players/alpha/plan': () => ({ body: PLAN }), 'GET /players/alpha/practice': () => ({ body: { items: [item({})], added: 0 } }),
      'POST /practice/p1/hint': () => ({ body: { level: ++hints, hints: [{ kind: 'motif', value: ['fork'] }, { kind: 'piece', value: 'knight' }].slice(0, hints) } }),
      'POST /practice/p1/attempts': () => ({ body: { verdict: 'correct', verifiedBy: 'stored', san: 'Nf3', winChance: 52.1, item: solved } }),
    });
    const { user } = open('/players/alpha/practice');
    const drill = await screen.findByRole('region', { name: 'Bài luyện từ ván của bạn' });
    expect(drill.textContent).not.toContain('Nf3');
    await user.click(await within(drill).findByRole('button', { name: 'Gợi ý' }));
    await user.click(within(drill).getByRole('button', { name: 'Gợi ý' }));
    expect(within(drill).getByText('Chủ đề: đòn đôi.')).toBeTruthy();
    expect(within(drill).getByText('Hãy đi Mã.')).toBeTruthy();
    await user.click(drill.querySelector<HTMLButtonElement>('[data-square="g1"]')!);
    await user.click(drill.querySelector<HTMLButtonElement>('[data-square="f3"]')!);
    expect(server.calls.find((c) => c.key === 'POST /practice/p1/attempts')!.body).toEqual({ move: 'g1f3' });
    expect(await within(drill).findByText('Đúng: Nf3.')).toBeTruthy();
    expect(drill.textContent).toContain('Trong ván bạn đã đi Qh5.');
    expect(within(drill).getByRole('link', { name: 'Mở ván ở nước này' }).getAttribute('href')).toBe(`/players/alpha?game=${id}&ply=5`);
  });

  it('opens the position chosen in the guide, making the positions first when needed', async () => {
    let built = false;
    serve({
      'GET /players/alpha/plan': () => ({ body: PLAN }),
      'GET /players/alpha/practice': () => ({ body: { items: built ? [item({}), item({ id: 'p2', ply: 7 })] : [], added: 0 } }),
      'POST /players/alpha/practice': () => { built = true; return { body: { items: [item({}), item({ id: 'p2', ply: 7 })], added: 2 } }; },
    });
    open(`/players/alpha/practice?game=${id}&ply=7`);
    const drill = await screen.findByRole('region', { name: 'Bài luyện từ ván của bạn' });
    await waitFor(() => expect((within(drill).getByRole('combobox', { name: 'Chọn bài' }) as HTMLSelectElement).value).toBe('p2'));
  });

  it('says why a move chosen in the guide is not a practice position', async () => {
    serve({
      'GET /players/alpha/plan': () => ({ body: PLAN }), 'GET /players/alpha/practice': () => ({ body: { items: [item({})], added: 0 } }),
      'POST /players/alpha/practice': () => ({ body: { items: [item({})], added: 0 } }),
    });
    open(`/players/alpha/practice?game=${id}&ply=4`);
    expect(await screen.findByText(/Nước này không thành bài luyện/)).toBeTruthy();
  });

  it('links the selected move of the guide to its practice position', async () => {
    serve(routes());
    const { user } = open(`/players/alpha?game=${id}&ply=3`);
    await user.click(await screen.findByRole('tab', { name: 'Trợ lý AI' }));
    expect((await screen.findByRole('link', { name: 'Luyện thế cờ này' })).getAttribute('href')).toBe(`/players/alpha/practice?game=${id}&ply=3`);
  });

  it('reveals only after a confirmation and exports what is stored', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
    const server = serve({
      'GET /players/alpha/plan': () => ({ body: PLAN }), 'GET /players/alpha/practice': () => ({ body: { items: [item({})], added: 0 } }),
      'POST /practice/p1/reveal': () => ({ body: item({ state: 'revealed', played: 'Qh5', solutions: [{ uci: 'g1f3', san: 'Nf3', winChance: 52.1, line: ['Nf3'], verifiedBy: 'stored' }] }) }),
      'GET /coach/export': () => ({ body: { version: 1, exportedAt: '2026-12-14T08:00:00Z', threads: [], messages: [], practice: [], attempts: [] } }),
    });
    const { user } = open('/players/alpha/practice');
    const drill = await screen.findByRole('region', { name: 'Bài luyện từ ván của bạn' });
    await user.click(await within(drill).findByRole('button', { name: 'Xem lời giải' }));
    expect(server.count('POST /practice/p1/reveal')).toBe(0);
    await user.click(within(drill).getByRole('button', { name: 'Xem lời giải' }));
    expect(await within(drill).findByText('Trong ván bạn đã đi Qh5.')).toBeTruthy();
    expect(drill.querySelector('.solutions')!.textContent).toContain('Nf3');
    confirm.mockRestore();
    const made = vi.fn(() => 'blob:x');
    Object.assign(URL, { createObjectURL: made, revokeObjectURL: vi.fn() });
    await user.click(screen.getByRole('button', { name: 'Tải về (JSON)' }));
    await waitFor(() => expect(server.count('GET /coach/export')).toBe(1));
    expect(made).toHaveBeenCalledOnce();
  });
});
