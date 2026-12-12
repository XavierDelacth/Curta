# Curta

## O que é

Backend da plataforma CurtaStream, desenvolvido em Python com FastAPI. O sistema gere utilizadores, catálogos, autenticação, curtas-metragens, downloads, certificados, interações e transmissões ao vivo.

## Para que serve

O projeto disponibiliza uma API para upload, compressão, armazenamento, reprodução HLS e gestão de conteúdos de curtas-metragens. Pode funcionar em conjunto com uma aplicação web ou móvel.

## Como usar

### Pré-requisitos

- Python 3.10 ou superior
- PostgreSQL
- FFmpeg
- Opcional: MediaMTX para transmissões ao vivo

### Instalação

```bash
git clone https://github.com/XavierDelacth/Curta.git
cd Curta
python -m venv .venv
source .venv/bin/bin/activate
pip install -r requirements.txt
```

No Windows, ative o ambiente com `.venv\Scripts\activate`.

Configure as variáveis necessárias num ficheiro `.env`, sobretudo:

```env
SECRET_KEY=<chave-segura>
ENCRYPTION_KEY=<32-caracteres-exatos>
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/curtastream
```

Crie a base de dados e execute as migrações:

```bash
alembic upgrade head
```

### Execução

```bash
uvicorn main:app --reload
```

A API fica disponível em `http://localhost:8000` e a documentação interativa em `http://localhost:8000/docs`.

### Testes

```bash
pytest
```
