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
      const limit = Number(url.searchParams.get('limit') ?? items.length);
      const offset = Number(url.searchParams.get('offset') ?? 0);
      return json(items.slice(offset, offset + limit), { 'X-Total-Count': String(items.length) });
    }
    if (/^\/api\/jobs\/\d+$/.test(url.pathname)) return json({ ...jobs[0], description: 'Texto da descrição' });
    if (url.pathname === '/api/jobs/ids' && method === 'GET') {
      const status = url.searchParams.getAll('status');
      const format = url.searchParams.getAll('format');
      const q = url.searchParams.get('q')?.trim().toLowerCase() ?? '';
      const subtitles = url.searchParams.get('subtitles');
      const items = jobs.filter((job) => {
        if (status.length && !status.includes(job.status)) return false;
        if (format.length && !format.includes(job.format)) return false;
        if (subtitles === 'true' && job.subtitles.length === 0) return false;
        if (subtitles === 'false' && job.subtitles.length > 0) return false;
        if (q) {
          const hay = [job.title, job.channel, job.filename, job.url].filter(Boolean).join(' ').toLowerCase();
          if (!q.split(/\s+/).every((word) => hay.includes(word))) return false;
        }
        return true;
      });
      return json({ ids: items.map((job) => job.id), bytes: items.reduce((sum, job) => sum + (job.filesize ?? 0), 0) });
    }
    if (url.pathname === '/api/jobs/delete' && method === 'POST') {
      const ids: string[] = JSON.parse(String(options.body)).ids;
      jobs = jobs.filter((job) => !ids.includes(job.id));
      return json({ deleted: ids.length });
    }
    if (url.pathname === '/api/jobs/archive' && method === 'POST')
      return new Response('zip', { headers: { 'Content-Type': 'application/zip' } });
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

test('switches the library between grid and list', async () => {
  location.hash = '#biblioteca';
  const user = open();
  expect(await screen.findByRole('button', { name: /Aurora/ })).toBeTruthy();
  await user.click(screen.getByRole('button', { name: 'Lista' }));
  expect(screen.getByRole('button', { name: 'Lista' }).getAttribute('aria-pressed')).toBe('true');
  expect(screen.getByRole('checkbox', { name: /Selecionar Aurora/ })).toBeTruthy();
  expect(localStorage.getItem('library-view')).toBe('list');
  await user.click(screen.getByRole('button', { name: 'Grade' }));
  expect(screen.getByRole('button', { name: 'Grade' }).getAttribute('aria-pressed')).toBe('true');
  expect(localStorage.getItem('library-view')).toBe('grid');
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

test('selects library items and shows count and total size', async () => {
  location.hash = '#biblioteca';
  jobs = [base, { ...base, id: '2', title: 'Cometa', filesize: 1_000_000 }];
  const user = open();
  await screen.findByRole('button', { name: /Aurora/ });
  await user.click(screen.getByRole('checkbox', { name: 'Selecionar Aurora' }));
  expect(screen.getByRole('checkbox', { name: 'Selecionar Aurora' })).toHaveProperty('checked', true);
  expect(screen.getByText('1 selecionado')).toBeTruthy();
  expect(screen.getByText('4,6 MB')).toBeTruthy();
  expect(screen.queryByRole('dialog')).toBeNull();
  await user.click(screen.getByText('Cometa'));
  expect(screen.getByText('2 selecionados')).toBeTruthy();
  expect(screen.getByText('5,6 MB')).toBeTruthy();
  await user.click(screen.getByText('Aurora'));
  expect(screen.getByText('1 selecionado')).toBeTruthy();
  expect(screen.getByText('1 MB')).toBeTruthy();
});

test.each(['Grade', 'Lista'])('in %s, the play button plays without touching the selection', async (mode) => {
  location.hash = '#biblioteca';
  const user = open();
  const play = await screen.findByRole('button', { name: 'Assistir Aurora' });
  await user.click(screen.getByRole('button', { name: mode }));
  await user.click(screen.getByText('Aurora'));
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(screen.getByText('1 selecionado')).toBeTruthy();
  await user.click(play.isConnected ? play : screen.getByRole('button', { name: 'Assistir Aurora' }));
  expect(await screen.findByRole('dialog')).toBeTruthy();
  await user.keyboard('{Escape}');
  expect(screen.getByText('1 selecionado')).toBeTruthy();
});

test('the master checkbox reflects the selection, and Escape or a second click clears it', async () => {
  location.hash = '#biblioteca';
  jobs = [base, { ...base, id: '2', title: 'Cometa', filesize: 1_000_000 }];
  const user = open();
  await screen.findByRole('button', { name: /Aurora/ });
  const master = screen.getByRole<HTMLInputElement>('checkbox', { name: 'Selecionar todos' });
  const aurora = () => screen.getByRole('checkbox', { name: 'Selecionar Aurora' });
  await user.click(aurora());
  expect([master.checked, master.indeterminate]).toEqual([false, true]);
  await user.click(master);
  expect(await screen.findByText('2 selecionados')).toBeTruthy();
  expect([master.checked, master.indeterminate]).toEqual([true, false]);
  await user.click(master);
  expect(screen.queryByText(/selecionado/)).toBeNull();
  await user.click(aurora());
  await user.keyboard('{Escape}');
  expect(screen.queryByText(/selecionado/)).toBeNull();
  await user.click(aurora());
  await user.click(screen.getByRole('button', { name: 'Limpar seleção' }));
  expect(screen.queryByText(/selecionado/)).toBeNull();
  expect(document.activeElement).toBe(master);
  await user.click(screen.getByRole('button', { name: /Aurora/ }));
  expect(await screen.findByRole('dialog')).toBeTruthy();
});

test('list checkbox selects without opening the player', async () => {
  location.hash = '#biblioteca';
  const user = open();
  await screen.findByRole('button', { name: /Aurora/ });
  await user.click(screen.getByRole('button', { name: 'Lista' }));
  await user.click(screen.getByRole('checkbox', { name: /Selecionar Aurora/ }));
  expect(screen.getByText('1 selecionado')).toBeTruthy();
  expect(within(screen.getByText('1 selecionado').closest('.library-tools')!).getByText('4,6 MB')).toBeTruthy();
  expect(screen.queryByRole('dialog')).toBeNull();
});

test('select all uses filtered ids and download asks for a zip', async () => {
  location.hash = '#biblioteca';
  jobs = [
    base,
    { ...base, id: '2', title: 'Cometa', filesize: 1_000_000 },
    { ...base, id: '3', title: 'Rádio', format: 'mp3', filesize: 500_000 },
  ];
  const user = open();
  await screen.findByRole('button', { name: /Aurora/ });
  await user.type(screen.getByLabelText('Pesquisar'), 'Canal');
  await user.selectOptions(screen.getByLabelText('Tipo'), 'Vídeo');
  await user.selectOptions(screen.getByLabelText('Legendas'), 'Só com legenda');
  await waitFor(() => {
    expect(requests.some((r) => r.url.pathname === '/api/jobs' && r.url.searchParams.get('q') === 'Canal')).toBe(true);
  });
  await user.click(screen.getByRole('checkbox', { name: 'Selecionar todos' }));
  await waitFor(() => {
    const ids = last('/api/jobs/ids');
    expect(ids.url.searchParams.get('q')).toBe('Canal');
    expect(ids.url.searchParams.getAll('status')).toEqual(['done']);
    expect(ids.url.searchParams.getAll('format')).toEqual(['mp4', 'webm']);
    expect(ids.url.searchParams.get('subtitles')).toBe('true');
    expect(ids.url.searchParams.get('sort')).toBe('newest');
  });
  expect(screen.getByText('2 selecionados')).toBeTruthy();
  expect(screen.getByText('5,6 MB')).toBeTruthy();
  await user.click(screen.getByRole('button', { name: 'Baixar' }));
  await waitFor(() => {
    expect(requests.some((r) => r.method === 'POST' && r.url.pathname === '/api/jobs/archive')).toBe(true);
  });
  await user.selectOptions(screen.getByLabelText('Ordem'), 'Título');
  expect(screen.queryByText('2 selecionados')).toBeNull();
});

test('downloads a single selected file', async () => {
  location.hash = '#biblioteca';
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  const user = open();
  await screen.findByRole('button', { name: /Aurora/ });
  await user.click(screen.getByRole('checkbox', { name: 'Selecionar Aurora' }));
  await user.click(screen.getByRole('button', { name: 'Baixar' }));
  expect(click).toHaveBeenCalled();
  expect(requests.some((r) => r.method === 'POST' && r.url.pathname === '/api/jobs/archive')).toBe(false);
  click.mockRestore();
});

test('asks before removing the selection', async () => {
  location.hash = '#biblioteca';
  const user = open();
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  try {
    await screen.findByRole('button', { name: /Aurora/ });
    await user.click(screen.getByRole('checkbox', { name: 'Selecionar Aurora' }));
    await user.click(screen.getByRole('button', { name: 'Remover' }));
    expect(window.confirm).toHaveBeenCalledWith('Remover 1 vídeo (4,6 MB)? Essa ação não tem volta.');
    await waitFor(() => {
      expect(requests.some((r) => r.method === 'POST' && r.url.pathname === '/api/jobs/delete')).toBe(true);
    });
    expect(await screen.findByText('A biblioteca está vazia')).toBeTruthy();
  } finally {
    confirm.mockRestore();
  }
});

test('select all uses the live search instead of the previous query', async () => {
  location.hash = '#biblioteca';
  jobs = [base, { ...base, id: '2', title: 'Cometa', filesize: 1_000_000 }];
  const user = open();
  await screen.findByRole('button', { name: /Aurora/ });
  await user.click(screen.getByLabelText('Pesquisar'));
  await user.paste('Cometa');
  await user.click(screen.getByRole('checkbox', { name: 'Selecionar todos' }));
  await waitFor(() => {
    expect(last('/api/jobs/ids').url.searchParams.get('q')).toBe('Cometa');
  });
  expect(screen.getByText('1 selecionado')).toBeTruthy();
  expect(screen.queryByText('2 selecionados')).toBeNull();
});

test('drops a late select-all after the filter changes', async () => {
  location.hash = '#biblioteca';
  jobs = [base, { ...base, id: '2', title: 'Cometa', filesize: 1_000_000 }];
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const inner = globalThis.fetch;
  vi.stubGlobal('fetch', async (path: string, options: RequestInit = {}) => {
    const url = new URL(path, 'http://localhost');
    if (url.pathname === '/api/jobs/ids') await gate;
    return inner(path, options);
  });
  const user = open();
  await screen.findByRole('button', { name: /Aurora/ });
  await user.click(screen.getByRole('checkbox', { name: 'Selecionar todos' }));
  await user.selectOptions(screen.getByLabelText('Ordem'), 'Título');
  expect(screen.queryByText(/selecionado/)).toBeNull();
  release();
  await waitFor(() => {
    expect(requests.some((r) => r.url.pathname === '/api/jobs/ids')).toBe(true);
  });
  await act(async () => {
    await Promise.resolve();
  });
  expect(screen.queryByText(/selecionado/)).toBeNull();
});

test('returns to the previous page after deleting the last items on a later page', async () => {
  location.hash = '#biblioteca';
  jobs = Array.from({ length: 25 }, (_, index) => ({
    ...base,
    id: String(index + 1),
    title: `Item ${index + 1}`,
    filesize: 1_000_000,
  }));
  const user = open();
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  try {
    expect(await screen.findByRole('button', { name: /Item 1(?!\d)/ })).toBeTruthy();
    await user.click(screen.getByRole('button', { name: 'Próxima' }));
    expect(await screen.findByRole('button', { name: /Item 25/ })).toBeTruthy();
    await user.click(screen.getByRole('checkbox', { name: 'Selecionar Item 25' }));
    await user.click(screen.getByRole('button', { name: 'Remover' }));
    await waitFor(() => {
      expect(requests.some((r) => r.method === 'POST' && r.url.pathname === '/api/jobs/delete')).toBe(true);
    });
    expect(await screen.findByRole('button', { name: /Item 1(?!\d)/ })).toBeTruthy();
    expect(screen.queryByText('A biblioteca está vazia')).toBeNull();
    expect(screen.getByText('24 itens')).toBeTruthy();
  } finally {
    confirm.mockRestore();
  }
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

test('shows the Vyora YTD name in the header', async () => {
  open();
  expect(await screen.findByRole('link', { name: 'Vyora YTD' })).toBeTruthy();
});
