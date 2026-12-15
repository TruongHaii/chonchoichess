import type { components } from './schema';

type Schemas = components['schemas'];
export type Analysis = Schemas['Analysis'];
export type MoveReview = Schemas['MoveReview'];
export type Evaluation = Schemas['Evaluation'];
export type RootMove = Schemas['RootMove'];
export type SideSummary = Schemas['SideSummary'];
export type Summary = Schemas['Summary'];
export type Coverage = Schemas['Coverage'];
export type GameCard = Schemas['GameCard'];
export type GameDetail = Schemas['GameDetail'];
export type GamePage = Schemas['GamePage'];
export type MoveRow = Schemas['MoveRow'];
export type PlayerReply = Schemas['PlayerReply'];
export type SavedMove = Schemas['SavedMove'];
export type RunEvent = Schemas['RunEvent'];
export type Color = MoveRow['side'];
export type Category = NonNullable<MoveReview['classification']>;
export type Preset = Schemas['AnalysisRequest']['preset'];
export type ToolCard = Schemas['ToolCard'];
export type ToolRun = Schemas['ToolRunReply'];
export type ToolRunRequest = Schemas['ToolRunRequest'];
export type CoachStatus = Schemas['CoachStatus'];
export type CoachAsk = Schemas['CoachAsk'];
export type CoachReply = Schemas['CoachReply'];
export type PracticeItem = Schemas['PracticeItem'];
export type PracticeVerdict = Schemas['PracticeVerdict'];
export type StudyPlan = Schemas['StudyPlan'];

/** Every failure has the code of the server, or NETWORK when the server was not reached. */
export class ApiError extends Error {
  constructor(public code: string, message: string, public retryable = false, public details: Record<string, unknown> = {}, public status = 0) {
    super(message);
  }
}

async function call<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  let reply: Response;
  try {
    reply = await fetch(`/api/v1${path}`, { method, signal, ...(body === undefined ? {} : { body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' } }) });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new ApiError('NETWORK', 'The local server does not answer', true);
  }
  const data = await reply.json().catch(() => null);
  if (!reply.ok) {
    const error = data?.error;
    throw new ApiError(error?.code ?? (reply.status >= 502 ? 'NETWORK' : 'HTTP_ERROR'), error?.message ?? reply.statusText, error?.retryable ?? reply.status >= 500, error?.details, reply.status);
  }
  return data as T;
}

const name = encodeURIComponent;

export const api = {
  health: (signal?: AbortSignal) => call<Schemas['Health']>('GET', '/health', undefined, signal),
  resources: (signal?: AbortSignal) => call<Schemas['Resources']>('GET', '/resources', undefined, signal),
  importPlayer: (username: string) => call<PlayerReply>('POST', '/players/import', { username }),
  games: (username: string, filters: string, cursor?: string, signal?: AbortSignal) => call<GamePage>('GET', `/players/${name(username)}/games?limit=30&${filters}${cursor ? `&cursor=${name(cursor)}` : ''}`, undefined, signal),
  calendar: (username: string, month: string, filters: string, signal?: AbortSignal) => call<Schemas['CalendarMonth']>('GET', `/players/${name(username)}/calendar?month=${month}&${filters}`, undefined, signal),
  matches: (username: string, game: string, filters: string, signal?: AbortSignal) => call<Schemas['Match']>('GET', `/players/${name(username)}/games/${name(game)}/match?${filters}`, undefined, signal),
  cover: (username: string, period: { from: string; to: string; tz: string }) => call<Schemas['CoverReply']>('POST', `/players/${name(username)}/cover`, period),
  sync: (username: string, older = 0) => call<Schemas['SyncReply']>('POST', `/players/${name(username)}/sync`, { older }),
  importPgn: (pgn: string) => call<Schemas['ImportedGame']>('POST', '/games/import-pgn', { pgn }),
  importedGames: (cursor?: string, signal?: AbortSignal) => call<GamePage>('GET', `/games/imported?limit=30${cursor ? `&cursor=${name(cursor)}` : ''}`, undefined, signal),
  game: (id: string, player?: string, signal?: AbortSignal) => call<GameDetail>('GET', `/games/${name(id)}${player ? `?player=${name(player)}` : ''}`, undefined, signal),
  analyze: (id: string, preset: Preset, force = false) => call<Schemas['AnalysisStarted']>('POST', `/games/${name(id)}/analyses`, { preset, force }),
  analysis: (id: string, signal?: AbortSignal) => call<Analysis>('GET', `/analyses/${name(id)}`, undefined, signal),
  cancel: (id: string) => call<Schemas['RunState']>('POST', `/analyses/${name(id)}/cancel`),
  removePlayer: (username: string) => call<Schemas['Deleted']>('DELETE', `/players/${name(username)}`),
  removeGame: (id: string) => call<Schemas['Deleted']>('DELETE', `/games/${name(id)}`),
  savedMoves: (game: string, signal?: AbortSignal) => call<Schemas['SavedMoves']>('GET', `/saved-moves?gameId=${name(game)}`, undefined, signal),
  saveMove: (gameId: string, ply: number, note: string) => call<SavedMove>('POST', '/saved-moves', { gameId, ply, note }),
  removeSaved: (id: number) => call<Schemas['Deleted']>('DELETE', `/saved-moves/${id}`),
  tools: (signal?: AbortSignal) => call<Schemas['ToolCatalog']>('GET', '/tools', undefined, signal),
  runTool: (tool: string, body: ToolRunRequest) => call<ToolRun>('POST', `/tools/${name(tool)}/runs`, body),
  toolRun: (id: string, signal?: AbortSignal) => call<ToolRun>('GET', `/tool-runs/${name(id)}`, undefined, signal),
  cancelTool: (id: string) => call<ToolRun>('POST', `/tool-runs/${name(id)}/cancel`),
  gameToolRuns: (game: string, signal?: AbortSignal) => call<Schemas['ToolRuns']>('GET', `/games/${name(game)}/tool-runs`, undefined, signal),
  coach: (signal?: AbortSignal) => call<CoachStatus>('GET', '/coach', undefined, signal),
  ask: (body: CoachAsk) => call<CoachReply>('POST', '/coach/questions', body),
  answer: (id: string, signal?: AbortSignal) => call<CoachReply>('GET', `/coach/questions/${name(id)}`, undefined, signal),
  cancelAnswer: (id: string) => call<CoachReply>('POST', `/coach/questions/${name(id)}/cancel`),
  coachHistory: (query: { gameId?: string; player?: string }, signal?: AbortSignal) =>
    call<Schemas['CoachHistory']>('GET', `/coach/history?${new URLSearchParams(Object.entries(query).filter(([, v]) => v) as [string, string][])}`, undefined, signal),
  clearCoach: (query: { gameId?: string; player?: string } = {}) =>
    call<Schemas['Deleted']>('DELETE', `/coach/history?${new URLSearchParams(Object.entries(query).filter(([, v]) => v) as [string, string][])}`),
  coachExport: () => call<Schemas['CoachExport']>('GET', '/coach/export'),
  plan: (username: string, signal?: AbortSignal) => call<StudyPlan>('GET', `/players/${name(username)}/plan`, undefined, signal),
  practice: (username: string, signal?: AbortSignal) => call<Schemas['PracticeList']>('GET', `/players/${name(username)}/practice`, undefined, signal),
  buildPractice: (username: string) => call<Schemas['PracticeList']>('POST', `/players/${name(username)}/practice`),
  clearPractice: (username: string) => call<Schemas['Deleted']>('DELETE', `/players/${name(username)}/practice`),
  attempt: (item: string, move: string) => call<PracticeVerdict>('POST', `/practice/${name(item)}/attempts`, { move }),
  hint: (item: string) => call<Schemas['PracticeHint']>('POST', `/practice/${name(item)}/hint`),
  reveal: (item: string) => call<PracticeItem>('POST', `/practice/${name(item)}/reveal`),
};
