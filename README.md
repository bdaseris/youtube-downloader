# youtube-downloader
React + Vite + TypeScript + TanStack Query, FastAPI, worker Python, PostgreSQL, Redis, Nginx. Uso local autorizado.

## Instalação WSL2
Extraia no filesystem Linux, por exemplo ~/projects/youtube-downloader. Execute:
```bash
cp .env.example .env
# Edite .env: senha aleatória alfanumérica (sem caracteres reservados de URL)
mkdir -p downloads
sudo chown 1000:1000 downloads
docker compose up -d --build
```
Abra http://localhost:8080. API Swagger: http://localhost:8080/docs. Logs: `docker compose logs -f worker api`. A pasta downloads é persistente e acessível pelo Explorer via \wsl.localhost. Se usar /mnt/c, ajuste permissões conforme necessário.

## Recursos
- **Prévia:** ao colar um link, a página mostra imagem, título, canal, duração e legendas disponíveis.
- **Legendas:** até 5 idiomas por download, em `.vtt`. Legendas automáticas aparecem no idioma original e em português, inglês, espanhol e francês. Se uma legenda falhar, o vídeo é entregue mesmo assim.
- **Cancelamento:** vale para downloads na fila e em andamento. Os arquivos parciais são apagados.
- **Pesquisa e filtros:** título, canal ou link, situação, formato, período e ordem.
- **Biblioteca:** reproduz vídeos e áudios no navegador, com legendas e metadados.
- **Atualização ao vivo:** Server-Sent Events em `/api/events`. Se a conexão cair, a página volta a consultar a API a cada 2 segundos.

Antes do fim do download, as imagens vêm de `i.ytimg.com`, direto para o navegador. Depois, a cópia local é usada.

## Confiabilidade
Postgres é a fonte de verdade da fila, do histórico, das sessões e das cotas. Cada visitante recebe o cookie `vault_session` (HttpOnly, sem login) e só vê os próprios downloads. O UUID do job não abre o arquivo de outra sessão. Limite: 20 downloads por sessão e 40 por IP a cada 24 horas. Os arquivos ficam em downloads/<uuid> por 7 dias; o worker apaga o que venceu e libera a cota `STORAGE_QUOTA_BYTES` (padrão 50 GiB). Sem espaço, novos downloads recebem HTTP 507.

Redis usa lista persistente AOF para notificações de trabalho; se a notificação falhar ou for consumida antes do processamento, o worker consulta Postgres novamente em até aproximadamente 5 segundos quando ocioso. Não há dual-write crítico. Claim transacional com SKIP LOCKED. Um worker por instalação, protegido por advisory lock de sessão; ao reiniciar, trabalhos interrompidos são reenfileirados até 3 tentativas. Não é garantia exactly-once: em falhas pode haver reexecução. Não escale horizontalmente esta versão. Um processo yt-dlp por vez. Histórico paginado e retry manual de erros e cancelados. O progresso soma vídeo e áudio, conforme o tamanho de cada um.

## Operação
`docker compose down` preserva volumes; NÃO use `down -v` se quiser manter histórico. Atualização: `docker compose build --pull --no-cache && docker compose up -d`. Backup: `docker compose exec -T postgres pg_dump -U vault -d vault > vault.sql` e copie downloads separadamente. Para backup consistente, pare o worker primeiro. O frontend tem lockfile; o backend ainda não. Fixe versões e digests para produção. Em produção use HTTPS, `COOKIE_SECURE=true`, `TRUST_PROXY=true` e `SENDFILE=true`. O Nginx confia em `X-Forwarded-For` só quando o pedido vem de um hop privado (Traefik na rede Docker) e depois grava o IP resolvido de novo para a API. O Traefik precisa sobrescrever `X-Forwarded-For` com o IP real do visitante. Não publique a porta do Nginx na internet; no Compose local ela fica em `127.0.0.1:8080`. Redis e Postgres não publicam portas. Use somente conteúdos autorizados e respeite os termos da plataforma.

## Testes
O backend precisa de ffmpeg, PostgreSQL e Redis. Os testes apagam a tabela `downloads`, por isso usam `TEST_DATABASE_URL` e nunca o banco da aplicação.
```bash
cd backend && pip install -r requirements-dev.txt
TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest
cd ../frontend && npm ci && npm test
```
O GitHub Actions roda os dois conjuntos em cada pull request.

## Atualização da v2 (Video Vault)
A migration `002_evolutions.sql` roda sozinha e mantém o histórico. O banco e o usuário continuam com o nome `vault`. O Docker Compose nomeia os volumes pela pasta do projeto: se você renomear a pasta, defina `COMPOSE_PROJECT_NAME` no `.env` com o nome antigo para continuar usando os mesmos dados.

## Migração v1
Preserve a pasta antiga downloads separadamente; v1 não tinha histórico persistente. Não há importação automática de arquivos antigos. Esta versão é uma instalação nova.
