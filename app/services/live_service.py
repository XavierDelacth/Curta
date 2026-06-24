import asyncio
import struct
import subprocess
from pathlib import Path
from datetime import timedelta

from sqlalchemy import or_, select

from app.core.config import settings
from app.core.logging import get_logger
from app.models import LiveStream
from app.models.base import utcnow

logger = get_logger(__name__)

# Dicionário para rastrear processos FFmpeg ativos (apenas RTMP): {live_id: process}
_active_processes: dict[str, subprocess.Popen] = {}


def _build_ffmpeg_command(rtmp_url: str, hls_output_dir: str) -> list[str]:
    Path(hls_output_dir).mkdir(parents=True, exist_ok=True)

    return [
        "ffmpeg", "-y",
        "-i", rtmp_url,
        # 480p
        "-vf", "scale=854:480:force_original_aspect_ratio=decrease",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-b:v", "800k", "-maxrate", "800k", "-bufsize", "1600k",
        "-c:a", "aac", "-b:a", "64k",
        "-f", "hls",
        "-hls_time", "4",
        "-hls_playlist_type", "event",
        "-hls_segment_filename", f"{hls_output_dir}/480p/segment_%03d.ts",
        f"{hls_output_dir}/480p/playlist.m3u8",
        # 720p
        "-vf", "scale=1280:720:force_original_aspect_ratio=decrease",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-b:v", "2800k", "-maxrate", "2800k", "-bufsize", "5600k",
        "-c:a", "aac", "-b:a", "96k",
        "-f", "hls",
        "-hls_time", "4",
        "-hls_playlist_type", "event",
        "-hls_segment_filename", f"{hls_output_dir}/720p/segment_%03d.ts",
        f"{hls_output_dir}/720p/playlist.m3u8",
        # 1080p
        "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-b:v", "5000k", "-maxrate", "5000k", "-bufsize", "10000k",
        "-c:a", "aac", "-b:a", "128k",
        "-f", "hls",
        "-hls_time", "4",
        "-hls_playlist_type", "event",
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
    return f"rtmp://localhost:1935/live/{live_id}"


# ─── Browser streaming (MediaRecorder → HTTP → fMP4 HLS, sem FFmpeg) ─────────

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

    playlist_path = Path(hls_dir) / 'playlist.m3u8'
    with open(playlist_path, 'w') as f:
        f.write('#EXTM3U\n')
        f.write('#EXT-X-TARGETDURATION:4\n')
        f.write('#EXT-X-VERSION:7\n')
        f.write('#EXT-X-MEDIA-SEQUENCE:0\n')
        f.write('#EXT-X-PLAYLIST-TYPE:EVENT\n')
        if has_init:
            f.write('#EXT-X-MAP:URI="init.mp4"\n')
        for i in range(segments):
            f.write(f'#EXTINF:2.000,\n')
            f.write(f'seg_{i}.m4s\n')

    master_path = Path(hls_dir) / 'master.m3u8'
    with open(master_path, 'w') as f:
        f.write('#EXTM3U\n')
        f.write('#EXT-X-STREAM-INF:BANDWIDTH=2000000,RESOLUTION=1280x720\n')
        f.write('playlist.m3u8\n')


def init_browser_hls(live_id: str) -> None:
    hls_dir = get_hls_output_dir(live_id)
    Path(hls_dir).mkdir(parents=True, exist_ok=True)
    _browser_hls[live_id] = {
        'dir': hls_dir,
        'segments': 0,
        'has_init': False,
    }
    _write_browser_playlist(live_id)


def push_browser_segment(live_id: str, data: bytes) -> None:
    if live_id not in _browser_hls:
        init_browser_hls(live_id)

    info = _browser_hls[live_id]
    hls_dir = info['dir']

    logger.info("Browser segment [%s]: received %d bytes (has_init=%s)", live_id, len(data), info['has_init'])

    if not info['has_init']:
        moof_offset = _find_moof_offset(data)
        if moof_offset > 0:
            with open(Path(hls_dir) / 'init.mp4', 'wb') as f:
                f.write(data[:moof_offset])
            seg_data = data[moof_offset:]
            info['has_init'] = True
            logger.info("Browser init [%s]: extracted init (%d bytes) + segment (%d bytes)", live_id, moof_offset, len(seg_data))
        else:
            with open(Path(hls_dir) / 'init.mp4', 'wb') as f:
                f.write(data)
            info['has_init'] = True
            logger.info("Browser init [%s]: saved entire blob as init (%d bytes, no moof found)", live_id, len(data))
            return
    else:
        seg_data = data

    if seg_data:
        seg_num = info['segments']
        with open(Path(hls_dir) / f'seg_{seg_num}.m4s', 'wb') as f:
            f.write(seg_data)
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


def finish_browser_hls(live_id: str) -> None:
    end_browser_playlist(live_id)
    _browser_hls.pop(live_id, None)


def cleanup_hls_files(live_id: str) -> None:
    hls_dir = Path(settings.LIVE_HLS_DIR) / live_id
    if hls_dir.exists():
        import shutil
        shutil.rmtree(hls_dir)
        logger.info("Ficheiros HLS da live %s eliminados", live_id)


# ─── Auto-terminação de lives stale ─────────────────────────────────────

STALE_TIMEOUT_MINUTES = 3


async def auto_terminate_stale_lives(db_session_factory) -> None:
    """Verifica periodicamente lives sem chunks há mais de 3 min e termina-as."""
    cutoff = utcnow() - timedelta(minutes=STALE_TIMEOUT_MINUTES)

    async with db_session_factory() as session:
        result = await session.execute(
            select(LiveStream).where(
                LiveStream.status == "ativa",
                or_(
                    LiveStream.ultimo_chunk_em < cutoff,
                    (LiveStream.ultimo_chunk_em == None) & (LiveStream.iniciado_em < cutoff),
                ),
            )
        )
        stale_lives = result.scalars().all()

        for live in stale_lives:
            live_id_str = str(live.id)
            logger.warning(
                "Auto-terminação: live %s sem chunks desde %s (>%d min)",
                live_id_str, live.ultimo_chunk_em, STALE_TIMEOUT_MINUTES,
            )
            stop_live_transcoder_sync(live_id_str)
            finish_browser_hls(live_id_str)
            await session.delete(live)

        if stale_lives:
            await session.commit()
            logger.info("Auto-terminação: %d live(s) stale terminada(s)", len(stale_lives))

            for live in stale_lives:
                cleanup_hls_files(str(live.id))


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
    logger.info("Auto-terminação de lives stale iniciada (timeout=%d min)", STALE_TIMEOUT_MINUTES)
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
