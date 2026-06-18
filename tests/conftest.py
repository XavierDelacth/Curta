import uuid
from datetime import datetime, timezone

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"

_test_engine = None
_test_session_factory = None


def get_test_engine():
    """Cria e retorna uma instância única do motor de base de dados SQLite em memória para testes."""
    global _test_engine
    if _test_engine is None:
        _test_engine = create_async_engine(
            TEST_DB_URL,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    return _test_engine


async def _seed_roles(session):
    """Insere na base de dados os papéis predefinidos: espectador, realizador e admin."""
    from app.models import Role
    result = await session.execute(select(Role))
    if result.first():
        return
    roles_data = {
        "espectador": Role(id=uuid.uuid4(), nome="espectador", descricao="Utilizador comum que pode ver e pesquisar curtas"),
        "realizador": Role(id=uuid.uuid4(), nome="realizador", descricao="Pode criar, enviar e gerir as suas próprias curtas"),
        "admin": Role(id=uuid.uuid4(), nome="admin", descricao="Acesso total ao sistema"),
    }
    for role in roles_data.values():
        session.add(role)
    await session.flush()
    return roles_data


async def _seed_categorias(session):
    """Insere na base de dados a categoria predefinida 'Drama'."""
    from app.models import Categoria
    result = await session.execute(select(Categoria))
    if result.first():
        return
    cat = Categoria(id=uuid.uuid4(), nome="Drama", descricao="Drama", criado_em=datetime.now(timezone.utc))
    session.add(cat)
    await session.flush()
    return {"drama": cat}


@pytest_asyncio.fixture(scope="session", autouse=True)
async def setup_test_db():
    """Fixture (sessão) que configura a base de dados em memória, criando todas as tabelas."""
    engine = get_test_engine()
    import app.models  # noqa: F401
    from app.db.database import Base
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(setup_test_db):
    """Fixture que fornece uma sessão de base de dados com dados iniciais (papéis e categorias) para cada teste."""
    engine = get_test_engine()
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as session:
        roles = await _seed_roles(session)
        cats = await _seed_categorias(session)
        session.roles = roles or {}
        session.categorias = cats or {}
        yield session
        await session.rollback()


@pytest_asyncio.fixture
async def client(db_session):
    """Fixture que fornece um cliente HTTP assíncrono para testar os endpoints da API."""
    async def override_get_db():
        yield db_session

    from main import app
    from app.db.database import get_db
    app.dependency_overrides[get_db] = override_get_db

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c

    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def espectador_token(client, db_session):
    """Fixture que regista um utilizador com o papel de espectador e retorna o seu token de acesso."""
    role = db_session.roles.get("espectador")
    r = await client.post("/api/v1/auth/register", json={
        "nome": "João Espectador",
        "email": "espectador@teste.com",
        "senha": "senha123",
        "role_id": str(role.id),
    })
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest_asyncio.fixture
async def realizador_token(client, db_session):
    """Fixture que regista um utilizador com o papel de realizador e retorna o seu token de acesso."""
    role = db_session.roles.get("realizador")
    r = await client.post("/api/v1/auth/register", json={
        "nome": "Ana Realizadora",
        "email": "realizadora@teste.com",
        "senha": "senha123",
        "role_id": str(role.id),
    })
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest_asyncio.fixture
async def admin_token(client, db_session):
    """Fixture que regista um utilizador com o papel de administrador e retorna o seu token de acesso."""
    role = db_session.roles.get("admin")
    r = await client.post("/api/v1/auth/register", json={
        "nome": "Admin",
        "email": "admin@teste.com",
        "senha": "senha123",
        "role_id": str(role.id),
    })
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest_asyncio.fixture
async def categoria_drama(db_session):
    """Fixture que retorna a categoria 'Drama' pré-criada na base de dados."""
    return db_session.categorias.get("drama")
