# Visão Geral — CurtaStream Backend

## Stack
- **Runtime:** Python 3.12 + FastAPI + Uvicorn
- **DB:** PostgreSQL 16 (Neon cloud) via asyncpg + SQLAlchemy (async)
- **Auth:** JWT (access + refresh), `get_current_user` / `require_realizador`
- **Streaming:** MediaMTX v1.11.3 (RTMP + WHIP/WebRTC → HLS) + Browser Legacy (MediaRecorder → fMP4 → HLS)
- **Proxy CORS:** Node.js (porta 3000) → Backend (porta 8000) — **não usado atualmente** (frontend aponta direto para :8000 via `.env`)
- **MediaMTX:** Subprocesso gerido pelo `lifespan` do FastAPI, binário em `mediamtx/bin/mediamtx.exe`, config em `mediamtx/mediamtx.yml`

## Live Stream — Modelo (`app/models/live.py`)

| Campo | Tipo | Notas |
|-------|------|-------|
| `id` | UUID PK | |
| `criador_id` | UUID FK → users | |
| `titulo` | String(200) | |
| `descricao` | Text | |
| `status` | String(20) | `ativa` \| `pausada` \| `terminada` |
| `rtmp_url` | String(500) | Ex: `rtmp://localhost:1935/live/{id}` |
| `hls_url` | String(500) | Ex: `/live-hls/{id}/master.m3u8` |
| `iniciado_em` | DateTime (naive) | |
| `terminado_em` | DateTime (naive) | nullable |
| `ultimo_chunk_em` | DateTime (naive) | nullable, para auto-terminação |

## API — Live Endpoints (`app/api/v1/routes/live.py`)

### Listar / Obter
| Método | Rota | Autenticação | Descrição |
|--------|------|-------------|-----------|
| GET | `/` | — | Lista lives `ativa` |
| GET | `/{live_id}` | — | Detalhes de qualquer live |

### CRUD
| Método | Rota | Auth | Descrição |
|--------|------|------|-----------|
| POST | `/iniciar` | realizador | Cria live; `source` pode ser `"whip"`, `"browser"` ou `"rtmp"` |
| POST | `/{live_id}/whip` | criador | Proxy WHIP: reencaminha SDP offer do browser para MediaMTX |
| DELETE | `/{live_id}/whip` | criador/admin | Termina sessão WHIP no MediaMTX |
| POST | `/{live_id}/push-chunk` | criador | **DEPRECATED** — Recebe chunk fMP4 do browser, gera HLS manualmente |
| POST | `/{live_id}/finish-push` | criador | **DEPRECATED** — Assinala fim de chunks |
| POST | `/{live_id}/pausar` | criador/admin | `status = "pausada"` |
| POST | `/{live_id}/retomar` | criador/admin | `status = "ativa"` |
| POST | `/{live_id}/terminar` | criador/admin | `status = "terminada"`, cleanup após 60s |

### SSE / Viewers
| Método | Rota | Auth | Descrição |
|--------|------|------|-----------|
| GET | `/{live_id}/events` | — | SSE: eventos `live_started`, `live_ended`, `live_paused`, `live_resumed`, `viewer_update` |
| GET | `/{live_id}/viewers` | — | Contagem atual de viewers (`_live_viewers[live_id]`) |

## MediaMTX — Integração

### Configuração (`mediamtx/mediamtx.yml`)
- RTMP em `:1935` (para OBS/mobile)
- HLS em `:8888` (LL-HLS: partDuration 200ms, hlsVariant lowLatency)
- WebRTC em `:8889` (WHIP ingest + WHEP playback)
- API em `:9997`
- Paths dinâmicos via `all: source: publisher` (WHIP cria `live/{id}` automaticamente)

### Inicialização (`main.py:_start_mediamtx()`)
- Procura binário em `mediamtx/bin/mediamtx.exe`
- Passa `mediamtx/mediamtx.yml` como argumento posicional
- Se o config não existir, MediaMTX usa config vazia → **paths não funcionam**

### WHIP Flow (Browser → MediaMTX → HLS)
1. Browser cria `RTCPeerConnection` + SDP offer
2. Frontend faz `POST /api/v1/live/{id}/whip` com `Content-Type: application/sdp`
3. Backend reencaminha SDP para `http://localhost:8889/live/{id}/whip`
4. MediaMTX cria sessão WHIP, devolve SDP answer (HTTP 201)
5. Backend retorna SDP answer para o browser
6. Browser faz `setRemoteDescription` → ICE negotiation
7. MediaMTX gera HLS em `uploads/live-hls/{id}/` → servido via StaticFiles em `/live-hls/{id}/`

### Flag `# DEPRECATED` no código `live_service.py`
As funções `push_browser_segment()`, `finish_browser_hls()`, `_write_browser_playlist()`, `_try_atomic_write()` estão marcadas como **DEPRECATED**. WHIP é o método recomendado.

## Browser HLS — Lógica Legacy (`app/services/live_service.py` — DEPRECATED)

### Input
- MediaRecorder envia chunks fMP4 via `POST /{live_id}/push-chunk`
- Cada chunk é processado por `push_browser_segment()`

### Buffer de init
- Primeiros chunks podem ser minúsculos (36 B, 1223 B)
- `_browser_hls[live_id]['init_buffer']` acumula chunks até encontrar `moof`
- Quando `moof` é encontrado: `init.mp4` = tudo antes do `moof` (ftyp + moov), `seg_N.m4s` = `moof` em diante

### Escrita de Playlist
- `_write_browser_playlist()` chamado após cada chunk
- `_try_atomic_write()`: tenta tmp + replace, fallback para escrita direta se `PermissionError`

### Thread Safety (atualizado)
- `_browser_locks`: `asyncio.Lock` por `live_id` (migrado de `threading.Lock`)
- `push_browser_segment` e `finish_browser_hls` são `async`

## SSE — Eventos em Tempo Real

### Backend
- `broadcast_live_event(live_id, event_type, data)`: envia SSE para todos os listeners dessa live
- `_live_sse_listeners`: `dict[str, list[asyncio.Queue]]` mapeia live_id → filas SSE
- Eventos: `live_started`, `live_ended`, `live_paused`, `live_resumed`, `viewer_update`
- Chamadas a `broadcast_live_event()` nos endpoints `terminar`, `pausar`, `retomar`

### Frontend
- Player (`/live/player/[id].tsx`) usa `EventSource` em vez de polling
- URL: `${BASE_URL}/live/${live_id}/events`
- Recebe `live_ended` → mostra "Live terminada"; `viewer_update` → atualiza contador

## Viewers
- `_live_viewers: dict[str, int]` em `live_service.py`
- Incrementado ao abrir player, decrementado ao fechar
- `/api/v1/live/{id}/viewers` devolve contagem atual

## Problemas Conhecidos / Resolvidos

### Resolvidos (nesta sessão)
1. **MediaMTX não encontra config**: `mediamtx.yml` estava em `mediamtx/` mas MediaMTX procurava na raiz → `main.py` passou a passar o caminho como argumento
2. **Campos `cors: yes` e `corsAllowOrigin` inválidos**: versão v1.11.3 não suporta estes campos (CORS é configurado por protocolo: `hlsAllowOrigin`, `webrtcAllowOrigin`)
3. **`webrtcICEHostNAT1To1IPs` deprecated**: substituído por `webrtcAdditionalHosts` + adicionado `webrtcICETCP: yes` + STUN servers
4. **Path `live/{id}` não permitido no MediaMTX**: config só tinha `live:` literal → adicionado `all: source: publisher` para permitir paths dinâmicos
5. **Frontend não passava `source` (whip/browser) da index para stream page**: `router.replace` só passava `id`; stream page hardcoded a `'whip'`

### Por resolver
1. **WHIP recebe `201 Created` mas WebRTC/ICE não estabelece**: MediaMTX aceita o SDP, browser recebe answer, mas a conexão real (ICE/DTLS) falha — DELETE devolve 404 (sessão já morta), nenhum HLS gerado. Possíveis causas:
   - Deprecated `webrtcICEHostNAT1To1IPs` pode não estar a funcionar (trocado para `webrtcAdditionalHosts` mas ainda não testado)
   - Browser e MediaMTX na mesma máquina com problemas de loopback/candidatos ICE
   - Porta ICE/UDP 8189 pode ter firewall
2. **`test_stream_com_range_retorna_206` falha** (pré-existente, retorna 200 em vez de 206)
3. **`erro.txt` com console do utilizador**: `GET /live-hls/{id}/master.m3u8 404` quando HLS não foi gerado

## MediaMTX Config Paths

- Config principal: `curta_backend/mediamtx/mediamtx.yml`
- Config em `mediamtx/bin/mediamtx.yml` (apenas se executado manualmente dessa pasta)
- `main.py` agora passa explicitamente `mediamtx/mediamtx.yml` como argumento

## Auto-terminação (`auto_terminate_stale_lives`)
- Loop a cada 30s (iniciado no `lifespan` do FastAPI)
- Termina lives `ativa` sem chunks há > 3 min
- `ultimo_chunk_em` é atualizado a cada `push-chunk`
- Fallback para `iniciado_em` se `ultimo_chunk_em` for NULL
- Ignora lives `pausada`

## Cleanup (`_schedule_cleanup`)
- Após `terminar_live`, cleanup é **agendado 60s depois**
- Usa `threading.Timer` (não bloqueia a response)

## Migrations Alembic
| Ficheiro | Descrição |
|----------|-----------|
| `922833646689_initial.py` | Tabelas iniciais (users, curtas, etc) |
| `717e3cae0857_add_erro_and_a_processar_to_status_check.py` | Status "erro" + "a_processar" |
| `d4e5f6a7b8c9_add_live_streams_table.py` | Cria `live_streams` |
| `e5f6a7b8c9d0_add_ultimo_chunk_em_to_live_streams.py` | Coluna `ultimo_chunk_em` |

## Ficheiros Modificados (nesta sessão)

### Backend
- `main.py`: `_start_mediamtx()` passa config path como argumento
- `mediamtx/mediamtx.yml`: `webrtcAdditionalHosts`, `webrtcICETCP`, STUN, `all` path, removido `cors`/`corsAllowOrigin`
- `mediamtx/bin/mediamtx.yml`: mesmas correções
- `app/api/v1/routes/live.py`: WHIP endpoints, SSE, viewers, broadcast
- `app/services/live_service.py`: Async locks, SSE broadcast, viewers, deprecation markers
- `requirements.txt`: Added `httpx`, `sse-starlette>=1.0,<2.0`

### Frontend
- `src/app/live/index.tsx`: `router.replace` passa `?source=` no URL
- `src/app/live/stream/[id].tsx`: Lê `source` dos params, `sourceRef` usa o valor recebido
- `src/app/live/player/[id].tsx`: SSE com `EventSource` em vez de polling
- `src/services/live-service.ts`: `pushChunkWithRetry()` com exponential backoff

## Config Frontend
- `.env`: `EXPO_PUBLIC_API_URL=http://localhost:8000/api/v1` (direto, sem proxy CORS)
