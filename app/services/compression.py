import asyncio
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.models import CurtaMetragem, MediaAsset, StreamingVariante

logger = get_logger(__name__)

# ── Variantes HLS para streaming adaptativo (RF29) ─────────────────────────
HLS_VARIANTS = [
    {"resolucao": "480p",  "width": 854,  "height": 480,  "bitrate_kbps": 800,  "video_bitrate": "800k",  "bufsize": "1600k"},
    {"resolucao": "720p",  "width": 1280, "height": 720,  "bitrate_kbps": 2800, "video_bitrate": "2800k", "bufsize": "5600k"},
    {"resolucao": "1080p", "width": 1920, "height": 1080, "bitrate_kbps": 5000, "video_bitrate": "5000k", "bufsize": "10000k"},
]


async def compress_video(input_path: str, output_path: str) -> dict:
    """Comprime um ficheiro de vídeo utilizando FFmpeg e retorna métricas da compressão (tamanhos, taxa, tempo)."""
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    tamanho_original = Path(input_path).stat().st_size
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
    try:
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=300)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise RuntimeError("FFmpeg compressão excedeu o tempo limite (300s)")

    if proc.returncode != 0:
        erro = stderr.decode(errors="replace")[-800:]
        logger.error("FFmpeg (compress) falhou: %s", erro)
        raise RuntimeError(f"Compressão FFmpeg falhou: {erro}")

    tempo = round(time.monotonic() - inicio, 2)
    tamanho_comprimido = Path(output_path).stat().st_size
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
    """Gera uma miniatura (thumbnail) a partir de um vídeo num segundo específico, utilizando FFmpeg."""
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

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
    try:
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise RuntimeError("FFmpeg thumbnail excedeu o tempo limite (120s)")

    if proc.returncode != 0:
        if segundo > 0:
            logger.warning("Thumbnail no segundo %d falhou, a tentar segundo 0", segundo)
            return await generate_thumbnail(input_path, output_path, segundo=0)
        erro = stderr.decode(errors="replace")[-500:]
        raise RuntimeError(f"FFmpeg (thumbnail) falhou: {erro}")

    logger.info("Thumbnail gerado: %s", output_path)
    return output_path


async def get_video_info(input_path: str) -> dict:
    """Obtém metadados de um ficheiro de vídeo (duração, resolução, codec) utilizando ffprobe."""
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
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise RuntimeError("ffprobe excedeu o tempo limite (30s)")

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


async def generate_hls_variants(input_path: str, output_dir: str) -> list[dict]:
    """Gera 3 variantes HLS (480p, 720p, 1080p) para streaming adaptativo (RF29). Devolve lista com resolução, bitrate e path do manifesto de cada variante."""
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    resultados = []

    for v in HLS_VARIANTS:
        variant_dir = Path(output_dir) / v["resolucao"]
        variant_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = str(variant_dir / "playlist.m3u8")

        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-y",
            "-i", input_path,
            "-vf", f"scale={v['width']}:{v['height']}:force_original_aspect_ratio=decrease",
            "-c:v", "libx264",
            "-b:v", v["video_bitrate"],
            "-maxrate", v["video_bitrate"],
            "-bufsize", v["bufsize"],
            "-c:a", "aac",
            "-b:a", "128k",
            "-f", "hls",
            "-hls_time", "6",
            "-hls_playlist_type", "vod",
            "-hls_segment_filename", str(variant_dir / "segment_%03d.ts"),
            manifest_path,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        try:
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=600)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise RuntimeError(f"FFmpeg HLS {v['resolucao']} excedeu o tempo limite (600s)")

        if proc.returncode != 0:
            erro = stderr.decode(errors="replace")[-500:]
            raise RuntimeError(f"FFmpeg HLS {v['resolucao']} falhou: {erro}")

        resultados.append({
            "resolucao": v["resolucao"],
            "bitrate_kbps": v["bitrate_kbps"],
            "path_manifest": manifest_path,
        })

    with open(Path(output_dir) / "master.m3u8", "w") as f:
        f.write("#EXTM3U\n")
        for r in resultados:
            f.write(f"#EXT-X-STREAM-INF:BANDWIDTH={r['bitrate_kbps']*1000},RESOLUTION=")
            res_match = next(x for x in HLS_VARIANTS if x["resolucao"] == r["resolucao"])
            f.write(f"{res_match['width']}x{res_match['height']}\n")
            f.write(f"{r['resolucao']}/playlist.m3u8\n")

    return resultados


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
    """Cria e adiciona à base de dados um registo de ficheiro multimédia (MediaAsset) associado a uma curta-metragem."""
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
        criado_em=datetime.now(timezone.utc).replace(tzinfo=None),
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
    """Cria e adiciona à base de dados um registo de variante de streaming para uma curta-metragem."""
    variante = StreamingVariante(
        id=uuid.uuid4(),
        curta_id=curta.id,
        resolucao=resolucao,
        bitrate_kbps=bitrate_kbps,
        path_manifest=path_manifest,
        criado_em=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(variante)
    return variante
