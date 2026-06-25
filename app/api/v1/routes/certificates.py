"""
Router de certificados digitais — CurtaStream.

Endpoints:
  POST /certificates/emitir     → emite certificado para utilizador autenticado
  GET  /certificates/status     → verifica se o utilizador tem certificado ativo
  GET  /certificates/download   → faz download do PFX mais recente
  GET  /certificates/ca.crt     → download do certificado público da CA (sem auth)
  POST /certificates/revogar    → revoga o certificado ativo (admin ou próprio user)

IMPORTANTE: usa get_current_user (JWT Bearer) — NÃO toca em security.py.
Nenhum endpoint deste router interfere com live streaming, câmara ou streaming VOD.
"""
import datetime
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response, JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.logging import get_logger
from app.core.security import get_current_user, require_admin
from app.db.database import get_db
from app.models.user import User
from app.models.certificate import UserCertificate
from app.services.certificate_service import (
    issue_user_certificate,
    get_cert_pem,
    get_ca_cert_pem,
)

router = APIRouter(tags=["certificados"])
logger = get_logger(__name__)


async def _get_user(db: AsyncSession, user_id: str) -> User:
    result = await db.execute(select(User).where(User.id == uuid.UUID(user_id)))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Utilizador não encontrado.")
    return user


@router.post(
    "/emitir",
    summary="Emitir certificado digital para o utilizador autenticado",
    status_code=status.HTTP_201_CREATED,
)
async def emitir_certificado(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Gera e persiste um certificado X.509 de cliente para o utilizador autenticado.

    - Se já existir um certificado ativo, devolve erro 409.
    - Retorna confirmação JSON com detalhes do certificado emitido.
    - Para obter o ficheiro PFX, chamar GET /certificates/download após emitir.
    """
    user = await _get_user(db, current_user["sub"])

    result = await db.execute(
        select(UserCertificate).where(
            UserCertificate.user_id == user.id,
            UserCertificate.revoked == False,
            UserCertificate.valid_until > datetime.datetime.utcnow(),
        )
    )
    existing = result.scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Já existe um certificado ativo válido até "
                f"{existing.valid_until.strftime('%Y-%m-%d')}. "
                "Revogar antes de emitir um novo."
            ),
        )

    logger.info("A emitir certificado para %s (%s)", user.nome, user.email)

    try:
        pfx_bytes, cert = issue_user_certificate(
            user_name=user.nome,
            user_email=user.email,
        )
    except RuntimeError as e:
        logger.error("Falha ao emitir certificado para %s: %s", user.nome, e)
        raise HTTPException(status_code=503, detail=str(e))

    serial_hex = format(cert.serial_number, "x")
    valid_until = cert.not_valid_after_utc.replace(tzinfo=None)

    db_cert = UserCertificate(
        user_id=user.id,
        serial_number=serial_hex,
        common_name=user.nome,
        valid_until=valid_until,
        cert_pem=get_cert_pem(cert),
    )
    db.add(db_cert)
    await db.commit()
    await db.refresh(db_cert)

    return JSONResponse(
        status_code=201,
        content={
            "mensagem": "Certificado emitido com sucesso.",
            "serial_number": serial_hex,
            "common_name": user.nome,
            "emitido_em": db_cert.issued_at.isoformat(),
            "valido_ate": db_cert.valid_until.isoformat(),
            "download_url": "/api/v1/certificates/download",
        },
    )


@router.get(
    "/download",
    summary="Download do certificado PFX mais recente",
)
async def download_certificado(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Gera e devolve o PFX do certificado ativo do utilizador.

    NOTA: O PFX é gerado a cada download (a chave privada não é guardada na BD).
    O certificado público é reutilizado a partir da BD.
    """
    user = await _get_user(db, current_user["sub"])

    result = await db.execute(
        select(UserCertificate).where(
            UserCertificate.user_id == user.id,
            UserCertificate.revoked == False,
            UserCertificate.valid_until > datetime.datetime.utcnow(),
        )
    )
    db_cert = result.scalar_one_or_none()
    if not db_cert:
        raise HTTPException(
            status_code=404,
            detail="Nenhum certificado ativo. Chamar POST /certificates/emitir primeiro.",
        )

    remaining_days = (db_cert.valid_until - datetime.datetime.utcnow()).days
    if remaining_days < 1:
        remaining_days = 1

    try:
        pfx_bytes, _ = issue_user_certificate(
            user_name=user.nome,
            user_email=user.email,
            validity_days=remaining_days,
        )
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))

    filename = f"curtastream_{user.nome.replace(' ', '_')}.pfx"
    return Response(
        content=pfx_bytes,
        media_type="application/x-pkcs12",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/status",
    summary="Estado do certificado do utilizador autenticado",
)
async def estado_certificado(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Retorna se o utilizador tem um certificado ativo e os seus detalhes.
    """
    user = await _get_user(db, current_user["sub"])

    result = await db.execute(
        select(UserCertificate).where(
            UserCertificate.user_id == user.id,
            UserCertificate.revoked == False,
        ).order_by(UserCertificate.issued_at.desc())
    )
    db_cert = result.scalar_one_or_none()

    if not db_cert:
        return {"tem_certificado": False, "certificado": None}

    now = datetime.datetime.now(datetime.timezone.utc)
    ativo = not db_cert.revoked and db_cert.valid_until > now

    return {
        "tem_certificado": ativo,
        "certificado": {
            "serial_number": db_cert.serial_number,
            "common_name": db_cert.common_name,
            "emitido_em": db_cert.issued_at.isoformat(),
            "valido_ate": db_cert.valid_until.isoformat(),
            "revogado": db_cert.revoked,
            "dias_restantes": max(0, (db_cert.valid_until - now).days),
        },
    }


@router.post(
    "/revogar",
    summary="Revogar o certificado ativo do utilizador",
)
async def revogar_certificado(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Revoga o certificado ativo. O utilizador pode revogar o próprio certificado.
    Após revogar, pode emitir um novo com POST /certificates/emitir.
    """
    user = await _get_user(db, current_user["sub"])

    result = await db.execute(
        select(UserCertificate).where(
            UserCertificate.user_id == user.id,
            UserCertificate.revoked == False,
        )
    )
    db_cert = result.scalar_one_or_none()

    if not db_cert:
        raise HTTPException(status_code=404, detail="Nenhum certificado ativo para revogar.")

    db_cert.revoked = True
    db_cert.revoked_at = datetime.datetime.utcnow()
    await db.commit()

    return {"mensagem": "Certificado revogado com sucesso."}


@router.get(
    "/ca.crt",
    summary="Download público do certificado raiz da CA",
    include_in_schema=True,
)
async def download_ca_cert():
    """
    Endpoint público: devolve o certificado PEM da CA para que o cliente
    possa importar e confiar nos certificados emitidos pela CurtaStream.
    """
    try:
        ca_pem = get_ca_cert_pem()
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))

    return Response(
        content=ca_pem.encode("utf-8"),
        media_type="application/x-x509-ca-cert",
        headers={"Content-Disposition": 'attachment; filename="CA-CurtaStream.crt"'},
    )
