# Sessão anônima, armazenamento em disco, cotas e expiração

Data: 2026-12-31  
Status: aprovado em conversa; aguardando revisão deste arquivo

## Objetivo

Preparar o youtube-downloader para uso público no VPS, sem login. Cada visitante recebe uma sessão por cookie, vê só os próprios downloads e só acessa os próprios arquivos. Os vídeos ficam no disco do servidor por 7 dias. Cada sessão faz no máximo 20 downloads a cada 24 horas. A plataforma bloqueia downloads novos quando a cota geral de armazenamento é atingida.

## Decisões fechadas

- Vídeos, miniaturas e legendas ficam no volume persistente `downloads/<job-id>/`.
- PostgreSQL guarda sessão, jobs, cotas, IP e datas. O banco não guarda bytes de mídia.
- MinIO / AiStor fica fora desta etapa.
- Biblioteca, histórico, player, download, miniatura, legenda, cancelar e repetir são privados por sessão.
- O UUID do job sozinho não autoriza acesso ao arquivo.
- Cookie `vault_session`, sem login.
- 20 downloads por sessão em janela móvel de 24 horas.
- 40 downloads por IP em janela móvel de 24 horas.
- Cota geral padrão: 50 GiB (`STORAGE_QUOTA_BYTES=53687091200`).
- Retenção: 7 dias após a conclusão do download.
- Entrega de arquivo: a API autoriza; o Nginx entrega o vídeo com Range.

## Fora de escopo

- Login, contas e recuperação de sessão entre navegadores.
- Biblioteca compartilhada e link público por UUID.
- MinIO, S3 e CDN.
- Vários workers ou vários servidores.
- Alterar o fluxo de preview do YouTube além de exigir sessão.

## Arquitetura

```text
Navegador --cookie vault_session--> Nginx
                                      |
                    /api/* ----------> FastAPI
                    /internal-downloads  (somente X-Accel-Redirect)
                                      |
                         Postgres (sessões, jobs, cotas)
                         Redis (fila e eventos)
                         Worker yt-dlp --> volume downloads/
                         Limpeza periódica no worker
```

O volume `downloads` continua montado na API e no worker. O Nginx também monta o mesmo volume em modo leitura, no caminho `/downloads`.

## Sessão

### Cookie

- Nome: `vault_session`
- Valor: token opaco de 32 bytes, codificado em base64url
- Atributos: `HttpOnly`, `SameSite=Lax`, `Path=/`, `Max-Age=604800`
- `Secure`: ligado quando `COOKIE_SECURE=true`. Padrão `true` em produção. No Compose local em HTTP, `COOKIE_SECURE=false`, senão o navegador não grava o cookie.
- O Postgres armazena apenas `sha256(token)` em `sessions.token_hash`. O token em claro existe só no cookie.

### Ciclo de vida

1. Qualquer pedido a `/api/*`, exceto `/api/health`, passa pelo middleware de sessão.
2. Sem cookie válido, a API cria uma sessão, grava o hash e envia `Set-Cookie`.
3. Com cookie válido, a API atualiza `sessions.last_seen_at` e renova o `Max-Age` do cookie para mais 7 dias.
4. Cookie inválido ou sessão expirada (`last_seen_at` há mais de 7 dias) gera uma sessão nova. Os jobs da sessão antiga permanecem no banco até a limpeza, invisíveis para a sessão nova.
5. O frontend usa `fetch(..., { credentials: 'include' })`. `EventSource` na mesma origem já envia o cookie.

### Tabela `sessions`

```sql
CREATE TABLE sessions (
  id uuid PRIMARY KEY,
  token_hash bytea NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now()
);
```

Sessões com `last_seen_at` anterior a 7 dias são apagadas na limpeza. Jobs dessas sessões seguem a regra de expiração de arquivos; `downloads.session_id` passa a `NULL` com `ON DELETE SET NULL`.

## Jobs e privacidade

### Alterações em `downloads`

Migration `003_sessions_quotas.sql`:

- `session_id uuid REFERENCES sessions(id) ON DELETE SET NULL`
- `client_ip inet`
- `expires_at timestamptz`
- `reserved_bytes bigint NOT NULL DEFAULT 0`
- status passa a aceitar `expired`
- índice `(session_id, created_at DESC)`
- índice `(client_ip, created_at DESC)`
- índice `(expires_at) WHERE status = 'done'`

Jobs já existentes ficam com `session_id` nulo. A API pública não lista nem entrega esses jobs. Na mesma migration, jobs `done` com `expires_at` nulo recebem `expires_at = created_at + interval '7 days'`. Se essa data já passou, a primeira limpeza apaga a pasta e marca `expired`.

### Autorização

Toda rota de job exige sessão e `downloads.session_id = sessão atual`. Falha devolve 404, inclusive quando o job existe para outra sessão.

Rotas cobertas:

- `GET /api/jobs`
- `GET /api/jobs/{id}`
- `POST /api/jobs/{id}/retry`
- `POST /api/jobs/{id}/cancel`
- `GET /api/jobs/{id}/file`
- `GET /api/jobs/{id}/stream`
- `GET /api/jobs/{id}/thumbnail`
- `GET /api/jobs/{id}/subtitles/{language}`
- `GET /api/events` (só emite jobs da sessão)
- `GET /api/stats` (contagens e bytes da sessão; inclui cota global)

`POST /api/jobs` grava `session_id` e `client_ip`.  
`POST /api/preview` exige sessão, sem gravar job.  
`GET /api/health` permanece aberto.

O worker continua lendo jobs pelo banco, sem cookie. A autorização vale só na API.

As respostas JSON de job omitem `session_id`, `client_ip` e qualquer dado da tabela `sessions`.

### Eventos

`publish(job)` inclui `session_id` no payload interno. O stream SSE descarta eventos de outras sessões e remove `session_id` antes de enviar ao navegador. Jobs com `session_id` nulo não são emitidos.

## Limite diário

Janela: `created_at > now() - interval '24 hours'`.

Contam para o limite da sessão todos os jobs daquela sessão criados na janela, com qualquer status, inclusive `error`, `cancelled` e `expired`.

Contam para o limite de IP todos os jobs com o mesmo `client_ip` na janela, com a mesma regra.

`POST /api/jobs/{id}/retry` reusa a linha existente e não incrementa nenhum dos dois contadores.

Respostas:

- sessão com 20 jobs na janela: HTTP 429, `Limite de 20 downloads a cada 24 horas atingido`
- IP com 40 jobs na janela: HTTP 429, `Limite de downloads deste endereço a cada 24 horas atingido`

A checagem e o `INSERT` ocorrem na mesma transação, com `pg_advisory_xact_lock` derivado do `session_id` e outro derivado do IP, para dois pedidos simultâneos não furarem o teto.

### IP do cliente

- Com `TRUST_PROXY=true`, a API usa o primeiro endereço de `X-Forwarded-For`.
- Sem esse cabeçalho, usa `request.client.host`.
- Compose local: `TRUST_PROXY=false`.
- VPS atrás do Traefik/Nginx: `TRUST_PROXY=true`. O Nginx da aplicação repassa `X-Forwarded-For`.

## Cota geral

Variáveis:

- `STORAGE_QUOTA_BYTES`, padrão `53687091200` (50 GiB)
- `MIN_FREE_BYTES`, padrão `1073741824` (1 GiB livres no volume, reserva do sistema)
- `DEFAULT_RESERVE_BYTES`, padrão `1073741824` (1 GiB reservados quando o tamanho ainda é desconhecido)

Espaço usado:

```text
used = soma(filesize dos jobs done com arquivo ainda no disco)
     + soma(reserved_bytes dos jobs queued e running)
```

Ao criar o job, `reserved_bytes` recebe `DEFAULT_RESERVE_BYTES`. Quando o worker grava o tamanho real em `finish()`, `reserved_bytes` volta a 0 e `filesize` passa a valer. Cancelamento, erro e expiração zeram `reserved_bytes`.

A criação é recusada com HTTP 507 quando:

- `used + DEFAULT_RESERVE_BYTES > STORAGE_QUOTA_BYTES`, ou
- o espaço livre do volume `DOWNLOADS` é menor que `MIN_FREE_BYTES + DEFAULT_RESERVE_BYTES`

Mensagem: `Armazenamento da plataforma cheio. Novos downloads voltam quando houver espaço.`

A mesma transação da criação mede a cota depois dos locks de sessão e IP.

`GET /api/stats` passa a devolver:

```json
{
  "counts": { "queued": 0, "running": 0, "done": 0, "error": 0, "cancelled": 0, "expired": 0 },
  "bytes": 0,
  "quota": {
    "limit_bytes": 53687091200,
    "used_bytes": 0,
    "available_bytes": 53687091200,
    "blocked": false
  },
  "limits": {
    "session_used": 0,
    "session_max": 20,
    "session_remaining": 20
  }
}
```

`counts` e `bytes` referem-se só à sessão. `quota` é global. A interface mostra espaço da sessão, downloads restantes nas 24 horas e aviso quando `quota.blocked` for verdadeiro. O botão de novo download fica desabilitado nesse estado.

## Expiração e limpeza

- `expires_at` é preenchido em `finish()`: `now() + interval '7 days'`.
- Jobs `done` que ainda tenham `expires_at` nulo são tratados pela limpeza como `created_at + interval '7 days'`.
- Jobs `error` e `cancelled` não guardam mídia; a pasta já é apagada no fluxo atual.
- O worker executa a limpeza no início e depois a cada 5 minutos, no mesmo processo que já detém o advisory lock.
- Para cada job `done` com `expires_at <= now()`: apagar `downloads/<id>/`, marcar `status='expired'`, `filename=NULL`, `filesize=NULL`, `reserved_bytes=0`, `has_thumbnail=false`, `subtitles='{}'`, `message='Expirado'`.
- Pastas em `DOWNLOADS` cujo nome não corresponde a um job `queued`, `running` ou `done` são apagadas.
- Sessões com `last_seen_at` há mais de 7 dias são apagadas.
- Jobs `expired` deixam de aparecer na biblioteca (`status=done`). O histórico pode listá-los com o filtro de situação, sem links de arquivo.

A API trata job `expired` como arquivo inexistente (404 em file/stream/thumbnail/subtitles).

## Entrega de arquivos

1. A API valida sessão, dono, status `done` e caminho interno da pasta do job.
2. Em produção (`SENDFILE=true`), a API responde com `X-Accel-Redirect: /internal-downloads/<job-id>/<filename>` e os cabeçalhos `Content-Type`, `Content-Disposition` e, em stream, `Accept-Ranges`.
3. O Nginx tem:

```nginx
location /internal-downloads/ {
  internal;
  alias /downloads/;
}
```

4. Range continua funcionando pelo Nginx.
5. Testes e Compose local usam `SENDFILE=false` e mantêm `FileResponse`, porque o TestClient não passa pelo Nginx.
6. Miniatura e `.vtt` seguem o mesmo esquema de autorização e o mesmo `SENDFILE`.

O frontend continua pedindo `/api/jobs/{id}/file`, `/stream`, `/thumbnail` e `/subtitles/{lang}`. O cookie autentica essas URLs no player e nas tags `<a>` e `<img>` da mesma origem.

## Configuração

Incluir em `.env.example`:

```text
POSTGRES_PASSWORD=replace_with_random_alphanumeric_password
COOKIE_SECURE=false
TRUST_PROXY=false
SENDFILE=false
STORAGE_QUOTA_BYTES=53687091200
MIN_FREE_BYTES=1073741824
DEFAULT_RESERVE_BYTES=1073741824
```

Produção no VPS: `COOKIE_SECURE=true`, `TRUST_PROXY=true`, `SENDFILE=true`.

## Componentes

| Unidade | Responsabilidade |
|---|---|
| `backend/app/services/sessions.py` | Criar sessão, ler cookie, hash do token, renovar validade |
| middleware FastAPI em `backend/app/main.py` | Garantir sessão em `/api/*`, exceto `/api/health` |
| `backend/app/repositories/sessions.py` | SQL de sessões |
| `backend/app/repositories/jobs.py` | Jobs filtrados por sessão, limites, cota, expiração |
| `backend/app/services/quota.py` | Espaço usado, espaço livre, bloqueio |
| `backend/app/services/cleanup.py` | Expirar jobs, pastas órfãs, sessões velhas |
| `backend/app/api/jobs.py` | Autorização, 429, 507, X-Accel-Redirect |
| `backend/migrations/003_sessions_quotas.sql` | Schema novo |
| `frontend/nginx.conf` | Proxy, `X-Forwarded-For`, arquivos internos |
| `frontend/src/api.ts` | `credentials: 'include'` e tipos de stats |
| `frontend/src/App.tsx` e Downloads | Cota, restantes, bloqueio |

## Erros

| Situação | HTTP | Efeito na UI |
|---|---|---|
| Job de outra sessão ou inexistente | 404 | Mensagem atual de não encontrado |
| 20 downloads da sessão em 24 h | 429 | Mostra o limite da sessão |
| 40 downloads do IP em 24 h | 429 | Mostra o limite do endereço |
| Cota ou disco insuficiente | 507 | Plataforma cheia; botão desabilitado |
| Fila com 100 ativos | 429 | Mensagem atual de fila cheia |
| Arquivo expirado | 404 | Item some da biblioteca |

## Testes

Backend, com cookie no `TestClient`:

- primeira chamada cria cookie; a segunda reutiliza a sessão
- listagem de uma sessão não devolve jobs de outra
- file/stream/thumbnail/subtitle de outra sessão retornam 404
- 21º create da mesma sessão em 24 h retorna 429
- retry não incrementa o contador
- 41º create do mesmo IP, com sessões diferentes, retorna 429
- create com cota esgotada retorna 507
- cleanup marca `expired`, apaga a pasta e libera cota
- job expirado não entrega arquivo
- stats de uma sessão não somam bytes de outra
- SSE de uma sessão ignora job de outra
- `SENDFILE=false` preserva Range 206 como hoje

Frontend:

- `fetch` envia credenciais
- stats mostra restantes e bloqueio de cota
- biblioteca continua pedindo as mesmas URLs de mídia

## Operação

- Backup: `pg_dump` + cópia do volume `downloads`.
- README deixa de dizer que não há quotas, limpeza nem sessão. Continua exigindo HTTPS em produção.
- A pasta `downloads` no VPS deve ter espaço compatível com `STORAGE_QUOTA_BYTES` mais `MIN_FREE_BYTES`.

## Critério de pronto

Um visitante anônimo baixa um vídeo, vê só o próprio histórico, reproduz o arquivo, perde o acesso se trocar de navegador, é bloqueado no 21º download da sessão, é bloqueado quando a cota acaba, e o arquivo some depois de 7 dias.
