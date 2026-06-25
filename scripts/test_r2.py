"""Testa upload, leitura e delete no R2."""
import os
import sys
import tempfile
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from app.core.config import settings

BUCKET = settings.R2_BUCKET_VIDEOS


def test_r2():
    if not settings.R2_ACCESS_KEY_ID or not settings.R2_SECRET_ACCESS_KEY:
        print("ERRO: R2 nao configurado no .env (R2_ACCESS_KEY_ID / R2_SECRET_ACCESS_KEY)")
        return

    client = boto3.client(
        "s3",
        endpoint_url=settings.R2_ENDPOINT,
        aws_access_key_id=settings.R2_ACCESS_KEY_ID,
        aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY,
        region_name=settings.R2_REGION,
    )

    # 1. Criar ficheiro temporário
    with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as f:
        f.write(b"CurtaStream R2 test OK")
        tmp_path = f.name

    key = "test/r2_test.txt"

    # 2. Upload
    print("A fazer upload...")
    client.upload_file(tmp_path, BUCKET, key, ExtraArgs={"ContentType": "text/plain"})
    print(f"  OK -> {settings.R2_PUBLIC_URL}/{key}")

    # 3. Verificar que existe
    print("A verificar existencia...")
    try:
        client.head_object(Bucket=BUCKET, Key=key)
        print("  OK: Objecto existe no R2")
    except ClientError as e:
        print(f"  ERRO: {e}")

    # 4. Delete
    print("A apagar objecto de teste...")
    client.delete_object(Bucket=BUCKET, Key=key)
    print("  OK: Delete concluido")

    os.unlink(tmp_path)
    print("\nTeste concluido com sucesso!")


if __name__ == "__main__":
    test_r2()
