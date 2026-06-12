import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import get_current_user, require_realizador
from app.db.database import get_db
from app.models import CurtaMetragem, CurtaTag, SystemLog
from app.schemas.schemas import CurtaCreate, CurtaOut, CurtaUpdate
from app.services.compression import (
    compress_video,
    criar_media_asset,
    criar_streaming_variante,
    generate_thumbnail,
    get_video_info,
)
from app.services.encryption import encrypt_to_curta
from app.utils.files import (
    build_output_path,
    save_upload_file,
    validate_video_file,
    file_size_mb,
)

router = APIRouter()
logger = get_logger(__name__)


async def _get_curta_or_404(curta_id: uuid.UUID, db: AsyncSession) -> CurtaMetragem:
    result = await db.execute(
        select(CurtaMetragem)
        .where(CurtaMetragem.id == curta_id)
        .options(selectinload(CurtaMetragem.media_assets), selectinload(CurtaMetragem.streaming_variantes))
    )
    curta = result.scalar_one_or_none()
    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")
    return curta


# ─── GET / ───────────────────────────────────────────────────────────────────

@router.get("/", response_model=List[CurtaOut])
async def listar_curtas(
    categoria_id: Optional[uuid.UUID] = Query(None),
    status: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(get_current_user),
):
    query = (
        select(CurtaMetragem)
        .options(selectinload(CurtaMetragem.media_assets), selectinload(CurtaMetragem.streaming_variantes))
    )
    if categoria_id:
        query = query.where(CurtaMetragem.categoria_id == categoria_id)
    if status:
        query = query.where(CurtaMetragem.status == status)
    query = query.offset(offset).limit(limit).order_by(CurtaMetragem.criado_em.desc())

    result = await db.execute(query)
    return result.scalars().all()


# ─── POST / ──────────────────────────────────────────────────────────────────

@router.post("/", response_model=CurtaOut, status_code=status.HTTP_201_CREATED)
async def criar_curta(
    body: CurtaCreate,
    user: dict = Depends(require_realizador),
    db: AsyncSession = Depends(get_db),
):
    curta = CurtaMetragem(
        id=uuid.uuid4(),
        titulo=body.titulo,
        descricao=body.descricao,
        categoria_id=body.categoria_id,
        status="rascunho",
        autor_id=uuid.UUID(user["sub"]),
        visualizacoes=0,
    )
    db.add(curta)
    await db.flush()

    if body.tags:
        for tag_id in body.tags:
            db.add(CurtaTag(curta_id=curta.id, tag_id=tag_id))

    logger.info("Curta criada: %s por %s", curta.titulo, user["sub"])
    return await _get_curta_or_404(curta.id, db)


# ─── GET /{id} ───────────────────────────────────────────────────────────────

@router.get("/{curta_id}", response_model=CurtaOut)
async def obter_curta(
    curta_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(get_current_user),
):
    return await _get_curta_or_404(curta_id, db)


# ─── PUT /{id} ───────────────────────────────────────────────────────────────

@router.put("/{curta_id}", response_model=CurtaOut)
async def atualizar_curta(
    curta_id: uuid.UUID,
    body: CurtaUpdate,
    user: dict = Depends(require_realizador),
    db: AsyncSession = Depends(get_db),
):
    curta = await _get_curta_or_404(curta_id, db)

    if str(curta.autor_id) != user["sub"] and user.get("role") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Sem permissão")

    if body.titulo is not None:
        curta.titulo = body.titulo
    if body.descricao is not None:
        curta.descricao = body.descricao
    if body.categoria_id is not None:
        curta.categoria_id = body.categoria_id
    if body.status is not None:
        curta.status = body.status

    return curta


# ─── DELETE /{id} ────────────────────────────────────────────────────────────

@router.delete("/{curta_id}", status_code=status.HTTP_204_NO_CONTENT)
async def eliminar_curta(
    curta_id: uuid.UUID,
    user: dict = Depends(require_realizador),
    db: AsyncSession = Depends(get_db),
):
    curta = await _get_curta_or_404(curta_id, db)

    if str(curta.autor_id) != user["sub"] and user.get("role") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Sem permissão")

    await db.delete(curta)


# ─── POST /{id}/upload ───────────────────────────────────────────────────────

@router.post("/{curta_id}/upload", response_model=CurtaOut)
async def upload_video(
    curta_id: uuid.UUID,
    file: UploadFile = File(...),
    user: dict = Depends(require_realizador),
    db: AsyncSession = Depends(get_db),
):
    curta = await _get_curta_or_404(curta_id, db)

    if str(curta.autor_id) != user["sub"] and user.get("role") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Sem permissão")

    try:
        validate_video_file(file.filename, file.content_type)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    logger.info("Upload iniciado: %s", file.filename)
    curta.status = "a_processar"

    try:
        original_path = await save_upload_file(file, settings.UPLOAD_DIR)

        if file_size_mb(original_path) > settings.MAX_UPLOAD_SIZE_MB:
            Path(original_path).unlink(missing_ok=True)
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Ficheiro excede o limite de {settings.MAX_UPLOAD_SIZE_MB} MB",
            )

        info = await get_video_info(original_path)

        compressed_path = build_output_path(settings.COMPRESSED_DIR, original_path, ".mp4")
        compressao = await compress_video(original_path, compressed_path)

        thumbnail_path = await generate_thumbnail(
            compressed_path,
            build_output_path(settings.THUMBNAIL_DIR, original_path, ""),
        )

        curta_path = build_output_path(settings.CURTA_DIR, original_path, ".curta")
        await encrypt_to_curta(compressed_path, curta_path)

        Path(original_path).unlink(missing_ok=True)

        # Guardar caminhos na curta
        curta.video_path = compressed_path
        curta.capa_path = thumbnail_path
        curta.status = "publicado"
        curta.publicado_em = datetime.now(timezone.utc)

        # Criar MediaAsset para o vídeo original
        await criar_media_asset(
            db=db, curta=curta,
            tipo="video",
            path_original=original_path,
            path_comprimido=compressed_path,
            tamanho_original=compressao["tamanho_original_bytes"],
            tamanho_comprimido=compressao["tamanho_comprimido_bytes"],
            taxa_compressao=compressao["taxa_compressao"],
            tempo_processamento_ms=int(compressao["tempo_compressao_s"] * 1000),
            formato="mp4",
        )

        # Criar MediaAsset para a thumbnail
        thumbnail_size = Path(thumbnail_path).stat().st_size if Path(thumbnail_path).exists() else 0
        await criar_media_asset(
            db=db, curta=curta,
            tipo="thumbnail",
            path_original="",
            path_comprimido=thumbnail_path,
            tamanho_original=0,
            tamanho_comprimido=thumbnail_size,
            taxa_compressao=None,
            tempo_processamento_ms=None,
            formato="jpg",
        )

        # Criar StreamingVariante para o ficheiro comprimido
        resolucao = info.get("resolucao", "desconhecida")
        await criar_streaming_variante(
            db=db, curta=curta,
            resolucao=resolucao,
            bitrate_kbps=2000,
            path_manifest=compressed_path,
        )

        await db.flush()

        log = SystemLog(
            id=uuid.uuid4(),
            utilizador_id=uuid.UUID(user["sub"]),
            tipo_evento="curta_publicada",
            descricao=f"Curta '{curta.titulo}' publicada com {compressao['taxa_compressao']:.1f}% de compressão",
            dados_extras={"curta_id": str(curta.id), "compressao": compressao["taxa_compressao"]},
        )
        db.add(log)

        logger.info(
            "Pipeline concluído para curta %s: %.1f%% de compressão",
            curta_id, compressao["taxa_compressao"],
        )

    except HTTPException:
        curta.status = "erro"
        await db.flush()
        await db.commit()
        raise
    except Exception as exc:
        curta.status = "erro"
        await db.flush()
        await db.commit()
        logger.error("Pipeline falhou para curta %s: %s", curta_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Processamento falhou: {exc}",
        )

    return await _get_curta_or_404(curta.id, db)
