import { Link } from 'react-router';
import { Preferences, SITE } from '@/components/ui';
import { useSettings } from '@/i18n';

const POINTS = ['privacy.account', 'privacy.shared', 'privacy.yours', 'privacy.forget', 'privacy.logs', 'privacy.home'] as const;

/** What the public site keeps, in plain words (milestone 5). */
export function Privacy() {
  const { t } = useSettings();
  return (
    <div className="entry">
      <div className="entry-tools"><Preferences /></div>
      <main className="entry-card privacy">
        <p className="entry-brand"><img src="/mark.svg" alt="" width="52" height="52" />{SITE}</p>
        <h1>{t('privacy.title')}</h1>
        <ul>{POINTS.map((key) => <li key={key}>{t(key)}</li>)}</ul>
        <Link to="/">{t('privacy.back')}</Link>
      </main>
    </div>
  );
}
