import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router';
import { api } from '@/api/client';
import { Failure, Preferences, SITE } from '@/components/ui';
import { type Key, useSettings } from '@/i18n';

/** What this Mac gives the analysis. Nothing here changes a setting: each value names the variable that does, at the next start. */
export function Resources() {
  const { t, lang } = useSettings();
  const navigate = useNavigate();
  const found = useQuery({ queryKey: ['resources'], queryFn: ({ signal }) => api.resources(signal), refetchInterval: 5000 });
  const number = (v: number) => v.toLocaleString(lang, { maximumFractionDigits: 1 });
  const size = (bytes: number) => (bytes >= 1 << 30 ? `${number(bytes / (1 << 30))} GB` : bytes >= 1 << 20 ? `${number(bytes / (1 << 20))} MB` : `${number(bytes / 1024)} kB`);
  const label = (name: string) => t(`res.${name}` as Key) || name;
  const data = found.data;
  return (
    <div className="dashboard">
      <header className="top">
        <Link to="/" className="brand"><img src="/mark.svg" alt="" width="26" height="26" /><span>{SITE}</span></Link>
        <span className="spacer" />
        <button type="button" className="button quiet" onClick={() => navigate(-1)}>{t('dash.back')}</button>
        <Preferences />
      </header>
      <main className="dash-main resources">
        <h1>{t('res.title')}</h1>
        <p className="muted">{t('res.lead')}</p>
        {found.error && <Failure error={found.error} retry={() => void found.refetch()} />}
        {!data && !found.error && <p role="status" className="muted">{t('app.loading')}</p>}
        {data && (
          <>
            <section className="dash-card" aria-label={t('res.engine')}>
              <h2>{t('res.engine')}</h2>
              <dl>
                <div><dt>{t('res.version')}</dt><dd>{data.engine.available ? data.engine.version : t('res.missing')}</dd></div>
                <div><dt>{t('res.path')}</dt><dd>{data.enginePath ?? '—'}</dd></div>
              </dl>
            </section>
            <section className="dash-card" aria-label={t('res.settings')}>
              <h2>{t('res.settings')}</h2>
              <dl>{data.settings.map((s) => <div key={s.name}><dt>{label(s.name)}</dt><dd>{String(s.value)}{s.unit ? ` ${s.unit}` : ''} <code className="muted small-text">{s.env}</code></dd></div>)}</dl>
            </section>
            <section className="dash-card" aria-label={t('res.presets')}>
              <h2>{t('res.presets')}</h2>
              <ul>{data.presets.map((p) => <li key={p.name}>{t('res.preset', { name: t(`analysis.${p.name}` as Key), depth: p.depth, multipv: p.multipv, seconds: number(p.seconds) })}</li>)}</ul>
            </section>
            <section className="dash-card" aria-label={t('res.jobs')}>
              <h2>{t('res.jobs')}</h2>
              <dl>{Object.entries(data.jobs).map(([k, v]) => <div key={k}><dt>{label(k)}</dt><dd>{v}</dd></div>)}</dl>
            </section>
            <section className="dash-card" aria-label={t('res.storage')}>
              <h2>{t('res.storage')}</h2>
              <dl>{Object.entries(data.storage).map(([k, v]) => <div key={k}><dt>{label(k)}</dt><dd>{k === 'databaseBytes' ? size(v) : number(v)}</dd></div>)}</dl>
            </section>
            <section className="dash-card" aria-label={t('res.optional')}>
              <h2>{t('res.optional')}</h2>
              <dl>{data.optional.map((o) => <div key={o.name}><dt>{label(o.name)}</dt><dd>{t(o.installed ? 'res.installed' : 'res.notInstalled')} <code className="muted small-text">{o.env}</code></dd></div>)}</dl>
              <p className="muted small-text">docs/analysis/optional-engines.md</p>
            </section>
            {data.coach && (
              <section className="dash-card" aria-label={t('res.coach')}>
                <h2>{t('res.coach')}</h2>
                <p>{data.coach.mode === 'model' ? t('coach.model', { model: String(data.coach.model) }) : t('coach.template', { reason: t(`coach.reason.${String(data.coach.reason)}` as Key) || String(data.coach.reason) })}</p>
                <p className="muted small-text"><code>CHESS_LAB_COACH_MODEL</code> · <code>CHESS_LAB_COACH_URL</code> · docs/analysis/coach.md</p>
              </section>
            )}
          </>
        )}
      </main>
    </div>
  );
}
