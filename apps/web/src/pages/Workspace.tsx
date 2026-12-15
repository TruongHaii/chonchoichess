import { useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router';
import { api } from '@/api/client';
import { useReview } from '@/api/useReview';
import { Dialog, Failure, IconButton, Preferences, SITE } from '@/components/ui';
import { BoardPanel } from '@/features/board/BoardPanel';
import { History } from '@/features/history/History';
import { ReviewPanel } from '@/features/review/ReviewPanel';
import { useSettings, useStored } from '@/i18n';
import type { Line } from '@/lib/chess';
import { bareName, siteOf } from '@/lib/players';
import { MarksProvider } from '@/features/board/marks';
import { usePublic } from '@/lib/site';

function useNarrow(width: number) {
  const query = `(max-width: ${width}px)`;
  const [narrow, set] = useState(() => matchMedia(query).matches);
  useEffect(() => {
    const media = matchMedia(query);
    const change = () => set(media.matches);
    change();
    media.addEventListener('change', change);
    return () => media.removeEventListener('change', change);
  }, [query]);
  return narrow;
}

export function Workspace({ username }: { username: string | null }) {
  const { t } = useSettings();
  const [search, setSearch] = useSearchParams();
  const [collapsed, setCollapsed] = useStored('collapsed', false);
  const narrow = useNarrow(1100);
  const location = useLocation();
  const [drawer, setDrawer] = useState(narrow && location.state?.sidebarOpen === true);  // a switch of the list keeps it open on a phone
  const gameId = search.get('game');
  const detail = useQuery({ queryKey: ['game', gameId, username], queryFn: ({ signal }) => api.game(gameId!, username ?? undefined, signal), enabled: !!gameId });
  const review = useReview(detail.data);
  const [variation, setVariation] = useState<{ game: string; line: Line } | null>(null);

  const total = detail.data?.moves.length ?? 0;
  const wanted = Number(search.get('ply') ?? 0);
  const ply = Number.isInteger(wanted) ? Math.max(0, Math.min(total, wanted)) : 0;  // the one selected position, kept in the address
  const line = variation && variation.game === gameId ? variation.line : null;

  const select = (next: { game?: string; ply: number }) => {
    setVariation(null);
    setSearch((old) => {
      const params = new URLSearchParams(old);
      if (next.game) params.set('game', next.game);
      params.set('ply', String(next.ply));
      return params;
    }, { replace: !next.game });
  };
  const publicSite = usePublic();  // the resource page shows the owner's Mac
  const open = (game: string) => { setDrawer(false); if (game !== gameId) select({ game, ply: 0 }); };

  const history = <History username={username} selected={gameId} onSelect={open} />;
  const showList = !narrow && !collapsed;
  return (
    <MarksProvider>
    <div className={`workspace ${showList ? '' : 'no-list'}`}>
      <a className="skip" href="#board">{t('app.skip')}</a>
      <header className="top">
        <IconButton icon="menu" label={t('app.menu')} pressed={narrow ? drawer : !collapsed} onClick={() => (narrow ? setDrawer(true) : setCollapsed(!collapsed))} />
        <Link to="/" className="brand"><img src="/mark.svg" alt="" width="26" height="26" /><span>{SITE}</span></Link>
        <span className="who">{username === null ? t('history.study') : `@${bareName(username)}${siteOf(username) === 'lichess' ? ' · Lichess' : ''}`}</span>
        <span className="spacer" />
        {username !== null && <Link to={`/players/${encodeURIComponent(username)}/dashboard`} className="button quiet dash-link" aria-label={t('dash.open')} title={t('dash.open')}><svg className="dash-icon" viewBox="0 0 16 16" aria-hidden="true"><path d="M2 14V9m4 5V5m4 9V7m4 7V2" /></svg><span className="dash-text">{t('dash.open')}</span></Link>}
        {!publicSite && <Link to="/resources" className="button quiet dash-link" aria-label={t('res.open')} title={t('res.open')}><svg className="dash-icon" viewBox="0 0 16 16" aria-hidden="true"><rect x="3" y="3" width="10" height="10" rx="1" /><path d="M6 1v2m4-2v2M6 13v2m4-2v2M1 6h2m-2 4h2m10-4h2m-2 4h2" /></svg><span className="dash-text">{t('res.open')}</span></Link>}
        <Link to="/" className="button quiet">{t('app.change')}</Link>
        <Preferences />
      </header>
      {showList && <aside className="left" aria-label={t('history.title')}>{history}</aside>}
      {narrow && drawer && <Dialog title={t('history.title')} onClose={() => setDrawer(false)}>{history}</Dialog>}
      <main className="center">
        {!gameId && <div className="empty"><h1>{t('board.pick')}</h1><p className="muted">{t('board.pickHint')}</p>{narrow && <button type="button" className="button primary" onClick={() => setDrawer(true)}>{t('history.title')}</button>}</div>}
        {detail.isLoading && <p role="status" className="muted empty">{t('app.loading')}</p>}
        {detail.error && <div className="empty"><p>{t('board.error')}</p><Failure error={detail.error} retry={() => void detail.refetch()} /></div>}
        {detail.data && <BoardPanel key={detail.data.game.id} detail={detail.data} run={review.run} ply={ply} onPly={(next) => select({ ply: next })} line={line} onLine={(next) => setVariation(next && gameId ? { game: gameId, line: next } : null)} />}
      </main>
      <aside className="right" aria-label={t('analysis.title')}>
        {detail.data && <ReviewPanel key={detail.data.game.id} detail={detail.data} review={review} ply={ply} onPly={(next) => select({ ply: next })} onLine={(next) => setVariation(next && gameId ? { game: gameId, line: next } : null)} />}
        <footer className="muted small-text">{t('app.about')}</footer>
      </aside>
    </div>
    </MarksProvider>
  );
}
