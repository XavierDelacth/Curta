import uuid
from datetime import datetime, timezone
from pathlib import Path

import aiofiles
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import FileResponse, StreamingResponse

from app.core.logging import get_logger
from app.core.security import get_current_user
from app.db.database import get_db
from app.models import CurtaMetragem, SystemLog, Visualizacao
from app.schemas.schemas import VisualizacaoCreate, VisualizacaoOut

router = APIRouter()
logger = get_logger(__name__)

CHUNK_SIZE = 1024 * 1024  # 1 MB


@router.get("/{curta_id}/stream")
async def stream_video(
    curta_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    result = await db.execute(
        select(CurtaMetragem).where(CurtaMetragem.id == curta_id)
    )
    curta = result.scalar_one_or_none()

    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")

    if not curta.video_path or not Path(curta.video_path).exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vídeo não disponível")

    video_path = curta.video_path
    file_size = Path(video_path).stat().st_size

    log = SystemLog(
        id=uuid.uuid4(),
        tipo_evento="streaming_iniciado",
        descricao=f"Streaming da curta '{curta.titulo}'",
        dados_extras={"curta_id": str(curta.id), "titulo": curta.titulo},
    )
    db.add(log)

    range_header = request.headers.get("range")

    if not range_header:
        return FileResponse(
            video_path,
            media_type="video/mp4",
            status_code=status.HTTP_200_OK,
        )

    try:
        range_value = range_header.replace("bytes=", "").split("-")
        start = int(range_value[0]) if range_value[0] else 0
        end = int(range_value[1]) if len(range_value) > 1 and range_value[1] else file_size - 1
    except (ValueError, AttributeError):
        raise HTTPException(
            status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
            detail="Pedido de Range inválido",
        )

    if start >= file_size or end >= file_size or start > end:
        raise HTTPException(
            status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
            detail="Range fora dos limites",
        )

    content_length = end - start + 1

    async def iterfile():
        async with aiofiles.open(video_path, "rb") as f:
            await f.seek(start)
            remaining = content_length
            while remaining > 0:
                chunk_size = min(CHUNK_SIZE, remaining)
                data = await f.read(chunk_size)
                if not data:
                    break
                remaining -= len(data)
                yield data

    return StreamingResponse(
        iterfile(),
        status_code=status.HTTP_206_PARTIAL_CONTENT,
        headers={
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(content_length),
            "Content-Type": "video/mp4",
        },
    )


# ─── Progresso de Reprodução (RF28) ─────────────────────────────────────────


@router.put("/{curta_id}/progress", response_model=VisualizacaoOut)
async def atualizar_progresso(
    curta_id: uuid.UUID,
    body: VisualizacaoCreate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    result = await db.execute(select(CurtaMetragem).where(CurtaMetragem.id == curta_id))
    curta = result.scalar_one_or_none()
    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")

    utilizador_id = uuid.UUID(current_user["sub"])

    result = await db.execute(
        select(Visualizacao).where(
            Visualizacao.utilizador_id == utilizador_id,
            Visualizacao.curta_id == curta_id,
        )
    )
    viz = result.scalar_one_or_none()

    if viz:
        viz.percentagem_assistida = body.percentagem_assistida
        viz.assistido_em = datetime.now(timezone.utc)
        if not viz.contabilizada and viz.percentagem_assistida >= 80:
            viz.contabilizada = True
            curta.visualizacoes = (curta.visualizacoes or 0) + 1
    else:
        contabilizada = body.percentagem_assistida >= 80
        viz = Visualizacao(
            id=uuid.uuid4(),
            utilizador_id=utilizador_id,
            curta_id=curta_id,
            percentagem_assistida=body.percentagem_assistida,
            contabilizada=contabilizada,
        )
        db.add(viz)
        if contabilizada:
            curta.visualizacoes = (curta.visualizacoes or 0) + 1

    await db.flush()
    return viz


@router.get("/{curta_id}/progress", response_model=VisualizacaoOut)
async def obter_progresso(
    curta_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    result = await db.execute(
        select(Visualizacao).where(
            Visualizacao.utilizador_id == uuid.UUID(current_user["sub"]),
            Visualizacao.curta_id == curta_id,
        )
    )
    viz = result.scalar_one_or_none()
    if not viz:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Progresso não encontrado")
    return viz
