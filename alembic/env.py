import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context

# Objeto de configuração do Alembic que permite aceder aos valores do ficheiro .ini.
config = context.config

# Configuração de logging a partir do ficheiro de configuração do Alembic.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Importar o Base da aplicação para suporte à geração automática de migrações.
from app.core.config import settings
from app.models import Base
target_metadata = Base.metadata

# Utilizar a mesma URL de base de dados da aplicação (definida no ficheiro .env).
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL)


def run_migrations_offline() -> None:
    """Executa as migrações no modo 'offline', configurando o contexto apenas com a URL da base de dados."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Executa as migrações no modo 'online' utilizando o motor de base de dados assíncrono."""

    connectable = create_async_engine(
        config.get_main_option("sqlalchemy.url"),
        poolclass=pool.NullPool,
        connect_args={"ssl": "require"},
    )

    async def go():
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)
        await connectable.dispose()

    asyncio.run(go())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
