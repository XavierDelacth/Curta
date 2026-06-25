# app/utils/files.py
import re
import uuid
from pathlib import Path

import aiofiles


ALLOWED_VIDEO_TYPES = {
    "video/mp4",
    "video/mpeg",
    "video/quicktime",
    "video/x-msvideo",
    "video/webm",
    "video/x-matroska",
}

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mpeg", ".mpg", ".mov", ".avi", ".webm", ".mkv"}


async def save_upload_file(upload_file, destination_dir: str) -> str:
    """
    Grava ficheiro recebido via upload em destination_dir.
    Nome único: {uuid4}_{nome_original}
    Cria pasta se não existir.
    Retorna caminho absoluto do ficheiro guardado.
    """
    Path(destination_dir).mkdir(parents=True, exist_ok=True)

    # Sanitizar nome original (apenas letras, números, . - _)
    safe_name = re.sub(r'[^\w.-]', '_', Path(upload_file.filename).name)
    filename = f"{uuid.uuid4()}_{safe_name}"
    dest = Path(destination_dir) / filename

    content = await upload_file.read()

    async with aiofiles.open(dest, "wb") as f:
        await f.write(content)

    return str(dest.resolve())


def build_output_path(base_dir: str, original_path: str, extension: str) -> str:
    """
    Constrói caminho de saída a partir do ficheiro original.

    Ex:
        build_output_path("uploads/compressed", "uploads/originals/abc_video.mp4", ".mp4")
        → "uploads/compressed/abc_video.mp4"

        build_output_path("uploads/curta", "uploads/compressed/abc_video.mp4", ".curta")
        → "uploads/curta/abc_video.curta"
    """
    stem = Path(original_path).stem
    return str(Path(base_dir) / f"{stem}{extension}")


def validate_video_file(filename: str, content_type: str) -> None:
    """
    Valida extensão e content-type do ficheiro.
    Lança ValueError se inválido.
    """
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise ValueError(
            f"Extensão não permitida: {ext}. Permitidas: {ALLOWED_VIDEO_EXTENSIONS}"
        )
    if content_type not in ALLOWED_VIDEO_TYPES:
        # Aceitar também application/octet-stream (alguns clientes enviam assim)
        if content_type != "application/octet-stream":
            raise ValueError(
                f"Tipo de conteúdo não permitido: {content_type}"
            )


def file_size_mb(path: str) -> float:
    """Devolve tamanho do ficheiro em MB."""
    return Path(path).stat().st_size / (1024 * 1024)
