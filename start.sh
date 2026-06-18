#!/usr/bin/env bash
set -e

# Correr as migrações da base de dados
alembic upgrade head

# Iniciar o servidor
exec uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}"
