import asyncio
import uuid
from datetime import datetime, timezone
from pathlib import Path

import aiofiles
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import StreamingResponse

from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import get_current_user, get_current_user_optional
from app.db.database import get_db
from app.models import CurtaMetragem, SystemLog, Visualizacao
from app.schemas.schemas import VisualizacaoCreate, VisualizacaoOut
from app.services.encryption import decrypt_curta

router = APIRouter()
logger = get_logger(__name__)

CHUNK_SIZE = 1024 * 1024  # 1 MB


@router.get("/{curta_id}/stream")
async def stream_video(
    curta_id: uuid.UUID,
    request: Request,
    quality: str = Query("Auto", description="Qualidade pretendida (Auto, 480p, 720p, 1080p)"),
    db: AsyncSession = Depends(get_db),
    current_user: dict | None = Depends(get_current_user_optional),
):
    """Faz streaming do vídeo a partir do formato .curta com desencriptação on-the-fly."""
    result = await db.execute(
        select(CurtaMetragem).where(CurtaMetragem.id == curta_id)
    )
    curta = result.scalar_one_or_none()

    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")

    # ═══ R2: redirecionar directamente se for URL ═══════════════════════════
    if (
        settings.USE_R2
        and curta.video_path
        and curta.video_path.startswith("http")
    ):
        return RedirectResponse(url=curta.video_path, status_code=307)
    # ═══════════════════════════════════════════════════════════════════════

    curta_path = curta.curta_path
    if not curta_path or not Path(curta_path).exists():
        if curta.video_path and Path(curta.video_path).exists():
            curta_path = curta.video_path
        else:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vídeo não disponível")

    log = SystemLog(
        id=uuid.uuid4(),
        tipo_evento="streaming_iniciado",
        descricao=f"Streaming da curta '{curta.titulo}' (qualidade: {quality})",
        dados_extras={"curta_id": str(curta.id), "titulo": curta.titulo, "qualidade": quality},
    )
    db.add(log)

    # ── .mp4 → streaming chunked ─────────────────────────────────────────
    if curta_path.endswith(".mp4"):
        async def iterfile():
            async with aiofiles.open(curta_path, "rb") as f:
                while True:
                    data = await f.read(CHUNK_SIZE)
                    if not data:
                        break
                    yield data
        size = Path(curta_path).stat().st_size
        return StreamingResponse(
            iterfile(),
            status_code=200,
            headers={"Content-Type": "video/mp4", "Content-Length": str(size)},
        )

    # ── .curta → desencriptar + servir completo ──────────────────────────
    # TODO: quando houver variantes HLS por qualidade, servir o ficheiro
    # correspondente à qualidade pedida. Para já, serve sempre o original.
    try:
        video_bytes = await asyncio.to_thread(decrypt_curta, curta_path)
    except Exception as exc:
        logger.error("Falha na desencriptação da curta %s: %s", curta_id, exc)
        raise HTTPException(status_code=500, detail=f"Falha na desencriptação: {exc}")

    return Response(
        content=video_bytes,
        status_code=200,
        media_type="video/mp4",
        headers={"Content-Length": str(len(video_bytes))},
    )


# ─── Progresso de Reprodução (RF28) ─────────────────────────────────────────


@router.put("/{curta_id}/progress", response_model=VisualizacaoOut)
async def atualizar_progresso(
    curta_id: uuid.UUID,
    body: VisualizacaoCreate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Atualiza o progresso de visualização. Contabiliza visualização se >= 10 segundos assistidos."""
    utilizador_id = uuid.UUID(current_user["sub"])
    conta = (body.segundos_assistidos or 0) >= 10

    result = await db.execute(
        select(CurtaMetragem).where(CurtaMetragem.id == curta_id).with_for_update()
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")

    result = await db.execute(
        select(Visualizacao).where(
            Visualizacao.utilizador_id == utilizador_id,
            Visualizacao.curta_id == curta_id,
        ).with_for_update()
    )
    viz = result.scalar_one_or_none()

    if viz:
        viz.percentagem_assistida = body.percentagem_assistida
        viz.segundos_assistidos = body.segundos_assistidos
        viz.assistido_em = datetime.now(timezone.utc)
        if conta and not viz.contabilizada:
            r = await db.execute(
                update(Visualizacao)
                .where(
                    Visualizacao.id == viz.id,
                    Visualizacao.contabilizada == False,
                )
                .values(contabilizada=True)
            )
            if r.rowcount:
                viz.contabilizada = True
                await db.execute(
                    update(CurtaMetragem)
                    .where(CurtaMetragem.id == curta_id)
                    .values(visualizacoes=CurtaMetragem.visualizacoes + 1)
                )
    else:
        if conta:
            await db.execute(
                update(CurtaMetragem)
                .where(CurtaMetragem.id == curta_id)
                .values(visualizacoes=CurtaMetragem.visualizacoes + 1)
            )
        viz = Visualizacao(
            id=uuid.uuid4(),
            utilizador_id=utilizador_id,
            curta_id=curta_id,
            percentagem_assistida=body.percentagem_assistida,
            segundos_assistidos=body.segundos_assistidos,
            contabilizada=conta,
        )
        db.add(viz)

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
