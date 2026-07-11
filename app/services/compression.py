import asyncio
import hashlib
import json
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.models import CurtaMetragem, MediaAsset, StreamingVariante

logger = get_logger(__name__)

MAX_COMPRESS_TIMEOUT = 300
MAX_HLS_TIMEOUT = 600
MAX_THUMBNAIL_TIMEOUT = 120
MAX_FFPROBE_TIMEOUT = 30

HLS_VARIANTS = [
    {"resolucao": "480p",  "width": 854,  "height": 480,  "bitrate_kbps": 800,  "video_bitrate": "800k",  "bufsize": "1600k"},
    {"resolucao": "720p",  "width": 1280, "height": 720,  "bitrate_kbps": 2800, "video_bitrate": "2800k", "bufsize": "5600k"},
    {"resolucao": "1080p", "width": 1920, "height": 1080, "bitrate_kbps": 5000, "video_bitrate": "5000k", "bufsize": "10000k"},
]


async def _run_process(*args: str, timeout: int) -> subprocess.CompletedProcess:
    """Executa um processo no thread pool para contornar limitações do event loop no Windows."""
    loop = asyncio.get_running_loop()
    return await asyncio.wait_for(
        loop.run_in_executor(None, lambda: subprocess.run(args, capture_output=True, timeout=timeout)),
        timeout=timeout + 10,
    )


async def get_video_info(input_path: str) -> dict:
    """Obtém metadados de vídeo com ffprobe.

    Validações:
      - ficheiro existe e não está vazio
      - ffprobe retorna JSON válido
      - pelo menos uma stream de vídeo presente

    Retorna: codec_video, width, height, resolucao, duracao_segundos,
             bitrate_kbps, tamanho_bytes
    """
    path = Path(input_path)

    if not path.exists():
        raise RuntimeError(f"Ficheiro não encontrado: {input_path}")
    if path.stat().st_size == 0:
        raise RuntimeError(f"Ficheiro vazio: {input_path}")

    proc = await _run_process(
        "ffprobe",
        "-v", "quiet",
        "-print_format", "json",
        "-show_streams",
        "-show_format",
        input_path,
        timeout=MAX_FFPROBE_TIMEOUT,
    )

    if proc.returncode != 0:
        stderr = proc.stderr.decode(errors="replace").strip()
        msg = stderr if stderr else "ffprobe retornou código de erro sem mensagem"
        raise RuntimeError(f"ffprobe falhou: {msg}")

    stdout = proc.stdout.decode(errors="replace").strip()
    if not stdout:
        raise RuntimeError("ffprobe não produziu output")

    try:
        info = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"ffprobe devolveu JSON inválido: {exc}") from exc

    fmt = info.get("format", {})
    duracao_segundos = 0
    if "duration" in fmt:
        try:
            duracao_segundos = int(float(fmt["duration"]))
        except (ValueError, TypeError):
            duracao_segundos = 0

    bitrate_kbps = 0
    if "bit_rate" in fmt:
        try:
            bitrate_kbps = int(fmt["bit_rate"]) // 1000
        except (ValueError, TypeError):
            pass

    tamanho_bytes = 0
    if "size" in fmt:
        try:
            tamanho_bytes = int(fmt["size"])
        except (ValueError, TypeError):
            pass

    streams = info.get("streams", [])
    video_stream = None
    for stream in streams:
        if stream.get("codec_type") == "video":
            video_stream = stream
            break

    if not video_stream:
        raise RuntimeError("Nenhuma stream de vídeo encontrada no ficheiro")

    codec_video = video_stream.get("codec_name", "desconhecido")
    width = video_stream.get("width", 0)
    height = video_stream.get("height", 0)
    resolucao = f"{width}x{height}" if width and height else "desconhecida"

    if not duracao_segundos and "duration" in video_stream:
        try:
            duracao_segundos = int(float(video_stream["duration"]))
        except (ValueError, TypeError):
            pass

    return {
        "codec_video": codec_video,
        "width": width,
        "height": height,
        "resolucao": resolucao,
        "duracao_segundos": duracao_segundos,
        "bitrate_kbps": bitrate_kbps,
        "tamanho_bytes": tamanho_bytes,
    }


async def calcular_hash_video(file_path: str) -> str:
    """Calcula SHA-256 hexadecimal de um ficheiro de vídeo (stream-copy MP4).

    Lê em blocos de 64KB para suportar ficheiros grandes sem carregar tudo em memória.
    """
    sha256 = hashlib.sha256()
    with open(file_path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            sha256.update(chunk)
    return sha256.hexdigest()


def should_recompress(video_info: dict, target_bitrate_kbps: int = 4000) -> tuple[bool, str]:
    """
    Decide se o vídeo precisa de re-encode com base no codec e bitrate.

    Retorna (recompress: bool, motivo: str).
    """
    codec = video_info.get("codec_video", "unknown")
    bitrate = video_info.get("bitrate_kbps", 0)

    if codec != "h264":
        return True, f"re-encode: codec {codec.upper()} não é nativamente suportado"
    if bitrate > target_bitrate_kbps:
        return True, f"re-encode: bitrate {bitrate}kbps acima do alvo de {target_bitrate_kbps}kbps"
    return False, f"stream-copy: já em h264 com {bitrate}kbps dentro do alvo de {target_bitrate_kbps}kbps"


async def compress_video(input_path: str, output_path: str, video_info: dict | None = None) -> dict:
    """Comprime (ou copia) vídeo conforme o codec e bitrate de origem.

    Usa should_recompress() para decidir entre:
      - re-encode com libx264 / aac (compressão real)
      - stream copy (-c:v copy -c:a copy, apenas remux com +faststart)

    Retorna métricas: tamanhos, taxa de compressão, tempo, codecs usados e motivo.
    """
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    if video_info is None:
        video_info = {}

    tamanho_original = Path(input_path).stat().st_size
    inicio = time.monotonic()
    recompress, motivo = should_recompress(video_info, settings.TARGET_BITRATE_KBPS)

    if recompress:
        cmd = [
            "ffmpeg", "-y",
            "-i", input_path,
            "-c:v", settings.VIDEO_CODEC,
            "-crf", str(settings.VIDEO_CRF),
            "-preset", "veryfast",
            "-c:a", settings.AUDIO_CODEC,
            "-b:a", settings.AUDIO_BITRATE,
            "-movflags", "+faststart",
            output_path,
        ]
    else:
        cmd = [
            "ffmpeg", "-y",
            "-i", input_path,
            "-c:v", "copy",
            "-c:a", "copy",
            "-movflags", "+faststart",
            output_path,
        ]

    logger.info("Compressão: %s", motivo)

    proc = await _run_process(*cmd, timeout=MAX_COMPRESS_TIMEOUT)

    if proc.returncode != 0:
        erro = proc.stderr.decode(errors="replace")[-800:]
        logger.error("FFmpeg (compress) falhou: %s", erro)
        raise RuntimeError(f"Compressão FFmpeg falhou: {erro}")

    tempo = round(time.monotonic() - inicio, 2)
    tamanho_comprimido = Path(output_path).stat().st_size
    taxa = round((1 - tamanho_comprimido / tamanho_original) * 100, 2) if tamanho_original > 0 else 0.0

    modo = "re-encode" if recompress else "stream-copy"
    logger.info(
        "Compressão (%s) concluída: %s → %s (%.1f%% em %.1fs) — %s",
        modo, input_path, output_path, taxa, tempo, motivo,
    )

    return {
        "tamanho_original_bytes": tamanho_original,
        "tamanho_comprimido_bytes": tamanho_comprimido,
        "taxa_compressao": taxa,
        "tempo_compressao_s": tempo,
        "codec_video": settings.VIDEO_CODEC if recompress else "copy",
        "codec_audio": settings.AUDIO_CODEC if recompress else "copy",
        "motivo": motivo,
    }


async def generate_thumbnail(input_path: str, output_path: str, segundo: int = 5) -> str:
    """Gera uma miniatura (thumbnail) a partir de um vídeo num segundo específico."""
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    if not output_path.endswith(".jpg"):
        output_path = output_path + ".jpg"

    proc = await _run_process(
        "ffmpeg", "-y",
        "-ss", str(segundo),
        "-i", input_path,
        "-vframes", "1",
        "-vf", f"scale={settings.THUMBNAIL_WIDTH}:{settings.THUMBNAIL_HEIGHT}:force_original_aspect_ratio=decrease",
        "-q:v", "3",
        output_path,
        timeout=MAX_THUMBNAIL_TIMEOUT,
    )

    if proc.returncode != 0:
        if segundo > 0:
            logger.warning("Thumbnail no segundo %d falhou, a tentar segundo 0", segundo)
            return await generate_thumbnail(input_path, output_path, segundo=0)
        erro = proc.stderr.decode(errors="replace")[-500:]
        raise RuntimeError(f"FFmpeg (thumbnail) falhou: {erro}")

    logger.info("Thumbnail gerado: %s", output_path)
    return output_path


async def generate_hls_variants(input_path: str, output_dir: str, input_height: int = 0) -> list[dict]:
    """Gera variantes HLS com FFmpeg multi-output (1 leitura → N encodes).

    Usa filter_complex com split + scale e var_stream_map para gerar
    todas as variantes (480p/720p/1080p) numa única passagem.

    Retorna lista com resolução, bitrate e path do manifesto de cada variante.
    """
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    applicable = [v for v in HLS_VARIANTS if input_height == 0 or v["height"] <= input_height]
    if not applicable:
        return []

    n = len(applicable)

    split_outputs = "".join(f"[v{i}]" for i in range(n))
    scale_filters = ";".join(
        f"[v{i}]scale='if(gt(a,{v['width']}/{v['height']}),{v['width']},-2)':"
        f"'if(gt(a,{v['width']}/{v['height']}),-2,{v['height']})'[{i}out]"
        for i, v in enumerate(applicable)
    )
    filter_complex = f"[0:v]split={n}{split_outputs};{scale_filters}"

    stream_pairs = []
    bitrate_opts = []
    for i, v in enumerate(applicable):
        stream_pairs.append(f"v:{i},a:{i},name:{v['resolucao']}")
        bitrate_opts.extend([
            f"-b:v:{i}", v["video_bitrate"],
            f"-b:a:{i}", "128k",
            f"-maxrate:v:{i}", v["video_bitrate"],
            f"-bufsize:v:{i}", v["bufsize"],
        ])

    var_stream_map = " ".join(stream_pairs)
    hls_segment_pattern = str(Path(output_dir) / "%v" / "segment_%03d.ts")
    hls_playlist_pattern = str(Path(output_dir) / "%v" / "playlist.m3u8")

    cmd = [
        "ffmpeg", "-y",
        "-i", input_path,
        "-filter_complex", filter_complex,
    ]
    for i in range(n):
        cmd.extend(["-map", f"[{i}out]", "-map", "0:a"])

    cmd.extend([
        "-c:v", "libx264",
        "-c:a", "aac",
        "-preset", settings.VIDEO_PRESET,
        "-crf", str(settings.VIDEO_CRF),
        "-var_stream_map", var_stream_map,
    ])
    cmd.extend(bitrate_opts)
    cmd.extend([
        "-master_pl_name", "master.m3u8",
        "-f", "hls",
        "-hls_time", "6",
        "-hls_playlist_type", "vod",
        "-hls_segment_filename", hls_segment_pattern,
        hls_playlist_pattern,
    ])

    proc = await _run_process(*cmd, timeout=MAX_HLS_TIMEOUT)

    if proc.returncode != 0:
        erro = proc.stderr.decode(errors="replace")[-800:]
        raise RuntimeError(f"FFmpeg HLS multi-output falhou: {erro}")

    resultados = []
    for v in applicable:
        manifest = str(Path(output_dir) / v["resolucao"] / "playlist.m3u8")
        if Path(manifest).exists():
            resultados.append({
                "resolucao": v["resolucao"],
                "bitrate_kbps": v["bitrate_kbps"],
                "path_manifest": manifest,
            })
        else:
            logger.warning("Manifesto HLS não encontrado: %s", manifest)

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
