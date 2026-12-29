import { remoteThumbnail, thumbnailUrl, type Job, type Preview } from '../api';
import { bytes, count, day, duration, jobTitle } from '../format';
import { useJobActions, useJobs } from '../hooks';
import Frame from './Frame';

function Running({ job }: { job: Job }) {
  const { cancel } = useJobActions();
  const title = jobTitle(job);
  return (
    <>
      <Frame src={thumbnailUrl(job)} progress={job.progress} label={`Progresso de ${title}`}>
        <strong className="readout">{Math.round(job.progress)}<small>%</small></strong>
      </Frame>
      <div className="caption">
        <div>
          <h2>{title}</h2>
          <p>
            {job.message}
            {job.speed ? `, ${bytes(job.speed)}/s` : ''}
            {job.eta != null ? `, faltam ${duration(job.eta)}` : ''}
          </p>
        </div>
        <button disabled={job.cancel_requested || cancel.isPending} onClick={() => cancel.mutate(job.id)}>
          {job.cancel_requested ? 'Cancelando' : 'Cancelar'}
        </button>
      </div>
    </>
  );
}

function Details({ preview }: { preview: Preview }) {
  const facts = [
    preview.view_count != null && `${count(preview.view_count)} visualizações`,
    preview.upload_date && `publicado em ${day(preview.upload_date)}`,
    preview.max_height && `disponível em até ${preview.max_height}p`,
  ].filter(Boolean);
  return (
    <>
      <Frame src={remoteThumbnail(preview.video_id)}>
        {preview.duration != null && <span className="badge">{duration(preview.duration)}</span>}
      </Frame>
      <div className="caption">
        <div>
          <h2>{preview.title}</h2>
          <p>{preview.channel}</p>
          <p>{facts.join(', ')}</p>
        </div>
      </div>
    </>
  );
}

type Props = { preview?: Preview; loading: boolean; error: Error | null };

/** Shows the pasted video; without one, the download in progress. */
export default function Monitor({ preview, loading, error }: Props) {
  const { data } = useJobs({ status: ['running'], page: 0, size: 1 });
  const running = data?.items.find((job) => job.status === 'running');
  let content;
  if (preview) content = <Details preview={preview} />;
  else if (loading || error)
    content = (
      <>
        <Frame><div className={loading ? 'raster scanning' : 'raster'} /></Frame>
        <div className="caption">
          <div role="status">
            <h2>{loading ? 'Lendo o vídeo' : 'Não foi possível ler este vídeo'}</h2>
            <p className={error ? 'bad' : undefined}>
              {error ? error.message : 'Buscando título, imagem e legendas.'}
            </p>
          </div>
        </div>
      </>
    );
  else if (running) content = <Running job={running} />;
  else
    content = (
      <>
        <Frame><div className="raster" /></Frame>
        <div className="caption">
          <div>
            <h2>Nenhum download em andamento</h2>
            <p>O vídeo do link que você colar aparece aqui.</p>
          </div>
        </div>
      </>
    );
  return <div className="monitor">{content}</div>;
}
