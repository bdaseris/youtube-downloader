# Biblioteca: grade, lista e seleção em lote — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Na Biblioteca, alternar grade e lista, selecionar um ou vários vídeos, ver quantidade e tamanho total, baixar um arquivo ou um ZIP, e remover a seleção com confirmação.

**Architecture:** A API ganha três rotas privadas por sessão: `GET /api/jobs/ids`, `POST /api/jobs/archive` e `POST /api/jobs/delete`. Essas rotas entram antes de `/api/jobs/{key}`. A Biblioteca guarda o modo de exibição no `localStorage`, entra em modo de seleção e soma `filesize` dos itens marcados. Um vídeo baixa o arquivo original; vários baixam um ZIP.

**Tech Stack:** FastAPI, PostgreSQL 16, React + Vite, Vitest, pytest, Docker Compose.

## Global Constraints

- O visual continua o da aplicação atual. As imagens de outra aplicação são só referência de comportamento.
- A grade permanece o modo padrão.
- Grade / Lista fica no `localStorage` com a chave `library-view`, valores `grid` e `list`.
- O checkbox aparece só no modo lista.
- No modo grade, **Selecionar** entra no modo de seleção. O clique no card marca ou desmarca. O card selecionado ganha borda e `aria-pressed`. Fora desse modo, o clique no card abre o player.
- No modo lista, o checkbox marca ou desmarca. O clique no restante da linha abre o player, salvo no modo de seleção.
- **Selecionar todos** marca todos os itens da pesquisa e dos filtros atuais, inclusive outras páginas.
- A barra de seleção aparece com um ou mais itens marcados. Mostra `1 selecionado` ou `N selecionados` e o tamanho total no formato de `bytes()` (`MB`, `GB`). Os dois números atualizam na hora.
- `bytes()` usa locale `pt-BR`: `4600000` vira `4,6 MB` e `5600000` vira `5,6 MB`.
- Um vídeo baixa o arquivo original. Vários saem num ZIP com o vídeo e as legendas `.vtt` de cada job.
- Remover pede confirmação, apaga pasta e registro, libera a cota.
- ID de outra sessão, inexistente, expirado ou incompleto: HTTP 404, mensagem `Arquivo não encontrado`.
- Seleção vazia: HTTP 400, mensagem `Selecione pelo menos um vídeo.`
- Falha ao montar o ZIP: `Não foi possível preparar o download.`
- Falha ao apagar: `Não foi possível remover os vídeos.`
- A implementação fica na branch `feat/library-selection`. Não alterar `main`.
- Só criar commit quando o usuário pedir.
- Spec: `docs/superpowers/specs/2026-12-31-library-selection-design.md`.
- O host não tem Python nem ffmpeg. Testes de backend rodam em Docker na rede do Compose.

Comando padrão dos testes de backend, a partir da raiz do worktree:

```bash
set -a && . ./.env && set +a && docker run --rm --network youtube-downloader_default --user root -v "$PWD/backend:/srv" -w /srv -e TEST_DATABASE_URL="postgresql://vault:${POSTGRES_PASSWORD}@postgres:5432/vault_test" -e TEST_REDIS_URL="redis://redis:6379/15" youtube-downloader-api bash -lc 'apt-get update -qq && apt-get install -y -qq procps >/dev/null && pip install -q -r requirements-dev.txt && python -m pytest'
```

Frontend: `cd frontend && npm test && npm run build`.

## File map

| File | Responsibility |
|---|---|
| `backend/app/models.py` | Modelo `JobIds` com lista de UUIDs |
| `backend/app/repositories/jobs.py` | `list_ids` e `delete_done` |
| `backend/app/services/archive.py` | Monta o ZIP em arquivo temporário |
| `backend/app/api/jobs.py` | Rotas `ids`, `archive` e `delete` antes de `/{key}` |
| `backend/tests/test_library_actions.py` | Testes de ids, ZIP, exclusão, privacidade e cota |
| `frontend/src/api.ts` | `listIds`, `removeJobs`, `downloadSelection` |
| `frontend/src/components/Library.tsx` | Grade, lista, seleção, barra, baixar e remover |
| `frontend/src/styles.css` | Lista, borda do card selecionado, barra |
| `frontend/src/test/app.test.tsx` | Testes da Biblioteca |
| `frontend/src/test/setup.ts` | Limpa `localStorage` entre testes |

---

### Task 1: Worktree isolado

**Files:**
- Create: `.worktrees/feat-library-selection/` (checkout da branch)

**Interfaces:**
- Consumes: `main` em `5f4400a` ou o HEAD atual de `origin/main`
- Produces: worktree em `.worktrees/feat-library-selection` na branch `feat/library-selection`

- [ ] **Step 1: Confirmar ignore e criar o worktree**

```bash
git check-ignore -q .worktrees
git worktree add .worktrees/feat-library-selection -b feat/library-selection
```

Expected: worktree criado; `git -C .worktrees/feat-library-selection branch --show-current` imprime `feat/library-selection`.

- [ ] **Step 2: Copiar o `.env` local para o worktree**

```bash
cp .env .worktrees/feat-library-selection/.env
```

Não commitar `.env`.

- [ ] **Step 3: Rodar o baseline de frontend**

```bash
cd .worktrees/feat-library-selection/frontend && npm ci && npm test
```

Expected: a suíte atual passa com 0 falhas.

Todo o trabalho seguinte acontece dentro de `.worktrees/feat-library-selection`.

---

### Task 2: `GET /api/jobs/ids`

**Files:**
- Modify: `backend/app/repositories/jobs.py`
- Modify: `backend/app/api/jobs.py`
- Test: `backend/tests/test_library_actions.py`

**Interfaces:**
- Consumes: `_filters(session_id, q, status, format, since, until, subtitles)` e `ORDER`
- Produces: `jobs.list_ids(session_id, sort='newest', **filters) -> tuple[list[str], int]`; rota `GET /api/jobs/ids` devolvendo `{ids, bytes}`

- [ ] **Step 1: Write the failing test**

Criar `backend/tests/test_library_actions.py`:

```python
from fastapi.testclient import TestClient

from app.main import app
from app.repositories import jobs as jobs_repo

BODY = {'url': 'https://youtu.be/abcdefghijk', 'authorized': True}


def finish(key, folder, name='video.mp4', content=b'0123456789', title='Aurora'):
    folder(key).mkdir()
    (folder(key) / name).write_bytes(content)
    (folder(key) / 'thumbnail.jpg').write_bytes(b'jpg')
    jobs_repo.finish(key, name, len(content), True, [], 'Concluído')
    jobs_repo.set_metadata(key, {'title': title})


def test_ids_returns_filtered_session_jobs(client, make_job, folder):
    first = make_job()
    second = make_job(video='bbbbbbbbbbb')
    finish(first, folder, title='Aurora')
    finish(second, folder, content=b'01234567890123456789', title='Outro')
    data = client.get('/api/jobs/ids', params={'status': 'done', 'q': 'Aurora'}).json()
    assert data['ids'] == [str(first)]
    assert data['bytes'] == 10


def test_ids_skip_queued_jobs(client, make_job, folder):
    done = make_job()
    make_job(video='bbbbbbbbbbb')
    finish(done, folder)
    data = client.get('/api/jobs/ids').json()
    assert data['ids'] == [str(done)]
    assert data['bytes'] == 10


def test_ids_are_private(folder):
    owner, stranger = TestClient(app), TestClient(app)
    owner.get('/api/stats')
    stranger.get('/api/stats')
    key = owner.post('/api/jobs', json=BODY).json()['id']
    finish(key, folder)
    assert stranger.get('/api/jobs/ids', params={'status': 'done'}).json() == {'ids': [], 'bytes': 0}
```

- [ ] **Step 2: Run test to verify it fails**

Run the Docker pytest command with `tests/test_library_actions.py::test_ids_returns_filtered_session_jobs -v`.

Expected: FAIL with 404 or 422. `ids` não é UUID, então `GET /api/jobs/{key}` captura o caminho enquanto a rota nova não existir.

- [ ] **Step 3: Write minimal implementation**

Em `backend/app/repositories/jobs.py`, depois de `list_jobs`:

```python
def list_ids(session_id, sort='newest', **filters):
    where, params = _filters(session_id, **filters)
    with connect() as c:
        rows = c.execute(
            f'SELECT id, coalesce(filesize,0) AS filesize FROM downloads WHERE {where} ORDER BY {ORDER[sort]}',
            params,
        ).fetchall()
    return [str(row['id']) for row in rows], sum(row['filesize'] for row in rows)
```

Em `backend/app/api/jobs.py`, declarar esta rota **antes** de `@router.get('/jobs/{key}')`:

```python
@router.get('/jobs/ids')
def job_ids(
    request: Request,
    q: str | None = Query(None, max_length=200),
    status: Annotated[list[Status] | None, Query()] = None,
    format: Annotated[list[Format] | None, Query()] = None,
    since: datetime | None = None,
    until: datetime | None = None,
    subtitles: bool | None = None,
    sort: Sort = 'newest',
):
    ids, total = jobs.list_ids(
        request.state.session['id'], sort, q=q, status=status or ['done'], format=format,
        since=since, until=until, subtitles=subtitles,
    )
    return {'ids': ids, 'bytes': total}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: Docker pytest `tests/test_library_actions.py -v`

Expected: PASS nos três testes de ids.

---

### Task 3: `POST /api/jobs/delete`

**Files:**
- Modify: `backend/app/models.py`
- Modify: `backend/app/repositories/jobs.py`
- Modify: `backend/app/api/jobs.py`
- Test: `backend/tests/test_library_actions.py`

**Interfaces:**
- Consumes: `DOWNLOADS`, `jobs.get`, sessão do cookie
- Produces: `JobIds`; `jobs.delete_done(ids, session_id) -> int | None`; rota `POST /api/jobs/delete` devolvendo `{deleted: N}`

- [ ] **Step 1: Write the failing tests**

Acrescentar em `backend/tests/test_library_actions.py`:

```python
def test_delete_removes_files_rows_and_quota(client, make_job, folder):
    key = make_job()
    finish(key, folder)
    assert client.get('/api/stats').json()['bytes'] == 10
    response = client.post('/api/jobs/delete', json={'ids': [str(key)]})
    assert response.status_code == 200
    assert response.json() == {'deleted': 1}
    assert not folder(key).exists()
    assert client.get('/api/jobs').json() == []
    assert client.get('/api/stats').json()['bytes'] == 0


def test_delete_foreign_id_changes_nothing(folder):
    owner, stranger = TestClient(app), TestClient(app)
    owner.get('/api/stats')
    stranger.get('/api/stats')
    key = owner.post('/api/jobs', json=BODY).json()['id']
    finish(key, folder)
    assert stranger.post('/api/jobs/delete', json={'ids': [key]}).status_code == 404
    assert folder(key).exists()
    assert owner.get(f'/api/jobs/{key}').status_code == 200


def test_delete_queued_job_is_404(client, make_job):
    key = make_job()
    response = client.post('/api/jobs/delete', json={'ids': [str(key)]})
    assert response.status_code == 404
    assert response.json()['detail'] == 'Arquivo não encontrado'
    assert client.get(f'/api/jobs/{key}').status_code == 200


def test_delete_empty_selection_is_400(client):
    response = client.post('/api/jobs/delete', json={'ids': []})
    assert response.status_code == 400
    assert response.json()['detail'] == 'Selecione pelo menos um vídeo.'
```

- [ ] **Step 2: Run tests to verify they fail**

Run: Docker pytest `tests/test_library_actions.py::test_delete_removes_files_rows_and_quota -v`

Expected: FAIL with 404 or 405.

- [ ] **Step 3: Write minimal implementation**

Em `backend/app/models.py`, acrescentar `from uuid import UUID` e:

```python
class JobIds(BaseModel):
    ids: list[UUID]
```

Em `backend/app/repositories/jobs.py`:

```python
def delete_done(ids, session_id):
    keys = [str(key) for key in ids]
    with connect() as c:
        rows = c.execute(
            """SELECT id FROM downloads
               WHERE id = ANY(%s) AND session_id=%s AND status='done'
               FOR UPDATE""",
            (keys, session_id),
        ).fetchall()
        if len(rows) != len(set(keys)):
            return None
        c.execute('DELETE FROM downloads WHERE id = ANY(%s) AND session_id=%s', (keys, session_id))
    return len(rows)
```

Em `backend/app/api/jobs.py`, importar `shutil` e `JobIds`. Declarar a rota antes de `/jobs/{key}`:

```python
@router.post('/jobs/delete')
def delete_jobs(body: JobIds, request: Request):
    if not body.ids:
        raise HTTPException(400, 'Selecione pelo menos um vídeo.')
    session_id = request.state.session['id']
    found = [jobs.get(key, session_id) for key in body.ids]
    if any(job is None or job['status'] != 'done' for job in found):
        raise HTTPException(404, 'Arquivo não encontrado')
    moved = []
    try:
        for key in body.ids:
            source = DOWNLOADS / str(key)
            target = DOWNLOADS / f'.trash-{key}'
            if not source.is_dir():
                raise HTTPException(404, 'Arquivo não encontrado')
            source.rename(target)
            moved.append((source, target))
        deleted = jobs.delete_done(body.ids, session_id)
        if deleted is None:
            raise RuntimeError('missing')
    except HTTPException:
        for source, target in moved:
            if target.exists() and not source.exists():
                target.rename(source)
        raise
    except Exception:
        for source, target in moved:
            if target.exists() and not source.exists():
                target.rename(source)
        raise HTTPException(500, 'Não foi possível remover os vídeos.')
    for _, target in moved:
        shutil.rmtree(target, ignore_errors=True)
    return {'deleted': deleted}
```

A pasta sai do caminho original antes do `DELETE`. Se o `DELETE` falhar, a pasta volta. A cota só cai depois que as linhas somem. Pastas `.trash-*` não entram em `live_ids()` porque o nome não é o UUID do job; o `rmtree` final as remove.

- [ ] **Step 4: Run tests to verify they pass**

Run: Docker pytest `tests/test_library_actions.py -v`

Expected: PASS nos testes de ids e delete.

---

### Task 4: `POST /api/jobs/archive`

**Files:**
- Create: `backend/app/services/archive.py`
- Modify: `backend/app/api/jobs.py`
- Test: `backend/tests/test_library_actions.py`

**Interfaces:**
- Consumes: `jobs.get`, `inside`, `send_file`, `subtitle_path`
- Produces: `build_archive(jobs) -> Path`; rota `POST /api/jobs/archive`

- [ ] **Step 1: Write the failing tests**

No topo de `backend/tests/test_library_actions.py`, acrescentar `import io` e `import zipfile`. Depois:

```python
def test_archive_one_id_returns_the_original_file(client, make_job, folder):
    key = make_job()
    finish(key, folder, content=b'abcdefghij')
    response = client.post('/api/jobs/archive', json={'ids': [str(key)]})
    assert response.status_code == 200
    assert response.content == b'abcdefghij'
    assert 'video.mp4' in response.headers['content-disposition']


def test_archive_two_ids_returns_zip_with_video_and_subtitles(client, make_job, folder):
    first = make_job()
    second = make_job(video='bbbbbbbbbbb')
    finish(first, folder, name='um.mp4', content=b'1111')
    finish(second, folder, name='dois.mp4', content=b'2222')
    (folder(first) / 'subtitle.pt-BR.vtt').write_text('WEBVTT\n')
    jobs_repo.finish(first, 'um.mp4', 4, True, ['pt-BR'], 'Concluído')
    response = client.post('/api/jobs/archive', json={'ids': [str(first), str(second)]})
    assert response.status_code == 200
    assert response.headers['content-type'] == 'application/zip'
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert 'um.mp4' in names
    assert 'dois.mp4' in names
    assert 'um.pt-BR.vtt' in names


def test_archive_foreign_id_is_404(folder):
    owner, stranger = TestClient(app), TestClient(app)
    owner.get('/api/stats')
    stranger.get('/api/stats')
    key = owner.post('/api/jobs', json=BODY).json()['id']
    finish(key, folder)
    assert stranger.post('/api/jobs/archive', json={'ids': [key]}).status_code == 404


def test_archive_empty_selection_is_400(client):
    response = client.post('/api/jobs/archive', json={'ids': []})
    assert response.status_code == 400
    assert response.json()['detail'] == 'Selecione pelo menos um vídeo.'
```

- [ ] **Step 2: Run tests to verify they fail**

Run: Docker pytest `tests/test_library_actions.py::test_archive_two_ids_returns_zip_with_video_and_subtitles -v`

Expected: FAIL with 404 or 405.

- [ ] **Step 3: Write minimal implementation**

Criar `backend/app/services/archive.py`:

```python
import tempfile
import zipfile
from pathlib import Path

from ..config import DOWNLOADS
from .downloader import subtitle_path


def build_archive(jobs):
    handle = tempfile.NamedTemporaryFile(prefix='library-', suffix='.zip', delete=False)
    handle.close()
    path = Path(handle.name)
    used = set()
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_STORED) as archive:
        for job in jobs:
            folder = DOWNLOADS / str(job['id'])
            filename = job['filename']
            if filename in used:
                filename = f"{job['id']}-{job['filename']}"
            used.add(filename)
            archive.write(folder / job['filename'], filename)
            stem = filename.rsplit('.', 1)[0]
            for code in job['subtitles']:
                subtitle = subtitle_path(folder, code)
                if subtitle.is_file():
                    archive.write(subtitle, f'{stem}.{code}.vtt')
    return path
```

Em `backend/app/api/jobs.py`:

```python
from fastapi import BackgroundTasks
from ..services.archive import build_archive

@router.post('/jobs/archive')
def archive_jobs(body: JobIds, request: Request, background: BackgroundTasks):
    if not body.ids:
        raise HTTPException(400, 'Selecione pelo menos um vídeo.')
    ready = []
    for key in body.ids:
        job = jobs.get(key, request.state.session['id'])
        if not job or job['status'] != 'done' or not job['filename']:
            raise HTTPException(404, 'Arquivo não encontrado')
        inside(key, job['filename'])
        ready.append(job)
    if len(ready) == 1:
        path = inside(ready[0]['id'], ready[0]['filename'])
        return send_file(path, path.name)
    try:
        path = build_archive(ready)
    except OSError:
        raise HTTPException(500, 'Não foi possível preparar o download.')
    background.add_task(path.unlink, missing_ok=True)
    return FileResponse(path, filename='biblioteca.zip', media_type='application/zip')
```

`FileResponse` já está importado em `jobs.py`. Declarar a rota antes de `/jobs/{key}`. O ZIP fica fora de `downloads/`, então não usa `X-Accel-Redirect`.

- [ ] **Step 4: Run tests to verify they pass**

Run: Docker pytest `tests/test_library_actions.py -v`

Expected: PASS em todos os testes do arquivo.

- [ ] **Step 5: Run the full backend suite**

Run: Docker pytest sem filtro.

Expected: todos os testes anteriores continuam passando, mais os novos.

---

### Task 5: Cliente da API e modos grade/lista

**Files:**
- Modify: `frontend/src/api.ts`
- Modify: `frontend/src/components/Library.tsx`
- Modify: `frontend/src/styles.css`
- Modify: `frontend/src/test/app.test.tsx`
- Modify: `frontend/src/test/setup.ts`

**Interfaces:**
- Consumes: `GET /api/jobs`, `fileUrl`
- Produces: `listIds(query) -> Promise<{ ids: string[]; bytes: number }>`, `removeJobs(ids) -> Promise<{ deleted: number }>`, `downloadSelection(ids) -> Promise<void>`, estado `view: 'grid' | 'list'`

- [ ] **Step 1: Write the failing test**

Em `frontend/src/test/setup.ts`, no `afterEach`, acrescentar `localStorage.clear();`.

Em `frontend/src/test/app.test.tsx`:

```tsx
test('switches the library between grid and list', async () => {
  location.hash = '#biblioteca';
  const user = open();
  expect(await screen.findByRole('button', { name: /Aurora/ })).toBeTruthy();
  await user.click(screen.getByRole('button', { name: 'Lista' }));
  expect(screen.getByRole('button', { name: 'Lista' }).getAttribute('aria-pressed')).toBe('true');
  expect(screen.getByRole('checkbox', { name: /Selecionar Aurora/ })).toBeTruthy();
  expect(localStorage.getItem('library-view')).toBe('list');
  await user.click(screen.getByRole('button', { name: 'Grade' }));
  expect(screen.queryByRole('checkbox', { name: /Selecionar Aurora/ })).toBeNull();
});
```

O mock atual de `GET /api/jobs` continua servindo a lista.

- [ ] **Step 2: Run test to verify it fails**

```bash
cd frontend && npm test -- src/test/app.test.tsx
```

Expected: FAIL porque o botão `Lista` não existe.

- [ ] **Step 3: Write minimal implementation**

Em `frontend/src/api.ts`, depois de `list`:

```ts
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
  URL.revokeObjectURL(url);
}
```

Substituir `frontend/src/components/Library.tsx` por:

```tsx
import { useState } from 'react';
import { thumbnailUrl, type Format, type Job, type Sort } from '../api';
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
  const [q, setQ] = useState('');
  const [kind, setKind] = useState<Kind>('all');
  const [captions, setCaptions] = useState<'any' | 'with'>('any');
  const [sort, setSort] = useState<Sort>('newest');
  const [page, setPage] = useState(0);
  const [open, setOpen] = useState<Job>();
  const [view, setView] = useState<View>(readView);
  const search = useDebounced(q.trim());
  const and = <T,>(set: (value: T) => void) => (value: T) => {
    set(value);
    setPage(0);
  };
  const changeView = (next: View) => {
    setView(next);
    localStorage.setItem(VIEW_KEY, next);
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
      <div className="library-tools">
        <div className="view-toggle">
          <button type="button" aria-pressed={view === 'grid'} onClick={() => changeView('grid')}>Grade</button>
          <button type="button" aria-pressed={view === 'list'} onClick={() => changeView('list')}>Lista</button>
        </div>
      </div>
      {error && <p className="bad" role="alert">{error.message}</p>}
      {data && data.items.length === 0 && (
        filtered
          ? <Empty title="Nada encontrado">Mude a pesquisa ou os filtros para ver outros itens.</Empty>
          : <Empty title="A biblioteca está vazia">Os downloads concluídos aparecem aqui, prontos para assistir.</Empty>
      )}
      {view === 'grid' ? (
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
      ) : (
        <ul className="rows">
          {data?.items.map((job) => (
            <li key={job.id} className="row">
              <input type="checkbox" aria-label={`Selecionar ${jobTitle(job)}`} />
              <button className="title row-open" onClick={() => setOpen(job)}>
                <Frame src={thumbnailUrl(job)} />
                <span>
                  <strong>{jobTitle(job)}</strong>
                  {job.channel && <span>{job.channel}</span>}
                  <span>{jobFormat(job)}{job.filesize != null && `, ${bytes(job.filesize)}`}</span>
                  {job.duration != null && <span>{duration(job.duration)}</span>}
                  <span>{dateTime(job.created_at)}</span>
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
```

Em `frontend/src/styles.css`, depois do bloco `.title > span`:

```css
.library-tools { display: flex; flex-wrap: wrap; align-items: center; gap: .6rem; margin: 0 0 1.25rem; }
.view-toggle { display: flex; gap: .4rem; }
.rows { display: grid; gap: .35rem; }
.row { display: grid; grid-template-columns: auto 96px minmax(0, 1fr); gap: .8rem; align-items: center; padding: .55rem 0; border-top: 1px solid var(--line); }
.row-open { display: grid; grid-template-columns: 96px minmax(0, 1fr); gap: .8rem; align-items: center; }
.row-open .frame { margin-bottom: 0; }
.shelf .picked .frame, .row.picked { outline: 2px solid var(--ion); }
.selection-bar { display: flex; flex-wrap: wrap; align-items: center; gap: .6rem 1rem; margin: 0 0 1.25rem; padding: .75rem 0; border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); }
```

- [ ] **Step 4: Run test to verify it passes**

```bash
cd frontend && npm test -- src/test/app.test.tsx
```

Expected: PASS, inclusive o teste antigo que abre o player pelo card da grade.

---

### Task 6: Seleção, contagem, tamanho, ZIP e remoção

**Files:**
- Modify: `frontend/src/components/Library.tsx`
- Modify: `frontend/src/test/app.test.tsx`

**Interfaces:**
- Consumes: `listIds`, `downloadSelection`, `removeJobs`, `bytes`, `useQueryClient`
- Produces: modo de seleção, barra com quantidade e tamanho total, Baixar, Remover, Limpar seleção

- [ ] **Step 1: Write the failing tests**

No mock de `fetch` em `frontend/src/test/app.test.tsx`, antes do `return json({ id: '1' })`, acrescentar:

```tsx
    if (url.pathname === '/api/jobs/ids' && method === 'GET') {
      const status = url.searchParams.getAll('status');
      const items = jobs.filter((job) => !status.length || status.includes(job.status));
      return json({ ids: items.map((job) => job.id), bytes: items.reduce((sum, job) => sum + (job.filesize ?? 0), 0) });
    }
    if (url.pathname === '/api/jobs/delete' && method === 'POST') {
      const ids: string[] = JSON.parse(String(options.body)).ids;
      jobs = jobs.filter((job) => !ids.includes(job.id));
      return json({ deleted: ids.length });
    }
    if (url.pathname === '/api/jobs/archive' && method === 'POST')
      return new Response('zip', { headers: { 'Content-Type': 'application/zip' } });
```

Acrescentar os testes:

```tsx
test('selects library items and shows count and total size', async () => {
  location.hash = '#biblioteca';
  jobs = [base, { ...base, id: '2', title: 'Cometa', filesize: 1_000_000 }];
  const user = open();
  await screen.findByRole('button', { name: /Aurora/ });
  await user.click(screen.getByRole('button', { name: 'Selecionar' }));
  await user.click(screen.getByRole('button', { name: /Aurora/ }));
  expect(screen.getByRole('button', { name: /Aurora/ }).getAttribute('aria-pressed')).toBe('true');
  expect(screen.getByText('1 selecionado')).toBeTruthy();
  expect(screen.getByText('4,6 MB')).toBeTruthy();
  expect(screen.queryByRole('dialog')).toBeNull();
  await user.click(screen.getByRole('button', { name: /Cometa/ }));
  expect(screen.getByText('2 selecionados')).toBeTruthy();
  expect(screen.getByText('5,6 MB')).toBeTruthy();
  await user.click(screen.getByRole('button', { name: /Aurora/ }));
  expect(screen.getByText('1 selecionado')).toBeTruthy();
  expect(screen.getByText('1 MB')).toBeTruthy();
});

test('list checkbox selects without opening the player', async () => {
  location.hash = '#biblioteca';
  const user = open();
  await screen.findByRole('button', { name: /Aurora/ });
  await user.click(screen.getByRole('button', { name: 'Lista' }));
  await user.click(screen.getByRole('checkbox', { name: /Selecionar Aurora/ }));
  expect(screen.getByText('1 selecionado')).toBeTruthy();
  expect(screen.getByText('4,6 MB')).toBeTruthy();
  expect(screen.queryByRole('dialog')).toBeNull();
});

test('select all uses filtered ids and download asks for a zip', async () => {
  location.hash = '#biblioteca';
  jobs = [base, { ...base, id: '2', title: 'Cometa', filesize: 1_000_000 }];
  const user = open();
  await screen.findByRole('button', { name: /Aurora/ });
  await user.click(screen.getByRole('button', { name: 'Selecionar' }));
  await user.click(screen.getByRole('button', { name: 'Selecionar todos' }));
  expect(screen.getByText('2 selecionados')).toBeTruthy();
  expect(screen.getByText('5,6 MB')).toBeTruthy();
  expect(requests.some((r) => r.method === 'GET' && r.url.pathname === '/api/jobs/ids')).toBe(true);
  await user.click(screen.getByRole('button', { name: 'Baixar' }));
  await waitFor(() => {
    expect(requests.some((r) => r.method === 'POST' && r.url.pathname === '/api/jobs/archive')).toBe(true);
  });
});

test('downloads a single selected file', async () => {
  location.hash = '#biblioteca';
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  const user = open();
  await screen.findByRole('button', { name: /Aurora/ });
  await user.click(screen.getByRole('button', { name: 'Selecionar' }));
  await user.click(screen.getByRole('button', { name: /Aurora/ }));
  await user.click(screen.getByRole('button', { name: 'Baixar' }));
  expect(click).toHaveBeenCalled();
  expect(requests.some((r) => r.method === 'POST' && r.url.pathname === '/api/jobs/archive')).toBe(false);
  click.mockRestore();
});

test('asks before removing the selection', async () => {
  location.hash = '#biblioteca';
  const user = open();
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  await screen.findByRole('button', { name: /Aurora/ });
  await user.click(screen.getByRole('button', { name: 'Selecionar' }));
  await user.click(screen.getByRole('button', { name: /Aurora/ }));
  await user.click(screen.getByRole('button', { name: 'Remover' }));
  expect(window.confirm).toHaveBeenCalledWith('Remover 1 vídeo (4,6 MB)? Essa ação não tem volta.');
  await waitFor(() => {
    expect(requests.some((r) => r.method === 'POST' && r.url.pathname === '/api/jobs/delete')).toBe(true);
  });
  expect(await screen.findByText('A biblioteca está vazia')).toBeTruthy();
});
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd frontend && npm test -- src/test/app.test.tsx
```

Expected: FAIL porque o botão `Selecionar` ainda não existe.

- [ ] **Step 3: Write minimal implementation**

Substituir `frontend/src/components/Library.tsx` por:

```tsx
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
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
  const [picked, setPicked] = useState<Map<string, number | null>>(new Map());
  const [allBytes, setAllBytes] = useState<number | null>(null);
  const [actionError, setActionError] = useState<string>();
  const search = useDebounced(q.trim());
  const and = <T,>(set: (value: T) => void) => (value: T) => {
    set(value);
    setPage(0);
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
  const filtered = Boolean(search) || kind !== 'all' || captions !== 'any';
  const selectedBytes = allBytes ?? [...picked.values()].reduce((sum, size) => sum + (size ?? 0), 0);
  const countLabel = picked.size === 1 ? '1 selecionado' : `${picked.size} selecionados`;

  const clear = () => {
    setPicked(new Map());
    setAllBytes(null);
  };
  const leaveSelect = () => {
    setSelecting(false);
    clear();
  };
  const toggle = (job: Job) => {
    const selected = picked.has(job.id);
    setPicked((current) => {
      const next = new Map(current);
      if (selected) next.delete(job.id);
      else next.set(job.id, job.filesize);
      return next;
    });
    setAllBytes((total) => (total == null ? null : total + (selected ? -(job.filesize ?? 0) : (job.filesize ?? 0))));
  };
  const activate = (job: Job) => {
    if (selecting) toggle(job);
    else setOpen(job);
  };
  const selectAll = async () => {
    setActionError(undefined);
    try {
      const result = await listIds({ ...query, status: ['done'] });
      const next = new Map<string, number | null>();
      for (const id of result.ids) {
        next.set(id, data?.items.find((job) => job.id === id)?.filesize ?? null);
      }
      setPicked(next);
      setAllBytes(result.bytes);
      setSelecting(true);
    } catch (err) {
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
                  {job.channel && <span>{job.channel}</span>}
                  <span>{jobFormat(job)}{job.filesize != null && `, ${bytes(job.filesize)}`}</span>
                  {job.duration != null && <span>{duration(job.duration)}</span>}
                  <span>{dateTime(job.created_at)}</span>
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
```

`Selecionar todos` fica também na barra de ferramentas enquanto o modo de seleção está ativo, para poder ser usado antes do primeiro item marcado. A barra de seleção continua a aparecer só com um ou mais itens, como pede a spec.

`Query.status` é `Status[]`. Se o TypeScript recusar `status: ['done'] as const` no spread de `useJobs`, usar `status: ['done']`.

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd frontend && npm test && npm run build
```

Expected: todos os testes de frontend passando e build ok.

---

### Task 7: Verificação na aplicação

**Files:**
- Modify: nenhum, salvo correção encontrada na verificação

**Interfaces:**
- Consumes: stack Docker reconstruída a partir do worktree
- Produces: Biblioteca verificada no navegador em `http://127.0.0.1:8080/#biblioteca`

- [ ] **Step 1: Subir a branch**

A stack local atual serve `main`. Para ver a branch, reconstruir a partir do worktree, na porta `127.0.0.1:8080`:

```bash
cd /home/bdasilva/dev/discord/youtube-downloader/.worktrees/feat-library-selection
docker compose up -d --build
```

Não fazer merge em `main`.

- [ ] **Step 2: Verificar no navegador**

1. Abrir `http://127.0.0.1:8080/#biblioteca`
2. Alternar Grade e Lista
3. Entrar em Selecionar, marcar um card, conferir borda, `1 selecionado` e o tamanho
4. Marcar o segundo, conferir `2 selecionados` e a soma
5. Selecionar todos
6. Baixar um item e depois dois, conferindo o ZIP
7. Remover com confirmação e ver a cota baixar
8. Recarregar e confirmar que Grade/Lista persistiu
9. No modo lista, marcar pelo checkbox e abrir o player pelo restante da linha

- [ ] **Step 3: Rodar as suítes de novo**

Backend Docker pytest completo, `frontend npm test`, `frontend npm run build`.

Expected: 0 falhas.

Não fazer merge nem PR até o usuário pedir.
