# CurtaStream — Visão Geral

## Objetivo
Plataforma de publicação e streaming de curtas-metragens com autenticação, certificados digitais X.509, processamento de vídeo com HLS, e fluxo de aprovação de permissões.

## Stack
- **Backend:** FastAPI (Python), SQLAlchemy asyncio, PostgreSQL (Neon), Alembic, OpenSSL
- **Frontend:** React Native (Expo), TypeScript
- **Storage:** Cloudflare R2 (vídeos, capas, HLS)
- **Streaming:** HLS (master playlist com variantes de resolução)

## Funcionalidades Principais

### Autenticação (auth.py)
- Registo, login, refresh token (JWT)
- Auto-emissão de certificado X.509 no registo (non-blocking — falha silenciosa)
- `certificate_serial` e `certificado` no payload do JWT

### Roles e Permissões
- **Roles:** `utilizador`, `realizador`, `administrador`
- `require_realizador` — verifica role + certificado ativo na BD (security.py:147)
- `require_admin` — apenas administradores
- Solicitação de permissão: `POST /users/me/solicitar-permissao` (cria registo pendente)
- Admin aprova/rejeita: `PUT /admin/aprovar`, `PUT /admin/rejeitar`
- Migração: `0012_solicitacoes_permissao`

### Certificados Digitais
- Emissão via OpenSSL (CA privada CurtaStream)
- **Endpoints:**
  - `POST /emitir` — emite certificado (logger: "A emitir certificado para...")
  - `GET /status` — estado do certificado
  - `GET /download` — download PFX
  - `POST /revogar` — revogar certificado
  - `GET /ca.crt` — download certificado raiz da CA
- Modelo: `UserCertificate` (serial_number, common_name, valid_until, revoked, cert_pem)
- Botão "Emitir Certificado" fica amarelo com "Pedido pendente" enquanto emite
- Botão "CA-CurtaStream.crt" descarrega o certificado raiz para confiar na cadeia

### Upload e Processamento de Vídeo
- **POST /curtas** — criar curta (rascunho)
- **POST /{id}/upload** — upload + processamento background (compressão, thumbnail, HLS, encriptação .curta)
- Pipeline: `compress_video` → `generate_hls_variants` → `generate_thumbnail` → `encrypt_to_curta`
- `calcular_hash_video` — SHA-256 do MP4 comprimido (antes de encriptar)
- `content_hash` e `certificate_serial` persistidos na curta (prova de não-repúdio)
- `GET /verificar-autoria/{curta_id}` — devolve hash + certificado
- Upload bloqueado sem role realizador + certificado ativo (403)

### Streaming (HLS)
- **GET /streaming/{curta_id}/master.m3u8** — master playlist
- **GET /streaming/{curta_id}/{variante}.m3u8** — variante playlist
- **GET /streaming/{curta_id}/segment/{segment}.ts** — segmentos
- Progresso: `PUT /{curta_id}/progress` (a cada 10s online, 5s offline)
- Histórico: `GET /historico` com percentagem, barra de progresso

### Offline
- `download-service.ts` — descarrega vídeo + capa para AsyncStorage/FileSystem
- Extensão `.curta` na web (não `.mp4`)
- Botão Offline só em mobile (`Platform.OS !== 'web'`)
- Botão Descarregar só em web (`Platform.OS === 'web'`)
- Badge verde "Offline" no player
- Restore de posição via `@offline_progress_{id}` no AsyncStorage
- `unregisterDownload` ao remover

### Admin
- `GET /admin/solicitacoes` — filtrar por estado
- `PUT /admin/aprovar` — promove user a realizador
- `PUT /admin/rejeitar` — com motivo opcional
- Logs de sistema para todas as ações

### Sistema de Logs
- `SystemLog` model (user_id, acao, detalhes, ip)
- `logs/` no `.gitignore` para evitar conflitos em pull

## Base de Dados (Neon PostgreSQL)
- Migrations em `alembic/versions/`
- Head atual: `0012_solicitacoes_permissao`
- Roles existentes: `utilizador` (UUID `30c70b7d-...`), `realizador` (UUID `8215515c-...`), `administrador` (UUID `4b078f71-...`)
- Tabela `solicitacoes_permissao` com estados: `pendente`, `aceite`, `rejeitado`

## Convenções Frontend
- `useTheme()` com paleta vermelho/branco (cores do projeto, não custom)
- `headerShown: false` no root layout — botões de voltar manuais ou Stack.Screen overrides
- Erros 403/401 extraem `detail` do response body

## Sincronização
- `docs/sync-backend.md` — guia de pull + reinício do servidor
- `docs/sync-frontend.md` — re-aplicação de alterações frontend após pull
