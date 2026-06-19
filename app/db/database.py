# app/db/database.py
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


class Base(DeclarativeBase):
    """Classe base declarativa para todos os modelos SQLAlchemy."""
    pass


def _create_engine():
    """Cria e retorna o motor de base de dados assíncrono com base nas definições de configuração."""
    return create_async_engine(
        settings.DATABASE_URL,
        echo=False,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=20,
        connect_args={"ssl": "require"},
    )


# Lazy engine — criado apenas quando necessário
_engine = None
_session_factory = None


def get_engine():
    """Retorna a instância única do motor de base de dados, criando-a se ainda não existir (lazy loading)."""
    global _engine
    if _engine is None:
        _engine = _create_engine()
    return _engine


def get_session_factory():
    """Retorna a fábrica de sessões assíncronas, criando-a se ainda não existir (lazy loading)."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            get_engine(),
            expire_on_commit=False,
            class_=AsyncSession,
        )
    return _session_factory


async def create_tables() -> None:
    """Cria todas as tabelas na base de dados (utilizar apenas em desenvolvimento; em produção usar Alembic)."""
    async with get_engine().begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_db():
    """Gerador de sessão de base de dados para ser usado como dependência (Depends()) nas rotas da API."""
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
