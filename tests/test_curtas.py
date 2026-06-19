import uuid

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


# ─── Filtros e Pesquisa (RF31, RF33, RF34, RF35) ─────────────────────────


@pytest.mark.asyncio
async def test_listar_curtas_filtro_titulo(client, realizador_token, categoria_drama):
    await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Alfa", "descricao": "Primeira", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Beta", "descricao": "Segunda", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )

    r = await client.get(
        "/api/v1/curtas/?titulo=Alfa",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 200
    data = r.json()
    assert len(data) == 1
    assert data[0]["titulo"] == "Alfa"


@pytest.mark.asyncio
async def test_listar_curtas_filtro_titulo_parcial(client, realizador_token, categoria_drama):
    await client.post(
        "/api/v1/curtas/",
        json={"titulo": "A Grande Aventura", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Pequena História", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )

    r = await client.get(
        "/api/v1/curtas/?titulo=Grande",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 200
    assert len(r.json()) == 1
    assert r.json()[0]["titulo"] == "A Grande Aventura"


@pytest.mark.asyncio
async def test_listar_curtas_filtro_tag(client, realizador_token, categoria_drama, db_session):
    from app.models import Tag, CurtaTag
    tag_acao = Tag(id=uuid.uuid4(), nome="ação")
    tag_comedia = Tag(id=uuid.uuid4(), nome="comédia")
    db_session.add_all([tag_acao, tag_comedia])
    await db_session.flush()

    r1 = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Filme de Ação", "descricao": "Teste", "categoria_id": str(categoria_drama.id), "tags": [str(tag_acao.id)]},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    r2 = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Filme de Comédia", "descricao": "Teste", "categoria_id": str(categoria_drama.id), "tags": [str(tag_comedia.id)]},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r1.status_code == 201
    assert r2.status_code == 201

    r = await client.get(
        "/api/v1/curtas/?tag=comédia",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 200
    data = r.json()
    assert len(data) == 1
    assert data[0]["titulo"] == "Filme de Comédia"


@pytest.mark.asyncio
async def test_listar_curtas_filtro_data(client, realizador_token, categoria_drama, db_session):
    from datetime import datetime, timezone

    r1 = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Curta Antiga", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    r2 = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Curta Recente", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    curta_antiga = r1.json()
    curta_recente = r2.json()

    from app.models import CurtaMetragem
    from sqlalchemy import select
    result = await db_session.execute(select(CurtaMetragem).where(CurtaMetragem.id == uuid.UUID(curta_antiga["id"])))
    c1 = result.scalar_one()
    c1.publicado_em = datetime(2023, 1, 1)

    result = await db_session.execute(select(CurtaMetragem).where(CurtaMetragem.id == uuid.UUID(curta_recente["id"])))
    c2 = result.scalar_one()
    c2.publicado_em = datetime(2024, 6, 15)
    await db_session.flush()

    r = await client.get(
        "/api/v1/curtas/?data_inicio=2024-01-01&data_fim=2024-12-31",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 200
    data = r.json()
    assert len(data) == 1
    assert data[0]["titulo"] == "Curta Recente"


@pytest.mark.asyncio
async def test_listar_curtas_ordenar_popularidade(client, realizador_token, categoria_drama, db_session):
    r1 = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Popular", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    r2 = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Menos Popular", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )

    from app.models import CurtaMetragem
    from sqlalchemy import select
    result = await db_session.execute(select(CurtaMetragem).where(CurtaMetragem.id == uuid.UUID(r1.json()["id"])))
    c1 = result.scalar_one()
    c1.visualizacoes = 100

    result = await db_session.execute(select(CurtaMetragem).where(CurtaMetragem.id == uuid.UUID(r2.json()["id"])))
    c2 = result.scalar_one()
    c2.visualizacoes = 10
    await db_session.flush()

    r = await client.get(
        "/api/v1/curtas/?ordenar=popularidade",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data[0]["titulo"] == "Popular"
    assert data[0]["visualizacoes"] >= data[1]["visualizacoes"]


@pytest.mark.asyncio
async def test_listar_curtas_ordenar_titulo(client, realizador_token, categoria_drama):
    await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Zebra", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Alfa", "descricao": "Teste", "categoria_id": str(categoria_drama.id)},
        headers={"Authorization": f"Bearer {realizador_token}"},
    )

    r = await client.get(
        "/api/v1/curtas/?ordenar=titulo",
        headers={"Authorization": f"Bearer {realizador_token}"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data[0]["titulo"] == "Alfa"
    assert data[-1]["titulo"] == "Zebra"
