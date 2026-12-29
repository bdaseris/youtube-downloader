# Video Vault v2
React + Vite + TypeScript + TanStack Query, FastAPI, worker Python, PostgreSQL, Redis, Nginx. Uso local autorizado.

## Instalação WSL2
Extraia no filesystem Linux, por exemplo ~/projects/video-vault-v2. Execute:
```bash
cp .env.example .env
# Edite .env: senha aleatória alfanumérica (sem caracteres reservados de URL)
mkdir -p downloads
sudo chown 1000:1000 downloads
docker compose up -d --build
```
Abra http://localhost:8080. API Swagger: http://localhost:8080/docs. Logs: `docker compose logs -f worker api`. A pasta downloads é persistente e acessível pelo Explorer via \wsl.localhost. Se usar /mnt/c, ajuste permissões conforme necessário.

## Confiabilidade
Postgres é a fonte de verdade da fila e do histórico. Redis usa lista persistente AOF para notificações de trabalho; se a notificação falhar ou for consumida antes do processamento, o worker consulta Postgres novamente em até aproximadamente 5 segundos quando ocioso. Não há dual-write crítico. Claim transacional com SKIP LOCKED. Um worker por instalação, protegido por advisory lock de sessão; ao reiniciar, trabalhos interrompidos são reenfileirados até 3 tentativas. Não é garantia exactly-once: em falhas pode haver reexecução. Não escale horizontalmente esta versão. Um processo yt-dlp por vez. Histórico paginado e retry manual de erros. Os arquivos ficam em downloads/<uuid>. Progresso por fluxo, pode reiniciar no áudio.

## Operação
`docker compose down` preserva volumes; NÃO use `down -v` se quiser manter histórico. Atualização: `docker compose build --pull --no-cache && docker compose up -d`. Backup: `docker compose exec -T postgres pg_dump -U vault -d vault > vault.sql` e copie downloads separadamente. Para backup consistente, pare o worker primeiro. Dependências ainda sem lockfile; fixe versões e digests para produção. Sem autenticação, somente loopback. Não exponha à rede. Sem quotas, cancelamento, limpeza automática ou autenticação. Redis e Postgres não publicam portas. Use somente conteúdos autorizados e respeite os termos da plataforma.

## Migração v1
Preserve a pasta antiga downloads separadamente; v1 não tinha histórico persistente. Não há importação automática de arquivos antigos. Esta versão é uma instalação nova.
