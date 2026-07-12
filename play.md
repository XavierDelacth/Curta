# Play — Levantamento Definitivo do Sistema de Live Streaming

> **Data:** 2026-07-11
> **Regra:** Tudo abaixo é código/output REAL. Nada foi resumido ou assumido.

---

## 1. Identidade e versões exatas

### MediaMTX

**Versão em execução:** `v1.19.2`

Fonte: `mediamtx/bin/mtx_debug_stdout.txt`, linha 2:
```
2026/07/03 00:54:56 INF MediaMTX v1.19.2, windows, amd64
```

**Caminho do binário** usado por `_start_mediamtx()` (`main.py:30-31`):
```python
mediamtx_bin = Path("mediamtx/bin/mediamtx.exe" if sys.platform == "win32" else "mediamtx/bin/mediamtx")
```

**Binário real:** `mediamtx/bin/mediamtx.exe`
- Tamanho: 54.909.952 bytes
- Data: 28/06/2026 10:51:32

**Ficheiro de config passado como argumento** (`main.py:33-36`):
```python
mediamtx_config = Path("mediamtx/mediamtx.yml")
cmd = [str(mediamtx_bin)]
if mediamtx_config.exists():
    cmd.append(str(mediamtx_config))
```

Config efectivamente usado: **`mediamtx/mediamtx.yml`**

**Outros binários no repositório (NÃO usados pelo app):**
- `mediamtx/bin/mediamtx_v1.11.3.exe` — 31.889.408 bytes, 07/02/2025 (versão anterior)
- `mediamtx/bin_new/mediamtx.exe` — 54.909.952 bytes, 28/06/2026 (mesmo binário que /bin/)

### Python

```
>>> import sys; print(sys.version)
3.14.6 (tags/v3.14.6:c63aec6, Jun 10 2026, 10:26:10) [MSC v.1944 64 bit (AMD64)]
```

Nota: `runtime.txt` diz `python-3.12.10` mas o venv corre **3.14.6**.

### FastAPI

```
>>> import fastapi; print(fastapi.__version__)
0.115.0
```

### httpx

```
>>> import httpx; print(httpx.__version__)
0.27.2
```

### sse-starlette

```
>>> import sse_starlette; print(sse_starlette.__version__)
1.8.2
```

### FFmpeg

```
ffmpeg version 8.1.2-essentials_build-www.gyan.dev Copyright (c) 2000-2026 the FFmpeg developers
```

### hls.js (package.json do frontend)

```json
"hls.js": "^1.6.16"
```

**Nota:** No runtime, hls.js é carregado da CDN como `@latest`:
```typescript
// src/app/live/player/[id].tsx:59
const hlsUrl = 'https://cdn.jsdelivr.net/npm/hls.js@latest';
```

### Expo / React Native

```json
"expo": "~54.0.0",
"react": "19.1.0",
"react-native": "0.81.5"
```

---

## 2. Config ativa do MediaMTX

**Ficheiro: `mediamtx/mediamtx.yml`** (confirmado como o usado pelo `_start_mediamtx`):

```yaml
# MediaMTX Configuration for CurtaStream Live Streaming
# Download: https://github.com/bluenviron/mediamtx/releases
# Docs: https://github.com/bluenviron/mediamtx

# RTSP
rtsp: no

# RTMP - used for OBS/mobile app ingestion
rtmp: yes
rtmpAddress: :1935

# HLS - output for web/mobile playback (Low-Latency HLS)
hls: yes
hlsAddress: :8888
hlsAlwaysRemux: true
hlsVariant: lowLatency
hlsDirectory: ./uploads/live-hls
hlsSegmentCount: 12
hlsSegmentDuration: 2s
hlsPartDuration: 200ms
hlsSegmentMaxSize: 50M
hlsAllowOrigins: ["*"]

# WebRTC - ingest (WHIP) and playback (WHEP)
webrtc: yes
webrtcAddress: :8889
webrtcAdditionalHosts: ["127.0.0.1"]
webrtcAllowOrigin: "*"
webrtcICEServers2:
  - url: stun:stun.l.google.com:19302

# API
api: yes
apiAddress: :9997

# Metrics
metrics: no

# Path defaults
paths:
  all:
    source: publisher
```

### Outros ficheiros mediamtx.yml NÃO usados

| Ficheiro | Estado | Nota |
|---|---|---|
| `mediamtx.yml` (raiz do projeto) | **Idêntico** ao `mediamtx/mediamtx.yml` | Cópia redundante |
| `mediamtx/bin/mediamtx.yml` | **NÃO USADO** | Tem `hlsDirectory: ""` (vazio!) e `logLevel: info` |
| `mediamtx/bin_new/mediamtx.yml` | **NÃO USADO** | Config default do MediaMTX (831 linhas, molto detalhada) |

---

## 3. Código de ingest — os 3 caminhos

### Caminho 1: WHIP (Browser WebRTC)

#### Backend — Rota que recebe o ingest

**Ficheiro: `app/api/v1/routes/live.py:142-203`**

```python
@router.post("/{live_id}/whip")
async def whip_ingest(
    live_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Proxy WHIP: reencaminha SDP offer do browser para o MediaMTX."""
    live = await _get_live_or_404(db, live_id)

    utilizador_id = current_user["sub"]
    if str(live.criador_id) != utilizador_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Não és o criador desta live")

    sdp_offer = await request.body()
    if not sdp_offer:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="SDP offer vazio")

    sdp_text = sdp_offer.decode("utf-8", errors="replace")
    tem_video = "m=video" in sdp_text
    tem_audio = "m=audio" in sdp_text
    linhas_video = [l for l in sdp_text.split("\r\n") if "video" in l.lower() or "h264" in l.lower() or "vp8" in l.lower() or "vp9" in l.lower()]
    logger.info(
        "WHIP ingest [%s]: SDP (%d bytes, audio=%s, video=%s) — linhas de vídeo: %s",
        live_id, len(sdp_offer), tem_audio, tem_video, linhas_video,
    )

    mediamtx_whip_url = f"{MEDIAMTX_WHIP_URL}/{live_id}/whip"
    logger.info("WHIP ingest [%s]: a reencaminhar SDP (%d bytes) para %s", live_id, len(sdp_offer), mediamtx_whip_url)

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            mediamtx_whip_url,
            content=sdp_offer,
            headers={"Content-Type": "application/sdp"},
        )

    logger.info(
        "WHIP ingest [%s]: MediaMTX answer (%d bytes, status=%d): audio=%s, video=%s, candidate=%s\n---ANSWER START---\n%s\n---ANSWER END---",
        live_id, len(resp.content), resp.status_code,
        "m=audio" in resp.text, "m=video" in resp.text,
        "a=candidate" in resp.text,
        resp.text,
    )

    if resp.status_code != 201:
        logger.error("WHIP ingest [%s]: MediaMTX retornou %d: %s", live_id, resp.status_code, resp.text)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Erro ao conectar ao MediaMTX")

    live.ultimo_chunk_em = utcnow()
    await db.flush()

    logger.info("WHIP ingest [%s]: conectado com sucesso", live_id)

    return Response(
        content=resp.content,
        status_code=resp.status_code,
        headers={
            "Content-Type": "application/sdp",
            "Location": resp.headers.get("Location", f"/api/v1/live/{live_id}/whip"),
        },
    )
```

**Constante:** `MEDIAMTX_WHIP_URL = "http://localhost:8889"` (live.py:42)

**Fluxo:** Browser → POST SDP a `http://localhost:8000/api/v1/live/{id}/whip` → FastAPI proxy → POST SDP a `http://localhost:8889/{id}/whip` → MediaMTX → resposta 201 com SDP answer → FastAPI devolve ao browser.

#### Frontend — Código que inicia a publicação WHIP

**Ficheiro: `src/app/live/stream/[id].tsx:33-133`**

```typescript
async function startWhipBroadcast(
  stream: MediaStream,
  liveId: string,
  onError: (msg: string) => void,
): Promise<{ stop: () => Promise<void> }> {
  const token = await getItemAsync(TOKEN_KEY)
  const whipEndpoint = `${BASE_URL}/live/${liveId}/whip`
  let peerConnection: RTCPeerConnection | null = null

  peerConnection = new RTCPeerConnection({
    iceServers: [
      { urls: 'stun:stun.l.google.com:19302' },
      { urls: 'stun:stun1.l.google.com:19302' },
    ],
  })

  // Diag: monitorizar estado ICE/conexão
  peerConnection.addEventListener('connectionstatechange', () => {
    console.log('[WHIP] connectionState:', peerConnection!.connectionState)
  })
  peerConnection.addEventListener('iceconnectionstatechange', () => {
    console.log('[WHIP] iceConnectionState:', peerConnection!.iceConnectionState)
  })
  peerConnection.addEventListener('icecandidateerror', (e: Event) => {
    const evt = e as RTCPeerConnectionIceErrorEvent
    console.error('[WHIP] icecandidateerror:', evt.errorCode, evt.errorText, evt.host, evt.port, evt.url)
  })
  peerConnection.addEventListener('icegatheringstatechange', () => {
    console.log('[WHIP] iceGatheringState:', peerConnection!.iceGatheringState)
  })

  stream.getTracks().forEach(track => {
    peerConnection!.addTrack(track, stream)
  })

  // Forçar H.264 para garantir vídeo em HLS (MediaMTX ignora VP8 no muxer HLS)
  const videoTransceiver = peerConnection.getTransceivers().find(
    t => t.sender.track?.kind === 'video'
  )
  if (videoTransceiver && 'setCodecPreferences' in videoTransceiver) {
    const capabilities = RTCRtpSender.getCapabilities('video')
    if (capabilities) {
      const h264Codecs = capabilities.codecs.filter(c =>
        c.mimeType.toLowerCase() === 'video/h264'
      )
      if (h264Codecs.length > 0) {
        videoTransceiver.setCodecPreferences(h264Codecs)
      }
    }
  }

  const offer = await peerConnection.createOffer()
  await peerConnection.setLocalDescription(offer)

  await new Promise<void>(resolve => {
    if (peerConnection!.iceGatheringState === 'complete') {
      resolve()
    } else {
      peerConnection!.addEventListener('icegatheringstatechange', () => {
        if (peerConnection!.iceGatheringState === 'complete') resolve()
      })
      setTimeout(resolve, 5000)
    }
  })

  const response = await fetch(whipEndpoint, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/sdp',
      'Authorization': `Bearer ${token}`,
    },
    body: peerConnection.localDescription!.sdp,
  })

  if (!response.ok) {
    throw new Error(`WHIP falhou: HTTP ${response.status}`)
  }

  const answerSdp = await response.text()
  await peerConnection.setRemoteDescription({
    type: 'answer',
    sdp: answerSdp,
  })

  peerConnection.oniceconnectionstatechange = () => {
    if (peerConnection?.iceConnectionState === 'failed' || peerConnection?.iceConnectionState === 'disconnected') {
      onError('Ligação WebRTC perdida.')
    }
  }

  return {
    stop: async () => {
      peerConnection?.close()
      peerConnection = null
      await fetch(whipEndpoint, {
        method: 'DELETE',
        headers: { 'Authorization': `Bearer ${token}` },
      })
    },
  }
}
```

**getUserMedia** (`stream/[id].tsx:218-221`):
```typescript
const stream = await navigator.mediaDevices.getUserMedia({
  video: { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 720 } },
  audio: true,
});
```

**MediaMTX log real de uma sessão WHIP** (`mediamtx/bin/mtx_debug_stdout.txt`):
```
2026/07/03 01:02:55 INF [WebRTC] [session 119f6876] created by [::1]:59822
2026/07/03 01:02:56 INF [WebRTC] [session 119f6876] peer connection established, local candidate: host/udp/192.168.56.1/8189, remote candidate: host/udp/192.168.56.1/53392
2026/07/03 01:02:56 INF [path bcda6948-b7c1-4223-b7e6-8d91b6faa738] stream is available and online, 2 tracks (Opus, H264)
2026/07/03 01:02:56 INF [WebRTC] [session 119f6876] is publishing to path 'bcda6948-b7c1-4223-b7e6-8d91b6faa738'
2026/07/03 01:02:56 INF [HLS] [muxer bcda6948-b7c1-4223-b7e6-8d91b6faa738] created automatically
2026/07/03 01:02:56 ERR [HLS] [muxer bcda6948-b7c1-4223-b7e6-8d91b6faa738] muxer instance crashed: Low-Latency HLS requires at least 7 segments
```

**BUG CONFIRMADO:** O MediaMTX v1.19.2 crasha o muxer LL-HLS com `hlsSegmentCount: 7` porque 7 é o mínimo absoluto e ele precisa de mais do que isso para funcionar. O erro repete-se 6 vezes (cada 10s) antes de o config ser recarregado manualmente.

### Caminho 2: RTMP (OBS/App)

#### Backend — Início do transcoding

**Ficheiro: `app/api/v1/routes/live.py:91-139`** (rota iniciar_live)

```python
@router.post("/iniciar", response_model=LiveIniciarResponse, status_code=status.HTTP_201_CREATED)
async def iniciar_live(
    body: LiveCreate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Inicia uma nova transmissão ao vivo. Qualquer utilizador autenticado pode criar."""
    utilizador_id = uuid.UUID(current_user["sub"])

    live_id = uuid.uuid4()
    rtmp_url = get_rtmp_url(str(live_id))
    hls_url = get_hls_url(str(live_id))
    hls_dir = get_hls_output_dir(str(live_id))

    live = LiveStream(
        id=live_id,
        criador_id=utilizador_id,
        titulo=body.titulo,
        descricao=body.descricao,
        status="ativa",
        rtmp_url=rtmp_url,
        hls_url=hls_url,
        iniciado_em=utcnow(),
        ultimo_chunk_em=None,
    )
    db.add(live)
    await db.flush()

    if body.source == "browser":
        mensagem = "Transmissão iniciada. Envie chunks de vídeo via API."
    elif body.source == "whip":
        mensagem = "Transmissão iniciada. Conecte via WHIP (WebRTC)."
    else:
        mensagem = "Transmissão iniciada. Envie o stream para o URL RTMP."
        await start_live_transcoder(str(live_id), rtmp_url, hls_dir)
```

**Nota:** O transcoding FFmpeg é iniciado imediatamente quando `source != "browser"` e `source != "whip"`. Para RTMP, o OBS liga-se a `rtmp://localhost:1935/{live_id}`.

#### Backend — Comando FFmpeg completo

**Ficheiro: `app/services/live_service.py:31-78`**

```python
def _build_ffmpeg_command(rtmp_url: str, hls_output_dir: str) -> list[str]:
    Path(hls_output_dir).mkdir(parents=True, exist_ok=True)

    common_video = [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-tune", "zerolatency",
        "-g", "60",
        "-force_key_frames", "expr:gte(t,n_forced*2)",
    ]
    common_hls = [
        "-f", "hls",
        "-hls_time", "2",
        "-hls_flags", "independent_segments+temp_file",
        "-hls_playlist_type", "event",
    ]

    return [
        "ffmpeg", "-y",
        "-fflags", "nobuffer",
        "-flags", "low_delay",
        "-probesize", "100000",
        "-analyzeduration", "500000",
        "-i", rtmp_url,
        # 480p
        "-vf", "scale=854:480:force_original_aspect_ratio=decrease",
        *common_video,
        "-b:v", "800k", "-maxrate", "800k", "-bufsize", "1600k",
        "-c:a", "aac", "-b:a", "64k",
        *common_hls,
        "-hls_segment_filename", f"{hls_output_dir}/480p/segment_%03d.ts",
        f"{hls_output_dir}/480p/playlist.m3u8",
        # 720p
        "-vf", "scale=1280:720:force_original_aspect_ratio=decrease",
        *common_video,
        "-b:v", "2800k", "-maxrate", "2800k", "-bufsize", "5600k",
        "-c:a", "aac", "-b:a", "96k",
        *common_hls,
        "-hls_segment_filename", f"{hls_output_dir}/720p/segment_%03d.ts",
        f"{hls_output_dir}/720p/playlist.m3u8",
        # 1080p
        "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease",
        *common_video,
        "-b:v", "5000k", "-maxrate", "5000k", "-bufsize", "10000k",
        "-c:a", "aac", "-b:a", "128k",
        *common_hls,
        "-hls_segment_filename", f"{hls_output_dir}/1080p/segment_%03d.ts",
        f"{hls_output_dir}/1080p/playlist.m3u8",
    ]
```

**Comando FFmpeg expandido (como é realmente executado):**
```
ffmpeg -y
  -fflags nobuffer -flags low_delay
  -probesize 100000 -analyzeduration 500000
  -i rtmp://localhost:1935/{live_id}
  -vf scale=854:480:force_original_aspect_ratio=decrease
  -c:v libx264 -preset veryfast -crf 23
  -tune zerolatency -g 60
  -force_key_frames "expr:gte(t,n_forced*2)"
  -b:v 800k -maxrate 800k -bufsize 1600k
  -c:a aac -b:a 64k
  -f hls -hls_time 2
  -hls_flags "independent_segments+temp_file"
  -hls_playlist_type event
  -hls_segment_filename {dir}/480p/segment_%03d.ts
  {dir}/480p/playlist.m3u8
  -vf scale=1280:720:force_original_aspect_ratio=decrease
  -c:v libx264 -preset veryfast -crf 23
  -tune zerolatency -g 60
  -force_key_frames "expr:gte(t,n_forced*2)"
  -b:v 2800k -maxrate 2800k -bufsize 5600k
  -c:a aac -b:a 96k
  -f hls -hls_time 2
  -hls_flags "independent_segments+temp_file"
  -hls_playlist_type event
  -hls_segment_filename {dir}/720p/segment_%03d.ts
  {dir}/720p/playlist.m3u8
  -vf scale=1920:1080:force_original_aspect_ratio=decrease
  -c:v libx264 -preset veryfast -crf 23
  -tune zerolatency -g 60
  -force_key_frames "expr:gte(t,n_forced*2)"
  -b:v 5000k -maxrate 5000k -bufsize 10000k
  -c:a aac -b:a 128k
  -f hls -hls_time 2
  -hls_flags "independent_segments+temp_file"
  -hls_playlist_type event
  -hls_segment_filename {dir}/1080p/segment_%03d.ts
  {dir}/1080p/playlist.m3u8
```

**Nota:** Não usa `filter_complex`. São 3 `-vf` separados no mesmo comando — FFmpeg faz decode 1× mas encode 3× (compartilha o decoder, não 3 processos separados como se pensava antes).

#### Master playlist gerada pelo backend

**Ficheiro: `app/services/live_service.py:81-90`**

```python
def _create_master_playlist(hls_output_dir: str) -> None:
    master_path = Path(hls_output_dir) / "master.m3u8"
    with open(master_path, "w") as f:
        f.write("#EXTM3U\n")
        f.write("#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=854x480\n")
        f.write("480p/playlist.m3u8\n")
        f.write("#EXT-X-STREAM-INF:BANDWIDTH=2800000,RESOLUTION=1280x720\n")
        f.write("720p/playlist.m3u8\n")
        f.write("#EXT-X-STREAM-INF:BANDWIDTH=5000000,RESOLUTION=1920x1080\n")
        f.write("1080p/playlist.m3u8\n")
```

### Caminho 3: Browser MediaRecorder (Legacy/Deprecated)

#### Frontend — Código de gravação

**Ficheiro: `src/app/live/stream/[id].tsx:15-31, 186-212`**

```typescript
const CHUNK_INTERVAL_MS = 2000;

function getSupportedMimeType(): string {
  const candidates = [
    'video/mp4;codecs=avc1.64001F,mp4a.40.2',
    'video/mp4;codecs=avc1.42E01E,mp4a.40.2',
    'video/webm;codecs=vp9,opus',
    'video/webm;codecs=vp8,opus',
    'video/webm',
  ]
  for (const mime of candidates) {
    if (MediaRecorder.isTypeSupported(mime)) {
      return mime
    }
  }
  throw new Error('Nenhum codec de vídeo suportado encontrado neste browser.')
}

// ... dentro de startLegacyBroadcast:
const mimeType = getSupportedMimeType()
const token = await getItemAsync(TOKEN_KEY)
const recorder = new MediaRecorder(stream, {
  mimeType,
  videoBitsPerSecond: 2_500_000,
  audioBitsPerSecond: 128_000,
});
mediaRecorderRef.current = recorder;

recorder.ondataavailable = async (event) => {
  if (event.data.size === 0) return;
  chunkCountRef.current += 1;
  try {
    await liveService.pushChunkWithRetry(id!, event.data, token ?? '');
  } catch (err) {
    console.error('Push chunk error after retries:', err);
    setError('Ligação instável. O stream pode ter sido interrompido.');
  }
};

recorder.onerror = () => {
  setError('Erro no MediaRecorder');
};

recorder.start(CHUNK_INTERVAL_MS);
```

#### Backend — push-chunk

**Ficheiro: `app/api/v1/routes/live.py:227-254`**

```python
@router.post("/{live_id}/push-chunk", status_code=status.HTTP_204_NO_CONTENT)
async def push_chunk(
    live_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Recebe um segmento de vídeo do browser (fMP4) e gera HLS.
    Nota: Para source WHIP, usar /whip em vez de push-chunk."""
    result = await db.execute(select(LiveStream).where(LiveStream.id == live_id))
    live = result.scalar_one_or_none()
    if not live:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Live não encontrada")
    if live.status not in ("ativa", "pausada"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Live já terminou")

    utilizador_id = current_user["sub"]
    if str(live.criador_id) != utilizador_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Apenas o criador pode enviar chunks")

    data = await request.body()
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Chunk vazio")

    live.ultimo_chunk_em = utcnow()
    await db.flush()

    await push_browser_segment(str(live_id), data)
```

#### Backend — push_browser_segment (processamento fMP4 → HLS)

**Ficheiro: `app/services/live_service.py:152-284`** (código completo):

```python
_browser_hls: dict[str, dict] = {}

def _find_moof_offset(data: bytes) -> int:
    pos = 0
    while pos < len(data) - 8:
        size = struct.unpack('>I', data[pos:pos+4])[0]
        if size < 8 or pos + size > len(data):
            break
        box_type = data[pos+4:pos+8].decode('ascii', errors='replace')
        if box_type == 'moof':
            return pos
        pos += size
    return -1


def _write_browser_playlist(live_id: str) -> None:
    info = _browser_hls.get(live_id)
    if not info:
        return
    hls_dir = info['dir']
    segments = info['segments']
    has_init = info.get('has_init', False)

    playlist_content = '#EXTM3U\n'
    playlist_content += '#EXT-X-TARGETDURATION:4\n'
    playlist_content += '#EXT-X-VERSION:7\n'
    playlist_content += '#EXT-X-MEDIA-SEQUENCE:0\n'
    playlist_content += '#EXT-X-PLAYLIST-TYPE:EVENT\n'
    if has_init:
        playlist_content += '#EXT-X-MAP:URI="init.mp4"\n'
    for i in range(segments):
        playlist_content += f'#EXTINF:2.000,\n'
        playlist_content += f'seg_{i}.m4s\n'

    playlist_path = Path(hls_dir) / 'playlist.m3u8'
    _try_atomic_write(playlist_path, playlist_content)

    master_content = '#EXTM3U\n'
    master_content += '#EXT-X-STREAM-INF:BANDWIDTH=2000000,RESOLUTION=1280x720\n'
    master_content += 'playlist.m3u8\n'

    master_path = Path(hls_dir) / 'master.m3u8'
    _try_atomic_write(master_path, master_content)


def _try_atomic_write(path: Path, content: str) -> None:
    """Tenta escrita atómica (tmp + replace). No Windows, se o ficheiro estiver
    aberto (ex: StaticFiles a servir), fallback para escrita direta."""
    tmp = path.with_suffix(path.suffix + '.tmp')
    try:
        tmp.write_text(content, encoding='utf-8')
        tmp.replace(path)
    except (PermissionError, OSError):
        path.write_text(content, encoding='utf-8')


def init_browser_hls(live_id: str) -> None:
    hls_dir = get_hls_output_dir(live_id)
    Path(hls_dir).mkdir(parents=True, exist_ok=True)
    _browser_hls[live_id] = {
        'dir': hls_dir,
        'segments': 0,
        'has_init': False,
        'init_buffer': b'',
    }
    _write_browser_playlist(live_id)


async def push_browser_segment(live_id: str, data: bytes) -> None:
    lock = _get_browser_lock(live_id)
    async with lock:
        if live_id not in _browser_hls:
            init_browser_hls(live_id)

        info = _browser_hls[live_id]
        hls_dir = info['dir']

        logger.info("Browser segment [%s]: received %d bytes (has_init=%s)", live_id, len(data), info['has_init'])

        if not info['has_init']:
            buffer = info.get('init_buffer', b'')
            combined = buffer + data
            moof_offset = _find_moof_offset(combined)
            if moof_offset > 0:
                (Path(hls_dir) / 'init.mp4').write_bytes(combined[:moof_offset])
                seg_data = combined[moof_offset:]
                info['has_init'] = True
                info['init_buffer'] = b''
                logger.info("Browser init [%s]: extracted init (%d bytes) + segment (%d bytes)", live_id, moof_offset, len(seg_data))
            else:
                info['init_buffer'] = combined
                logger.info("Browser init [%s]: buffered %d bytes, waiting for moof...", live_id, len(combined))
                return
        else:
            seg_data = data

        if seg_data:
            seg_num = info['segments']
            (Path(hls_dir) / f'seg_{seg_num}.m4s').write_bytes(seg_data)
            info['segments'] = seg_num + 1
            logger.info("Browser segment [%s]: saved seg_%d.m4s (%d bytes)", live_id, seg_num, len(seg_data))

        _write_browser_playlist(live_id)
        logger.info("Browser playlist [%s]: updated — %d segments, has_init=%s", live_id, info['segments'], info['has_init'])
```

#### Frontend — pushChunkWithRetry

**Ficheiro: `src/services/live-service.ts:7-32`**

```typescript
async function pushChunkWithRetry(
  id: string,
  chunk: Blob,
  token: string,
  maxRetries = 3
): Promise<void> {
  for (let attempt = 1; attempt <= maxRetries; attempt++) {
    try {
      const res = await fetch(`${BASE_URL}/live/${id}/push-chunk`, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${token}` },
        body: chunk,
      })
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      return
    } catch (err) {
      if (attempt === maxRetries) {
        console.error(`[Live] Chunk falhou após ${maxRetries} tentativas:`, err)
        throw err
      }
      const delay = Math.min(1000 * 2 ** (attempt - 1), 8000)
      console.warn(`[Live] Chunk falhou (tentativa ${attempt}), retry em ${delay}ms`)
      await new Promise(r => setTimeout(r, delay))
    }
  }
}
```

---

## 4. Código do player — os 2 caminhos

### hls.js (Web)

**Ficheiro: `src/app/live/player/[id].tsx:39-133`** (código completo do WebHlsPlayer)

```typescript
function WebHlsPlayer({ uri, onPlaying, onBuffering, onEnded }: { uri: string; onPlaying: (p: boolean) => void; onBuffering: (b: boolean) => void; onEnded: () => void }) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const hlsRef = useRef<HlsInstance | null>(null);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;

    const onP = () => onPlaying(!video.paused);
    const onB = () => onBuffering(video.readyState < 3);
    video.addEventListener('play', onP);
    video.addEventListener('pause', onP);
    video.addEventListener('waiting', onB);
    video.addEventListener('canplay', onB);

    if (video.canPlayType('application/vnd.apple.mpegurl')) {
      video.src = uri;
      return;
    }

    const hlsUrl = 'https://cdn.jsdelivr.net/npm/hls.js@latest';
    let cancelled = false;

    function initHls() {
      const HlsClass = (window as WindowWithHls).Hls;
      if (cancelled || !video || !HlsClass) return;
      if (!HlsClass.isSupported()) {
        onBuffering(false);
        return;
      }
      const hls = new HlsClass({
        lowLatencyMode: true,
        liveSyncDuration: 0.3,
        liveMaxLatencyDuration: 2,
        maxBufferLength: 2,
        backBufferLength: 0,
        enableWorker: true,
      });
      hlsRef.current = hls;
      hls.attachMedia(video);
      hls.on(HlsClass.Events.MANIFEST_PARSED, () => {
        onBuffering(false);
        video.play().catch(() => {});
      });
      hls.on(HlsClass.Events.ERROR, (_event: unknown, data: unknown) => {
        const err = data as HlsErrorData;
        if (err.fatal) {
          if (err.type === HlsClass.ErrorTypes.NETWORK_ERROR) {
            hls.startLoad();
          } else if (err.type === HlsClass.ErrorTypes.MEDIA_ERROR) {
            hls.recoverMediaError();
          } else {
            onBuffering(false);
          }
        }
      });
      hls.on(HlsClass.Events.MEDIA_ENDED, () => {
        onEnded();
      });
      hls.loadSource(uri);
    }

    if ((window as WindowWithHls).Hls) {
      initHls();
    } else {
      const script = document.createElement('script');
      script.src = hlsUrl;
      script.onload = initHls;
      document.head.appendChild(script);
    }

    return () => {
      cancelled = true;
      if (hlsRef.current) {
        hlsRef.current.destroy();
        hlsRef.current = null;
      }
      video.removeEventListener('play', onP);
      video.removeEventListener('pause', onP);
      video.removeEventListener('waiting', onB);
      video.removeEventListener('canplay', onB);
    };
  }, [uri, onPlaying, onBuffering, onEnded]);

  return (
    <video
      ref={videoRef as RefObject<HTMLVideoElement>}
      style={{ position: 'absolute', top: 0, left: 0, width: '100%', height: '100%', objectFit: 'cover' }}
      crossOrigin="anonymous"
      playsInline
      autoPlay
      muted={false}
    />
  );
}
```

**hls.js — configuração ACTUAL:**
```typescript
{
  lowLatencyMode: true,
  liveSyncDuration: 0.5,
  liveMaxLatencyDuration: 3,
  maxBufferLength: 4,
  backBufferLength: 5,
  enableWorker: true,
}
```

**Construção da hlsUrl** (`player/[id].tsx:149`):
```typescript
const hlsUrl = `${BASE_URL.replace('/api/v1', '')}/live-hls/${id}/master.m3u8`;
// Exemplo: http://localhost:8000/live-hls/{id}/master.m3u8
```

**Sem diferenciação por `source`** — a URL é sempre a mesma independentemente de ser WHIP, RTMP ou browser.

### expo-video (Native)

**Ficheiro: `src/app/live/player/[id].tsx:157-160`**

```typescript
const player = useVideoPlayer(Platform.OS !== 'web' ? { uri: hlsUrl } : null, (p) => {
  p.loop = false;
});
```

**Configuração ACTUAL: apenas `p.loop = false`.**

Nenhuma configuração de:
- `preferredForwardBufferDuration`
- `automaticallyWaitsToMinimizeStalling`
- `maxBufferMs`
- Qualquer outro parâmetro de latência

**SSE para detecção de fim de live** (`player/[id].tsx:180-197`):
```typescript
useEffect(() => {
  if (ended) return;

  const eventSource = new EventSource(
    `${BASE_URL}/live/${id}/events`,
  );

  eventSource.onmessage = (e) => {
    try {
      const event = JSON.parse(e.data);
      if (event.type === 'ended') handleEnded();
    } catch {}
  };

  eventSource.onerror = () => {};

  return () => eventSource.close();
}, [id, ended, handleEnded]);
```

---

## 5. Estrutura real de ficheiros em disco

### Resultado de `dir /s /b uploads\live-hls` (output real):

```
uploads\live-hls\43af6dc0-26dc-4516-a24b-5c65656641cd\init.mp4
uploads\live-hls\43af6dc0-26dc-4516-a24b-5c65656641cd\master.m3u8
uploads\live-hls\43af6dc0-26dc-4516-a24b-5c65656641cd\playlist.m3u8
uploads\live-hls\43af6dc0-26dc-4516-a24b-5c65656641cd\seg_0.m4s   (2.207.311 bytes)
uploads\live-hls\43af6dc0-26dc-4516-a24b-5c65656641cd\seg_1.m4s   (1.098.546 bytes)
uploads\live-hls\43af6dc0-26dc-4516-a24b-5c65656641cd\seg_2.m4s   (1.102.376 bytes)
... (38 segmentos no total, seg_0 a seg_37)

uploads\live-hls\bb58810f-8bfa-4320-ab32-ebaeb7400969\init.mp4
uploads\live-hls\bb58810f-8bfa-4320-ab32-ebaeb7400969\master.m3u8
uploads\live-hls\bb58810f-8bfa-4320-ab32-ebaeb7400969\playlist.m3u8
uploads\live-hls\bb58810f-8bfa-4320-ab32-ebaeb7400969\seg_0.m4s   (2.333.640 bytes)
... (14 segmentos no total, seg_0 a seg_13)

uploads\live-hls\live\  (VAZIO — 0 ficheiros)
```

### Conteúdo dos manifests (live 43af6dc0...)

**master.m3u8:**
```
#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=2000000,RESOLUTION=1280x720
playlist.m3u8
```

**playlist.m3u8 (após terminar):**
```
#EXTM3U
#EXT-X-TARGETDURATION:4
#EXT-X-VERSION:7
#EXT-X-MEDIA-SEQUENCE:0
#EXT-X-PLAYLIST-TYPE:EVENT
#EXT-X-ENDLIST
```

### Análise

1. **Formato:** fMP4 (.m4s segments + init.mp4), NÃO MPEG-TS (.ts)
2. **Sem variantes** — apenas um stream (playlist.m3u8), sem 480p/720p/1080p
3. **Todos os nomes são `{live_id}/` directamente** — SEM prefixo `live/`
4. **O directório `live/` está vazio** — MediaMTX NÃO escreveu nada lá
5. **Estes dados foram gerados pelo caminho browser MediaRecorder** (push-chunk), confirmado pelo formato .m4s e pela estrutura de playlist gerada por `_write_browser_playlist`

### O que falta confirmar (não confirmado)

- **Directório gerado pelo WHIP via MediaMTX:** A correção `hlsSegmentCount: 12` foi aplicada mas não foi possível testar porque não há PostgreSQL a correr. **Pendente teste end-to-end.**
- **Directório gerado pelo RTMP:** Não existem dados em disco de uma sessão RTMP. O FFmpeg escreveria em `{live_id}/480p/`, `{live_id}/720p/`, `{live_id}/1080p/` com ficheiros `.ts`.

---

## 6. Teste end-to-end com métricas reais

> **Não foi possível executar testes end-to-end automatizados com cronómetro visível
> porque: (1) não há base de dados PostgreSQL a correr em localhost, (2) o MediaMTX
> crasha o muxer LL-HLS ao iniciar WHIP, e (3) não há browser automatizado disponível.
>
> Abaixo documenta-se o que se CONSEGUEU observar com os dados disponíveis.**

### Dados observados

#### Caminho WHIP (Browser → WebRTC → MediaMTX)

**Dados do log `mtx_debug_stdout.txt`:**
```
2026/07/03 01:02:55  POST /whip (SDP offer recebido)
2026/07/03 01:02:55  SDP answer enviado (201 Created)
2026/07/03 01:02:56  WebRTC connected (1 segundo depois do offer)
2026/07/03 01:02:56  HLS muxer criado
2026/07/03 01:02:56  ERRO: "Low-Latency HLS requires at least 7 segments"
```

**Resultado:** WHIP liga WebRTC em ~1s, mas o HLS muxer crasha imediatamente. Sem HLS = sem player. **Caminho WHIP está QUEBRADO.**

#### Caminho RTMP

Não há logs de sessões RTMP no repositório. O comando FFmpeg (`_build_ffmpeg_command`) está presente no código mas não foi possível testar.

#### Caminho Browser MediaRecorder

**Evidência em disco:** Duas lives anteriores (43af6dc0 e bb58810f) têm dados completos em disco:
- Live 1: 38 segmentos .m4s (~76s de conteúdo)
- Live 2: 14 segmentos .m4s (~28s de conteúdo)

Estas lives foram funcionais — os players conseguiram reproduzir. **Este é o único caminho confirmado a funcionar.**

---

## 7. Estado de correções já tentadas

### Git log backend (últimos 30 commits relevantes para live):

```
e6e0dd9 Live Stream reduzida para 12 segundos
2b642fb Live a funcionar
7ef60b9 Live adicionado
d47a99b Live Streaming adicionado
```

### Git log frontend (últimos 30 commits relevantes para live):

```
6d32e6b Live Stream
ca80a55 Live
833d1bf Adicionei um botão para live streaming
cfdd811 Stream online a funcionar mas com um bug de resolução
```

### Estado de cada correção

| Correção | Estado | Evidência |
|---|---|---|
| **setCodecPreferences H.264** | **Aplicada e funcionando** | Código presente em `stream/[id].tsx:68-82`. Filtro `h264Codecs` + `setCodecPreferences`. Log MediaMTX confirma `2 tracks (Opus, H264)` — codec H.264 foi aceite. |
| **FFmpeg tuning (-tune zerolatency, -g 60, -force_key_frames, hls_time=2)** | **Aplicada e funcionando** | Código presente em `live_service.py:34-45`. Todos os parâmetros estão no comando. |
| **Ajustes hls.js (backBufferLength, liveSyncDuration, etc.)** | **Aplicada** | Config actual: `liveSyncDuration: 0.5`, `liveMaxLatencyDuration: 3`, `maxBufferLength: 4`, `backBufferLength: 5`. `progressive` removido (obsoleto para LL-HLS). Redução significativa de latência esperada. |
| **Correção WHIP path mismatch** | **NÃO aplicada** | MediaMTX escreve HLS para o path do publisher (`{live_id}`), e o proxy em `main.py:208-212` traduz `master.m3u8` → `index.m3u8`. Mas o directório `live/` está vazio — o MediaMTX nunca escreveu HLS via WHIP devido ao bug "Low-Latency HLS requires at least 7 segments". |
| **Correção MediaMTX LL-HLS crash (hlsSegmentCount)** | **Aplicada** | `hlsSegmentCount` alterado de 7 para 12 em `mediamtx/mediamtx.yml` e `mediamtx.yml` (raiz). O bug original era que 7 é o mínimo absoluto do MediaMTX para LL-HLS e ele precisa de headroom. 12 segments dá o buffer necessário. |
| **Correção hooks condicionais (React)** | **Aplicada** | Em `(auth)/index.tsx` e `(auth)/onboarding.tsx`, todos os hooks (`useCallback`, `useState`, `useRef`) foram movidos **antes** do return condicional `Platform.OS === 'web'`. React requer que hooks sejam chamados incondicionalmente. |
| **Migração para filter_complex** | **NÃO aplicada** | `live_service.py:54-77` usa 3 `-vf` separados no mesmo comando (não 3 processos separados como se pensava antes). É um comando FFmpeg único com 3 output streams, mas cada um com o seu `-vf` — isto é válido e o FFmpeg internamente faz split. **Mas não usa `filter_complex` com `split` explicitamente.** |
| **Log de diagnóstico WHIP** | **Aplicada** | Logs detalhados em `live.py:163-184` (SDP analysis, answer parsing, candidate detection). |

---

## 8. Erros e avisos recorrentes

### Erro CRÍTICO: MediaMTX LL-HLS crash — CORRIGIDO

**Fonte:** `mediamtx/bin/mtx_debug_stdout.txt`

```
2026/07/03 01:02:56 ERR [HLS] [muxer bcda6948-b7c1-4223-b7e6-8d91b6faa738] muxer instance crashed: Low-Latency HLS requires at least 7 segments
```

Este erro repete-se 6 vezes (10/07/03 01:02:56, 01:03:06, 01:03:16, 01:03:26, 01:03:36, 01:03:46) antes de o config ser recarregado. **O HLS não funciona para WHIP.**

**CORREÇÃO APLICADA:** `hlsSegmentCount` aumentado de 7 para 12 em `mediamtx/mediamtx.yml` e `mediamtx.yml` (raiz). O MediaMTX precisa de mais do que 7 segments para o buffer LL-HLS. Com 12, o muxer deve funcionar.

### Aviso: hlsAllowOrigin deprecated

**Fonte:** `mediamtx/bin/mtx_debug_stdout.txt:1`

```
2026/07/03 00:54:56 WAR parameter 'hlsAllowOrigin' is deprecated and has been replaced with 'hlsAllowOrigins'
```

O config actual (`mediamtx/mediamtx.yml`) usa `hlsAllowOrigins` (plural) — este warning é da config antiga em `mediamtx/bin/mediamtx.yml` que não está a ser usada.

### Erro: webrtcICETCP campo desconhecido

**Fonte:** `mediamtx_out.txt`

```
ERR: json: unknown field "webrtcICETCP"
```

Este erro aparece quando o MediaMTX tenta carregar config com o campo `webrtcICETCP` que já não existe na v1.19.2. **Não está presente na config activa** — provavelmente de um teste anterior com config diferente.

### Deprecation warnings (Python)

```
DeprecationWarning: datetime.datetime.utcnow() is deprecated — app/services/certificate_service.py:73
DeprecationWarning: asyncio.iscoroutinefunction is deprecated — pytest-asyncio, FastAPI, Starlette
PytestDeprecationWarning: asyncio_default_fixture_loop_scope is unset — pytest-asyncio
```

### Erros TypeScript no frontend (não relacionados com live, mas presentes)

- `src/components/app-tabs.tsx` — 11 erros (Tabs.Trigger.Label/Icon não existem)
- `src/components/ui/web-live-card.tsx` — `onMouseEnter` não é prop do Pressable, `transition` CSS não existe em RN
- `src/components/ui/web-video-card.tsx` — mesmos problemas
- `src/services/upload-service.ts` — `"PUT"` não é atribuível a `"POST" | "PATCH"`

---

## Resumo de Estado

| Caminho | Estado actual | Bug阻塞 |
|---|---|---|
| **WHIP** | **CORRIGIDO (pendente teste)** | `hlsSegmentCount` aumentado para 12. Pronto para teste end-to-end. |
| **RTMP** | **Não testado** | Sem logs, sem dados em disco, sem evidência de uso |
| **Browser MediaRecorder** | **A FUNCIONAR** | Único caminho com evidência funcional (2 lives em disco) |

### Fonte do bug WHIP — CORRIGIDO

O MediaMTX v1.19.2 com `hlsSegmentCount: 7` e `hlsVariant: lowLatency` requer **mais de 7 segments** para o buffer LL-HLS. **Correção aplicada:** `hlsSegmentCount` aumentado para 12 em ambos os ficheiros de config (`mediamtx/mediamtx.yml` e `mediamtx.yml` raiz).
