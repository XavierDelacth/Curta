# CurtaStream — Manual de Instalação, Configuração e Execução

## Índice

1. [Pré-requisitos](#1-pré-requisitos)
2. [Backend (FastAPI)](#2-backend-fastapi)
   - [2.1 Instalação](#21-instalação)
   - [2.2 Configuração (.env)](#22-configuração-env)
   - [2.3 Execução](#23-execução)
   - [2.4 Testes](#24-testes)
   - [2.5 Migrations](#25-migrations)
   - [2.6 MediaMTX (Live Streaming)](#26-mediamtx-live-streaming)
   - [2.7 Deploy (Render)](#27-deploy-render)
3. [Frontend (React Native / Expo)](#3-frontend-react-native--expo)
   - [3.1 Instalação](#31-instalação)
   - [3.2 Configuração (.env)](#32-configuração-env)
   - [3.3 Execução](#33-execução)
   - [3.4 Proxy CORS (Desenvolvimento)](#34-proxy-cors-desenvolvimento)
   - [3.5 Lint e TypeScript](#35-lint-e-typescript)
4. [Fluxo Rápido (Primeira Vez)](#4-fluxo-rápido-primeira-vez)
5. [Variáveis de Ambiente — Referência Completa](#5-variáveis-de-ambiente--referência-completa)
6. [Solução de Problemas Comuns](#6-solução-de-problemas-comuns)

---

## 1. Pré-requisitos

### Obrigatórios

| Ferramenta | Versão Mínima | Para quê? |
|------------|--------------|-----------|
| **Python** | 3.12 | Backend FastAPI |
| **Node.js** | 18 LTS | Frontend Expo |
| **npm** | 9+ | Gestor de pacotes frontend |
| **PostgreSQL** | 15 | Base de dados principal |
| **FFmpeg** | 6+ (com `ffprobe`) | Processamento de vídeo (compressão, thumbnails, HLS) |
| **Git** | — | Controlo de versões |

### Opcionais

| Ferramenta | Para quê? |
|------------|-----------|
| **MediaMTX** | Live streaming via RTMP/WHIP (vem incluído em `mediamtx/bin/`) |
| **Expo Go** | Testar mobile em físico sem build |
| **Android Studio / Xcode** | Build e emulador nativo |
| **Conta Cloudflare R2** | Armazenamento de objetos em produção |
| **Conta Neon** | PostgreSQL cloud (gratuito) |

### Verificar instalações

```bash
python --version         # >= 3.12
node --version           # >= 18
npm --version            # >= 9
psql --version           # >= 15
ffmpeg -version          # Acesso a ffmpeg + ffprobe
git --version
```

---

## 2. Backend (FastAPI)

### 2.1 Instalação

```bash
# 1. Clonar o repositório
git clone <repo-url>
cd curta_backend

# 2. Criar e ativar ambiente virtual
## Windows (PowerShell)
python -m venv venv
.\venv\Scripts\Activate.ps1

## Linux / macOS
python3 -m venv venv
source venv/bin/activate

# 3. Instalar dependências
pip install -r requirements.txt

# 4. Criar base de dados PostgreSQL
## Windows (caso tenha psql no PATH)
psql -U postgres -c "CREATE DATABASE curtastream;"

## Linux
sudo -u postgres createdb curtastream
```

### 2.2 Configuração (.env)

Copiar o ficheiro de exemplo e editar:

```bash
cp .env.example .env
```

Editar `.env` com os valores corretos:

```ini
# ── Aplicação ──
APP_NAME=CurtaStream
APP_VERSION=1.0.0
DEBUG=true

# ── Segurança JWT ──
# Gerar com: python -c "import secrets; print(secrets.token_hex(32))"
SECRET_KEY=<substituir-por-chave-segura-de-64-caracteres-hex>
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=60
REFRESH_TOKEN_EXPIRE_DAYS=7

# ── Encriptação .curta (AES-256-CBC) ──
# DEVE ter exatamente 32 caracteres
ENCRYPTION_KEY=<substituir-por-32-caracteres-exatos>

# ── Base de dados (PostgreSQL + asyncpg) ──
DATABASE_URL=postgresql+asyncpg://postgres:<password>@localhost:5432/curtastream

# ── URL público (para links de media) ──
PUBLIC_URL=http://localhost:3000

# ── CORS ──
ALLOWED_ORIGINS=["http://localhost:3000","http://localhost:8080","http://localhost:8081"]

# ── Limites ──
MAX_UPLOAD_SIZE_MB=4096

# ── Cloudflare R2 (opcional) ──
R2_ACCESS_KEY_ID=
R2_SECRET_ACCESS_KEY=
R2_ENDPOINT=
R2_PUBLIC_URL=
R2_REGION=auto
R2_BUCKET_VIDEOS=curta-media
R2_BUCKET_THUMBNAILS=curta-media
USE_R2=false
```

**Gerar chaves seguras:**

```bash
python -c "import secrets; print('SECRET_KEY=' + secrets.token_hex(32))"
python -c "print('ENCRYPTION_KEY=' + secrets.token_hex(16))"  # 32 caracteres
```

### 2.3 Execução

```bash
# Ativar o ambiente virtual (se ainda não estiver)
.\venv\Scripts\Activate.ps1   # Windows
source venv/bin/activate      # Linux/macOS

# Aplicar migrações da base de dados
alembic upgrade head

# Iniciar servidor de desenvolvimento
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

A API fica disponível em:
- **API**: `http://localhost:8000`
- **Documentação interativa (Swagger)**: `http://localhost:8000/docs`
- **Documentação (ReDoc)**: `http://localhost:8000/redoc`

**Nota:** Ao iniciar, o servidor cria automaticamente:
- Os diretórios de upload (`uploads/originals/`, `uploads/compressed/`, etc.)
- Os papéis predefinidos na BD (espectador, realizador, admin)
- As categorias predefinidas (Drama, Comédia, Terror, etc.)
- Tenta iniciar o MediaMTX se o binário existir

### 2.4 Testes

```bash
# Ativar ambiente virtual
.\venv\Scripts\Activate.ps1

# Todos os testes (81 testes)
pytest tests/ -v

# Com relatório formatado
python run_tests.py

# Com cobertura
pytest tests/ --cov=app

# Teste específico
pytest tests/test_auth.py -v
```

### 2.5 Migrations

```bash
# Aplicar todas as migrações pendentes
alembic upgrade head

# Criar nova migração automática
alembic revision --autogenerate -m "descricao_da_mudanca"

# Reverter uma migração
alembic downgrade -1

# Ver estado atual
alembic current

# Ver histórico
alembic history
```

### 2.6 MediaMTX (Live Streaming)

O MediaMTX é usado para relay RTMP/WHIP e geração de HLS para transmissões ao vivo.

**Iniciar manualmente:**

```bash
# Windows (PowerShell)
.\mediamtx\bin\mediamtx.exe

# Windows (CMD)
start /B mediamtx\bin\mediamtx.exe

# Linux/macOS
./mediamtx/bin/mediamtx &

# Ou via script
.\start_mediamtx.ps1   # Windows
```

**Iniciar automaticamente com o backend:**

O `main.py` já tenta iniciar o MediaMTX automaticamente no `lifespan` se o binário existir em `mediamtx/bin/`.

**Configuração (mediamtx.yml):**

| Parâmetro | Porta | Descrição |
|-----------|-------|-----------|
| RTMP | `1935` | Ingestão via OBS/Streamlabs |
| HLS | `8888` | Reprodução em browser/mobile |
| WebRTC (WHIP) | `8889` | Ingestão low-latency via browser |
| API | `9997` | Gestão de streams via REST |

### 2.7 Deploy (Render)

O projeto inclui configuração para deploy no Render.com (`render.yaml`):

```yaml
# render.yaml já configurado com:
# - Python 3.12
# - Build: pip install -r requirements.txt
# - Start: alembic upgrade head && uvicorn main:app --host 0.0.0.0 --port $PORT
```

**Passos:**
1. Fazer push do repositório para o GitHub
2. Criar um **Web Service** no Render conectado ao repositório
3. Definir as variáveis de ambiente (SECRET_KEY, ENCRYPTION_KEY, DATABASE_URL)
4. O Render executa automaticamente o `render.yaml` ou pode configurar manualmente com:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `./start.sh`
5. Adicionar uma base de dados PostgreSQL (Render PostgreSQL)

**start.sh (já incluído):**

```bash
#!/usr/bin/env bash
set -e
alembic upgrade head
exec uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}"
```

---

## 3. Frontend (React Native / Expo)

### 3.1 Instalação

```bash
# 1. Navegar para o diretório do frontend
cd curta_frontend/Curta_Frontend

# 2. Instalar dependências
npm install

# 3. (Opcional) Verificar se está tudo correto
npx expo doctor
```

### 3.2 Configuração (.env)

Criar ficheiro `.env` na raiz do frontend (`curta_frontend/Curta_Frontend/.env`):

```bash
# URL da API backend (com proxy em dev)
EXPO_PUBLIC_API_URL=http://localhost:3000/api/v1
EXPO_PUBLIC_UPLOAD_URL=http://localhost:3000/api/v1
```

> `EXPO_PUBLIC_API_URL` — URL base da API. Em desenvolvimento usa o proxy CORS (porta 3000). Em produção, aponta para o domínio do backend.

> `EXPO_PUBLIC_UPLOAD_URL` — URL para uploads. Normalmente igual à API.

### 3.3 Execução

```bash
# Modo desenvolvimento (web + proxy CORS)
npm run web:dev

# Ou separadamente:
# Terminal 1: Proxy CORS
node proxy.mjs

# Terminal 2: Expo web
npx expo start --web
```

**Comandos disponíveis:**

| Comando | Descrição |
|---------|-----------|
| `npm start` | Iniciar Expo (menu interativo) |
| `npm run web` | Iniciar apenas web |
| `npm run web:dev` | Web + proxy CORS (recomendado) |
| `npm run proxy` | Apenas o proxy CORS |
| `npx expo start --android` | Android emulador |
| `npx expo start --ios` | iOS simulador (só macOS) |
| `npm run android` | Build + run Android |
| `npm run ios` | Build + run iOS |

**Plataformas:**

| Plataforma | Como testar |
|-----------|-------------|
| **Web** | `npm run web:dev` → `http://localhost:8081` |
| **Android** | `npm run android` (requer Android Studio) |
| **iOS** | `npm run ios` (requer Xcode, só macOS) |
| **Mobile (físico)** | Instalar Expo Go, ler QR code com `npx expo start` |

### 3.4 Proxy CORS (Desenvolvimento)

O ficheiro `proxy.mjs` cria um proxy CORS para evitar problemas de CORS durante o desenvolvimento.

```bash
# Iniciar proxy (porta 3000 por omissão)
node proxy.mjs

# Ou com variáveis de ambiente
PROXY_TARGET=http://127.0.0.1:8000 PROXY_PORT=3000 node proxy.mjs
```

**Funcionamento:**
- O frontend faz pedidos para `http://localhost:3000/api/v1/...`
- O proxy reencaminha para `http://127.0.0.1:8000/api/v1/...`
- Adiciona headers CORS a todas as respostas

### 3.5 Lint e TypeScript

```bash
# Verificar TypeScript
npm run typecheck

# Verificar lint
npm run lint

# Formatar código
npm run format

# Verificar formatação
npm run format:check
```

---

## 4. Fluxo Rápido (Primeira Vez)

### 4.1 Iniciar tudo (local)

```powershell
# Terminal 1 — Backend
cd curta_backend
.\venv\Scripts\Activate.ps1
alembic upgrade head
uvicorn main:app --reload --host 0.0.0.0 --port 8000

# Terminal 2 — Frontend + Proxy
cd curta_frontend/Curta_Frontend
npm run web:dev
```

Agora abre `http://localhost:8081` no browser.

### 4.2 Verificar que está tudo a funcionar

```bash
# Health check do backend
curl http://localhost:8000/health
# → {"status":"ok","version":"1.0.0"}

# Swagger UI
# Abrir http://localhost:8000/docs no browser

# Frontend web
# Abrir http://localhost:8081 no browser
```

### 4.3 Fluxo de teste manual

1. Abrir `http://localhost:8081`
2. Completar o onboarding (3 slides)
3. Registar um novo utilizador
4. Explorar o feed (vazio inicialmente)
5. (Opcional) Tornar-se realizador em Perfil > Status > "Solicitar Permissão"
6. Fazer upload de um vídeo MP4 na tab Upload
7. Ver o vídeo processado no feed

---

## 5. Variáveis de Ambiente — Referência Completa

### 5.1 Backend (.env)

| Variável | Obrigatório | Padrão | Descrição |
|----------|-------------|--------|-----------|
| `APP_NAME` | Não | `CurtaStream` | Nome da aplicação |
| `APP_VERSION` | Não | `1.0.0` | Versão |
| `DEBUG` | Não | `false` | Modo debug |
| `SECRET_KEY` | **Sim** | — | Chave secreta JWT (32+ bytes hex) |
| `ALGORITHM` | Não | `HS256` | Algoritmo JWT |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Não | `60` | Expiração access token (min) |
| `REFRESH_TOKEN_EXPIRE_DAYS` | Não | `7` | Expiração refresh token (dias) |
| `ENCRYPTION_KEY` | **Sim** | — | Chave AES-256 (exatos 32 caracteres) |
| `DATABASE_URL` | **Sim** | — | PostgreSQL URL com asyncpg |
| `PUBLIC_URL` | Não | `http://localhost:3000` | URL público para media |
| `ALLOWED_ORIGINS` | Não | JSON array | Origens CORS permitidas |
| `MAX_UPLOAD_SIZE_MB` | Não | `4096` | Tamanho máximo upload (MB) |
| `UPLOAD_DIR` | Não | `uploads/originals` | Diretório vídeos originais |
| `COMPRESSED_DIR` | Não | `uploads/compressed` | Diretório vídeos comprimidos |
| `THUMBNAIL_DIR` | Não | `uploads/thumbnails` | Diretório thumbnails |
| `CURTA_DIR` | Não | `uploads/curta` | Diretório ficheiros .curta |
| `CAPA_DIR` | Não | `uploads/capas` | Diretório capas |
| `LIVE_HLS_DIR` | Não | `uploads/live-hls` | Diretório HLS lives |
| `VIDEO_CODEC` | Não | `libx264` | Codec FFmpeg |
| `VIDEO_CRF` | Não | `23` | Qualidade FFmpeg (0-51) |
| `VIDEO_PRESET` | Não | `medium` | Preset FFmpeg |
| `AUDIO_CODEC` | Não | `aac` | Codec áudio FFmpeg |
| `AUDIO_BITRATE` | Não | `128k` | Bitrate áudio |
| `THUMBNAIL_WIDTH` | Não | `640` | Largura thumbnail (px) |
| `THUMBNAIL_HEIGHT` | Não | `360` | Altura thumbnail (px) |
| `BCRYPT_ROUNDS` | Não | `12` | Rounds do bcrypt |
| `CA_CERT_PEM` | Não | — | Certificado CA (base64) |
| `CA_KEY_PEM` | Não | — | Chave privada CA (base64) |
| `CA_KEY_PASSWORD` | Não | — | Password da chave CA |
| `R2_ACCESS_KEY_ID` | Se `USE_R2=true` | — | Access Key Cloudflare R2 |
| `R2_SECRET_ACCESS_KEY` | Se `USE_R2=true` | — | Secret Key Cloudflare R2 |
| `R2_ENDPOINT` | Se `USE_R2=true` | — | Endpoint R2 |
| `R2_PUBLIC_URL` | Se `USE_R2=true` | — | URL público R2 |
| `R2_REGION` | Não | `auto` | Região R2 |
| `R2_BUCKET_VIDEOS` | Não | `curta-media` | Bucket R2 para vídeos |
| `R2_BUCKET_THUMBNAILS` | Não | `curta-media` | Bucket R2 para thumbnails |
| `USE_R2` | Não | `false` | Usar R2 em vez de armazenamento local |

### 5.2 Frontend (.env)

| Variável | Obrigatório | Padrão | Descrição |
|----------|-------------|--------|-----------|
| `EXPO_PUBLIC_API_URL` | **Sim** | `http://localhost:3000/api/v1` | URL base da API |

---

## 6. Solução de Problemas Comuns

### 6.1 Backend

| Problema | Causa provável | Solução |
|----------|---------------|---------|
| `ModuleNotFoundError` | Dependências não instaladas | `pip install -r requirements.txt` |
| `could not connect to server` | PostgreSQL não está a correr | Iniciar PostgreSQL: `pg_ctl start` ou via service |
| `FATAL: database "curtastream" does not exist` | BD não criada | `createdb curtastream` |
| `No such revision` | Migrações por aplicar | `alembic upgrade head` |
| `ffprobe not found` | FFmpeg não instalado ou não está no PATH | Instalar FFmpeg e adicionar ao PATH |
| `[Errno 2] No such file or directory` | MediaMTX binário não encontrado | Ignorar (não afeta o funcionamento normal sem live) |
| `422 Unprocessable Entity` | Payload inválido | Verificar documentação Swagger em `/docs` |
| `429 Too Many Requests` | Rate limit excedido | Aguardar 1 minuto ou aumentar `default_limits` |

### 6.2 Frontend

| Problema | Causa provável | Solução |
|----------|---------------|---------|
| `Network Error` / CORS | Backend não está a correr | Iniciar backend: `uvicorn main:app --reload` |
| `Network Error` / CORS | Proxy não está a correr | `node proxy.mjs` |
| Conexão recusada na porta 3000 | Proxy não iniciado | `npm run proxy` |
| `Unable to resolve module` | Dependências não instaladas | `npm install` |
| `TypeError: Cannot read property` | Versão TypeScript incompatível | `npm run typecheck` |
| Estado "pendente" no upload | Backend a processar vídeo (pode demorar) | Aguardar e fazer refresh |
| `EXPO_PUBLIC_*` não funciona | Variável sem prefixo `EXPO_PUBLIC_` | Renomear a variável |
| ecrã branco no web | Proxy não está a responder | Verificar se `node proxy.mjs` está a correr |

### 6.3 Base de Dados

```bash
# Reset completo (apaga todos os dados)
dropdb curtastream
createdb curtastream
alembic upgrade head

# Verificar tabelas
psql -U postgres -d curtastream -c "\dt"

# Ver conteúdo de uma tabela
psql -U postgres -d curtastream -c "SELECT * FROM users;"
```

### 6.4 FFmpeg

```bash
# Verificar instalação
ffmpeg -version
ffprobe -version

# Testar compressão manual
ffmpeg -i input.mp4 -c:v libx264 -crf 23 -preset medium -c:a aac -b:a 128k output.mp4
```

---

> **Documentos relacionados:**
> - [`docs/arquitetura.md`](docs/arquitetura.md) — Arquitetura completa com diagramas
> - [`docs/api-frontend.md`](docs/api-frontend.md) — Documentação da API
> - [`docs/autenticacao.md`](docs/autenticacao.md) — Fluxo de autenticação detalhado
