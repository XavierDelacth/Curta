import asyncio
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import FileResponse, StreamingResponse

from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import get_current_user
from app.db.database import get_db
from app.models import CurtaMetragem, Download
from app.schemas.schemas import DownloadOut
from app.services.encryption import decrypt_curta

router = APIRouter()
logger = get_logger(__name__)


@router.get("/", response_model=list[DownloadOut])
async def listar_downloads(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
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
    anexo: bool = Query(False, description="Se true, define Content-Disposition: attachment (download nativo do browser)"),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    result = await db.execute(
        select(CurtaMetragem).where(CurtaMetragem.id == curta_id)
    )
    curta = result.scalar_one_or_none()
    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")

    # ═══ R2: fazer proxy pelo backend (evita CORS do bucket) ══════════════
    if settings.USE_R2 and curta.curta_path and curta.curta_path.startswith("http"):
        if desencriptar:
            return await _proxy_e_desencriptar(curta)
        return await _proxy_r2_com_header(curta.curta_path, curta.titulo, anexo)
    # ═══════════════════════════════════════════════════════════════════════

    if desencriptar and curta.curta_path and Path(curta.curta_path).exists():
        try:
            video_bytes = await asyncio.to_thread(decrypt_curta, curta.curta_path)
        except Exception as exc:
            logger.error("Falha na desencriptação para download offline: %s", exc)
            raise HTTPException(status_code=500, detail="Falha na desencriptação do ficheiro")

        if anexo:
            return Response(
                content=video_bytes,
                media_type="video/mp4",
                headers={
                    "Content-Length": str(len(video_bytes)),
                    "Content-Disposition": f'attachment; filename="{curta.titulo}.mp4"',
                },
            )
        return Response(
            content=video_bytes,
            media_type="video/mp4",
            headers={"Content-Length": str(len(video_bytes))},
        )

    file_path = curta.curta_path
    filename = f"{curta.titulo}.curta"
    if not file_path or not Path(file_path).exists():
        file_path = curta.video_path
        filename = f"{curta.titulo}.mp4"
        if not file_path or not Path(file_path).exists():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ficheiro não disponível")

    if anexo:
        return FileResponse(file_path, filename=filename)

    # Usamos media_type custom (não application/octet-stream) para evitar que o
    # Chrome interceda a resposta como download e mate o fetch().
    if file_path.endswith(".curta"):
        return FileResponse(file_path, media_type="application/x-cryptocurta")
    return FileResponse(file_path, media_type="video/mp4")


async def _proxy_r2_com_header(r2_url: str, titulo: str, anexo: bool = False) -> StreamingResponse:
    """Proxy de um ficheiro R2. Se anexo=true, adiciona Content-Disposition para download nativo."""
    async with httpx.AsyncClient() as client:
        resp = await client.get(r2_url)
        filename = r2_url.split("/")[-1]
        headers = {
            "Content-Type": resp.headers.get("content-type", "application/octet-stream"),
        }
        if "content-length" in resp.headers:
            headers["Content-Length"] = resp.headers["content-length"]
        if anexo:
            headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        return StreamingResponse(resp.aiter_bytes(), headers=headers)


async def _proxy_e_desencriptar(curta) -> Response:
    """Descarrega .curta do R2, desencripta e retorna MP4."""
    import asyncio
    import tempfile
    async with httpx.AsyncClient() as client:
        resp = await client.get(curta.curta_path)
        with tempfile.NamedTemporaryFile(suffix=".curta", delete=False) as tmp:
            tmp.write(resp.content)
            tmp_path = tmp.name
    try:
        video_bytes = await asyncio.to_thread(decrypt_curta, tmp_path)
    finally:
        Path(tmp_path).unlink(missing_ok=True)
    return Response(
        content=video_bytes,
        media_type="video/mp4",
        headers={"Content-Length": str(len(video_bytes))},
    )


@router.delete("/{curta_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remover_download(
    curta_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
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
