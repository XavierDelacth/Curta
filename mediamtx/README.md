# MediaMTX — Servidor RTMP/HLS para Live Streaming

O MediaMTX é um servidor multimédia leve (single binary) que recebe streams RTMP do
telemóvel e produz HLS para reprodução no frontend.

## Download

### Windows (PowerShell)
```powershell
# Criar pasta bin
New-Item -ItemType Directory -Path "mediamtx\bin" -Force

# Download do MediaMTX v1.11.3 (ver última versão em https://github.com/bluenviron/mediamtx/releases)
Invoke-WebRequest -Uri "https://github.com/bluenviron/mediamtx/releases/download/v1.11.3/mediamtx_v1.11.3_windows_amd64.zip" -OutFile "mediamtx\mediamtx.zip"

# Extrair
Expand-Archive -Path "mediamtx\mediamtx.zip" -DestinationPath "mediamtx\bin\" -Force

# Copiar config
Copy-Item -Path "mediamtx\mediamtx.yml" -Destination "mediamtx\bin\mediamtx.yml" -Force
```

### Linux / macOS
```bash
mkdir -p mediamtx/bin
cd mediamtx
wget https://github.com/bluenviron/mediamtx/releases/download/v1.11.3/mediamtx_v1.11.3_linux_amd64.tar.gz
tar -xzf mediamtx_v1.11.3_linux_amd64.tar.gz -C bin/
cp mediamtx.yml bin/
```

## Configuração

O ficheiro `mediamtx.yml` já está configurado para:

| Parâmetro | Valor | Descrição |
|-----------|-------|-----------|
| RTMP | `:1935` | Porta de ingestão RTMP |
| HLS | `:8888` | Porta de saída HLS |
| HLS Dir | `./uploads/live-hls` | Diretório de segmentos HLS |
| Segmentos | 6 (2s cada) | Baixa latência (~12s) |

## Execução

```bash
cd mediamtx/bin
./mediamtx
```

Ou via script:

```bash
# Windows
start mediamtx/bin/mediamtx.exe

# Linux/macOS
./mediamtx/bin/mediamtx &
```

## Testar o Fluxo Completo

### 1. Iniciar MediaMTX
```bash
mediamtx/bin/mediamtx
```

### 2. Iniciar o backend
```bash
uvicorn main:app --reload --port 3000
```

### 3. Criar uma live via API
```bash
curl -X POST http://localhost:3000/api/v1/live/iniciar \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer SEU_TOKEN" \
  -d '{"titulo":"Minha Primeira Live","descricao":"Testando o live streaming"}'
```

Resposta:
```json
{
  "id": "uuid-da-live",
  "titulo": "Minha Primeira Live",
  "rtmp_url": "rtmp://localhost:1935/live/uuid-da-live",
  "hls_url": "/live-hls/uuid-da-live/master.m3u8",
  "mensagem": "Transmissão iniciada. Envie o stream para o URL RTMP."
}
```

### 4. Enviar stream para o RTMP

**Com OBS Studio**:
- Settings → Stream → Service: Custom
- Server: `rtmp://localhost:1935/live`
- Stream Key: `uuid-da-live` (o ID devolvido no passo 3)
- Start Streaming

**Com FFmpeg** (para testar com um ficheiro de vídeo):
```bash
ffmpeg -re -i video.mp4 -c:v libx264 -preset veryfast -b:v 1000k -c:a aac -b:a 128k -f flv rtmp://localhost:1935/live/uuid-da-live
```

### 5. Ver lives ativas
```bash
curl http://localhost:3000/api/v1/live/
```

### 6. Ver live no browser
Abre: `http://localhost:3000/live-hls/{live-id}/master.m3u8`

### 7. Terminar live
```bash
curl -X POST http://localhost:3000/api/v1/live/{live-id}/terminar \
  -H "Authorization: Bearer SEU_TOKEN"
```

## Arquitetura

```
[Mobile App] ──RTMP──→ [MediaMTX :1935] ──HLS──→ [uploads/live-hls/{id}/]
                                                        │
                                                        ▼
                                               [FastAPI /live-hls/]
                                                        │
                                                        ▼
                                               [Frontend Player]
```

O MediaMTX recebe o stream RTMP do telemóvel e produz segmentos HLS (`.ts` + `.m3u8`)
em `uploads/live-hls/{live-id}/`. O FastAPI serve estaticamente esses ficheiros em
`/live-hls/{live-id}/master.m3u8`. O frontend reproduz com `expo-av` (ou `react-native-video`).
