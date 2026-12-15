import { useMutation, useQueryClient } from '@tanstack/react-query';
import { type FormEvent, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { api, ApiError } from '@/api/client';
import { PgnDialog } from '@/components/PgnDialog';
import { Failure, Preferences, SITE } from '@/components/ui';
import { usePublic } from '@/lib/site';
import { store, useSettings, useStored } from '@/i18n';
import { bareName, keyFor, type Site, siteName, siteOf, validName } from '@/lib/players';

export function Entry() {
  const { t } = useSettings();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [recent, setRecent] = useStored<string[]>('recent', []);
  const [name, setName] = useState('');
  const [site, setSite] = useStored<Site>('site', 'chesscom');
  const [pgn, setPgn] = useState(false);
  const load = useMutation({
    mutationFn: async (key: string) => {
      const from = siteOf(key), username = bareName(key).trim().toLowerCase();
      if (!validName(from, username)) throw new ApiError('INVALID_USERNAME', 'invalid', false, { site: siteName(from) });
      return api.importPlayer(keyFor(from, username));
    },
    onSuccess: (reply) => {
      const username = reply.player.username;
      setRecent([username, ...recent.filter((other) => other !== username)].slice(0, 6));
      client.removeQueries({ queryKey: ['games', username] });
      client.setQueryData(['offline', username], reply.offline);
      void navigate(`/players/${encodeURIComponent(username)}`);
    },
  });
  const open = usePublic();
  const submit = (event: FormEvent) => { event.preventDefault(); load.mutate(keyFor(site, name)); };
  const pick = (other: string) => { setSite(siteOf(other)); setName(bareName(other)); load.mutate(other); };

  return (
    <div className="entry">
      <div className="entry-tools"><Preferences /></div>
      <main className="entry-card">
        <p className="entry-brand"><img src="/mark.svg" alt="" width="52" height="52" />{SITE}</p>
        <h1>{t('entry.title')}</h1>
        {!open && <p className="muted">{t('entry.lead')}</p>}  {/* the public site asks for the name only (owner's wish, 2026-12-15) */}
        <form onSubmit={submit} noValidate>
          <fieldset className="segmented">
            <legend>{t('entry.site')}</legend>
            {(['chesscom', 'lichess'] as const).map((option) => (
              <label key={option}><input type="radio" name="site" value={option} checked={site === option} onChange={() => { setSite(option); load.reset(); }} />{siteName(option)}</label>
            ))}
          </fieldset>
          <label htmlFor="username">{t('entry.label', { site: siteName(site).toUpperCase() })}</label>
          <input id="username" name="username" value={name} onChange={(event) => setName(event.target.value)} autoComplete="off" autoCapitalize="none" spellCheck={false} autoFocus
            aria-describedby={open ? undefined : 'username-hint'} aria-invalid={load.error instanceof ApiError && load.error.code === 'INVALID_USERNAME'} />
          {!open && <p id="username-hint" className="muted small-text">{t('entry.hint')}</p>}
          <button type="submit" className="button primary wide" disabled={load.isPending}>{t(load.isPending ? 'entry.loading' : 'entry.submit')}</button>
        </form>
        {load.error && <Failure error={load.error} retry={load.error instanceof ApiError && load.error.retryable ? () => load.mutate(keyFor(site, name)) : undefined} />}
        {recent.length > 0 && (
          <section aria-label={t('entry.recent')} className="recent">
            <div className="row"><h2>{t('entry.recent')}</h2><button type="button" className="link" onClick={() => { setRecent([]); store('lastHistoryPlayer', ''); }}>{t('entry.clear')}</button></div>
            <div className="chips">{recent.map((other) => <button type="button" key={other} className="chip" disabled={load.isPending} onClick={() => pick(other)}>{bareName(other)}{siteOf(other) === 'lichess' && <> <span className="site-tag">Lichess</span></>}</button>)}</div>
          </section>
        )}
        {!open && (
          <div className="entry-more">
            <button type="button" className="link" onClick={() => setPgn(true)}>{t('entry.pgn')}</button>
            <Link to="/study">{t('entry.study')}</Link>
          </div>
        )}
      </main>
      <footer className="muted small-text">{t('app.about')}{open && <> · <Link to="/privacy">{t('privacy.title')}</Link></>}</footer>
      {pgn && <PgnDialog onClose={() => setPgn(false)} onImported={(id) => void navigate(`/study?game=${id}`)} />}
    </div>
  );
}
