import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import FileResponse

from app.core.logging import get_logger
from app.core.security import get_current_user
from app.db.database import get_db
from app.models import CurtaMetragem, Download
from app.schemas.schemas import DownloadOut

router = APIRouter()
logger = get_logger(__name__)


@router.post("/{curta_id}", response_model=DownloadOut, status_code=status.HTTP_201_CREATED)
async def iniciar_download(
    curta_id: uuid.UUID,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(CurtaMetragem).where(CurtaMetragem.id == curta_id)
    )
    curta = result.scalar_one_or_none()
    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")

    download = Download(
        id=uuid.uuid4(),
        utilizador_id=uuid.UUID(user["sub"]),
        curta_id=curta.id,
        descarregado_em=datetime.now(timezone.utc),
    )
    db.add(download)

    logger.info("Download registado: curta %s por utilizador %s", curta_id, user["sub"])
    return download


@router.get("/{curta_id}")
async def descarregar_ficheiro(
    curta_id: uuid.UUID,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(CurtaMetragem).where(CurtaMetragem.id == curta_id)
    )
    curta = result.scalar_one_or_none()
    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")

    if str(curta.autor_id) != user["sub"] and user.get("role") != "admin":
        download_result = await db.execute(
            select(Download).where(
                Download.curta_id == curta_id,
                Download.utilizador_id == uuid.UUID(user["sub"]),
            )
        )
        if not download_result.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Não tens permissão para descarregar esta curta",
            )

    curta_path = curta.video_path
    if not curta_path or not Path(curta_path).exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ficheiro não disponível")

    return FileResponse(
        curta_path,
        media_type="video/mp4",
        filename=f"{curta.titulo}.mp4",
    )


@router.get("/", response_model=list[DownloadOut])
async def listar_downloads(
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Download)
        .where(Download.utilizador_id == uuid.UUID(user["sub"]))
        .order_by(Download.descarregado_em.desc())
    )
    return result.scalars().all()
