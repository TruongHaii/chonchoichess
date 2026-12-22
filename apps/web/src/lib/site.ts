import { useQuery } from '@tanstack/react-query';
import { api } from '@/api/client';

/** True on the public copy of the site, where the owner's actions and the AI guide do not exist. Until the server
 * has answered, the owner's site is assumed: the public server refuses those actions anyway. */
export function usePublic(): boolean {
  const health = useQuery({ queryKey: ['health'], queryFn: ({ signal }) => api.health(signal), staleTime: Infinity, retry: false });
  return health.data?.mode === 'public';
}
