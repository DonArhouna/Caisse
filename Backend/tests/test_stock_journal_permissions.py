"""Journal de stock : droits du rôle applicatif (propriétaire = migrations).

Le rôle `casse_app` n'est propriétaire d'aucune table. Sur `stock_movements`, il
ne peut que lire et insérer : PostgreSQL refuse UPDATE, DELETE, TRUNCATE et
ALTER TABLE ... DISABLE TRIGGER (cette dernière exige la propriété).
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

APP_ROLE = "casse_app"


async def _run_as_app(test_database_url: str, statement: str) -> None:
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            await connection.execute(text(f'SET ROLE "{APP_ROLE}"'))
            with pytest.raises(DBAPIError):
                await connection.execute(text(statement))
                await connection.commit()
            await connection.rollback()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_app_role_has_only_select_and_insert_on_stock_movements(test_database_url):
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            privileges = (
                await connection.execute(
                    text(
                        """
                        SELECT has_table_privilege(:role, 'public.stock_movements', 'SELECT'),
                               has_table_privilege(:role, 'public.stock_movements', 'INSERT'),
                               has_table_privilege(:role, 'public.stock_movements', 'UPDATE'),
                               has_table_privilege(:role, 'public.stock_movements', 'DELETE'),
                               has_table_privilege(:role, 'public.stock_movements', 'TRUNCATE')
                        """
                    ),
                    {"role": APP_ROLE},
                )
            ).one()
            assert privileges[0] is True
            assert privileges[1] is True
            assert privileges[2] is False
            assert privileges[3] is False
            assert privileges[4] is False

            owner = await connection.scalar(
                text(
                    """
                    SELECT pg_get_userbyid(c.relowner)
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public' AND c.relname = 'stock_movements'
                    """
                )
            )
            assert owner != APP_ROLE
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_table_created_by_migration_is_usable_by_app_role(test_database_url):
    """ALTER DEFAULT PRIVILEGES : une table créée après la migration est utilisable."""
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            await connection.execute(text("CREATE TABLE _default_priv_probe (id integer NOT NULL)"))
            await connection.execute(text(f'SET ROLE "{APP_ROLE}"'))
            await connection.execute(text("INSERT INTO _default_priv_probe (id) VALUES (1)"))
            count = await connection.scalar(text("SELECT count(*) FROM _default_priv_probe"))
            assert count == 1
            await connection.execute(text("RESET ROLE"))
            await connection.execute(text("DROP TABLE _default_priv_probe"))
            await connection.commit()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_app_role_cannot_delete_movements(test_database_url):
    await _run_as_app(test_database_url, "DELETE FROM stock_movements WHERE false")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE stock_movements SET quantity = quantity WHERE false",
        "DELETE FROM stock_movements WHERE false",
        "TRUNCATE stock_movements",
        "ALTER TABLE stock_movements DISABLE TRIGGER stock_movements_immutable",
    ],
    ids=["update", "delete", "truncate", "disable_trigger"],
)
async def test_app_role_cannot_mutate_journal(test_database_url, statement):
    await _run_as_app(test_database_url, statement)
