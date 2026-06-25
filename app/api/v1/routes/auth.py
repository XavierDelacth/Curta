import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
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
from app.models.certificate import UserCertificate
from app.schemas.schemas import (
    LoginRequest,
    LogoutResponse,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
)
from app.services.certificate_service import get_cert_pem, issue_user_certificate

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
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email já está registado",
        )

    user = User(
        id=uuid.uuid4(),
        nome=body.nome,
        email=body.email.lower(),
        password_hash=hash_password(body.senha),
        role_id=body.role_id,
        status="ativo",
        criado_em=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(user)
    await db.flush()

    role_name = await _get_role_name(db, body.role_id)

    # ── Emissão automática de certificado X.509 ─────────────────────────
    certificado_info = None
    try:
        if not settings.CA_CERT_PEM or not settings.CA_KEY_PEM:
            logger.warning("CA não configurada — certificado não emitido para %s", user.email)
        else:
            pfx_bytes, cert_obj = issue_user_certificate(
                user_name=user.nome,
                user_email=user.email,
            )
            valid_until = cert_obj.not_valid_after_utc.replace(tzinfo=None)
            serial_hex = format(cert_obj.serial_number, "x")
            db_cert = UserCertificate(
                user_id=user.id,
                serial_number=serial_hex,
                common_name=user.nome,
                valid_until=valid_until,
                cert_pem=get_cert_pem(cert_obj),
            )
            db.add(db_cert)
            # pfx_bytes é descartado — o utilizador pode descarregar via GET /certificates/download
            certificado_info = {
                "serial_number": serial_hex,
                "emitido_em": datetime.now(timezone.utc).isoformat(),
                "valido_ate": valid_until.isoformat(),
                "download_url": "/api/v1/certificates/download",
            }
            logger.info("Certificado emitido para %s: %s", user.email, serial_hex)
    except RuntimeError as exc:
        logger.error("Erro ao emitir certificado para %s: %s", user.email, exc)
        # Não bloqueia o registo — o certificado é opcional
    except Exception as exc:
        logger.error("Erro inesperado ao emitir certificado para %s: %s", user.email, exc)

    payload = {"sub": str(user.id), "role": role_name}
    if certificado_info:
        payload["certificate_serial"] = certificado_info["serial_number"]

    access_token = create_access_token(payload)
    refresh_token = create_refresh_token(payload)

    logger.info("Novo registo: %s (%s)", user.email, user.id)

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        certificate_serial=certificado_info["serial_number"] if certificado_info else None,
        certificado=certificado_info,
    )


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    """Autentica o utilizador e devolve tokens. Regista tentativas falhadas nos logs."""
    result = await db.execute(select(User).where(User.email == body.email.lower()))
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

    # ── Buscar certificado ativo do utilizador ──────────────────────────
    cert_query = await db.execute(
        select(UserCertificate)
        .where(
            UserCertificate.user_id == user.id,
            UserCertificate.revoked == False,
            UserCertificate.valid_until > datetime.now(timezone.utc),
        )
        .order_by(UserCertificate.issued_at.desc())
        .limit(1)
    )
    cert_ativo = cert_query.scalar_one_or_none()
    certificate_serial = cert_ativo.serial_number if cert_ativo else None

    payload = {"sub": str(user.id), "role": role_name}
    if certificate_serial:
        payload["certificate_serial"] = certificate_serial

    access_token = create_access_token(payload)
    refresh_token = create_refresh_token(payload)

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        certificate_serial=certificate_serial,
    )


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

    cert_query = await db.execute(
        select(UserCertificate)
        .where(
            UserCertificate.user_id == user.id,
            UserCertificate.revoked == False,
            UserCertificate.valid_until > datetime.now(timezone.utc),
        )
        .order_by(UserCertificate.issued_at.desc())
        .limit(1)
    )
    cert_ativo = cert_query.scalar_one_or_none()
    certificate_serial = cert_ativo.serial_number if cert_ativo else None

    new_payload = {"sub": str(user.id), "role": role_name}
    if certificate_serial:
        new_payload["certificate_serial"] = certificate_serial

    access_token = create_access_token(new_payload)
    new_refresh_token = create_refresh_token(new_payload)

    return TokenResponse(
        access_token=access_token,
        refresh_token=new_refresh_token,
        certificate_serial=certificate_serial,
    )
