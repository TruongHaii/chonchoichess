import { useCallback, useEffect, useMemo } from 'react';
import { useSearchParams } from 'react-router';
import { store, stored } from '@/i18n';
import { addDays, isDay } from '@/lib/dates';

export const PERIODS = ['today', 'yesterday', '7d', '30d', 'month'] as const;
export type Period = (typeof PERIODS)[number];
const CHOICES = {
  when: PERIODS, outcome: ['win', 'loss', 'draw'], side: ['white', 'black'], timeClass: ['bullet', 'blitz', 'rapid', 'daily'], review: ['analyzed', 'unreviewed'], sort: ['oldest'],
} as const;
export const CLASSES = CHOICES.timeClass, OUTCOMES = CHOICES.outcome;

/** Absent means no limit. `when` moves with the calendar, `from` and `to` stay where they are. */
export type Filters = { [K in keyof typeof CHOICES]?: (typeof CHOICES)[K][number] } & { from?: string; to?: string; opponent?: string };
const KEYS = [...Object.keys(CHOICES), 'from', 'to', 'opponent'] as const;

/** Reads an address or a stored text. Anything that is not a known filter is left out. */
export function parse(params: URLSearchParams): Filters {
  const found: Record<string, string> = {};
  for (const [key, allowed] of Object.entries(CHOICES)) {
    const value = params.get(key);
    if (value && (allowed as readonly string[]).includes(value)) found[key] = value;
  }
  const from = params.get('from'), to = params.get('to'), opponent = params.get('opponent')?.trim().slice(0, 40);
  if (!found.when && isDay(from) && isDay(to) && from <= to) Object.assign(found, { from, to });
  if (opponent) found.opponent = opponent;
  return found as Filters;
}

export const toText = (filters: Filters) => new URLSearchParams(Object.entries(filters).filter((row): row is [string, string] => !!row[1])).toString();

/** The first and the last day, both included. */
export function daysOf({ when, from, to }: Filters, today: string): { from: string; to: string } | null {
  if (when === 'today') return { from: today, to: today };
  if (when === 'yesterday') return { from: addDays(today, -1), to: addDays(today, -1) };
  if (when === '7d') return { from: addDays(today, -6), to: today };
  if (when === '30d') return { from: addDays(today, -29), to: today };
  if (when === 'month') return { from: today.slice(0, 8) + '01', to: today };
  return from && to ? { from, to } : null;
}

/** What the server is asked. The calendar uses the same filters without the days. */
export function query(filters: Filters, zone: string, days: { from: string; to: string } | null): string {
  const { when: _, from: __, to: ___, ...rest } = filters;
  return new URLSearchParams({ ...JSON.parse(JSON.stringify(rest)), ...days, tz: zone }).toString();
}

/** The address holds the filters. Without any there, the last ones of this player come back. */
export function useFilters(username: string | null) {
  const [search, setSearch] = useSearchParams();
  const key = 'filters.' + username;
  const named = KEYS.some((name) => search.has(name));
  const text = username === null ? '' : toText(parse(named ? search : new URLSearchParams(stored(key, ''))));
  const filters = useMemo(() => parse(new URLSearchParams(text)), [text]);
  const write = useCallback((next: string) => setSearch((old) => {
    const params = new URLSearchParams(old);
    for (const name of KEYS) params.delete(name);
    for (const [name, value] of new URLSearchParams(next)) params.set(name, value);
    return params;
  }, { replace: true }), [setSearch]);
  useEffect(() => {
    if (username === null) return;
    if (named) store(key, text);
    else if (text) write(text);
  }, [username, named, key, text, write]);
  const change = (next: Filters) => {
    const wanted = toText(parse(new URLSearchParams(toText(next))));
    store(key, wanted);
    write(wanted);
  };
  return [filters, change] as const;
}
