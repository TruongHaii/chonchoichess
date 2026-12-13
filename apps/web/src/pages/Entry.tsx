import { useMutation, useQueryClient } from '@tanstack/react-query';
import { type FormEvent, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { api, ApiError } from '@/api/client';
import { PgnDialog } from '@/components/PgnDialog';
import { Failure, Preferences, SITE } from '@/components/ui';
import { store, useSettings, useStored } from '@/i18n';

export function Entry() {
  const { t } = useSettings();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [recent, setRecent] = useStored<string[]>('recent', []);
  const [name, setName] = useState('');
  const [pgn, setPgn] = useState(false);
  const load = useMutation({
    mutationFn: async (text: string) => {
      const username = text.trim().toLowerCase();
      if (!/^[a-z0-9_-]{2,30}$/.test(username)) throw new ApiError('INVALID_USERNAME', 'invalid');
      return api.importPlayer(username);
    },
    onSuccess: (reply) => {
      const username = reply.player.username;
      setRecent([username, ...recent.filter((other) => other !== username)].slice(0, 6));
      client.removeQueries({ queryKey: ['games', username] });
      client.setQueryData(['offline', username], reply.offline);
      void navigate(`/players/${encodeURIComponent(username)}`);
    },
  });
  const submit = (event: FormEvent) => { event.preventDefault(); load.mutate(name); };

  return (
    <div className="entry">
      <div className="entry-tools"><Preferences /></div>
      <main className="entry-card">
        <p className="entry-brand"><img src="/mark.svg" alt="" width="52" height="52" />{SITE}</p>
        <h1>{t('entry.title')}</h1>
        <p className="muted">{t('entry.lead')}</p>
        <form onSubmit={submit} noValidate>
          <label htmlFor="username">{t('entry.label')}</label>
          <input id="username" name="username" value={name} onChange={(event) => setName(event.target.value)} autoComplete="off" autoCapitalize="none" spellCheck={false} autoFocus
            aria-describedby="username-hint" aria-invalid={load.error instanceof ApiError && load.error.code === 'INVALID_USERNAME'} />
          <p id="username-hint" className="muted small-text">{t('entry.hint')}</p>
          <button type="submit" className="button primary wide" disabled={load.isPending}>{t(load.isPending ? 'entry.loading' : 'entry.submit')}</button>
        </form>
        {load.error && <Failure error={load.error} retry={load.error instanceof ApiError && load.error.retryable ? () => load.mutate(name) : undefined} />}
        {recent.length > 0 && (
          <section aria-label={t('entry.recent')} className="recent">
            <div className="row"><h2>{t('entry.recent')}</h2><button type="button" className="link" onClick={() => { setRecent([]); store('lastHistoryPlayer', ''); }}>{t('entry.clear')}</button></div>
            <div className="chips">{recent.map((other) => <button type="button" key={other} className="chip" disabled={load.isPending} onClick={() => { setName(other); load.mutate(other); }}>{other}</button>)}</div>
          </section>
        )}
        <div className="entry-more">
          <button type="button" className="link" onClick={() => setPgn(true)}>{t('entry.pgn')}</button>
          <Link to="/study">{t('entry.study')}</Link>
        </div>
      </main>
      <footer className="muted small-text">{t('app.about')}</footer>
      {pgn && <PgnDialog onClose={() => setPgn(false)} onImported={(id) => void navigate(`/study?game=${id}`)} />}
    </div>
  );
}
