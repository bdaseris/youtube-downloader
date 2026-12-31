import { useMemo, useState } from 'react';
import { fileUrl, thumbnailUrl, type Format, type Job, type Sort, type Status } from '../api';
import { bytes, dateTime, duration, jobFormat, jobTitle } from '../format';
import { useDebounced, useJobActions, useJobs } from '../hooks';
import { Empty, Pager, Pick, Search } from './Filters';
import Frame from './Frame';

const STATUS: Record<Status, string> = {
  queued: 'Na fila',
  running: 'Baixando',
  done: 'Concluído',
  error: 'Erro',
  cancelled: 'Cancelado',
  expired: 'Expirado',
};
const SIZE = 25;
type Period = 'any' | 'today' | 'week' | 'month' | 'custom';

/** Turns the chosen period into the local-time interval sent to the API. */
export function interval(period: Period, from: string, to: string): { since?: string; until?: string } {
  if (period === 'any') return {};
  if (period === 'custom') {
    const until = to ? new Date(`${to}T00:00`) : undefined;
    until?.setDate(until.getDate() + 1); // The last day is included.
    return { since: from ? new Date(`${from}T00:00`).toISOString() : undefined, until: until?.toISOString() };
  }
  const start = new Date();
  start.setHours(0, 0, 0, 0);
  start.setDate(start.getDate() - { today: 0, week: 6, month: 29 }[period]);
  return { since: start.toISOString() };
}

function Row({ job }: { job: Job }) {
  const { cancel, retry } = useJobActions();
  const title = jobTitle(job);
  const running = job.status === 'running';
  const facts = [
    job.channel,
    jobFormat(job),
    job.duration != null && duration(job.duration),
    job.filesize != null && bytes(job.filesize),
    dateTime(job.created_at),
  ].filter(Boolean) as string[];
  const failure = cancel.error ?? retry.error;
  return (
    <li className={`job ${job.status}`}>
      <Frame src={thumbnailUrl(job)} progress={running ? job.progress : undefined} label={`Progresso de ${title}`} />
      <div className="about">
        <h3>{title}</h3>
        <ul className="facts">{facts.map((fact) => <li key={fact}>{fact}</li>)}</ul>
        {(running || job.status === 'error' || job.message.startsWith('Concluído,')) && (
          <p className={job.status === 'error' ? 'bad' : undefined}>{job.message}</p>
        )}
        {failure && <p className="bad" role="alert">{failure.message}</p>}
      </div>
      <strong className="status">{running ? `${Math.round(job.progress)}%` : STATUS[job.status]}</strong>
      <div className="actions">
        {(running || job.status === 'queued') && (
          <button
            aria-label={`Cancelar ${title}`}
            disabled={job.cancel_requested || cancel.isPending}
            onClick={() => cancel.mutate(job.id)}
          >
            {job.cancel_requested ? 'Cancelando' : 'Cancelar'}
          </button>
        )}
        {(job.status === 'error' || job.status === 'cancelled') && (
          <button aria-label={`Tentar novamente ${title}`} disabled={retry.isPending} onClick={() => retry.mutate(job.id)}>
            Tentar novamente
          </button>
        )}
        {job.status === 'done' && (
          <a className="button" aria-label={`Salvar arquivo ${title}`} href={fileUrl(job.id)}>Salvar arquivo</a>
        )}
      </div>
    </li>
  );
}

export default function History() {
  const [q, setQ] = useState('');
  const [status, setStatus] = useState<Status | 'any'>('any');
  const [format, setFormat] = useState<Format | 'any'>('any');
  const [period, setPeriod] = useState<Period>('any');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [sort, setSort] = useState<Sort>('newest');
  const [page, setPage] = useState(0);
  const search = useDebounced(q.trim());
  const range = useMemo(() => interval(period, from, to), [period, from, to]);
  /** Any change of filter goes back to the first page. */
  const and = <T,>(set: (value: T) => void) => (value: T) => {
    set(value);
    setPage(0);
  };
  const filtered = Boolean(search) || status !== 'any' || format !== 'any' || period !== 'any';
  const { data, error } = useJobs({
    q: search,
    status: status === 'any' ? undefined : [status],
    format: format === 'any' ? undefined : [format],
    ...range,
    sort,
    page,
    size: SIZE,
  });

  return (
    <section aria-labelledby="history">
      <div className="heading">
        <h2 id="history">Fila e histórico</h2>
        {data && <span>{data.total === 1 ? '1 download' : `${data.total} downloads`}</span>}
      </div>
      <div className="filters">
        <Search value={q} onChange={and(setQ)} />
        <Pick label="Situação" value={status} onChange={and(setStatus)} options={[
          { value: 'any', name: 'Todas' },
          ...(Object.keys(STATUS) as Status[]).map((value) => ({ value, name: STATUS[value] })),
        ]} />
        <Pick label="Formato" value={format} onChange={and(setFormat)} options={[
          { value: 'any', name: 'Todos' }, { value: 'mp4', name: 'MP4' },
          { value: 'webm', name: 'WebM' }, { value: 'mp3', name: 'MP3' },
        ]} />
        <Pick label="Período" value={period} onChange={and(setPeriod)} options={[
          { value: 'any', name: 'Qualquer data' }, { value: 'today', name: 'Hoje' },
          { value: 'week', name: 'Últimos 7 dias' }, { value: 'month', name: 'Últimos 30 dias' },
          { value: 'custom', name: 'Escolher datas' },
        ]} />
        {period === 'custom' && (
          <>
            <label className="field">De<input type="date" value={from} max={to || undefined} onChange={(e) => and(setFrom)(e.target.value)} /></label>
            <label className="field">Até<input type="date" value={to} min={from || undefined} onChange={(e) => and(setTo)(e.target.value)} /></label>
          </>
        )}
        <Pick label="Ordem" value={sort} onChange={and(setSort)} options={[
          { value: 'newest', name: 'Mais recentes' }, { value: 'oldest', name: 'Mais antigos' },
          { value: 'title', name: 'Título' }, { value: 'largest', name: 'Maior arquivo' },
          { value: 'longest', name: 'Maior duração' },
        ]} />
      </div>
      {error && <p className="bad" role="alert">{error.message}</p>}
      {data && data.items.length === 0 && (
        filtered
          ? <Empty title="Nada encontrado">Mude a pesquisa ou os filtros para ver outros downloads.</Empty>
          : <Empty title="Nenhum download ainda">Cole um link acima para começar.</Empty>
      )}
      <ul className="jobs">{data?.items.map((job) => <Row key={job.id} job={job} />)}</ul>
      {data && <Pager page={page} size={SIZE} total={data.total} onPage={setPage} />}
    </section>
  );
}
