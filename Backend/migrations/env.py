from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config
from sqlalchemy.schema import MetaData

from app.core.config import get_settings
from app.core.database import Base
from app.models import *  # noqa: F403 — importe toutes les models pour que Alembic les connaisse

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Metadata cible pour autogenerate.
target_metadata: MetaData | None = Base.metadata

# Recuperer l'url depuis la config Pydantic plutôt que l'ini.
settings = get_settings()
# Pour les migrations en ligne (async), on utilise asyncpg directement.
# L'URL asyncpg fonctionne avec async_engine_from_config.
db_url = settings.migration_url
config.set_main_option("sqlalchemy.url", db_url)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Run migrations using the async engine from config (SQLAlchemy 2.x async)."""
    # On garantit un driver async (asyncpg) pour le moteur de migration.
    section = config.get_section(config.config_ini_section, {})
    url = section.get("sqlalchemy.url", "")
    if "+psycopg2" in url:
        url = url.replace("+psycopg2", "+asyncpg")
    elif "+asyncpg" not in url:
        url = url + "+asyncpg" if "postgresql://" in url else url
    section["sqlalchemy.url"] = url

    connectable = async_engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    import asyncio

    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
