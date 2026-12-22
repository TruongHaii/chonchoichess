import { readFileSync } from 'node:fs';
import { QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, useLocation } from 'react-router';
import { vi } from 'vitest';
import type { Analysis, GameDetail, GamePage, PlayerReply, RunEvent, SavedMove } from '@/api/client';
import { queryClient, Screens } from '@/App';
import { SettingsProvider } from '@/i18n';

/** The same files the API tests keep in step with the server. */
const example = <T,>(name: string): T => JSON.parse(readFileSync(new URL(`../../../contracts/examples/${name}.json`, import.meta.url.replace(/^http:\/\/[^/]+(\/@fs)?/, 'file://')), 'utf8')) as T;
export const golden = example<Record<string, GameDetail>>('golden');
export const gameDetail = example<GameDetail>('game');
export const analysis = example<Analysis>('analysis');
export const events = example<RunEvent[]>('events');
export const gamePage = example<GamePage>('games');
export const playerReply = example<PlayerReply>('player');
export const savedMoves = example<{ items: SavedMove[] }>('saved-moves');
export const copy = <T,>(value: T): T => structuredClone(value);

type Answer = { status?: number; body: unknown } | Promise<{ status?: number; body: unknown }>;
export type Routes = Record<string, (body: unknown, url: URL) => Answer>;
export const failure = (code: string, status = 400, details = {}, retryable = false) => ({ status, body: { error: { code, message: code, details, retryable }, requestId: 'x' } });

/** Answers by "METHOD /path". An unexpected request fails the test that made it. */
export function serve(routes: Routes) {
  const calls: { key: string; body: unknown }[] = [];
  const unexpected: string[] = [];
  vi.stubGlobal('fetch', async (input: string, init: RequestInit = {}) => {
    const url = new URL(input, 'http://lab.test');
    const key = `${init.method ?? 'GET'} ${url.pathname.replace('/api/v1', '')}`;
    const body = init.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ key, body });
    const route = routes[key];
    if (!route) unexpected.push(key);
    const answer = route ? await route(body, url) : failure('UNEXPECTED', 500);
    return new Response(JSON.stringify(answer.body), { status: answer.status ?? 200 });
  });
  return { calls, unexpected, count: (key: string) => calls.filter((call) => call.key === key).length };
}

/** A stand-in for the event stream of the browser. */
export class Stream extends EventTarget {
  static all: Stream[] = [];
  closed = false;
  constructor(public url: string) { super(); Stream.all.push(this); }
  close() { this.closed = true; }
  send(event: RunEvent) { if (!this.closed) this.dispatchEvent(new MessageEvent(event.type, { data: JSON.stringify(event) })); }
}

export function open(path: string) {
  Stream.all = [];
  vi.stubGlobal('EventSource', Stream);
  let place = '';
  const Where = () => { const { pathname, search } = useLocation(); place = pathname + search; return null; };
  const view = render(
    <QueryClientProvider client={queryClient()}>
      <SettingsProvider><MemoryRouter initialEntries={[path]}><Screens /><Where /></MemoryRouter></SettingsProvider>
    </QueryClientProvider>,
  );
  return { ...view, user: userEvent.setup(), place: () => place };
}

export const id = gameDetail.game.id;
/** Routes for one opened game without a review. */
export const gameRoutes = (detail: GameDetail = gameDetail): Routes => ({
  'GET /games/imported': () => ({ body: { items: [detail.game], nextCursor: null, coverage: null } }),
  [`GET /games/${detail.game.id}`]: () => ({ body: detail }),
  'GET /saved-moves': () => ({ body: { items: [] } }),
});
