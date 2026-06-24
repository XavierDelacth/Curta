# Visão Geral — CurtaStream Backend

## Stack
- **Runtime:** Python 3.12 + FastAPI + Uvicorn
- **DB:** PostgreSQL 16 (Neon cloud) via asyncpg + SQLAlchemy (async)
- **Auth:** JWT (access + refresh), `get_current_user` / `require_realizador`
- **Streaming:** RTMP (FFmpeg) + Browser (MediaRecorder → fMP4 → HLS)

## Live Stream — Modelo (`app/models/live.py`)

| Campo | Tipo | Notas |
|-------|------|-------|
| `id` | UUID PK | |
| `criador_id` | UUID FK → users | |
| `titulo` | String(200) | |
| `descricao` | Text | |
| `status` | String(20) | `ativa` \| `pausada` \| `terminada` |
| `rtmp_url` | String(500) | |
| `hls_url` | String(500) | |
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
| POST | `/iniciar` | realizador | Cria live, inicia transcoding RTMP se `source != "browser"` |
| POST | `/{live_id}/push-chunk` | criador | Recebe chunk fMP4 do browser, atualiza HLS |
| POST | `/{live_id}/finish-push` | criador | Assinala fim de chunks, fecha browser HLS |
| POST | `/{live_id}/pausar` | criador/admin | `status = "pausada"`, para transcoding, **não apaga HLS** |
| POST | `/{live_id}/retomar` | criador/admin | `status = "ativa"`, permite chunks novamente |
| POST | `/{live_id}/terminar` | criador/admin | `status = "terminada"`, `db.delete()`, cleanup HLS após 60s |

## Browser HLS — Lógica (`app/services/live_service.py`)

### Input
- MediaRecorder envia chunks fMP4 via `POST /{live_id}/push-chunk`
- Cada chunk é processado por `push_browser_segment()`

### Buffer de init (corrigido)
- Primeiros chunks podem ser minúsculos (36 B, 1223 B) — MediaRecorder envia antes do init segment completo
- `_browser_hls[live_id]['init_buffer']` acumula chunks até encontrar um `moof` box
- Quando `moof` é encontrado: `init.mp4` = tudo antes do `moof` (ftyp + moov), `seg_N.m4s` = `moof` em diante
- Garante `init.mp4` válido (contém ftyp + moov completos)

### Escrita de Playlist
- `_write_browser_playlist()` chamado após cada chunk
- `_try_atomic_write()`: tenta tmp + replace, fallback para escrita direta se `PermissionError` (Windows: ficheiro aberto pelo StaticFiles)

### Thread Safety
- `_browser_locks`: `threading.Lock` por `live_id`
- `push_browser_segment` e `finish_browser_hls` usam o lock

### Atributos HLS
- `#EXT-X-TARGETDURATION:4`
- `#EXT-X-VERSION:7`
- `#EXT-X-PLAYLIST-TYPE:EVENT`
- `#EXT-X-MAP:URI="init.mp4"` (só após init)

## Auto-terminação (`auto_terminate_stale_lives`)
- Loop a cada 30s (iniciado no `lifespan` do FastAPI)
- Termina lives `ativa` sem chunks há > 3 min
- `ultimo_chunk_em` é atualizado a cada `push-chunk`
- Fallback para `iniciado_em` se `ultimo_chunk_em` for NULL
- Ignora lives `pausada`

## Cleanup (`_schedule_cleanup`)
- Após `terminar_live`, cleanup é **agendado 60s depois** (dá tempo aos viewers de ler ENDLIST)
- Usa `threading.Timer` (não bloqueia a response)

## Migrations Alembic

| Ficheiro | Descrição |
|----------|-----------|
| `922833646689_initial.py` | Tabelas iniciais (users, curtas, etc) |
| `717e3cae0857_add_erro_and_a_processar_to_status_check.py` | Status "erro" + "a_processar" |
| `d4e5f6a7b8c9_add_live_streams_table.py` | Cria `live_streams` |
| `e5f6a7b8c9d0_add_ultimo_chunk_em_to_live_streams.py` | Coluna `ultimo_chunk_em` |

## Problemas Conhecidos
- `test_stream_com_range_retorna_206` falha (retorna 200 em vez de 206) — pré-existente
- `Path.replace()` falha no Windows se o ficheiro estiver aberto — corrigido com fallback direto
- `utcnow()` retorna datetime naive (proposital, BD usa `TIMESTAMP WITHOUT TIME ZONE`)

## Variáveis de Ambiente / Config
- `LIVE_HLS_DIR` → `uploads/live-hls/`
- StaticFiles montado em `/live-hls` → `LIVE_HLS_DIR`
- `STALE_TIMEOUT_MINUTES = 3`
- Cleanup delay após terminar: 60s
