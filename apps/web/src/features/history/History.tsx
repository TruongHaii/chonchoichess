import { type InfiniteData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { api, ApiError, type GameCard, type GamePage } from '@/api/client';
import { Link, useNavigate } from 'react-router';
import { PgnDialog } from '@/components/PgnDialog';
import { Dialog, Failure, Icon, IconButton, Notice } from '@/components/ui';
import { type Key, store, stored, useSettings, useStored } from '@/i18n';
import { dayIn, showDay, zoneOf } from '@/lib/dates';
import { Calendar } from './Calendar';
import { FilterPanel } from './FilterPanel';
import { CLASSES, daysOf, type Filters, PERIODS, query, toText, useFilters } from './filters';
import { useCover } from './useCover';
import { bareName, siteName, siteOf } from '@/lib/players';
import { usePublic } from '@/lib/site';

/** A link to a player nobody opened here before still works: the import runs first. */
async function firstPage(username: string, filters: string, cursor: string | undefined, signal: AbortSignal): Promise<GamePage> {
  try {
    return await api.games(username, filters, cursor, signal);
  } catch (error) {
    if (!(error instanceof ApiError) || error.code !== 'PLAYER_NOT_IMPORTED') throw error;
    await api.importPlayer(username);
    return api.games(username, filters, cursor, signal);
  }
}

export function useGames(username: string | null, filters = '') {
  return useInfiniteQuery({
    queryKey: ['games', username, 'list', filters],
    queryFn: ({ pageParam, signal }) => (username === null ? api.importedGames(pageParam, signal) : firstPage(username, filters, pageParam, signal)),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => page.nextCursor ?? undefined,
    // Only the open game has live events. The others are asked about while one of them waits or runs.
    refetchInterval: ({ state }) => (unique(state.data).some((game) => game.review === 'queued' || game.review === 'running') ? 2000 : false),
  });
}

/** Pages can overlap after a refresh. Each game is shown once. */
export const unique = (data?: InfiniteData<GamePage>): GameCard[] => [...new Map((data?.pages ?? []).flatMap((page) => page.items).map((game) => [game.id, game])).values()];

export function History({ username, selected, onSelect }: { username: string | null; selected: string | null; onSelect: (id: string) => void }) {
  const site = siteName(siteOf(username ?? ''));
  const { t, lang } = useSettings();
  const client = useQueryClient();
  const [pgn, setPgn] = useState(false);
  const navigate = useNavigate();
  const [filters, setFilters] = useFilters(username);
  const [choice, setZone] = useStored('timezone', '');
  const zone = zoneOf(choice), today = dayIn(zone);
  const days = daysOf(filters, today);
  const [calendar, setCalendar] = useStored('calendarOpen', false);
  const [panel, setPanel] = useState(false);
  const asked = query(filters, zone, days);
  const switchTo = (path: string) => void navigate(path, { state: { sidebarOpen: true } });
  const games = useGames(username, username === null ? '' : asked);
  const [found, setFound] = useState(false);  // stays, so that the calendar keeps its place and the focus while another list loads
  useEffect(() => { if (games.isSuccess) setFound(true); }, [games.isSuccess]);
  useEffect(() => { if (username && found) store('lastHistoryPlayer', username); }, [username, found]);  // a name with a typing error is not worth a return
  const list = unique(games.data);
  const newest = games.data?.pages.at(-1);
  const coverage = newest?.coverage, totals = newest?.totals, period = newest?.period;
  const cover = useCover(username ?? '', username === null ? null : days, zone, period ? !period.complete : false);
  const { sort, ...limits } = filters;
  const limited = toText(limits) !== '';
  const inside = useQuery({ queryKey: ['games', username, 'match', selected, asked], queryFn: ({ signal }) => api.matches(username!, selected!, query(limits, zone, days), signal), enabled: username !== null && !!selected && limited && found });
  const setDays = (next: { from: string; to: string } | null) => setFilters({ ...filters, when: undefined, from: undefined, to: undefined, ...next });
  const clear = () => setFilters(sort ? { sort } : {});
  const sync = useMutation({ mutationFn: (older: number) => api.sync(username!, older), onSuccess: () => {
    client.setQueryData(['offline', username], false);
    return client.invalidateQueries({ queryKey: ['games', username] });
  } });
  const groups: [string, GameCard[]][] = [];  // the list is sorted, so each day is one stretch
  for (const game of list) {
    const day = username !== null && game.endTime ? dayIn(zone, game.endTime) : '', last = groups.at(-1);
    if (last?.[0] === day) last[1].push(game); else groups.push([day, [game]]);
  }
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
        {username !== null && <div className="row head-tools">
          <IconButton icon="refresh" label={t('history.refresh')} onClick={() => sync.mutate(0)} disabled={sync.isPending} />
          <select aria-label={t('filter.class')} value={filters.timeClass ?? ''} onChange={(event) => setFilters({ ...filters, timeClass: (event.target.value || undefined) as Filters['timeClass'] })}>
            <option value="">{t('filter.all')}</option>
            {CLASSES.map((name) => <option key={name} value={name}>{t(`class.${name}`)}</option>)}
          </select>
        </div>}
      </div>
      {username !== null && <>
        <div className="row period">
          <IconButton icon="calendar" label={t('calendar.title')} pressed={calendar} onClick={() => setCalendar(!calendar)} />
          <select aria-label={t('period.title')} value={filters.when ?? (days ? 'custom' : '')} onChange={(event) => setFilters({ ...filters, from: undefined, to: undefined, when: (event.target.value || undefined) as Filters['when'] })}>
            <option value="">{t('history.allDays')}</option>
            {PERIODS.map((name) => <option key={name} value={name}>{t(`period.${name}`)}</option>)}
            {!filters.when && days && <option value="custom">{days.from === days.to ? showDay(days.from, lang) : `${showDay(days.from, lang)} – ${showDay(days.to, lang)}`}</option>}
          </select>
          <IconButton icon="filter" label={t('filter.title')} pressed={panel} onClick={() => setPanel(!panel)} />
        </div>
        {calendar && found && <Calendar username={username} filters={filters} zone={zone} days={days} today={today} onDays={setDays} />}
        {panel && <FilterPanel filters={filters} onChange={setFilters} zone={choice} onZone={setZone} />}
        {(limited || sort) && <button type="button" className="link reset" onClick={() => setFilters({})}>{t('filter.reset')}</button>}
        {totals && period && <p className="totals small-text" role="status">
          <strong>{t(period.complete ? 'totals.all' : 'totals.some', { n: totals.total })}</strong>{totals.total > 0 && <> · {t('totals.split', { wins: totals.wins, draws: totals.draws, losses: totals.losses })}</>}
        </p>}
        {days && cover.isFetching && <p role="status" className="muted small-text">{t('cover.loading')}</p>}
        {days && cover.error && <Failure error={cover.error} retry={() => void cover.refetch()} />}
        {days && !cover.isFetching && !cover.error && !!cover.data?.remaining && <button type="button" className="button wide" onClick={() => void cover.refetch()}>{t('cover.more', { n: cover.data.remaining })}</button>}
        {inside.data?.matches === false && <Notice action={<button type="button" className="button small" onClick={clear}>{t('filter.clear')}</button>}>{t('filter.outside')}</Notice>}
      </>}
      {username === null && <button type="button" className="button quiet wide" onClick={() => setPgn(true)}>{t('entry.pgn')}</button>}
      {offline && <Notice>{t('history.offline', { site })}</Notice>}
      {games.isLoading && <p role="status" className="muted">{username === null || found ? t('app.loading') : t('history.importing', { name: bareName(username ?? '') })}</p>}
      {games.error && <Failure error={games.error} retry={() => void games.refetch()} />}
      {games.data && list.length === 0 && !(days && cover.isFetching) && <p className="muted">{t(username === null ? 'history.emptyStudy' : period && !period.complete ? 'history.emptySoFar' : limited ? 'history.emptyFilter' : 'history.empty')}</p>}
      {groups.map(([day, items], index) => (
        <section key={day || 'all'} className="day-group">
          {day && <h3><span>{showDay(day, lang, { weekday: 'long', day: 'numeric', month: 'numeric', year: 'numeric' })}</span>
            {(index < groups.length - 1 || !games.hasNextPage) && <span className="muted number">{t('calendar.games', { n: items.length })}</span>}</h3>}
          <ul className="cards">
            {items.map((game) => <li key={game.id}><Card game={game} zone={zone} selected={game.id === selected} onSelect={() => onSelect(game.id)} /></li>)}
          </ul>
        </section>
      ))}
      {sync.error && <Failure error={sync.error} retry={() => sync.mutate(sync.variables ?? 0)} />}
      {games.data && (games.hasNextPage
        ? <button type="button" className="button wide" onClick={() => void games.fetchNextPage()} disabled={games.isFetchingNextPage}>{t('history.more')}</button>
        : !days && coverage?.hasOlder
          ? <button type="button" className="button wide" onClick={() => sync.mutate(1)} disabled={sync.isPending}>{t(sync.isPending ? 'app.loading' : 'history.moreMonth')}</button>
          : list.length > 0 && <p className="muted small-text">{t('history.end')}</p>)}
      {skipped.length > 0 && <p className="muted small-text">{t('history.skipped', { list: skipped.join(', ') })}</p>}
      {coverage?.lastSyncedAt && <p className="muted small-text">{t('history.synced', { site, time: new Date(coverage.lastSyncedAt).toLocaleString(lang, { timeZone: zone }) })}</p>}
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
  const open = usePublic();
  const player = username !== null;
  const name = username ?? '';
  const remove = useMutation({
    mutationFn: () => (player ? api.removePlayer(username) : api.removeGame(selected!)),
    onSuccess: () => {
      setAsking(false);
      if (player) {
        store('recent', stored<string[]>('recent', []).filter((other) => other !== username));
        if (stored('lastHistoryPlayer', '') === username) store('lastHistoryPlayer', '');
        store('filters.' + username, '');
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
      <summary>{t(open ? 'data.titlePublic' : 'data.title')}</summary>
      {/* On the public site the data is shared: no full export, and a player is never deleted, only one's own PGN game. */}
      {open && <p className="muted">{t('data.public')} <Link to="/privacy">{t('privacy.title')}</Link></p>}
      {!open && <a className="button quiet small" href="/api/v1/export" download>{t('data.export')}</a>}
      {((player && !open) || (!player && selected)) && <button type="button" className="button quiet small" onClick={() => setAsking(true)}>{player ? t('data.removePlayer', { name }) : t('data.removeGame')}</button>}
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

function Card({ game, zone, selected, onSelect }: { game: GameCard; zone: string; selected: boolean; onSelect: () => void }) {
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
          {game.timeClass && <span>{t(`class.${game.timeClass}` as Key) || game.timeClass}</span>}
          {game.endTime && <time dateTime={game.endTime}>{new Date(game.endTime).toLocaleString(lang, { dateStyle: 'short', timeStyle: 'short', timeZone: zone })}</time>}
        </span>
        <span className={`review-state small-text ${game.review}`}>{t(`review.${game.review}`)}</span>
      </button>
      {game.url && <a className="card-link" href={game.url} target="_blank" rel="noreferrer noopener" aria-label={t('history.open', { site: game.source === 'lichess' ? 'Lichess' : 'Chess.com' })} title={t('history.open', { site: game.source === 'lichess' ? 'Lichess' : 'Chess.com' })}><Icon name="out" /></a>}
    </div>
  );
}
