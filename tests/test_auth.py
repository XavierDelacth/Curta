import pytest


@pytest.mark.asyncio
async def test_registo_valido(client, db_session):
    """Testa o registo de um novo utilizador com dados válidos — deve retornar 200 com tokens de acesso e de atualização."""
    role = db_session.roles.get("realizador")
    r = await client.post("/api/v1/auth/register", json={
        "nome": "Maria Silva",
        "email": "maria@teste.com",
        "senha": "senha123",
        "role_id": str(role.id),
    })
    assert r.status_code == 200
    data = r.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["token_type"] == "bearer"


@pytest.mark.asyncio
async def test_registo_email_duplicado(client, db_session):
    """Testa que o registo com um email já existente retorna erro 409 (conflito)."""
    role = db_session.roles.get("espectador")
    payload = {
        "nome": "Pedro",
        "email": "duplicado@teste.com",
        "senha": "senha123",
        "role_id": str(role.id),
    }
    await client.post("/api/v1/auth/register", json=payload)
    r = await client.post("/api/v1/auth/register", json=payload)
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_registo_senha_curta(client, db_session):
    """Testa que o registo com uma palavra-passe demasiado curta retorna erro 422 (entidade não processável)."""
    role = db_session.roles.get("espectador")
    r = await client.post("/api/v1/auth/register", json={
        "nome": "Teste",
        "email": "curta@teste.com",
        "senha": "abc",
        "role_id": str(role.id),
    })
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_login_correto(client, db_session):
    """Testa o início de sessão com credenciais corretas — deve retornar 200 com tokens de acesso e de atualização."""
    role = db_session.roles.get("espectador")
    email = "login_correto@teste.com"
    await client.post("/api/v1/auth/register", json={
        "nome": "User Login",
        "email": email,
        "senha": "senha123",
        "role_id": str(role.id),
    })
    r = await client.post("/api/v1/auth/login", json={
        "email": email,
        "senha": "senha123",
    })
    assert r.status_code == 200
    data = r.json()
    assert "access_token" in data
    assert "refresh_token" in data


@pytest.mark.asyncio
async def test_login_senha_errada(client, db_session):
    """Testa que o início de sessão com palavra-passe incorreta retorna erro 401 (não autorizado)."""
    role = db_session.roles.get("espectador")
    email = "login_errado@teste.com"
    await client.post("/api/v1/auth/register", json={
        "nome": "User Errado",
        "email": email,
        "senha": "senha123",
        "role_id": str(role.id),
    })
    r = await client.post("/api/v1/auth/login", json={
        "email": email,
        "senha": "senhaERRADA",
    })
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_get_me_sem_token(client):
    """Testa que o acesso ao perfil sem token de autenticação é negado (401 ou 403)."""
    r = await client.get("/api/v1/users/me")
    assert r.status_code in (401, 403)


@pytest.mark.asyncio
async def test_get_me_com_token(client, espectador_token):
    """Testa a obtenção do perfil do utilizador autenticado com um token de acesso válido."""
    r = await client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {espectador_token}"},
    )
    assert r.status_code == 200
    data = r.json()
    assert "email" in data
    assert "status" in data
    assert "role_id" in data


@pytest.mark.asyncio
async def test_espectador_nao_pode_criar_curta(client, espectador_token):
    """Testa que um utilizador com o papel de espectador não tem permissão para criar curtas-metragens (403)."""
    r = await client.post(
        "/api/v1/curtas/",
        json={"titulo": "Teste", "descricao": "Teste", "categoria_id": "00000000-0000-0000-0000-000000000000"},
        headers={"Authorization": f"Bearer {espectador_token}"},
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_refresh_token(client, db_session):
    """Testa a renovação do token de acesso utilizando o token de atualização (refresh token)."""
    role = db_session.roles.get("espectador")
    r = await client.post("/api/v1/auth/register", json={
        "nome": "Refresh User",
        "email": "refresh@teste.com",
        "senha": "senha123",
        "role_id": str(role.id),
    })
    refresh_token = r.json()["refresh_token"]

    r2 = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert r2.status_code == 200
    assert "access_token" in r2.json()
