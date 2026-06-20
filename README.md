# CurtaStream Backend

Plataforma de streaming de curtas-metragens com formato encriptado `.curta` (AES-256-CBC), streaming adaptativo HLS e API RESTful.

## Instalação

### Pré-requisitos

- Python 3.12+
- PostgreSQL 15+
- FFmpeg (com ffprobe)
- Git

### Setup

```bash
# Clonar o repositório
git clone <repo-url>
cd curta_backend

# Criar ambiente virtual
python -m venv venv

# Ativar (Windows)
venv\Scripts\activate
# Ativar (Linux/Mac)
# source venv/bin/activate

# Instalar dependências
pip install -r requirements.txt

# Criar base de dados PostgreSQL
createdb curtastream

# Correr migrações
alembic upgrade head
```

## Configuração

Copiar `.env.example` para `.env` e ajustar:

```bash
cp .env.example .env
```

### Variáveis principais

| Variável | Descrição | Exemplo |
|----------|-----------|---------|
| `DATABASE_URL` | URL da base de dados PostgreSQL | `postgresql+asyncpg://user:pass@localhost:5432/curtastream` |
| `SECRET_KEY` | Chave secreta para JWT (32+ caracteres) | gerar com `secrets.token_hex(32)` |
| `ENCRYPTION_KEY` | Chave AES-256 para `.curta` (exatamente 32 caracteres) | |
| `BCRYPT_ROUNDS` | Rounds do bcrypt (12 por omissão) | `12` |
| `MAX_UPLOAD_SIZE_MB` | Tamanho máximo de upload (4 GB) | `4096` |
| `ALLOWED_ORIGINS` | Origens CORS permitidas (JSON array) | |

### Diretórios de upload (criados automaticamente)

- `uploads/originals/` — vídeos originais
- `uploads/compressed/` — vídeos comprimidos (apagados após encriptação)
- `uploads/thumbnails/` — thumbnails JPEG
- `uploads/curta/` — ficheiros `.curta` encriptados

## Execução

### Servidor de desenvolvimento

```bash
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

A API fica disponível em `http://localhost:8000`.  
Documentação interativa em `http://localhost:8000/docs`.

### Testes

```bash
# Todos os testes
python -m pytest tests/

# Com relatório visual
python run_tests.py

# Com cobertura
pytest tests/ --cov=app
```

### Migrações Alembic

```bash
# Criar nova migração
alembic revision --autogenerate -m "descricao"

# Aplicar migrações
alembic upgrade head

# Reverter
alembic downgrade -1
```

## Estrutura do projeto

```
curta_backend/
├── app/
│   ├── api/v1/routes/   # Endpoints REST
│   ├── core/            # Config, logging, security
│   ├── db/              # Sessão de base de dados
│   ├── models/          # Modelos SQLAlchemy
│   ├── schemas/         # Schemas Pydantic
│   └── services/        # Lógica de negócio (compressão, encriptação)
├── alembic/             # Migrações da base de dados
├── tests/               # Suite de testes (81 testes)
├── docs/                # Documentação adicional
├── uploads/             # Ficheiros de media
├── main.py              # Ponto de entrada
└── run_tests.py         # Script de testes com output formatado
```

## Funcionalidades principais

- **Formato `.curta`** — encriptação AES-256-CBC proprietária
- **Streaming com desencriptação on-the-fly** — suporta Range Requests
- **Streaming adaptativo HLS** — gera 3 variantes (480p, 720p, 1080p) no upload
- **Download** — serve `.curta` encriptado ou MP4 desencriptado (`?desencriptar=true`)
- **Autenticação JWT** — access + refresh tokens
- **Rate limiting** — integrado com slowapi
- **Soft-delete** — comentários, avaliações, favoritos, downloads
- **Dashboard administrativo** — estatísticas do sistema
