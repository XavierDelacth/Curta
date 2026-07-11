# Pipeline de Live Streaming — CurtaStream

> **Data:** 2026-07-11
> **Objetivo:** Documentar completamente o fluxo de live streaming (câmera → ecrã do espectador) e identificar as causas da latência de ~15s, com plano concreto para reduzir para ≤5s.

---

## Índice

1. [Visão Geral da Arquitetura](#1-visão-geral-da-arquitetura)
2. [Fluxo Completo Passo a Passo](#2-fluxo-completo-passo-a-passo)
3. [Caminho 1: WHIP (Browser WebRTC)](#3-caminho-1-whip-browser-webrtc)
4. [Caminho 2: RTMP (OBS/App)](#4-caminho-2-rtmp-obsapp)
5. [Caminho 3: Browser MediaRecorder (Legacy)](#5-caminho-3-browser-mediamRecorder-legacy)
6. [Reprodução no Espectador (Player)](#6-reprodução-no-espectador-player)
7. [MediaMTX — Configuração Completa](#7-mediamtx--configuração-completa)
8. [Parâmetros que Afetam a Latência](#8-parâmetros-que-afetam-a-latência)
9. [Diagnóstico: De 15s para 5s](#9-diagnóstico-de-15s-para-5s)
10. [Plano de Ação Detalhado](#10-plano-de-ação-detalhado)

---

## Tecnologias Utilizadas no Live Streaming

### Backend

| Tecnologia | Versão | Função no Pipeline |
|---|---|---|
| **Python** | 3.12+ | Linguagem do backend |
| **FastAPI** | 0.115.0 | Framework HTTP — serve o proxy HLS, rotas de live, WHIP proxy e SSE |
| **Uvicorn** | 0.30.6 | Servidor ASGI — corre o FastAPI com event loop async |
| **SQLAlchemy** (async) | 2.0.50 | ORM — modelo `LiveStream` (estado da live, viewers, uptime) |
| **asyncpg** | 0.31.0 | Driver PostgreSQL assíncrono |
| **httpx** | 0.27.x | Cliente HTTP async — proxy WHIP (Browser→FastAPI→MediaMTX) e proxy HLS (FastAPI→MediaMTX :8888) |
| **sse-starlette** | 1.x | Server-Sent Events — notificações em tempo real (viewer join/leave, live status) |
| **aiofiles** | 24.1.0 | I/O de ficheiros assíncrono — leitura de segmentos HLS em disco sem bloquear o event loop |
| **FFmpeg** | (binário) | Transcodificador — converte RTMP em HLS multi-bitrate (480p/720p/1080p) via subprocess |
| **MediaMTX** | (binário) | Media server — aceita ingest RTMP (:1935) e WebRTC WHIP (:8889), gera LL-HLS (:8888) |
| **asyncio** | (stdlib) | Corrotinas — gerência de subprocessos FFmpeg, tasks de auto-terminação de lives stale |

### Frontend

| Tecnologia | Versão | Função no Pipeline |
|---|---|---|
| **React Native** | 0.81.5 | UI cross-platform (web, iOS, Android) |
| **Expo** | SDK 54 | Framework React Native — módulos de câmera, vídeo, file system |
| **expo-camera** | ~17.0.10 | Captura de câmera/microfone no dispositivo (live streaming nativo) |
| **expo-video** | ~3.0.16 | Player de vídeo nativo (iOS AVPlayer / Android ExoPlayer) — reproduce HLS nos mobiles |
| **expo-av** | ~16.0.8 | Player alternativo (alternativa a expo-video, suporta HLS em algumas plataformas) |
| **hls.js** | ^1.6.16 | Player HLS para browser — reproduce LL-HLS com suporte a partial segments |
| **WebRTC** | (nativo do browser) | Protocolo de transporte — WHIP (publicar via PeerConnection) |
| **MediaRecorder API** | (nativo do browser) | Gravação de chunks — fallback legacy quando WebRTC não está disponível |
| **expo-file-system** | ~56.0.8 | Leitura/escrita de ficheiros no dispositivo |
| **expo-secure-store** | ~15.0.0 | Armazenamento seguro — tokens JWT de autenticação |
| **TypeScript** | ~5.9.2 | Tipagem estática no frontend |

### Protocolos de Rede

| Protocolo | Portas | Função |
|---|---|---|
| **RTMP** | 1935 | Ingest — OBS/envio push de stream codificado para MediaMTX |
| **WebRTC (WHIP)** | 8889 | Ingest — Browser publica via WebRTC, MediaMTX aceita como publisher |
| **WebRTC (WHEP)** | 8889 | Playback — Viewer recebe stream WebRTC directamente (ultra-baixa latência, não usado actualmente) |
| **HLS / LL-HLS** | 8888 | Playback — Segmentos HTTP (.m3u8 + .ts/.m4s) servidos pelo MediaMTX e proxy pelo FastAPI |
| **HTTP/REST** | 8000 | API — FastAPI serve rotas REST para CRUD de lives, push-chunk, terminate |
| **SSE** | 8000 | Real-time — Server-Sent Events para notificações (viewer count, live status) |
| **STUN** | 19302 (Google) | ICE — MediaMTX usa STUN para descobrir IP público em redes NAT |

### Formatos de Média

| Formato | Uso |
|---|---|
| **H.264** | Codec de vídeo — usado pelo browser (WebRTC), OBS (RTMP) e FFmpeg (HLS output) |
| **AAC** | Codec de áudio — usado em todos os caminhos |
| **fMP4** (fragmented MP4) | Container — LL-HLS usa fMP4 em vez de MPEG-TS para menor latência |
| **MPEG-TS** (.ts) | Container — formato clássico HLS (usado como fallback) |
| **SDP** | Sessão — descreve codecs/parâmetros na negociação WebRTC (offer/answer) |
| **m3u8** | Playlist — lista de segmentos HLS, inclui `#EXT-X-PART` para LL-HLS |

### Infraestrutura

| Componente | Função |
|---|---|
| **Render** (free plan) | Hosting do backend FastAPI + MediaMTX como subprocess |
| **PostgreSQL** | BD — estado das lives, viewers, logs |
| **Cloudflare R2** | Storage — armazenamento de vídeos VOD (não usado para live, live é em disco local) |
| **Cloudflare CDN** | CDN — edge caching para VOD (não afecta live directamente) |

---

## 1. Visão Geral da Arquitetura

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                          PRODUTOR (Realizador)                             │
│                                                                             │
│  ┌──────────────┐   ┌──────────────┐   ┌──────────────┐                    │
│  │  Browser      │   │  OBS Studio  │   │  Browser      │                    │
│  │  getUserMedia │   │  RTMP Push   │   │  MediaRecorder│                    │
│  │  → WebRTC     │   │              │   │  → HTTP POST  │                    │
│  └──────┬───────┘   └──────┬───────┘   └──────┬───────┘                    │
│         │ WHIP              │ RTMP              │ push-chunk                 │
│         │ (port 8889)       │ (port 1935)       │ (port 8000)               │
└─────────┼───────────────────┼───────────────────┼───────────────────────────┘
          │                   │                   │
          ▼                   ▼                   ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                     SERVIDOR (FastAPI + MediaMTX)                          │
│                                                                             │
│  ┌──────────────────────────────────────────────────────┐                  │
│  │                    MediaMTX (:8889, :1935, :8888)    │                  │
│  │                                                       │                  │
│  │  WHIP/RTMP → Demux → Remux → LL-HLS (fMP4 segments) │                  │
│  │                                                       │                  │
│  │  Escreve em: uploads/live-hls/{live_id}/              │                  │
│  └───────────────────────┬───────────────────────────────┘                  │
│                          │                                                   │
│  ┌───────────────────────┴───────────────────────────────┐                  │
│  │  FFmpeg (apenas para RTMP) — transcodifica 3 variantes│                  │
│  │  480p (800kbps) / 720p (2800kbps) / 1080p (5000kbps)│                  │
│  │  → uploads/live-hls/{live_id}/{variant}/playlist.m3u8│                  │
│  └───────────────────────┬───────────────────────────────┘                  │
│                          │                                                   │
│  ┌───────────────────────┴───────────────────────────────┐                  │
│  │  FastAPI — Proxy HLS                                   │                  │
│  │  GET /live-hls/{id}/master.m3u8                        │                  │
│  │  → Serve de disco OU proxy para MediaMTX :8888         │                  │
│  └───────────────────────┬───────────────────────────────┘                  │
│                          │                                                   │
│  ┌───────────────────────┴───────────────────────────────┐                  │
│  │  FastAPI — SSE para notificações em tempo real         │                  │
│  │  GET /api/v1/live/{id}/events                          │                  │
│  └───────────────────────────────────────────────────────┘                  │
└──────────────────────────────┬──────────────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                         ESPECTADOR (Viewer)                                │
│                                                                             │
│  ┌──────────────┐   ┌──────────────┐   ┌──────────────┐                    │
│  │  Browser      │   │  iOS (expo)  │   │  Android      │                    │
│  │  hls.js       │   │  expo-video  │   │  expo-video   │                    │
│  │  → HLS fetch  │   │  → AVPlayer  │   │  → ExoPlayer  │                    │
│  └──────────────┘   └──────────────┘   └──────────────┘                    │
│                                                                             │
│  GET /live-hls/{id}/master.m3u8                                            │
│  GET /live-hls/{id}/segment_000.ts                                         │
│  GET /live-hls/{id}/init.mp4                                               │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Stack Tecnológica

| Componente | Tecnologia | Porta | Função |
|---|---|---|---|
| Backend API | FastAPI + Uvicorn | 8000 | REST + proxy HLS |
| Media Server | MediaMTX (binário) | 8888 (HLS), 8889 (WebRTC), 1935 (RTMP) | Ingest + conversão de formato |
| Transcoder | FFmpeg (subprocesso) | — | RTMP → HLS multi-bitrate |
| Player Web | hls.js v1.6.x | — | Reproduz HLS com LL-HLS |
| Player Nativo | expo-video (AVPlayer/ExoPlayer) | — | Reproduz HLS nativamente |

---

## 2. Fluxo Completo Passo a Passo

### Timeline de uma live (exemplo WHIP → Viewer)

```
T=0.0s  Realizador clica "Iniciar Live" no browser
T=0.1s  Browser chama getUserMedia() — pede câmera + microfone (720p)
T=0.5s  Câmera activa, preview visível
T=0.6s  Frontend cria live via POST /api/v1/live/ → recebe live_id
T=0.7s  Frontend cria PeerConnection WebRTC
T=0.8s  Frontend envia SDP offer via POST /api/v1/live/{id}/whip
T=0.9s  Backend proxy envia offer para MediaMTX POST localhost:8889/{id}/whip
T=1.0s  MediaMTX responde com SDP answer
T=1.1s  WebRTC connected — vídeo a ser enviado
T=1.2s  MediaMTX começa a escrever segmentos LL-HLS em disco
         (primeiro segmento parcial disponível em ~200ms)
T=1.4s  Primeiro ficheiro .m4s aparece em uploads/live-hls/{id}/
T=1.5s  Spectador abre a live → GET /live-hls/{id}/master.m3u8
T=1.6s  hls.js recebe playlist, começa a fazer fetch de segmentos
T=2.0s  Primeiro segmento completo (2s) disponível
T=3.0s  hls.js playback inicia (1 segmento + 1 partial buffer)
         ▲ Latência: ~2-3s
```

### Timeline de uma live (exemplo RTMP → Viewer)

```
T=0.0s  OBS começa a enviar stream RTMP para rtmp://host:1935/{live_id}
T=0.5s  MediaMTX recebe stream RTMP
T=1.0s  Backend detecta publisher via SSE, inicia 3 processos FFmpeg
T=1.5s  FFmpeg conecta ao RTMP, começa decode + re-encode
T=3.5s  Primeiro segmento HLS completo (2s de conteúdo)
T=4.0s  Primeira playlist m3u8 gerada
T=4.5s  Viewer abre a live → fetch playlist → fetch segmento
T=5.5s  Primeiro segmento reproduzido
         ▲ Latência: ~5-6s (ideal)
         ▲ Latência real: ~10-15s (devido a 3 encodes separados)
```

---

## 3. Caminho 1: WHIP (Browser WebRTC)

**Ficheiros envolvidos:**
- Frontend: `src/app/live/stream/[id].tsx` (publisher), `src/services/live-service.ts`
- Backend: `app/api/v1/routes/live.py` (rota WHIP proxy)
- MediaMTX: `mediamtx/mediamtx.yml` (WebRTC WHIP + HLS output)

### 3.1 Captura de Câmera no Browser

```typescript
// src/app/live/stream/[id].tsx

// 1. Pedir câmera + microfone
const stream = await navigator.mediaDevices.getUserMedia({
    video: {
        width: { ideal: 1280, max: 1920 },
        height: { ideal: 720, max: 1080 },
        facingMode: 'user',
        frameRate: { ideal: 30, max: 30 },
    },
    audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
    },
});

// 2. Criar PeerConnection WebRTC
const pc = new RTCPeerConnection({
    iceServers: [{ urls: 'stun:stun.l.google.com:19302' }],
});

// 3. Adicionar tracks ao PeerConnection
stream.getTracks().forEach(track => pc.addTrack(track, stream));

// 4. Forçar codec H.264
const transceiver = pc.getTransceivers()[0];
transceiver.setCodecPreferences([{
    mimeType: 'video/H264',
    clockRate: 90000,
    channels: 1,
}]);

// 5. Criar SDP offer
const offer = await pc.createOffer();
await pc.setLocalDescription(offer);

// 6. Enviar offer via WHIP (POST ao backend)
const response = await fetch(`${API_URL}/live/${liveId}/whip`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/sdp', 'Authorization': `Bearer ${token}` },
    body: offer.sdp,
});

// 7. Definir answer do MediaMTX como remote description
const answerSdp = await response.text();
await pc.setRemoteDescription({ type: 'answer', sdp: answerSdp });
```

### 3.2 Proxy WHIP no Backend

```python
# app/api/v1/routes/live.py

@router.post("/{live_id}/whip")
async def whip_proxy(
    live_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_realizador),
):
    """Proxy WHIP: Browser → FastAPI → MediaMTX"""
    # Verificar que a live existe e está activa
    # ...

    # Ler SDP offer do browser
    sdp_offer = await request.body()

    # Enviar para MediaMTX
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"http://127.0.0.1:8889/{live_id}/whip",
            content=sdp_offer,
            headers={"Content-Type": "application/sdp"},
            timeout=10,
        )

    return Response(
        content=resp.content,
        status_code=resp.status_code,
        media_type="application/sdp",
    )
```

### 3.3 MediaMTX processa WebRTC → HLS

MediaMTX recebe o stream WebRTC e gera HLS automaticamente:

```yaml
# mediamtx/mediamtx.yml
webrtc: yes
webrtcAddress: :8889

hls: yes
hlsAddress: :8888
hlsAlwaysRemux: true          # Começa a gerar HLS imediatamente
hlsVariant: lowLatency        # LL-HLS com partial segments
hlsSegmentDuration: 2s        # Segmentos de 2 segundos
hlsPartDuration: 200ms        # Partes parciais de 200ms
hlsDirectory: ./uploads/live-hls  # Onde escreve os ficheiros
```

MediaMTX escreve em `uploads/live-hls/live/{live_id}/`:
```
uploads/live-hls/live/{live_id}/
├── index.m3u8              ← playlist principal
├── init.mp4                ← fMP4 init segment
├── seg_0.m4s               ← segmento parcial
├── seg_0_1.m4s             ← segmento parcial
├── seg_1.m4s               ← segmento completo (2s)
├── seg_2.m4s               ← ...
└── ...
```

### 3.4 WHIP — Latência Actual

| Estágio | Tempo | Notas |
|---|---|---|
| Browser → getUserMedia | ~0.5s | Setup câmera |
| SDP offer/answer | ~0.2s | Negociação WebRTC |
| WebRTC encode (browser) | ~0.1s | H.264 hardware |
| WebRTC → MediaMTX | ~0.05s | localhost |
| MediaMTX → remux LL-HLS | ~0.2s | Conversão WebRTC→HLS |
| Primeiro segmento (2s) | ~2s | Espera pelo segmento completo |
| LL-HLS partial segment | ~0.2s | Primeiro partial disponível |
| hls.js fetch + decode | ~0.3s | Request + buffer |
| **Total estimado** | **~3-4s** | |
| **Total real (medido)** | **~8-15s** | Devido a problemas no player |

**Problemas identificados no caminho WHIP:**

1. **Path mismatch**: MediaMTX escreve em `live/{live_id}/` mas o frontend pede `{live_id}/` — o proxy em `main.py:208-212` compensa com tradução `master.m3u8` → `index.m3u8`, mas o path `live/` prefix pode falhar
2. **Player nativo (expo-video)**: Zero configuração low-latency — iOS AVPlayer bufferiza 5-10s por omissão
3. **hls.js `backBufferLength: 10`**: Mantém 10s de buffer atrás do live edge

---

## 4. Caminho 2: RTMP (OBS/App)

**Ficheiros envolvidos:**
- Frontend: `src/services/live-service.ts` (start/stop API)
- Backend: `app/api/v1/routes/live.py` (start_stream), `app/services/live_service.py` (FFmpeg)
- MediaMTX: `mediamtx/mediamtx.yml` (RTMP ingest)
- FFmpeg: 3 processos subprocess (1 por variante)

### 4.1 OBS envia RTMP

```
OBS → Configurações → Stream:
  Servidor: rtmp://<host>:1935
  Chave de stream: {live_id}
```

### 4.2 Backend detecta publisher e inicia FFmpeg

```python
# app/services/live_service.py

async def start_live_transcoding(live_id: str, factory):
    """Inicia 3 processos FFmpeg para transcodificar RTMP → HLS multi-bitrate."""

    # 480p
    cmd_480 = [
        "ffmpeg",
        "-fflags", "nobuffer",
        "-flags", "low_delay",
        "-probesize", "100000",
        "-analyzeduration", "500000",
        "-i", f"rtmp://127.0.0.1:1935/{live_id}",
        "-preset", "veryfast",
        "-tune", "zerolatency",
        "-crf", "23",
        "-g", "60",                                # GOP = 2s a 30fps
        "-force_key_frames", "expr:gte(t,n_forced*2)",
        "-vf", "scale=854:480",
        "-b:v", "800k",
        "-c:a", "aac", "-b:a", "128k",
        "-hls_time", "2",
        "-hls_flags", "independent_segments+temp_file",
        "-hls_playlist_type", "event",
        f"uploads/live-hls/{live_id}/480p/playlist.m3u8",
    ]

    # 720p — MESMO INPUT, decode NOVAMENTE
    cmd_720 = [
        # ... idêntico mas com -vf scale=1280:720 e -b:v 2800k
    ]

    # 1080p — MESMO INPUT, decode MAIS UMA VEZ
    cmd_1080 = [
        # ... idêntico mas com -vf scale=1920:1080 e -b:v 5000k
    ]

    # Lançar 3 processos em paralelo
    await asyncio.gather(
        _run_ffmpeg(cmd_480),
        _run_ffmpeg(cmd_720),
        _run_ffmpeg(cmd_1080),
    )
```

### 4.3 Problema Grave: 3 Decodificações Separadas

```
Fluxo actual (INEFICIENTE):

RTMP input ──→ FFmpeg 1 (decode + scale 480p + encode)  → 480p/playlist.m3u8
RTMP input ──→ FFmpeg 2 (decode + scale 720p + encode)  → 720p/playlist.m3u8  ← decode OUTRA VEZ
RTMP input ──→ FFmpeg 3 (decode + scale 1080p + encode) → 1080p/playlist.m3u8 ← decode MAIS UMA VEZ

Cada FFmpeg lê o mesmo RTMP, faz decode do H.264, e re-encode 3 vezes.
Latência total: ~3× do necessário.
```

```
Fluxo recomendado (filter_complex):

RTMP input ──→ FFmpeg único (decode 1×)
                  │
                  ├─ split=3 → [v0][v1][v2]
                  ├─ [v0] scale=854:480  → -map [v0] -b:v 800k  → 480p/playlist.m3u8
                  ├─ [v1] scale=1280:720 → -map [v1] -b:v 2800k → 720p/playlist.m3u8
                  └─ [v2] scale=1920:1080 → -map [v2] -b:v 5000k → 1080p/playlist.m3u8

Decode feita 1×, split em memória, 3 encodes em paralelo (CPU).
Latência: ~1× encode + ~0.3s overhead do split.
```

### 4.4 RTMP — Latência Actual

| Estágio | Tempo | Notas |
|---|---|---|
| OBS encode x264 | ~1-2s | `veryfast` preset |
| RTMP → MediaMTX | ~0.05s | localhost |
| MediaMTX → RTMP relay | ~0.1s | Pass-through |
| FFmpeg decode 3× | ~2-4s | **3 decodificações separadas** |
| FFmpeg encode 3× | ~2-4s | **3 codificações separadas** |
| Segmento HLS (2s) | ~2s | Espera pelo completo |
| Playlist update | ~0.1s | |
| hls.js liveSyncDuration | ~1-2s | 1 segmento atrás |
| Player decode | ~0.1s | |
| **Total estimado** | **~8-12s** | |
| **Total real (medido)** | **~12-18s** | Com CPU partilhado (Render free) |

---

## 5. Caminho 3: Browser MediaRecorder (Legacy)

**Ficheiros envolvidos:**
- Frontend: `src/app/live/stream/[id].tsx` (fallback quando WebRTC falha)
- Backend: `app/services/live_service.py` (push_chunk), `app/api/v1/routes/live.py`

### 5.1 Gravação e Envio de Chunks

```typescript
// src/app/live/stream/[id].tsx

const CHUNK_INTERVAL_MS = 2000;  // 2 segundos

const mediaRecorder = new MediaRecorder(stream, {
    mimeType: 'video/webm;codecs=vp8,opus',
});

mediaRecorder.ondataavailable = async (event) => {
    if (event.data.size > 0) {
        const formData = new FormData();
        formData.append('chunk', event.data, 'chunk.webm');
        await fetch(`${API_URL}/live/${liveId}/push-chunk`, {
            method: 'POST',
            headers: { 'Authorization': `Bearer ${token}` },
            body: formData,
        });
    }
};

mediaRecorder.start(CHUNK_INTERVAL_MS);  // ondataavailable a cada 2s
```

### 5.2 Backend processa chunks em fMP4 + HLS

```python
# app/services/live_service.py — push_chunk()

async def process_chunk(live_id, chunk_bytes, factory):
    """Processa chunk do MediaRecorder e gera segmentos HLS."""

    # 1. Escrever chunk temporário
    tmp = tempfile.NamedTemporaryFile(suffix=".webm", delete=False)
    tmp.write(chunk_bytes)
    tmp.close()

    # 2. FFmpeg: webm → fMP4 (init.mp4 + seg_N.m4s)
    cmd = [
        "ffmpeg", "-i", tmp.name,
        "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
        "-c:a", "aac",
        "-f", "mp4", "-movflags", "frag_custom+empty_moov",
        output_path,
    ]

    # 3. Atualizar playlist m3u8
    playlist = generate_m3u8(segments)

    # 4. Cleanup
    os.unlink(tmp.name)
```

### 5.3 MediaRecorder — Latência Actual

| Estágio | Tempo | Notas |
|---|---|---|
| MediaRecorder capture | ~0-2s | Depende do timeslice (2000ms) |
| HTTP POST /push-chunk | ~0.1-0.5s | Upload do chunk |
| Server parse + FFmpeg transcode | ~0.5-1s | webm → fMP4 |
| HLS playlist update | ~0.01s | |
| hls.js fetch + buffer | ~2-4s | |
| **Total estimado** | **~4-8s** | |

---

## 6. Reprodução no Espectador (Player)

### 6.1 Player Web — hls.js

**Ficheiro:** `src/app/live/player/[id].tsx`

```typescript
// Construção da URL HLS
const hlsUrl = `${BASE_URL.replace('/api/v1', '')}/live-hls/${id}/master.m3u8`;

// Configuração hls.js
if (HlsClass.isSupported()) {
    const hls = new HlsClass({
        lowLatencyMode: true,        // ✅ LL-HLS com partial segments
        liveSyncDuration: 1,         // ✅ 1 segmento atrás do live edge
        liveMaxLatencyDuration: 5,   // Se >5s de atraso, salta para live
        progressive: true,           // ✅ Carregamento progressivo
        backBufferLength: 10,        // ⚠️ 10s de buffer atrás (poderia ser 5)
        enableWorker: true,          // ✅ Web Worker para parsing
    });

    hls.loadSource(hlsUrl);
    hls.attachMedia(videoElement);

    // Retry automático se stream falhar
    hls.on(HlsClass.Events.ERROR, (event, data) => {
        if (data.fatal) {
            setTimeout(() => hls.loadSource(hlsUrl), 3000);
        }
    });
}
```

### 6.2 Player Nativo — expo-video

**Ficheiro:** `src/app/live/player/[id].tsx`

```typescript
// Sem configuração low-latency
const player = useVideoPlayer(
    Platform.OS !== 'web' ? { uri: hlsUrl } : null,
    (p) => {
        p.loop = false;
        // ❌ NENHUMA configuração de buffer ou latência
        // iOS AVPlayer: automaticallyWaitsToMinimizeStalling = true (default) → +5-10s
        // Android ExoPlayer: buffer ~5s default
    }
);

<VideoView player={player} style={styles.video} />
```

### 6.3 Problemas no Player

| # | Problema | Plataforma | Impacto | Solução |
|---|----------|-----------|---------|---------|
| 1 | **expo-video sem low-latency config** | iOS/Android | **+5-10s** | Configurar `preferredForwardBufferDuration` e `automaticallyWaitsToMinimizeStalling=false` via módulo nativo |
| 2 | **`backBufferLength: 10`** no hls.js | Web | +2-3s | Reduzir para `5` |
| 3 | **`liveMaxLatencyDuration: 5`** permite 5s de atraso | Web | +1-2s | Reduzir para `3` |
| 4 | **hls.js carregado como `@latest` da CDN** | Web | Risco | Fixar versão específica |

### 6.4 Configuração Recomendada do Player Web

```typescript
const hls = new HlsClass({
    lowLatencyMode: true,
    liveSyncDuration: 0.5,           // Seguir live edge a 0.5s
    liveMaxLatencyDuration: 3,       // Se >3s, saltar para live
    progressive: true,
    backBufferLength: 5,             // Max 5s de buffer atrás
    enableWorker: true,
    maxBufferLength: 4,              // Max 4s de buffer à frente
    maxMaxBufferLength: 8,           // Absoluto máximo
    startLevel: -1,                  // Auto quality
    testBandwidth: true,             // Testar bandwidth no início
});
```

---

## 7. MediaMTX — Configuração Completa

### 7.1 Config Ativa (`mediamtx/mediamtx.yml`)

```yaml
# ──── Transports ─────────────────────────────────────
rtsp: no                         # RTSP desactivado (não necessário)
rtmp: yes                        # RTMP activo para OBS
rtmpAddress: :1935               # Porta RTMP

# ──── HLS Output ────────────────────────────────────
hls: yes                         # HLS activo
hlsAddress: :8888                # Porta HLS (proxy via FastAPI)
hlsAlwaysRemux: true             # Começa a gerar HLS imediatamente
hlsVariant: lowLatency           # LL-HLS com partial segments
hlsSegmentDuration: 2s           # Duração de cada segmento
hlsPartDuration: 200ms           # Duração de cada partial segment
hlsSegmentMaxSize: 50M           # Tamanho máximo por segmento
hlsSegmentCount: 7               # Nº de segmentos na playlist (14s)
hlsDirectory: ./uploads/live-hls  # Directorio de output
hlsAllowOrigins: ["*"]           # CORS

# ──── WebRTC (WHIP/WHEP) ────────────────────────────
webrtc: yes                      # WebRTC activo
webrtcAddress: :8889             # Porta WebRTC
webrtcAdditionalHosts: ["127.0.0.1"]
webrtcAllowOrigin: "*"
webrtcICEServers2:
  - url: stun:stun.l.google.com:19302

# ──── API ────────────────────────────────────────────
api: yes                         # API de controlo
apiAddress: :9997                # Porta API

# ──── Paths ──────────────────────────────────────────
paths:
  all:
    source: publisher            # Só aceita publishers autenticados
```

### 7.2 Parâmetros HLS — O que cada um faz

```
hlsVariant: lowLatency
├── Activa LL-HLS (Low-Latency HLS)
├── Gera partial segments (fMP4)
├── Permite ao player começar a reproduzir ANTES do segmento completo
└── Usa EXT-X-PART nas playlists

hlsSegmentDuration: 2s
├── Cada segmento tem 2 segundos de conteúdo
├── Player precisa de pelo menos 1 segmento completo para começar
├── Com LL-HLS, pode começar com partials de 200ms
└── MENOR = mais responsivo, MAIOR = menos overhead

hlsPartDuration: 200ms
├── Segmentos divididos em partes de 200ms
├── Permite entrega incremental ao player
├── 10 partes = 1 segmento de 2s
└── MENOR = mais requests HTTP, MAIOR = mais latência

hlsSegmentCount: 7
├── Nº de segmentos na playlist (janela de 14s)
├── NÃO afecta latência — afecta memória e seek
└── 7 é razoável (14s de conteúdo visível)

hlsAlwaysRemux: true
├── Começa a gerar HLS imediatamente quando alguém publica
├── Sem isto, o primeiro viewer teria de esperar
└── CRÍTICO para latência inicial baixa
```

---

## 8. Parâmetros que Afetam a Latência

### 8.1 Tabela Completa

| # | Parâmetro | Local | Actual | Ideal | Impacto |
|---|----------|-------|--------|-------|---------|
| 1 | **hlsSegmentDuration** | mediamtx.yml | 2s | 2s | ✅ Já optimizado |
| 2 | **hlsPartDuration** | mediamtx.yml | 200ms | 200ms | ✅ Já optimizado |
| 3 | **hlsVariant** | mediamtx.yml | lowLatency | lowLatency | ✅ Já optimizado |
| 4 | **liveSyncDuration** | player (hls.js) | 1 | 0.5 | 🟡 Reduzir |
| 5 | **liveMaxLatencyDuration** | player (hls.js) | 5 | 3 | 🟡 Reduzir |
| 6 | **backBufferLength** | player (hls.js) | 10 | 5 | 🟡 Reduzir |
| 7 | **maxBufferLength** | player (hls.js) | não definido | 4 | 🔴 Adicionar |
| 8 | **expo-video config** | player nativo | nenhuma | preferredForwardBufferDuration=2 | 🔴 CRÍTICO |
| 9 | **FFmpeg 3× decode** | live_service.py | 3 processos | 1 com filter_complex | 🔴 CRÍTICO |
| 10 | **GOP = 60** | live_service.py | 60 | 60 | ✅ Já optimizado |
| 11 | **-tune zerolatency** | live_service.py | presente | presente | ✅ Já optimizado |
| 12 | **-preset veryfast** | live_service.py | presente | presente | ✅ Já optimizado |
| 13 | **I/O síncrono no proxy** | main.py:210 | read_bytes() | aiofiles | 🟡 Reduz overhead |
| 14 | **SecurityHeadersMiddleware** | main.py:126 | em todos os requests | apenas API | 🟡 Skip HLS |

### 8.2 Estimativa de Latência por Caminho

```
CAMINHO WHIP (Browser → WebRTC → MediaMTX → HLS → hls.js):
────────────────────────────────────────────────────────────
  WebRTC encode:              0.3s
  WebRTC → MediaMTX:          0.05s
  MediaMTX remux → HLS:       0.2s
  LL-HLS partial segment:     0.2s  (primeiro partial disponível)
  hls.js fetch + parse:       0.3s
  hls.js liveSyncDuration:    1.0s  (actual) → 0.5s (ideal)
  Video decode + render:      0.1s
  ─────────────────────────────────────────
  ACTUAL:                     ~3-5s (sem problemas de player)
  COM player nativo lento:    ~8-15s (iOS AVPlayer default)
  IDEAL (todas as optim):     ~2-3s


CAMINHO RTMP (OBS → MediaMTX → FFmpeg → HLS → Player):
────────────────────────────────────────────────────────────
  OBS encode:                 1.0s
  RTMP → MediaMTX:            0.05s
  FFmpeg decode (3×):         2.0s  (actual) → 0.5s (filter_complex)
  FFmpeg encode (3×):         2.0s  (actual) → 1.0s (filter_complex)
  Segmento HLS (2s):          2.0s
  Playlist fetch:             0.1s
  hls.js liveSyncDuration:    1.0s  (actual) → 0.5s (ideal)
  Video decode:               0.1s
  ─────────────────────────────────────────
  ACTUAL:                     ~8-12s
  IDEAL (filter_complex):     ~5-6s


CAMINHO LEGACY (Browser MediaRecorder → HTTP → HLS → Player):
────────────────────────────────────────────────────────────
  MediaRecorder timeslice:    2.0s  (2s chunks)
  HTTP POST upload:           0.3s
  Server FFmpeg transcode:    1.0s
  Segmento HLS:               2.0s
  hls.js fetch:               0.3s
  Video decode:               0.1s
  ─────────────────────────────────────────
  ACTUAL:                     ~6-8s
```

---

## 9. Diagnóstico: De 15s para 5s

### 9.1 Ranking de Impacto

| # | Causa | Impacto | Esforço | Ficheiro |
|---|-------|---------|---------|----------|
| **1** | **Player nativo (expo-video) sem config low-latency** — iOS AVPlayer bufferiza 5-10s por omissão | **+5-10s** | Médio | `live/player/[id].tsx` |
| **2** | **FFmpeg 3 processos separados** — decode do mesmo stream 3 vezes | **+2-4s** | Médio | `app/services/live_service.py:54-77` |
| **3** | **hls.js backBufferLength=10** — mantém 10s de buffer desnecessário | **+2-3s** | Baixo | `live/player/[id].tsx` |
| **4** | **WHIP path mismatch** — MediaMTX escreve em `live/{id}/`, frontend pede `{id}/` | **?s** (pode falhar) | Baixo | `mediamtx.yml` + `main.py` |
| **5** | **I/O síncrono no proxy HLS** — `read_bytes()` bloqueia event loop por segmento | **+0.1-1ms/req** | Baixo | `main.py:210` |
| **6** | **SecurityHeadersMiddleware em todos os requests** — CSP computation em cada .ts/.m3u8 | **+0.5-2ms/req** | Baixo | `main.py:126-149` |

### 9.2 Caminho para ≤5s

```
COM O QUE TEMOS HOJE (15s):
─────────────────────────────
  WHIP path:    3-4s (teórico) + 5-10s (player nativo) = 8-14s  ❌
  RTMP path:    8-12s (FFmpeg 3×) + 0-3s (player) = 8-15s      ❌
  Legacy path:  6-8s + 0-3s (player) = 6-11s                    ❌

COM AS OTIMIZAÇÕES (≤5s):
─────────────────────────────
  WHIP path:    2-3s (MediaMTX LL-HLS) + 0.5-1s (player optim) = 3-4s  ✅
  RTMP path:    5-6s (FFmpeg filter_complex) + 0.5-1s (player) = 5-6s   ✅ (margem)
  Legacy path:  4-5s + 0.5-1s = 5-6s                                     ✅ (margem)
```

---

## 10. Plano de Ação Detalhado

### Fase 1 — Quick Wins (impacto imediato, esforço baixo)

#### 1.1 Reduzir backBufferLength no hls.js

**Ficheiro:** `src/app/live/player/[id].tsx`

```typescript
// ANTES
const hls = new HlsClass({
    backBufferLength: 10,
    liveMaxLatencyDuration: 5,
});

// DEPOIS
const hls = new HlsClass({
    backBufferLength: 5,
    liveMaxLatencyDuration: 3,
    maxBufferLength: 4,
});
```

**Impacto:** -2-3s | **Esforço:** 2 min

#### 1.2 Corrigir WHIP path mismatch

**Ficheiro:** `mediamtx/mediamtx.yml`

```yaml
# ANTES — MediaMTX escreve em uploads/live-hls/live/{id}/
# (o prefixo "live/" depende do path name no MediaMTX)

# DEPOIS — Forçar escrita directa em {hlsDirectory}/{id}/
paths:
  "~^(?<id>[a-f0-9-]+)$":
    hlsDirectory: "./uploads/live-hls/{id}"
```

**Impacto:** Corrige path potencialmente quebrado | **Esforço:** 5 min

#### 1.3 I/O assíncrono no proxy HLS

**Ficheiro:** `main.py:209-210`

```python
# ANTES (bloqueia event loop)
return Response(content=file_path.read_bytes(), media_type=_hls_mime(path))

# DEPOIS (async, não bloqueia)
async with aiofiles.open(file_path, "rb") as f:
    content = await f.read()
return Response(content=content, media_type=_hls_mime(path))
```

**Impacto:** Reduz overhead por request | **Esforço:** 5 min

#### 1.4 Skip SecurityHeadersMiddleware para HLS

**Ficheiro:** `main.py:126-149`

```python
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Skip headers para requests HLS (segmentos .ts/.m4s/.m3u8)
        if request.url.path.startswith("/live-hls/"):
            return await call_next(request)
        response = await call_next(request)
        # ... existing headers ...
        return response
```

**Impacto:** -0.5-2ms por segmento HLS | **Esforço:** 2 min

### Fase 2 — Player Nativo Low-Latency (impacto alto)

#### 2.1 Configurar low-latency no expo-video (iOS)

**Ficheiro:** `src/app/live/player/[id].tsx`

Para iOS, é necessário usar um módulo nativo ou `expo-av` em vez de `expo-video` para configurar `AVPlayer`:

```typescript
// Opção A: Usar expo-av com configuração nativa
import { Video, AVPlaybackStatus } from 'expo-av';

// No componente:
const videoRef = useRef<Video>(null);

useEffect(() => {
    if (videoRef.current && Platform.OS === 'ios') {
        // expo-av expõe _nativePlayer para configuração avançada
        // preferredForwardBufferDuration = 2 segundos
        // automaticallyWaitsToMinimizeStalling = false
    }
}, []);

// Opção B: Usar react-native-video (mais controlado)
// npm install react-native-video
// Permite: maxBufferMs, preferredForwardBufferDuration, etc.
```

**Para Android (ExoPlayer):**
```typescript
// ExoPlayer permite configurar buffer via manifest
// maxBufferMs, bufferForPlaybackMs, bufferForPlaybackAfterRebufferMs
```

**Impacto:** -5-10s (iOS) | **Esforço:** Médio (pode exigir módulo nativo)

### Fase 3 — FFmpeg filter_complex (impacto alto, para RTMP)

#### 3.1 Substituir 3 processos por 1 com filter_complex

**Ficheiro:** `app/services/live_service.py`

```python
# ANTES — 3 processos FFmpeg separados:
#   ffmpeg -i rtmp://... -vf scale=854:480 ... 480p/playlist.m3u8
#   ffmpeg -i rtmp://... -vf scale=1280:720 ... 720p/playlist.m3u8
#   ffmpeg -i rtmp://... -vf scale=1920:1080 ... 1080p/playlist.m3u8

# DEPOIS — 1 processo FFmpeg com filter_complex:
cmd = [
    "ffmpeg",
    "-fflags", "nobuffer",
    "-flags", "low_delay",
    "-probesize", "100000",
    "-analyzeduration", "500000",
    "-i", f"rtmp://127.0.0.1:1935/{live_id}",
    "-filter_complex",
        "[0:v]split=3[v0][v1][v2];"
        "[v0]scale=854:480[v0out];"
        "[v1]scale=1280:720[v1out];"
        "[v2]scale=1920:1080[v2out]",
    "-map", "[v0out]", "-map", "0:a",
        "-c:v:0", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
        "-crf", "23", "-g", "60", "-keyint_min", "60",
        "-force_key_frames", "expr:gte(t,n_forced*2)",
        "-b:v:0", "800k", "-c:a", "aac", "-b:a", "128k",
        "-var_stream_map", "v:0,a:0,name:480p",
    "-map", "[v1out]", "-map", "0:a",
        "-c:v:1", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
        "-crf", "23", "-g", "60", "-keyint_min", "60",
        "-force_key_frames", "expr:gte(t,n_forced*2)",
        "-b:v:1", "2800k", "-c:a", "aac", "-b:a", "128k",
        "-var_stream_map", "v:1,a:1,name:720p",
    "-map", "[v2out]", "-map", "0:a",
        "-c:v:2", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
        "-crf", "23", "-g", "60", "-keyint_min", "60",
        "-force_key_frames", "expr:gte(t,n_forced*2)",
        "-b:v:2", "5000k", "-c:a", "aac", "-b:a", "128k",
        "-var_stream_map", "v:2,a:2,name:1080p",
    "-hls_time", "2",
    "-hls_flags", "independent_segments+temp_file",
    "-hls_playlist_type", "event",
    "-master_pl_name", "master.m3u8",
    f"{hls_dir}/%v/playlist.m3u8",
]
```

**Impacto:** -2-4s (1 decode em vez de 3) | **Esforço:** Médio

### Fase 4 — Alternativa WebRTC Puro (ultra-baixa latência)

#### 4.1 Usar WHEP para playback em vez de HLS

Em vez de converter WebRTC → HLS → player, usar WHEP para manter WebRTC até ao viewer:

```
Browser (WebRTC publish) → MediaMTX → Browser (WebRTC play via WHEP)
                                       latência: ~0.5-1s
```

```typescript
// No player, em vez de hls.js:
const pc = new RTCPeerConnection({
    iceServers: [{ urls: 'stun:stun.l.google.com:19302' }],
});

// Pedir WHEP offer ao MediaMTX
const resp = await fetch(`http://localhost:8889/${liveId}/whep`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/sdp' },
    body: '',
});

const answerSdp = await resp.text();
await pc.setRemoteDescription({ type: 'answer', sdp: answerSdp });

// Adicionar track ao player
pc.ontrack = (event) => {
    videoElement.srcObject = event.streams[0];
};
```

**Impacto:** Latência ~0.5-1s (máxima) | **Esforço:** Alto (nova feature)

---

## Resumo Final

### Latência Actual vs Objectivo

| Caminho | Actual | Objectivo | Diferença |
|---------|--------|-----------|-----------|
| WHIP → hls.js (web) | 8-12s | **3-4s** | -5-8s |
| WHIP → expo-video (iOS) | 12-15s | **3-4s** | -8-11s |
| RTMP → hls.js (web) | 12-18s | **5-6s** | -6-12s |
| RTMP → expo-video (iOS) | 15-20s | **5-6s** | -9-14s |
| MediaRecorder → hls.js | 6-10s | **5-6s** | -1-4s |

### Melhorias por Prioridade

| Prioridade | Mudança | Impacto | Esforço |
|-----------|---------|---------|---------|
| 🔴 1 | Configurar low-latency no player nativo | -5-10s | Médio |
| 🔴 2 | hls.js: backBuffer=5, liveSync=0.5, maxBuffer=4 | -2-3s | Baixo |
| 🔴 3 | FFmpeg filter_complex (1 decode em vez de 3) | -2-4s | Médio |
| 🟡 4 | Corrigir WHIP path mismatch | Corrige bugs | Baixo |
| 🟡 5 | I/O assíncrono no proxy HLS | -0.1-1ms/req | Baixo |
| 🟡 6 | Skip middleware para HLS segments | -0.5-2ms/req | Baixo |
| 🟢 7 | WHEP playback (WebRTC end-to-end) | -0.5-1s total | Alto |
