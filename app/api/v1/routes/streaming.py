import asyncio
import uuid
from datetime import datetime, timezone
from pathlib import Path

import aiofiles
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import FileResponse, StreamingResponse

from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import get_current_user
from app.db.database import get_db
from app.models import CurtaMetragem, SystemLog, Visualizacao
from app.schemas.schemas import DecryptedResponse, VisualizacaoCreate, VisualizacaoOut
from app.services.encryption import decrypt_curta, decrypt_curta_range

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
    """Faz streaming do vídeo a partir do formato .curta com desencriptação on-the-fly."""
    result = await db.execute(
        select(CurtaMetragem).where(CurtaMetragem.id == curta_id)
    )
    curta = result.scalar_one_or_none()

    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")

    # Determinar caminho: prioridade ao .curta, fallback para .mp4
    curta_path = curta.curta_path
    if not curta_path or not Path(curta_path).exists():
        if curta.video_path and Path(curta.video_path).exists():
            curta_path = curta.video_path
        else:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vídeo não disponível")

    log = SystemLog(
        id=uuid.uuid4(),
        tipo_evento="streaming_iniciado",
        descricao=f"Streaming da curta '{curta.titulo}'",
        dados_extras={"curta_id": str(curta.id), "titulo": curta.titulo},
    )
    db.add(log)

    range_header = request.headers.get("range")

    if not range_header:
        # Sem Range Request: desencriptar tudo e servir
        try:
            video_bytes = await asyncio.to_thread(decrypt_curta, curta_path)
        except Exception as exc:
            # Fallback: servir .mp4 diretamente se não for .curta
            if curta_path.endswith(".mp4"):
                return FileResponse(curta_path, media_type="video/mp4")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Falha na desencriptação: {exc}",
            )

        return Response(
            content=video_bytes,
            media_type="video/mp4",
            headers={"Content-Length": str(len(video_bytes))},
        )

    # Com Range Request
    try:
        range_value = range_header.replace("bytes=", "").split("-")
        start = int(range_value[0]) if range_value[0] else 0
        end = int(range_value[1]) if len(range_value) > 1 and range_value[1] else None
    except (ValueError, AttributeError):
        raise HTTPException(
            status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
            detail="Pedido de Range inválido",
        )

    # Se for .mp4 (fallback), serve diretamente com range
    if curta_path.endswith(".mp4"):
        file_size = Path(curta_path).stat().st_size
        if end is None:
            end = file_size - 1
        if start >= file_size or end >= file_size or start > end:
            raise HTTPException(status_code=416, detail="Range fora dos limites")

        content_length = end - start + 1

        async def iterfile_mp4():
            async with aiofiles.open(curta_path, "rb") as f:
                await f.seek(start)
                remaining = content_length
                while remaining > 0:
                    chunk = min(CHUNK_SIZE, remaining)
                    data = await f.read(chunk)
                    if not data:
                        break
                    remaining -= len(data)
                    yield data

        return StreamingResponse(
            iterfile_mp4(),
            status_code=status.HTTP_206_PARTIAL_CONTENT,
            headers={
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(content_length),
                "Content-Type": "video/mp4",
            },
        )

    # Para .curta: desencriptar o intervalo pedido
    try:
        # Obter tamanho original do cabeçalho .curta
        with open(curta_path, "rb") as f:
            header = f.read(37)
        from app.services.encryption import HEADER_SIZE
        import struct
        orig_size = struct.unpack(">Q", header[29:37])[0]
    except Exception:
        raise HTTPException(status_code=500, detail="Erro ao ler cabeçalho .curta")

    if end is None or end >= orig_size:
        end = orig_size - 1

    if start >= orig_size or start > end:
        raise HTTPException(status_code=416, detail="Range fora dos limites")

    try:
        chunk_bytes = await asyncio.to_thread(decrypt_curta_range, curta_path, start, end + 1)
    except Exception as exc:
        logger.error("Falha na desencriptação parcial da curta %s: %s", curta_id, exc)
        raise HTTPException(status_code=500, detail=f"Falha na desencriptação: {exc}")

    return Response(
        content=chunk_bytes,
        status_code=status.HTTP_206_PARTIAL_CONTENT,
        media_type="video/mp4",
        headers={
            "Content-Range": f"bytes {start}-{end}/{orig_size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(len(chunk_bytes)),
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
    """Atualiza o progresso de visualização. Contabiliza visualização se >= 80%."""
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
    """Retorna o progresso de visualização do utilizador para esta curta."""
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


# ─── Histórico de Visualizações (RF07) ──────────────────────────────────────


@router.get("/historico", response_model=list[VisualizacaoOut])
async def historico_visualizacoes(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Retorna o histórico de conteúdos assistidos pelo utilizador autenticado."""
    result = await db.execute(
        select(Visualizacao)
        .where(Visualizacao.utilizador_id == uuid.UUID(current_user["sub"]))
        .order_by(Visualizacao.assistido_em.desc())
    )
    return result.scalars().all()


# ─── Descompressão .curta (RF22) ─────────────────────────────────────────────


@router.get("/{curta_id}/decrypt")
async def descomprimir_curta(
    curta_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Desencripta um ficheiro .curta e devolve o vídeo original para reprodução."""
    result = await db.execute(
        select(CurtaMetragem).where(CurtaMetragem.id == curta_id)
    )
    curta = result.scalar_one_or_none()
    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")

    curta_path = curta.curta_path
    if not curta_path or not Path(curta_path).exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ficheiro .curta não encontrado")

    try:
        video_bytes = await asyncio.to_thread(decrypt_curta, curta_path)
    except Exception as exc:
        logger.error("Falha na desencriptação da curta %s: %s", curta_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Falha na desencriptação: {exc}",
        )

    return Response(
        content=video_bytes,
        media_type="video/mp4",
        headers={
            "Content-Disposition": f'inline; filename="{curta.titulo}.mp4"',
            "Content-Length": str(len(video_bytes)),
        },
    )
