import { useEffect } from 'react';
import { Link } from 'react-router';
import { Preferences, SITE } from '@/components/ui';
import { type Key, useSettings } from '@/i18n';
import { installed, useInstall } from '@/lib/install';

const ANDROID = ['install.android1', 'install.android2', 'install.android3'] as const;
const IPHONE = ['install.iphone1', 'install.iphone2', 'install.iphone3', 'install.iphone4'] as const;

/** chonchoichess.com/download: how to put the site on a phone as an app, without a store. */
export function Download() {
  const { t } = useSettings();
  const { ready, used, done, install } = useInstall();
  const apple = typeof navigator !== 'undefined' && /iPhone|iPad|iPod/.test(navigator.userAgent);
  useEffect(() => { document.title = `${t('install.title')} · ${SITE}`; return () => { document.title = SITE; }; }, [t]);
  const steps = (title: Key, list: readonly Key[], extra?: React.ReactNode) => (
    <section key={title} className="install-phone" aria-labelledby={title}>
      <h2 id={title}>{t(title)}</h2>
      {extra}
      <ol>{list.map((key) => <li key={key}>{t(key)}</li>)}</ol>
    </section>
  );
  // Chrome offers the button only where the app is not installed yet, so its absence is explained.
  const offer = ready ? <button type="button" className="button primary wide" onClick={() => void install()}>{t('install.button')}</button>
    : done ? <p role="status">{t('install.installed')}</p>
    : !used && !installed() ? <p className="muted small-text">{t('install.noButton')}</p> : null;
  const android = steps('install.android', ANDROID, offer);
  const iphone = steps('install.iphone', IPHONE);
  return (
    <div className="entry">
      <div className="entry-tools"><Preferences /></div>
      <main className="entry-card install">
        <p className="entry-brand"><img src="/mark.svg" alt="" width="52" height="52" />{SITE}</p>
        <h1>{t('install.title')}</h1>
        <p className="muted">{t('install.lead')}</p>
        {installed() && <p role="status">{t('install.done')}</p>}
        {apple ? <>{iphone}{android}</> : <>{android}{iphone}</>}
        <p className="muted small-text">{t('install.note')}</p>
        <Link to="/">{t('privacy.back')}</Link>
      </main>
    </div>
  );
}
