import { type InfiniteData, useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { api, ApiError, type GameCard, type GamePage } from '@/api/client';
import { useNavigate } from 'react-router';
import { PgnDialog } from '@/components/PgnDialog';
import { Dialog, Failure, Icon, IconButton, Notice } from '@/components/ui';
import { type Key, store, stored, useSettings, useStored } from '@/i18n';

/** Local midnight to local midnight, which is 23 or 25 hours apart when the clocks change. Half-typed years are no day yet. */
export function dayRange(day: string) {
  if (!/^(19[7-9]\d|2\d{3})-\d\d-\d\d$/.test(day)) return undefined;
  const [year, month, date] = day.split('-').map(Number) as [number, number, number];
  const start = new Date(year, month - 1, date).getTime() / 1000, end = new Date(year, month - 1, date + 1).getTime() / 1000;
  return start >= 0 ? { start, end } : undefined;
}

/** A link to a player nobody opened here before still works: the import runs first. */
async function firstPage(username: string, cursor: string | undefined, signal: AbortSignal, day: string): Promise<GamePage> {
  const range = dayRange(day);
  try {
    return await api.games(username, cursor, signal, range);
  } catch (error) {
    if (!(error instanceof ApiError) || error.code !== 'PLAYER_NOT_IMPORTED') throw error;
    await api.importPlayer(username);
    return api.games(username, cursor, signal, range);
  }
}

export function useGames(username: string | null, day = '') {
  return useInfiniteQuery({
    queryKey: ['games', username, day],
    queryFn: ({ pageParam, signal }) => (username === null ? api.importedGames(pageParam, signal) : firstPage(username, pageParam, signal, day)),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => page.nextCursor ?? undefined,
    // Only the open game has live events. The others are asked about while one of them waits or runs.
    refetchInterval: ({ state }) => (unique(state.data).some((game) => game.review === 'queued' || game.review === 'running') ? 2000 : false),
  });
}

/** Pages can overlap after a refresh. Each game is shown once. */
export const unique = (data?: InfiniteData<GamePage>): GameCard[] => [...new Map((data?.pages ?? []).flatMap((page) => page.items).map((game) => [game.id, game])).values()];

export function History({ username, selected, onSelect }: { username: string | null; selected: string | null; onSelect: (id: string) => void }) {
  const { t, lang } = useSettings();
  const client = useQueryClient();
  const [pgn, setPgn] = useState(false);
  const navigate = useNavigate();
  const [typed, setDate] = useStored<string>('historyDay.' + username, '');
  const date = username !== null && dayRange(typed) ? typed : '';
  const switchTo = (path: string) => void navigate(path, { state: { sidebarOpen: true } });
  const games = useGames(username, date);
  const found = games.isSuccess;
  useEffect(() => { if (username && found) store('lastHistoryPlayer', username); }, [username, found]);  // a name with a typing error is not worth a return
  const list = unique(games.data);
  const coverage = games.data?.pages.at(-1)?.coverage;
  const sync = useMutation({ mutationFn: (older: number) => api.sync(username!, older), onSuccess: () => {
    client.setQueryData(['offline', username], false);
    return client.invalidateQueries({ queryKey: ['games', username] });
  } });
  const skipped = Object.entries(coverage?.skipped ?? {}).filter(([reason]) => ['variant', 'unfinished', 'invalid'].includes(reason)).map(([reason, n]) => t(`history.${reason}` as Key, { n }));
  const offline = username !== null && client.getQueryData(['offline', username]) === true && !sync.isSuccess;

  return (
    <div className="history">
      <div className="source-switch" role="group" aria-label={t('history.source')}>
        <button type="button" aria-pressed={!!username} onClick={() => {
          if (username) return;
          const last = stored('lastHistoryPlayer', '');
          switchTo(last ? '/players/' + encodeURIComponent(last) : '/');
        }}>{t('history.playerTab')}</button>
        <button type="button" aria-pressed={!username} onClick={() => {
          if (username) switchTo('/study');
        }}>{t('history.pgnTab')}</button>
      </div>
      <div className="row history-head">
        <h2>{t(username === null ? 'history.study' : 'history.title')}</h2>
        {username !== null && <IconButton icon="refresh" label={t('history.refresh')} onClick={() => sync.mutate(0)} disabled={sync.isPending} />}
      </div>
      {username && <div className="sidebar-day"><label htmlFor="history-day">{t('history.day')}</label>
        <input id="history-day" type="date" min="1970-01-02" value={typed} onChange={(event) => setDate(event.target.value)} />
        {typed && <button type="button" className="link" onClick={() => setDate('')}>{t('history.allDays')}</button>}
      </div>}
      {username === null && <button type="button" className="button quiet wide" onClick={() => setPgn(true)}>{t('entry.pgn')}</button>}
      {offline && <Notice>{t('history.offline')}</Notice>}
      {games.isLoading && <p role="status" className="muted">{username === null ? t('app.loading') : t('history.importing', { name: username })}</p>}
      {games.error && <Failure error={games.error} retry={() => void games.refetch()} />}
      {games.data && list.length === 0 && <p className="muted">{t(username === null ? 'history.emptyStudy' : date ? 'history.emptyDay' : 'history.empty')}</p>}
      <ul className="cards">
        {list.map((game) => <li key={game.id}><Card game={game} selected={game.id === selected} onSelect={() => onSelect(game.id)} /></li>)}
      </ul>
      {sync.error && <Failure error={sync.error} retry={() => sync.mutate(sync.variables ?? 0)} />}
      {games.data && (games.hasNextPage
        ? <button type="button" className="button wide" onClick={() => void games.fetchNextPage()} disabled={games.isFetchingNextPage}>{t('history.more')}</button>
        : !date && coverage?.hasOlder
          ? <button type="button" className="button wide" onClick={() => sync.mutate(1)} disabled={sync.isPending}>{t(sync.isPending ? 'app.loading' : 'history.moreMonth')}</button>
          : list.length > 0 && <p className="muted small-text">{t('history.end')}</p>)}
      {skipped.length > 0 && <p className="muted small-text">{t('history.skipped', { list: skipped.join(', ') })}</p>}
      {coverage?.lastSyncedAt && <p className="muted small-text">{t('history.synced', { time: new Date(coverage.lastSyncedAt).toLocaleString(lang) })}</p>}
      <LocalData username={username} selected={selected} />
      {pgn && <PgnDialog onClose={() => setPgn(false)} onImported={(id) => { setPgn(false); if (username) void navigate('/study?game=' + encodeURIComponent(id)); else onSelect(id); }} />}
    </div>
  );
}

function LocalData({ username, selected }: { username: string | null; selected: string | null }) {
  const { t } = useSettings();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [asking, setAsking] = useState(false);
  const player = username !== null;
  const name = username ?? '';
  const remove = useMutation({
    mutationFn: () => (player ? api.removePlayer(username) : api.removeGame(selected!)),
    onSuccess: () => {
      setAsking(false);
      if (player) {
        store('recent', stored<string[]>('recent', []).filter((other) => other !== username));
        if (stored('lastHistoryPlayer', '') === username) store('lastHistoryPlayer', '');
        store('historyDay.' + username, '');
        client.clear();
        void navigate('/');
      } else {
        void navigate('/study');
        void client.invalidateQueries({ queryKey: ['games', null] });
      }
    },
  });
  return (
    <details className="local-data small-text">
      <summary>{t('data.title')}</summary>
      <a className="button quiet small" href="/api/v1/export" download>{t('data.export')}</a>
      {(player || selected) && <button type="button" className="button quiet small" onClick={() => setAsking(true)}>{player ? t('data.removePlayer', { name }) : t('data.removeGame')}</button>}
      {asking && (
        <Dialog title={player ? t('data.removePlayer', { name }) : t('data.removeGame')} onClose={() => setAsking(false)}>
          <p>{player ? t('data.confirmPlayer', { name }) : t('data.confirmGame')}</p>
          {remove.error && <Failure error={remove.error} />}
          <footer>
            <button type="button" className="button quiet" onClick={() => setAsking(false)}>{t('pgn.cancel')}</button>
            <button type="button" className="button danger" disabled={remove.isPending} onClick={() => remove.mutate()}>{t('data.remove')}</button>
          </footer>
        </Dialog>
      )}
    </details>
  );
}

function Card({ game, selected, onSelect }: { game: GameCard; selected: boolean; onSelect: () => void }) {
  const { t, lang } = useSettings();
  const rival = game.playerColor && (game.playerColor === 'white' ? game.black : game.white);
  const rating = (value: number | null) => value ?? '—';
  return (
    <div className={`card ${selected ? 'selected' : ''}`}>
      <button type="button" className="card-main" aria-current={selected || undefined} onClick={onSelect}>
        {rival ? (
          <span className="row"><strong className="name">{rival.name}</strong><span className="muted number">{rating(rival.rating)}</span></span>
        ) : (
          <strong className="name">{game.white.name} – {game.black.name}</strong>
        )}
        <span className="row">
          {game.outcome ? <span className={`outcome ${game.outcome}`}>{t(`outcome.${game.outcome}`)}</span> : <span className="number">{game.result.replace('1/2-1/2', '½–½')}</span>}
          <span className="muted">{t(`end.${game.termination}` as Key) || t('end.unknown')}</span>
        </span>
        <span className="row muted small-text">
          {game.playerColor && <span><i className={`disc ${game.playerColor}`} aria-hidden="true" />{t('side.plays', { side: t(`side.${game.playerColor}`) })}</span>}
          {game.timeClass && <span>{`class.${game.timeClass}` in CLASSES ? t(`class.${game.timeClass}` as Key) : game.timeClass}</span>}
          {game.endTime && <time dateTime={game.endTime}>{new Date(game.endTime).toLocaleString(lang, { dateStyle: 'short', timeStyle: 'short' })}</time>}
        </span>
        <span className={`review-state small-text ${game.review}`}>{t(`review.${game.review}`)}</span>
      </button>
      {game.url && <a className="card-link" href={game.url} target="_blank" rel="noreferrer noopener" aria-label={t('history.open')} title={t('history.open')}><Icon name="out" /></a>}
    </div>
  );
}

const CLASSES = { 'class.rapid': 1, 'class.blitz': 1, 'class.bullet': 1, 'class.daily': 1 };
