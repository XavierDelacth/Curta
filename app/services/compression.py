import asyncio
import json
import os
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.models import CurtaMetragem, MediaAsset, StreamingVariante

logger = get_logger(__name__)


async def compress_video(input_path: str, output_path: str) -> dict:
    os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else ".", exist_ok=True)

    tamanho_original = os.path.getsize(input_path)
    inicio = time.monotonic()

    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y", "-i", input_path,
        "-c:v", settings.VIDEO_CODEC,
        "-crf", str(settings.VIDEO_CRF),
        "-preset", settings.VIDEO_PRESET,
        "-c:a", settings.AUDIO_CODEC,
        "-b:a", settings.AUDIO_BITRATE,
        "-movflags", "+faststart",
        output_path,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()

    if proc.returncode != 0:
        erro = stderr.decode(errors="replace")[-800:]
        logger.error("FFmpeg (compress) falhou: %s", erro)
        raise RuntimeError(f"Compressão FFmpeg falhou: {erro}")

    tempo = round(time.monotonic() - inicio, 2)
    tamanho_comprimido = os.path.getsize(output_path)
    taxa = round((1 - tamanho_comprimido / tamanho_original) * 100, 2) if tamanho_original > 0 else 0.0

    logger.info(
        "Compressão concluída: %s → %s (%.1f%% em %.1fs)",
        input_path, output_path, taxa, tempo,
    )

    return {
        "tamanho_original_bytes": tamanho_original,
        "tamanho_comprimido_bytes": tamanho_comprimido,
        "taxa_compressao": taxa,
        "tempo_compressao_s": tempo,
        "codec_video": settings.VIDEO_CODEC,
        "codec_audio": settings.AUDIO_CODEC,
    }


async def generate_thumbnail(input_path: str, output_path: str, segundo: int = 5) -> str:
    os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else ".", exist_ok=True)

    if not output_path.endswith(".jpg"):
        output_path = output_path + ".jpg"

    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y",
        "-ss", str(segundo),
        "-i", input_path,
        "-vframes", "1",
        "-vf", f"scale={settings.THUMBNAIL_WIDTH}:{settings.THUMBNAIL_HEIGHT}:force_original_aspect_ratio=decrease",
        "-q:v", "3",
        output_path,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()

    if proc.returncode != 0:
        if segundo > 0:
            logger.warning("Thumbnail no segundo %d falhou, a tentar segundo 0", segundo)
            return await generate_thumbnail(input_path, output_path, segundo=0)
        erro = stderr.decode(errors="replace")[-500:]
        raise RuntimeError(f"FFmpeg (thumbnail) falhou: {erro}")

    logger.info("Thumbnail gerado: %s", output_path)
    return output_path


async def get_video_info(input_path: str) -> dict:
    proc = await asyncio.create_subprocess_exec(
        "ffprobe",
        "-v", "quiet",
        "-print_format", "json",
        "-show_streams",
        "-show_format",
        input_path,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()

    if proc.returncode != 0:
        erro = stderr.decode(errors="replace")[-500:]
        raise RuntimeError(f"ffprobe falhou: {erro}")

    try:
        info = json.loads(stdout.decode())
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"ffprobe devolveu JSON inválido: {exc}") from exc

    duracao_segundos = 0
    resolucao = "desconhecida"
    codec_video = "desconhecido"

    fmt = info.get("format", {})
    if "duration" in fmt:
        duracao_segundos = int(float(fmt["duration"]))

    for stream in info.get("streams", []):
        if stream.get("codec_type") == "video":
            codec_video = stream.get("codec_name", "desconhecido")
            w = stream.get("width")
            h = stream.get("height")
            if w and h:
                resolucao = f"{w}x{h}"
            if "duration" in stream and not duracao_segundos:
                duracao_segundos = int(float(stream["duration"]))
            break

    return {
        "duracao_segundos": duracao_segundos,
        "resolucao": resolucao,
        "codec_video": codec_video,
    }


async def criar_media_asset(
    db: AsyncSession,
    curta: CurtaMetragem,
    tipo: str,
    path_original: str,
    path_comprimido: str | None,
    tamanho_original: int,
    tamanho_comprimido: int | None,
    taxa_compressao: float | None,
    tempo_processamento_ms: int | None,
    formato: str,
) -> MediaAsset:
    asset = MediaAsset(
        id=uuid.uuid4(),
        curta_id=curta.id,
        tipo=tipo,
        path_original=path_original,
        path_comprimido=path_comprimido,
        tamanho_original=tamanho_original,
        tamanho_comprimido=tamanho_comprimido,
        taxa_compressao=taxa_compressao,
        tempo_processamento_ms=tempo_processamento_ms,
        formato=formato,
        estado="concluido",
        criado_em=datetime.now(timezone.utc),
    )
    db.add(asset)
    return asset


async def criar_streaming_variante(
    db: AsyncSession,
    curta: CurtaMetragem,
    resolucao: str,
    bitrate_kbps: int,
    path_manifest: str,
) -> StreamingVariante:
    variante = StreamingVariante(
        id=uuid.uuid4(),
        curta_id=curta.id,
        resolucao=resolucao,
        bitrate_kbps=bitrate_kbps,
        path_manifest=path_manifest,
        criado_em=datetime.now(timezone.utc),
    )
    db.add(variante)
    return variante
