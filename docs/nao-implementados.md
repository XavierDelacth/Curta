# Funcionalidades Não Implementadas (por prioridade)

## Prioridade Alta — Interação do Utilizador (check)

| Prio | Código | Descrição | Estado |
|------|--------|-----------|--------|
| 1 | RF40 | Atribuir gosto a uma curta | (check) `POST /{curta_id}/avaliacao` |
| 2 | RF41 | Atribuir não gosto a uma curta | (check) `POST /{curta_id}/avaliacao` |
| 3 | RF42 | Impedir gosto e não gosto simultâneos | (check) UniqueConstraint + `POST /{curta_id}/avaliacao` |
| 4 | RF43 | Alterar avaliação | (check) `POST /{curta_id}/avaliacao` (altera se já existir) |
| 5 | RF44 | Apresentar total de gostos | (check) `GET /{curta_id}/avaliacoes` |
| 6 | RF45 | Apresentar total de não gostos | (check) `GET /{curta_id}/avaliacoes` |
| 7 | RF46 | Comentar uma curta | (check) `POST /{curta_id}/comentarios` |
| 8 | RF47 | Visualizar comentários | (check) `GET /{curta_id}/comentarios` |
| 9 | RF48 | Eliminar comentários próprios | (check) `DELETE /{curta_id}/comentarios/{id}` (soft-delete) |
| 10 | RF15 | Adicionar curta aos favoritos | (check) `POST /{curta_id}/favoritos` |
| 11 | RF16 | Remover curta dos favoritos | (check) `DELETE /{curta_id}/favoritos` |

## Prioridade Alta — Pesquisa e Descoberta (check)

| Prio | Código | Descrição | Estado |
|------|--------|-----------|--------|
| 12 | RF31 | Pesquisar curtas pelo título | (check) `?titulo=` no `GET /api/v1/curtas/` |
| 13 | RF33 | Pesquisar curtas por etiquetas | (check) `?tag=` no `GET /api/v1/curtas/` |
| 14 | RF34 | Filtrar conteúdos por data de publicação | (check) `?data_inicio=&data_fim=` no `GET /api/v1/curtas/` |
| 15 | RF35 | Ordenar conteúdos por popularidade | (check) `?ordenar=popularidade|titulo|criado_em` no `GET /api/v1/curtas/` |

## Prioridade Alta — Reprodução e Segurança (check)

| Prio | Código | Descrição | Estado |
|------|--------|-----------|--------|
| 16 | RF28 | Apresentar progresso da reprodução | (check) `PUT /{curta_id}/progress` e `GET /{curta_id}/progress` em `streaming.py` |
| 17 | RF04 | Recuperação de password através do e-mail | Model `RecuperacaoPassword` existe, **sem endpoint** |

## Prioridade Média — Administração (check)

| Prio | Código | Descrição | Estado |
|------|--------|-----------|--------|
| 18 | RF54 | Visualizar logs de atividade | (check) `GET /api/v1/admin/logs` |
| 19 | RF55 | Filtrar logs por utilizador, data e tipo de evento | (check) `GET /api/v1/admin/logs?utilizador_id=&tipo_evento=&data_inicio=&data_fim=` |
| 20 | RF50 | Bloquear e desbloquear utilizadores | (check) `PUT /api/v1/admin/utilizadores/{id}/bloquear` e `/desbloquear` |
| 21 | RF53 | Gerir permissões e papéis | (check) `GET/POST /api/v1/admin/papeis`, `GET/POST /api/v1/admin/permissoes`, `GET/PUT /api/v1/admin/papeis/{id}/permissoes` |
| 22 | RF56 | Dashboard com estatísticas | (check) `GET /api/v1/admin/dashboard` |
| 23 | RF57 | Estatísticas de utilizadores registados | (check) Incluído no `GET /api/v1/admin/dashboard` |
| 24 | RF58 | Estatísticas de uploads realizados | (check) Incluído no `GET /api/v1/admin/dashboard` |
| 25 | RF59 | Estatísticas de visualizações | (check) Incluído no `GET /api/v1/admin/dashboard` |
| 26 | RF60 | Estatísticas de downloads | (check) Incluído no `GET /api/v1/admin/dashboard` |
| 27 | RF61 | Estatísticas de gostos e não gostos | (check) Incluído no `GET /api/v1/admin/dashboard` |

## Prioridade Baixa — Extra

| Prio | Código | Descrição | Estado |
|------|--------|-----------|--------|
| 28 | RF22 | Descompressão de conteúdos para reprodução | `decrypt_curta` existe mas **sem endpoint público** |
| 29 | RF29 | Streaming adaptativo (HLS/DASH) | Apenas 1 variante fixa criada |
| 30 | RF07 | Histórico de conteúdos assistidos | **Sem endpoint** |
| 31 | RF24 | Transmissões em tempo real (live) | **Não implementado** |
| 32 | RF30 | Reprodução offline de conteúdos descarregados | **Não implementado** |
| 33 | RF38 | Visualizar conteúdos descarregados | **Não implementado** |
| 34 | RF39 | Remover conteúdos armazenados localmente | **Não implementado** |
