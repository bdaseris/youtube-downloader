import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { downloadSelection, listIds, removeJobs, thumbnailUrl, type Format, type Job, type Sort } from '../api';
import { bytes, dateTime, duration, jobFormat, jobTitle } from '../format';
import { useDebounced, useJobs } from '../hooks';
import { Empty, Pager, Pick, Search } from './Filters';
import Frame from './Frame';
import { CloseIcon, DownloadIcon, GridIcon, ListIcon, PlayIcon, TrashIcon } from './Icons';
import Player from './Player';

const SIZE = 24;
const VIEW_KEY = 'library-view';
type Kind = 'all' | 'video' | 'audio';
type View = 'grid' | 'list';
const FORMATS: Record<Kind, Format[] | undefined> = { all: undefined, video: ['mp4', 'webm'], audio: ['mp3'] };

const readView = (): View => (localStorage.getItem(VIEW_KEY) === 'list' ? 'list' : 'grid');

type ItemProps = { job: Job; picked: boolean; onToggle: (job: Job) => void; onPlay: (job: Job) => void; children: ReactNode };

/** The whole item selects; only the button over the picture plays. */
function Item({ job, picked, onToggle, onPlay, children }: ItemProps) {
  const play = `${job.format === 'mp3' ? 'Ouvir' : 'Assistir'} ${jobTitle(job)}`;
  return (
    <li className={picked ? 'item picked' : 'item'}>
      <label className="title">
        <input
          type="checkbox"
          className="tick"
          aria-label={`Selecionar ${jobTitle(job)}`}
          checked={picked}
          onChange={() => onToggle(job)}
        />
        {children}
      </label>
      <div className="stage">
        <button type="button" className="play" aria-label={play} title={job.format === 'mp3' ? 'Ouvir' : 'Assistir'} onClick={() => onPlay(job)}>
          <PlayIcon />
        </button>
      </div>
    </li>
  );
}

export default function Library() {
  const client = useQueryClient();
  const [q, setQ] = useState('');
  const [kind, setKind] = useState<Kind>('all');
  const [captions, setCaptions] = useState<'any' | 'with'>('any');
  const [sort, setSort] = useState<Sort>('newest');
  const [page, setPage] = useState(0);
  const [open, setOpen] = useState<Job>();
  const [view, setView] = useState<View>(readView);
  const [selection, setSelection] = useState<{ picked: Map<string, number | null>; allBytes: number | null }>({
    picked: new Map(),
    allBytes: null,
  });
  const [actionError, setActionError] = useState<string>();
  const search = useDebounced(q.trim());
  const picked = selection.picked;
  const allBytes = selection.allBytes;
  const selectGen = useRef(0);
  const master = useRef<HTMLInputElement>(null);
  const clear = () => {
    selectGen.current += 1;
    setSelection({ picked: new Map(), allBytes: null });
  };
  const and = <T,>(set: (value: T) => void) => (value: T) => {
    set(value);
    setPage(0);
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

  const selecting = picked.size > 0;
  const allPicked = selecting && picked.size >= (data?.total ?? Infinity);

  useEffect(() => {
    if (master.current) master.current.indeterminate = selecting && !allPicked;
  }, [selecting, allPicked]);
  useEffect(() => {
    // With the player open, Escape only closes the player.
    if (!selecting || open) return;
    const onKey = (event: KeyboardEvent) => {
      // In the search box and the menus, Escape already has a meaning.
      if (event.key !== 'Escape' || (event.target as Element).matches('input[type=search], select')) return;
      clear();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [selecting, open]);

  /** The pressed button goes away with the selection, so focus needs a new home. */
  const dismiss = () => {
    clear();
    master.current?.focus();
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
      dismiss();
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
      <div className={selecting ? 'library-tools active' : 'library-tools'}>
        <label className="check">
          <input
            ref={master}
            type="checkbox"
            className="tick"
            aria-label="Selecionar todos"
            checked={allPicked}
            disabled={!data?.total}
            onChange={() => (allPicked ? clear() : selectAll())}
          />
          {!selecting && <span>Selecionar todos</span>}
        </label>
        <div className="selection" role="status">
          {selecting && <><strong>{countLabel}</strong><span>{bytes(selectedBytes)}</span></>}
        </div>
        {selecting && (
          <div className="selection-actions">
            <button type="button" className="primary" aria-label="Baixar" title="Baixar" onClick={download}>
              <DownloadIcon /><span>Baixar</span>
            </button>
            <button type="button" className="danger" aria-label="Remover" title="Remover" onClick={remove}>
              <TrashIcon /><span>Remover</span>
            </button>
            <button type="button" className="quiet" aria-label="Limpar seleção" title="Limpar seleção (Esc)" onClick={dismiss}>
              <CloseIcon />
            </button>
          </div>
        )}
        <div className="view-toggle" role="group" aria-label="Visualização">
          <button type="button" aria-label="Grade" title="Grade" aria-pressed={view === 'grid'} onClick={() => changeView('grid')}>
            <GridIcon />
          </button>
          <button type="button" aria-label="Lista" title="Lista" aria-pressed={view === 'list'} onClick={() => changeView('list')}>
            <ListIcon />
          </button>
        </div>
      </div>
      {actionError && <p className="bad" role="alert">{actionError}</p>}
      {error && <p className="bad" role="alert">{error.message}</p>}
      {data && data.items.length === 0 && (
        filtered
          ? <Empty title="Nada encontrado">Mude a pesquisa ou os filtros para ver outros itens.</Empty>
          : <Empty title="A biblioteca está vazia">Os downloads concluídos aparecem aqui, prontos para assistir.</Empty>
      )}
      <ul className={view === 'grid' ? 'shelf' : 'rows'}>
        {data?.items.map((job) => (
          <Item key={job.id} job={job} picked={picked.has(job.id)} onToggle={toggle} onPlay={setOpen}>
            {view === 'grid' ? (
              <>
                <Frame src={thumbnailUrl(job)}>
                  {job.duration != null && <span className="badge">{duration(job.duration)}</span>}
                </Frame>
                <strong>{jobTitle(job)}</strong>
                {job.channel && <span>{job.channel}</span>}
                <span>{jobFormat(job)}{job.filesize != null && `, ${bytes(job.filesize)}`}</span>
              </>
            ) : (
              <>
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
              </>
            )}
          </Item>
        ))}
      </ul>
      {data && <Pager page={page} size={SIZE} total={data.total} onPage={setPage} />}
      {open && <Player job={open} onClose={() => setOpen(undefined)} />}
    </section>
  );
}
