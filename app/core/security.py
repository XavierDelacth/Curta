import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from jose import JWTError, jwt
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.database import get_db
from app.models.certificate import UserCertificate

# ── Contexto de hashing (bcrypt) ──────────────────────────────────────────────
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto", bcrypt__rounds=settings.BCRYPT_ROUNDS)

# ── Esquema de autenticação Bearer ────────────────────────────────────────────
bearer_scheme = HTTPBearer()


# ─────────────────────────────────────────────────────────────────────────────
# Passwords
# ─────────────────────────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    """Recebe a senha em texto limpo e devolve o hash bcrypt para guardar na BD."""
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Compara a senha introduzida pelo utilizador com o hash guardado na BD."""
    return pwd_context.verify(plain_password, hashed_password)


# ─────────────────────────────────────────────────────────────────────────────
# JWT – criação de tokens
# ─────────────────────────────────────────────────────────────────────────────

def create_access_token(
    data: dict,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """
    Cria um token de acesso JWT de curta duração (padrão: 60 min).

    O payload inclui:
      - os dados fornecidos (ex: {"sub": user_id, "role": "realizador"})
      - "exp": data de expiração
      - "type": "access" para distinguir do refresh token
    """
    payload = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload.update({"exp": expire, "type": "access"})
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token(data: dict) -> str:
    """
    Cria um refresh token JWT de longa duração (padrão: 7 dias).
    Usado para emitir novos access tokens sem forçar novo login.
    """
    payload = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(
        days=settings.REFRESH_TOKEN_EXPIRE_DAYS
    )
    payload.update({"exp": expire, "type": "refresh"})
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


# ─────────────────────────────────────────────────────────────────────────────
# JWT – validação de tokens
# ─────────────────────────────────────────────────────────────────────────────

def decode_token(token: str) -> dict:
    """
    Descodifica e valida um token JWT.
    Lança HTTP 401 se o token for inválido, expirado ou mal formado.
    """
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
        )
        return payload
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido ou expirado",
            headers={"WWW-Authenticate": "Bearer"},
        )


# ─────────────────────────────────────────────────────────────────────────────
# Dependências FastAPI – injectar nas rotas com Depends()
# ─────────────────────────────────────────────────────────────────────────────

async def get_current_user_optional(
    request: Request,
) -> dict | None:
    """
    Versão opcional do get_current_user: devolve None (em vez de 403/401)
    quando não há token ou ele é inválido. Útil para rotas GET públicas.
    """
    auth = request.headers.get("Authorization")
    if not auth or not auth.startswith("Bearer "):
        return None
    try:
        payload = jwt.decode(
            auth[7:],
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
        )
        if payload.get("type") != "access":
            return None
        return payload
    except JWTError:
        return None


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> dict:
    """
    Dependência base: extrai e valida o Bearer token do cabeçalho Authorization.
    Devolve o payload do JWT (contém sub, role, exp).

    Uso nas rotas:
        @router.get("/me")
        async def get_me(current_user: dict = Depends(get_current_user)):
            ...
    """
    payload = decode_token(credentials.credentials)

    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="É necessário um token de acesso, não um refresh token",
        )

    return payload


async def require_realizador(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Dependência: garante que o utilizador autenticado tem role 'realizador' ou 'admin'
    E possui um certificado digital ativo. Lança HTTP 403 caso contrário.

    Uso nas rotas:
        @router.post("/curtas")
        async def criar_curta(user: dict = Depends(require_realizador)):
            ...
    """
    if current_user.get("role") not in ("realizador", "admin", "administrador"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="O utilizador não tem permissão para publicar vídeos",
        )

    result = await db.execute(
        select(UserCertificate).where(
            UserCertificate.user_id == uuid.UUID(current_user["sub"]),
            UserCertificate.revoked == False,
            UserCertificate.valid_until > datetime.now(timezone.utc),
        )
    )
    cert = result.scalar_one_or_none()
    if not cert:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="É necessário ter um certificado digital ativo para publicar vídeos. Emitir em Perfil > Certificado Digital.",
        )

    return current_user


async def require_admin(
    current_user: dict = Depends(get_current_user),
) -> dict:
    """
    Dependência: garante que o utilizador autenticado tem role 'admin'.
    Lança HTTP 403 caso contrário.
    """
    if current_user.get("role") not in ("admin", "administrador"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acesso reservado a administradores",
        )
    return current_user
