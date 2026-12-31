import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, test, vi } from 'vitest';
import App from '../App';
import type { Job } from '../api';
import { FakeEventSource } from './setup';

const base: Job = {
  id: '1', url: 'https://www.youtube.com/watch?v=abcdefghijk', video_id: 'abcdefghijk', format: 'mp4', quality: 1080,
  status: 'done', progress: 100, message: 'Concluído', filename: 'a.mp4', created_at: '2026-01-10T12:00:00Z',
  title: 'Aurora', channel: 'Canal Um', duration: 65, view_count: 10, upload_date: '2026-01-01', width: 1920,
  height: 1080, fps: 30, vcodec: 'avc1', acodec: 'mp4a', filesize: 4_600_000, has_thumbnail: true, subtitles: ['pt'],
  subtitles_requested: ['pt'], speed: null, eta: null, cancel_requested: false,
};
let jobs: Job[];
let requests: { method: string; url: URL; body?: any; credentials?: RequestCredentials }[];

beforeEach(() => {
  jobs = [base];
  requests = [];
  vi.stubGlobal('fetch', async (path: string, options: RequestInit = {}) => {
    const url = new URL(path, 'http://localhost');
    const method = options.method ?? 'GET';
    requests.push({ method, url, body: options.body && JSON.parse(String(options.body)), credentials: options.credentials });
    const json = (body: unknown, headers = {}) => new Response(JSON.stringify(body), { headers });
    if (url.pathname === '/api/stats')
      return json({
        counts: { queued: 0, running: 0, done: 1, error: 0, cancelled: 0, expired: 0 },
        bytes: 4_600_000,
        quota: { limit_bytes: 53687091200, used_bytes: 4600000, available_bytes: 53682591200, blocked: false },
        limits: { session_used: 1, session_max: 20, session_remaining: 19 },
      });
    if (url.pathname === '/api/preview')
      return json({
        video_id: 'abcdefghijk', title: 'Prévia do vídeo', channel: 'Canal', duration: 65, view_count: 1, upload_date: null,
        max_height: 1080, subtitles: [{ code: 'pt', automatic: false }, { code: 'en', automatic: true }],
      });
    if (url.pathname === '/api/jobs' && method === 'GET') {
      const status = url.searchParams.getAll('status');
      const items = jobs.filter((job) => !status.length || status.includes(job.status));
      return json(items, { 'X-Total-Count': String(items.length) });
    }
    if (/^\/api\/jobs\/\d+$/.test(url.pathname)) return json({ ...jobs[0], description: 'Texto da descrição' });
    return json({ id: '1' });
  });
});

function open() {
  render(<QueryClientProvider client={new QueryClient()}><App /></QueryClientProvider>);
  return userEvent.setup();
}
const last = (path: string) => requests.filter((r) => r.url.pathname === path).at(-1)!;

test('previews the link and sends the chosen options', async () => {
  const user = open();
  await user.click(await screen.findByLabelText('Link do YouTube'));
  await user.paste('https://youtu.be/abcdefghijk');
  expect(await screen.findByText('Prévia do vídeo')).toBeTruthy();
  await user.click(screen.getByRole('checkbox', { name: /Português/ }));
  await user.click(screen.getByRole('radio', { name: '720p' }));
  await user.click(screen.getByLabelText(/Tenho autorização/));
  await user.click(screen.getByRole('button', { name: 'Adicionar à fila' }));
  expect(await screen.findByText('Adicionado à fila.')).toBeTruthy();
  expect(requests.find((r) => r.method === 'POST' && r.url.pathname === '/api/jobs')!.body).toEqual({
    url: 'https://youtu.be/abcdefghijk', format: 'mp4', quality: 720, subtitles: ['pt'], authorized: true,
  });
});

test('live events move the progress without another request', async () => {
  jobs = [{ ...base, status: 'running', progress: 10, message: 'Baixando' }];
  open();
  await screen.findAllByRole('progressbar');
  const before = requests.length;
  act(() => {
    FakeEventSource.last.dispatchEvent(new MessageEvent('job', { data: JSON.stringify({ ...jobs[0], progress: 42 }) }));
  });
  await waitFor(() =>
    expect(screen.getAllByRole('progressbar').map((bar) => bar.getAttribute('aria-valuenow'))).toEqual(['42', '42']));
  expect(requests.length).toBe(before);
});

test('cancels a queued download', async () => {
  jobs = [{ ...base, status: 'queued', progress: 0 }];
  const user = open();
  await user.click(await screen.findByRole('button', { name: 'Cancelar Aurora' }));
  await waitFor(() => expect(last('/api/jobs/1/cancel').method).toBe('POST'));
});

test('sends search and filters to the API', async () => {
  const user = open();
  await user.type(await screen.findByLabelText('Pesquisar'), 'aur');
  await user.selectOptions(screen.getByLabelText('Situação'), 'Erro');
  await user.selectOptions(screen.getByLabelText('Período'), 'Últimos 7 dias');
  await waitFor(() => {
    const params = requests.map((r) => r.url.searchParams).findLast((p) => p.get('q') === 'aur');
    expect(params?.get('status')).toBe('error');
    expect(params?.get('since')).toBeTruthy();
  });
  expect(await screen.findByText('Nada encontrado')).toBeTruthy();
});

test('plays an item of the library with its details and subtitles', async () => {
  location.hash = '#biblioteca';
  const user = open();
  await user.click(await screen.findByRole('button', { name: /Aurora/ }));
  const player = await screen.findByRole('dialog');
  expect(player.querySelector('video')!.getAttribute('src')).toBe('/api/jobs/1/stream');
  expect(player.querySelector('track')!.getAttribute('src')).toBe('/api/jobs/1/subtitles/pt');
  expect(within(player).getByText('1920 × 1080, 30 fps')).toBeTruthy();
  expect(await within(player).findByText('Texto da descrição')).toBeTruthy();
  await user.click(within(player).getByRole('button', { name: 'Fechar' }));
  expect(screen.queryByRole('dialog')).toBeNull();
});

test('sends cookies with API calls', async () => {
  open();
  await screen.findByText(/guardados/);
  expect(requests[0].credentials).toBe('include');
});

test('opens the event stream only after the session cookie exists', async () => {
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const inner = globalThis.fetch;
  vi.stubGlobal('fetch', async (path: string, options: RequestInit = {}) => {
    if (String(path).includes('/api/stats')) await gate;
    return inner(path, options);
  });
  open();
  expect(FakeEventSource.last).toBeUndefined();
  expect(requests.filter((r) => r.url.pathname !== '/api/stats')).toHaveLength(0);
  release();
  await screen.findByText(/guardados/);
  expect(FakeEventSource.last.url).toBe('/api/events');
});

test('shows remaining downloads and blocks when storage is full', async () => {
  vi.stubGlobal('fetch', async (path: string) => {
    const url = new URL(path, 'http://localhost');
    const json = (body: unknown, headers = {}) => new Response(JSON.stringify(body), { headers });
    if (url.pathname === '/api/stats')
      return json({
        counts: { queued: 0, running: 0, done: 0, error: 0, cancelled: 0, expired: 0 },
        bytes: 0,
        quota: { limit_bytes: 100, used_bytes: 100, available_bytes: 0, blocked: true },
        limits: { session_used: 3, session_max: 20, session_remaining: 17 },
      });
    if (url.pathname === '/api/jobs') return json([], { 'X-Total-Count': '0' });
    return json({});
  });
  open();
  expect(await screen.findByText('17 downloads restantes nas próximas 24 horas')).toBeTruthy();
  expect(screen.getByText('Armazenamento da plataforma cheio. Novos downloads voltam quando houver espaço.')).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Adicionar à fila' })).toHaveProperty('disabled', true);
});
