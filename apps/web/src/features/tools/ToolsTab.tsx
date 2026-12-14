import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { api, type GameDetail, type ToolCard, type ToolRun } from '@/api/client';
import { Failure } from '@/components/ui';
import { type Key, useSettings } from '@/i18n';
import type { Line } from '@/lib/chess';
import { outcome, Result, useShow } from './Result';
import { ACTIVE, useToolRun } from './useToolRun';

interface Props { detail: GameDetail; ply: number; onPly: (ply: number) => void; onLine: (line: Line | null) => void }

/** Groups of tools for one kind of question. A set lists only its tools and can run all of them that are installed. */
const SETS: Record<string, string[]> = { deep: ['deep-check'], multi: ['engine-comparison', 'tablebase'], human: ['human-difficulty'] };

/** Every game and move tool with its method, cost and limits. Player tools live on the player page. */
export function ToolsTab({ detail, ply, onPly, onLine }: Props) {
  const { t } = useSettings();
  const catalog = useQuery({ queryKey: ['tools'], queryFn: ({ signal }) => api.tools(signal), staleTime: 30_000 });
  const [scope, setScope] = useState<'game' | 'move'>('game');
  const [set, setSet] = useState('all');
  const [go, setGo] = useState(0);  // counts "run the set" presses and never goes back, so a change of filter starts nothing
  const atMove = scope === 'move' && ply > 0;
  if (catalog.error) return <Failure error={catalog.error} retry={() => void catalog.refetch()} />;
  if (!catalog.data) return <p role="status" className="muted">{t('app.loading')}</p>;
  const tools = catalog.data.tools.filter((tool) => tool.scope.includes(atMove ? 'move' : 'game') && (set === 'all' || SETS[set]!.includes(tool.id)));
  const missing = set === 'all' ? [] : catalog.data.tools.filter((tool) => SETS[set]!.includes(tool.id) && !tool.available);
  return (
    <div className="tools">
      <div className="segmented small" role="radiogroup" aria-label={t('tools.scope')}>
        {(['game', 'move'] as const).map((name) => (
          <label key={name}><input type="radio" name="tool-scope" checked={scope === name} disabled={name === 'move' && ply === 0} onChange={() => setScope(name)} />{t(`tools.scope.${name}`)}</label>
        ))}
      </div>
      {scope === 'move' && ply === 0 && <p className="muted small-text">{t('tools.pickMove')}</p>}
      <p className="muted small-text">{t('tools.lead')}</p>
      <div className="tool-sets">
        <label className="field"><span>{t('sets.title')}</span>
          <select value={set} onChange={(event) => setSet(event.target.value)}>
            {['all', ...Object.keys(SETS)].map((name) => <option key={name} value={name}>{t(`sets.${name}` as Key)}</option>)}
          </select>
        </label>
        {set !== 'all' && <button type="button" className="button small" disabled={tools.every((tool) => !tool.available)} onClick={() => setGo(go + 1)}>{t('sets.run')}</button>}
      </div>
      {missing.length > 0 && <p className="muted small-text">{t('sets.missing', { list: missing.map((tool) => t(`tool.${tool.id}` as Key) || tool.id).join(', ') })}</p>}
      {(['P0', 'P1'] as const).map((priority) => (
        <section key={priority} aria-label={t(`tools.${priority}`)}>
          <h3 className="tools-heading">{t(`tools.${priority}`)}</h3>
          {tools.filter((tool) => tool.priority === priority).map((tool) => (
            <Card key={`${tool.id}-${atMove ? ply : 'game'}`} tool={tool} detail={detail} ply={atMove ? ply : null} onPly={onPly} onLine={onLine} go={go} />
          ))}
        </section>
      ))}
      <Stored detail={detail} onPly={onPly} onLine={onLine} />
    </div>
  );
}

function Card({ tool, detail, ply, onPly, onLine, go = 0 }: { tool: ToolCard; ply: number | null; go?: number } & Omit<Props, 'ply'>) {
  const { t } = useSettings();
  const [values, setValues] = useState<Record<string, unknown>>({});
  const { run, start, cancel, error } = useToolRun(tool.id);
  const active = run && ACTIVE.includes(run.status);
  const changed = Object.fromEntries(Object.entries(values).filter(([k, v]) => v !== tool.settings[k]));
  const name = t(`tool.${tool.id}` as Key) || tool.id;
  const asked = useRef(go);
  useEffect(() => {  // "run the set" starts this card once, if it can run and is not running already
    if (go <= asked.current) return;
    asked.current = go;
    if (tool.available && !active && !start.isPending) start.mutate({ gameId: detail.game.id, ply, settings: changed });
  });
  return (
    <article className="tool-card" aria-label={name}>
      <header>
        <h4>{name}</h4>
        <span className={`tag cost-${tool.cost}`}>{t(`cost.${tool.cost}`)}</span>
        {tool.needsReview && <span className="tag">{t('tools.needsReview')}</span>}
      </header>
      {t(`ask.${tool.id}` as Key) && <p className="small-text"><strong>{t('tools.ask')}:</strong> {t(`ask.${tool.id}` as Key)}</p>}
      <p className="small-text">{t(`how.${tool.id}` as Key)}</p>
      {t(`ex.${tool.id}` as Key) && <p className="small-text example"><span className="muted">{t('tools.example')}:</span> {t(`ex.${tool.id}` as Key)}</p>}
      {!tool.available && <p className="muted small-text">{t(`reason.${tool.reason}` as Key) || tool.reason}{tool.setup ? ` ${t('tools.setup', { file: tool.setup })}` : ''}</p>}
      <details className="small-text">
        <summary>{t('tools.method')}</summary>
        <p>{tool.algorithm}</p>
        <p className="muted">{t('tools.version', { id: tool.id, version: tool.version })}</p>
      </details>
      {Object.keys(tool.settings).length > 0 && (
        <div className="tool-settings">
          {Object.entries(tool.settings).map(([key, fallback]) => (
            <label key={key}>
              <span>{t(`setting.${key}` as Key) || key}</span>
              <input type={typeof fallback === 'number' ? 'number' : 'text'} value={String(values[key] ?? fallback)}
                     onChange={(event) => setValues({ ...values, [key]: typeof fallback === 'number' ? Number(event.target.value) : event.target.value })} />
            </label>
          ))}
        </div>
      )}
      <div className="row">
        <button type="button" className="button small primary" disabled={!tool.available || start.isPending || !!active}
                onClick={() => start.mutate({ gameId: detail.game.id, ply, settings: changed })}>
          {t(run && !active ? 'tools.again' : 'tools.run')}
        </button>
        {active && <><span role="status" className="muted small-text">{t(`toolStatus.${run.status}`)}</span>
          <button type="button" className="button small" onClick={() => cancel.mutate(run.id)} disabled={cancel.isPending}>{t('analysis.cancel')}</button></>}
        {run?.cacheHit && <span className="muted small-text">{t('tools.cached')}</span>}
      </div>
      {error && <Failure error={error} />}
      {run && !active && <Result run={run} detail={detail} onPly={onPly} onLine={onLine} />}
    </article>
  );
}

/** Runs kept for this game. Two runs of one tool can be compared side by side. */
function Stored({ detail, onPly, onLine }: Omit<Props, 'ply'>) {
  const { t, lang } = useSettings();
  const { value, metric } = useShow();
  const client = useQueryClient();
  // Runs still going are listed too, so one started on another move can always be cancelled. The list follows them until they end.
  const runs = useQuery({ queryKey: ['tool-runs', detail.game.id], queryFn: ({ signal }) => api.gameToolRuns(detail.game.id, signal),
                          refetchInterval: (query) => (query.state.data?.items.some((run) => ACTIVE.includes(run.status)) ? 1000 : false) });
  const stop = useMutation({ mutationFn: (run: string) => api.cancelTool(run), onSettled: () => void client.invalidateQueries({ queryKey: ['tool-runs', detail.game.id] }) });
  const going = (runs.data?.items ?? []).filter((run) => ACTIVE.includes(run.status));
  const [chosen, setChosen] = useState<string[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const items = (runs.data?.items ?? []).filter((run) => !ACTIVE.includes(run.status));
  if (!items.length && !going.length) return null;
  const picked = chosen.map((id) => items.find((run) => run.id === id)).filter((run): run is ToolRun => !!run);
  const names = [...new Set(picked.flatMap((run) => outcome(run)?.metrics.map((m) => m.name) ?? []))];
  const toggle = (run: ToolRun) => {
    const same = chosen.filter((id) => items.find((item) => item.id === id)?.toolId === run.toolId);
    setChosen(chosen.includes(run.id) ? chosen.filter((id) => id !== run.id) : [...same.slice(-1), run.id]);
  };
  const shown = items.find((run) => run.id === open);
  return (
    <section className="stored-runs" aria-label={t('tools.stored')}>
      <h3 className="tools-heading">{t('tools.stored')}</h3>
      {going.length > 0 && (
        <ul className="tool-list">
          {going.map((run) => (
            <li key={run.id}>
              {t(`tool.${run.toolId}` as Key) || run.toolId}
              <span className="muted small-text"> {run.ply ? t('tools.atMove', { ply: run.ply }) : t('tools.scope.game')} · {t(`toolStatus.${run.status}`)}</span>
              <button type="button" className="button small" onClick={() => stop.mutate(run.id)} disabled={stop.isPending}>{t('analysis.cancel')}</button>
            </li>
          ))}
        </ul>
      )}
      {stop.error && <Failure error={stop.error} />}
      <p className="muted small-text">{t('tools.compareHint')}</p>
      <ul className="tool-list">
        {items.slice(0, 30).map((run) => (
          <li key={run.id}>
            <label><input type="checkbox" checked={chosen.includes(run.id)} onChange={() => toggle(run)} /> {t(`tool.${run.toolId}` as Key) || run.toolId}</label>
            <span className="muted small-text"> {run.ply ? t('tools.atMove', { ply: run.ply }) : t('tools.scope.game')} · {new Date(run.createdAt).toLocaleString(lang, { dateStyle: 'short', timeStyle: 'short' })} · {t(`toolStatus.${run.status}`)}</span>
            <button type="button" className="link" onClick={() => setOpen(open === run.id ? null : run.id)}>{t(open === run.id ? 'tools.hide' : 'tools.show')}</button>
          </li>
        ))}
      </ul>
      {shown && <Result run={shown} detail={detail} onPly={onPly} onLine={onLine} />}
      {picked.length === 2 && (
        <table className="compare">
          <caption>{t('tools.compare')}</caption>
          <thead><tr><th scope="col">{t('tools.metric')}</th>{picked.map((run) => <th key={run.id} scope="col">{JSON.stringify(run.settings)}</th>)}</tr></thead>
          <tbody>{names.map((name) => <tr key={name}><th scope="row">{metric(name)}</th>{picked.map((run) => { const m = outcome(run)?.metrics.find((x) => x.name === name); return <td key={run.id}>{value(m?.value, m?.unit)}</td>; })}</tr>)}</tbody>
        </table>
      )}
    </section>
  );
}
