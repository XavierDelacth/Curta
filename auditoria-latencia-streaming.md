# Auditoria Completa de Latência — Pipeline de Streaming CurtaStream

> **Data:** 2026-07-05
> **Objetivo:** Identificar todas as causas da latência atual (~10s) e o caminho para reduzi-la para 2-5s
> **Contexto:** Backend FastAPI + async SQLAlchemy + asyncpg, FFmpeg via subprocess, HLS, Cloudflare R2 (migração em curso), formato .curta AES-256-CBC, deploy Render

---

## Índice

1. [Configuração FFmpeg (Encoding/Transcoding)](#1-configuração-ffmpeg-encodingtranscoding)
   - [1.1 VOD — `compression.py`](#11-vod--compressionpy)
   - [1.2 Live — `live_service.py`](#12-live--live_servicepy)
2. [Pipeline de Processamento (Upload → Disponibilização)](#2-pipeline-de-processamento-upload--disponibilização)
   - [2.1 Fluxo Completo VOD](#21-fluxo-completo-vod)
   - [2.2 Encriptação .curta](#22-encriptação-curta)
   - [2.3 Pipeline Live](#23-pipeline-live)
3. [Entrega / Storage (Cloudflare R2)](#3-entrega--storage-cloudflare-r2)
   - [3.1 Upload para R2](#31-upload-para-r2)
   - [3.2 Cache-Control / CDN](#32-cache-control--cdn)
   - [3.3 Streaming via R2](#33-streaming-via-r2)
4. [Backend — Endpoints de Streaming](#4-backend--endpoints-de-streaming)
   - [4.1 `/streaming/{curta_id}/stream`](#41-streamingcurta_idstream)
   - [4.2 `/live-hls/{path}` proxy](#42-live-hlspath-proxy)
   - [4.3 Middleware Stack](#43-middleware-stack)
5. [Frontend — Player (React Native/Expo)](#5-frontend--player-react-nativeexpo)
   - [5.1 VOD Player](#51-vod-player)
   - [5.2 Live Player](#52-live-player)
   - [5.3 Problema de Path HLS Live](#53-problema-de-path-hls-live)
6. [Rede / Infraestrutura](#6-rede--infraestrutura)
   - [6.1 Deploy — Render](#61-deploy--render)
   - [6.2 MediaMTX como Subprocesso](#62-mediamtx-como-subprocesso)
   - [6.3 Rede](#63-rede)
7. [Diagnóstico e Plano de Ação](#7-diagnóstico-e-plano-de-ação)
   - [7.1 Tabela de Fontes de Latência](#71-tabela-de-fontes-de-latência)
   - [7.2 Estimativa Atual vs Potencial](#72-estimativa-atual-vs-potencial)
   - [7.3 Caminho para LL-HLS (2-5s)](#73-caminho-para-ll-hls-2-5s)
   - [7.4 Resumo de Prioridades](#74-resumo-de-prioridades)

---

## 1. Configuração FFmpeg (Encoding/Transcoding)

### 1.1 VOD — `compression.py:generate_hls_variants` (linhas 265–347)

**Ficheiro:** `app/services/compression.py`
**Comando gerado nas linhas 304–327:**

| Parâmetro | Valor Atual | Ficheiro:Linha | Impacto na Latência |
|-----------|-------------|----------------|---------------------|
| `-hls_time` | **6** segundos | `compression.py:323` | Cada segmento demora 6s a ser gerado. O player precisa de pelo menos 1 segmento completo para começar a tocar → **6s mínimos** |
| `-hls_list_size` | **não definido** (default FFmpeg = 5) | — | Default 5 segmentos na playlist → irrelevante para VOD (playlist `vod` com todos os segmentos) |
| `-hls_flags` | **não usado** | — | Sem `independent_segments`, o player não sabe se cada segmento começa com keyframe → pode descartar segmentos e esperar pelo próximo |
| `-hls_segment_type` | **não usado** (default `mpegts`) | — | OK para compatibilidade |
| `-g` (GOP) | **não usado** — GOP default libx264 ≈ **250 frames** ≈ **10s a 24fps** | — | **CRÍTICO**: sem keyframes forçados, segmentos de 6s podem não começar com keyframe. O player pode esperar até 16s pelo primeiro segmento válido |
| `-keyint_min` | **não usado** | — | — |
| `-preset` | **`medium`** (via `settings.VIDEO_PRESET`) | `compression.py:315`, `config.py:55` | `medium` é equilibrado qualidade/velocidade, **mas cada frame demora significativamente mais a codificar que `veryfast` ou `ultrafast`** |
| `-crf` | **23** | `compression.py:316`, `config.py:54` | OK, não impacta diretamente latência |
| `-tune` | **não usado** | — | Sem `zerolatency`, o x264 pode bufferizar frames antes de codificar |
| `-force_key_frames` | **não usado** | — | Sem keyframes forçados, o GOP pode exceder `hls_time` |
| `-hls_playlist_type` | **`vod`** | `compression.py:324` | Correto para VOD |
| `-master_pl_name` | `master.m3u8` | `compression.py:321` | OK |
| `-fflags nobuffer` | **não usado** | — | Não relevante para VOD (ficheiro completo, não stream) |
| `-flags low_delay` | **não usado** | — | Não relevante para VOD |
| `-hls_init_time` | **não usado** | — | Impede criar primeiro segmento mais pequeno para arranque rápido |

### 1.2 Live — `live_service.py:_build_ffmpeg_command` (linhas 31–78)

**Ficheiro:** `app/services/live_service.py`
**Comando gerado nas linhas 47–78:**

| Parâmetro | Valor Atual | Ficheiro:Linha | Impacto na Latência |
|-----------|-------------|---------------|---------------------|
| `-hls_time` | **2** segundos ✅ | `live_service.py:42` | Bom — segmentos curtos |
| `-hls_list_size` | **não definido** (default = 5) | — | Default 5 segmentos → playlist com ~10s de conteúdo. Com `hls_playlist_type=event`, todos os segmentos são mantidos |
| `-hls_flags` | **`independent_segments+temp_file`** ✅ | `live_service.py:43` | `independent_segments` é bom (cada segmento começa com keyframe); `temp_file` evita escrita parcial visível |
| `-hls_segment_type` | **não usado** (default `mpegts`) | — | OK |
| `-g` (GOP) | **60** ✅ | `live_service.py:37` | GOP = 60 frames ≈ 2s a 30fps. Alinhado com `hls_time=2` |
| `-keyint_min` | **não usado** | — | Deveria ser igual a `-g` (60) |
| `-preset` | **`veryfast`** ✅ | `live_service.py:35` | Bom para live — sacrifica qualidade por velocidade |
| `-crf` | **23** | `live_service.py:35` | OK |
| `-tune` | **`zerolatency`** ✅ | `live_service.py:36` | Crítico para live — remove lookahead do x264 |
| `-force_key_frames` | **`expr:gte(t,n_forced*2)`** ✅ | `live_service.py:38` | Força keyframe a cada 2s |
| `-hls_playlist_type` | **`event`** ✅ | `live_service.py:44` | Correto para live |
| `-fflags nobuffer` | **usado** ✅ | `live_service.py:49` | Reduz buffering interno |
| `-flags low_delay` | **usado** ✅ | `live_service.py:50` | Reduz delay de decoding |
| `-probesize` | **100000** ✅ | `live_service.py:51` | Análise rápida do input |
| `-analyzeduration` | **500000** ✅ | `live_service.py:52` | Análise rápida do input |
| `-max_delay` | **não usado** | — | Controla buffering entre streams |

**Problema grave — FFmpeg separado por variante em vez de filter_complex:**

O `_build_ffmpeg_command` gera **3 comandos independentes** (um para 480p, um para 720p, um para 1080p) cada um com `-vf scale=...`. Isto força o FFmpeg a **decodificar e re-codificar 3 vezes** o mesmo frame → latência ~3× maior. Em vez disso, deveria usar `-filter_complex` com `split` + `scale`, exatamente como o VOD faz em `compression.py:280-287`.

```python
# Atual (live_service.py:54-77) — 3 processos separados:
ffmpeg -i rtmp://... -vf scale=854:480 ... 480p/playlist.m3u8
ffmpeg -i rtmp://... -vf scale=1280:720 ... 720p/playlist.m3u8  ← decodifica outra vez
ffmpeg -i rtmp://... -vf scale=1920:1080 ... 1080p/playlist.m3u8  ← decodifica outra vez

# Recomendado — filter_complex com split (como compression.py):
ffmpeg -i rtmp://... -filter_complex "[0:v]split=3[v0][v1][v2];[v0]scale=...;[v1]scale=...;[v2]scale=..." \
  -map [v0] -map 0:a -map [v1] -map 0:a -map [v2] -map 0:a \
  -var_stream_map "v:0,a:0,name:480p v:1,a:1,name:720p v:2,a:2,name:1080p" \
  -f hls ... %v/playlist.m3u8
```

---

## 2. Pipeline de Processamento (Upload → Disponibilização)

### 2.1 Fluxo Completo VOD

**Ficheiro:** `app/api/v1/routes/curtas.py:_processar_curta_background` (linhas 306–529)

```
Upload (POST /curtas/{id}/upload)
  │
  ▼
save_upload_file → <uuid>_original.<ext>
  │
  ▼  (BackgroundTask)
_processar_curta_background
  │
  ├─ [1] get_video_info (ffprobe)                    [curtas.py:396]
  ├─ [2] compress_video → compressed.mp4              [curtas.py:398–399]
  │       (re-encode or stream-copy; sempre +faststart)
  ├─ [3] calcular_hash_video (SHA-256)                [curtas.py:402]
  ├─ [4] generate_thumbnail → thumbnail.jpg            [curtas.py:404–407]
  ├─ [5] encrypt_to_curta → file.curta                [curtas.py:409–410]
  │       (AES-256-CBC whole-file encryption)
  ├─ [6] generate_hls_variants → hls/<id>/*           [curtas.py:417]
  │       (plain H.264/AAC TS segments, NOT encrypted)
  ├─ [7] R2 uploads (sync boto3):                     [curtas.py:425–436]
  │       ├─ thumbnail.jpg  → thumbnails/<id>.jpg
  │       ├─ compressed.mp4 → videos/<id>/<filename>.mp4
  │       ├─ file.curta     → curta/<id>/<filename>.curta
  │       └─ hls/ directory → hls/<id>/{master.m3u8,480p/*,720p/*,1080p/*}
  ├─ [8] Cleanup local temp files                     [curtas.py:439–446]
  └─ [9] Persist DB: status="publicado", URLs, assets [curtas.py:450–525]
```

**Ordem sequencial (tudo bloqueante):**

| Passo | Operação | Duração típica | Paralelizável? |
|-------|----------|---------------|----------------|
| 1 | `get_video_info` (ffprobe) | ~1-2s | Sim (independente) |
| 2 | `compress_video` (re-encode) | ~30-300s | **Gargalo principal** |
| 3 | `calcular_hash_video` (SHA-256) | ~2-10s | Sim (pode correr com thumbnail) |
| 4 | `generate_thumbnail` | ~5-15s | Sim (pode correr com hash) |
| 5 | `encrypt_to_curta` (AES-256) | ~10-60s | Sim (pode correr com HLS) |
| 6 | `generate_hls_variants` (FFmpeg) | ~60-600s | **Gargalo** (precisa do compressed mp4) |
| 7 | R2 uploads | ~30-120s | Sim (uploads paralelos) |
| 8 | Cleanup | ~1s | — |
| 9 | Persist DB | ~1s | — |

**Causas de latência identificadas:**

1. **compressão e HLS são sequenciais** — HLS precisa do compressed MP4 (OK). Mas hash, thumbnail e `encrypt_to_curta` também dependem do compressed MP4 e são sequenciais entre si — podiam correr em paralelo.

2. **`encrypt_to_curta` lê o ficheiro TODO para RAM** (`encryption.py:60-61`):
   ```python
   async with aiofiles.open(video_path, "rb") as f:
       plaintext = await f.read()  # ← lê ficheiro inteiro
   ```
   Para ficheiros grandes (~1GB), causa pausa de I/O e alocação de memória antes de encriptar.

3. **`generate_hls_variants` usa `-preset medium`** (do config) enquanto `compress_video` usa `-preset veryfast` (hardcoded). Inconsistente e mais lento que o necessário.

4. **Todo o pipeline é batch** — o primeiro segmento HLS só fica disponível **DEPOIS** de todos os segmentos estarem gerados e carregados para R2. Não há disponibilização incremental.

### 2.2 Encriptação .curta

**Ficheiro:** `app/services/encryption.py`

| Função | Descrição | Usada no Streaming? |
|--------|-----------|---------------------|
| `encrypt_to_curta()` (linhas 51-98) | Encripta vídeo completo para .curta — **lê tudo em RAM** | ❌ (só no upload) |
| `decrypt_curta()` (linhas 101-134) | Decifra .curta **completo em RAM** — **síncrono** | ✅ (stream + decrypt) |
| `decrypt_curta_range()` (linhas 137-203) | Decifra apenas intervalo [start, end) — **já suporta seeking** | ❌ **EXISTE MAS NUNCA É CHAMADA** |
| `is_valid_curta()` (linhas 206-213) | Valida magic bytes (rápido) | ❌ |
| `get_curta_info()` (linhas 216-238) | Lê header sem decifrar | ❌ |

**Problemas:**
- `decrypt_curta_range()` está implementada e funcional (decifra apenas os blocos AES necessários para um byte range), mas **o endpoint de streaming nunca a usa**
- Em vez disso, `decrypt_curta()` é chamada (via `streaming.py:88`), que decifra o ficheiro **completo** em RAM antes de responder
- A encriptação também é whole-file: `encrypt_to_curta()` (linhas 60-72) lê tudo para RAM, aplica PKCS7 padding ao ficheiro completo, e encripta num `Cipher` único

### 2.3 Pipeline Live

```
OBS/App (RTMP) → MediaMTX (:1935) → FFmpeg (transcoder) → HLS em disco
                                          ↓
Proxy FastAPI /live-hls/{path} ← ← ← ← ← ←
                     ↓
Frontend hls.js / expo-video
```

- **FFmpeg corre 3 processos separados** (um por variante de resolução), decodificando o mesmo stream RTMP 3 vezes
- HLS é incremental — FFmpeg produz segmentos continuamente à medida que o stream chega
- MediaMTX também produz HLS diretamente para WHIP, mas **para RTMP o FFmpeg sobrepõe-se** escrevendo no mesmo diretório

---

## 3. Entrega / Storage (Cloudflare R2)

### 3.1 Upload para R2

**Ficheiro:** `app/services/r2_service.py:27-56`

```python
def upload_to_r2(local_path, bucket, key, content_type=None):
    client = get_r2_client()         # boto3 singleton
    extra_args = {}
    if content_type:
        extra_args["ContentType"] = content_type
    client.upload_file(local_path, bucket, key, ExtraArgs=extra_args)  # ← SÍNCRONO
    return f"{settings.R2_PUBLIC_URL}/{key}"
```

- `boto3.client.upload_file()` é **síncrono (blocking)** — corre no thread pool, mas bloqueia a thread
- `upload_hls_directory()` (`r2_media.py:125-145`) faz `rglob("*")` e upload **ficheiro a ficheiro** de forma sequencial
- Para HLS com 3 variantes × ~30 segmentos cada ≈ **90 uploads individuais sequenciais**

### 3.2 Cache-Control / CDN

**NÃO há configuração de Cache-Control em nenhum upload R2.** Em `r2_service.py:49-51`:

```python
extra_args = {}
if content_type:
    extra_args["ContentType"] = content_type  # ← só ContentType, NUNCA Cache-Control
```

Isto significa que:
- **Sem `Cache-Control: public, max-age=...`** nos segmentos .ts e playlists .m3u8
- O Cloudflare edge (R2) usa cache default, que pode forçar re-fetch desnecessário
- Playlists .m3u8 **VOD são imutáveis** (nunca mudam após criação) — podiam ter `max-age=31536000`
- Segmentos .ts também são imutáveis (hash-based) — `max-age=31536000`
- Playlists .m3u8 **live** (`event` type) mudam constantemente — **não podem ser cacheadas** (`Cache-Control: no-cache`)

### 3.3 Streaming via R2

**Ficheiro:** `app/api/v1/routes/streaming.py:45-51`

Quando `USE_R2=true` e `curta.video_path` começa com `http`:

```python
if settings.USE_R2 and curta.video_path and curta.video_path.startswith("http"):
    return RedirectResponse(url=curta.video_path, status_code=307)
```

O cliente recebe um **redirect 307 direto para R2** → **zero carga no servidor** para streaming de MP4. Excelente. Mas:
- Só funciona para `.mp4` — `.curta` precisa de decifragem server-side
- O redirect ignora o parâmetro `quality` — serve sempre o MP4 comprimido, não as variantes HLS

---

## 4. Backend — Endpoints de Streaming

### 4.1 `/streaming/{curta_id}/stream`

**Ficheiro:** `app/api/v1/routes/streaming.py:27-98`

**Caminho crítico para cada pedido de stream:**

| Operação | Linha | Tipo | Latência |
|----------|-------|------|----------|
| DB query `select CurtaMetragem` | 36-38 | async SQLAlchemy | ~2-10ms |
| Verificação de ficheiro local | 54-58 | sync `Path.exists()` | ~0.1ms |
| Inserção de `SystemLog` (DB write) | 60-66 | async SQLAlchemy | **~2-10ms no caminho crítico** |
| Se `.curta`: `decrypt_curta()` via thread | 88 | sync + AES-256 | **TODO o ficheiro em RAM + decifragem** |
| Se `.mp4`: `aiofiles.open()` chunked stream | 71-82 | async 1MB chunks | OK |
| Se R2: `RedirectResponse 307` | 50 | — | **Zero** (redirect direto) |

**Problemas:**

1. **DB write (SystemLog) no caminho crítico** — cada pedido de stream escreve um log na BD ANTES de começar a servir. Isto adiciona latência desnecessária.

2. **`.curta` decifrado completamente em RAM** (`streaming.py:88`):
   ```python
   video_bytes = await asyncio.to_thread(decrypt_curta, curta_path)
   ```
   Se o vídeo tem 500MB, o servidor precisa de:
   - 500MB RAM para o ficheiro cifrado
   - Tempo de decifragem AES-256-CBC (todo o ficheiro)
   - 500MB RAM para o resultado decifrado
   - Só depois envia o primeiro byte

3. **Sem suporte a Range Requests** — `decrypt_curta_range()` existe (`encryption.py:137-203`) e permite decifrar apenas os blocos AES necessários para um byte range, mas **nunca é usado**. O player que faz seek recebe o ficheiro todo de novo.

4. **Parâmetro `quality` no código mas ignorado** — `streaming.py:30` aceita `?quality=480p|720p|1080p` mas nunca o usa para selecionar a variante HLS correspondente.

### 4.2 `/live-hls/{path}` proxy

**Ficheiro:** `main.py:198-231`

```python
@app.api_route("/live-hls/{path:path}", methods=["GET", "HEAD"])
async def serve_live_hls(path: str, request: Request):
    file_path = Path(settings.LIVE_HLS_DIR) / path
    if file_path.exists() and file_path.is_file():
        # ⚠️ I/O SÍNCRONO BLOQUEANTE:
        return Response(content=file_path.read_bytes(), media_type=_hls_mime(path))
    # ... proxy para MediaMTX em localhost:8888
```

**Problemas:**
- `file_path.read_bytes()` é **I/O síncrono que bloqueia o event loop** — para CADA pedido de segmento .ts
- Carrega o segmento TODO em RAM antes de responder
- `SecurityHeadersMiddleware` corre em **cada pedido de segmento** (CSP + headers) — pequeno overhead, mas para centenas de segmentos acumula
- **Não há `StaticFiles` mount para live-hls** (ao contrário do que a documentação sugere) — a rota dinâmica com I/O síncrono é o único caminho

### 4.3 Middleware Stack

**Ficheiro:** `main.py:126-171`

| Ordem | Middleware | Latência por request | Impacto em segmentos HLS |
|-------|-----------|---------------------|--------------------------|
| 1º | `SecurityHeadersMiddleware` (linhas 126-149) | ~0.5-2ms | **Corre para cada .ts/.m3u8** — formata CSP com R2 host |
| 2º | `CORSMiddleware` (linhas 165-171) | ~0.1-0.5ms | **Corre para cada .ts/.m3u8** |
| — | `Limiter` slowapi (linha 53) | ~0.5-2ms | 60 req/min global |
| — | `RateLimitExceeded` handler (linha 162) | ~0.1ms | Só em erro 429 |

---

## 5. Frontend — Player (React Native/Expo)

> **Nota:** O código fonte frontend está num repositório separado (`curta_frontend/Curta_Frontend`). A configuração abaixo é obtida da documentação em `docs/`.

### 5.1 VOD Player

**Ficheiro (referenciado):** `curta_frontend/Curta_Frontend/src/app/film/player/[id].tsx` (523 linhas)

**Stack:** `expo-av` (Video) + `AsyncStorage` (progresso offline)

```typescript
// Construção da stream URL (linhas 255-258)
const qualityParam = quality === 'Auto' ? '' : `?quality=${quality}`;
const streamUrl = id && film?.video_path
  ? `${BASE_URL}/streaming/${id}/stream${qualityParam}`
  : null;

// Player (linhas 266-278)
<Video source={{ uri: streamUrl }} />
```

**Problemas:**

| # | Problema | Impacto | Localização |
|---|----------|---------|-------------|
| 1 | **Player ignora `streaming_variantes`** — o frontend recebe as variantes HLS do backend (`CurtaOut.streaming_variantes`) mas nunca as usa; faz sempre stream pelo endpoint `/streaming/{id}/stream` | **Alto** — streaming adaptativo não funciona, mesmo com HLS disponível | `player/[id].tsx:256-258` |
| 2 | **`expo-av` pode não suportar HLS nativamente** — player VOD usa `expo-av`, cujo suporte a `.m3u8` varia por plataforma | **Alto** — se backend servir HLS, o player atual pode falhar | `player/[id].tsx:266-278` |
| 3 | **Sem configuração de buffer** — `expo-av` não expõe `preferredForwardBufferDuration` nem `automaticallyWaitsToMinimizeStalling` | **Médio** — iOS AVPlayer default bufferiza ~5-10s | — |
| 4 | **Qualidade 360p no frontend que o backend desconhece** — menu UI oferece "360p" e "Auto" mas backend só gera 480p/720p/1080p | **Baixo** — parâmetros inválidos são ignorados silenciosamente | `player/[id].tsx:25` vs `compression.py:27-31` |

### 5.2 Live Player

**Ficheiro (referenciado):** `curta_frontend/Curta_Frontend/src/app/live/player/[id].tsx`

**Web — hls.js (linhas 62-98):**

```typescript
const hls = new HlsClass({
    lowLatencyMode: true,           // ✅ Ativa LL-HLS (partial segments, playlist refresh frequente)
    liveSyncDuration: 1,            // ✅ Tenta manter 1 segmento atrás do live edge
    liveMaxLatencyDuration: 5,      // Se >5 segmentos de atraso, salta para perto do live edge
    progressive: true,              // ✅ Carrega segmentos progressivamente
    backBufferLength: 30,           // 🟡 30s de buffer mantido — ALTO para live
    enableWorker: true,             // ✅ Web Worker para parsing
});
```

**Native — expo-video (linhas 158-160):**

```typescript
const player = useVideoPlayer(
    Platform.OS !== 'web' ? { uri: hlsUrl } : null,
    (p) => { p.loop = false; }     // ⚠️ Sem configuração de low-latency
);
```

**Problemas no Live Player:**

| # | Problema | Impacto | Localização |
|---|----------|---------|-------------|
| 1 | **expo-video native sem low-latency config** — apenas `loop: false`. iOS `AVPlayer` default tem `automaticallyWaitsToMinimizeStalling = true` (buffer ~5-10s); Android `ExoPlayer` default bufferiza ~5s | **+5-10s** | `live/player/[id].tsx:158-160` |
| 2 | **hls.js `backBufferLength: 30`** — mantém 30s de buffer atrás do live edge, consumindo memória e dando aparência de latência maior | **+2-5s** (aparência) | `live/player/[id].tsx` |
| 3 | **hls.js carregado como `@latest` da CDN** — versão real em runtime pode diferir da especificada no `package.json` (`^1.6.16`) | **Médio** — versão inconsistente | `diagnostico-latencia.md:92` |

### 5.3 Problema de Path HLS Live

```typescript
// Frontend pede (live/player/[id].tsx:149):
const hlsUrl = `${BASE_URL.replace('/api/v1', '')}/live-hls/${id}/master.m3u8`;
// → http://localhost:8000/live-hls/{id}/master.m3u8
// → mapeia para {LIVE_HLS_DIR}/{id}/master.m3u8 = uploads/live-hls/{id}/master.m3u8
```

| Fonte | Quem produz HLS | Diretório real | Usado pelo player? |
|-------|----------------|----------------|--------------------|
| RTMP | **FFmpeg** (transcoder) | `uploads/live-hls/{id}/` | **SIM** ✅ |
| RTMP | MediaMTX (escrita adicional) | `uploads/live-hls/live/{id}/` | **NÃO** |
| WHIP | **MediaMTX** (apenas) | `uploads/live-hls/live/{id}/` | **NÃO** ❌ — **path mismatch!** |

Para WHIP, o MediaMTX escreve em `uploads/live-hls/live/{id}/` (com prefixo `live/`), mas o frontend pede `uploads/live-hls/{id}/master.m3u8` (sem `live/`). **Os ficheiros HLS do WHIP podem não estar a ser servidos corretamente** — ou o MediaMTX, apesar do path `live/{id}`, escreve os ficheiros diretamente em `{hlsDirectory}/{id}`. Isto precisa de verificação em runtime.

---

## 6. Rede / Infraestrutura

### 6.1 Deploy — Render

**Ficheiro:** `render.yaml`

| Item | Valor |
|------|-------|
| Tipo | Web service (free plan) |
| Região | Frankfurt |
| Build | `pip install -r requirements.txt` |
| Start | `./start.sh` (alembic upgrade + uvicorn) |

**Problemas no `render.yaml`:**
- **Faltam variáveis críticas**: `LIVE_HLS_DIR`, `CAPA_DIR`, `R2_*` (todas), `CA_CERT_PEM`, `CA_KEY_PEM`, `USE_R2`, `MEDIAMTX_CONFIG_DIR`
- `ALLOWED_ORIGINS` apenas tem localhost — em produção com domínio real, CORS quebraria o frontend
- Free plan Render: CPU/IO partilhados, sem garantia de desempenho — afeta processamento FFmpeg

### 6.2 MediaMTX como Subprocesso

**Ficheiro:** `main.py:28-38`

```python
def _start_mediamtx():
    mediamtx_bin = Path("mediamtx/bin/mediamtx.exe" if sys.platform == "win32" else "mediamtx/bin/mediamtx")
    mediamtx_config = Path("mediamtx/mediamtx.yml")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return proc
```

- MediaMTX corre como `subprocess.Popen` dentro do **mesmo processo** Python
- Config usado: `mediamtx/mediamtx.yml` com `hlsVariant: lowLatency` ✅
- Config alternativa (`mediamtx/bin/mediamtx.yml`) **não tem `hlsVariant: lowLatency`** — se alguém iniciar manualmente, perde LL-HLS

**Config ativa (`mediamtx/mediamtx.yml`):**

```yaml
hls: yes
hlsAddress: :8888
hlsSegmentCount: 7
hlsSegmentDuration: 2s           # ✅ 2s (alinhado com live_service.py)
hlsPartDuration: 200ms            # ✅ LL-HLS: partial segments de 200ms
hlsVariant: lowLatency            # ✅ LL-HLS ativo
```

### 6.3 Rede

- MediaMTX HLS na porta 8888 (localhost apenas)
- FastAPI serve `/live-hls/` como proxy dinâmico para localhost:8888
- R2 via Cloudflare CDN — latência mínima (edge caching configurável)
- **Sem proxy reverso (nginx, Cloudflare Tunnel) configurado** — FastAPI serve diretamente
- **Sem load balancer** — instância única no Render
- CORS configurado no bucket R2 para `curta-1.onrender.com` + localhost (segundo `docs/cloud.md`)

---

## 7. Diagnóstico e Plano de Ação

### 7.1 Tabela de Fontes de Latência

| # | Prioridade | Fonte de Latência | Estimativa | Ficheiro:Linha | Recomendação | Implica LL-HLS? |
|---|-----------|-------------------|-----------|----------------|--------------|-----------------|
| 1 | 🔴 | **GOP não forçado no VOD** — segmentos podem não começar com keyframe; player espera até 16s | **+4-10s** | `compression.py:265-327` | Adicionar `-g fps*2` e `-force_key_frames expr:gte(t,n_forced*2)` | Não |
| 2 | 🔴 | **`hls_time=6` no VOD** — segmentos de 6s atrasam início da reprodução | **+4-6s** | `compression.py:323` | Reduzir para `2` e ajustar GOP para alinhar | Sim, se < 2s |
| 3 | 🔴 | **Player VOD ignora HLS** — usa `expo-av` com stream direto em vez de `.m3u8` adaptativo | **+4-6s** | `film/player/[id].tsx:256-258` | Usar `streaming_variantes` da BD; migrar para player com suporte HLS (`react-native-video`) | Sim |
| 4 | 🔴 | **`.curta` decifrado integralmente em RAM** antes de qualquer byte ser servido | **+1-5s** | `streaming.py:88`, `encryption.py:101-134` | Usar `decrypt_curta_range()` já existente com `Range` requests + `206 Partial Content` | Não |
| 5 | 🔴 | **expo-video native sem low-latency** — iOS AVPlayer bufferiza ~5-10s por omissão | **+5-10s** | `live/player/[id].tsx:158-160` | Configurar `preferredForwardBufferDuration=2`, `automaticallyWaitsToMinimizeStalling=false` (iOS) | Não |
| 6 | 🟡 | **FFmpeg live: 3 encodes separados** em vez de `filter_complex` com split | **+2-4s** | `live_service.py:54-77` | Migrar para `filter_complex` com `split` + `scale` (como VOD em `compression.py:280-287`) | Sim |
| 7 | 🟡 | **`-preset medium` no HLS VOD** — mais lento que `veryfast` usado na compressão | **+2-5s** | `compression.py:315`, `config.py:55` | Mudar para `veryfast` (consistente com `compress_video`) | Não |
| 8 | 🟡 | **R2 uploads síncronos e file-a-file** — sem paralelismo, ~90 uploads sequenciais | **+30-120s** (setup) | `r2_media.py:138-143` | Usar `ThreadPoolExecutor` para uploads paralelos | Não |
| 9 | 🟡 | **R2 sem Cache-Control** — CDN não faz edge caching eficiente | **+0.5-2s** | `r2_service.py:49-51` | `CacheControl: public, max-age=31536000` para .ts, `max-age=60` para .m3u8 VOD | Não |
| 10 | 🟡 | **I/O síncrono no proxy live-hls** — `read_bytes()` bloqueia event loop | **+0.1-1ms** (cada) | `main.py:209-210` | Usar `aiofiles.open()` ou montar `StaticFiles` para live-hls | Não |
| 11 | 🟡 | **DB write (SystemLog) no caminho crítico** do stream | **+2-10ms** (cada) | `streaming.py:60-66` | Mover para background task ou logging assíncrono | Não |
| 12 | 🟡 | **`-hls_list_size` não definido** — default 5 pode ser pouco para live | **+0-2s** | `live_service.py` | Definir `-hls_list_size 0` | Não |
| 13 | 🟢 | **Pipeline VOD totalmente sequencial** — sem paralelismo entre hash, thumbnail, encrypt, HLS | **+30-60s** (setup) | `curtas.py:396-436` | Paralelizar passos 3-6 após compressão com `asyncio.gather()` | Não |
| 14 | 🟢 | **`backBufferLength: 30`** no hls.js — excessivo para live | **+2-5s** (aparência) | `live/player/[id].tsx` | Reduzir para `5` | Sim |
| 15 | 🟢 | **Quality param ignorado** no streaming VOD | — | `streaming.py:30` | Ligar `?quality=` à seleção da variante HLS correta | Sim |
| 16 | 🟢 | **WHIP path mismatch** — MediaMTX escreve com prefixo `live/{id}/`, frontend pede `{id}/` | **Potencialmente total** | `main.py:208-210` vs `mediamtx.yml:247` | Normalizar paths no proxy ou alinhar configuração | Não |

### 7.2 Estimativa Atual vs Potencial

| Pipeline | Atual (~10s) | Com otimizações | Alvo (2-5s) |
|----------|-------------|-----------------|-------------|
| **VOD (primeiro byte)** | ~8-16s (batch compressão + HLS + decrypt completo) | ~4-8s (HLS adaptativo com segmentos de 2s + decrypt range) | **Parcial** |
| **Live RTMP** | ~10-16s (3 encodes separados, sem filter_complex) | ~4-6s (filter_complex, hls_time=2, -g alinhado, zerolatency) | **✅** |
| **Live WHIP** | ~6-10s (MediaMTX LL-HLS, mas path mismatch e player native sem config) | ~2-4s (MediaMTX LL-HLS direto, sem FFmpeg, player configurado) | **✅** |

### 7.3 Caminho para LL-HLS (2-5s)

Para atingir 2-5s no VOD, as seguintes mudanças seriam necessárias:

#### FFmpeg (`compression.py`)

```python
# Alterações a fazer em generate_hls_variants() (linhas 265-347):

# Linha 315: preset
- "-preset", settings.VIDEO_PRESET,    # "medium"
+ "-preset", "veryfast",

# Adicionar GOP + keyframes (após linha 316):
+ "-g", str(fps * 2),                  # GOP a cada 2s
+ "-keyint_min", str(fps * 2),
+ "-force_key_frames", "expr:gte(t,n_forced*2)",

# Linha 323: hls_time
- "-hls_time", "6",
+ "-hls_time", "2",

# Adicionar hls_flags (após linha 324):
+ "-hls_flags", "independent_segments+temp_file",

# Adicionar hls_init_time para primeiro segmento mais pequeno:
+ "-hls_init_time", "1",

# Adicionar hls_list_size:
+ "-hls_list_size", "0",
```

#### Backend (`streaming.py` + `main.py`)

```python
# streaming.py:88 — substituir decrypt_curta por decrypt_curta_range
- video_bytes = await asyncio.to_thread(decrypt_curta, curta_path)
+ # Implementar Range request com decrypt_curta_range()
+ range_header = request.headers.get("range")
+ if range_header:
+     start, end = parse_range_header(range_header)
+     chunk = await asyncio.to_thread(decrypt_curta_range, curta_path, start, end)
+     return Response(content=chunk, status_code=206, ...)
+ else:
+     # Primeiros 2 segundos apenas para arranque rápido
+     chunk = await asyncio.to_thread(decrypt_curta_range, curta_path, 0, INITIAL_CHUNK_SIZE)
+     return Response(content=chunk, status_code=206, ...)

# streaming.py:60-66 — mover SystemLog para background
# Em vez de escrever log no caminho crítico, usar logging assíncrono ou fire-and-forget

# main.py:209-210 — usar aiofiles em vez de read_bytes()
- return Response(content=file_path.read_bytes(), media_type=...)
+ async with aiofiles.open(file_path, "rb") as f:
+     content = await f.read()
+ return Response(content=content, media_type=...)
```

#### R2 (`r2_service.py`)

```python
# r2_service.py:49-51 — adicionar Cache-Control
def upload_to_r2(local_path, bucket, key, content_type=None):
    extra_args = {}
    if content_type:
        extra_args["ContentType"] = content_type
    # Cache-Control baseado no tipo de ficheiro
    if key.endswith(".ts"):
        extra_args["CacheControl"] = "public, max-age=31536000, immutable"
    elif key.endswith(".m3u8"):
        extra_args["CacheControl"] = "public, max-age=60"  # 1 minuto para playlists VOD
    elif key.endswith(".jpg") or key.endswith(".jpeg"):
        extra_args["CacheControl"] = "public, max-age=86400"
```

#### Frontend

```typescript
// film/player/[id].tsx — usar HLS em vez de stream direto
// Em vez de:
const streamUrl = `${BASE_URL}/streaming/${id}/stream${qualityParam}`;
// Usar:
const variants = film?.streaming_variantes;
const hlsUrl = variants?.find(v => v.resolucao === quality)?.path_manifest
    ?? variants?.[0]?.path_manifest;
const streamUrl = hlsUrl ?? `${BASE_URL}/streaming/${id}/stream`;

// live/player/[id].tsx — reduzir buffer e configurar native
// hls.js:
const hls = new HlsClass({
    lowLatencyMode: true,
    liveSyncDuration: 1,
    liveMaxLatencyDuration: 5,
    backBufferLength: 5,              // ⬅️ 5 em vez de 30
    enableWorker: true,
});

// expo-video native:
const player = useVideoPlayer({ uri: hlsUrl }, (p) => {
    p.loop = false;
    // iOS: configurar AVPlayer (requer módulo nativo ou expo-av)
    // p.preferredForwardBufferDuration = 2;  // se expo-video expuser
});
```

### 7.4 Resumo de Prioridades

#### 1ª Prioridade 🔴 — Impacto imediato, sem quebrar compatibilidade

| Ordem | Ação | Ficheiro | Esforço |
|-------|------|----------|---------|
| 1.1 | Forçar GOP + keyframes no VOD | `compression.py` | Baixo |
| 1.2 | Reduzir `hls_time` para 2 no VOD | `compression.py:323` | Baixo |
| 1.3 | Usar `decrypt_curta_range()` com Range requests | `streaming.py:88`, `encryption.py:137` | Médio |
| 1.4 | Adicionar Cache-Control nos uploads R2 | `r2_service.py:49-51` | Baixo |
| 1.5 | Configurar low-latency no expo-video native | `live/player/[id].tsx` | Médio |

#### 2ª Prioridade 🟡 — Melhoria significativa

| Ordem | Ação | Ficheiro | Esforço |
|-------|------|----------|---------|
| 2.1 | Migrar live FFmpeg para `filter_complex` | `live_service.py:54-77` | Médio |
| 2.2 | Mudar `-preset medium` para `veryfast` no VOD HLS | `compression.py:315`, `config.py:55` | Baixo |
| 2.3 | Uploads R2 paralelos com ThreadPoolExecutor | `r2_media.py:138-143` | Médio |
| 2.4 | Substituir `read_bytes()` por `aiofiles` no live-hls | `main.py:209-210` | Baixo |
| 2.5 | Mover SystemLog para fora do caminho crítico | `streaming.py:60-66` | Baixo |

#### 3ª Prioridade 🟢 — Polimento

| Ordem | Ação | Ficheiro | Esforço |
|-------|------|----------|---------|
| 3.1 | Reduzir `backBufferLength` para 5 no hls.js | `live/player/[id].tsx` | Baixo |
| 3.2 | Alinhar paths WHIP entre MediaMTX e frontend | `mediamtx.yml`, `main.py` | Médio |
| 3.3 | Player VOD usar HLS (`streaming_variantes`) | `film/player/[id].tsx` | Alto |
| 3.4 | Ligar `?quality=` à seleção de variante HLS | `streaming.py:30` | Baixo |
| 3.5 | Paralelizar pipeline de upload (hash + thumb + encrypt + HLS) | `curtas.py:396-436` | Médio |
| 3.6 | Adicionar `-hls_list_size 0` e `-hls_init_time 1` | `compression.py`, `live_service.py` | Baixo |

---

## Referências Principais

| Ficheiro | Conteúdo |
|----------|----------|
| `app/services/compression.py` | FFmpeg VOD: compressão + HLS + thumbnail (398 linhas) |
| `app/services/live_service.py` | FFmpeg live: transcoding RTMP→HLS (415 linhas) |
| `app/services/encryption.py` | Formato .curta: AES-256-CBC + PBKDF2 (238 linhas) |
| `app/services/r2_service.py` | Cliente boto3 R2 base (81 linhas) |
| `app/services/r2_media.py` | Uploads específicos por tipo de média (145 linhas) |
| `app/api/v1/routes/streaming.py` | Endpoints de streaming VOD (243 linhas) |
| `app/api/v1/routes/curtas.py` | Pipeline de upload + processamento (613 linhas) |
| `app/core/config.py` | Configurações globais (96 linhas) |
| `main.py` | Entry point + live-hls proxy + middleware (249 linhas) |
| `mediamtx/mediamtx.yml` | Config MediaMTX (LL-HLS ativo) |
| `render.yaml` | Deploy Render (incompleto — faltam variáveis R2 e live) |
| `diagnostico-latencia.md` | Diagnóstico anterior de latência live (494 linhas) |
| `docs/streaming-estado.md` | Estado do streaming VOD + problemas conhecidos (432 linhas) |
| `docs/cloud.md` | Documentação da migração R2 (961 linhas) |
