# Revisão do Backend — Grupo 20: Plataforma de Curtas-Metragens

> Documento de revisão para o **OpenCode**. Analisa e valida se o backend (FastAPI + Python) cobre todos os requisitos obrigatórios do enunciado do Projeto Final Multimídia 2026, com foco no tema do Grupo 20.

---

## Contexto do Projecto

**Tema:** Plataforma de Curtas-Metragens (equivalente a um Vimeo/YouTube focado em curtas)
**Backend:** FastAPI (Python assíncrono)
**Base de dados:** PostgreSQL via SQLAlchemy async + asyncpg
**Formato proprietário de vídeo:** `.curta` (encriptado com AES-256-CBC)
**Compressão de vídeo:** FFmpeg via `asyncio.create_subprocess_exec`

---

## Checklist de Revisão — Requisitos Obrigatórios do Enunciado

Para cada requisito, o OpenCode deve verificar se existe implementação real no código (não apenas declaração), e assinalar como ✅ implementado, ⚠️ parcial ou ❌ ausente.

---

### 1. API RESTful

**O que verificar:**

- Todos os endpoints seguem semântica HTTP correcta (`GET`, `POST`, `PUT`/`PATCH`, `DELETE`)
- Respostas usam códigos de status adequados (`200`, `201`, `204`, `400`, `401`, `403`, `404`, `422`, `500`)
- Os recursos estão organizados por entidade (ex.: `/curtas`, `/utilizadores`, `/streaming`)
- Existe documentação automática disponível em `/docs` (Swagger) e `/redoc`
- Os erros retornam JSON estruturado com campo `detail` (padrão FastAPI)

**Endpoints mínimos esperados:**

```
# Autenticação
POST   /auth/register
POST   /auth/login
POST   /auth/refresh
POST   /auth/logout

# Curtas
GET    /curtas                  → listagem paginada com filtros
GET    /curtas/{id}             → detalhe
POST   /curtas                  → criar (requer auth)
PUT    /curtas/{id}             → editar (dono ou admin)
DELETE /curtas/{id}             → remover (dono ou admin)

# Upload
POST   /curtas/{id}/upload      → envio do ficheiro de vídeo

# Streaming
GET    /curtas/{id}/stream      → stream online (VOD)
GET    /curtas/{id}/download    → download do ficheiro .curta encriptado

# Utilizadores
GET    /utilizadores/me         → perfil do utilizador autenticado
PUT    /utilizadores/me         → actualizar perfil
PUT    /utilizadores/me/password

# Admin
GET    /admin/utilizadores      → listar todos (role: admin)
DELETE /admin/curtas/{id}       → remover qualquer curta
```

---

### 2. Gestão de Utilizadores e Autenticação

**O que verificar:**

- Registo cria utilizador com password em hash bcrypt (nunca em texto simples)
- Login devolve `access_token` (JWT de curta duração) e `refresh_token` (JWT de longa duração)
- Endpoint protegido rejeita pedido sem token com `401 Unauthorized`
- Endpoint protegido rejeita token expirado com `401 Unauthorized`
- Sistema de roles implementado (`utilizador`, `admin`) com verificação via dependency injection

**Dependências FastAPI esperadas:**

```python
# Verificar se existem estas dependências (ou equivalentes)
get_current_user()         # extrai e valida o JWT
require_admin()            # verifica role == "admin"
get_current_active_user()  # verifica se conta está activa
```

**Verificar no modelo `User`:**

```python
# Campos mínimos esperados na tabela `users`
id           # UUID ou SERIAL
email        # único, indexado
username     # único
password_hash
role         # enum: "utilizador" | "admin"
is_active    # bool
created_at
updated_at
```

---

### 3. Upload de Conteúdos

**O que verificar:**

- O endpoint de upload aceita `multipart/form-data` com o ficheiro de vídeo
- Valida o tipo MIME do ficheiro antes de processar (apenas `video/*`)
- Após recepção, desencadeia automaticamente o pipeline de compressão (FFmpeg)
- O ficheiro original é descartado após compressão e encriptação
- Guarda metadados na base de dados (título, descrição, género, ano, duração, tamanho)
- A barra de progresso do upload é suportada (resposta com `StreamingResponse` ou WebSocket)

**Pipeline esperado após upload:**

```
Ficheiro recebido (multipart)
    │
    ▼
Validação MIME + tamanho
    │
    ▼
Compressão FFmpeg → H.264/H.265 (ficheiro .mp4 temporário)
    │
    ▼
Encriptação AES-256-CBC → ficheiro .curta
    │
    ▼
Escrita em disco com aiofiles
    │
    ▼
Registo na base de dados (metadados + path)
    │
    ▼
Remoção dos ficheiros temporários
```

---

### 4. Compressão Automática dos Ficheiros (OBRIGATÓRIO — reprovação se ausente)

**O que verificar:**

- FFmpeg é chamado de forma assíncrona via `asyncio.create_subprocess_exec` (nunca `subprocess.run` síncrono)
- O codec de vídeo usado é H.264 (`libx264`) ou H.265 (`libx265`)
- O parâmetro `-crf` está configurado (qualidade controlada, recomendado entre 23–28)
- O código verifica o `returncode` do FFmpeg e lança excepção em caso de falha
- Existe um relatório de compressão guardado (tamanho original, tamanho final, taxa de compressão, tempo de processamento)

**Verificar se existe registo comparativo na BD:**

```python
# Campos esperados em CompressionLog ou similar
original_size_bytes
compressed_size_bytes
compression_ratio       # = 1 - (compressed / original)
codec_used              # "libx264" | "libx265"
crf_value
processing_time_seconds
created_at
```

> ⚠️ O enunciado exige explicitamente um **Relatório Comparativo** com tamanho original, tamanho comprimido, taxa de compressão, qualidade percebida e tempo de processamento.

---

### 5. Streaming dos Conteúdos (OBRIGATÓRIO — reprovação se ausente)

**O que verificar:**

- Streaming VOD implementado com suporte a **HTTP Range Requests** (cabeçalhos `Range` / `Content-Range`)
- O endpoint de streaming lê o ficheiro `.curta`, desencripta em memória e envia o stream de bytes
- A desencriptação não escreve o vídeo decifrado em disco (deve ser feita em memória ou em chunks)
- O cliente consegue fazer seek (avançar/retroceder) sem reiniciar o download do zero
- Headers de resposta correctos:

```
HTTP/1.1 206 Partial Content
Content-Type: video/mp4
Content-Range: bytes 0-1023/204800
Accept-Ranges: bytes
```

**Verificar implementação do Range Request:**

```python
# Verificar se o endpoint de streaming:
# 1. Lê o cabeçalho "Range" do pedido
# 2. Calcula start e end do bloco
# 3. Retorna StreamingResponse com status 206
# 4. Desencripta apenas o bloco necessário (ou o ficheiro completo em memória)
```

> ⚠️ Sem Range Requests, o player de vídeo no frontend não consegue fazer seek. O VideoPlayer do frontend (`bufferControl()`) depende desta funcionalidade.

---

### 6. Gestão de Permissões

**O que verificar:**

- Um utilizador não pode editar ou apagar a curta de outro utilizador
- Apenas admins podem remover qualquer curta ou gerir utilizadores
- A verificação é feita no backend, não apenas no frontend
- Endpoints sensíveis têm o decorator de dependência correcta:

```python
@router.delete("/curtas/{id}")
async def deletar_curta(
    id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    curta = await get_curta_or_404(db, id)
    if curta.owner_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Sem permissão")
    ...
```

---

### 7. Registo de Logs

**O que verificar:**

- Existe um sistema de logging configurado (módulo `logging` do Python ou biblioteca externa)
- Logs são escritos para ficheiro e/ou base de dados
- Eventos mínimos registados:
  - Login bem-sucedido e falhado (com IP e timestamp)
  - Upload de conteúdo (quem, o quê, quando)
  - Download/streaming de conteúdo
  - Erros de compressão FFmpeg
  - Operações de admin

**Verificar se existe tabela `logs` ou `audit_log` na base de dados com campos:**

```python
id
user_id         # FK para users (nullable para erros de auth)
action          # enum: "login" | "upload" | "stream" | "download" | "delete" | ...
resource_id     # ID do recurso afectado (UUID)
resource_type   # "curta" | "utilizador" | ...
ip_address
status          # "success" | "failure"
detail          # texto livre
created_at
```

---

### 8. Segurança Básica da Comunicação

**O que verificar:**

- Tokens JWT têm tempo de expiração configurado (access token: máx. 60 min; refresh token: máx. 7 dias)
- Passwords nunca aparecem em respostas da API (verificar schemas Pydantic de output)
- Cabeçalhos de segurança HTTP configurados (pelo menos `X-Content-Type-Options`, `X-Frame-Options`)
- CORS configurado correctamente para apenas aceitar origens conhecidas
- O ficheiro `.env` não está no repositório (verificar `.gitignore`)
- Chave AES usada na encriptação `.curta` é derivada de forma segura (não hardcoded)
- Variável `SECRET_KEY` do JWT não está hardcoded no código

**Verificar configuração CORS:**

```python
# Verificar se origins está restrito (não usar allow_origins=["*"] em produção)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "https://dominio-do-projecto.com"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

---

## Verificação da Arquitectura Interna

### Estrutura de Pastas Esperada

```
backend/
├── app/
│   ├── main.py                  # instância FastAPI, routers, middlewares
│   ├── core/
│   │   ├── config.py            # pydantic-settings (.env)
│   │   ├── security.py          # JWT, hash de passwords
│   │   └── database.py          # engine, sessão async
│   ├── models/                  # modelos SQLAlchemy
│   │   ├── user.py
│   │   ├── curta.py
│   │   ├── compression_log.py
│   │   └── audit_log.py
│   ├── schemas/                 # schemas Pydantic v2
│   │   ├── user.py
│   │   ├── curta.py
│   │   └── auth.py
│   ├── routers/                 # endpoints FastAPI
│   │   ├── auth.py
│   │   ├── curtas.py
│   │   ├── streaming.py
│   │   ├── upload.py
│   │   └── admin.py
│   ├── services/                # lógica de negócio
│   │   ├── compression.py       # FFmpeg async
│   │   ├── encryption.py        # AES-256-CBC
│   │   └── storage.py           # aiofiles
│   └── dependencies.py          # get_current_user, get_db, etc.
├── alembic/                     # migrações
├── tests/                       # pytest + httpx + aiosqlite
├── .env                         # NÃO deve estar no git
├── .env.example                 # versão pública sem valores reais
└── requirements.txt
```

---

### Integração com o Frontend (Arquitetura do Frontend)

O frontend (React/React Native) consome os seguintes serviços do backend. O OpenCode deve verificar se os contratos de API estão alinhados:

| Serviço Frontend | Endpoint Backend esperado | Notas |
|---|---|---|
| `Auth Service → login()` | `POST /auth/login` | Devolve `access_token` + `refresh_token` |
| `Auth Service → refreshToken()` | `POST /auth/refresh` | Recebe `refresh_token`, devolve novo `access_token` |
| `Curtas Service → getAll()` | `GET /curtas?page=&limit=&genre=&year=` | Suporta filtros do `FilterPanel` |
| `Curtas Service → getById()` | `GET /curtas/{id}` | Inclui metadados e URL de stream |
| `Stream Service → getStreamUrl()` | `GET /curtas/{id}/stream` | Range Requests obrigatório |
| `Upload Service → uploadFile()` | `POST /curtas/{id}/upload` | `multipart/form-data`, progresso via headers |
| `Download Service → download()` | `GET /curtas/{id}/download` | Devolve ficheiro `.curta` encriptado |
| `User Service → getProfile()` | `GET /utilizadores/me` | Inclui lista de curtas publicadas |

---

## Pontos Críticos — Reprovação Automática

O enunciado define reprovação automática nos seguintes casos. O OpenCode deve confirmar que nenhum destes se aplica:

| Condição | O que verificar no código |
|---|---|
| **Sem compressão** | Existe chamada real ao FFmpeg com redução de tamanho verificável |
| **Sem streaming** | Existe endpoint com Range Requests e resposta `206 Partial Content` |
| **Sem cliente multiplataforma** | (frontend — fora do escopo deste documento) |

---

## Critérios de Avaliação — Peso por Área

| Critério | Peso | Cobertura neste documento |
|---|---|---|
| Funcionalidades Obrigatórias | 25% | Secções 1, 2, 3, 6 |
| Compressão Multimédia | 10% | Secção 4 |
| Streaming | 15% | Secção 5 |
| Arquitetura Cliente-Servidor | 25% | Secção estrutura + tabela de integração |
| Documentação | 5% | README, logs, schemas |
| Defesa Individual | 10% | Conhecimento do código |

---

## Instruções para o OpenCode

1. **Percorre todos os ficheiros em `app/routers/`, `app/services/` e `app/models/`** e verifica cada ponto desta checklist.
2. **Para cada item marcado como ⚠️ ou ❌**, gera o código corrigido ou em falta.
3. **Prioridade máxima:** compressão FFmpeg assíncrona (secção 4) e streaming com Range Requests (secção 5) — ambos são motivo de reprovação automática.
4. **Não alteres** os schemas Pydantic sem verificar o impacto nos serviços do frontend listados na tabela de integração.
5. **Após revisão**, actualiza o ficheiro `requirements.txt` com todas as dependências em falta.