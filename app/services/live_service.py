import asyncio
import struct
import subprocess
import threading
from pathlib import Path
from datetime import timedelta

import httpx
from sqlalchemy import or_, select

from app.core.config import settings
from app.core.logging import get_logger
from app.models import LiveStream
from app.models.base import utcnow

logger = get_logger(__name__)

# Dicionário para rastrear processos FFmpeg ativos (apenas RTMP): {live_id: process}
_active_processes: dict[str, subprocess.Popen] = {}

# Locks por live_id para evitar race conditions no push_browser_segment
_browser_locks: dict[str, asyncio.Lock] = {}


def _get_browser_lock(live_id: str) -> asyncio.Lock:
    if live_id not in _browser_locks:
        _browser_locks[live_id] = asyncio.Lock()
    return _browser_locks[live_id]


def _build_ffmpeg_command(rtmp_url: str, hls_output_dir: str) -> list[str]:
    Path(hls_output_dir).mkdir(parents=True, exist_ok=True)

    common_video = [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-tune", "zerolatency",
        "-g", "30",
        "-force_key_frames", "expr:gte(t,n_forced*1)",
    ]
    common_hls = [
        "-f", "hls",
        "-hls_time", "1",
        "-hls_flags", "independent_segments+temp_file",
        "-hls_playlist_type", "event",
    ]

    return [
        "ffmpeg", "-y",
        "-fflags", "nobuffer",
        "-flags", "low_delay",
        "-probesize", "100000",
        "-analyzeduration", "500000",
        "-i", rtmp_url,
        # 480p
        "-vf", "scale=854:480:force_original_aspect_ratio=decrease",
        *common_video,
        "-b:v", "800k", "-maxrate", "800k", "-bufsize", "1600k",
        "-c:a", "aac", "-b:a", "64k",
        *common_hls,
        "-hls_segment_filename", f"{hls_output_dir}/480p/segment_%03d.ts",
        f"{hls_output_dir}/480p/playlist.m3u8",
        # 720p
        "-vf", "scale=1280:720:force_original_aspect_ratio=decrease",
        *common_video,
        "-b:v", "2800k", "-maxrate", "2800k", "-bufsize", "5600k",
        "-c:a", "aac", "-b:a", "96k",
        *common_hls,
        "-hls_segment_filename", f"{hls_output_dir}/720p/segment_%03d.ts",
        f"{hls_output_dir}/720p/playlist.m3u8",
        # 1080p
        "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease",
        *common_video,
        "-b:v", "5000k", "-maxrate", "5000k", "-bufsize", "10000k",
        "-c:a", "aac", "-b:a", "128k",
        *common_hls,
        "-hls_segment_filename", f"{hls_output_dir}/1080p/segment_%03d.ts",
        f"{hls_output_dir}/1080p/playlist.m3u8",
    ]


def _create_master_playlist(hls_output_dir: str) -> None:
    master_path = Path(hls_output_dir) / "master.m3u8"
    with open(master_path, "w") as f:
        f.write("#EXTM3U\n")
        f.write("#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=854x480\n")
        f.write("480p/playlist.m3u8\n")
        f.write("#EXT-X-STREAM-INF:BANDWIDTH=2800000,RESOLUTION=1280x720\n")
        f.write("720p/playlist.m3u8\n")
        f.write("#EXT-X-STREAM-INF:BANDWIDTH=5000000,RESOLUTION=1920x1080\n")
        f.write("1080p/playlist.m3u8\n")


def _run_ffmpeg_background(live_id: str, rtmp_url: str, hls_output_dir: str) -> None:
    cmd = _build_ffmpeg_command(rtmp_url, hls_output_dir)
    logger.info("FFmpeg live [%s]: %s", live_id, " ".join(cmd))
    for variant_dir in ["480p", "720p", "1080p"]:
        Path(hls_output_dir, variant_dir).mkdir(parents=True, exist_ok=True)
    _create_master_playlist(hls_output_dir)
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    _active_processes[live_id] = proc
    proc.wait()
    if live_id in _active_processes:
        del _active_processes[live_id]


async def start_live_transcoder(live_id: str, rtmp_url: str, hls_output_dir: str) -> None:
    loop = asyncio.get_running_loop()
    loop.run_in_executor(
        None,
        _run_ffmpeg_background,
        live_id,
        rtmp_url,
        hls_output_dir,
    )
    await asyncio.sleep(2)


async def stop_live_transcoder(live_id: str) -> None:
    proc = _active_processes.pop(live_id, None)
    if proc:
        logger.info("A terminar transcoder da live %s (PID %d)", live_id, proc.pid)
        proc.terminate()
        try:
            await asyncio.wait_for(
                asyncio.get_running_loop().run_in_executor(None, proc.wait),
                timeout=5.0,
            )
        except asyncio.TimeoutError:
            logger.warning("FFmpeg live %s não terminou a tempo, a forçar kill", live_id)
            proc.kill()
            proc.wait()
    else:
        logger.warning("Nenhum transcoder ativo encontrado para live %s", live_id)


def get_hls_output_dir(live_id: str) -> str:
    return str(Path(settings.LIVE_HLS_DIR) / live_id)


def get_hls_url(live_id: str) -> str:
    return f"/live-hls/{live_id}/master.m3u8"


def get_rtmp_url(live_id: str) -> str:
    return f"rtmp://localhost:1935/{live_id}"


# ─── Browser streaming (MediaRecorder → HTTP → fMP4 HLS, sem FFmpeg) ─────────
# DEPRECATED: WHIP via MediaMTX é o método recomendado para streaming do browser.
# Manter para retrocompatibilidade com clients que usam /push-chunk.

_browser_hls: dict[str, dict] = {}


def _find_moof_offset(data: bytes) -> int:
    pos = 0
    while pos < len(data) - 8:
        size = struct.unpack('>I', data[pos:pos+4])[0]
        if size < 8 or pos + size > len(data):
            break
        box_type = data[pos+4:pos+8].decode('ascii', errors='replace')
        if box_type == 'moof':
            return pos
        pos += size
    return -1


def _write_browser_playlist(live_id: str) -> None:
    info = _browser_hls.get(live_id)
    if not info:
        return
    hls_dir = info['dir']
    segments = info['segments']
    has_init = info.get('has_init', False)

    playlist_content = '#EXTM3U\n'
    playlist_content += '#EXT-X-TARGETDURATION:4\n'
    playlist_content += '#EXT-X-VERSION:7\n'
    playlist_content += '#EXT-X-MEDIA-SEQUENCE:0\n'
    playlist_content += '#EXT-X-PLAYLIST-TYPE:EVENT\n'
    if has_init:
        playlist_content += '#EXT-X-MAP:URI="init.mp4"\n'
    for i in range(segments):
        playlist_content += f'#EXTINF:2.000,\n'
        playlist_content += f'seg_{i}.m4s\n'

    playlist_path = Path(hls_dir) / 'playlist.m3u8'
    _try_atomic_write(playlist_path, playlist_content)

    master_content = '#EXTM3U\n'
    master_content += '#EXT-X-STREAM-INF:BANDWIDTH=2000000,RESOLUTION=1280x720\n'
    master_content += 'playlist.m3u8\n'

    master_path = Path(hls_dir) / 'master.m3u8'
    _try_atomic_write(master_path, master_content)


def _try_atomic_write(path: Path, content: str) -> None:
    """Tenta escrita atómica (tmp + replace). No Windows, se o ficheiro estiver
    aberto (ex: StaticFiles a servir), fallback para escrita direta."""
    tmp = path.with_suffix(path.suffix + '.tmp')
    try:
        tmp.write_text(content, encoding='utf-8')
        tmp.replace(path)
    except (PermissionError, OSError):
        # Windows: replace() falha se outro processo tiver o ficheiro aberto.
        # Com thread lock, escrita direta é segura.
        path.write_text(content, encoding='utf-8')


def init_browser_hls(live_id: str) -> None:
    hls_dir = get_hls_output_dir(live_id)
    Path(hls_dir).mkdir(parents=True, exist_ok=True)
    _browser_hls[live_id] = {
        'dir': hls_dir,
        'segments': 0,
        'has_init': False,
        'init_buffer': b'',
    }
    _write_browser_playlist(live_id)


async def push_browser_segment(live_id: str, data: bytes) -> None:
    lock = _get_browser_lock(live_id)
    async with lock:
        if live_id not in _browser_hls:
            init_browser_hls(live_id)

        info = _browser_hls[live_id]
        hls_dir = info['dir']

        logger.info("Browser segment [%s]: received %d bytes (has_init=%s)", live_id, len(data), info['has_init'])

        if not info['has_init']:
            buffer = info.get('init_buffer', b'')
            combined = buffer + data
            moof_offset = _find_moof_offset(combined)
            if moof_offset > 0:
                (Path(hls_dir) / 'init.mp4').write_bytes(combined[:moof_offset])
                seg_data = combined[moof_offset:]
                info['has_init'] = True
                info['init_buffer'] = b''
                logger.info("Browser init [%s]: extracted init (%d bytes) + segment (%d bytes)", live_id, moof_offset, len(seg_data))
            else:
                info['init_buffer'] = combined
                logger.info("Browser init [%s]: buffered %d bytes, waiting for moof...", live_id, len(combined))
                return
        else:
            seg_data = data

        if seg_data:
            seg_num = info['segments']
            (Path(hls_dir) / f'seg_{seg_num}.m4s').write_bytes(seg_data)
            info['segments'] = seg_num + 1
            logger.info("Browser segment [%s]: saved seg_%d.m4s (%d bytes)", live_id, seg_num, len(seg_data))

        _write_browser_playlist(live_id)
        logger.info("Browser playlist [%s]: updated — %d segments, has_init=%s", live_id, info['segments'], info['has_init'])


def end_browser_playlist(live_id: str) -> None:
    """Append #EXT-X-ENDLIST to the HLS playlist so players know the stream ended."""
    info = _browser_hls.get(live_id)
    if not info:
        return
    playlist_path = Path(info['dir']) / 'playlist.m3u8'
    try:
        with open(playlist_path, 'a') as f:
            f.write('#EXT-X-ENDLIST\n')
        logger.info("Browser playlist [%s]: ENDLIST appended", live_id)
    except Exception as e:
        logger.warning("Browser playlist [%s]: failed to append ENDLIST: %s", live_id, e)


async def finish_browser_hls(live_id: str) -> None:
    lock = _get_browser_lock(live_id)
    async with lock:
        end_browser_playlist(live_id)
        _browser_hls.pop(live_id, None)
        _browser_locks.pop(live_id, None)


def cleanup_hls_files(live_id: str) -> None:
    hls_dir = Path(settings.LIVE_HLS_DIR) / live_id
    if hls_dir.exists():
        import shutil
        shutil.rmtree(hls_dir)
        logger.info("Ficheiros HLS da live %s eliminados", live_id)


def _schedule_cleanup(live_id: str, delay: int = 60) -> None:
    """Apaga os ficheiros HLS após `delay` segundos, dando tempo ao hls.js dos viewers
    para ler o ENDLIST e parar sem erro."""
    def _do_cleanup():
        logger.info("Cleanup atrasado: a apagar ficheiros HLS da live %s", live_id)
        cleanup_hls_files(live_id)
    threading.Timer(delay, _do_cleanup).start()
    logger.info("Cleanup da live %s agendado para daqui a %d segundos", live_id, delay)


# ─── Auto-terminação de lives stale ─────────────────────────────────────

STALE_INIT_TIMEOUT_MINUTES = 10   # tempo para o utilizador iniciar a transmissão (WHIP/browser)
STALE_ACTIVE_TIMEOUT_MINUTES = settings.LIVE_STALE_TIMEOUT_MINUTES  # tempo sem chunks depois de já estar ativa


MEDIAMTX_API_URL = "http://localhost:9997"


async def _is_stream_active_in_mediamtx(live_id: str) -> bool:
    """Verifica no MediaMTX se o stream ainda está ativo (WHIP/WebRTC)."""
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(f"{MEDIAMTX_API_URL}/v3/paths/list")
            if resp.status_code != 200:
                return False
            data = resp.json()
            for entry in data.get("items", []):
                if entry.get("name") == f"{live_id}" and entry.get("state") == "active":
                    return True
    except Exception:
        logger.warning("Não foi possível verificar MediaMTX para live %s", live_id, exc_info=True)
    return False


async def auto_terminate_stale_lives(db_session_factory) -> None:
    """Verifica periodicamente lives sem chunks e termina-as.
    
    Lives com atividade prévia (ultimo_chunk_em != None) têm timeout de STALE_ACTIVE_TIMEOUT_MINUTES,
    mas antes de terminar verifica se o stream ainda está ativo no MediaMTX (WHIP/WebRTC).
    Lives recém-criadas sem qualquer chunk/WHIP têm timeout de STALE_INIT_TIMEOUT_MINUTES.
    """
    active_cutoff = utcnow() - timedelta(minutes=STALE_ACTIVE_TIMEOUT_MINUTES)
    init_cutoff = utcnow() - timedelta(minutes=STALE_INIT_TIMEOUT_MINUTES)

    async with db_session_factory() as session:
        result = await session.execute(
            select(LiveStream).where(
                LiveStream.status == "ativa",
                or_(
                    (LiveStream.ultimo_chunk_em != None) & (LiveStream.ultimo_chunk_em < active_cutoff),
                    (LiveStream.ultimo_chunk_em == None) & (LiveStream.iniciado_em < init_cutoff),
                ),
            )
        )
        stale_lives = result.scalars().all()

        to_delete: list[LiveStream] = []
        for live in stale_lives:
            live_id_str = str(live.id)

            if live.ultimo_chunk_em and await _is_stream_active_in_mediamtx(live_id_str):
                logger.info(
                    "Live %s ainda ativa no MediaMTX (WHIP), a renovar ultimo_chunk_em",
                    live_id_str,
                )
                live.ultimo_chunk_em = utcnow()
                continue

            timeout = STALE_ACTIVE_TIMEOUT_MINUTES if live.ultimo_chunk_em else STALE_INIT_TIMEOUT_MINUTES
            logger.warning(
                "Auto-terminação: live %s sem chunks desde %s (>%d min)",
                live_id_str, live.ultimo_chunk_em or live.iniciado_em, timeout,
            )
            stop_live_transcoder_sync(live_id_str)
            await finish_browser_hls(live_id_str)
            to_delete.append(live)

        for live in to_delete:
            await session.delete(live)

        if to_delete:
            await session.commit()
            logger.info("Auto-terminação: %d live(s) stale terminada(s)", len(to_delete))

            for live in to_delete:
                _schedule_cleanup(str(live.id))
        elif stale_lives:
            await session.commit()
            logger.info("Auto-terminação: %d live(s) verificadas, todas ativas no MediaMTX", len(stale_lives))


async def start_auto_termination_loop(db_session_factory) -> asyncio.Task:
    """Inicia o loop em background que verifica lives stale a cada 30 segundos."""

    async def loop():
        while True:
            try:
                await auto_terminate_stale_lives(db_session_factory)
            except Exception as e:
                logger.error("Erro no auto-termination loop: %s", e, exc_info=True)
            await asyncio.sleep(30)

    task = asyncio.create_task(loop())
    logger.info(
        "Auto-terminação de lives stale iniciada (init=%d min, active=%d min)",
        STALE_INIT_TIMEOUT_MINUTES, STALE_ACTIVE_TIMEOUT_MINUTES,
    )
    return task


def stop_live_transcoder_sync(live_id: str) -> None:
    """Versão síncrona para usar na auto-terminação (fora de contexto async request)."""
    proc = _active_processes.pop(live_id, None)
    if proc:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
