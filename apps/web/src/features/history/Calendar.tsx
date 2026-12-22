import { useQuery } from '@tanstack/react-query';
import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from 'react';
import { api } from '@/api/client';
import { Failure, IconButton } from '@/components/ui';
import { useSettings } from '@/i18n';
import { addDays, addMonths, isDay, showDay, weekday } from '@/lib/dates';
import { type Filters, query } from './filters';
import { useCover } from './useCover';

const STEPS: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };

/** One month. A day shows its number of games, a dot when it surely has none, and a question mark when nobody asked yet. */
export function Calendar({ username, filters, zone, days, today, onDays }: { username: string; filters: Filters; zone: string; days: { from: string; to: string } | null; today: string; onDays: (days: { from: string; to: string } | null) => void }) {
  const { t, lang } = useSettings();
  const [month, setMonth] = useState((days?.to ?? today).slice(0, 7));
  const [active, setActive] = useState(days?.to ?? today);  // the one day that Tab reaches
  const grid = useRef<HTMLTableElement>(null);
  const move = useRef(false);
  const asked = query({ ...filters, sort: undefined }, zone, null);  // the order of the list means nothing here, and the server refuses it
  const found = useQuery({ queryKey: ['games', username, 'calendar', month, asked], queryFn: ({ signal }) => api.calendar(username, month, asked, signal) });
  const last = addDays(addMonths(month, 1) + '-01', -1);
  const cover = useCover(username, { from: month + '-01', to: last }, zone, found.data && !found.data.coverage.complete);

  useEffect(() => {
    if (!move.current) return;
    move.current = false;
    grid.current?.querySelector<HTMLButtonElement>(`[data-day="${active}"]`)?.focus();
  }, [active, month]);
  const first = days?.from, end = days?.to;
  const shown = useRef(month);
  shown.current = month;
  useEffect(() => {  // a period that was chosen elsewhere is shown, unless part of it already is
    if (!first || !end) return;
    const next = shown.current >= first.slice(0, 7) && shown.current <= end.slice(0, 7) ? shown.current : end.slice(0, 7);
    setMonth(next);
    // The one day that Tab reaches stays in the shown month: the chosen day, else the part of the period shown here.
    setActive((now) => (now >= first && now <= end && now.startsWith(next) ? now : end.startsWith(next) ? end : first.startsWith(next) ? first : next + '-01'));
  }, [first, end]);
  const show = (next: string) => { setMonth(next); if (!active.startsWith(next)) setActive(next + '-01'); };
  const onKey = (event: KeyboardEvent) => {
    const step = STEPS[event.key];
    const next = step ? addDays(active, step)
      : event.key === 'Home' ? addDays(active, -weekday(active)) : event.key === 'End' ? addDays(active, 6 - weekday(active))
        : event.key === 'PageUp' ? addMonths(month, -1) + '-01' : event.key === 'PageDown' ? addMonths(month, 1) + '-01' : null;
    if (!next) return;
    event.preventDefault();
    event.stopPropagation();  // the arrow keys also step through the game
    if (next > today || !isDay(next)) return;
    move.current = true;
    setActive(next);
    setMonth(next.slice(0, 7));
  };

  const cells = [...Array<null>(weekday(month + '-01')).fill(null), ...Array.from({ length: Number(last.slice(8)) }, (_, n) => `${month}-${String(n + 1).padStart(2, '0')}`)];
  const weeks = Array.from({ length: Math.ceil(cells.length / 7) }, (_, n) => Array.from({ length: 7 }, (_, d) => cells[n * 7 + d] ?? null));
  const oldest = found.data?.oldestMonth;
  const about = (day: string) => {
    const row = found.data?.days[Number(day.slice(8)) - 1];
    if (!row || row.future) return { mark: '', text: '' };
    if (row.count) return { mark: String(row.count), text: t('calendar.games', { n: row.count }) };
    return row.known ? { mark: '·', text: t('calendar.games', { n: 0 }) } : cover.isFetching ? { mark: '…', text: t('app.loading') } : { mark: '?', text: t('calendar.unknown') };
  };
  return (
    <section className="calendar" aria-label={t('calendar.title')}>
      <div className="row calendar-head">
        <IconButton icon="previous" label={t('calendar.previous')} onClick={() => show(addMonths(month, -1))} disabled={!oldest || month <= oldest} />
        <h3 aria-live="polite">{showDay(month + '-01', lang, { month: 'long', year: 'numeric' })}</h3>
        <IconButton icon="next" label={t('calendar.next')} onClick={() => show(addMonths(month, 1))} disabled={month >= today.slice(0, 7)} />
      </div>
      <table ref={grid} role="grid" onKeyDown={onKey}>
        <thead><tr>{Array.from({ length: 7 }, (_, n) => addDays('2024-01-01', n)).map((day) => <th key={day} scope="col" abbr={showDay(day, lang, { weekday: 'long' })}>{showDay(day, lang, { weekday: lang === 'vi' ? 'narrow' : 'short' })}</th>)}</tr></thead>
        <tbody>{weeks.map((week, n) => <tr key={n}>{week.map((day, d) => {
          if (!day) return <td key={d} role="gridcell" />;
          const { mark, text } = about(day), chosen = !!days && day >= days.from && day <= days.to;
          return <td key={d} role="gridcell" aria-selected={chosen}><button type="button" data-day={day} tabIndex={day === active ? 0 : -1} disabled={day > today} className={chosen ? 'chosen' : ''} aria-current={day === today ? 'date' : undefined}
            aria-label={[showDay(day, lang, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }), text].filter(Boolean).join(', ')} onClick={() => { setActive(day); onDays({ from: day, to: day }); }}>
            <span>{Number(day.slice(8))}</span><small aria-hidden="true">{mark}</small></button></td>;
        })}</tr>)}</tbody>
      </table>
      {found.error && <Failure error={found.error} retry={() => void found.refetch()} />}
      {cover.error && <Failure error={cover.error} retry={() => void cover.refetch()} />}
      <div className="row calendar-foot">
        <button type="button" className="link" onClick={() => { show(today.slice(0, 7)); setActive(today); }}>{t('calendar.toToday')}</button>
        {days && <button type="button" className="link" onClick={() => onDays(null)}>{t('history.allDays')}</button>}
      </div>
      <Range key={days ? days.from + days.to : ''} days={days} today={today} onDays={onDays} />
    </section>
  );
}

function Range({ days, today, onDays }: { days: { from: string; to: string } | null; today: string; onDays: (days: { from: string; to: string }) => void }) {
  const { t } = useSettings();
  const [from, setFrom] = useState(days?.from ?? ''), [to, setTo] = useState(days?.to ?? '');
  const [wrong, setWrong] = useState(false);
  const changed = from !== (days?.from ?? '') || to !== (days?.to ?? '');
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (isDay(from) && isDay(to) && from <= to) onDays({ from, to }); else setWrong(true);
  };
  const field = (id: string, label: string, value: string, set: (value: string) => void) => (
    <label htmlFor={id}>{label}<input id={id} type="date" min="1970-01-02" max={today} value={value} aria-invalid={wrong} onChange={(event) => { set(event.target.value); setWrong(false); }} /></label>);
  return (
    <form className="range" onSubmit={submit} noValidate>
      {field('range-from', t('range.from'), from, setFrom)}
      {field('range-to', t('range.to'), to, setTo)}
      {wrong && <p role="alert" className="small-text">{t('range.wrong')}</p>}
      <button type="button" className="button quiet small" disabled={!changed} onClick={() => { setFrom(days?.from ?? ''); setTo(days?.to ?? ''); setWrong(false); }}>{t('pgn.cancel')}</button>
      <button type="submit" className="button small" disabled={!changed}>{t('range.apply')}</button>
    </form>
  );
}
