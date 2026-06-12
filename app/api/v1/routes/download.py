import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import FileResponse

from app.core.logging import get_logger
from app.db.database import get_db
from app.models import CurtaMetragem, Download
from app.schemas.schemas import DownloadOut

router = APIRouter()
logger = get_logger(__name__)


@router.post("/{curta_id}", response_model=DownloadOut, status_code=status.HTTP_201_CREATED)
async def iniciar_download(
    curta_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    utilizador_id: uuid.UUID = Query(None),
):
    result = await db.execute(
        select(CurtaMetragem).where(CurtaMetragem.id == curta_id)
    )
    curta = result.scalar_one_or_none()
    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")

    download = Download(
        id=uuid.uuid4(),
        utilizador_id=utilizador_id or uuid.uuid4(),
        curta_id=curta.id,
        descarregado_em=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(download)

    logger.info("Download registado: curta %s", curta_id)
    return download


@router.get("/{curta_id}")
async def descarregar_ficheiro(
    curta_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(CurtaMetragem).where(CurtaMetragem.id == curta_id)
    )
    curta = result.scalar_one_or_none()
    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")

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
    db: AsyncSession = Depends(get_db),
    utilizador_id: uuid.UUID = Query(None),
):
    query = select(Download).order_by(Download.descarregado_em.desc())
    if utilizador_id:
        query = query.where(Download.utilizador_id == utilizador_id)
    result = await db.execute(query)
    return result.scalars().all()
