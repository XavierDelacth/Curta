import pytest


@pytest.mark.asyncio
async def test_listar_curtas(client, espectador_token):
    """Testa a listagem de todas as curtas-metragens — deve retornar 200 e uma lista."""
    r = await client.get(
        "/api/v1/curtas/",
        headers={"Authorization": f"Bearer {espectador_token}"},
    )
    assert r.status_code == 200
    assert isinstance(r.json(), list)


@pytest.mark.asyncio
async def test_criar_curta_como_realizador(client, realizador_token, categoria_drama):
    """Testa a criação de uma curta-metragem por um realizador com dados válidos — deve retornar 201 com estado 'rascunho'."""
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "O Regresso", "descricao": "Um filme dramático", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 201
    data = r.json()
    assert data["titulo"] == "O Regresso"
    assert data["status"] == "rascunho"


@pytest.mark.asyncio
async def test_criar_curta_como_espectador_falha(client, espectador_token, categoria_drama):
    """Testa que um espectador não tem permissão para criar curtas-metragens — deve retornar 403."""
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Sem Permissão", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {espectador_token}"},
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_obter_curta_por_id(client, realizador_token, categoria_drama):
    """Testa a obtenção dos detalhes de uma curta-metragem específica pelo seu ID."""
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Curta Detalhes", "descricao": "Detalhes", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    curta_id = r.json()["id"]

    r2 = await client.get(
        f"/api/v1/curtas/{curta_id}",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r2.status_code == 200
    assert r2.json()["id"] == curta_id


@pytest.mark.asyncio
async def test_atualizar_curta_propria(client, realizador_token, categoria_drama):
    """Testa que um realizador pode atualizar os dados da sua própria curta-metragem."""
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Antes", "descricao": "Antes", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    curta_id = r.json()["id"]

    r2 = await client.put(
        f"/api/v1/curtas/{curta_id}",
        json={"titulo": "Depois"},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r2.status_code == 200
    assert r2.json()["titulo"] == "Depois"


@pytest.mark.asyncio
async def test_eliminar_curta_de_outro_realizador_falha(client, db_session, categoria_drama):
    """Testa que um realizador não pode eliminar uma curta-metragem criada por outro realizador (403)."""
    role = db_session.roles.get("realizador")
    r1 = await client.post("/api/v1/auth/register", json={
        "nome": "Realizador A",
        "email": "realizadorA@teste.com",
        "senha": "senha123",
        "role_id": str(role.id),
    })
    token_a = r1.json()["access_token"]

    r2 = await client.post("/api/v1/auth/register", json={
        "nome": "Realizador B",
        "email": "realizadorB@teste.com",
        "senha": "senha123",
        "role_id": str(role.id),
    })
    token_b = r2.json()["access_token"]

    r3 = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Curta do A", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    curta_id = r3.json()["id"]

    r4 = await client.delete(
        f"/api/v1/curtas/{curta_id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert r4.status_code == 403


@pytest.mark.asyncio
async def test_eliminar_curta_propria(client, realizador_token, categoria_drama):
    """Testa que um realizador pode eliminar a sua própria curta-metragem — deve retornar 204 sem conteúdo."""
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Para Eliminar", "descricao": "Eliminar", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    curta_id = r.json()["id"]

    r2 = await client.delete(
        f"/api/v1/curtas/{curta_id}",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r2.status_code == 204
