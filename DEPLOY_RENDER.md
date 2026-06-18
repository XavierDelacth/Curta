# CurtaStream API — Deploy no Render

## Project Details

- **Framework:** FastAPI (Python)
- **Server:** Uvicorn
- **Database:** PostgreSQL + asyncpg
- **Migrations:** Alembic
- **Auth:** JWT (python-jose)
- **Rate Limiting:** SlowAPI

## Important Files Created/Modified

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
```

### `start.sh`
```bash
#!/usr/bin/env bash
set -e
alembic upgrade head
exec uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}"
```

### `app/core/config.py` — Key fix: `DATABASE_URL` validator
The config automatically:
- Adds `+asyncpg` if missing from URL
- Strips libpq query params (`sslmode`, `channel_binding`) that asyncpg doesn't accept
- SSL is passed via `connect_args` in `app/db/database.py`

### `app/db/database.py` — Key fix: SSL
```python
connect_args={"ssl": "require"}
```

### `alembic/env.py` — Key fix: SSL for migrations
```python
connect_args={"ssl": "require"}
```

## Steps to Deploy

### 1. Push code to GitHub
```bash
git add .
git commit -m "Deploy config"
git push
```

### 2. Create PostgreSQL on Render
- Go to Render Dashboard → **New** → **PostgreSQL**
- Choose region (same as web service)
- After creation, copy the **Internal Database URL**
- It looks like: `postgresql://user:password@host:port/dbname`
- This URL is used in the next step

### 3. Create Web Service on Render
- Go to Render Dashboard → **New** → **Web Service**
- Connect your GitHub repository
- **Root Directory:** (leave empty)
- **Runtime:** Python 3
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `./start.sh`
- **Plan:** Free

### 4. Set Environment Variables (in Web Service settings)

| Key | Value | Notes |
|-----|-------|-------|
| `DATABASE_URL` | `postgresql://user:pass@host:port/dbname` | Internal DB URL from step 2 (without `+asyncpg`, without `?sslmode=require`) |
| `SECRET_KEY` | `python -c "import secrets; print(secrets.token_hex(32))"` | Generate a secure key |
| `ENCRYPTION_KEY` | exactly 32 characters | e.g. `umaChaveMuitoForteCom32carac!` |
| `ALLOWED_ORIGINS` | `["https://your-frontend.vercel.app"]` | Your frontend domain |
| `DEBUG` | `false` | |

### 5. Deploy
- Click **Create Web Service** or **Manual Deploy** → **Deploy latest commit**
- Wait for build and deploy
- Check **Logs** if there are errors

## Troubleshooting Errors We Fixed

1. **pydantic-core build fail** → Updated pydantic from 2.9.2 to 2.13.4 (Python 3.14 wheel)
2. **asyncpg build fail** → Updated asyncpg from 0.29.0 to 0.31.0 (Python 3.14 wheel)
3. **SQLAlchemy typing.Union error** → Updated SQLAlchemy from 2.0.36 to 2.0.50 (Python 3.14 support)
4. **psycopg2 not found** → Added validator to add `+asyncpg` to URL automatically
5. **sslmode/channel_binding unexpected kwargs** → Strip libpq query params from URL
6. **SSL required** → Pass `ssl="require"` via `connect_args`
7. **Password auth failed** → User must create Render PostgreSQL and set correct `DATABASE_URL`

## Project Structure
```
curta_backend/
├── app/
│   ├── api/v1/routes/   (auth, users, curtas, admin, streaming, download, lookup)
│   ├── core/            (config, logging)
│   ├── db/              (database session)
│   ├── models/          (SQLAlchemy models)
│   ├── schemas/         (Pydantic schemas)
│   ├── services/        (business logic)
│   └── utils/           (utilities)
├── alembic/             (migrations)
├── main.py              (entry point)
├── requirements.txt
├── runtime.txt
├── render.yaml
└── start.sh
```

## What to Tell Claude

Send Claude this message:

```
Help me deploy this FastAPI project on Render.

GitHub repo: https://github.com/XavierDelacth/Curta

Steps I need to do:
1. Create a PostgreSQL database on Render
2. Create a Web Service connected to my repo
3. Set environment variables:
   - DATABASE_URL (the Internal DB URL from Render PostgreSQL)
   - SECRET_KEY (secure random key)
   - ENCRYPTION_KEY (32 chars)
   - ALLOWED_ORIGINS (frontend domain)
   - DEBUG (false)

Build Command: pip install -r requirements.txt
Start Command: ./start.sh
Root Directory: (empty)

The project uses Python with FastAPI, SQLAlchemy async, asyncpg, Alembic.
The config already has validators to handle asyncpg compatibility.
```
