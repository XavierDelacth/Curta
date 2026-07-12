import time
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
from app.models.certificate import UserCertificate
from app.schemas.schemas import CurtaCreate, CurtaOut, CurtaStatusOut, CurtaUpdate
from app.services.compression import (
    calcular_hash_video,
    calcular_ssim,
    compress_video,
    criar_media_asset,
    criar_streaming_variante,
    generate_hls_variants,
    generate_thumbnail,
    get_video_info,
)
from app.services.encryption import encrypt_to_curta
from app.services.r2_media import (
    upload_capa_importada,
    upload_thumbnail,
    upload_video as r2_upload_video,
    upload_curta,
    upload_hls_directory,
)
from app.services.r2_service import delete_from_r2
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

def _extract_r2_key(r2_url: str) -> str | None:
    """Extrai a key (caminho) de uma URL pública R2."""
    if not r2_url or not r2_url.startswith("http"):
        return None
    try:
        # URL: https://pub-xxx.r2.dev/thumbnails/abc.jpg → key: thumbnails/abc.jpg
        parts = r2_url.split("/")
        idx = next(i for i, p in enumerate(parts) if p == parts[2] and "." in p)
        return "/".join(parts[idx + 1:])
    except (StopIteration, IndexError):
        return None


def _limpar_r2(curta: CurtaMetragem) -> None:
    """Apaga do R2 todos os objectos associados a uma curta (best-effort)."""
    if not settings.USE_R2:
        return
    bucket = settings.R2_BUCKET_VIDEOS
    for path in [curta.capa_path, curta.video_path, curta.curta_path]:
        key = _extract_r2_key(path)
        if key:
            delete_from_r2(bucket, key)
    for variante in curta.streaming_variantes:
        key = _extract_r2_key(variante.path_manifest)
        if key:
            delete_from_r2(bucket, key)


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

    _limpar_r2(curta)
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


# ─── GET /verificar-autoria/{id} ──────────────────────────────────────────────

@router.get("/verificar-autoria/{curta_id}")
async def verificar_autoria(
    curta_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Devolve dados de non-repudiation para verificação externa de autoria.

    Retorna content_hash (SHA-256 do MP4 comprimido) e certificate_serial
    do autor no momento da publicação, mais os dados do certificado (common_name,
    validade) para que terceiros possam verificar que a curta foi publicada
    pelo detentor do certificado.
    """
    result = await db.execute(
        select(CurtaMetragem).where(CurtaMetragem.id == curta_id)
    )
    curta = result.scalar_one_or_none()
    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")

    if not curta.content_hash or not curta.certificate_serial:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Esta curta não possui dados de non-repudiation (publicada antes da funcionalidade).",
        )

    cert_result = await db.execute(
        select(UserCertificate).where(
            UserCertificate.serial_number == curta.certificate_serial
        )
    )
    cert = cert_result.scalar_one_or_none()

    dados_certificado = None
    if cert:
        dados_certificado = {
            "serial_number": cert.serial_number,
            "common_name": cert.common_name,
            "emitido_em": cert.issued_at.isoformat(),
            "valido_ate": cert.valid_until.isoformat(),
            "revogado": cert.revoked,
        }

    return {
        "curta_id": str(curta.id),
        "titulo": curta.titulo,
        "autor_id": str(curta.autor_id),
        "content_hash": curta.content_hash,
        "algoritmo_hash": "sha-256",
        "certificate_serial": curta.certificate_serial,
        "certificado": dados_certificado,
        "publicado_em": curta.publicado_em.isoformat() if curta.publicado_em else None,
    }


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

    # ── FASE 1: carregar curta + certificado do autor (rápido) ────────────
    curta = await _carregar_curta()
    if not curta:
        logger.error("Background: curta %s não encontrada", curta_id)
        return

    # Carregar serial do certificado do autor (para non-repudiation)
    autor_cert_serial = None
    async with factory() as db:
        cert_query = await db.execute(
            select(UserCertificate)
            .where(
                UserCertificate.user_id == utilizador_id,
                UserCertificate.revoked == False,
            )
            .order_by(UserCertificate.issued_at.desc())
            .limit(1)
        )
        cert_ativo = cert_query.scalar_one_or_none()
        if cert_ativo:
            autor_cert_serial = cert_ativo.serial_number
        else:
            logger.warning("Autor %s não tem certificado ativo — non-repudiation não disponível", utilizador_id)

    try:
        pipeline_start = time.time()
        info = await get_video_info(original_path)

        compressed_path = build_output_path(settings.COMPRESSED_DIR, original_path, ".mp4")
        compressao = await compress_video(original_path, compressed_path, info)

        ssim_value = await calcular_ssim(original_path, compressed_path)

        # Calcular hash do MP4 comprimido (stream copy) antes da encriptação .curta
        content_hash = await calcular_hash_video(compressed_path)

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
        logger.info("Iniciando geração HLS para curta %s (height=%d)", curta_id, input_height)
        try:
            hls_variants = await generate_hls_variants(compressed_path, hls_dir, input_height)
            logger.info("HLS concluído para curta %s: %d variantes", curta_id, len(hls_variants))
        except Exception as e:
            logger.error("HLS falhou para curta %s: %s — continuando sem variantes HLS", curta_id, e)
            hls_variants = []

        # ═══ R2: Upload artefactos para Cloudflare ════════════════════════
        r2_thumbnail_url = None
        r2_video_url = None
        r2_curta_url = None
        r2_hls_master_url = None

        if settings.USE_R2:
            try:
                r2_thumbnail_url = upload_thumbnail(thumbnail_path, str(curta.id))
                r2_video_url = r2_upload_video(
                    compressed_path, str(curta.id), Path(compressed_path).name
                )
                r2_curta_url = upload_curta(
                    curta_path, str(curta.id), Path(curta_path).name
                )
                r2_hls_master_url = upload_hls_directory(hls_dir, str(curta.id))
            except RuntimeError as e:
                logger.error("R2 upload falhou para curta %s: %s", curta_id, e)

        # ─── Cleanup ficheiros temporários ─────────────────────────────────
        if settings.USE_R2 and r2_video_url:
            import shutil
            for path in [compressed_path, original_path, thumbnail_path, curta_path]:
                Path(path).unlink(missing_ok=True)
            shutil.rmtree(hls_dir, ignore_errors=True)
        else:
            Path(compressed_path).unlink(missing_ok=True)
            Path(original_path).unlink(missing_ok=True)

        thumbnail_size = Path(thumbnail_path).stat().st_size if Path(thumbnail_path).exists() else 0

        pipeline_total_ms = int((time.time() - pipeline_start) * 1000)

        # ── FASE 3: persistir na DB (sessão fresca) ────────────────────────
        if settings.USE_R2 and r2_video_url:
            db_curta_path = r2_curta_url
            db_capa_path = r2_thumbnail_url
            db_video_path = r2_video_url
        else:
            db_curta_path = curta_path
            db_capa_path = "/thumbnails/" + Path(thumbnail_path).name
            db_video_path = compressed_path

        curta_data = {
            "curta_path": db_curta_path,
            "capa_path": db_capa_path,
            "video_path": db_video_path,
            "content_hash": content_hash,
            "certificate_serial": autor_cert_serial,
            "status": "publicado",
            "publicado_em": datetime.now(timezone.utc).replace(tzinfo=None),
            "atualizado_em": datetime.now(timezone.utc).replace(tzinfo=None),
            "_media_assets": [
                {
                    "tipo": "video",
                    "path_original": r2_video_url if settings.USE_R2 and r2_video_url else original_path,
                    "path_comprimido": r2_video_url if settings.USE_R2 and r2_video_url else compressed_path,
                    "tamanho_original": compressao["tamanho_original_bytes"],
                    "tamanho_comprimido": compressao["tamanho_comprimido_bytes"],
                    "taxa_compressao": compressao["taxa_compressao"],
                    "tempo_processamento_ms": pipeline_total_ms,
                    "qualidade_ssim": ssim_value,
                    "formato": "mp4",
                },
                {
                    "tipo": "thumbnail",
                    "path_original": "",
                    "path_comprimido": r2_thumbnail_url if settings.USE_R2 and r2_thumbnail_url else "/thumbnails/" + Path(thumbnail_path).name,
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
                        "path_manifest": (
                            f"{settings.R2_PUBLIC_URL}/hls/{curta.id}/{v['resolucao']}/playlist.m3u8"
                            if settings.USE_R2 and r2_hls_master_url
                            else v["path_manifest"]
                        ),
                    }
                    for v in hls_variants
                ],
                {
                    "resolucao": resolucao,
                    "bitrate_kbps": 2000,
                    "path_manifest": db_curta_path,
                },
            ],
            "_log": SystemLog(
                id=uuid.uuid4(),
                utilizador_id=utilizador_id,
                tipo_evento="curta_publicada",
                descricao=f"Curta '{titulo}' publicada — {compressao['motivo']} ({compressao['taxa_compressao']:.1f}%)",
                dados_extras={
                    "curta_id": str(curta_id),
                    "compressao": compressao["taxa_compressao"],
                    "motivo": compressao["motivo"],
                    "codec_video": compressao["codec_video"],
                    "codec_audio": compressao["codec_audio"],
                    "motivo_aumento": compressao.get("motivo_aumento"),
                },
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


# ─── PUT /{curta_id}/capa ─────────────────────────────────────────────────────

@router.put("/{curta_id}/capa")
async def upload_capa_curta(
    curta_id: uuid.UUID,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_realizador),
):
    """Faz upload de uma imagem de capa personalizada para a curta."""
    curta = await _get_curta_or_404(curta_id, db)

    if str(curta.autor_id) != current_user["sub"] and current_user.get("role") not in ("admin", "administrador"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Sem permissão para alterar esta curta")

    ext = Path(file.filename or "capa.jpg").suffix or ".jpg"
    filename = f"{curta_id}{ext}"
    local_path = str(Path(settings.CAPA_DIR) / filename)

    content = await file.read()
    Path(settings.CAPA_DIR).mkdir(parents=True, exist_ok=True)
    Path(local_path).write_bytes(content)

    if settings.USE_R2:
        try:
            capa_url = upload_capa_importada(local_path, str(curta.id))
        except RuntimeError as e:
            logger.error("R2 capa upload falhou: %s", e)
            capa_url = f"/capas/{filename}"
    else:
        capa_url = f"/capas/{filename}"

    curta.capa_importada_path = capa_url
    await db.commit()

    logger.info("Capa atualizada para curta %s", curta_id)
    return {"capa_importada_path": capa_url}
