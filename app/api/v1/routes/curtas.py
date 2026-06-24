import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import get_current_user, require_realizador
from app.db.database import get_db, get_session_factory
from app.models import CurtaMetragem, CurtaTag, SystemLog, Tag
from app.schemas.schemas import CurtaCreate, CurtaOut, CurtaStatusOut, CurtaUpdate
from app.services.compression import (
    compress_video,
    criar_media_asset,
    criar_streaming_variante,
    generate_hls_variants,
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
    """Busca curta por ID com media_assets e streaming_variantes. Lança 404 se não existir."""
    result = await db.execute(
        select(CurtaMetragem)
        .where(CurtaMetragem.id == curta_id)
        .options(
            selectinload(CurtaMetragem.media_assets),
            selectinload(CurtaMetragem.streaming_variantes),
            selectinload(CurtaMetragem.avaliacoes),
        )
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
    titulo: Optional[str] = Query(None, description="Filtrar por título (pesquisa parcial)"),
    tag: Optional[str] = Query(None, description="Filtrar por etiqueta (nome)"),
    data_inicio: Optional[datetime] = Query(None, description="Filtrar por data de publicação (início)"),
    data_fim: Optional[datetime] = Query(None, description="Filtrar por data de publicação (fim)"),
    ordenar: Optional[str] = Query(None, description="Ordenar por: criado_em, titulo, popularidade"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """Lista curtas com filtros opcionais (categoria, título, tag, data) e ordenação."""
    query = (
        select(CurtaMetragem)
        .options(
            selectinload(CurtaMetragem.media_assets),
            selectinload(CurtaMetragem.streaming_variantes),
            selectinload(CurtaMetragem.avaliacoes),
        )
    )
    if categoria_id:
        query = query.where(CurtaMetragem.categoria_id == categoria_id)
    if status:
        query = query.where(CurtaMetragem.status == status)
    if titulo:
        query = query.where(CurtaMetragem.titulo.ilike(f"%{titulo}%"))
    if tag:
        query = query.where(CurtaMetragem.tags.any(Tag.nome.ilike(f"%{tag}%")))
    if data_inicio:
        query = query.where(CurtaMetragem.publicado_em >= data_inicio)
    if data_fim:
        query = query.where(CurtaMetragem.publicado_em <= data_fim)

    if ordenar == "popularidade":
        query = query.order_by(CurtaMetragem.visualizacoes.desc())
    elif ordenar == "titulo":
        query = query.order_by(CurtaMetragem.titulo.asc())
    else:
        query = query.order_by(CurtaMetragem.criado_em.desc())

    query = query.offset(offset).limit(limit)

    result = await db.execute(query)
    return result.scalars().all()


# ─── POST / ──────────────────────────────────────────────────────────────────

@router.post("/", response_model=CurtaOut, status_code=status.HTTP_201_CREATED)
async def criar_curta(
    body: CurtaCreate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_realizador),
):
    """Cria uma nova curta-metragem em estado 'rascunho' com as tags indicadas."""
    curta = CurtaMetragem(
        id=uuid.uuid4(),
        titulo=body.titulo,
        descricao=body.descricao,
        categoria_id=body.categoria_id,
        status="rascunho",
        autor_id=uuid.UUID(current_user["sub"]),
        visualizacoes=0,
    )
    db.add(curta)
    await db.flush()

    if body.tags:
        for tag_id in body.tags:
            db.add(CurtaTag(curta_id=curta.id, tag_id=tag_id))

    logger.info("Curta criada: %s", curta.titulo)
    return await _get_curta_or_404(curta.id, db)


# ─── GET /{id} ───────────────────────────────────────────────────────────────

@router.get("/{curta_id}", response_model=CurtaOut)
async def obter_curta(
    curta_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Retorna os detalhes de uma curta-metragem pelo ID."""
    return await _get_curta_or_404(curta_id, db)


# ─── PUT /{id} ───────────────────────────────────────────────────────────────

@router.put("/{curta_id}", response_model=CurtaOut)
async def atualizar_curta(
    curta_id: uuid.UUID,
    body: CurtaUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Atualiza os campos da curta (apenas o autor ou admin pode alterar)."""
    curta = await _get_curta_or_404(curta_id, db)

    if curta.autor_id != uuid.UUID(current_user["sub"]) and current_user.get("role") not in ("admin", "administrador"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o autor pode editar esta curta",
        )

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
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Elimina uma curta-metragem (apenas o autor ou admin)."""
    curta = await _get_curta_or_404(curta_id, db)

    if curta.autor_id != uuid.UUID(current_user["sub"]) and current_user.get("role") not in ("admin", "administrador"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o autor pode eliminar esta curta",
        )

    await db.delete(curta)


# ─── GET /{id}/status ─────────────────────────────────────────────────────────

@router.get("/{curta_id}/status", response_model=CurtaStatusOut)
async def obter_status_curta(
    curta_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Retorna o estado de processamento de uma curta (para polling)."""
    result = await db.execute(
        select(CurtaMetragem).where(CurtaMetragem.id == curta_id)
    )
    curta = result.scalar_one_or_none()
    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")
    return CurtaStatusOut(id=curta.id, status=curta.status)


async def _processar_curta_background(
    curta_id: uuid.UUID,
    original_path: str,
    utilizador_id: uuid.UUID,
    titulo: str,
):
    """Pipeline de compressão/thumbnail/encriptação/HLS executado em background.
    
    A sessão DB só é mantida durante operações de leitura/escrita para evitar que
    a conexão fique idle durante o processamento de vídeo (minutos) e seja fechada
    pelo servidor (Neon fecha conexões inactivas após ~5 min).
    """
    factory = get_session_factory()

    async def _carregar_curta():
        async with factory() as db:
            curta = await db.get(CurtaMetragem, curta_id)
            return curta

    async def _salvar_resultado(curta_data: dict):
        async with factory() as db:
            try:
                curta = await db.get(CurtaMetragem, curta_id)
                if not curta:
                    logger.error("Background salvar: curta %s não encontrada", curta_id)
                    return

                for key, value in curta_data.items():
                    setattr(curta, key, value)

                for entry in curta_data.get("_media_assets", []):
                    await criar_media_asset(db=db, curta=curta, **entry)

                for entry in curta_data.get("_streaming_variantes", []):
                    await criar_streaming_variante(db=db, curta=curta, **entry)

                if curta_data.get("_log"):
                    db.add(curta_data["_log"])

                await db.commit()
                logger.info(
                    "Background pipeline concluído para curta %s",
                    curta_id,
                )
            except Exception as exc:
                logger.error("Background salvar falhou para curta %s: %s", curta_id, exc, exc_info=True)
                try:
                    await db.rollback()
                    curta = await db.get(CurtaMetragem, curta_id)
                    if curta:
                        curta.status = "erro"
                        await db.commit()
                except Exception:
                    await db.rollback()

    async def _definir_erro():
        async with factory() as db:
            try:
                curta = await db.get(CurtaMetragem, curta_id)
                if curta:
                    curta.status = "erro"
                    await db.commit()
            except Exception:
                await db.rollback()

    # ── FASE 1: carregar curta (rápido) ──────────────────────────────────
    curta = await _carregar_curta()
    if not curta:
        logger.error("Background: curta %s não encontrada", curta_id)
        return

    try:
        info = await get_video_info(original_path)

        compressed_path = build_output_path(settings.COMPRESSED_DIR, original_path, ".mp4")
        compressao = await compress_video(original_path, compressed_path, info.get("codec_video", "unknown"))

        thumbnail_path = await generate_thumbnail(
            compressed_path,
            build_output_path(settings.THUMBNAIL_DIR, original_path, ""),
        )

        curta_path = build_output_path(settings.CURTA_DIR, original_path, ".curta")
        await encrypt_to_curta(compressed_path, curta_path)

        resolucao = info.get("resolucao", "desconhecida")
        input_height = info.get("height", 0)
        hls_dir = str(Path(settings.COMPRESSED_DIR).parent / "hls" / str(curta.id))

        # ── FASE 2: HLS (demorado, sem DB) ─────────────────────────────────
        hls_variants = await generate_hls_variants(compressed_path, hls_dir, input_height)

        Path(compressed_path).unlink(missing_ok=True)
        Path(original_path).unlink(missing_ok=True)

        thumbnail_size = Path(thumbnail_path).stat().st_size if Path(thumbnail_path).exists() else 0

        # ── FASE 3: persistir na DB (sessão fresca) ────────────────────────
        curta_data = {
            "curta_path": curta_path,
            "capa_path": "/thumbnails/" + Path(thumbnail_path).name,
            "video_path": curta_path,
            "status": "publicado",
            "publicado_em": datetime.now(timezone.utc).replace(tzinfo=None),
            "atualizado_em": datetime.now(timezone.utc).replace(tzinfo=None),
            "_media_assets": [
                {
                    "tipo": "video",
                    "path_original": original_path,
                    "path_comprimido": compressed_path,
                    "tamanho_original": compressao["tamanho_original_bytes"],
                    "tamanho_comprimido": compressao["tamanho_comprimido_bytes"],
                    "taxa_compressao": compressao["taxa_compressao"],
                    "tempo_processamento_ms": int(compressao["tempo_compressao_s"] * 1000),
                    "formato": "mp4",
                },
                {
                    "tipo": "thumbnail",
                    "path_original": "",
                    "path_comprimido": "/thumbnails/" + Path(thumbnail_path).name,
                    "tamanho_original": 0,
                    "tamanho_comprimido": thumbnail_size,
                    "taxa_compressao": None,
                    "tempo_processamento_ms": None,
                    "formato": "jpg",
                },
            ],
            "_streaming_variantes": [
                *[
                    {
                        "resolucao": v["resolucao"],
                        "bitrate_kbps": v["bitrate_kbps"],
                        "path_manifest": v["path_manifest"],
                    }
                    for v in hls_variants
                ],
                {
                    "resolucao": resolucao,
                    "bitrate_kbps": 2000,
                    "path_manifest": curta_path,
                },
            ],
            "_log": SystemLog(
                id=uuid.uuid4(),
                utilizador_id=utilizador_id,
                tipo_evento="curta_publicada",
                descricao=f"Curta '{titulo}' publicada com {compressao['taxa_compressao']:.1f}% de compressão",
                dados_extras={"curta_id": str(curta_id), "compressao": compressao["taxa_compressao"]},
            ),
        }

        await _salvar_resultado(curta_data)

    except Exception as exc:
        logger.error("Background pipeline falhou para curta %s: %s", curta_id, exc, exc_info=True)
        await _definir_erro()


# ─── POST /{id}/upload ───────────────────────────────────────────────────────

@router.post("/{curta_id}/upload", status_code=status.HTTP_202_ACCEPTED)
async def upload_video(
    curta_id: uuid.UUID,
    file: UploadFile = File(...),
    background_tasks: BackgroundTasks = BackgroundTasks(),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_realizador),
):
    """Faz upload e inicia processamento em background. Devolve 202 Accepted."""
    curta = await _get_curta_or_404(curta_id, db)

    try:
        validate_video_file(file.filename, file.content_type)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    logger.info("Upload iniciado: %s", file.filename)

    original_path = await save_upload_file(file, settings.UPLOAD_DIR)

    if file_size_mb(original_path) > settings.MAX_UPLOAD_SIZE_MB:
        Path(original_path).unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Ficheiro excede o limite de {settings.MAX_UPLOAD_SIZE_MB} MB",
        )

    curta.status = "a_processar"
    await db.flush()

    utilizador_id = uuid.UUID(current_user["sub"])
    background_tasks.add_task(
        _processar_curta_background,
        curta_id,
        original_path,
        utilizador_id,
        curta.titulo,
    )

    logger.info("Upload aceite para processamento: curta %s", curta_id)
    return {"id": curta_id, "status": "a_processar"}
