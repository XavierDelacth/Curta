import asyncio
import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sse_starlette.sse import EventSourceResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

import httpx

from app.core.logging import get_logger
from app.core.security import get_current_user
from app.db.database import get_db
from app.models import LiveStream
from app.models.base import utcnow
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

MEDIAMTX_WHIP_URL = "http://localhost:8889"

# SSE — viewers em tempo real por live_id
_live_viewers: dict[str, set[asyncio.Queue]] = {}


def broadcast_live_event(live_id: str, event: dict) -> None:
    """Envia evento SSE para todos os viewers de uma live."""
    for queue in _live_viewers.get(live_id, set()):
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            pass


async def _get_live_or_404(db: AsyncSession, live_id: uuid.UUID) -> LiveStream:
    result = await db.execute(select(LiveStream).where(LiveStream.id == live_id))
    live = result.scalar_one_or_none()
    if not live:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Live não encontrada")
    return live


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
    current_user: dict = Depends(get_current_user),
):
    """Inicia uma nova transmissão ao vivo. Qualquer utilizador autenticado pode criar."""
    utilizador_id = uuid.UUID(current_user["sub"])

    live_id = uuid.uuid4()
    rtmp_url = get_rtmp_url(str(live_id))
    hls_url = get_hls_url(str(live_id))
    hls_dir = get_hls_output_dir(str(live_id))

    live = LiveStream(
        id=live_id,
        criador_id=utilizador_id,
        titulo=body.titulo,
        source=body.source,
        descricao=body.descricao,
        status="ativa",
        rtmp_url=rtmp_url,
        hls_url=hls_url,
        iniciado_em=utcnow(),
        ultimo_chunk_em=None,
    )
    db.add(live)
    await db.flush()

    if body.source == "browser":
        mensagem = "Transmissão iniciada. Envie chunks de vídeo via API."
    elif body.source == "whip":
        mensagem = "Transmissão iniciada. Conecte via WHIP (WebRTC)."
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


@router.post("/{live_id}/whip")
async def whip_ingest(
    live_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Proxy WHIP: reencaminha SDP offer do browser para o MediaMTX."""
    live = await _get_live_or_404(db, live_id)

    utilizador_id = current_user["sub"]
    if str(live.criador_id) != utilizador_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Não és o criador desta live")

    sdp_offer = await request.body()
    if not sdp_offer:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="SDP offer vazio")

    sdp_text = sdp_offer.decode("utf-8", errors="replace")
    tem_video = "m=video" in sdp_text
    tem_audio = "m=audio" in sdp_text
    linhas_video = [l for l in sdp_text.split("\r\n") if "video" in l.lower() or "h264" in l.lower() or "vp8" in l.lower() or "vp9" in l.lower()]
    logger.info(
        "WHIP ingest [%s]: SDP (%d bytes, audio=%s, video=%s) — linhas de vídeo: %s",
        live_id, len(sdp_offer), tem_audio, tem_video, linhas_video,
    )

    mediamtx_whip_url = f"{MEDIAMTX_WHIP_URL}/{live_id}/whip"
    logger.info("WHIP ingest [%s]: a reencaminhar SDP (%d bytes) para %s", live_id, len(sdp_offer), mediamtx_whip_url)

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            mediamtx_whip_url,
            content=sdp_offer,
            headers={"Content-Type": "application/sdp"},
        )

    logger.info(
        "WHIP ingest [%s]: MediaMTX answer (%d bytes, status=%d): audio=%s, video=%s, candidate=%s\n---ANSWER START---\n%s\n---ANSWER END---",
        live_id, len(resp.content), resp.status_code,
        "m=audio" in resp.text, "m=video" in resp.text,
        "a=candidate" in resp.text,
        resp.text,
    )

    if resp.status_code != 201:
        logger.error("WHIP ingest [%s]: MediaMTX retornou %d: %s", live_id, resp.status_code, resp.text)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Erro ao conectar ao MediaMTX")

    live.ultimo_chunk_em = utcnow()
    await db.flush()

    logger.info("WHIP ingest [%s]: conectado com sucesso", live_id)

    return Response(
        content=resp.content,
        status_code=resp.status_code,
        headers={
            "Content-Type": "application/sdp",
            "Location": resp.headers.get("Location", f"/api/v1/live/{live_id}/whip"),
        },
    )


@router.delete("/{live_id}/whip", status_code=status.HTTP_204_NO_CONTENT)
async def whip_delete(
    live_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Termina sessão WHIP (desconectar WebRTC)."""
    live = await _get_live_or_404(db, live_id)

    utilizador_id = current_user["sub"]
    role = current_user.get("role", "")
    if str(live.criador_id) != utilizador_id and role not in ("admin", "administrador"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Não autorizado")

    mediamtx_whip_url = f"{MEDIAMTX_WHIP_URL}/{live_id}/whip"
    logger.info("WHIP delete [%s]: a terminar sessão", live_id)

    async with httpx.AsyncClient() as client:
        await client.delete(mediamtx_whip_url)


# ─── WHEP (WebRTC playback) ─────────────────────────────────────────


@router.post("/{live_id}/whep")
async def whep_play(
    live_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Proxy WHEP: browser pede SDP para playback.
    Reencaminha offer para MediaMTX e devolve answer.
    Lives com source 'browser' não são servidas pelo MediaMTX,
    por isso retornam 404 para o cliente cair em HLS."""
    live = await _get_live_or_404(db, live_id)

    if live.source == "browser":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Esta live não suporta WHEP; use HLS.",
        )

    sdp_offer = await request.body()
    if not sdp_offer:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="SDP offer vazio")

    mediamtx_whep_url = f"{MEDIAMTX_WHIP_URL}/{live_id}/whep"
    logger.info("WHEP [%s]: reencaminhando offer (%d bytes) para %s", live_id, len(sdp_offer), mediamtx_whep_url)

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            mediamtx_whep_url,
            content=sdp_offer,
            headers={"Content-Type": "application/sdp"},
        )

    if resp.status_code != 201:
        logger.warning("WHEP [%s]: MediaMTX retornou %d: %s", live_id, resp.status_code, resp.text[:200])

    return Response(
        content=resp.content,
        status_code=resp.status_code,
        headers={
            "Content-Type": "application/sdp",
            "Location": resp.headers.get("Location", f"/api/v1/live/{live_id}/whep"),
        },
    )


@router.delete("/{live_id}/whep", status_code=status.HTTP_204_NO_CONTENT)
async def whep_delete(
    live_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Termina sessão WHEP (desconectar WebRTC)."""
    await _get_live_or_404(db, live_id)

    mediamtx_whep_url = f"{MEDIAMTX_WHIP_URL}/{live_id}/whep"
    location = request.headers.get("Location", "")
    if location:
        mediamtx_whep_url = location

    logger.info("WHEP delete [%s]: a terminar sessão em %s", live_id, mediamtx_whep_url)

    async with httpx.AsyncClient() as client:
        await client.delete(mediamtx_whep_url)


@router.post("/{live_id}/push-chunk", status_code=status.HTTP_204_NO_CONTENT)
async def push_chunk(
    live_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Recebe um segmento de vídeo do browser (fMP4) e gera HLS.
    Nota: Para source WHIP, usar /whip em vez de push-chunk."""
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

    await push_browser_segment(str(live_id), data)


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

    await finish_browser_hls(str(live_id))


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
    await finish_browser_hls(str(live_id))

    # Atualizar BD e comitar ANTES de apagar ficheiros
    live.status = "terminada"
    live.terminado_em = utcnow()
    await db.delete(live)
    await db.commit()

    # Apagar dados (conforme requisito: não guardar nada)
    # Falha aqui NÃO afeta o estado da BD
    # Aguardar 60s para dar tempo aos viewers de ler o ENDLIST
    _schedule_cleanup(str(live_id))

    broadcast_live_event(str(live_id), {"type": "ended", "status": "terminada"})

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

    broadcast_live_event(str(live_id), {"type": "paused"})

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

    broadcast_live_event(str(live_id), {"type": "resumed"})

    logger.info("Live retomada: %s por %s", live_id, current_user.get("sub"))

    return LiveRetomarResponse(mensagem="Transmissão retomada. Continue a enviar chunks.")


@router.get("/{live_id}/events")
async def live_events(live_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    """SSE stream com eventos de estado da live em tempo real.
    Substitui o polling de 5s no player."""
    queue: asyncio.Queue = asyncio.Queue(maxsize=32)

    if live_id not in _live_viewers:
        _live_viewers[live_id] = set()
    _live_viewers[live_id].add(queue)

    # Enviar estado atual imediatamente ao novo viewer
    try:
        result = await db.execute(select(LiveStream).where(LiveStream.id == live_id))
        live = result.scalar_one_or_none()
        if live:
            await queue.put({"type": "status", "status": live.status})
    except Exception:
        pass

    async def event_generator():
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=30)
                    yield {"data": json.dumps(event)}
                except asyncio.TimeoutError:
                    viewers = len(_live_viewers.get(live_id, set()))
                    yield {"data": json.dumps({"type": "ping", "viewers": viewers})}
        finally:
            _live_viewers.get(live_id, set()).discard(queue)
            if live_id in _live_viewers and not _live_viewers[live_id]:
                del _live_viewers[live_id]

    return EventSourceResponse(event_generator())


@router.get("/{live_id}/viewers")
async def viewer_count(live_id: str):
    """Retorna o número actual de viewers da live."""
    count = len(_live_viewers.get(live_id, set()))
    return {"live_id": live_id, "viewers": count}


@router.get("/{live_id}", response_model=LiveOut)
async def obter_live(
    live_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Obtém detalhes de uma live. Inclui nome do criador e source."""
    result = await db.execute(select(LiveStream).options(
        selectinload(LiveStream.criador)
    ).where(LiveStream.id == live_id))
    live = result.scalar_one_or_none()
    if not live:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Live não encontrada")
    return live
