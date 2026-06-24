import asyncio
import uuid

from app.models.base import utcnow

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.security import get_current_user, require_realizador
from app.db.database import get_db
from app.models import LiveStream, User
from app.schemas.schemas import (
    LiveCreate,
    LiveIniciarResponse,
    LiveListOut,
    LiveOut,
    LivePausarResponse,
    LiveRetomarResponse,
    LiveTerminarResponse,
)
from app.services.live_service import (
    _schedule_cleanup,
    cleanup_hls_files,
    end_browser_playlist,
    finish_browser_hls,
    get_hls_output_dir,
    get_hls_url,
    get_rtmp_url,
    push_browser_segment,
    start_live_transcoder,
    stop_live_transcoder,
)

router = APIRouter()
logger = get_logger(__name__)


@router.get("/", response_model=list[LiveListOut])
async def listar_lives_ativas(
    db: AsyncSession = Depends(get_db),
):
    """Lista todas as transmissões ao vivo ativas no momento."""
    result = await db.execute(
        select(LiveStream)
        .where(LiveStream.status == "ativa")
        .order_by(LiveStream.iniciado_em.desc())
    )
    lives = result.scalars().all()
    resultados = []
    for live in lives:
        await db.refresh(live, ["criador"])
        resultados.append(LiveListOut(
            id=live.id,
            criador_id=live.criador_id,
            criador_nome=live.criador.nome,
            titulo=live.titulo,
            descricao=live.descricao,
            hls_url=live.hls_url,
            iniciado_em=live.iniciado_em,
        ))
    return resultados


@router.post("/iniciar", response_model=LiveIniciarResponse, status_code=status.HTTP_201_CREATED)
async def iniciar_live(
    body: LiveCreate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_realizador),
):
    """Inicia uma nova transmissão ao vivo. Apenas realizadores podem criar."""
    utilizador_id = uuid.UUID(current_user["sub"])

    live_id = uuid.uuid4()
    rtmp_url = get_rtmp_url(str(live_id))
    hls_url = get_hls_url(str(live_id))
    hls_dir = get_hls_output_dir(str(live_id))

    live = LiveStream(
        id=live_id,
        criador_id=utilizador_id,
        titulo=body.titulo,
        descricao=body.descricao,
        status="ativa",
        rtmp_url=rtmp_url,
        hls_url=hls_url,
        iniciado_em=utcnow(),
        ultimo_chunk_em=utcnow(),
    )
    db.add(live)
    await db.flush()

    if body.source == "browser":
        mensagem = "Transmissão iniciada. Envie chunks de vídeo via API."
    else:
        mensagem = "Transmissão iniciada. Envie o stream para o URL RTMP."
        await start_live_transcoder(str(live_id), rtmp_url, hls_dir)

    logger.info(
        "Live iniciada: %s por %s (fonte: %s) — RTMP: %s — HLS: %s",
        live_id, current_user.get("sub"), body.source, rtmp_url, hls_url,
    )

    return LiveIniciarResponse(
        id=live_id,
        titulo=body.titulo,
        rtmp_url=rtmp_url,
        hls_url=hls_url,
        source=body.source,
        mensagem=mensagem,
    )


@router.post("/{live_id}/push-chunk", status_code=status.HTTP_204_NO_CONTENT)
async def push_chunk(
    live_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Recebe um segmento de vídeo do browser (fMP4) e gera HLS."""
    result = await db.execute(select(LiveStream).where(LiveStream.id == live_id))
    live = result.scalar_one_or_none()
    if not live:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Live não encontrada")
    if live.status not in ("ativa", "pausada"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Live já terminou")

    utilizador_id = current_user["sub"]
    if str(live.criador_id) != utilizador_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Apenas o criador pode enviar chunks")

    data = await request.body()
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Chunk vazio")

    live.ultimo_chunk_em = utcnow()
    await db.flush()

    await asyncio.to_thread(push_browser_segment, str(live_id), data)


@router.post("/{live_id}/finish-push", status_code=status.HTTP_204_NO_CONTENT)
async def finish_push(
    live_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Assinala o fim do envio de chunks e fecha o pipe do FFmpeg."""
    result = await db.execute(select(LiveStream).where(LiveStream.id == live_id))
    live = result.scalar_one_or_none()
    if not live:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Live não encontrada")

    utilizador_id = current_user["sub"]
    if str(live.criador_id) != utilizador_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Apenas o criador pode terminar o push")

    finish_browser_hls(str(live_id))


@router.post("/{live_id}/terminar", response_model=LiveTerminarResponse)
async def terminar_live(
    live_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Termina uma transmissão ao vivo. Apenas o criador ou admin podem terminar."""
    result = await db.execute(select(LiveStream).where(LiveStream.id == live_id))
    live = result.scalar_one_or_none()
    if not live:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Live não encontrada")

    if live.status not in ("ativa", "pausada"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Live já terminou")

    utilizador_id = current_user["sub"]
    role = current_user.get("role", "")
    if str(live.criador_id) != utilizador_id and role not in ("admin", "administrador"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o criador ou admin podem terminar a live",
        )

    # Parar transcoding (RTMP e/ou browser)
    await stop_live_transcoder(str(live_id))
    finish_browser_hls(str(live_id))

    # Atualizar BD e comitar ANTES de apagar ficheiros
    live.status = "terminada"
    live.terminado_em = utcnow()
    await db.delete(live)
    await db.commit()

    # Apagar dados (conforme requisito: não guardar nada)
    # Falha aqui NÃO afeta o estado da BD
    # Aguardar 60s para dar tempo aos viewers de ler o ENDLIST
    _schedule_cleanup(str(live_id))

    logger.info("Live terminada e dados eliminados: %s", live_id)

    return LiveTerminarResponse()


@router.post("/{live_id}/pausar", response_model=LivePausarResponse)
async def pausar_live(
    live_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Pausa uma transmissão ao vivo. Apenas o criador ou admin podem pausar."""
    result = await db.execute(select(LiveStream).where(LiveStream.id == live_id))
    live = result.scalar_one_or_none()
    if not live:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Live não encontrada")

    if live.status != "ativa":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Live não está ativa")

    utilizador_id = current_user["sub"]
    role = current_user.get("role", "")
    if str(live.criador_id) != utilizador_id and role not in ("admin", "administrador"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o criador ou admin podem pausar a live",
        )

    # Parar transcoding (RTMP)
    await stop_live_transcoder(str(live_id))

    live.status = "pausada"

    # Não apagar ficheiros HLS — o viewer continua a ver o último frame
    # Não terminar o browser HLS (não adicionar ENDLIST)

    await db.commit()

    logger.info("Live pausada: %s por %s", live_id, current_user.get("sub"))

    return LivePausarResponse(mensagem="Transmissão pausada. Os viewers veem o último frame.")


@router.post("/{live_id}/retomar", response_model=LiveRetomarResponse)
async def retomar_live(
    live_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Retoma uma transmissão ao vivo pausada. Apenas o criador ou admin podem retomar."""
    result = await db.execute(select(LiveStream).where(LiveStream.id == live_id))
    live = result.scalar_one_or_none()
    if not live:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Live não encontrada")

    if live.status != "pausada":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Live não está pausada")

    utilizador_id = current_user["sub"]
    role = current_user.get("role", "")
    if str(live.criador_id) != utilizador_id and role not in ("admin", "administrador"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o criador ou admin podem retomar a live",
        )

    live.status = "ativa"
    live.ultimo_chunk_em = utcnow()
    await db.commit()

    logger.info("Live retomada: %s por %s", live_id, current_user.get("sub"))

    return LiveRetomarResponse(mensagem="Transmissão retomada. Continue a enviar chunks.")


@router.get("/{live_id}", response_model=LiveOut)
async def obter_live(
    live_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Obtém detalhes de uma transmissão ao vivo."""
    result = await db.execute(select(LiveStream).where(LiveStream.id == live_id))
    live = result.scalar_one_or_none()
    if not live:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Live não encontrada")
    return live
