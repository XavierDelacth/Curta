import os
import tempfile
import uuid

import pytest
from sqlalchemy import select

from app.models import Categoria, CurtaMetragem


async def _criar_curta_com_video(db_session, realizador_token, client) -> tuple:
    """Cria uma curta-metragem na base de dados com um ficheiro de vídeo temporário e retorna a curta e o caminho do vídeo."""
    r = await client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    autor_id = uuid.UUID(r.json()["id"])

    result = await db_session.execute(select(Categoria))
    categoria = result.scalars().first()
    categoria_id = categoria.id if categoria else uuid.uuid4()

    video_file = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
    video_file.write(os.urandom(10 * 1024))
    video_file.close()

    curta = CurtaMetragem(
        id=uuid.uuid4(),
        titulo="Curta Streaming Teste",
        descricao="Streaming test",
        categoria_id=categoria_id,
        status="publicado",
        autor_id=autor_id,
        video_path=video_file.name,
        visualizacoes=0,
    )
    db_session.add(curta)
    await db_session.flush()

    return curta, video_file.name


@pytest.mark.asyncio
async def test_stream_sem_range_retorna_200(client, realizador_token, db_session):
    """Testa que o streaming sem cabeçalho Range retorna o vídeo completo com código 200."""
    curta, video_path = await _criar_curta_com_video(db_session, realizador_token, client)
    try:
        r = await client.get(
            f"/api/v1/streaming/{curta.id}/stream",
            headers={"Authorization": f"Bearer {realizador_token}"},
        )
        assert r.status_code == 200
    finally:
        os.unlink(video_path)


@pytest.mark.asyncio
async def test_stream_com_range_retorna_206(client, realizador_token, db_session):
    """Testa que o streaming com cabeçalho Range devolve apenas o segmento solicitado com código 206 (conteúdo parcial)."""
    curta, video_path = await _criar_curta_com_video(db_session, realizador_token, client)
    try:
        r = await client.get(
            f"/api/v1/streaming/{curta.id}/stream",
            headers={
                "Authorization": f"Bearer {realizador_token}",
                "Range": "bytes=0-1023",
            },
        )
        assert r.status_code == 206
    finally:
        os.unlink(video_path)


@pytest.mark.asyncio
async def test_stream_content_range_header(client, realizador_token, db_session):
    """Verifica que o cabeçalho Content-Range é enviado corretamente nas respostas de conteúdo parcial (206)."""
    curta, video_path = await _criar_curta_com_video(db_session, realizador_token, client)
    file_size = os.path.getsize(video_path)
    try:
        r = await client.get(
            f"/api/v1/streaming/{curta.id}/stream",
            headers={
                "Authorization": f"Bearer {realizador_token}",
                "Range": "bytes=0-1023",
            },
        )
        assert r.status_code == 206
        assert "content-range" in r.headers
        assert r.headers["content-range"] == f"bytes 0-1023/{file_size}"
    finally:
        os.unlink(video_path)


@pytest.mark.asyncio
async def test_stream_chunk_size_correcto(client, realizador_token, db_session):
    """Verifica que o tamanho dos dados devolvidos no streaming parcial corresponde exatamente ao intervalo solicitado."""
    curta, video_path = await _criar_curta_com_video(db_session, realizador_token, client)
    try:
        r = await client.get(
            f"/api/v1/streaming/{curta.id}/stream",
            headers={
                "Authorization": f"Bearer {realizador_token}",
                "Range": "bytes=0-1023",
            },
        )
        assert r.status_code == 206
        assert len(r.content) == 1024
    finally:
        os.unlink(video_path)


@pytest.mark.asyncio
async def test_stream_range_fora_limites_retorna_416(client, realizador_token, db_session):
    """Testa que um intervalo (Range) fora dos limites do ficheiro retorna erro 416 (intervalo não satisfazível)."""
    curta, video_path = await _criar_curta_com_video(db_session, realizador_token, client)
    try:
        r = await client.get(
            f"/api/v1/streaming/{curta.id}/stream",
            headers={
                "Authorization": f"Bearer {realizador_token}",
                "Range": "bytes=999999999-1000000000",
            },
        )
        assert r.status_code == 416
    finally:
        os.unlink(video_path)


@pytest.mark.asyncio
async def test_stream_curta_inexistente(client, realizador_token):
    """Testa que o streaming de uma curta-metragem que não existe retorna erro 404 (não encontrado)."""
    r = await client.get(
        f"/api/v1/streaming/{uuid.uuid4()}/stream",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 404
