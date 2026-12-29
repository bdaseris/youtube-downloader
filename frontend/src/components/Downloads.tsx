import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { preview } from '../api';
import { isVideoUrl } from '../format';
import { useDebounced } from '../hooks';
import History from './History';
import Monitor from './Monitor';
import NewDownload from './NewDownload';

export default function Downloads() {
  const [url, setUrl] = useState('');
  const settled = useDebounced(url.trim());
  const valid = isVideoUrl(settled) && settled === url.trim();
  const query = useQuery({
    queryKey: ['preview', settled],
    queryFn: ({ signal }) => preview(settled, signal),
    enabled: valid,
    staleTime: 600_000,
    retry: false,
  });
  const data = valid ? query.data : undefined;
  return (
    <>
      <section className="bay" aria-label="Novo download">
        <NewDownload url={url} onUrl={setUrl} preview={data} />
        <Monitor preview={data} loading={valid && query.isFetching} error={valid ? query.error : null} />
      </section>
      <History />
    </>
  );
}
