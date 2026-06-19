import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.logging import get_logger
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.db.database import get_db
from app.models import Role, User
from app.models import SystemLog
from app.schemas.schemas import (
    LoginRequest,
    LogoutResponse,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
)

router = APIRouter()
logger = get_logger(__name__)


async def _get_role_name(db: AsyncSession, role_id: uuid.UUID) -> str:
    """Retorna o nome do role a partir do ID, ou 'espectador' como fallback."""
    result = await db.execute(select(Role.nome).where(Role.id == role_id))
    role = result.scalar_one_or_none()
    return role or "espectador"


@router.post("/register", response_model=TokenResponse)
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)):
    """Regista um novo utilizador e retorna tokens de acesso e refresh."""
    result = await db.execute(select(User).where(User.email == body.email))
    result = await db.execute(select(User).where(User.email == body.email))
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email já está registado",
        )

    user = User(
        id=uuid.uuid4(),
        nome=body.nome,
        email=body.email,
        password_hash=hash_password(body.senha),
        role_id=body.role_id,
        status="ativo",
        criado_em=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(user)
    await db.flush()

    role_name = await _get_role_name(db, body.role_id)
    payload = {"sub": str(user.id), "role": role_name}
    access_token = create_access_token(payload)
    refresh_token = create_refresh_token(payload)

    logger.info("Novo registo: %s (%s)", user.email, user.id)

    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    """Autentica o utilizador e devolve tokens. Regista tentativas falhadas nos logs."""
    result = await db.execute(select(User).where(User.email == body.email))
    user = result.scalar_one_or_none()

    if not user or not verify_password(body.senha, user.password_hash):
        log = SystemLog(
            id=uuid.uuid4(),
            tipo_evento="login_falhou",
            descricao=f"Tentativa de login falhada para {body.email}",
            dados_extras={"email": body.email},
        )
        db.add(log)
        await db.flush()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email ou senha incorretos",
        )

    if user.status != "ativo":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Conta desativada",
        )

    role_name = await _get_role_name(db, user.role_id)
    payload = {"sub": str(user.id), "role": role_name}
    access_token = create_access_token(payload)
    refresh_token = create_refresh_token(payload)

    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/logout", response_model=LogoutResponse)
async def logout():
    """Termina a sessão do utilizador (stateless — o cliente descarta o token)."""
    return LogoutResponse()


@router.post("/refresh", response_model=TokenResponse)
async def refresh(body: RefreshRequest, db: AsyncSession = Depends(get_db)):
    """Gera novos tokens a partir de um refresh token válido."""
    payload = decode_token(body.refresh_token)

    if payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token fornecido não é um refresh token",
        )

    user_id = payload.get("sub")
    result = await db.execute(
        select(User).options(selectinload(User.role_rel)).where(User.id == uuid.UUID(user_id))
    )
    user = result.scalar_one_or_none()

    if not user or user.status != "ativo":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Utilizador não encontrado ou inativo",
        )

    role_name = user.role_rel.nome if user.role_rel else "espectador"
    new_payload = {"sub": str(user.id), "role": role_name}
    access_token = create_access_token(new_payload)
    new_refresh_token = create_refresh_token(new_payload)

    return TokenResponse(access_token=access_token, refresh_token=new_refresh_token)
