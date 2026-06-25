"""
r2_service.py — Cliente boto3 para Cloudflare R2.
Funções base: upload, delete e URL pública.
"""
import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import settings

_r2_client = None


def get_r2_client():
    """Retorna o cliente boto3 singleton para R2."""
    global _r2_client
    if _r2_client is None:
        _r2_client = boto3.client(
            "s3",
            endpoint_url=settings.R2_ENDPOINT,
            aws_access_key_id=settings.R2_ACCESS_KEY_ID,
            aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY,
            region_name=settings.R2_REGION,
        )
    return _r2_client


def upload_to_r2(
    local_path: str,
    bucket: str,
    key: str,
    content_type: str | None = None,
) -> str:
    """
    Faz upload de um ficheiro local para R2.

    Args:
        local_path: Caminho absoluto do ficheiro local.
        bucket: Nome do bucket R2 (ex: "curta-media").
        key: Caminho dentro do bucket (ex: "thumbnails/abc123.jpg").
        content_type: MIME type do ficheiro (opcional).

    Returns:
        URL pública do objecto em R2.

    Raises:
        RuntimeError: Se o upload falhar.
    """
    client = get_r2_client()
    extra_args = {}
    if content_type:
        extra_args["ContentType"] = content_type
    try:
        client.upload_file(local_path, bucket, key, ExtraArgs=extra_args)
    except (BotoCoreError, ClientError) as e:
        raise RuntimeError(f"Falha ao fazer upload para R2 [{bucket}/{key}]: {e}") from e
    return f"{settings.R2_PUBLIC_URL}/{key}"


def delete_from_r2(bucket: str, key: str) -> None:
    """
    Apaga um objecto do R2.

    Args:
        bucket: Nome do bucket R2.
        key: Chave do objecto a apagar.
    """
    client = get_r2_client()
    try:
        client.delete_object(Bucket=bucket, Key=key)
    except (BotoCoreError, ClientError) as e:
        print(f"[R2] Aviso: falha ao apagar {bucket}/{key}: {e}")


def get_r2_public_url(key: str) -> str:
    """
    Devolve a URL pública de um objecto R2 sem verificar se existe.

    Args:
        key: Chave do objecto (ex: "thumbnails/abc123.jpg").
    """
    return f"{settings.R2_PUBLIC_URL}/{key}"
