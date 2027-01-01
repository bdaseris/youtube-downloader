export type Status = 'queued' | 'running' | 'done' | 'error' | 'cancelled' | 'expired';
export type Format = 'mp4' | 'webm' | 'mp3';
export type Sort = 'newest' | 'oldest' | 'title' | 'largest' | 'longest';

export type Job = {
  id: string;
  url: string;
  video_id: string;
  format: Format;
  quality: number;
  status: Status;
  progress: number;
  message: string;
  filename: string | null;
  created_at: string;
  title: string | null;
  channel: string | null;
  description?: string | null;
  duration: number | null;
  view_count: number | null;
  upload_date: string | null;
  width: number | null;
  height: number | null;
  fps: number | null;
  vcodec: string | null;
  acodec: string | null;
  filesize: number | null;
  has_thumbnail: boolean;
  subtitles: string[];
  subtitles_requested: string[];
  speed: number | null;
  eta: number | null;
  cancel_requested: boolean;
};

export type Preview = {
  video_id: string;
  title: string | null;
  channel: string | null;
  duration: number | null;
  view_count: number | null;
  upload_date: string | null;
  max_height: number | null;
  subtitles: { code: string; automatic: boolean }[];
};

export type Input = { url: string; format: Format; quality: number; subtitles: string[]; authorized: boolean };
export type Stats = {
  counts: Record<Status, number>;
  bytes: number;
  quota: { limit_bytes: number; used_bytes: number; available_bytes: number; blocked: boolean };
  limits: { session_used: number; session_max: number; session_remaining: number };
};
export type Query = {
  q?: string;
  status?: Status[];
  format?: Format[];
  since?: string;
  until?: string;
  subtitles?: boolean;
  sort?: Sort;
  page: number;
  size: number;
};
export type Page = { items: Job[]; total: number };

async function send(path: string, options?: RequestInit): Promise<Response> {
  const response = await fetch(path, { credentials: 'include', ...options });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === 'string' ? body.detail : 'Solicitação inválida ou API indisponível');
  }
  return response;
}

const post = (path: string, body?: unknown, signal?: AbortSignal) =>
  send(path, {
    method: 'POST',
    signal,
    ...(body ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}),
  }).then((r) => r.json());

export async function list({ page, size, status, format, ...rest }: Query): Promise<Page> {
  const params = new URLSearchParams({ limit: String(size), offset: String(page * size) });
  status?.forEach((s) => params.append('status', s));
  format?.forEach((f) => params.append('format', f));
  Object.entries(rest).forEach(([key, value]) => {
    if (value !== undefined && value !== '') params.set(key, String(value));
  });
  const response = await send(`/api/jobs?${params}`);
  const items: Job[] = await response.json();
  return { items, total: Number(response.headers.get('X-Total-Count') ?? items.length) };
}

export async function listIds(query: Omit<Query, 'page' | 'size'>): Promise<{ ids: string[]; bytes: number }> {
  const params = new URLSearchParams();
  query.status?.forEach((s) => params.append('status', s));
  query.format?.forEach((f) => params.append('format', f));
  Object.entries(query).forEach(([key, value]) => {
    if (key === 'status' || key === 'format') return;
    if (value !== undefined && value !== '') params.set(key, String(value));
  });
  return send(`/api/jobs/ids?${params}`).then((r) => r.json());
}

export const removeJobs = (ids: string[]): Promise<{ deleted: number }> => post('/api/jobs/delete', { ids });

export async function downloadSelection(ids: string[]) {
  if (ids.length === 1) {
    const link = document.createElement('a');
    link.href = fileUrl(ids[0]);
    link.download = '';
    link.click();
    return;
  }
  const response = await send('/api/jobs/archive', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ids }),
  });
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'biblioteca.zip';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const detail = (id: string): Promise<Job> => send(`/api/jobs/${id}`).then((r) => r.json());
export const stats = (): Promise<Stats> => send('/api/stats').then((r) => r.json());
export const preview = (url: string, signal?: AbortSignal): Promise<Preview> => post('/api/preview', { url }, signal);
export const create = (input: Input): Promise<{ id: string }> => post('/api/jobs', input);
export const retry = (id: string) => post(`/api/jobs/${id}/retry`);
export const cancel = (id: string) => post(`/api/jobs/${id}/cancel`);

export const fileUrl = (id: string) => `/api/jobs/${id}/file`;
export const streamUrl = (id: string) => `/api/jobs/${id}/stream`;
export const subtitleUrl = (id: string, code: string) => `/api/jobs/${id}/subtitles/${encodeURIComponent(code)}`;
export const remoteThumbnail = (videoId: string) => `https://i.ytimg.com/vi/${videoId}/hqdefault.jpg`;
export const thumbnailUrl = (job: Job) =>
  job.has_thumbnail ? `/api/jobs/${job.id}/thumbnail` : remoteThumbnail(job.video_id);
