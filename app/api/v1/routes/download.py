import asyncio
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import FileResponse

from app.core.logging import get_logger
from app.core.security import get_current_user
from app.db.database import get_db
from app.models import CurtaMetragem, Download
from app.schemas.schemas import DownloadOut
from app.services.encryption import decrypt_curta

router = APIRouter()
logger = get_logger(__name__)


# ─── Listar Downloads (RF38 — estático antes de paramétricos) ──────────────


@router.get("/", response_model=list[DownloadOut])
async def listar_downloads(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Lista os downloads não eliminados do utilizador (ou todos se for admin)."""
    query = select(Download).where(Download.eliminado_em.is_(None)).order_by(Download.descarregado_em.desc())
    if current_user.get("role") not in ("admin", "administrador"):
        query = query.where(Download.utilizador_id == uuid.UUID(current_user["sub"]))
    result = await db.execute(query)
    return result.scalars().all()


@router.post("/{curta_id}", response_model=DownloadOut, status_code=status.HTTP_201_CREATED)
async def iniciar_download(
    curta_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Regista um pedido de download para a curta indicada."""
    result = await db.execute(
        select(CurtaMetragem).where(CurtaMetragem.id == curta_id)
    )
    curta = result.scalar_one_or_none()
    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")

    download = Download(
        id=uuid.uuid4(),
        utilizador_id=uuid.UUID(current_user["sub"]),
        curta_id=curta.id,
        descarregado_em=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(download)

    logger.info("Download registado: curta %s", curta_id)
    return download


@router.get("/{curta_id}")
async def descarregar_ficheiro(
    curta_id: uuid.UUID,
    desencriptar: bool = Query(False, description="Se true, desencripta o .curta e devolve MP4 para reprodução offline"),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Descarrega o ficheiro .curta encriptado. Com `?desencriptar=true`, devolve o MP4 desencriptado para reprodução offline."""
    result = await db.execute(
        select(CurtaMetragem).where(CurtaMetragem.id == curta_id)
    )
    curta = result.scalar_one_or_none()
    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")

    # Se pediu desencriptado e temos .curta
    if desencriptar and curta.curta_path and Path(curta.curta_path).exists():
        try:
            video_bytes = await asyncio.to_thread(decrypt_curta, curta.curta_path)
        except Exception as exc:
            logger.error("Falha na desencriptação para download offline: %s", exc)
            raise HTTPException(status_code=500, detail="Falha na desencriptação do ficheiro")

        return Response(
            content=video_bytes,
            media_type="video/mp4",
            headers={
                "Content-Disposition": f'attachment; filename="{curta.titulo}.mp4"',
                "Content-Length": str(len(video_bytes)),
            },
        )

    # Prioridade ao .curta (encriptado), fallback .mp4
    file_path = curta.curta_path
    media_type = "application/octet-stream"
    filename = f"{curta.titulo}.curta"
    if not file_path or not Path(file_path).exists():
        file_path = curta.video_path
        media_type = "video/mp4"
        filename = f"{curta.titulo}.mp4"
        if not file_path or not Path(file_path).exists():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ficheiro não disponível")

    return FileResponse(
        file_path,
        media_type=media_type,
        filename=filename,
    )


# ─── Remover Download (RF39) ───────────────────────────────────────────────


@router.delete("/{curta_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remover_download(
    curta_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Remove (soft-delete) um download da lista de conteúdos do utilizador."""
    result = await db.execute(
        select(Download).where(
            Download.utilizador_id == uuid.UUID(current_user["sub"]),
            Download.curta_id == curta_id,
            Download.eliminado_em.is_(None),
        )
    )
    download = result.scalar_one_or_none()
    if not download:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Download não encontrado")

    download.eliminado_em = datetime.now(timezone.utc).replace(tzinfo=None)
    logger.info("Download removido: curta %s pelo utilizador %s", curta_id, current_user["sub"])
