import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';
import { Failure, IconButton } from '@/components/ui';
import { useSettings } from '@/i18n';
import { SYMBOL } from '@/lib/chess';

export function Saved({ gameId, onPly }: { gameId: string; onPly: (ply: number) => void }) {
  const { t } = useSettings();
  const client = useQueryClient();
  const saved = useQuery({ queryKey: ['saved', gameId], queryFn: ({ signal }) => api.savedMoves(gameId, signal) });
  const remove = useMutation({ mutationFn: (id: number) => api.removeSaved(id), onSuccess: () => client.invalidateQueries({ queryKey: ['saved', gameId] }) });
  if (saved.error) return <Failure error={saved.error} retry={() => void saved.refetch()} />;
  const items = [...(saved.data?.items ?? [])].sort((a, b) => a.ply - b.ply);
  if (saved.data && items.length === 0) return <p className="muted">{t('saved.empty')}</p>;
  return (
    <ul className="saved">
      {items.map((item) => (
        <li key={item.id}>
          <button type="button" onClick={() => onPly(item.ply)}>
            <span className="number muted">{Math.ceil(item.ply / 2)}{item.side === 'white' ? '.' : '…'}</span> <strong>{item.san}</strong>
            {item.category && <span className="grade-name"><span className={`grade ${item.category}`} aria-hidden="true">{SYMBOL[item.category]}</span>{t(`cat.${item.category}`)}</span>}
            {item.kind === 'auto' && <span className="muted small-text">{t('saved.auto')}</span>}
            {item.note && <span className="note">{item.note}</span>}
          </button>
          <IconButton icon="close" label={t('saved.remove')} onClick={() => remove.mutate(item.id)} />
        </li>
      ))}
    </ul>
  );
}
