import { useQuery } from '@tanstack/react-query';
import { Link, useParams, useSearchParams } from 'react-router';
import { api, type ToolRun } from '@/api/client';
import { Failure, Preferences, SITE } from '@/components/ui';
import { type Key, useSettings, useStored } from '@/i18n';
import { isDay, zoneOf } from '@/lib/dates';
import { bareName, siteOf } from '@/lib/players';

interface Interval { mean: number; low: number | null; high: number | null; n: number }
interface Share { share: number; low: number; high: number; hits: number; n: number }
interface Played { gameId: string; endTime: number | null; accuracy: number | null; outcome: string }
interface Trends {
  games: Played[]; accuracy: Interval | null; acpl: Interval | null; errorsPerGame: Interval | null; phases: Record<string, Interval | null>;
  openings: { family: string; games: number; score: number; accuracy: number | null }[];
  selection: { reviewed: Record<string, number>; all: Record<string, number> | null; stored: number | null };
  motifs: { games: number; played: Record<string, number>; missed: Record<string, number> };
}
interface Style {
  moves: Record<string, Interval | Share | null> & { openings?: { families: number; top: { family: string; games: number }[] } } | null;
  quality: { accuracy: Interval | null; spread: number | null; blunders: Interval | null; n: number } | null;
  games: number; reviewed: number;
}
interface TimeUse { games: number; think: Interval | null; pressure: Interval | null; usedByTen: Interval | null; leftAtEnd: Interval | null; lostOnTime: Share | null; wonOnTime: Share | null }

const TIME_CLASSES = ['bullet', 'blitz', 'rapid', 'daily'] as const;
const STYLE = ['checks', 'captures', 'pawns', 'flank', 'enPrise', 'castled', 'castleMove', 'long', 'opposite', 'queensEarly', 'endgame', 'length'] as const;

/** Player tools run once per filter; their results are stored and reused until the player's games or reviews change. */
function usePlayerTool<T>(tool: string, username: string, settings: Record<string, unknown>) {
  const query = useQuery({ queryKey: ['player-tool', tool, username, settings], queryFn: () => api.runTool(tool, { player: username, settings }), staleTime: 60_000 });
  const run: ToolRun | undefined = query.data;
  const result = run?.result as { data: T; coverage: Record<string, number>; warnings: string[] } | null | undefined;
  return { query, run, data: run && ['completed', 'partial'].includes(run.status) ? result?.data ?? null : null, result };
}

function useFormat() {
  const { t, lang } = useSettings();
  const number = (v: number, digits = 1) => v.toLocaleString(lang, { maximumFractionDigits: digits });
  // Every measure here is a count, a time or a share, so an interval never goes below zero.
  const mean = (v: Interval | null | undefined, unit = '') => (!v ? '—' : `${number(v.mean)}${unit}${v.low !== null && v.high !== null ? ` (${number(Math.max(0, v.low))}–${number(v.high)}${unit})` : ''}`);
  const share = (v: Share | null | undefined) => (!v ? '—' : `${number(v.share * 100, 0)}% (${number(v.low * 100, 0)}–${number(v.high * 100, 0)}%)`);
  const count = (n: number) => t('dash.games', { n });
  return { number, mean, share, count };
}

export function Dashboard() {
  const { t } = useSettings();
  const { username = '' } = useParams();
  const name = username.toLowerCase();
  const [search, setSearch] = useSearchParams();
  const timeClass = search.get('timeClass') ?? 'all';
  const color = search.get('color') ?? 'both';
  const set = (key: string, value: string, fallback: string) => setSearch((old) => { const next = new URLSearchParams(old); if (value === fallback) next.delete(key); else next.set(key, value); return next; }, { replace: true });
  // The range is kept only when it makes sense: real days in order, ratings in order. Days stay text; the server turns them into moments.
  const [choice] = useStored('timezone', '');
  const day = (key: string) => { const v = search.get(key); return isDay(v) ? v : ''; };
  const rating = (key: string) => { const v = Number(search.get(key)); return Number.isInteger(v) && v > 0 && v <= 4000 ? v : 0; };
  const [from, to] = [day('from'), day('to')];
  const [ratingFrom, ratingTo] = [rating('ratingFrom'), rating('ratingTo')];
  const range = { ...(from && (!to || from <= to) ? { from } : {}), ...(to && (!from || from <= to) ? { to } : {}),
    ...(ratingFrom && (!ratingTo || ratingFrom <= ratingTo) ? { ratingFrom } : {}), ...(ratingTo && (!ratingFrom || ratingFrom <= ratingTo) ? { ratingTo } : {}) };
  const dated = from || to ? { ...range, tz: zoneOf(choice) } : range;
  const trends = usePlayerTool<Trends>('performance-trends', name, { timeClass, ...dated });
  const style = usePlayerTool<Style>('playing-style', name, { timeClass, color, ...dated });
  const time = usePlayerTool<TimeUse>('time-use', name, { timeClass, color, ...dated });
  const filtered = timeClass !== 'all' || color !== 'both' || from || to || ratingFrom || ratingTo;
  return (
    <div className="dashboard">
      <header className="top">
        <Link to="/" className="brand"><img src="/mark.svg" alt="" width="26" height="26" /><span>{SITE}</span></Link>
        <span className="who">@{bareName(name)}{siteOf(name) === 'lichess' ? ' · Lichess' : ''}</span>
        <span className="spacer" />
        <Link to={`/players/${encodeURIComponent(name)}/practice`} className="button quiet">{t('coach.practiceLink')}</Link>
        <Link to={`/players/${encodeURIComponent(name)}`} className="button quiet">{t('dash.back')}</Link>
        <Preferences />
      </header>
      <main className="dash-main">
        <h1>{t('dash.title')}</h1>
        <p className="muted">{t('dash.lead')}</p>
        <section className="filters dash-filters" aria-label={t('filter.title')}>
          <label htmlFor="dash-time">{t('filter.class')}
            <select id="dash-time" value={timeClass} onChange={(event) => set('timeClass', event.target.value, 'all')}>
              <option value="all">{t('filter.all')}</option>
              {TIME_CLASSES.map((name) => <option key={name} value={name}>{t(`class.${name}` as Key) || name}</option>)}
            </select>
          </label>
          <label htmlFor="dash-color">{t('filter.side')}
            <select id="dash-color" value={color} onChange={(event) => set('color', event.target.value, 'both')}>
              <option value="both">{t('filter.all')}</option>
              <option value="white">{t('side.white')}</option>
              <option value="black">{t('side.black')}</option>
            </select>
          </label>
          <label htmlFor="dash-from">{t('dash.from')}<input id="dash-from" type="date" value={from} max={to || undefined} onChange={(event) => set('from', event.target.value, '')} /></label>
          <label htmlFor="dash-to">{t('dash.to')}<input id="dash-to" type="date" value={to} min={from || undefined} onChange={(event) => set('to', event.target.value, '')} /></label>
          <label htmlFor="dash-rating-from">{t('dash.ratingFrom')}<input id="dash-rating-from" type="number" inputMode="numeric" min={1} max={4000} step={50} value={ratingFrom || ''} onChange={(event) => set('ratingFrom', event.target.value, '')} /></label>
          <label htmlFor="dash-rating-to">{t('dash.ratingTo')}<input id="dash-rating-to" type="number" inputMode="numeric" min={1} max={4000} step={50} value={ratingTo || ''} onChange={(event) => set('ratingTo', event.target.value, '')} /></label>
          {filtered && <button type="button" className="button small" onClick={() => setSearch(new URLSearchParams(), { replace: true })}>{t('dash.reset')}</button>}
          {(from || to || ratingFrom || ratingTo) ? <p className="muted small-text whole">{t('dash.rangeNote')}</p> : null}
          {color !== 'both' && <p className="muted small-text whole">{t('dash.colorNote')}</p>}
        </section>
        <div className="dash-grid">
          <Card title={t('dash.trends')} tool={trends}><TrendsView data={trends.data} coverage={trends.result?.coverage} /></Card>
          <Card title={t('dash.phases')} tool={trends} warnings={false}><Phases data={trends.data} /></Card>
          <Card title={t('dash.openings')} tool={trends} warnings={false}><Openings data={trends.data} all={style.data} /></Card>
          <Card title={t('dash.time')} tool={time}><Time data={time.data} /></Card>
          <Card title={t('dash.mistakes')} tool={trends} warnings={false}><Mistakes data={trends.data} quality={style.data?.quality ?? null} /></Card>
          <Card title={t('dash.style')} tool={style} wide><StyleView data={style.data} /></Card>
        </div>
      </main>
    </div>
  );
}

function Card({ title, tool, children, wide, warnings = true }: { title: string; tool: ReturnType<typeof usePlayerTool>; children: React.ReactNode; wide?: boolean; warnings?: boolean }) {
  const { t } = useSettings();
  const { query, run, result } = tool;
  const reason = run?.errorCode;
  const counts = (run?.result as { data?: Record<string, unknown> } | null)?.data;
  return (
    <section className={`dash-card ${wide ? 'wide' : ''}`} aria-label={title}>
      <h2>{title}</h2>
      {query.isLoading && <p role="status" className="muted">{t('app.loading')}</p>}
      {query.error && <Failure error={query.error} retry={() => void query.refetch()} />}
      {run && !['completed', 'partial'].includes(run.status) && (
        <p className="muted">{t(`reason.${reason}` as Key) || reason}{counts && typeof counts.games === 'number' ? ` ${t('dash.have', { n: counts.games, min: String(counts.minGames ?? '') })}` : ''}</p>
      )}
      {run && ['completed', 'partial'].includes(run.status) && children}
      {warnings && result?.warnings && result.warnings.length > 0 && <ul className="warnings">{result.warnings.map((w) => <li key={w}>{t(`warn.${w}` as Key) || w}</li>)}</ul>}
    </section>
  );
}

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return <div className="stat"><dt>{label}</dt><dd>{value}</dd>{note && <dd className="muted small-text">{note}</dd>}</div>;
}

function TrendsView({ data, coverage }: { data: Trends | null; coverage?: Record<string, number> }) {
  const { t } = useSettings();
  const { mean, count } = useFormat();
  if (!data) return null;
  const all = data.selection.all;
  return (
    <>
      <dl className="stats">
        <Stat label={t('metric.accuracy')} value={mean(data.accuracy, '%')} note={data.accuracy ? count(data.accuracy.n) : undefined} />
        <Stat label={t('metric.acpl')} value={mean(data.acpl)} />
        <Stat label={t('dash.errorsPerGame')} value={mean(data.errorsPerGame)} />
      </dl>
      <AccuracyChart games={data.games} />
      <p className="muted small-text">{t('dash.selection', { reviewed: coverage?.games ?? data.games.length, stored: data.selection.stored ?? '—' })}
        {all ? ` ${t('dash.outcomes', { win: data.selection.reviewed.win ?? 0, draw: data.selection.reviewed.draw ?? 0, loss: data.selection.reviewed.loss ?? 0, allWin: all.win ?? 0, allDraw: all.draw ?? 0, allLoss: all.loss ?? 0 })}` : ''}</p>
    </>
  );
}

/** Accuracy of each reviewed game in time order. One series, so no legend; every point names its value. */
function AccuracyChart({ games }: { games: Played[] }) {
  const { t, lang } = useSettings();
  const points = games.filter((g) => g.accuracy !== null).slice().reverse();
  if (points.length < 2) return null;
  const width = 320, height = 120, pad = 22;
  const x = (i: number) => pad + (i * (width - pad - 6)) / (points.length - 1);
  const y = (v: number) => 6 + ((100 - v) * (height - 6 - 16)) / 100;
  const path = points.map((g, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(g.accuracy!).toFixed(1)}`).join(' ');
  return (
    <figure className="chart">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={t('dash.chart')}>
        {[0, 50, 100].map((v) => <g key={v}><line x1={pad} x2={width - 6} y1={y(v)} y2={y(v)} className="grid" /><text x={pad - 4} y={y(v) + 3} className="axis" textAnchor="end">{v}</text></g>)}
        <path d={path} className="series" />
        {points.map((g, i) => (
          <circle key={g.gameId} cx={x(i)} cy={y(g.accuracy!)} r={4} className={`dot ${g.outcome}`}>
            <title>{`${g.endTime ? new Date(g.endTime * 1000).toLocaleDateString(lang) : ''} · ${g.accuracy!.toLocaleString(lang, { maximumFractionDigits: 1 })}% · ${t(`outcome.${g.outcome}` as Key)}`}</title>
          </circle>
        ))}
      </svg>
      <figcaption className="muted small-text">{t('dash.chart')}. {t('dash.hollow')}</figcaption>
    </figure>
  );
}

function Phases({ data }: { data: Trends | null }) {
  const { t } = useSettings();
  const { mean, count } = useFormat();
  if (!data) return null;
  return <dl className="stats">{(['opening', 'middlegame', 'endgame'] as const).map((p) => <Stat key={p} label={t(`phaseName.${p}`)} value={mean(data.phases[p], '%')} note={data.phases[p] ? count(data.phases[p]!.n) : t('dash.none')} />)}</dl>;
}

function Openings({ data, all }: { data: Trends | null; all: Style | null }) {
  const { t } = useSettings();
  const { number } = useFormat();
  if (!data) return null;
  return (
    <>
      <table className="compare">
        <caption className="small-text">{t('dash.reviewedOpenings')}</caption>
        <thead><tr><th scope="col">{t('dash.family')}</th><th scope="col">{t('metric.games')}</th><th scope="col">{t('dash.score')}</th><th scope="col">{t('metric.accuracy')}</th></tr></thead>
        <tbody>{data.openings.slice(0, 6).map((o) => <tr key={o.family}><th scope="row">{o.family === 'unknown' ? t('tools.noName') : o.family}</th><td>{o.games}</td><td>{number(o.score * 100, 0)}%</td><td>{o.accuracy === null ? '—' : `${number(o.accuracy)}%`}</td></tr>)}</tbody>
      </table>
      {all?.moves?.openings && <p className="muted small-text">{t('dash.allOpenings', { n: all.moves.openings.families, list: all.moves.openings.top.map((o) => `${o.family} (${o.games})`).join(', ') })}</p>}
    </>
  );
}

function Time({ data }: { data: TimeUse | null }) {
  const { t } = useSettings();
  const { mean, share, count } = useFormat();
  if (!data) return null;
  return (
    <dl className="stats">
      <Stat label={t('clock.average')} value={mean(data.think, ' s')} note={count(data.games)} />
      <Stat label={t('dash.pressure')} value={mean(data.pressure, '%')} />
      <Stat label={t('dash.usedByTen')} value={mean(data.usedByTen, '%')} />
      <Stat label={t('dash.leftAtEnd')} value={mean(data.leftAtEnd, '%')} />
      <Stat label={t('dash.lostOnTime')} value={share(data.lostOnTime)} note={data.lostOnTime ? t('dash.ofLosses', { n: data.lostOnTime.n }) : undefined} />
    </dl>
  );
}

function Mistakes({ data, quality }: { data: Trends | null; quality: Style['quality'] }) {
  const { t } = useSettings();
  const { mean } = useFormat();
  if (!data) return null;
  const missed = Object.entries(data.motifs.missed).sort((a, b) => b[1] - a[1]);
  return (
    <>
      <dl className="stats">
        <Stat label={t('dash.errorsPerGame')} value={mean(data.errorsPerGame)} />
        <Stat label={t('dash.blunders')} value={mean(quality?.blunders)} note={quality ? t('dash.games', { n: quality.n }) : t('dash.needReviewed')} />
        <Stat label={t('dash.spread')} value={quality?.spread === null || quality?.spread === undefined ? '—' : `${quality.spread}`} />
      </dl>
      {data.motifs.games === 0 ? <p className="muted small-text">{t('dash.noMotifs')}</p> : (
        <p className="small-text">{t('dash.missedMotifs', { n: data.motifs.games })} {missed.length ? missed.map(([m, n]) => `${t(`motif.${m}` as Key) || m} (${n})`).join(', ') : t('dash.none')}</p>
      )}
    </>
  );
}

function StyleView({ data }: { data: Style | null }) {
  const { t } = useSettings();
  const { mean, share } = useFormat();
  if (!data?.moves) return <p className="muted">{t('reason.TOO_FEW_GAMES')}</p>;
  const moves = data.moves;
  return (
    <>
      <dl className="stats">
        {STYLE.map((key) => {
          const v = moves[key];
          const text = !v ? '—' : 'share' in v ? share(v) : mean(v, ['checks', 'captures', 'pawns'].includes(key) ? '' : '');
          return <Stat key={key} label={t(`style.${key}` as Key)} value={text} note={v ? t('dash.games', { n: v.n }) : undefined} />;
        })}
      </dl>
    </>
  );
}
