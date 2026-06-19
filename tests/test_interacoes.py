import pytest


@pytest.mark.asyncio
async def test_avaliar_gosto(client, realizador_token, categoria_drama):
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Para Avaliar", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    curta_id = r.json()["id"]

    r = await client.post(
        f"/api/v1/interacoes/{curta_id}/avaliacao",
        json={"tipo": "gosto"},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["tipo"] == "gosto"
    assert data["curta_id"] == curta_id


@pytest.mark.asyncio
async def test_avaliar_muda_tipo(client, realizador_token, categoria_drama):
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Mudar", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    curta_id = r.json()["id"]

    await client.post(
        f"/api/v1/interacoes/{curta_id}/avaliacao",
        json={"tipo": "gosto"},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    r = await client.post(
        f"/api/v1/interacoes/{curta_id}/avaliacao",
        json={"tipo": "nao_gosto"},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 200
    assert r.json()["tipo"] == "nao_gosto"


@pytest.mark.asyncio
async def test_avaliar_tipo_invalido(client, realizador_token, categoria_drama):
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Invalido", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    curta_id = r.json()["id"]

    r = await client.post(
        f"/api/v1/interacoes/{curta_id}/avaliacao",
        json={"tipo": "super_gosto"},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_obter_avaliacoes_sumario(client, realizador_token, categoria_drama):
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Sumario", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    curta_id = r.json()["id"]

    await client.post(
        f"/api/v1/interacoes/{curta_id}/avaliacao",
        json={"tipo": "gosto"},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    r = await client.get(
        f"/api/v1/interacoes/{curta_id}/avaliacoes",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["total_gostos"] == 1
    assert data["total_nao_gostos"] == 0
    assert data["avaliacao_utilizador"] == "gosto"


@pytest.mark.asyncio
async def test_criar_comentario(client, realizador_token, categoria_drama):
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Comentar", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    curta_id = r.json()["id"]

    r = await client.post(
        f"/api/v1/interacoes/{curta_id}/comentarios",
        json={"conteudo": "Muito bom!"},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 201
    assert r.json()["conteudo"] == "Muito bom!"


@pytest.mark.asyncio
async def test_listar_comentarios(client, realizador_token, categoria_drama):
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Lista Comentarios", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    curta_id = r.json()["id"]

    await client.post(
        f"/api/v1/interacoes/{curta_id}/comentarios",
        json={"conteudo": "Primeiro"},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    r = await client.get(
        f"/api/v1/interacoes/{curta_id}/comentarios",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 200
    assert len(r.json()) == 1


@pytest.mark.asyncio
async def test_eliminar_comentario_proprio(client, realizador_token, categoria_drama):
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Eliminar Comentario", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    curta_id = r.json()["id"]

    r = await client.post(
        f"/api/v1/interacoes/{curta_id}/comentarios",
        json={"conteudo": "Para apagar"},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    comentario_id = r.json()["id"]

    r = await client.delete(
        f"/api/v1/interacoes/{curta_id}/comentarios/{comentario_id}",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 204

    r = await client.get(
        f"/api/v1/interacoes/{curta_id}/comentarios",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert len(r.json()) == 0


@pytest.mark.asyncio
async def test_eliminar_comentario_outro_user_falha(client, db_session, realizador_token, categoria_drama):
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Comentario Alheio", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    curta_id = r.json()["id"]

    r = await client.post(
        f"/api/v1/interacoes/{curta_id}/comentarios",
        json={"conteudo": "Meu comentario"},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    comentario_id = r.json()["id"]

    role = db_session.roles.get("realizador")
    r = await client.post("/api/v1/auth/register", json={
        "nome": "Outro Realizador",
        "email": "outro_realizador@teste.com",
        "senha": "senha123",
        "role_id": str(role.id),
    })
    outro_token = r.json()["access_token"]

    r = await client.delete(
        f"/api/v1/interacoes/{curta_id}/comentarios/{comentario_id}",
        headers={"Authorization": f"Bearer {outro_token}"},
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_adicionar_favorito(client, realizador_token, categoria_drama):
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Favoritar", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    curta_id = r.json()["id"]

    r = await client.post(
        f"/api/v1/interacoes/{curta_id}/favoritos",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 201
    assert r.json()["curta_id"] == curta_id


@pytest.mark.asyncio
async def test_adicionar_favorito_repetido_falha(client, realizador_token, categoria_drama):
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Favorito Duplicado", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    curta_id = r.json()["id"]

    await client.post(
        f"/api/v1/interacoes/{curta_id}/favoritos",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    r = await client.post(
        f"/api/v1/interacoes/{curta_id}/favoritos",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_remover_favorito(client, realizador_token, categoria_drama):
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Desfavoritar", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    curta_id = r.json()["id"]

    await client.post(
        f"/api/v1/interacoes/{curta_id}/favoritos",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    r = await client.delete(
        f"/api/v1/interacoes/{curta_id}/favoritos",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 204


@pytest.mark.asyncio
async def test_listar_favoritos(client, realizador_token, categoria_drama):
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Favorito Lista", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    curta_id = r.json()["id"]

    await client.post(
        f"/api/v1/interacoes/{curta_id}/favoritos",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    r = await client.get(
        "/api/v1/interacoes/favoritos",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 200
    assert len(r.json()) == 1
    assert r.json()[0]["curta_id"] == curta_id
