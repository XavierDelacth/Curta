import asyncio
import subprocess
import sys
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import aiofiles
import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy import select
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import settings
from app.core.logging import setup_logging
from app.db.database import get_session_factory
from app.services.live_service import start_auto_termination_loop
from app.api.v1.routes import admin, auth, catalog, live, users, curtas, lookup, streaming, download, interacoes
from app.api.v1.routes import certificates as certificates_router

_mediamtx_process: subprocess.Popen | None = None


def _start_mediamtx() -> subprocess.Popen | None:
    """Inicia o MediaMTX em background com log para ficheiro."""
    mediamtx_bin = Path("mediamtx/bin/mediamtx.exe" if sys.platform == "win32" else "mediamtx/bin/mediamtx")
    if not mediamtx_bin.exists():
        return None
    mediamtx_config = Path("mediamtx/mediamtx.yml")
    cmd = [str(mediamtx_bin)]
    if mediamtx_config.exists():
        cmd.append(str(mediamtx_config))
    log_file = Path(f"mtx_test_{datetime.now().strftime('%Y-%m-%d')}_restart.txt").open("w")
    proc = subprocess.Popen(cmd, stdout=log_file, stderr=subprocess.STDOUT)
    return proc


def _stop_mediamtx(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()

setup_logging()

limiter = Limiter(key_func=get_remote_address, default_limits=["60/minute"])


async def seed_roles():
    """Insere na base de dados os papéis predefinidos (espectador, realizador, admin)
     se ainda não existirem."""
    factory = get_session_factory()
    async with factory() as session:
        from app.models import Role
        result = await session.execute(select(Role))
        if result.first():
            return
        import uuid
        roles = [
            Role(id=uuid.uuid4(), nome="espectador", descricao="Utilizador comum que pode ver e pesquisar curtas"),
            Role(id=uuid.uuid4(), nome="realizador", descricao="Pode criar, enviar e gerir as suas próprias curtas"),
            Role(id=uuid.uuid4(), nome="admin", descricao="Acesso total ao sistema"),
        ]
        for role in roles:
            session.add(role)
        await session.commit()


async def seed_categorias():
    """Insere na base de dados as categorias predefinidas (Drama, Comédia, Terror, etc.)
     se ainda não existirem."""
    factory = get_session_factory()
    async with factory() as session:
        from app.models import Categoria
        result = await session.execute(select(Categoria))
        if result.first():
            return
        import uuid
        from app.models.base import utcnow
        categorias = [
            Categoria(id=uuid.uuid4(), nome="Drama", descricao="Filmes dramáticos", criado_em=utcnow()),
            Categoria(id=uuid.uuid4(), nome="Comédia", descricao="Filmes de comédia", criado_em=utcnow()),
            Categoria(id=uuid.uuid4(), nome="Terror", descricao="Filmes de terror", criado_em=utcnow()),
            Categoria(id=uuid.uuid4(), nome="Ficção Científica", descricao="Filmes de ficção científica", criado_em=utcnow()),
            Categoria(id=uuid.uuid4(), nome="Documentário", descricao="Documentários", criado_em=utcnow()),
            Categoria(id=uuid.uuid4(), nome="Animação", descricao="Filmes de animação", criado_em=utcnow()),
        ]
        for cat in categorias:
            session.add(cat)
        await session.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Gerencia o ciclo de vida da aplicação: cria diretórios necessários,
     insere dados iniciais e inicia o MediaMTX ao arrancar."""
    global _mediamtx_process, _mediamtx_client
    for d in [settings.UPLOAD_DIR, settings.COMPRESSED_DIR, settings.THUMBNAIL_DIR, settings.CURTA_DIR, settings.LIVE_HLS_DIR, settings.CAPA_DIR]:
        Path(d).mkdir(parents=True, exist_ok=True)

    _mediamtx_process = _start_mediamtx()

    # Tabelas geridas pelo Alembic — não usar create_tables()
    await seed_roles()
    await seed_categorias()

    # Iniciar auto-terminação de lives stale
    auto_term_task = await start_auto_termination_loop(get_session_factory())

    _mediamtx_client = httpx.AsyncClient(timeout=10, follow_redirects=True)

    yield

    auto_term_task.cancel()
    try:
        await auto_term_task
    except asyncio.CancelledError:
        pass
    _stop_mediamtx(_mediamtx_process)
    await _mediamtx_client.aclose()


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Middleware que adiciona cabeçalhos de segurança (CSP, HSTS, X-Frame-Options, etc.)
     a todas as respostas — exceto segmentos HLS live, onde adiciona overhead."""
    async def dispatch(self, request: Request, call_next):
        """Adiciona cabeçalhos de segurança a todas as respostas HTTP."""
        path = request.url.path
        if path.startswith("/live-hls/"):
            return await call_next(request)
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        r2_host = settings.R2_PUBLIC_URL.replace("https://", "").split("/")[0] if settings.R2_PUBLIC_URL else ""
        csp_img = f"img-src 'self' https://fastapi.tiangolo.com data: https://{r2_host}" if r2_host else "img-src 'self' https://fastapi.tiangolo.com data:"
        csp_connect = f"connect-src 'self' https://{r2_host}" if r2_host else "connect-src 'self'"
        response.headers["Content-Security-Policy"] = (
            f"default-src 'self'; "
            f"script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            f"style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            f"{csp_img}; "
            f"font-src 'self' data:; "
            f"{csp_connect}"
        )
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        return response


app = FastAPI(
    title="CurtaStream API",
    description="Plataforma de Curtas-Metragens — Backend API",
    version=settings.APP_VERSION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)  # Instância principal da aplicação FastAPI com documentação interativa em /docs e /redoc.

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for _d in [settings.UPLOAD_DIR, settings.COMPRESSED_DIR, settings.THUMBNAIL_DIR, settings.CURTA_DIR, settings.LIVE_HLS_DIR, settings.CAPA_DIR]:
    Path(_d).mkdir(parents=True, exist_ok=True)

if not settings.USE_R2:
    app.mount("/api/v1/thumbnails", StaticFiles(directory=settings.THUMBNAIL_DIR), name="thumbnails")
    app.mount("/thumbnails", StaticFiles(directory=settings.THUMBNAIL_DIR), name="thumbnails_root")

app.mount("/capas", StaticFiles(directory=settings.CAPA_DIR), name="capas")

app.include_router(auth.router,      prefix="/api/v1/auth",      tags=["Autenticação"])
app.include_router(admin.router,     prefix="/api/v1/admin",     tags=["Administração"])
app.include_router(catalog.router,   prefix="/api/v1/catalog",   tags=["Catálogo"])
app.include_router(users.router,     prefix="/api/v1/users",     tags=["Utilizadores"])
app.include_router(curtas.router,    prefix="/api/v1/curtas",    tags=["Curtas"])
app.include_router(streaming.router, prefix="/api/v1/streaming", tags=["Streaming"])
app.include_router(lookup.router,   prefix="/api/v1/lookup",   tags=["Lookup"])
app.include_router(download.router,  prefix="/api/v1/download",  tags=["Download"])
app.include_router(interacoes.router, prefix="/api/v1/interacoes", tags=["Interações"])
app.include_router(live.router,               prefix="/api/v1/live",               tags=["Live Streaming"])
app.include_router(certificates_router.router, prefix="/api/v1/certificates",        tags=["Certificados"])


MEDIAMTX_HLS_URL = "http://localhost:8888"
_mediamtx_client: httpx.AsyncClient | None = None


@app.api_route("/live-hls/{path:path}", methods=["GET", "HEAD"])
async def serve_live_hls(path: str, request: Request):
    """Serve HLS segments: from disk (RTMP/FFmpeg) or proxy to MediaMTX (WHIP).

    MediaMTX usa index.m3u8 como nome da playlist (em vez de master.m3u8).
    O proxy faz a tradução master.m3u8 → index.m3u8 quando necessário.

    MediaMTX redireciona /index.m3u8 → /index.m3u8?session=... (302).
    O httpx deve seguir o redirect e passar os query params para os segments.
    """
    file_path = Path(settings.LIVE_HLS_DIR) / path
    if file_path.exists() and file_path.is_file():
        # Leitura async em chunks — não bloqueia o event loop a cada segmento
        async def _stream_file():
            async with aiofiles.open(file_path, "rb") as f:
                while True:
                    chunk = await f.read(65536)
                    if not chunk:
                        break
                    yield chunk
        headers = {}
        if path.endswith(".m3u8"):
            headers["Cache-Control"] = "no-cache"
        return StreamingResponse(_stream_file(), media_type=_hls_mime(path), headers=headers)

    mediamtx_path = path.replace("/master.m3u8", "/index.m3u8")

    if request.url.query:
        mediamtx_url = f"{MEDIAMTX_HLS_URL}/{mediamtx_path}?{request.url.query}"
    else:
        mediamtx_url = f"{MEDIAMTX_HLS_URL}/{mediamtx_path}"

    try:
        resp = await _mediamtx_client.get(mediamtx_url)
        if resp.status_code == 200:
            headers = {}
            if path.endswith(".m3u8"):
                # no-cache: permite validação condicional sem servir conteúdo desatualizado
                headers["Cache-Control"] = "no-cache"
            return StreamingResponse(
                resp.aiter_bytes(),
                status_code=resp.status_code,
                media_type=_hls_mime(path),
                headers=headers,
            )
    except httpx.RequestError:
        pass

    return Response(status_code=404)


def _hls_mime(path: str) -> str:
    if path.endswith(".m3u8"):
        return "application/vnd.apple.mpegurl"
    if path.endswith(".ts"):
        return "video/mp2t"
    if path.endswith(".m4s"):
        return "video/iso.segment"
    if path.endswith(".mp4"):
        return "video/mp4"
    return "application/octet-stream"


@app.get("/health", tags=["Sistema"])
async def health():
    """Endpoint de verificação de saúde da API — retorna o estado e a versão atual da aplicação."""
    return {"status": "ok", "version": settings.APP_VERSION}
