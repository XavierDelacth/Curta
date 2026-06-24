# Visão Geral do Projeto — CurtaStream

## Índice

1. [Arquitetura Geral](#1-arquitetura-geral)
2. [Autenticação e Autorização (Certificações)](#2-autenticação-e-autorização-certificações)
3. [Live Streaming (Browser → fMP4 HLS)](#3-live-streaming-browser--fmp4-hls)
4. [Catálogo de Curtas](#4-catálogo-de-curtas)
5. [Base de Dados](#5-base-de-dados)
6. [Estrutura de Ficheiros](#6-estrutura-de-ficheiros)

---

## 1. Arquitetura Geral

### Stack Tecnológica

| Camada | Tecnologia |
|--------|-----------|
| Backend | Python 3.12 + FastAPI |
| Frontend | React Native + Expo (Expo Router) |
| Base de Dados | PostgreSQL 16 + asyncpg |
| Streaming | HLS (fMP4 segments via HTTP) |
| Autenticação | JWT (HS256) + bcrypt |
| DRM/Encriptação | AES-256-CBC (ficheiros .curta) |

### Comunicação

```
[Browser/App] ──HTTP──> [FastAPI :8000] ──asyncpg──> [PostgreSQL :5432]
                    │
                    └──> [File System: uploads/]
```

- Frontend corre em `localhost:8081` (dev server Expo)
- Backend corre em `localhost:8000`
- API base URL: `http://localhost:8000/api/v1` (configurável via `EXPO_PUBLIC_API_URL`)
- Proxy CORS em `localhost:3000` (apenas para desenvolvimento sem override)

---

## 2. Autenticação e Autorização (Certificações)

### 2.1 Visão Geral do Fluxo

```
[Registo]                                         [Login]
   │                                                 │
   │ POST /auth/register                            │ POST /auth/login
   │ { nome, email, senha, role_id }                │ { email, senha }
   │                                                 │
   v                                                 v
   ┌─────────────────┐                  ┌──────────────────────┐
   │ Cria utilizador │                  │ Verifica credenciais │
   │ Hash password   │                  │ Verifica status      │
   │ Cria tokens JWT │                  │ Cria tokens JWT      │
   └────────┬────────┘                  └──────────┬───────────┘
            │                                      │
            └──────────────┬───────────────────────┘
                           │
                           v
              ┌────────────────────────┐
              │ Access Token (60min)   │
              │ Refresh Token (7dias)  │
              └───────────┬────────────┘
                          │
                          v
              ┌────────────────────────┐
              │ Cliente guarda tokens  │
              │ em secure-store        │
              │ (Keychain/Keystore)    │
              └────────────────────────┘
```

### 2.2 JWT — Estrutura dos Tokens

**Access Token** (expira em 60 minutos):
```json
{
  "sub": "uuid-do-utilizador",
  "role": "realizador",
  "exp": 1234567890,
  "type": "access"
}
```

**Refresh Token** (expira em 7 dias):
```json
{
  "sub": "uuid-do-utilizador",
  "role": "realizador",
  "exp": 1234567890,
  "type": "refresh"
}
```

### 2.3 Backend — Ficheiros e Funções

#### `app/core/security.py`

| Função | Descrição |
|--------|-----------|
| `hash_password(password)` | Gera hash bcrypt com 12 rounds |
| `verify_password(plain, hashed)` | Compara password com hash |
| `create_access_token(data)` | Cria JWT com `type: "access"`, expira em 60 min |
| `create_refresh_token(data)` | Cria JWT com `type: "refresh"`, expira em 7 dias |
| `decode_token(token)` | Valida e descodifica JWT; HTTP 401 se inválido |
| `get_current_user(credentials)` | FastAPI dependency — extrai Bearer token, valida, devolve `{ sub, role }` |
| `get_current_user_optional(request)` | Mesmo mas retorna `None` se sem token |
| `require_realizador(current_user)` | Verifica role = realizador/admin |
| `require_admin(current_user)` | Verifica role = admin |

#### `app/api/v1/routes/auth.py`

| Endpoint | Método | Função | Descrição |
|----------|--------|--------|-----------|
| `/auth/register` | POST | `register()` | Cria user, devolve tokens |
| `/auth/login` | POST | `login()` | Autentica, devolve tokens |
| `/auth/logout` | POST | `logout()` | Stateless (cliente descarta tokens) |
| `/auth/refresh` | POST | `refresh()` | Renova tokens a partir do refresh token |

**Registo — Fluxo detalhado:**
1. Valida email único (409 se duplicado)
2. Cria `User` com `hash_password(senha)`
3. `create_access_token({sub: user.id, role: role_name})`
4. `create_refresh_token({sub: user.id, role: role_name})`
5. Log do evento em `system_logs`
6. Retorna `{ access_token, refresh_token, token_type: "bearer" }`

**Login — Fluxo detalhado:**
1. Busca user por email
2. `verify_password(senha, user.password_hash)`
3. Verifica `user.status == "ativo"` (senão HTTP 403 "Conta bloqueada")
4. Log de tentativas falhadas (máximo 5 por minuto)
5. Cria tokens (mesmo processo do registo)
6. Retorna tokens + dados do user

**Refresh — Fluxo detalhado:**
1. Descodifica refresh token, verifica `type == "refresh"`
2. Busca user por `sub`, verifica `status == "ativo"`
3. Emite novos access + refresh tokens
4. (Sem blacklist — token anterior ainda é válido até expirar)

#### `app/core/config.py` — Configuração de Segurança

```python
SECRET_KEY = "..."          # Chave HS256 (32+ bytes)
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60
REFRESH_TOKEN_EXPIRE_DAYS = 7
BCRYPT_ROUNDS = 12
```

### 2.4 Frontend — Ficheiros e Fluxo

#### Armazenamento de Tokens

| Ficheiro | Função |
|----------|--------|
| `services/token-keys.ts` | Constantes: `TOKEN_KEY`, `REFRESH_TOKEN_KEY`, `USER_KEY` |
| `services/secure-store.ts` | Wrapper: `expo-secure-store` (iOS/Android) → `localStorage` (web) |
| `services/http-client.ts` | Injecta `Authorization: Bearer <token>` em cada pedido |

#### Auth Store

**Ficheiro:** `store/auth-store.tsx`

**Contexto disponibilizado:**
```typescript
{
  user: UserOut | null,
  isAuthenticated: boolean,
  isLoading: boolean,
  role: string | null,
  login: (email, senha) => Promise<string | null>,  // retorna role
  register: (nome, email, senha, role_id) => Promise<void>,
  logout: () => Promise<void>,
  updateUser: (updated) => Promise<void>,
}
```

**Restauro de sessão ao iniciar:**
1. `readStoredSession()` lê access_token + user do secure store
2. `parseRoleFromToken()` descodifica payload JWT (base64) → extrai `role`
3. Regista handlers `onUnauthorized` e `onRefreshFailed` (limpam sessão)

#### Proteção de Rotas

| Componente | Ficheiro | Função |
|------------|----------|--------|
| `AuthGuard` | `components/auth-guard.tsx` | Se não autenticado → mostra login prompt |
| `RoleGuard` | `components/role-guard.tsx` | Se role não permitida → mostra "Acesso Negado" |
| `useHasRole(allowedRoles)` | `components/role-guard.tsx` | Hook que verifica se user tem determinada role |
| `useIsAdmin()` | `components/role-guard.tsx` | `useHasRole(['administrador'])` |

#### Ecrãs de Autenticação

| Ecrã | Ficheiro |
|------|----------|
| Welcome | `(auth)/index.tsx` |
| Login | `(auth)/login.tsx` |
| Registo | `(auth)/register.tsx` |
| Onboarding | `(auth)/onboarding.tsx` |
| Recuperar Password | `(auth)/forgot-password.tsx` |

**Layout de Auth** (`(auth)/_layout.tsx`):
- Se `isAuthenticated` → `<Redirect href="/(tabs)" />` (users autenticados nunca veem login)
- Primeira vez → onboarding; senão → welcome screen

### 2.5 Modelos de Roles e Permissões

**Roles pré-definidas** (criadas em `main.py:seed_roles()`):

| Role | Descrição |
|------|-----------|
| `espectador` | Pode ver e pesquisar conteúdo |
| `realizador` | Pode criar e gerir curtas próprias + fazer lives |
| `admin` / `administrador` | Acesso total ao sistema |

**Modelo** (`models/role.py`):
```python
class Role(Base):
    id: UUID
    nome: str                     # "espectador" | "realizador" | "admin"
    descricao: str | None

class Permission(Base):
    id: UUID
    nome: str
    descricao: str | None

class RolePermission(Base):
    role_id: UUID → FK roles.id
    permission_id: UUID → FK permissions.id
```

**Verificação de permissão nas rotas:**
```
get_current_user → payload { sub, role }
  ↓
require_realizador → role in ("realizador", "admin", "administrador")
  ↓
require_admin → role in ("admin", "administrador")
```

---

## 3. Live Streaming (Browser → fMP4 HLS)

### 3.1 Arquitetura

```
┌─────────────────┐         ┌──────────────────┐         ┌─────────────────┐
│   Broadcaster   │  HTTP   │     Backend      │  HLS    │     Viewer      │
│  (MediaRecorder)│────────>│  (FastAPI)       │────────>│  (hls.js)       │
│                 │  chunks │                  │  files  │                 │
│  getUserMedia() │  fMP4   │  push_browser_   │  .m3u8  │  MSE video      │
│  → MediaRecorder│         │  segment()       │  .mp4   │  element        │
│  → ondataavailable         │  _write_browser_ │  .m4s   │                 │
│     a cada 2s   │         │  playlist()      │         │                 │
└─────────────────┘         └──────────────────┘         └─────────────────┘
```

### 3.2 Fluxo Completo

**1. Iniciar Live:**
```
POST /live/iniciar
Body: { titulo, descricao, source: "browser" }
Auth: Bearer token (realizador)
→ Cria LiveStream com status="ativa"
→ Retorna { id, hls_url, rtmp_url, source, mensagem }
```

**2. Broadcaster — Captura de Áudio/Vídeo:**
```
navigator.mediaDevices.getUserMedia({ video: true, audio: true })
  → mediaStreamRef.current = stream
  → new MediaRecorder(stream, {
      mimeType: 'video/mp4;codecs=avc1.64001F,mp4a.40.2'
      // fallback: 'video/webm;codecs=vp8,opus'
    })
  → mediaRecorder.start(2000)  // timeslice = 2s
  → mediaRecorder.ondataavailable = (event) => {
      pushChunk(liveId, event.data)
    }
```

**3. Backend — Processamento de Chunks:**
```
push-chunk (raw binary body)
  → push_browser_segment(live_id, data)

  Primeiro chunk:
    1. _find_moof_offset(data) → procura box "moof"
    2. data[:moof_offset] → guarda como init.mp4 (ftyp + moov)
    3. data[moof_offset:] → guarda como seg_0.m4s (moof + mdat)
    4. has_init = true

  Chunks seguintes:
    1. data completo → guarda como seg_N.m4s
    2. segments++

  Após cada chunk:
    _write_browser_playlist(live_id)
      → playlist.m3u8 com #EXT-X-MAP:URI="init.mp4"
      → master.m3u8 com referência a playlist.m3u8
```

**4. Servir HLS:**
```
FastAPI StaticFiles montado em /live-hls
  → mapeia para uploads/live-hls/{live_id}/

Player URL: http://localhost:8000/live-hls/{id}/master.m3u8
```

**5. Viewer — Reprodução:**
```
Web (hls.js):
  → new Hls({ liveSyncDurationCount: 2 })
  → hls.attachMedia(videoElement)
  → hls.loadSource(hlsUrl)
  → hls.on(MANIFEST_PARSED, () => video.play())

Mobile (expo-av):
  → <Video source={{ uri: hlsUrl }} shouldPlay />
```

**6. Terminar Live:**
```
POST /live/{id}/finish-push
  → finish_browser_hls(id)
  → end_browser_playlist(id) → append #EXT-X-ENDLIST

POST /live/{id}/terminar
  → finish_browser_hls(id)
  → live.status = "terminada"
  → cleanup_hls_files(id)  → rm -rf uploads/live-hls/{id}/
  → db.delete(live)
```

### 3.3 Formato HLS Gerado

**playlist.m3u8:**
```m3u8
#EXTM3U
#EXT-X-TARGETDURATION:4
#EXT-X-VERSION:7
#EXT-X-MEDIA-SEQUENCE:0
#EXT-X-PLAYLIST-TYPE:EVENT
#EXT-X-MAP:URI="init.mp4"
#EXTINF:2.000,
seg_0.m4s
#EXTINF:2.000,
seg_1.m4s
```

**master.m3u8:**
```m3u8
#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=2000000,RESOLUTION=1280x720
playlist.m3u8
```

### 3.4 Delay

- Cada chunk = 2s de vídeo (MediaRecorder timeslice)
- hls.js configurado com `liveSyncDurationCount: 2` (espera 2 segmentos = ~4s)
- Delay total aproximado: **4-6 segundos**

### 3.5 Ficheiros Chave

| Ficheiro | Descrição |
|----------|-----------|
| `backend/app/services/live_service.py` | Toda a lógica fMP4 HLS |
| `backend/app/api/v1/routes/live.py` | Endpoints REST |
| `backend/app/models/live.py` | Modelo LiveStream |
| `frontend/.../live/index.tsx` | Formulário de criar live |
| `frontend/.../live/stream/[id].tsx` | Broadcaster (camera + MediaRecorder) |
| `frontend/.../live/player/[id].tsx` | Viewer (hls.js / expo-av) |
| `frontend/.../services/live-service.ts` | Cliente HTTP para API de live |

---

## 4. Catálogo de Curtas

### 4.1 Modelo de Dados

```python
class Curta(Base):
    id: UUID
    titulo: str                     # Título do curta
    descricao: str                  # Descrição
    autor_id: UUID → FK users.id    # Criador do conteúdo
    categoria_id: UUID → FK categorias.id
    capa_path: str | None           # URL da thumbnail
    status: str                     # "a_processar" | "disponivel" | "erro"
    visualizacoes: int              # Contador de views
    curtidas: int                   # Contador de likes
    duracao: int | None             # Duração em segundos
    criado_em: datetime
    publicado_em: datetime | None
    atualizado_em: datetime | None
    eliminado_em: datetime | None   # Soft delete
```

### 4.2 Upload e Processamento

```
Upload vídeo original
  → Guarda em uploads/originals/{id}.mp4
  → FFmpeg transcoding (compressão)
  → Guarda em uploads/compressed/{id}.mp4
  → Extrai thumbnail
  → Guarda em uploads/thumbnails/{id}.jpg
  → Encriptação AES-256-CBC (ficheiro .curta)
  → Guarda em uploads/curta/{id}.curta
  → status = "disponivel"
```

### 4.3 Streaming (HLS Adaptativo)

Para cada curta com `status == "disponivel"`, o FFmpeg gera:

- `master.m3u8` — Playlist mestre
- `240p/playlist.m3u8` — 426×240, 400kbps
- `480p/playlist.m3u8` — 854×480, 800kbps
- `720p/playlist.m3u8` — 1280×720, 2800kbps
- `1080p/playlist.m3u8` — 1920×1080, 5000kbps

### 4.4 Endpoints do Catálogo

| Endpoint | Descrição |
|----------|-----------|
| `GET /catalog/feed` | Feed principal (destaques + populares) |
| `GET /catalog?categoria=&sort=&page=` | Lista com filtros |
| `GET /catalog/categories` | Lista de categorias |
| `GET /catalog/{id}` | Detalhes de um curta |
| `GET /catalog/{id}/stream` | URLs HLS para reprodução |
| `GET /catalog/download/{id}` | Download .curta encriptado |

---

## 5. Base de Dados

### 5.1 Schema Principal

```
users
  ├── id (UUID, PK)
  ├── nome (String 120)
  ├── email (String 255, unique)
  ├── password_hash (String 255)
  ├── role_id (UUID, FK → roles.id)
  ├── status (String 20)  "ativo" | "bloqueado"
  └── criado_em (DateTime)

roles
  ├── id (UUID, PK)
  ├── nome (String 50)  "espectador" | "realizador" | "admin"
  └── descricao (Text)

live_streams
  ├── id (UUID, PK)
  ├── criador_id (UUID, FK → users.id)
  ├── titulo (String 200)
  ├── descricao (Text)
  ├── status (String 20)  "ativa" | "terminada"
  ├── rtmp_url (String 500)
  ├── hls_url (String 500)
  ├── iniciado_em (DateTime)
  └── terminado_em (DateTime, nullable)

curtas_metragens
  ├── id (UUID, PK)
  ├── titulo (String 200)
  ├── descricao (Text)
  ├── autor_id (UUID, FK → users.id)
  ├── categoria_id (UUID, FK → categorias.id)
  ├── status (String 30)
  ├── visualizacoes (Integer)
  ├── curtidas (Integer)
  ├── duracao (Integer, nullable)
  ├── capa_path (String 500, nullable)
  ├── criado_em (DateTime)
  ├── publicado_em (DateTime, nullable)
  ├── atualizado_em (DateTime, nullable)
  └── eliminado_em (DateTime, nullable)

categorias
  ├── id (UUID, PK)
  ├── nome (String 100)
  └── descricao (Text)

avaliacoes
  ├── id (UUID, PK)
  ├── utilizador_id (UUID, FK → users.id)
  ├── curta_id (UUID, FK → curtas_metragens.id)
  ├── pontuacao (Integer)  1-5
  └── criado_em (DateTime)

comentarios
  ├── id (UUID, PK)
  ├── utilizador_id (UUID, FK → users.id)
  ├── curta_id (UUID, FK → curtas_metragens.id)
  ├── conteudo (Text)
  └── criado_em (DateTime)

favoritos
  ├── id (UUID, PK)
  ├── utilizador_id (UUID, FK → users.id)
  ├── curta_id (UUID, FK → curtas_metragens.id)
  └── criado_em (DateTime)

system_logs
  ├── id (UUID, PK)
  ├── tipo_evento (String 100)
  ├── descricao (Text)
  ├── utilizador_id (UUID, nullable)
  └── criado_em (DateTime)
```

### 5.2 Migrações (Alembic)

As migrações estão em `alembic/versions/`. Para aplicar:

```bash
alembic upgrade head
```

---

## 6. Estrutura de Ficheiros

### Backend (`curta_backend/`)

```
curta_backend/
├── main.py                          # Ponto de entrada FastAPI
├── alembic.ini                      # Config Alembic
├── alembic/
│   ├── env.py                       # Environment Alembic
│   └── versions/                    # Migrações
├── app/
│   ├── api/
│   │   └── v1/
│   │       └── routes/
│   │           ├── __init__.py
│   │           ├── auth.py          # Login, registo, refresh
│   │           ├── users.py         # Perfil de utilizador
│   │           ├── admin.py         # Admin dashboard
│   │           ├── live.py          # Live streaming endpoints
│   │           ├── catalog.py       # Catálogo de curtas
│   │           ├── avaliacoes.py    # Avaliações
│   │           ├── comentarios.py   # Comentários
│   │           ├── favoritos.py     # Favoritos
│   │           ├── download.py      # Download encriptado
│   │           └── system.py        # System logs
│   ├── core/
│   │   ├── config.py                # Definições (env)
│   │   ├── security.py              # JWT, bcrypt, auth deps
│   │   └── logging.py               # Logging
│   ├── db/
│   │   └── database.py              # Engine + sessão async
│   ├── models/
│   │   ├── base.py                  # Base declarativa + utcnow
│   │   ├── user.py                  # User model
│   │   ├── role.py                  # Role, Permission models
│   │   ├── live.py                  # LiveStream model
│   │   ├── curta.py                 # Curta model
│   │   ├── categoria.py             # Categoria model
│   │   ├── interacao.py             # Avaliacao, Comentario, Favorito
│   │   └── system_log.py            # SystemLog model
│   ├── schemas/
│   │   └── schemas.py               # Pydantic schemas
│   └── services/
│       ├── live_service.py          # Lógica fMP4 HLS
│       ├── curta_service.py         # Processamento de curtas
│       └── media_service.py         # FFmpeg transcoding
├── uploads/
│   ├── originals/                   # Vídeos originais
│   ├── compressed/                  # Vídeos comprimidos
│   ├── thumbnails/                  # Thumbnails
│   ├── curta/                       # Ficheiros .curta encriptados
│   └── live-hls/                    # Segmentos HLS de lives
└── visao-geral.md                   # Este ficheiro
```

### Frontend (`curta_frontend/Curta_Frontend/`)

```
Curta_Frontend/
├── app.json                         # Config Expo
├── package.json
├── .env                             # EXPO_PUBLIC_API_URL
├── proxy.mjs                        # CORS proxy dev
├── src/
│   ├── app/                         # Expo Router (file-based)
│   │   ├── _layout.tsx              # Root layout
│   │   ├── (auth)/                  # Ecrãs de autenticação
│   │   │   ├── _layout.tsx          # Stack navigator auth
│   │   │   ├── index.tsx            # Welcome
│   │   │   ├── login.tsx            # Login
│   │   │   ├── register.tsx         # Registo
│   │   │   ├── onboarding.tsx       # Onboarding
│   │   │   └── forgot-password.tsx  # Recuperar password
│   │   ├── (tabs)/                  # Ecrãs principais (tab navigator)
│   │   │   ├── _layout.tsx          # Tab navigator
│   │   │   ├── index.tsx            # Home (destaques, populares, lives)
│   │   │   ├── search.tsx           # Pesquisa
│   │   │   ├── upload.tsx           # Upload de curta
│   │   │   ├── profile.tsx          # Perfil
│   │   │   └── settings.tsx         # Definições
│   │   ├── live/
│   │   │   ├── index.tsx            # Formulário de criar live
│   │   │   ├── stream/[id].tsx      # Broadcaster de live
│   │   │   └── player/[id].tsx      # Viewer de live
│   │   ├── film/
│   │   │   ├── [id].tsx             # Detalhes do curta
│   │   │   ├── player/[id].tsx      # Player de vídeo
│   │   │   └── download/[id].tsx    # Download .curta
│   │   └── (admin)/                 # Painel de administração
│   │       ├── _layout.tsx          # Role guard
│   │       └── ...
│   ├── components/                  # Componentes reutilizáveis
│   │   ├── auth-guard.tsx           # Protege UI se não autenticado
│   │   ├── role-guard.tsx           # Protege UI por role
│   │   └── ui/                      # Componentes base
│   ├── services/                    # API clients
│   │   ├── http-client.ts           # HTTP com Bearer token
│   │   ├── auth-service.ts          # Auth API calls
│   │   ├── live-service.ts          # Live API calls
│   │   ├── catalog-service.ts       # Catálogo API calls
│   │   ├── secure-store.ts          # Wrapper secure storage
│   │   └── token-keys.ts            # Storage key constants
│   ├── store/                       # Estado global
│   │   └── auth-store.tsx           # Auth context + state
│   ├── hooks/                       # Custom hooks
│   │   └── use-theme.ts             # Tema dinâmico
│   ├── types/                       # TypeScript interfaces
│   │   └── index.ts                 # Todos os tipos
│   ├── constants/                   # Constantes de estilo
│   │   └── theme.ts                 # Cores, spacing, fonts
│   └── utils/                       # Utilitários
```

---

## Problemas Conhecidos

1. **Lives stale**: Se o broadcaster fechar o browser sem clicar "Terminar", a live fica com `status="ativa"` na BD permanentemente (sem auto-terminação por timeout)
2. **Delay mínimo ~4s**: Causado pelos chunks de 2s + `liveSyncDurationCount: 2` no hls.js. Reduzir para 1s chunks aumenta risco de chunks corrompidos
3. **Sem adaptive bitrate nas lives**: Apenas 720p constante (sem variantes de resolução)
4. **Sem HTTPS**: Tudo em HTTP local — `getUserMedia` pode ser bloqueado em certos contextos
5. **Alembic multiple heads**: Duas heads de migração não resolvidas (`717e3cae0857` e `d4e5f6a7b8c9`)

---

## Histórico de Sessão — 24 Jun 2026

### O que foi feito

#### 1. Botão de Voltar na Página de Stream
- **Ficheiro**: `frontend/.../live/stream/[id].tsx`
- Adicionado `Pressable` com `AppIcon name="back"` no canto superior esquerdo da tela de pré-transmissão
- `router.back()` ao clicar
- **Estado**: ✅ Mantido (funcional)

#### 2. Secção "Lives Agora" na Home
- **Ficheiro**: `frontend/.../app/(tabs)/index.tsx`
- Adicionado `FlatList` horizontal com cards de lives ativas
- `liveService.listarAtivas()` chamado no `loadInitial` (junto com feed, categorias, filmes)
- Cada card mostra ícone "live", badge "AO VIVO", título e nome do criador
- Navega para `/live/player/{id}` ao clicar
- **Estado**: ✅ Mantido (funcional)

#### 3. Tipos Live Adicionados ao Frontend
- **Ficheiro**: `frontend/.../types/index.ts`
- Adicionados: `LiveOut`, `LiveCreateRequest`, `LiveIniciarResponse`, `LiveDetail`
- **Estado**: ✅ Mantido

#### 4. Correção do Formulário de Live
- **Ficheiro**: `frontend/.../live/index.tsx`
- Substituído `// TODO` por `liveService.iniciar()` real
- Navega para `/live/stream/{result.id}` após criação
- **Estado**: ✅ Mantido (funcional)

#### 5. Redução de Delay (testado e revertido)
- **Ficheiros**: `stream/[id].tsx` (CHUNK_INTERVAL_MS 2000→1000), `live_service.py` (TARGETDURATION 4→2, EXTINF 2.000→1.000), `player/[id].tsx` (hls.js config)
- Tentativa falhou — "fica a carregar a live e não apresenta"
- **Resolução**: Revertido TUDO excepto `liveSyncDurationCount: 2` no hls.js (que estava funcional)
- **Estado atual**: Apenas `liveSyncDurationCount: 2` mantido (delay reduzido de ~6s para ~4s)

#### 6. Auto-Terminação de Lives Stale (revertido)
- **Ficheiros**: `live.py` (modelo + rotas), migração alembic
- Adicionado `ultimo_chunk_em` à BD + auto-terminação no `listar_lives_ativas`
- **Resolução**: Revertido completamente (modelo, rotas, migration eliminada, coluna removida da BD)
- **Estado**: ❌ Removido (não implementado)

#### 7. UseFocusEffect na Home (revertido)
- **Ficheiro**: `frontend/.../app/(tabs)/index.tsx`
- Adicionado `useFocusEffect` para re-fetch das lives ao focar o tab
- **Resolução**: Revertido com `git restore`
- **Estado**: ❌ Removido

#### 8. Git Restore Acidental
- `git restore` em `src/app/(tabs)/index.tsx`, `src/app/live/index.tsx`, `src/types/index.ts`
- Perdeu alterações não commitadas de sessões anteriores (lives types, live form logic)
- **Resolução**: Reconstruído manualmente
- **Estado**: ✅ Recuperado

### Ficheiros Modificados (estado final)

| Ficheiro | Alteração |
|----------|-----------|
| `backend/app/models/live.py` | Nenhuma (revertido ao original) |
| `backend/app/api/v1/routes/live.py` | Nenhuma (revertido ao original) |
| `backend/app/services/live_service.py` | Nenhuma (revertido ao original) |
| `backend/alembic/versions/e5f6a7b8c9d0_*.py` | ❌ Eliminado |
| `backend/visao-geral` | ✅ Ficheiro de contexto |
| `backend/visao-geral.md` | ✅ Este documento |
| `frontend/.../app/(tabs)/index.tsx` | ✅ Secção "Lives Agora" adicionada |
| `frontend/.../app/live/index.tsx` | ✅ Lógica de criar live restaurada |
| `frontend/.../app/live/stream/[id].tsx` | ✅ Botão de voltar adicionado |
| `frontend/.../app/live/player/[id].tsx` | ✅ `liveSyncDurationCount: 2` configurado |
| `frontend/.../types/index.ts` | ✅ Tipos Live adicionados |

### Estado da BD
- Coluna `ultimo_chunk_em` foi adicionada pela migração e depois removida manualmente
- `alembic_version` aponta para `717e3cae0857` (multiple heads persistente)
- Sem alterações ao schema atual
