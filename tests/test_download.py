import os
import tempfile
import uuid

import pytest
from sqlalchemy import select

from app.models import Download


async def _criar_curta_api(client, token, categoria_drama) -> tuple:
    """Cria uma curta-metragem via API HTTP."""
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Download Teste", "descricao": "Teste download", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 201, r.text
    data = r.json()
    return data["id"]


# ─── Iniciar Download ───────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_iniciar_download(client, realizador_token, categoria_drama):
    curta_id = await _criar_curta_api(client, realizador_token, categoria_drama)
    r = await client.post(
        f"/api/v1/download/{curta_id}",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 201, f"Resposta: {r.status_code} - {r.text}"
    data = r.json()
    assert data["curta_id"] == curta_id
    assert "descarregado_em" in data


@pytest.mark.asyncio
async def test_iniciar_download_curta_inexistente(client, realizador_token):
    r = await client.post(
        f"/api/v1/download/{uuid.uuid4()}",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 404


# ─── Listar Downloads (RF38) ────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_listar_downloads(client, realizador_token, categoria_drama):
    curta_id = await _criar_curta_api(client, realizador_token, categoria_drama)
    await client.post(
        f"/api/v1/download/{curta_id}",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    r = await client.get(
        "/api/v1/download/",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 200
    data = r.json()
    assert len(data) >= 1
    assert any(d["curta_id"] == curta_id for d in data)


@pytest.mark.asyncio
async def test_listar_downloads_so_nao_eliminados(client, realizador_token, categoria_drama):
    curta_id = await _criar_curta_api(client, realizador_token, categoria_drama)
    await client.post(
        f"/api/v1/download/{curta_id}",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    await client.delete(
        f"/api/v1/download/{curta_id}",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    r = await client.get(
        "/api/v1/download/",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 200
    assert not any(d["curta_id"] == curta_id for d in r.json())


# ─── Remover Download (RF39) ────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_remover_download(client, realizador_token, db_session, categoria_drama):
    curta_id = await _criar_curta_api(client, realizador_token, categoria_drama)
    await client.post(
        f"/api/v1/download/{curta_id}",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    r = await client.delete(
        f"/api/v1/download/{curta_id}",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 204

    r = await client.get(
        f"/api/v1/users/me",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    user_id = uuid.UUID(r.json()["id"])
    result = await db_session.execute(
        select(Download).where(
            Download.utilizador_id == user_id,
            Download.curta_id == uuid.UUID(curta_id),
        )
    )
    download_db = result.scalar_one()
    assert download_db.eliminado_em is not None


@pytest.mark.asyncio
async def test_remover_download_inexistente(client, realizador_token):
    r = await client.delete(
        f"/api/v1/download/{uuid.uuid4()}",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 404
