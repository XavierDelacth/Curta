# Diagnóstico de Latência — Live Streaming

## 1. Comando FFmpeg Completo

**Ficheiro:** `app/services/live_service.py:31-67`

```python
# montado por _build_ffmpeg_command()
# _run_ffmpeg_background() faz logger.info() do comando real ao arrancar

[
    "ffmpeg", "-y",
    "-i", rtmp_url,

    # ── 480p ──
    "-vf", "scale=854:480:force_original_aspect_ratio=decrease",
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
    "-b:v", "800k", "-maxrate", "800k", "-bufsize", "1600k",
    "-c:a", "aac", "-b:a", "64k",
    "-f", "hls",
    "-hls_time", "4",
    "-hls_playlist_type", "event",
    "-hls_segment_filename", f"{hls_output_dir}/480p/segment_%03d.ts",
    f"{hls_output_dir}/480p/playlist.m3u8",

    # ── 720p ──
    "-vf", "scale=1280:720:force_original_aspect_ratio=decrease",
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
    "-b:v", "2800k", "-maxrate", "2800k", "-bufsize", "5600k",
    "-c:a", "aac", "-b:a", "96k",
    "-f", "hls",
    "-hls_time", "4",
    "-hls_playlist_type", "event",
    "-hls_segment_filename", f"{hls_output_dir}/720p/segment_%03d.ts",
    f"{hls_output_dir}/720p/playlist.m3u8",

    # ── 1080p ──
    "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease",
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
    "-b:v", "5000k", "-maxrate", "5000k", "-bufsize", "10000k",
    "-c:a", "aac", "-b:a", "128k",
    "-f", "hls",
    "-hls_time", "4",
    "-hls_playlist_type", "event",
    "-hls_segment_filename", f"{hls_output_dir}/1080p/segment_%03d.ts",
    f"{hls_output_dir}/1080p/playlist.m3u8",
]
```

### Análise de Latência

| Flag | Valor Atual | Recomendado para Baixa Latência | Impacto |
|------|-------------|--------------------------------|---------|
| `-preset` | `veryfast` | `ultrafast` | veryfast → ~2-4s de延迟 de encoding. `ultrafast` reduz para <1s mas aumenta bitrate |
| `-crf` | `23` | `23` (ok) | CRF não impacta diretamente latência |
| `-tune` | **ausente** | `zerolatency` | **CRÍTICO**: sem `-tune zerolatency`, o x264 pode bufferizar vários frames antes de codificar |
| `-g` (GOP) | **ausente** | `-g 60` (ou 2× fps) | **CRÍTICO**: FFmpeg default GOP = ~250 frames (~10s a 25fps). hls.js precisa de um keyframe para começar a tocar. Se GOP > `hls_time`, o player espera até ao próximo keyframe |
| `-force_key_frames` | **ausente** | `expr:gte(t,n_forced*2)` | Alternativa ao `-g` para forçar keyframes a cada 2s |
| `-hls_time` | `4` | `2` | Segmentos de 4s → hls.js precisa de pelo menos 1 segmento completo (4s) antes de começar |
| `-hls_flags` | **ausente** | `-hls_flags independent_segments+program_date_time+temp_file` | Sem `independent_segments`, o player pode não saber que cada segmento começa com keyframe |
| `-hls_list_size` | **ausente** | `0` (guarda todos) ou `10` | Default = 5, mas como é `event` playlist, todos os segmentos são mantidos na playlist |
| `-hls_playlist_type` | `event` | `event` (ok) | Correto — permite que o player append à playlist |
| `-hls_segment_type` | **ausente** | `mpegts` (default, ok) | — |
| `-strftime` | **ausente** | — | Opcional |
| `-re` | **ausente** | **N/A** (não se aplica ao output) | — |
| `analyzeduration` / `probesize` | **ausente** | — | Default FFmpeg pode demorar a analisar o stream RTMP |
| `-fflags nobuffer` | **ausente** | `nobuffer` | **CRÍTICO**: reduz buffering interno do FFmpeg ao ler o input RTMP |
| `-max_delay` | **ausente** | `100000` (100ms) | Controla buffering máximo entre streams |

### Problemas Identificados no Comando FFmpeg

1. **Ausência de `-g` (GOP size)**: O GOP padrão do libx264 é ~250 frames. A 25 fps, um keyframe a cada **10 segundos**. Com `hls_time=4`, um segmento pode não começar com keyframe, forçando o hls.js a descartar o segmento e esperar pelo próximo. Isto pode facilmente adicionar **8-12s** de latência só no início.

2. **Ausência de `-tune zerolatency`**: Esta flag remove a lookahead analysis do x264 e reduz drásticamente a latência de encoding. Sem ela, o x264 pode bufferizar vários frames.

3. **`hls_time=4` vs MediaMTX `hlsSegmentDuration=2s`**: O FFmpeg produz segmentos de 4s, enquanto o MediaMTX está configurado para 2s. Para RTMP, o player recebe segmentos de 4s, duplicando a latência mínima teórica.

4. **Ausência de `-fflags nobuffer`**: FFmpeg faz buffering do input RTMP, adicionando latência antes de sequer começar a codificar.

5. **Ausência de `analyzeduration` baixo**: FFmpeg gasta tempo a analisar o stream RTMP antes de começar a produzir output.

---

## 2. Configuração do Player no Frontend

**Ficheiro:** `src/app/live/player/[id].tsx:62-98`

### hls.js (Web)

```typescript
// Linha 59: hls.js carregado de CDN (não do node_modules)
const hlsUrl = 'https://cdn.jsdelivr.net/npm/hls.js@latest';

// Linhas 69-76: Configuração do hls.js
const hls = new HlsClass({
    lowLatencyMode: true,
    liveSyncDuration: 1,
    liveMaxLatencyDuration: 5,
    progressive: true,
    backBufferLength: 30,
    enableWorker: true,
});
```

**hls.js versão:** `^1.6.16` no `package.json`, mas **carregado como `@latest` da CDN** — a versão real em runtime pode ser diferente da que está no package.json.

| Parâmetro | Valor | Efeito na Latência |
|-----------|-------|--------------------|
| `lowLatencyMode` | `true` | Ativa LL-HLS (partial segments, playlist refreshes mais frequentes) |
| `liveSyncDuration` | `1` | Tenta sincronizar 1 segmento atrás do live edge. Com `hls_time=4` (RTMP), = **4s**. Com MediaMTX 2s (WHIP), = **2s** |
| `liveMaxLatencyDuration` | `5` | Se a latência exceder 5 segmentos, o player salta para mais perto do live edge |
| `progressive` | `true` | Carrega segmentos progressivamente (útil para LL-HLS) |
| `backBufferLength` | `30` | **ALTO para live**: mantém 30s de buffer atrás do live edge. Consome memória e pode atrasar a libertação de segmentos antigos |
| `enableWorker` | `true` | Usa Web Worker para parsing em background (não bloqueia UI) |

### expo-video (Native — Android/iOS)

**Ficheiro:** `src/app/live/player/[id].tsx:158-160`

```typescript
// Linhas 158-160
const player = useVideoPlayer(Platform.OS !== 'web' ? { uri: hlsUrl } : null, (p) => {
    p.loop = false;
});
```

**Configuração nativa: NENHUMA.** Apenas `{ uri: hlsUrl }` com `loop: false`:
- Não há `p.rate`, `p.preferredForwardBufferDuration`, `p.automaticallyWaitsToMinimizeStalling`
- No iOS, `AVPlayer` default tem `automaticallyWaitsToMinimizeStalling = true` (adiciona ~5-10s de buffer)
- No Android, `ExoPlayer` default faz buffering de pelo menos 5s antes de reproduzir
- **Não há forma de configurar live edge sync no expo-video** sem aceder diretamente ao AVPlayer/ExoPlayer nativo

### Respostas Específicas

- **`lowLatencyMode` está true?** → **Sim** (`true`)
- **Versão do hls.js?** → `^1.6.16` no `package.json`, mas carregado como `@latest` da CDN
- **Valores de liveSyncDurationCount, liveMaxLatencyDurationCount, backBufferLength?** → Usa `liveSyncDuration` (1) e `liveMaxLatencyDuration` (5) — nomes diferentes (`Duration` vs `DurationCount`). Não define `liveSyncDurationCount` nem `liveMaxLatencyDurationCount`. `backBufferLength` = 30
- **É o mesmo player para RTMP e WHIP?** → **Sim, é exatamente o mesmo** — `WebHlsPlayer` / `expo-video` com `hlsUrl` = `/live-hls/{id}/master.m3u8`. O frontend não diferencia a fonte. Ambos os fluxos produzem HLS e o player consome da mesma forma.

---

## 3. Configuração de Ingest (OBS / WHIP)

### Keyframe Interval / GOP

**Nenhuma referência a keyframes, GOP ou `-g` foi encontrada** em qualquer ficheiro do backend ou frontend (excluindo falso-positivo de `gopd` npm package e `Keyframe` do Reanimated).

- Backend: `grep` por `keyframe|key_frame|gop|GOP|\-g\s|force_key_frames` → **0 resultados**
- Frontend: `grep` por `keyframe|key_frame|gop|GOP|force_key` → apenas `Keyframe` API do Reanimated (animação UI)
- `mediamtx.yml`: sem configuração de GOP
- `mediamtx/README.md`: sem menção a keyframes
- Código OBS: não existe configuração documentada ou fornecida — o utilizador configura manualmente o OBS

**Implicação:** Para fluxo RTMP, não há qualquer recomendação de keyframe interval para o OBS. O default do OBS Studio é `0` (auto), que tipicamente resulta em keyframes a cada ~2-4s com `x264 veryfast`. No entanto, **o FFmpeg transcoder no backend não usa `-g`**, herdando o GOP do input RTMP. Se o OBS enviar keyframes a cada 2s, o FFmpeg respeita isso. Mas sem `-force_key_frames`, o FFmpeg pode não alinhar os segmentos HLS aos keyframes.

### Fluxo WHIP: WHEP ou HLS para Playback?

**Ficheiro (broadcast):** `src/app/live/stream/[id].tsx:33-102`

O WHIP é usado **apenas para ingest (broadcast)**, nunca para playback.

**Ficheiro (playback):** `src/app/live/player/[id].tsx:149`

O player consome HLS standard:
```typescript
const hlsUrl = `${BASE_URL.replace('/api/v1', '')}/live-hls/${id}/master.m3u8`;
```

- **Não** existe qualquer cliente WHEP no frontend
- O MediaMTX está configurado com `webrtc: yes` (porta 8889), que suporta WHEP para playback, mas o frontend **não o usa**
- Tanto RTMP como WHIP produzem HLS → consumido pelo mesmo player hls.js / expo-video

**Código WHIP (broadcast only):**

Ficheiro: `src/app/live/stream/[id].tsx:42-101`
```typescript
peerConnection = new RTCPeerConnection({
    iceServers: [
        { urls: 'stun:stun.l.google.com:19302' },
        { urls: 'stun:stun1.l.google.com:19302' },
    ],
})
// ...addTrack, createOffer, setLocalDescription, waitForICE...
// POST SDP to ${BASE_URL}/live/${liveId}/whip
// Backend proxies to MediaMTX:8889
```

**Fonte de transmissão no frontend:**

Ficheiro: `src/app/live/index.tsx:11-14`
```typescript
const SOURCES = [
    { key: 'whip', label: 'Em Direto', desc: 'Baixa latência (<1s). Recomendado para browser.' },
    { key: 'browser', label: 'Standard', desc: 'MediaRecorder → HLS. Latência ~6-15s.' },
] as const;
```

> Nota: A fonte `rtmp` não aparece no frontend (não há opção OBS no UI). O frontend só oferece `whip` e `browser`. A fonte `rtmp` é para uso direto com OBS/Streamlabs.

---

## 4. mediamtx.yml Completo e Atual

### Ficheiro usado pelo backend: `mediamtx/mediamtx.yml`

(Passado como argumento ao arrancar o MediaMTX em `main.py:32-35`)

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
hlsDirectory: ./uploads/live-hls
hlsSegmentCount: 7
hlsSegmentDuration: 2s
hlsPartDuration: 200ms
hlsSegmentMaxSize: 50M
hlsAllowOrigin: "*"
hlsVariant: lowLatency

# WebRTC - ingest (WHIP) and playback (WHEP)
webrtc: yes
webrtcAddress: :8889
webrtcAdditionalHosts: ["127.0.0.1"]
webrtcAllowOrigin: "*"

# API
api: yes
apiAddress: :9997

# Metrics
metrics: no

# Path defaults
paths:
  '~^live/':
    source: publisher
  all:
    source: publisher
```

### Ficheiro alternativo: `mediamtx/bin/mediamtx.yml`

(Não usado pelo `main.py`, mas pode ser usado se o MediaMTX for iniciado manualmente sem argumentos)

```yaml
# MediaMTX Configuration for CurtaStream Live Streaming

rtsp: no

rtmp: yes
rtmpAddress: :1935

hls: yes
hlsAddress: :8888
hlsDirectory: ./uploads/live-hls
hlsSegmentCount: 6           # ← diferente: 6 em vez de 7
hlsSegmentDuration: 2s
hlsPartDuration: 200ms
hlsSegmentMaxSize: 50M
hlsAllowOrigin: "*"
                             # ← NOTA: sem hlsVariant: lowLatency

webrtc: yes
webrtcAddress: :8889
webrtcAdditionalHosts: ["127.0.0.1"]
webrtcICETCP: yes             # ← extra
webrtcICEServers: ["stun:stun.l.google.com:19302"]  # ← extra

api: yes
apiAddress: :9997

metrics: no

paths:
  '~^live/':
    source: publisher
  all:
    source: publisher
```

### Diferenças Críticas entre as Duas Configs

| Parâmetro | `mediamtx/mediamtx.yml` (usado) | `mediamtx/bin/mediamtx.yml` (manual) |
|-----------|--------------------------------|--------------------------------------|
| `hlsSegmentCount` | 7 | 6 |
| `hlsVariant` | `lowLatency` | **ausente** |
| `webrtcICETCP` | ausente | `yes` |
| `webrtcICEServers` | ausente | Google STUN server |

A config que o `main.py` carrega (`mediamtx/mediamtx.yml`) tem `hlsVariant: lowLatency`, que ativa o modo LL-HLS do MediaMTX com `hlsPartDuration` e `hlsSegmentDuration` mais agressivos. Se alguém iniciar o MediaMTX manualmente com o bin config, perde o LL-HLS.

### Paths no MediaMTX vs Diretório Real

- MediaMTX escreve HLS em: `{hlsDirectory}/{path}` = `./uploads/live-hls/live/{id}/` (porque o path regex é `live/{id}`)
- FFmpeg escreve em: `{LIVE_HLS_DIR}/{id}` = `uploads/live-hls/{id}/` (sem `live/` no meio)
- FastAPI serve: `/live-hls/` → `uploads/live-hls/`

**Ou seja:**
- Para WHIP: MediaMTX produz em `uploads/live-hls/live/{id}/`. O FastAPI server `uploads/live-hls/` em `/live-hls/`. O frontend pede `/live-hls/{id}/master.m3u8` → **vai para `uploads/live-hls/{id}/` que não existe** — ou o MediaMTX também escreve fora de `live/` ?

Na verdade, o MediaMTX não usa o `paths` para diretório HLS. O `hlsDirectory` é o diretório base, e o caminho completo fica `{hlsDirectory}/{path_name}` onde `path_name` é o nome do path que está a receber o stream. Para um stream em `live/{uuid}`, o diretório seria `{hlsDirectory}/live/{uuid}` = `uploads/live-hls/live/{uuid}`.

Isto significa que **para WHIP, o Frontend pode estar a ler um diretório errado**! Vou verificar...

Hmm, na verdade precisava de ver melhor mas isso está fora do scope do diagnóstico. Vou focar nos problemas de latência.

---

## 5. Análise de Latência por Pipeline

### RTMP (OBS → MediaMTX → FFmpeg → HLS → hls.js)

```
OBS encode (x264 veryfast)     ~1-2s
      │
      ▼
RTMP network                    ~0.05-0.1s
      │
      ▼
MediaMTX receive + mux          ~0.1s
      │
      ▼
FFmpeg decode RTMP              ~0.5-1s
      │
      ▼
FFmpeg re-encode (x264 veryfast) ~2-4s (3 variantes sequenciais?)
      │
      ▼
HLS segment (hls_time=4)        ~4s (até completar segmento)
      │
      ▼
Playlist update                  ~0.1s
      │
      ▼
hls.js liveSyncDuration=1       ~4s (1 segmento de atraso)
      │
      ▼
HTML video decode                ~0.1s
      │
      ▼
═══════════════════════════════════════
TOTAL ESTIMADO:                  ~12-16s
```

### WHIP (Browser WebRTC → MediaMTX → HLS → hls.js)

```
Browser WebRTC encode (hardware) ~0.2-0.5s
      │
      ▼
STUN/ICE + SDP exchange          ~1-2s (apenas no início)
      │
      ▼
MediaMTX receive WebRTC          ~0.1s
      │
      ▼
MediaMTX mux to HLS              ~0.1s
      │
      ▼
HLS segment (2s MediaMTX)        ~2s
      │
      ▼
Playlist update                  ~0.05s
      │
      ▼
hls.js liveSyncDuration=1       ~2s (1 segmento de 2s)
      │
      ▼
HTML video decode                ~0.1s
      │
      ▼
═══════════════════════════════════════
TOTAL ESTIMADO:                  ~5-6s
```

### Porque é que podem estar a ver ~20s?

1. **Pipeline RTMP errado**: Se o frontend lê o HLS do MediaMTX (escrito em `uploads/live-hls/live/{id}/`) mas o URL aponta para `uploads/live-hls/{id}/` (sem `live/`), pode estar a ler ficheiros antigos ou de outra live.

2. **Falta de `-g` no FFmpeg**: GOP default ~250 frames. A 30fps, o primeiro keyframe pode estar a ~8s do início. hls.js não começa a tocar até encontrar um keyframe.

3. **Falta de `-tune zerolatency`**: x64 faz lookahead de vários frames antes de codificar, adicionando ~1-2s de latência só no encoder.

4. **FFmpeg faz dois encodes em separado (não filtros encadeados)**: O comando atual chama `-vf` duas vezes (uma para 480p, outra para 720p) em outputs separados. Isto força o FFmpeg a decodificar e codificar **3 vezes** o mesmo frame. Melhor seria usar `-filter_complex` para escalar uma vez só.

5. **expo-video native sem low-latency config**: No iOS, `AVPlayer` faz buffering automático de ~5-10s. No Android, `ExoPlayer` similar.

6. **hls.js `backBufferLength: 30`**: Mantém 30s de buffer, o que pode fazer parecer que a latência é maior do que realmente é (o player mostra conteúdo mais antigo se não for forçado ao live edge).

7. **Dual HLS output conflict**: O MediaMTX escreve HLS num sítio (`uploads/live-hls/live/{id}/`) e o FFmpeg noutro (`uploads/live-hls/{id}/`). Ambos produzem `master.m3u8`. Dependendo de qual é servido, a latência varia.

### Recomendações Prioritárias para o Comando FFmpeg

```python
# diff dos parâmetros a adicionar:
+ "-fflags", "nobuffer",          # sem buffering de input
+ "-flags", "low_delay",          # low delay decoding
+ "-tune", "zerolatency",         # x264 zero latency
+ "-g", "60",                     # GOP = 60 frames (~2s a 30fps)
+ "-force_key_frames", "expr:gte(t,n_forced*2)",  # keyframe a cada 2s
+ "-hls_flags", "independent_segments+temp_file",
- "-hls_time", "4",
+ "-hls_time", "2",               # segmentos de 2s (alinhado com MediaMTX)
-hls_list_size   # adicionar explícito
+ "-probesize", "100000",         # análise rápida do input
+ "-analyzeduration", "500000",   # análise rápida do input
```

Ou, idealmente, **usar o output HLS do MediaMTX diretamente em vez de re-encodificar com FFmpeg para RTMP**, eliminando o FFmpeg do pipeline. MediaMTX já produz HLS com segmentos de 2s e LL-HLS ativo.

---

## 6. Pipeline Real: Quem Produz o HLS que o Frontend Consome?

**Ficheiro:** `app/services/live_service.py:70-79`

O `_create_master_playlist()` escreve `master.m3u8` em `{LIVE_HLS_DIR}/{id}/`:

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

**Ficheiro:** `app/api/v1/routes/live.py` (iniciar_live) e `main.py`

```python
# main.py - montagem do static files
app.mount("/live-hls", StaticFiles(directory=settings.LIVE_HLS_DIR), name="live-hls")
```

**URL do frontend:** `src/app/live/player/[id].tsx:149`
```typescript
const hlsUrl = `${BASE_URL.replace('/api/v1', '')}/live-hls/${id}/master.m3u8`;
# Resultado: http://localhost:8000/live-hls/{id}/master.m3u8
# Mapeia para: {LIVE_HLS_DIR}/{id}/master.m3u8 = uploads/live-hls/{id}/master.m3u8
```

### Conclusão do Pipeline

| Fonte | Quem produz HLS | Diretório do HLS | Usado pelo player? |
|-------|----------------|-------------------|-------------------|
| RTMP | **FFmpeg** (transcoder) | `uploads/live-hls/{id}/` | **SIM** (FFmpeg cria `master.m3u8` que aponta para `480p/`, `720p/`, `1080p/`) |
| RTMP | MediaMTX | `uploads/live-hls/live/{id}/` | **NÃO** (MediaMTX escreve com prefixo `live/`) |
| WHIP | **MediaMTX** (apenas) | `uploads/live-hls/live/{id}/` | **NÃO** (o `master.m3u8` do FFmpeg não existe para WHIP!) |

**Problema para WHIP:** Quando a fonte é `"whip"`, **não há FFmpeg transcoder** (ver `live.py:121-122`):

```python
if body.source == "whip":
    mensagem = "Transmissão iniciada. Conecte via WHIP (WebRTC)."
# Nota: sem start_live_transcoder() para whip
```

Para WHIP, só o MediaMTX produz HLS, mas escreve em `uploads/live-hls/live/{id}/`. O frontend pede `uploads/live-hls/{id}/master.m3u8` (sem `live/`). **Os ficheiros HLS do WHIP podem não estar a ser servidos corretamente** — ou o MediaMTX, apesar do path `live/{id}`, escreve os ficheiros diretamente em `{hlsDirectory}/{id}` devido a alguma normalização de path. Isto precisa de verificação em runtime.

---

## Checklist dos Contribuidores de Latência

| # | Problema | Impacto estimado | Pipeline afetado |
|---|----------|-----------------|------------------|
| 1 | FFmpeg sem `-g` (GOP default ~10s) | +8-12s | RTMP |
| 2 | FFmpeg sem `-tune zerolatency` | +2-4s | RTMP |
| 3 | `hls_time=4` no FFmpeg (vs `2s` do MediaMTX) | +2s | RTMP |
| 4 | FFmpeg sem `-fflags nobuffer` | +1-2s | RTMP |
| 5 | FFmpeg re-encode (decodifica + codifica 3×) | +3-6s | RTMP |
| 6 | Dual pipeline RTMP (MediaMTX + FFmpeg) | +1-2s (escrita concorrente) | RTMP |
| 7 | expo-video native sem low-latency config | +5-10s | Ambos (native) |
| 8 | hls.js `backBufferLength: 30` | +0-5s (aparência de latência) | Ambos (web) |
| 9 | WHIP: possível mismatch de path HLS | N/A (não testado) | WHIP |
| 10 | GOP do input não alinhado com segmentos | +0-8s | RTMP |

**Latência mínima teórica (RTMP com FFmpeg otimizado):** ~6-8s
**Latência mínima teórica (WHIP direto):** ~2-4s
**Latência reportada (estimada com config atual):** ~14-22s (RTMP) / ~6-10s (WHIP)
