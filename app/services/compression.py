import asyncio
import hashlib
import json
import platform
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.models import CurtaMetragem, MediaAsset, StreamingVariante

logger = get_logger(__name__)

MAX_COMPRESS_TIMEOUT = 600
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
    """Obtém metadados de vídeo e áudio com ffprobe.

    Validações:
      - ficheiro existe e não está vazio
      - ffprobe retorna JSON válido
      - pelo menos uma stream de vídeo presente

    Retorna: codec_video, codec_audio, bitrate_audio_kbps, width, height,
             resolucao, duracao_segundos, bitrate_kbps, tamanho_bytes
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
    audio_stream = None
    for stream in streams:
        if stream.get("codec_type") == "video" and video_stream is None:
            video_stream = stream
        elif stream.get("codec_type") == "audio" and audio_stream is None:
            audio_stream = stream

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

    codec_audio = "desconhecido"
    bitrate_audio_kbps = 0
    if audio_stream:
        codec_audio = audio_stream.get("codec_name", "desconhecido")
        if "bit_rate" in audio_stream:
            try:
                bitrate_audio_kbps = int(audio_stream["bit_rate"]) // 1000
            except (ValueError, TypeError):
                pass

    return {
        "codec_video": codec_video,
        "codec_audio": codec_audio,
        "bitrate_audio_kbps": bitrate_audio_kbps,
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


ALREADY_COMPRESSED_BITRATE_KBPS = 500
MAX_SIZE_MULTIPLIER = 3.0
SIZE_WARNING_MULTIPLIER = 1.1  # a partir daqui já merece aviso, mesmo sem reverter

# ── Compressão por orçamento de tamanho (garante output < input) ───────────
# Em vez de CRF (qualidade-alvo, sem garantia de tamanho), calculamos um
# bitrate-alvo a partir do tamanho de ficheiro que QUEREMOS obter, e usamos
# encoding de 2 passes (mais preciso a atingir um bitrate médio do que CRF
# com maxrate). Se mesmo assim o resultado não ficar mais pequeno, repetimos
# com um orçamento mais apertado.
SAFETY_MARGIN_TAMANHO = 0.90   # alvo: 90% do tamanho original (dá folga para variância do 2-pass)
AUDIO_BITRATE_MINIMO_KBPS = 64 # nunca baixar o áudio a ponto de ficar inaudível
VIDEO_BITRATE_MINIMO_KBPS = 80 # nunca baixar o vídeo a ponto de ffmpeg falhar/qualidade nula
MAX_TENTATIVAS_ORCAMENTO = 2   # tentativas extra além da primeira, cada vez mais apertadas
REDUCAO_POR_TENTATIVA = 0.85   # reduz o orçamento em 15% a cada nova tentativa
MAXRATE_MULTIPLIER = 1.4       # tecto de pico acima do bitrate médio-alvo (VBV)


def should_recompress(video_info: dict, target_bitrate_kbps: int = 3000) -> tuple[bool, str]:
    """
    Decide se o vídeo precisa de re-encode com base no codec e bitrate.

    Força re-encode em todos os casos, EXCEPTO quando o vídeo já está num
    codec suportado (H.264/AAC) e o bitrate é extremamente baixo (< 500 kbps),
    o que indica compressão agressiva prévia onde recomprimir traria
    benefício mínimo ou poderia degradar a qualidade.

    Retorna (recompress: bool, motivo: str).
    """
    codec = video_info.get("codec_video", "unknown")
    bitrate = video_info.get("bitrate_kbps", 0)

    codecs_suportados = {"h264", "aac"}

    if codec not in codecs_suportados:
        logger.info(
            "should_recompress: codec=%s bitrate=%dkbps → re-encode (codec não suportado)",
            codec, bitrate,
        )
        return True, f"re-encode: codec {codec.upper()} não é suportado para playback"

    if bitrate <= ALREADY_COMPRESSED_BITRATE_KBPS:
        logger.info(
            "should_recompress: codec=%s bitrate=%dkbps → stream-copy (≤%dkbps, já comprimido)",
            codec, bitrate, ALREADY_COMPRESSED_BITRATE_KBPS,
        )
        return False, f"stream-copy: já em {codec.upper()} com {bitrate}kbps (abaixo de {ALREADY_COMPRESSED_BITRATE_KBPS}kbps, já comprimido agressivamente)"

    logger.info(
        "should_recompress: codec=%s bitrate=%dkbps → re-encode (acima de %dkbps)",
        codec, bitrate, ALREADY_COMPRESSED_BITRATE_KBPS,
    )
    return True, f"re-encode: {codec.upper()} @ {bitrate}kbps — recompressão para optimização de tamanho"


def _calcular_orcamento_bitrate(
    video_info: dict,
    tamanho_original_bytes: int,
    fator_seguranca: float,
) -> dict:
    """Calcula o orçamento de bitrate (vídeo + áudio) para atingir um TAMANHO-ALVO.

    Ao contrário de CRF (que define qualidade e deixa o tamanho variar),
    aqui definimos o tamanho de ficheiro que queremos e derivamos o bitrate
    médio necessário para o atingir. É o único método que garante
    (dentro de ~1-3% de margem do 2-pass) que o output fica mais pequeno
    que o original.

    tamanho_alvo_bytes = tamanho_original_bytes × fator_seguranca
    total_kbps_alvo    = tamanho_alvo_bytes × 8 / 1000 / duração_segundos

    O orçamento de áudio é o menor entre o bitrate de áudio original e o
    configurado (settings.AUDIO_BITRATE), nunca abaixo de
    AUDIO_BITRATE_MINIMO_KBPS. O resto do orçamento vai para o vídeo.
    """
    duracao = video_info.get("duracao_segundos", 0)

    if duracao > 0:
        tamanho_alvo_bytes = tamanho_original_bytes * fator_seguranca
        total_kbps_alvo = (tamanho_alvo_bytes * 8) / 1000 / duracao
    else:
        # Sem duração fiável: usar o bitrate total original como base
        bitrate_total = video_info.get("bitrate_kbps", settings.TARGET_BITRATE_KBPS)
        total_kbps_alvo = bitrate_total * fator_seguranca

    bitrate_audio_original = video_info.get("bitrate_audio_kbps", 0)
    audio_bitrate_configurado_kbps = int(settings.AUDIO_BITRATE.replace("k", ""))

    audio_kbps = min(
        bitrate_audio_original if bitrate_audio_original > 0 else audio_bitrate_configurado_kbps,
        audio_bitrate_configurado_kbps,
    )
    audio_kbps = max(audio_kbps, AUDIO_BITRATE_MINIMO_KBPS)

    video_kbps = total_kbps_alvo - audio_kbps
    if video_kbps < VIDEO_BITRATE_MINIMO_KBPS:
        # Orçamento apertado demais para este áudio: reduz o áudio ao mínimo
        # para libertar mais espaço para o vídeo.
        audio_kbps = AUDIO_BITRATE_MINIMO_KBPS
        video_kbps = total_kbps_alvo - audio_kbps

    video_kbps = max(round(video_kbps), VIDEO_BITRATE_MINIMO_KBPS)
    audio_kbps = round(audio_kbps)

    return {
        "video_kbps": video_kbps,
        "audio_kbps": audio_kbps,
        "maxrate_kbps": round(video_kbps * MAXRATE_MULTIPLIER),
        "bufsize_kbps": round(video_kbps * MAXRATE_MULTIPLIER * 2),
        "total_kbps_alvo": round(total_kbps_alvo),
    }


def _null_device() -> str:
    """Device nulo para a passagem 1 do 2-pass (não escreve ficheiro real)."""
    return "NUL" if platform.system() == "Windows" else "/dev/null"


async def _reencode_2pass(
    input_path: str,
    output_path: str,
    orcamento: dict,
) -> None:
    """Executa re-encode de 2 passes (libx264) com bitrate médio-alvo definido
    por `orcamento`, para atingir um tamanho de ficheiro previsível.

    Passagem 1: analisa o vídeo, sem gerar ficheiro de saída real (-an -f mp4 → NUL/dev/null).
    Passagem 2: usa a análise da passagem 1 para distribuir bits com maior precisão.
    """
    passlog_prefix = str(Path(tempfile.gettempdir()) / f"ffmpeg2pass_{uuid.uuid4().hex}")
    null_device = _null_device()

    base_video_args = [
        "-c:v", settings.VIDEO_CODEC,
        "-b:v", f"{orcamento['video_kbps']}k",
        "-maxrate", f"{orcamento['maxrate_kbps']}k",
        "-bufsize", f"{orcamento['bufsize_kbps']}k",
        "-preset", settings.VIDEO_PRESET,
    ]

    cmd_pass1 = [
        "ffmpeg", "-y",
        "-i", input_path,
        *base_video_args,
        "-pass", "1",
        "-passlogfile", passlog_prefix,
        "-an",
        "-f", "mp4",
        null_device,
    ]

    cmd_pass2 = [
        "ffmpeg", "-y",
        "-i", input_path,
        *base_video_args,
        "-pass", "2",
        "-passlogfile", passlog_prefix,
        "-c:a", settings.AUDIO_CODEC,
        "-b:a", f"{orcamento['audio_kbps']}k",
        "-movflags", "+faststart",
        output_path,
    ]

    try:
        logger.info(
            "2-pass (passagem 1/2): video=%dk maxrate=%dk audio=%dk",
            orcamento["video_kbps"], orcamento["maxrate_kbps"], orcamento["audio_kbps"],
        )
        proc1 = await _run_process(*cmd_pass1, timeout=MAX_COMPRESS_TIMEOUT)
        if proc1.returncode != 0:
            erro = proc1.stderr.decode(errors="replace")[-800:]
            raise RuntimeError(f"FFmpeg 2-pass (passagem 1) falhou: {erro}")

        logger.info("2-pass (passagem 2/2): a gerar %s", output_path)
        proc2 = await _run_process(*cmd_pass2, timeout=MAX_COMPRESS_TIMEOUT)
        if proc2.returncode != 0:
            erro = proc2.stderr.decode(errors="replace")[-800:]
            raise RuntimeError(f"FFmpeg 2-pass (passagem 2) falhou: {erro}")
    finally:
        # Limpar ficheiros de log do 2-pass (ffmpeg2pass-0.log, -0.log.mbtree, etc.)
        for f in Path(tempfile.gettempdir()).glob(f"{Path(passlog_prefix).name}*"):
            try:
                f.unlink()
            except OSError:
                pass


async def _reencode_com_garantia_tamanho(
    input_path: str,
    output_path: str,
    video_info: dict,
    tamanho_original: int,
) -> dict:
    """Re-encode com até MAX_TENTATIVAS_ORCAMENTO+1 tentativas, apertando o
    orçamento de bitrate a cada tentativa, até o resultado ficar
    estritamente menor que o original (ou esgotarem-se as tentativas).

    Retorna: tamanho_comprimido_bytes, tentativas_usadas, orcamento_final,
    garantido (bool — se conseguiu mesmo ficar < original).
    """
    fator = SAFETY_MARGIN_TAMANHO
    orcamento = None
    tamanho_comprimido = tamanho_original

    for tentativa in range(MAX_TENTATIVAS_ORCAMENTO + 1):
        orcamento = _calcular_orcamento_bitrate(video_info, tamanho_original, fator)
        logger.info(
            "Tentativa %d/%d: fator_seguranca=%.2f → video=%dk audio=%dk (total_alvo=%dk)",
            tentativa + 1, MAX_TENTATIVAS_ORCAMENTO + 1, fator,
            orcamento["video_kbps"], orcamento["audio_kbps"], orcamento["total_kbps_alvo"],
        )

        await _reencode_2pass(input_path, output_path, orcamento)
        tamanho_comprimido = Path(output_path).stat().st_size

        if tamanho_comprimido < tamanho_original:
            logger.info(
                "Tamanho garantido na tentativa %d: %d < %d bytes (%.1f%% do original)",
                tentativa + 1, tamanho_comprimido, tamanho_original,
                100 * tamanho_comprimido / tamanho_original,
            )
            return {
                "tamanho_comprimido_bytes": tamanho_comprimido,
                "tentativas_usadas": tentativa + 1,
                "orcamento_final": orcamento,
                "garantido": True,
            }

        logger.warning(
            "Tentativa %d não garantiu redução (%d >= %d bytes). A apertar orçamento.",
            tentativa + 1, tamanho_comprimido, tamanho_original,
        )
        fator *= REDUCAO_POR_TENTATIVA

    logger.error(
        "Não foi possível garantir tamanho menor que o original após %d tentativas "
        "(resultado final: %d bytes vs %d original). Ficheiro mantido mesmo assim "
        "— rever manualmente (vídeo pode ser demasiado curto/pequeno para 2-pass ter margem).",
        MAX_TENTATIVAS_ORCAMENTO + 1, tamanho_comprimido, tamanho_original,
    )
    return {
        "tamanho_comprimido_bytes": tamanho_comprimido,
        "tentativas_usadas": MAX_TENTATIVAS_ORCAMENTO + 1,
        "orcamento_final": orcamento,
        "garantido": False,
    }


async def compress_video(input_path: str, output_path: str, video_info: dict | None = None) -> dict:
    """Comprime (ou copia) vídeo conforme o codec e bitrate de origem.

    Usa should_recompress() para decidir entre:
      - re-encode com libx264 / aac (compressão real)
      - stream copy (-c:v copy -c:a copy, apenas remux com +faststart)

    Se o re-encode resultar num ficheiro maior, o ficheiro é mantido (não revertido)
    e o campo motivo_aumento indica o motivo (ex: conversão de codec para compatibilidade).
    Exceção: se o ficheiro for > 3x o original (anomalia), é revertido para o original.

    Retorna métricas: tamanhos, taxa de compressão, tempo, codecs, motivo,
    motivo_aumento (se aplicável).
    """
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    if video_info is None:
        video_info = {}

    tamanho_original = Path(input_path).stat().st_size
    inicio = time.monotonic()
    recompress, motivo = should_recompress(video_info, settings.TARGET_BITRATE_KBPS)

    tamanho_comprimido = 0
    motivo_aumento: str | None = None
    tamanho_garantido = True
    tentativas_usadas = 1

    if recompress:
        logger.info("Compressão (re-encode 2-pass, orçamento de tamanho): %s", motivo)

        resultado = await _reencode_com_garantia_tamanho(
            input_path, output_path, video_info, tamanho_original,
        )
        tamanho_comprimido = resultado["tamanho_comprimido_bytes"]
        tentativas_usadas = resultado["tentativas_usadas"]
        tamanho_garantido = resultado["garantido"]

        if not tamanho_garantido:
            # Esgotaram-se as tentativas de orçamento e o ficheiro continua
            # maior/igual ao original. Aplica-se a salvaguarda de sempre:
            # reverter só se for uma anomalia grande (>3x); caso contrário,
            # mantém o resultado mas assinala claramente o motivo.
            ratio = tamanho_comprimido / tamanho_original if tamanho_original > 0 else 0
            if ratio > MAX_SIZE_MULTIPLIER:
                logger.warning(
                    "Salvaguarda: ficheiro comprimido (%d bytes) é %.1fx o original (%d bytes). "
                    "Revertendo para original.",
                    tamanho_comprimido, ratio, tamanho_original,
                )
                shutil.copy2(input_path, output_path)
                tamanho_comprimido = tamanho_original
                motivo_aumento = None
            else:
                motivo_aumento = "orcamento_de_tamanho_esgotado"
                logger.warning(
                    "Não foi possível garantir tamanho < original mesmo após %d tentativas "
                    "(%d >= %d bytes, %.2fx). Ficheiro mantido — requer análise manual.",
                    tentativas_usadas, tamanho_comprimido, tamanho_original, ratio,
                )
    else:
        cmd = [
            "ffmpeg", "-y",
            "-i", input_path,
            "-c:v", "copy",
            "-c:a", "copy",
            "-movflags", "+faststart",
            output_path,
        ]

        logger.info("Compressão (stream-copy): %s", motivo)

        proc = await _run_process(*cmd, timeout=MAX_COMPRESS_TIMEOUT)
        if proc.returncode != 0:
            erro = proc.stderr.decode(errors="replace")[-800:]
            logger.error("FFmpeg (compress) falhou: %s", erro)
            raise RuntimeError(f"Compressão FFmpeg falhou: {erro}")

        tamanho_comprimido = Path(output_path).stat().st_size

        if tamanho_comprimido > tamanho_original:
            ratio = tamanho_comprimido / tamanho_original if tamanho_original > 0 else 0
            if ratio > MAX_SIZE_MULTIPLIER:
                logger.warning(
                    "Salvaguarda: stream-copy (%d bytes) é %.1fx o original (%d bytes). "
                    "Revertendo para original.",
                    tamanho_comprimido, ratio, tamanho_original,
                )
                shutil.copy2(input_path, output_path)
                tamanho_comprimido = tamanho_original
                motivo_aumento = None
            else:
                motivo_aumento = "stream_copy_maior"
                logger.info(
                    "Stream-copy (%d bytes) > original (%d bytes). Mantido por compatibilidade.",
                    tamanho_comprimido, tamanho_original,
                )

    tempo = round(time.monotonic() - inicio, 2)
    taxa = round((1 - tamanho_comprimido / tamanho_original) * 100, 2) if tamanho_original > 0 else 0.0

    modo = "re-encode (2-pass)" if recompress else "stream-copy"
    if motivo_aumento:
        modo = f"{modo} (compatibilidade: {motivo_aumento})"
    logger.info(
        "Compressão (%s) concluída: %s → %s (%.1f%% em %.1fs, %d tentativa(s)) — %s",
        modo, input_path, output_path, taxa, tempo, tentativas_usadas, motivo,
    )

    return {
        "tamanho_original_bytes": tamanho_original,
        "tamanho_comprimido_bytes": tamanho_comprimido,
        "taxa_compressao": taxa,
        "tempo_compressao_s": tempo,
        "codec_video": settings.VIDEO_CODEC if recompress else "copy",
        "codec_audio": settings.AUDIO_CODEC if recompress else "copy",
        "motivo": motivo,
        "motivo_aumento": motivo_aumento,
        "tamanho_garantido_menor": tamanho_garantido,
        "tentativas_usadas": tentativas_usadas,
    }


MAX_SSIM_TIMEOUT = 120


async def calcular_ssim(original_path: str, comprimido_path: str) -> float | None:
    """Calcula o SSIM (Structural Similarity Index) entre dois vídeos usando FFmpeg.

    Executa: ffmpeg -i original.mp4 -i comprimido.mp4 -lavfi ssim -f null -
    Faz parse do output para extrair o valor médio (All:0.XXXXXX).

    Retorna o valor SSIM (0.0–1.0) ou None em caso de falha.
    """
    try:
        proc = await _run_process(
            "ffmpeg",
            "-i", original_path,
            "-i", comprimido_path,
            "-lavfi", "ssim",
            "-f", "null", "-",
            timeout=MAX_SSIM_TIMEOUT,
        )
    except Exception as exc:
        logger.warning("SSIM falhou (exceção): %s", exc)
        return None

    stderr = proc.stderr.decode(errors="replace")
    match = re.search(r"All:\s*([0-9.]+)", stderr)
    if not match:
        logger.warning("SSIM: valor não encontrado no output do FFmpeg")
        return None

    try:
        ssim = float(match.group(1))
        return round(ssim, 6)
    except (ValueError, TypeError):
        logger.warning("SSIM: erro ao converter valor '%s'", match.group(1))
        return None


def ssim_para_label(ssim: float | None) -> str:
    """Converte um valor SSIM num label legível de qualidade."""
    if ssim is None:
        return "N/D"
    if ssim >= 0.95:
        return "Excelente"
    if ssim >= 0.90:
        return "Boa"
    if ssim >= 0.80:
        return "Aceitável"
    return "Baixa"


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
    qualidade_ssim: float | None = None,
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
        qualidade_ssim=qualidade_ssim,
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
