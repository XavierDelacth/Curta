"""
r2_media.py — Funções de upload específicas para cada tipo de média do CurtaStream.
Usa r2_service como base.
"""
from pathlib import Path

from app.core.config import settings
from app.services.r2_service import upload_to_r2


def upload_capa_importada(local_path: str, curta_id: str) -> str:
    """
    Faz upload de uma capa importada pelo utilizador para R2.

    Args:
        local_path: Caminho local do ficheiro de imagem.
        curta_id: ID da curta-metragem.

    Returns:
        URL pública da capa em R2.
    """
    key = f"capas/{curta_id}.jpg"
    return upload_to_r2(
        local_path=local_path,
        bucket=settings.R2_BUCKET_THUMBNAILS,
        key=key,
        content_type="image/jpeg",
    )


def upload_thumbnail(local_path: str, curta_id: str) -> str:
    """
    Faz upload de uma thumbnail para R2.

    Args:
        local_path: Caminho local do ficheiro .jpg.
        curta_id: ID da curta-metragem (usado como nome do ficheiro em R2).

    Returns:
        URL pública da thumbnail em R2.
        Ex: https://pub-xxx.r2.dev/thumbnails/abc123.jpg
    """
    key = f"thumbnails/{curta_id}.jpg"
    return upload_to_r2(
        local_path=local_path,
        bucket=settings.R2_BUCKET_THUMBNAILS,
        key=key,
        content_type="image/jpeg",
    )


def upload_video(local_path: str, curta_id: str, filename: str) -> str:
    """
    Faz upload do vídeo comprimido (.mp4) para R2.

    Args:
        local_path: Caminho local do .mp4 comprimido.
        curta_id: ID da curta-metragem.
        filename: Nome do ficheiro (ex: "abc123_compressed.mp4").

    Returns:
        URL pública do vídeo em R2.
        Ex: https://pub-xxx.r2.dev/videos/abc123/abc123_compressed.mp4
    """
    key = f"videos/{curta_id}/{filename}"
    return upload_to_r2(
        local_path=local_path,
        bucket=settings.R2_BUCKET_VIDEOS,
        key=key,
        content_type="video/mp4",
    )


def upload_curta(local_path: str, curta_id: str, filename: str) -> str:
    """
    Faz upload do ficheiro encriptado .curta para R2.

    Args:
        local_path: Caminho local do ficheiro .curta.
        curta_id: ID da curta-metragem.
        filename: Nome do ficheiro .curta.

    Returns:
        URL pública do .curta em R2.
        Ex: https://pub-xxx.r2.dev/curta/abc123/abc123.curta
    """
    key = f"curta/{curta_id}/{filename}"
    return upload_to_r2(
        local_path=local_path,
        bucket=settings.R2_BUCKET_VIDEOS,
        key=key,
        content_type="application/octet-stream",
    )


def upload_hls_segment(local_path: str, curta_id: str, variant: str | None = None) -> str:
    """
    Faz upload de um ficheiro HLS (manifest .m3u8 ou segmento .ts) para R2.

    Args:
        local_path: Caminho local do ficheiro.
        curta_id: ID da curta-metragem.
        variant: Nome da variante (ex: "480p", "720p", "1080p"). None para master.

    Returns:
        URL pública do ficheiro HLS em R2.
    """
    filename = Path(local_path).name
    if variant:
        key = f"hls/{curta_id}/{variant}/{filename}"
    else:
        key = f"hls/{curta_id}/{filename}"

    content_type = (
        "application/vnd.apple.mpegurl" if filename.endswith(".m3u8") else "video/mp2t"
    )
    return upload_to_r2(
        local_path=local_path,
        bucket=settings.R2_BUCKET_VIDEOS,
        key=key,
        content_type=content_type,
    )


def upload_hls_directory(local_hls_dir: str, curta_id: str) -> str:
    """
    Faz upload de toda a pasta HLS para R2, mantendo a estrutura de directorias.

    Args:
        local_hls_dir: Caminho local da pasta HLS (ex: /tmp/hls/abc123/).
        curta_id: ID da curta-metragem.

    Returns:
        URL pública do master.m3u8 em R2.
        Ex: https://pub-xxx.r2.dev/hls/abc123/master.m3u8
    """
    base_path = Path(local_hls_dir)
    for file_path in sorted(base_path.rglob("*")):
        if not file_path.is_file():
            continue
        rel = file_path.relative_to(base_path)
        variant = rel.parent.name if rel.parent.name else None
        upload_hls_segment(str(file_path), curta_id, variant)

    return f"{settings.R2_PUBLIC_URL}/hls/{curta_id}/master.m3u8"
