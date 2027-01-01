# Vyora YTD: nome visível, README e deploy no Coolify

Data: 2027-01-01  
Status: aprovado

## Objetivo

Renomear o produto visível para **Vyora YTD**, reescrever o README em inglês com fluxos em Mermaid e preparar o deploy no Coolify no mesmo padrão do Vyora Meet. O cookie, o banco e a pasta local de downloads permanecem como estão. A interface da aplicação continua em português.

## Decisões fechadas

- Nome visível: **Vyora YTD**. Título da API: **Vyora YTD API**.
- Onde o nome muda: `frontend/index.html`, cabeçalho, `frontend/package.json`, `frontend/package-lock.json`, `README.md` e `backend/app/main.py`.
- Permanecem iguais: cookie `vault_session`, banco e usuário `vault`, pasta `downloads`, visual atual (cores, favicon, layout) e o idioma da interface.
- O repositório GitHub atual `bdaseris/youtube-downloader` não é o destino final. Depois do código pronto, o projeto vai para um repositório novo `brunorafaeI/vyora-ytd`.
- O Compose local `compose.yaml` continua para o uso em WSL.
- O Coolify usa um Compose de produção em `deploy/docker-compose.yml`, no mesmo arranjo do Meet: build pack Docker Compose, diretório base `/deploy`, arquivo `/docker-compose.yml`.
- Domínio: `https://ytd.umbrsoft.com`, só no serviço `web`.
- A aplicação Coolify chama-se `ytd`, no projeto **Vyora**, ambiente `production`, servidor Contabo.
- A aplicação Coolify só é criada depois que `brunorafaeI/vyora-ytd` existir e estiver liberado no GitHub App do Coolify. O primeiro deploy fica para depois dessa criação.
- O trabalho de código fica na branch `feat/vyora-ytd`. A `main` local só recebe o merge depois da validação remota.

## Fora de escopo

- Identidade visual do Vyora Meet: logo, cores e tipografia.
- Renomear cookie, banco, usuário Docker ou nomes internos.
- Traduzir a interface para inglês.
- Primeiro deploy no Coolify.
- Transferir ou apagar `bdaseris/youtube-downloader`.
- Diagrama Mermaid da Biblioteca. Os fluxos de grade, lista, seleção, ZIP e remoção entram no texto do README, sem diagrama próprio.

## Nome visível

A pessoa vê **Vyora YTD** na aba do navegador e no cabeçalho. O README e o Swagger usam o mesmo nome. Testes que procuram o texto `youtube-downloader` no cabeçalho ou no título passam a procurar `Vyora YTD`.

O GitHub e o diretório local podem continuar com o nome antigo até a criação de `brunorafaeI/vyora-ytd`.

## README

O `README.md` passa a ser o documento de entrada em inglês. Estrutura:

1. What Vyora YTD is, and the stack.
2. Local install on WSL2, still using `compose.yaml` and `http://localhost:8080`.
3. Features: preview, subtitles, cancel, search, library, live updates.
4. Four Mermaid diagrams:
   - Architecture: browser, Nginx, API, worker, Postgres, Redis, disk.
   - Download: preview, queue, worker, subtitles, library.
   - Anonymous session, privacy, quotas, and 7-day expiry.
   - Coolify deploy with the production Compose.
5. Reliability and privacy rules, including 20 downloads per session, 40 per IP, 50 GiB quota, HTTP 507, and 7-day retention.
6. Operations, backups, and production flags.
7. Tests.
8. Notes on the `vault` database name and the local `downloads` folder.

Os diagramas descrevem o comportamento atual. Não inventam serviços novos.

## Compose de produção

Arquivo: `deploy/docker-compose.yml`.

O contexto de build é a raiz do repositório, como no Meet (`context: ..`).

Serviços:

- `web`: build de `frontend/Dockerfile`, `expose: 80`, sem publicar porta no host. É o único serviço com domínio no Coolify.
- `api` e `worker`: build de `backend/Dockerfile`, mesmas variáveis de produção.
- `migrate`: roda as migrations e termina.
- `postgres` e `redis`: imagens atuais, healthcheck, sem porta publicada.

Volumes nomeados:

- Postgres
- Redis
- downloads, montado em `/downloads` na API, no worker e no Nginx. O bind `./downloads` do Compose local não entra em produção, porque o diretório de deploy do Coolify não é persistente.

Variáveis de produção, com padrão seguro no Compose e valor final no Coolify:

- `POSTGRES_PASSWORD` obrigatória
- `COOKIE_SECURE=true`
- `TRUST_PROXY=true`
- `SENDFILE=true`
- `STORAGE_QUOTA_BYTES`, `MIN_FREE_BYTES`, `DEFAULT_RESERVE_BYTES` com os mesmos padrões atuais

O Nginx já confia em `X-Forwarded-For` só quando o pedido vem da rede Docker. O Traefik do Coolify precisa sobrescrever esse cabeçalho com o IP real do visitante.

O `.env.example` ganha as chaves usadas em produção, sem senha real.

## Repositório e Coolify

Ordem:

1. Implementar rename, README e `deploy/docker-compose.yml` na branch `feat/vyora-ytd`.
2. Abrir pull request para `main` em `bdaseris/youtube-downloader` e esperar a validação remota. A `main` local só é atualizada depois disso.
3. Criar o repositório público `brunorafaeI/vyora-ytd` a partir dessa `main` já com o rename, o README e o Compose de produção.
4. O usuário libera `brunorafaeI/vyora-ytd` no GitHub App do Coolify, em Applications.
5. Criar a aplicação `ytd` no projeto Coolify **Vyora**:
   - fonte: GitHub App, repositório `brunorafaeI/vyora-ytd`, branch `main`
   - build pack: `dockercompose`
   - base directory: `/deploy`
   - compose: `/docker-compose.yml`
   - domínio do serviço `web`: `https://ytd.umbrsoft.com`
   - variáveis: `POSTGRES_PASSWORD` e as cotas, se precisarem sair do padrão
6. Não disparar o primeiro deploy nesta etapa.

O Coolify aponta para `main`. Por isso o repositório novo só é criado depois que o código de deploy já estiver na `main` validada.

O GitHub App atual do Coolify só lista `brunorafaeI/saas-bs` e `brunorafaeI/vyora`. Sem o passo 4, a aplicação não consegue ler `brunorafaeI/vyora-ytd`.

`ytd.umbrsoft.com` ainda não está em uso no Coolify. O DNS pode ser criado no Cloudflare quando a aplicação existir. Isso fica para o momento do deploy, salvo pedido contrário.

## Testes e verificação

- A verificação do nome visível é feita no navegador: aba e cabeçalho mostram **Vyora YTD**. Os testes atuais não leem esse texto.
- `docker compose -f deploy/docker-compose.yml config` para validar o Compose de produção.
- README revisado: inglês, quatro diagramas Mermaid válidos, links e comandos locais ainda corretos.
- A interface em `http://localhost:8080` mostra **Vyora YTD** depois do rebuild local.

## Riscos

- Criar a aplicação Coolify antes do repositório em `brunorafaeI` falha no clone.
- Publicar a porta `8080` no Compose de produção conflita com o proxy do Coolify.
- Usar bind mount `./downloads` em produção perde os arquivos no próximo deploy.
- Trocar o cookie ou o nome do banco agora invalidaria sessões e o volume local sem necessidade.
