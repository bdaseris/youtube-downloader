import { useQuery } from '@tanstack/react-query';
import { useEffect, useRef } from 'react';
import { detail, fileUrl, streamUrl, subtitleUrl, thumbnailUrl, type Job } from '../api';
import { bytes, count, dateTime, day, duration, jobTitle, language } from '../format';

function facts(job: Job): [string, string][] {
  const rows: [string, string | null | false][] = [
    ['Canal', job.channel],
    ['Publicado em', job.upload_date && day(job.upload_date)],
    ['Visualizações', job.view_count != null && count(job.view_count)],
    ['Duração', job.duration != null && duration(job.duration)],
    ['Imagem', job.format !== 'mp3' && job.width != null && job.height != null
      && `${job.width} × ${job.height}${job.fps ? `, ${Math.round(job.fps)} fps` : ''}`],
    ['Vídeo', job.format !== 'mp3' && job.vcodec],
    ['Áudio', job.format === 'mp3' ? 'mp3' : job.acodec],
    ['Tamanho', job.filesize != null && bytes(job.filesize)],
    ['Baixado em', dateTime(job.created_at)],
  ];
  return rows.filter((row): row is [string, string] => Boolean(row[1]));
}

export default function Player({ job, onClose }: { job: Job; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const { data } = useQuery({ queryKey: ['job', job.id], queryFn: () => detail(job.id) });
  useEffect(() => {
    const element = dialog.current!;
    if (!element.open) element.showModal();
    return () => element.close();
  }, []);
  const title = jobTitle(job);
  const tracks = job.subtitles.map((code, index) => (
    <track key={code} kind="subtitles" src={subtitleUrl(job.id, code)} srcLang={code.replace(/-orig$/, '')} label={language(code)} default={index === 0} />
  ));
  return (
    <dialog ref={dialog} className="player" aria-label={title} onCancel={(e) => { e.preventDefault(); onClose(); }}
      onClick={(e) => e.target === dialog.current && onClose()}>
      <div className="sheet">
        <div className="screen">
          {job.format === 'mp3' ? (
            <>
              <img src={thumbnailUrl(job)} alt="" />
              <audio controls src={streamUrl(job.id)} />
            </>
          ) : (
            <video controls playsInline poster={thumbnailUrl(job)} src={streamUrl(job.id)}>{tracks}</video>
          )}
        </div>
        <div className="info">
          <h2>{title}</h2>
          <div className="actions">
            <a className="button primary" href={fileUrl(job.id)}>Salvar arquivo</a>
            {job.subtitles.map((code) => (
              <a className="button" key={code} href={subtitleUrl(job.id, code)}>Salvar legenda: {language(code)}</a>
            ))}
            <a className="button" href={job.url} target="_blank" rel="noreferrer">Abrir no YouTube</a>
            <button onClick={onClose}>Fechar</button>
          </div>
          <dl>{facts(job).map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
          {data?.description && <p className="description">{data.description}</p>}
        </div>
      </div>
    </dialog>
  );
}
