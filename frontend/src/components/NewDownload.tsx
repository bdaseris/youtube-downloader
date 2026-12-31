import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState, type FormEvent } from 'react';
import { create, type Format, type Preview } from '../api';
import { language } from '../format';
import { useStats } from '../hooks';

const FORMATS: { value: Format; name: string; hint: string }[] = [
  { value: 'mp4', name: 'MP4', hint: 'vídeo' },
  { value: 'webm', name: 'WebM', hint: 'vídeo' },
  { value: 'mp3', name: 'MP3', hint: 'só áudio' },
];
const QUALITIES = [
  { value: 720, name: '720p' },
  { value: 1080, name: '1080p' },
  { value: 2160, name: '4K' },
];
const MAX_SUBTITLES = 5;

type Props = { url: string; onUrl: (url: string) => void; preview?: Preview };

export default function NewDownload({ url, onUrl, preview }: Props) {
  const [format, setFormat] = useState<Format>('mp4');
  const [quality, setQuality] = useState(1080);
  const [subtitles, setSubtitles] = useState<string[]>([]);
  const [authorized, setAuthorized] = useState(false);
  const client = useQueryClient();
  const { data: stats } = useStats();
  const blocked = Boolean(stats?.quota.blocked);
  const add = useMutation({
    mutationFn: create,
    onSuccess: () => {
      onUrl('');
      client.invalidateQueries({ queryKey: ['jobs'] });
    },
  });
  useEffect(() => setSubtitles([]), [preview?.video_id]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    add.mutate({ url: url.trim(), format, quality, subtitles, authorized });
  };
  const toggle = (code: string) =>
    setSubtitles((all) => (all.includes(code) ? all.filter((c) => c !== code) : [...all, code]));

  return (
    <form className="capture" onSubmit={submit}>
      <h1>Cole o link, guarde o vídeo</h1>
      <label className="url">
        Link do YouTube
        <input
          type="url"
          required
          value={url}
          onChange={(e) => {
            add.reset();
            onUrl(e.target.value);
          }}
          placeholder="https://www.youtube.com/watch?v=…"
          autoComplete="off"
          spellCheck={false}
        />
      </label>
      <div className="options">
        <fieldset>
          <legend>Formato</legend>
          <div className="segments">
            {FORMATS.map((f) => (
              <label key={f.value}>
                <input type="radio" name="format" checked={format === f.value} onChange={() => setFormat(f.value)} />
                <span>{f.name} <small>{f.hint}</small></span>
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset disabled={format === 'mp3'}>
          <legend>Resolução máxima</legend>
          <div className="segments">
            {QUALITIES.map((q) => (
              <label key={q.value}>
                <input type="radio" name="quality" checked={quality === q.value} onChange={() => setQuality(q.value)} />
                <span>{q.name}</span>
              </label>
            ))}
          </div>
        </fieldset>
      </div>
      {preview && (
        <fieldset>
          <legend>Legendas {preview.subtitles.length > 0 && `(até ${MAX_SUBTITLES})`}</legend>
          {preview.subtitles.length === 0 && <p className="hint">Este vídeo não tem legendas.</p>}
          <div className="chips">
            {preview.subtitles.map(({ code, automatic }) => (
              <label key={code}>
                <input
                  type="checkbox"
                  checked={subtitles.includes(code)}
                  disabled={!subtitles.includes(code) && subtitles.length >= MAX_SUBTITLES}
                  onChange={() => toggle(code)}
                />
                <span>{language(code)} {automatic && <small>automática</small>}</span>
              </label>
            ))}
          </div>
        </fieldset>
      )}
      <label className="consent">
        <input type="checkbox" required checked={authorized} onChange={(e) => setAuthorized(e.target.checked)} />
        Tenho autorização para baixar este conteúdo.
      </label>
      <div className="submit">
        {blocked && (
          <p className="bad" role="alert">
            Armazenamento da plataforma cheio. Novos downloads voltam quando houver espaço.
          </p>
        )}
        <button className="primary" disabled={add.isPending || blocked}>Adicionar à fila</button>
        <p role="status" className={add.error ? 'bad' : undefined}>
          {add.error?.message ?? (add.isSuccess ? 'Adicionado à fila.' : '')}
        </p>
      </div>
    </form>
  );
}
