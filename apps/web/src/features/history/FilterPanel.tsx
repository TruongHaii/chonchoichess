import { useEffect, useState } from 'react';
import { useSettings } from '@/i18n';
import { browserZone, zones } from '@/lib/dates';
import { type Filters, OUTCOMES } from './filters';

export function Pick<T extends string>({ id, label, value, options, onChange, all }: { id: string; label: string; value?: T; options: readonly (readonly [T, string])[]; onChange: (value?: T) => void; all: string }) {
  return (
    <label htmlFor={id}>{label}
      <select id={id} value={value ?? ''} onChange={(event) => onChange((event.target.value || undefined) as T | undefined)}>
        <option value="">{all}</option>
        {options.map(([name, text]) => <option key={name} value={name}>{text}</option>)}
      </select>
    </label>
  );
}

export function FilterPanel({ filters, onChange, zone, onZone }: { filters: Filters; onChange: (filters: Filters) => void; zone: string; onZone: (zone: string) => void }) {
  const { t } = useSettings();
  const [opponent, setOpponent] = useState(filters.opponent ?? '');
  useEffect(() => setOpponent(filters.opponent ?? ''), [filters.opponent]);  // also after a reset
  useEffect(() => {
    if (opponent.trim() === (filters.opponent ?? '')) return;
    const timer = setTimeout(() => onChange({ ...filters, opponent: opponent.trim() }), 300);
    return () => clearTimeout(timer);
  });
  const all = t('filter.all');
  return (
    <section className="filters" aria-label={t('filter.title')}>
      <Pick id="filter-outcome" label={t('filter.outcome')} all={all} value={filters.outcome} options={OUTCOMES.map((name) => [name, t(`outcome.${name}`)] as const)} onChange={(outcome) => onChange({ ...filters, outcome })} />
      <Pick id="filter-side" label={t('filter.side')} all={all} value={filters.side} options={[['white', t('side.white')], ['black', t('side.black')]]} onChange={(side) => onChange({ ...filters, side })} />
      <Pick id="filter-review" label={t('filter.review')} all={all} value={filters.review} options={[['analyzed', t('review.completed')], ['unreviewed', t('review.none')]]} onChange={(review) => onChange({ ...filters, review })} />
      <Pick id="filter-sort" label={t('filter.sort')} all={t('filter.newest')} value={filters.sort} options={[['oldest', t('filter.oldest')]]} onChange={(sort) => onChange({ ...filters, sort })} />
      <label htmlFor="filter-opponent" className="whole">{t('filter.opponent')}<input id="filter-opponent" type="search" maxLength={40} autoComplete="off" autoCapitalize="none" spellCheck={false} value={opponent} onChange={(event) => setOpponent(event.target.value)} /></label>
      <label htmlFor="filter-zone" className="whole">{t('filter.zone')}
        <select id="filter-zone" value={zone} onChange={(event) => onZone(event.target.value)}>
          <option value="">{t('filter.browserZone', { zone: browserZone() })}</option>
          {zones().map((name) => <option key={name}>{name}</option>)}
        </select>
      </label>
    </section>
  );
}
