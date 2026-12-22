import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { api, ApiError } from '@/api/client';
import { useSettings } from '@/i18n';
import { Dialog, Failure } from './ui';

export function PgnDialog({ onClose, onImported }: { onClose: () => void; onImported: (id: string) => void }) {
  const { t } = useSettings();
  const client = useQueryClient();
  const [text, setText] = useState('');
  const send = useMutation({
    mutationFn: async () => {
      if (!text.trim()) throw new ApiError('PGN_EMPTY', 'empty');
      return api.importPgn(text);
    },
    onSuccess: (game) => {
      void client.invalidateQueries({ queryKey: ['games', null] });
      onImported(game.id);
    },
  });
  return (
    <Dialog title={t('pgn.title')} onClose={onClose}>
      <form onSubmit={(event) => { event.preventDefault(); send.mutate(); }}>
        <label htmlFor="pgn">{t('pgn.label')}</label>
        <textarea id="pgn" rows={10} value={text} spellCheck={false} onChange={(event) => setText(event.target.value)} aria-describedby="pgn-hint" />
        <p id="pgn-hint" className="muted">{t('pgn.hint')}</p>
        <label className="button quiet upload">{t('pgn.file')}<input type="file" accept=".pgn,text/plain" onChange={async (event) => setText((await event.target.files?.[0]?.text()) ?? '')} /></label>
        {send.error && <Failure error={send.error} />}
        <footer>
          <button type="button" className="button quiet" onClick={onClose}>{t('pgn.cancel')}</button>
          <button type="submit" className="button primary" disabled={send.isPending}>{t('pgn.submit')}</button>
        </footer>
      </form>
    </Dialog>
  );
}
