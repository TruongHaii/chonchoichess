import type { GameDetail, ToolRun } from '@/api/client';
import { type Key, useSettings } from '@/i18n';
import { useMarks } from '@/features/board/marks';
import { buildLine, type Line } from '@/lib/chess';

interface Metric { name: string; value: number | string | boolean | null; unit: string | null }
export interface Outcome { metrics: Metric[]; data: Record<string, unknown>; coverage: Record<string, number>; warnings: string[]; reason: string | null }

type Jump = { onPly: (ply: number) => void; onLine: (line: Line | null) => void; detail: GameDetail };

export function outcome(run: ToolRun): Outcome | null {
  return run.result ? (run.result as unknown as Outcome) : null;
}

/** "acpl.white" reads "acpl, White". Numbers keep at most one decimal. */
export function useShow() {
  const { t, lang } = useSettings();
  const number = (v: number) => v.toLocaleString(lang, { maximumFractionDigits: 1 });
  const value = (v: unknown, unit?: string | null): string => {
    if (v === null || v === undefined) return '—';
    if (typeof v === 'boolean') return t(v ? 'tools.yes' : 'tools.no');
    if (typeof v === 'number') return unit === 'share' ? `${number(v * 100)}%` : `${number(v)}${unit === 'percent' ? '%' : ''}`;
    return t(`phaseName.${String(v)}` as Key) || String(v);
  };
  const metric = (name: string) => {
    const [base, side] = name.split('.');
    const label = t(`metric.${base}` as Key) || base!;
    return side ? `${label} · ${t(`side.${side}` as Key) || side}` : label;
  };
  return { value, metric };
}

function PlyButton({ ply, san, detail, onPly }: { ply: number; san?: string } & Pick<Jump, 'detail' | 'onPly'>) {
  const move = detail.moves[ply - 1];
  return (
    <button type="button" className="link" onClick={() => onPly(ply)}>
      {move ? `${move.fullmove}${move.side === 'white' ? '.' : '…'} ` : ''}{san ?? move?.san ?? ply}
    </button>
  );
}

function Replay({ ply, moves, jump }: { ply: number; moves: string[]; jump: Jump }) {
  const { t } = useSettings();
  const fen = jump.detail.moves[ply - 1]?.fenBefore;
  if (!fen || !moves.length) return null;
  return <button type="button" className="button small" onClick={() => { jump.onPly(ply - 1); jump.onLine(buildLine(ply - 1, fen, moves, 'best')); }}>{t('tools.replay')}</button>;
}

interface Moment { ply: number; san: string; best: string | null; drop: number | null; mate: string | null; kind: string; plies: number[] }
interface Counter { checks: string[]; captures: { san: string; value: number }[]; undefended: string[]; mateInOne: boolean }
interface Tactic { ply: number; side: string; kind: string; san: string; motifs: { motif: string; squares?: string[] }[]; verified: boolean; gain: number; mate: boolean; proof: string[]; counterplay?: Counter }
type Sides = Record<'white' | 'black', Record<string, string[]>>;
interface Deep { ply: number; side: string; played: string; unavailable?: boolean; sameBest?: boolean; stored?: { best: string | null; drop: number | null; depth: number | null };
  deep?: { best: string; pv: string[]; drop: number | null; depth: number | null; playedRank: number | null } }
interface Candidate { rank: number | null; san: string; pvSan: string[]; gap: number | null; played: boolean }
interface Compared { ply: number; played: string; stockfish: string | null; agree: boolean; stockfishRank: number | null; lc0: { san: string | null; pv: string[]; cp: number | null } }
interface Clock { average: number | null; pressureMoves: number; importantMoves: number; thinkImportant: number | null; thinkOther: number | null; shareImportant: number | null }
interface Verdict { ply: number; san: string; result: string; played: string | null; practical: string; changed: boolean; best: string[]; dtz: number }
interface Human { ply: number; san: string; played: number; best: string | null; bestProbability: number | null; difficulty: number | null; level: number; human: { san: string; probability: number }[] }

/** Asks the board to show squares of one position, and goes there. */
function Mark({ ply, squares, label, jump, text, short }: { ply: number; squares: string[]; label: string; jump: Jump; text: string; short?: string }) {
  const { setMarks } = useMarks();
  return <button type="button" className="button small" aria-label={text} title={text} onClick={() => { jump.onLine(null); jump.onPly(ply); setMarks({ ply, squares, label }); }}>{short ?? text}</button>;
}

function Counterplay({ found }: { found: Counter }) {
  const { t } = useSettings();
  const parts = [found.mateInOne && t('counter.mate'), found.checks.length > 0 && t('counter.checks', { list: found.checks.join(', ') }),
    found.captures.length > 0 && t('counter.captures', { list: found.captures.map((c) => `${c.san} (+${c.value})`).join(', ') }),
    found.undefended.length > 0 && t('counter.undefended', { list: found.undefended.join(', ') })].filter(Boolean) as string[];
  return (
    <div className="small-text counter-box"><span className="muted">{t('counter.title')}:</span> {parts.length ? <ul className="counter">{parts.map((p) => <li key={p}>{p}</li>)}</ul> : t('counter.none')}</div>
  );
}

/** Features of the mover before and after a move, or of both sides at the ends of the phases, each one shown on the board on request. */
function Positional({ data, jump }: { data: Record<string, unknown>; jump: Jump }) {
  const { t } = useSettings();
  const { value } = useShow();
  const feature = (k: string) => t(`feature.${k}` as Key) || k;
  const show = (ply: number, marks: Sides | undefined, side: 'white' | 'black', k: string, at: string) => {
    const squares = marks?.[side]?.[k] ?? [];
    return squares.length > 0 ? <Mark ply={ply} squares={squares} label={`${feature(k)} · ${t(`side.${side}`)} · ${at}`} jump={jump} text={t('marks.on')} short={t('marks.short')} /> : null;
  };
  if (typeof data.ply === 'number') {
    const side = data.side as 'white' | 'black';
    const before = (data.before as Record<string, Record<string, unknown>>)[side]!, after = (data.after as Record<string, Record<string, unknown>>)[side]!;
    const at = jump.detail.moves[data.ply - 1]?.san ?? String(data.ply);
    return (
      <table className="compact"><caption className="muted small-text">{t(`side.${side}`)} · {at}</caption>
        <thead><tr><th scope="col">{t('positional.feature')}</th><th scope="col">{t('positional.before')}</th><th scope="col">{t('positional.after')}</th><th scope="col"><span className="sr-only">{t('marks.on')}</span></th></tr></thead>
        <tbody>{Object.keys(after).filter((k) => k !== 'semiOpenFiles' || after[k] !== before[k]).map((k) => (
          <tr key={k} className={after[k] !== before[k] ? 'changed' : ''}><th scope="row" title={(data.definitions as Record<string, string>)[k]}>{feature(k)}</th><td>{value(before[k])}</td><td>{value(after[k])}</td><td>{show(data.ply as number, data.marks as Sides, side, k, at)}</td></tr>
        ))}</tbody>
      </table>
    );
  }
  const snapshots = data.snapshots as Record<string, Record<string, unknown> & { ply: number; marks?: Sides }>;
  return (
    <div>{Object.entries(snapshots).map(([name, snap]) => (
      <details key={name} className="small-text"><summary>{t(`snap.${name}` as Key) || name} · {t('positional.at')} {snap.ply}</summary>
        {(['white', 'black'] as const).map((side) => (
          <div key={side}><strong>{t(`side.${side}`)}</strong>
            <ul className="tool-list">{Object.entries(snap[side] as Record<string, unknown>).map(([k, v]) => <li key={k}>{feature(k)}: {value(v)} {show(snap.ply, snap.marks, side, k, t(`snap.${name}` as Key) || name)}</li>)}</ul>
          </div>
        ))}
      </details>
    ))}</div>
  );
}

/** A view for the tools whose answer is a list of moves; every other tool shows its numbers only. */
function Specific({ run, data, jump }: { run: ToolRun; data: Record<string, unknown>; jump: Jump }) {
  const { t } = useSettings();
  const { value } = useShow();
  const ply = (p: number, san?: string) => <PlyButton ply={p} san={san} detail={jump.detail} onPly={jump.onPly} />;
  switch (run.toolId) {
    case 'critical-moments':
      return <ol className="tool-list">{(data.moments as Moment[]).map((m) => <li key={m.ply}>{ply(m.ply, m.san)} <span className="tag">{t(`moment.${m.mate ?? m.kind}` as Key) || m.kind}</span> {m.drop !== null && <span className="muted">−{value(m.drop)}%</span>} {m.best && <span className="muted">{t('tools.best', { san: m.best })}</span>}</li>)}</ol>;
    case 'tactics': {
      const events = (data.events as Tactic[]).filter((e) => e.verified || e.kind !== 'alternative');
      if (!events.length) return <p className="muted">{t('tools.noTactics')}</p>;
      return <ul className="tool-list">{events.map((e) => {
        const squares = [...new Set(e.motifs.flatMap((m) => m.squares ?? []))];
        const name = e.motifs.map((m) => t(`motif.${m.motif}` as Key) || m.motif).join(', ');
        return (
          <li key={`${e.ply}-${e.kind}-${e.san}`}>{ply(e.ply)} <strong>{e.san}</strong> <span className="tag">{t(`kind.${e.kind}` as Key)}</span> {name} <span className={e.verified ? 'good' : 'muted'}>{t(e.verified ? 'tools.verified' : 'tools.possible')}{e.mate ? ` · ${t('tools.mate')}` : e.verified ? ` · +${e.gain}` : ''}</span> <Replay ply={e.ply} moves={e.proof} jump={jump} />
            {squares.length > 0 && <Mark ply={e.ply - 1} squares={squares} label={`${e.san}: ${name}`} jump={jump} text={t('tools.squares')} />}
            {e.counterplay && <Counterplay found={e.counterplay} />}
          </li>
        );
      })}</ul>;
    }
    case 'positional':
      return <Positional data={data} jump={jump} />;
    case 'deep-check': {
      const moments = data.moments as Deep[];
      if (!moments.length) return <p className="muted">{t('deep.none')}</p>;
      const limit = data.threshold as number;
      return (
        <ol className="tool-list">{moments.map((m) => (
          <li key={m.ply}>{ply(m.ply, m.played)} {m.unavailable || !m.deep || !m.stored ? <span className="muted">{t('reason.SOME_UNAVAILABLE')}</span> : (
            <>
              <span className={m.deep.drop !== null && m.deep.drop >= limit ? 'good' : 'muted'}>{t(m.deep.drop !== null && m.deep.drop >= limit ? 'deep.held' : 'deep.changed')}</span>
              <div className="small-text">{t('deep.stored')}: {t('deep.depth', { n: m.stored.depth ?? '—' })}, {t('deep.drop', { n: value(m.stored.drop) })}{m.stored.best ? `, ${t('tools.best', { san: m.stored.best })}` : ''}</div>
              <div className="small-text">{t('deep.now')}: {t('deep.depth', { n: m.deep.depth ?? '—' })}, {t('deep.drop', { n: value(m.deep.drop) })}, {t('tools.best', { san: m.deep.best })} ({t(m.sameBest ? 'deep.same' : 'deep.new')}), {m.deep.playedRank ? t('deep.rank', { n: m.deep.playedRank }) : t('deep.outside')} <Replay ply={m.ply} moves={m.deep.pv} jump={jump} /></div>
            </>
          )}</li>
        ))}</ol>
      );
    }
    case 'candidate-lines':
      if (!data.lines) return null;
      return <ol className="tool-list">{(data.lines as Candidate[]).map((c) => <li key={c.san}><strong>{c.san}</strong>{c.played && <span className="tag">{t('tools.played')}</span>} <span className="muted">{c.pvSan.slice(1, 6).join(' ')}</span> {c.gap !== null && <span className="muted">−{value(c.gap)}%</span>} <Replay ply={Number(data.ply)} moves={c.pvSan} jump={jump} /></li>)}</ol>;
    case 'engine-comparison':
      return <ul className="tool-list">{(data.positions as Compared[]).map((p) => <li key={p.ply}>{ply(p.ply, p.played)} Stockfish <strong>{p.stockfish ?? '—'}</strong> · LCZero <strong>{p.lc0.san ?? '—'}</strong> <span className={p.agree ? 'good' : 'muted'}>{t(p.agree ? 'tools.agree' : 'tools.differ')}</span> {!p.agree && <span className="muted">{p.stockfishRank ? t('tools.rank', { rank: p.stockfishRank }) : t('tools.outside')}</span>} <Replay ply={p.ply} moves={p.lc0.pv} jump={jump} /></li>)}</ul>;
    case 'tablebase':
      return <ul className="tool-list">{(data.positions as Verdict[]).map((v) => <li key={v.ply}>{ply(v.ply, v.san)} {t(`tb.${v.result}` as Key)} → {v.played ? t(`tb.${v.played}` as Key) : '—'} {v.changed && <span className="tag bad">{t('tools.changed')}</span>} {v.best.length > 0 && <span className="muted">{t('tools.best', { san: v.best.join(', ') })}</span>}</li>)}</ul>;
    case 'human-difficulty':
      return <ul className="tool-list">{(data.moves as Human[]).filter((m) => m.difficulty !== null && m.difficulty >= 0.8).slice(0, 12).map((m) => <li key={m.ply}>{ply(m.ply, m.san)} <span className="muted">{t('tools.humanBest', { san: m.best ?? '—', share: value(m.bestProbability, 'share'), level: m.level })}</span></li>)}</ul>;
    case 'time-management': {
      const sides = data.sides as Record<'white' | 'black', Clock>;
      return (
        <table className="compare">
          <thead><tr><th scope="col" />{(['white', 'black'] as const).map((side) => <th key={side} scope="col">{t(`side.${side}`)}</th>)}</tr></thead>
          <tbody>{(['average', 'thinkImportant', 'thinkOther', 'shareImportant', 'importantMoves', 'pressureMoves'] as const).map((key) => (
            <tr key={key}><th scope="row">{t(`clock.${key}`)}</th>{(['white', 'black'] as const).map((side) => <td key={side}>{value(sides[side][key], key === 'shareImportant' ? 'share' : null)}{['average', 'thinkImportant', 'thinkOther'].includes(key) && sides[side][key] !== null ? ' s' : ''}</td>)}</tr>
          ))}</tbody>
        </table>
      );
    }
    case 'opening': {
      const exit = data.exitMove as { san: string } | null;
      return <p>{data.name ? <><strong>{String(data.eco ?? '')} {String(data.name)}</strong>. </> : `${t('tools.noName')}. `}{exit && Number(data.exitPly) > 0 ? <>{t('tools.leftBook')} {ply(Number(data.exitPly), exit.san)}</> : t('tools.inBook')}</p>;
    }
    default:
      return null;
  }
}

export function Result({ run, detail, onPly, onLine }: { run: ToolRun } & Jump) {
  const { t } = useSettings();
  const { value, metric } = useShow();
  const found = outcome(run);
  const reason = run.errorCode ?? found?.reason;
  const reasonText = reason ? (t(`reason.${reason.split(':')[0]}` as Key) || t('error.unknown', { code: reason })) : null;
  if (!found || ['unavailable', 'failed', 'cancelled'].includes(run.status)) {
    return <p className={run.status === 'failed' ? 'error-text' : 'muted'}>{t(`toolStatus.${run.status}` as Key)}{reasonText ? `: ${reasonText}` : ''}</p>;
  }
  const coverage = Object.entries(found.coverage);
  return (
    <div className="tool-result">
      {found.metrics.length > 0 && (
        <dl className="metrics">{found.metrics.map((m) => <div key={m.name}><dt>{metric(m.name)}</dt><dd>{value(m.value, m.unit)}</dd></div>)}</dl>
      )}
      <Specific run={run} data={found.data} jump={{ detail, onPly, onLine }} />
      {coverage.length > 0 && <p className="muted small-text">{t('tools.coverage')}: {coverage.map(([k, v]) => `${t(`cover.${k}` as Key) || k} ${v}`).join(' · ')}</p>}
      {run.status === 'partial' && <p className="muted small-text">{t('toolStatus.partial')}{reasonText ? `: ${reasonText}` : ''}</p>}
      {found.warnings.length > 0 && <ul className="warnings">{found.warnings.map((w) => <li key={w}>{t(`warn.${w}` as Key) || w}</li>)}</ul>}
      <details className="small-text"><summary>{t('tools.raw')}</summary><pre>{JSON.stringify(found.data, null, 1)}</pre></details>
    </div>
  );
}
