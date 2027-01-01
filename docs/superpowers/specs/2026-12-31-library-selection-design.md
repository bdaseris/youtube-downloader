# Biblioteca: grade, lista e seleção em lote

Data: 2026-12-31  
Status: aprovado em conversa; aguardando revisão deste arquivo

## Objetivo

Melhorar a Biblioteca para o usuário alternar entre grade e lista, selecionar um ou vários vídeos já baixados e baixar ou remover essa seleção. O visual continua o da aplicação atual. As imagens de outra aplicação servem só como referência de comportamento, não de estilo.

## Decisões fechadas

- A Biblioteca já é uma grade de cards. Essa grade permanece o modo padrão.
- Dois botões, Grade e Lista, alternam o modo. A escolha fica no `localStorage`.
- O checkbox aparece só no modo lista.
- No modo grade, um botão **Selecionar** entra no modo de seleção. Aí o clique no card marca ou desmarca. O card selecionado ganha borda. Fora desse modo, o clique no card continua abrindo o player.
- No modo lista, o checkbox marca ou desmarca o item. O clique no restante da linha abre o player, salvo quando o modo de seleção estiver ativo.
- **Selecionar todos** marca todos os itens que batem com a pesquisa e os filtros atuais, inclusive os de outras páginas.
- Com um ou mais itens marcados, uma barra mostra a quantidade de itens selecionados e o tamanho total dos arquivos, além de Selecionar todos, Baixar e Remover. Esses dois números atualizam na hora a cada marca ou desmarca.
- Baixar: um vídeo sai como o arquivo original; vários saem num único ZIP.
- Remover: pede confirmação, apaga pasta e registro, libera a cota e tira o item da biblioteca.
- Sair do modo de seleção limpa a seleção.
- Tudo continua privado por sessão. ID de outra sessão responde 404.
- A implementação fica na branch `feat/library-selection`. O `main` não é alterado.

## Interface

### Cabeçalho da Biblioteca

Mantém título, contagem, pesquisa, tipo, legendas e ordem. Acrescenta:

- alternância Grade / Lista
- botão Selecionar, que entra ou sai do modo de seleção

### Grade

Cards atuais: miniatura, duração, título, canal, formato e tamanho. Sem checkbox. No modo de seleção, o card selecionado recebe borda visível e `aria-pressed`.

### Lista

Uma linha por vídeo: checkbox, miniatura pequena, título, canal, formato, tamanho, duração e data de download.

### Barra de seleção

Aparece quando há pelo menos um item selecionado, nos modos grade e lista. Mostra de forma visível:

- a quantidade de itens selecionados, por exemplo `2 selecionados` ou `1 selecionado`
- o tamanho total dos arquivos selecionados, no mesmo formato do restante da aplicação (`MB`, `GB`)
- Selecionar todos, Baixar, Remover e um controle para limpar a seleção

A quantidade e o tamanho total mudam imediatamente quando o usuário marca ou desmarca um item, ou quando usa Selecionar todos. O tamanho total soma o `filesize` de cada vídeo selecionado. Se algum item não tiver tamanho, ele entra na contagem e o total usa só os tamanhos conhecidos.

A confirmação de remoção repete a quantidade e o tamanho total e diz que a ação não tem volta.

## API

Os endpoints novos exigem a sessão do cookie, como o restante de `/api/jobs`.

### `POST /api/jobs/archive`

Corpo: `{ "ids": ["uuid", ...] }`

- Lista vazia: 400
- Qualquer ID inexistente, expirado, incompleto ou de outra sessão: 404
- Um ID: o mesmo arquivo de `GET /api/jobs/{id}/file`
- Vários IDs: ZIP com o arquivo de cada vídeo e, se existirem, as legendas `.vtt` daquele job

### `POST /api/jobs/delete`

Corpo: `{ "ids": ["uuid", ...] }`

- Lista vazia: 400
- Qualquer ID inexistente ou de outra sessão: 404, sem apagar nada
- Sucesso: remove as pastas em `downloads/<id>/`, apaga os registros `done` da sessão, atualiza a cota e devolve `{ "deleted": N }`

A exclusão ocorre numa transação. Se a remoção de uma pasta falhar, a operação inteira falha e a cota não fica inconsistente.

### `GET /api/jobs/ids`

Para o Selecionar todos. Aceita os mesmos filtros de `GET /api/jobs` (`q`, `status=done`, `format`, `subtitles`, `sort`) e devolve `{ "ids": [...], "bytes": N }` só da sessão atual, sem paginação.

## Dados e cota

A exclusão usa o `filesize` já gravado e o espaço real da pasta. Depois de apagar, `stats.bytes` e a biblioteca refletem o novo total. Jobs `queued` ou `running` não entram na Biblioteca e não podem ser apagados por esses endpoints.

## Erros

Mensagens em português:

- seleção vazia: `Selecione pelo menos um vídeo.`
- item indisponível: `Arquivo não encontrado`
- falha ao montar o ZIP: `Não foi possível preparar o download.`
- falha ao apagar: `Não foi possível remover os vídeos.`

## Testes

Backend:

- ZIP com dois jobs da sessão contém os arquivos certos
- um ID no archive devolve o arquivo original
- archive ou delete com ID de outra sessão responde 404 e não altera nada
- delete remove pasta, registro e bytes da cota
- `GET /api/jobs/ids` respeita filtro e sessão

Frontend:

- alternar Grade e Lista
- no modo grade, Selecionar + clique no card marca a borda e não abre o player
- no modo lista, o checkbox seleciona
- Selecionar todos usa os IDs filtrados
- a barra mostra a quantidade selecionada e o tamanho total, e atualiza ao marcar ou desmarcar
- Baixar com um item aponta para o arquivo; com vários, pede o ZIP
- Remover pede confirmação e atualiza a lista

## Fora desta etapa

Pastas, renomear, mover, lixeira e alteração do visual para copiar a aplicação de referência.
