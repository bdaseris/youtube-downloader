import { useState } from 'react';
import { thumbnailUrl, type Format, type Job, type Sort } from '../api';
import { bytes, duration, jobFormat, jobTitle } from '../format';
import { useDebounced, useJobs } from '../hooks';
import { Empty, Pager, Pick, Search } from './Filters';
import Frame from './Frame';
import Player from './Player';

const SIZE = 24;
type Kind = 'all' | 'video' | 'audio';
const FORMATS: Record<Kind, Format[] | undefined> = { all: undefined, video: ['mp4', 'webm'], audio: ['mp3'] };

export default function Library() {
  const [q, setQ] = useState('');
  const [kind, setKind] = useState<Kind>('all');
  const [captions, setCaptions] = useState<'any' | 'with'>('any');
  const [sort, setSort] = useState<Sort>('newest');
  const [page, setPage] = useState(0);
  const [open, setOpen] = useState<Job>();
  const search = useDebounced(q.trim());
  const and = <T,>(set: (value: T) => void) => (value: T) => {
    set(value);
    setPage(0);
  };
  const { data, error } = useJobs({
    q: search,
    status: ['done'],
    format: FORMATS[kind],
    subtitles: captions === 'with' ? true : undefined,
    sort,
    page,
    size: SIZE,
  });
  const filtered = Boolean(search) || kind !== 'all' || captions !== 'any';

  return (
    <section aria-labelledby="library">
      <div className="heading">
        <h1 id="library">Biblioteca</h1>
        {data && <span>{data.total === 1 ? '1 item' : `${data.total} itens`}</span>}
      </div>
      <div className="filters">
        <Search value={q} onChange={and(setQ)} />
        <Pick label="Tipo" value={kind} onChange={and(setKind)} options={[
          { value: 'all', name: 'Tudo' }, { value: 'video', name: 'Vídeo' }, { value: 'audio', name: 'Áudio' },
        ]} />
        <Pick label="Legendas" value={captions} onChange={and(setCaptions)} options={[
          { value: 'any', name: 'Com ou sem' }, { value: 'with', name: 'Só com legenda' },
        ]} />
        <Pick label="Ordem" value={sort} onChange={and(setSort)} options={[
          { value: 'newest', name: 'Mais recentes' }, { value: 'oldest', name: 'Mais antigos' },
          { value: 'title', name: 'Título' }, { value: 'largest', name: 'Maior arquivo' },
          { value: 'longest', name: 'Maior duração' },
        ]} />
      </div>
      {error && <p className="bad" role="alert">{error.message}</p>}
      {data && data.items.length === 0 && (
        filtered
          ? <Empty title="Nada encontrado">Mude a pesquisa ou os filtros para ver outros itens.</Empty>
          : <Empty title="A biblioteca está vazia">Os downloads concluídos aparecem aqui, prontos para assistir.</Empty>
      )}
      <ul className="shelf">
        {data?.items.map((job) => (
          <li key={job.id}>
            <button className="title" onClick={() => setOpen(job)}>
              <Frame src={thumbnailUrl(job)}>
                {job.duration != null && <span className="badge">{duration(job.duration)}</span>}
              </Frame>
              <strong>{jobTitle(job)}</strong>
              {job.channel && <span>{job.channel}</span>}
              <span>{jobFormat(job)}{job.filesize != null && `, ${bytes(job.filesize)}`}</span>
            </button>
          </li>
        ))}
      </ul>
      {data && <Pager page={page} size={SIZE} total={data.total} onPage={setPage} />}
      {open && <Player job={open} onClose={() => setOpen(undefined)} />}
    </section>
  );
}
