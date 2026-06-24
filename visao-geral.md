# Visão Geral — CurtaStream

## Stack
- **Runtime:** Python 3.12 + FastAPI + Uvicorn
- **DB:** PostgreSQL 16 (Neon cloud) via asyncpg + SQLAlchemy async
- **Auth:** JWT (access + refresh), `get_current_user` / `require_realizador`
- **Frontend:** React Native / Expo (web bundle `entry.bundle`)
- **Streaming:** MediaMTX v1.11.3 (RTMP + WHIP/WebRTC → HLS) + Browser Legacy (MediaRecorder → fMP4 → HLS)
- **MediaMTX:** Subprocesso gerido pelo `lifespan` do FastAPI, binário em `mediamtx/bin/mediamtx.exe`, config em `mediamtx/mediamtx.yml`

## API — Curta Endpoints (`app/api/v1/routes/curtas.py`)

| Método | Rota | Auth | Descrição |
|--------|------|------|-----------|
| GET | `/` | — | Lista curtas com filtros (categoria, título, tag, data) |
| POST | `/` | realizador | Cria curta em estado `rascunho` |
| GET | `/{id}` | — | Detalhes de uma curta |
| PUT | `/{id}` | autor/admin | Atualiza campos da curta |
| DELETE | `/{id}` | autor/admin | Elimina curta |
| GET | `/{id}/status` | — | Estado de processamento (`rascunho`, `a_processar`, `publicado`, `erro`) |
| POST | `/{id}/upload` | realizador | Upload de vídeo → `202 Accepted` + pipeline em background |

### Pipeline de Upload (Background)

```mermaid
sequenceDiagram
    Frontend->>Backend: POST /curtas/{id}/upload
    Backend-->>Frontend: 202 {id, status: "a_processar"}
    Frontend->>Backend: GET /curtas/{id}/status (poll a cada 2s)
    
    Note over Backend: Background task:
    Note over Backend: 1. get_video_info
    Note over Backend: 2. compress_video (stream copy)
    Note over Backend: 3. generate_thumbnail
    Note over Backend: 4. encrypt_to_curta (.curta)
    Note over Backend: 5. generate_hls_variants (multi-res)
    Note over Backend: 6. Persistir na DB (sessão fresca)
    
    Backend-->>Frontend: status = "publicado"
    Frontend->>Backend: GET /curtas/{id}
    Backend-->>Frontend: CurtaOut completo
```

## API — Download Endpoints (`app/api/v1/routes/download.py`)

| Método | Rota | Auth | Descrição |
|--------|------|------|-----------|
| GET | `/` | user/admin | Lista downloads do utilizador |
| POST | `/{curta_id}` | user | Regista pedido de download |
| GET | `/{curta_id}` | user | Descarrega ficheiro (.curta ou MP4) |
| DELETE | `/{curta_id}` | user | Remove download (soft-delete) |

### Parâmetros GET /{curta_id}
- `desencriptar=false`: Se true, desencripta .curta e devolve MP4
- `anexo=false`: Se true, `Content-Disposition: attachment` (download nativo browser)

### Comportamento
- **Default** (`anexo=false`): `FileResponse` sem `Content-Disposition` + `media_type` custom (`application/x-cryptocurta` para .curta, `video/mp4` para MP4) — o Chrome não intercepta como download, `fetch()` consegue ler o blob
- **Com** `anexo=true`: `FileResponse` com `filename` → `Content-Disposition: attachment` → download nativo

## API — Streaming / Download / Encriptação

### Ficheiro .curta (encriptado)
- `app/services/encryption.py`: `encrypt_to_curta()` / `decrypt_curta()` — AES encripta/desencripta ficheiro
- Streaming desencripta on-the-fly (`app/services/streaming.py`)

### StaticFiles
| Mount | Diretório | Notas |
|-------|-----------|-------|
| `/api/v1/thumbnails` | `uploads/thumbnails/` | Compatível com prefixo API |
| `/thumbnails` | `uploads/thumbnails/` | Retrocompatibilidade |
| `/live-hls` | `uploads/live-hls/` | Streaming HLS de lives |

## Serviços (`app/services/`)

### `compression.py`
- `get_video_info(path)` — ffprobe: codec, resolução, duração
- `compress_video(input, output, codec)` — stream copy com `-movflags +faststart`
- `generate_thumbnail(input, output)` — ffmpeg thumbnail no frame 3s
- `encrypt_to_curta(input, output)` — AES encripta ficheiro
- `generate_hls_variants(input, hls_dir, input_height)` — ffmpeg multi-res (480p/720p/1080p)
- `criar_media_asset(db, ...)` + `criar_streaming_variante(db, ...)` — persistência

### `encryption.py`
- AES encriptação/desencriptação para .curta
- `decrypt_curta(curta_path)` → bytes MP4

### `files.py`
- `save_upload_file(upload_file, upload_dir)` → sanitiza filename (remove `&`, `,`, espaços, etc.)
- `build_output_path(base_dir, original_path, suffix)` → constrói path com UUID preservado

### `oauth2.py`
- `create_access_token(data)` + `create_refresh_token(data)`
- `verify_token(token, token_type)` — verifica JWT

## Live Stream (`app/services/live_service.py`)

Ver secção específica no final.

## Estrutura de Diretórios

```
curta_backend/
├── app/
│   ├── api/v1/routes/
│   │   ├── curtas.py          # CRUD + upload + status
│   │   ├── download.py        # Download endpoints
│   │   ├── streaming.py       # Streaming com desencriptação
│   │   └── live.py            # Live streaming endpoints
│   ├── services/
│   │   ├── compression.py     # Pipeline: compressão, thumbnail, HLS
│   │   ├── encryption.py      # AES encriptação/desencriptação
│   │   ├── files.py           # Upload, paths, sanitização
│   │   └── live_service.py    # Gestão de lives, WHIP, SSE
│   ├── models/
│   │   ├── curta.py           # CurtaMetragem com stream_url property
│   │   └── live.py            # LiveStream
│   ├── schemas/
│   │   └── schemas.py         # Pydantic: CurtaOut, CurtaStatusOut, etc.
│   └── db/
│       └── database.py        # Engine, session factory, get_db
├── uploads/                   # Ignorado pelo git
│   ├── originals/
│   ├── compressed/
│   ├── thumbnails/
│   ├── curta/                 # .curta encriptados
│   └── hls/                   # HLS segments multi-res
├── mediamtx/
│   ├── mediamtx.yml           # Config principal
│   └── bin/mediamtx.exe       # Binário
└── tests/
    ├── test_curtas.py
    ├── test_download.py
    └── test_streaming.py
```

## Contexto da Sessão Atual (2026-06-24)

### Problemas Resolvidos

#### 1. Download com `net::ERR_FAILED 200 (OK)`
- **Causa**: Chrome/Safari intercepta `Content-Type: application/octet-stream` como download nativo mesmo sem `Content-Disposition: attachment`, fazendo o `fetch()` falhar com `ERR_FAILED`
- **Solução**: 
  - `.curta` → `application/x-cryptocurta` (custom MIME que Chrome não intercepta)
  - `.mp4` → `video/mp4`
  - `anexo=true` → `Content-Disposition: attachment` (quando user quer download nativo)
  - Usar `FileResponse` em vez de `Response` (streaming, sem carregar ficheiro todo em memória)

#### 2. Conexão DB morre durante pipeline de background
- **Causa**: Pipeline segura sessão DB durante minutos de processamento de vídeo (compressão, thumbnail, HLS); Neon fecha conexões idle
- **Solução**: Separar sessão DB em 3 fases:
  1. **Fase 1**: sessão curta para carregar a curta → liberta
  2. **Processamento** (compressão, thumbnail, encriptação, HLS): **sem DB aberto**
  3. **Fase 3**: sessão **nova** para persistir resultado → liberta

#### 3. Filename com caracteres URL-inseguros
- **Causa**: Títulos como "YOU, ME & TUSCANY" causavam problemas de URL
- **Solução**: Sanitização com `re.sub(r'[^\w.-]', '_', ...)` em `app/utils/files.py`

#### 4. StaticFiles mount incompatível com prefixo API
- **Causa**: Frontend usa `EXPO_PUBLIC_API_URL=http://localhost:8000/api/v1` como base, mas StaticFiles montado em `/thumbnails`
- **Solução**: Montar também em `/api/v1/thumbnails` (mantendo `/thumbnails` retrocompatível)

### Estado dos Testes
- **67/68 passam** (1 falha conhecida: `test_stream_com_range_retorna_206` retorna 200 em vez de 206)

### Decisões Técnicas
- `pool_pre_ping=True` na engine SQLAlchemy (conexões testadas antes de usar)
- Sessão async com `async_sessionmaker` + `async with factory() as db:`
- Background task usa `get_session_factory()` diretamente (não `get_db()` do Depends)
- `db.flush()` em vez de `db.commit()` nas fases intermédias (evita StaleDataError)
- `rollback()` antes de set "erro" na exceção

### Próximos Passos (Frontend)
- Implementar polling de `GET /curtas/{id}/status` após upload (já feito no frontend)
- Mostrar "A processar vídeo…" durante pipeline
- Só navegar para página do filme quando `status === "publicado"`

## MediaMTX — Integração

### Configuração (`mediamtx/mediamtx.yml`)
- RTMP em `:1935` (para OBS/mobile)
- HLS em `:8888` (LL-HLS: partDuration 200ms, hlsVariant lowLatency)
- WebRTC em `:8889` (WHIP ingest + WHEP playback)
- API em `:9997`
- Paths dinâmicos via `all: source: publisher` (WHIP cria `live/{id}` automaticamente)

### WHIP Flow (Browser → MediaMTX → HLS)
1. Browser cria `RTCPeerConnection` + SDP offer
2. Frontend faz `POST /api/v1/live/{id}/whip` com `Content-Type: application/sdp`
3. Backend reencaminha SDP para `http://localhost:8889/live/{id}/whip`
4. MediaMTX cria sessão WHIP, devolve SDP answer (HTTP 201)
5. Backend retorna SDP answer para o browser
6. Browser faz `setRemoteDescription` → ICE negotiation
7. MediaMTX gera HLS em `uploads/live-hls/{id}/` → servido via StaticFiles em `/live-hls/{id}/`

### Problemas Conhecidos
1. **WHIP recebe `201 Created` mas WebRTC/ICE não estabelece**: conexão real falha — DELETE devolve 404 (sessão já morta), nenhum HLS gerado. Possíveis causas:
   - `webrtcAdditionalHosts` pode não estar a funcionar (não testado)
   - Browser e MediaMTX na mesma máquina com problemas de loopback/ICE
   - Porta ICE/UDP 8189 pode ter firewall
2. **`test_stream_com_range_retorna_206` falha** (pré-existente, retorna 200 em vez de 206)
