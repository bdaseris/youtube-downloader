import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { createContext, useContext, useEffect, useState } from 'react';
import { cancel, list, retry, stats, type Job, type Page, type Query } from './api';

/** True while the event stream is open; otherwise the lists fall back to polling. */
export const LiveContext = createContext(false);

export function useLiveUpdates(): boolean {
  const client = useQueryClient();
  const [live, setLive] = useState(false);

  useEffect(() => {
    const source = new EventSource('/api/events');
    const refresh = () => {
      client.invalidateQueries({ queryKey: ['jobs'] });
      client.invalidateQueries({ queryKey: ['stats'] });
    };
    source.onopen = () => {
      setLive(true);
      refresh(); // Catch up with whatever happened while disconnected.
    };
    source.onerror = () => setLive(false);
    source.addEventListener('job', (event) => {
      const job: Job = JSON.parse((event as MessageEvent<string>).data);
      // Progress is patched in place. A new status can change which lists the
      // job belongs to, so those are fetched again.
      let known = false;
      for (const [key, page] of client.getQueriesData<Page>({ queryKey: ['jobs'] })) {
        const current = page?.items.find((item) => item.id === job.id);
        if (!page || !current) continue;
        known ||= current.status === job.status;
        client.setQueryData<Page>(key, {
          ...page,
          items: page.items.map((item) => (item.id === job.id ? job : item)),
        });
      }
      if (!known) refresh();
    });
    return () => source.close();
  }, [client]);

  return live;
}

export function useJobs(query: Query) {
  const live = useContext(LiveContext);
  return useQuery({
    queryKey: ['jobs', query],
    queryFn: () => list(query),
    refetchInterval: live ? 30_000 : 2_000,
    placeholderData: keepPreviousData,
  });
}

export function useStats() {
  const live = useContext(LiveContext);
  return useQuery({ queryKey: ['stats'], queryFn: stats, refetchInterval: live ? 30_000 : 5_000 });
}

export function useJobActions() {
  const client = useQueryClient();
  const onSettled = () => client.invalidateQueries({ queryKey: ['jobs'] });
  return {
    cancel: useMutation({ mutationFn: cancel, onSettled }),
    retry: useMutation({ mutationFn: retry, onSettled }),
  };
}

export function useDebounced<T>(value: T, delay = 350): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return settled;
}
