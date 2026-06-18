# CurtaStream API — Deploy no Render

## Stack

- **Framework:** FastAPI (Python 3.12)
- **Servidor:** Uvicorn
- **Base de Dados:** PostgreSQL + asyncpg
- **Migrations:** Alembic
- **Autenticação:** JWT (python-jose)
- **Rate Limiting:** SlowAPI

## Estrutura do Projeto

```
curta_backend/
├── app/
│   ├── api/v1/routes/   # Rotas (auth, users, curtas, admin, streaming, download, lookup)
│   ├── core/            # Configuração, logging
│   ├── db/              # Sessão da base de dados
│   ├── models/          # SQLAlchemy models
│   ├── schemas/         # Pydantic schemas
│   ├── services/        # Lógica de negócio
│   └── utils/           # Utilitários
├── alembic/             # Migrations
├── main.py              # Entry point da aplicação
├── requirements.txt     # Dependências
├── runtime.txt          # Versão do Python
├── render.yaml          # Configuração Blueprint do Render
└── start.sh             # Script de inicialização
```

## Ficheiros de Configuração para Render

### `render.yaml`

```yaml
services:
  - type: web
    name: curta-backend
    env: python
    region: frankfurt
    plan: free
    buildCommand: pip install -r requirements.txt
    startCommand: ./start.sh
    envVars:
      - key: DEBUG
        value: "false"
      - key: SECRET_KEY
        sync: false
      - key: ENCRYPTION_KEY
        sync: false
      - key: DATABASE_URL
        sync: false
      - key: ALLOWED_ORIGINS
        sync: false
      # ... restantes variáveis com valores default
```

### `start.sh`

```bash
#!/usr/bin/env bash
set -e
alembic upgrade head                          # corre migrações
exec uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}"  # inicia servidor
```

## Passos para Deploy

### 1. Push para GitHub/GitLab

```bash
git add .
git commit -m "Adiciona config para Render"
git push
```

### 2. Criar PostgreSQL no Render

- Dashboard → New → PostgreSQL
- Guardar a **Internal Database URL**

### 3. Criar Web Service no Render

- Dashboard → New → Web Service
- Ligar ao repositório
- **Root Directory:** (vazio)
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `./start.sh`
- **Plan:** Free

### 4. Environment Variables (definir manualmente no Dashboard)

| Key | Value |
|-----|-------|
| `SECRET_KEY` | `python -c "import secrets; print(secrets.token_hex(32))"` |
| `ENCRYPTION_KEY` | Exactamente 32 caracteres |
| `DATABASE_URL` | Internal DB URL + `+asyncpg` (ex: `postgresql+asyncpg://...`) |
| `ALLOWED_ORIGINS` | `["https://teu-frontend.vercel.app"]` |
| `DEBUG` | `false` |

### 5. (Opcional) Usar Render Blueprint

Se preferir configurar tudo por código, ligar o Blueprint:

- Render Dashboard → Blueprint → Connect repository
- O `render.yaml` é lido automaticamente
- Apenas as variáveis marcadas com `sync: false` precisam de ser preenchidas manualmente

## Notas Importantes

- **FFmpeg** pode não estar disponível no plano free. Se o processamento de vídeo falhar, considera um plano superior (Starter ~$7/mês) ou um serviço externo.
- **Uploads** são perdidos em cada deploy (filesystem efémero). Para persistência, usa Cloudinary/S3 ou um Render Disk.
- **Logs** estão disponíveis no Dashboard do Render em Logs.
- O **health check** está em `/health`.

## Comandos Úteis (local)

```bash
# Instalar dependências
pip install -r requirements.txt

# Correr migrações
alembic upgrade head

# Iniciar servidor local
uvicorn main:app --reload

# Testes
pytest
```
