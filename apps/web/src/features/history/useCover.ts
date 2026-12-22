import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';

/** Downloads the months that a period still misses, once. A failure waits for the user. Both ways the numbers are read again. */
export function useCover(username: string, days: { from: string; to: string } | null, zone: string, missing: boolean | undefined) {
  const client = useQueryClient();
  return useQuery({
    queryKey: ['cover', username, days?.from, days?.to, zone],
    queryFn: async () => {
      try {
        return await api.cover(username, { ...days!, tz: zone });
      } finally {
        void client.invalidateQueries({ queryKey: ['games', username] });
        // A linked game that was not stored yet may have come with this download.
        void client.invalidateQueries({ queryKey: ['game'], predicate: (query) => query.state.status === 'error' });
      }
    },
    enabled: !!days && !!missing,
    staleTime: 0, gcTime: 0, retry: false, refetchOnReconnect: false,
  });
}
