import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { downloadSelection, listIds, removeJobs, thumbnailUrl, type Format, type Job, type Sort } from '../api';
import { bytes, dateTime, duration, jobFormat, jobTitle } from '../format';
import { useDebounced, useJobs } from '../hooks';
import { Empty, Pager, Pick, Search } from './Filters';
import Frame from './Frame';
import Player from './Player';

const SIZE = 24;
const VIEW_KEY = 'library-view';
type Kind = 'all' | 'video' | 'audio';
type View = 'grid' | 'list';
const FORMATS: Record<Kind, Format[] | undefined> = { all: undefined, video: ['mp4', 'webm'], audio: ['mp3'] };

const readView = (): View => (localStorage.getItem(VIEW_KEY) === 'list' ? 'list' : 'grid');

export default function Library() {
  const client = useQueryClient();
  const [q, setQ] = useState('');
  const [kind, setKind] = useState<Kind>('all');
  const [captions, setCaptions] = useState<'any' | 'with'>('any');
  const [sort, setSort] = useState<Sort>('newest');
  const [page, setPage] = useState(0);
  const [open, setOpen] = useState<Job>();
  const [view, setView] = useState<View>(readView);
  const [selecting, setSelecting] = useState(false);
  const [selection, setSelection] = useState<{ picked: Map<string, number | null>; allBytes: number | null }>({
    picked: new Map(),
    allBytes: null,
  });
  const [actionError, setActionError] = useState<string>();
  const search = useDebounced(q.trim());
  const picked = selection.picked;
  const allBytes = selection.allBytes;
  const selectGen = useRef(0);
  const clear = () => setSelection({ picked: new Map(), allBytes: null });
  const and = <T,>(set: (value: T) => void) => (value: T) => {
    set(value);
    setPage(0);
    selectGen.current += 1;
    clear();
  };
  const changeView = (next: View) => {
    setView(next);
    localStorage.setItem(VIEW_KEY, next);
  };
  const query = {
    q: search,
    status: ['done'] as const,
    format: FORMATS[kind],
    subtitles: captions === 'with' ? true : undefined,
    sort,
  };
  const { data, error } = useJobs({ ...query, status: ['done'], page, size: SIZE });
  useEffect(() => {
    if (!data || page === 0 || page * SIZE < data.total) return;
    setPage(Math.max(0, Math.ceil(data.total / SIZE) - 1));
  }, [data, page]);
  const filtered = Boolean(search) || kind !== 'all' || captions !== 'any';
  const selectedBytes = allBytes ?? [...picked.values()].reduce<number>((sum, size) => sum + (size ?? 0), 0);
  const countLabel = picked.size === 1 ? '1 selecionado' : `${picked.size} selecionados`;

  const leaveSelect = () => {
    setSelecting(false);
    clear();
  };
  const toggle = (job: Job) => {
    setSelection((current) => {
      const selected = current.picked.has(job.id);
      const next = new Map(current.picked);
      if (selected) next.delete(job.id);
      else next.set(job.id, job.filesize);
      const allBytes = current.allBytes == null
        ? null
        : current.allBytes + (selected ? -(job.filesize ?? 0) : (job.filesize ?? 0));
      return { picked: next, allBytes };
    });
  };
  const activate = (job: Job) => {
    if (selecting) toggle(job);
    else setOpen(job);
  };
  const selectAll = async () => {
    const started = selectGen.current;
    const liveQ = q.trim();
    setActionError(undefined);
    try {
      const result = await listIds({ ...query, q: liveQ, status: ['done'] });
      if (started !== selectGen.current) return;
      const next = new Map<string, number | null>();
      for (const id of result.ids) {
        next.set(id, data?.items.find((job) => job.id === id)?.filesize ?? null);
      }
      setSelection({ picked: next, allBytes: result.bytes });
      setSelecting(true);
    } catch (err) {
      if (started !== selectGen.current) return;
      setActionError(err instanceof Error ? err.message : 'Não foi possível preparar o download.');
    }
  };
  const download = async () => {
    setActionError(undefined);
    try {
      await downloadSelection([...picked.keys()]);
    } catch {
      setActionError('Não foi possível preparar o download.');
    }
  };
  const remove = async () => {
    const sizeText = bytes(selectedBytes);
    const message = picked.size === 1
      ? `Remover 1 vídeo (${sizeText})? Essa ação não tem volta.`
      : `Remover ${picked.size} vídeos (${sizeText})? Essa ação não tem volta.`;
    if (!confirm(message)) return;
    setActionError(undefined);
    try {
      await removeJobs([...picked.keys()]);
      leaveSelect();
      await client.invalidateQueries({ queryKey: ['jobs'] });
      await client.invalidateQueries({ queryKey: ['stats'] });
    } catch {
      setActionError('Não foi possível remover os vídeos.');
    }
  };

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
      <div className="library-tools">
        <div className="view-toggle">
          <button type="button" aria-pressed={view === 'grid'} onClick={() => changeView('grid')}>Grade</button>
          <button type="button" aria-pressed={view === 'list'} onClick={() => changeView('list')}>Lista</button>
        </div>
        <button type="button" aria-pressed={selecting} onClick={() => (selecting ? leaveSelect() : setSelecting(true))}>
          Selecionar
        </button>
        {selecting && <button type="button" onClick={selectAll}>Selecionar todos</button>}
      </div>
      {picked.size > 0 && (
        <div className="selection-bar">
          <strong>{countLabel}</strong>
          <span>{bytes(selectedBytes)}</span>
          <button type="button" onClick={selectAll}>Selecionar todos</button>
          <button type="button" onClick={download}>Baixar</button>
          <button type="button" onClick={remove}>Remover</button>
          <button type="button" onClick={clear}>Limpar seleção</button>
        </div>
      )}
      {actionError && <p className="bad" role="alert">{actionError}</p>}
      {error && <p className="bad" role="alert">{error.message}</p>}
      {data && data.items.length === 0 && (
        filtered
          ? <Empty title="Nada encontrado">Mude a pesquisa ou os filtros para ver outros itens.</Empty>
          : <Empty title="A biblioteca está vazia">Os downloads concluídos aparecem aqui, prontos para assistir.</Empty>
      )}
      {view === 'grid' ? (
        <ul className="shelf">
          {data?.items.map((job) => (
            <li key={job.id} className={picked.has(job.id) ? 'picked' : undefined}>
              <button
                className="title"
                aria-pressed={selecting ? picked.has(job.id) : undefined}
                onClick={() => activate(job)}
              >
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
      ) : (
        <ul className="rows">
          {data?.items.map((job) => (
            <li key={job.id} className={picked.has(job.id) ? 'row picked' : 'row'}>
              <input
                type="checkbox"
                aria-label={`Selecionar ${jobTitle(job)}`}
                checked={picked.has(job.id)}
                onChange={() => toggle(job)}
              />
              <button className="title row-open" onClick={() => activate(job)}>
                <Frame src={thumbnailUrl(job)} />
                <span>
                  <strong>{jobTitle(job)}</strong>
                  <span className="facts">
                    {job.channel && <span>{job.channel}</span>}
                    <span>{jobFormat(job)}</span>
                    {job.filesize != null && <span>{bytes(job.filesize)}</span>}
                    {job.duration != null && <span>{duration(job.duration)}</span>}
                    <span>{dateTime(job.created_at)}</span>
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {data && <Pager page={page} size={SIZE} total={data.total} onPage={setPage} />}
      {open && <Player job={open} onClose={() => setOpen(undefined)} />}
    </section>
  );
}
