import pytest


@pytest.mark.asyncio
async def test_listar_utilizadores(client, admin_token):
    r = await client.get(
        "/api/v1/admin/utilizadores",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 200
    data = r.json()
    assert len(data) >= 1
    assert any(u["email"] == "admin@teste.com" for u in data)


@pytest.mark.asyncio
async def test_listar_utilizadores_sem_admin_falha(client, espectador_token):
    r = await client.get(
        "/api/v1/admin/utilizadores",
        headers={"Authorization": f"Bearer {espectador_token}"},
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_bloquear_utilizador(client, admin_token, db_session):
    role = db_session.roles.get("espectador")
    r = await client.post("/api/v1/auth/register", json={
        "nome": "Para Bloquear", "email": "bloquear@teste.com",
        "senha": "senha123", "role_id": str(role.id),
    })
    user_id = r.json()["access_token"]

    r = await client.get(
        "/api/v1/admin/utilizadores",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    user = next(u for u in r.json() if u["email"] == "bloquear@teste.com")

    r = await client.put(
        f"/api/v1/admin/utilizadores/{user['id']}/bloquear",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "bloqueado"


@pytest.mark.asyncio
async def test_bloquear_utilizador_ja_bloqueado_falha(client, admin_token, db_session):
    role = db_session.roles.get("espectador")
    r = await client.post("/api/v1/auth/register", json={
        "nome": "Ja Bloqueado", "email": "jabloqueado@teste.com",
        "senha": "senha123", "role_id": str(role.id),
    })
    r = await client.get(
        "/api/v1/admin/utilizadores",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    user = next(u for u in r.json() if u["email"] == "jabloqueado@teste.com")

    await client.put(
        f"/api/v1/admin/utilizadores/{user['id']}/bloquear",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    r = await client.put(
        f"/api/v1/admin/utilizadores/{user['id']}/bloquear",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_desbloquear_utilizador(client, admin_token, db_session):
    role = db_session.roles.get("espectador")
    r = await client.post("/api/v1/auth/register", json={
        "nome": "Para Desbloquear", "email": "desbloquear@teste.com",
        "senha": "senha123", "role_id": str(role.id),
    })
    r = await client.get(
        "/api/v1/admin/utilizadores",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    user = next(u for u in r.json() if u["email"] == "desbloquear@teste.com")

    await client.put(
        f"/api/v1/admin/utilizadores/{user['id']}/bloquear",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    r = await client.put(
        f"/api/v1/admin/utilizadores/{user['id']}/desbloquear",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "ativo"


@pytest.mark.asyncio
async def test_desbloquear_utilizador_ja_ativo_falha(client, admin_token, db_session):
    role = db_session.roles.get("espectador")
    r = await client.post("/api/v1/auth/register", json={
        "nome": "Ja Ativo", "email": "jaativo@teste.com",
        "senha": "senha123", "role_id": str(role.id),
    })
    r = await client.get(
        "/api/v1/admin/utilizadores",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    user = next(u for u in r.json() if u["email"] == "jaativo@teste.com")

    r = await client.put(
        f"/api/v1/admin/utilizadores/{user['id']}/desbloquear",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_bloquear_utilizador_inexistente_falha(client, admin_token):
    r = await client.put(
        "/api/v1/admin/utilizadores/00000000-0000-0000-0000-000000000000/bloquear",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_listar_papeis(client, admin_token):
    r = await client.get(
        "/api/v1/admin/papeis",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 200
    nomes = [p["nome"] for p in r.json()]
    assert "espectador" in nomes
    assert "realizador" in nomes
    assert "admin" in nomes


@pytest.mark.asyncio
async def test_criar_papel(client, admin_token):
    r = await client.post(
        "/api/v1/admin/papeis",
        json={"nome": "moderador", "descricao": "Moderador do sistema"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 201
    assert r.json()["nome"] == "moderador"


@pytest.mark.asyncio
async def test_criar_papel_duplicado_falha(client, admin_token):
    r = await client.post(
        "/api/v1/admin/papeis",
        json={"nome": "espectador"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_listar_permissoes(client, admin_token):
    r = await client.get(
        "/api/v1/admin/permissoes",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_criar_permissao(client, admin_token):
    r = await client.post(
        "/api/v1/admin/permissoes",
        json={"recurso": "curtas", "acao": "criar"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 201
    assert r.json()["recurso"] == "curtas"
    assert r.json()["acao"] == "criar"


@pytest.mark.asyncio
async def test_criar_permissao_duplicada_falha(client, admin_token):
    await client.post(
        "/api/v1/admin/permissoes",
        json={"recurso": "curtas", "acao": "criar"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    r = await client.post(
        "/api/v1/admin/permissoes",
        json={"recurso": "curtas", "acao": "criar"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_listar_permissoes_do_papel(client, admin_token, db_session):
    role = db_session.roles.get("espectador")

    r = await client.get(
        f"/api/v1/admin/papeis/{role.id}/permissoes",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_atribuir_permissoes_ao_papel(client, admin_token, db_session):
    role = db_session.roles.get("espectador")

    r = await client.post(
        "/api/v1/admin/permissoes",
        json={"recurso": "curtas", "acao": "ver"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    perm_id = r.json()["id"]

    r = await client.put(
        f"/api/v1/admin/papeis/{role.id}/permissoes",
        json={"permission_ids": [perm_id]},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 200
    assert len(r.json()) == 1
    assert r.json()[0]["recurso"] == "curtas"


@pytest.mark.asyncio
async def test_listar_logs(client, admin_token):
    r = await client.get(
        "/api/v1/admin/logs",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_dashboard(client, admin_token):
    r = await client.get(
        "/api/v1/admin/dashboard",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 200
    data = r.json()
    assert "total_utilizadores" in data
    assert "total_curtas" in data
    assert "total_visualizacoes" in data
    assert data["total_utilizadores"] >= 1
