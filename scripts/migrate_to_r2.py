"""
migrate_to_r2.py

Script único de migração de ficheiros locais para Cloudflare R2.
Actualiza capa_path, video_path, curta_path e streaming_variantes na BD.

Uso:
    python scripts/migrate_to_r2.py

Pré-requisitos:
    - USE_R2=true no .env
    - boto3 instalado
    - Bucket curta-media acessível com as credenciais actuais
"""
import asyncio
import sys
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.db.database import get_session_factory
from app.models.curta import CurtaMetragem
from app.services.r2_media import (
    upload_curta,
    upload_hls_directory,
    upload_thumbnail,
    upload_video,
)


async def migrar_curta(session, curta: CurtaMetragem) -> None:
    curta_id = curta.id
    titulo = curta.titulo
    print(f"\n[{curta_id}] A migrar: {titulo}")

    # ── Thumbnail ──────────────────────────────────────────────────────────
    if curta.capa_path and not curta.capa_path.startswith("http"):
        if Path(curta.capa_path).exists():
            url = upload_thumbnail(curta.capa_path, str(curta_id))
            curta.capa_path = url
            print(f"  thumbnail -> {url}")
        else:
            print(f"  thumbnail nao encontrada: {curta.capa_path}")

    # ── Vídeo comprimido ───────────────────────────────────────────────────
    if curta.video_path and not curta.video_path.startswith("http"):
        if Path(curta.video_path).exists():
            filename = Path(curta.video_path).name
            url = upload_video(curta.video_path, str(curta_id), filename)
            curta.video_path = url
            print(f"  video -> {url}")
        else:
            print(f"  video nao encontrado: {curta.video_path}")

    # ── Ficheiro .curta ────────────────────────────────────────────────────
    if curta.curta_path and not curta.curta_path.startswith("http"):
        if Path(curta.curta_path).exists():
            filename = Path(curta.curta_path).name
            url = upload_curta(curta.curta_path, str(curta_id), filename)
            curta.curta_path = url
            print(f"  .curta -> {url}")
        else:
            print(f"  .curta nao encontrado: {curta.curta_path}")

    # ── HLS ───────────────────────────────────────────────────────────────
    hls_dir = Path(settings.COMPRESSED_DIR).parent / "hls" / str(curta_id)
    if hls_dir.exists():
        master_url = upload_hls_directory(str(hls_dir), str(curta_id))
        print(f"  HLS master -> {master_url}")
        # streaming_variantes já foi carregado com selectinload
        for variante in curta.streaming_variantes:
            res = variante.resolucao
            variante.path_manifest = (
                f"{settings.R2_PUBLIC_URL}/hls/{curta_id}/{res}/playlist.m3u8"
            )
            print(f"    variante {res} -> {variante.path_manifest}")
    else:
        print("  - pasta HLS nao existe, a saltar")

    await session.flush()


async def main() -> None:
    print("=" * 60)
    print("CurtaStream — Migracao para Cloudflare R2")
    print("=" * 60)

    if not settings.USE_R2:
        print("ERRO: USE_R2=false no .env. A abortar.")
        return

    session_factory = get_session_factory()

    # Usar sessão diferente para cada curta para evitar estado corrompido
    resultado = None
    async with session_factory() as session:
        q = await session.execute(
            select(CurtaMetragem).options(selectinload(CurtaMetragem.streaming_variantes))
        )
        curtas = q.scalars().all()

    print(f"\nTotal de curtas a migrar: {len(curtas)}")

    sucesso = 0
    erro = 0
    for curta in curtas:
        async with session_factory() as session:
            try:
                # Recarregar com eager loading
                q = await session.execute(
                    select(CurtaMetragem)
                    .where(CurtaMetragem.id == curta.id)
                    .options(selectinload(CurtaMetragem.streaming_variantes))
                )
                c = q.scalar_one_or_none()
                if not c:
                    print(f"\n[{curta.id}] Curta nao encontrada, a saltar")
                    erro += 1
                    continue

                await migrar_curta(session, c)
                await session.commit()
                sucesso += 1
            except Exception as e:
                print(f"  ERRO em [{curta.id}]: {e}")
                try:
                    await session.rollback()
                except Exception:
                    pass
                erro += 1

    print(f"\n{'=' * 60}")
    print(f"Migracao concluida: {sucesso} OK, {erro} com erro")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
