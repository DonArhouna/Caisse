"""Rejoue la chaîne de migrations sur une base propre (valide head + trigger immuable).

GARDE-FOU : la base cible doit se terminer par `_test` ; le script refuse
d'autrement pour ne jamais détruire la base de développement (`casse_pos`).
"""

import asyncio
import os
import re
import subprocess
import sys

import asyncpg
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine

TARGET = os.environ.get("TEST_DB", "casse_pos_test")
ADMIN_URL = "postgresql://casse_user:casse_pass@db:5432/postgres"
MIGRATED_URL = f"postgresql+asyncpg://casse_user:casse_pass@db:5432/{TARGET}"

_TEST_SUFFIX = re.compile(r"_test$")


def _assert_test_target() -> str:
    if not _TEST_SUFFIX.search(TARGET):
        raise SystemExit(
            f"❌ Refus : la base cible {TARGET!r} ne se termine pas par '_test'. "
            "Ce script ne détruit que des bases de test pour ne pas perdre la base de dev."
        )
    return TARGET


async def _purge() -> None:
    _assert_test_target()
    conn = await asyncpg.connect(ADMIN_URL)
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{TARGET}"')
        await conn.execute(f'CREATE DATABASE "{TARGET}"')
    finally:
        await conn.close()


async def _report() -> None:
    engine = create_async_engine(MIGRATED_URL)
    async with engine.connect() as conn:
        version = await conn.scalar(sa.text("select version_num from alembic_version"))
        immutable = await conn.scalar(sa.text("select 1 from pg_trigger where tgname = 'stock_movements_immutable'"))
        triggers = await conn.scalar(
            sa.text("select count(*) from pg_trigger where tgrelid = 'stock_movements'::regclass")
        )
        tables = await conn.scalar(
            sa.text(
                "select count(*) from information_schema.tables where table_schema='public' and table_name in ("
                "'stock_levels','stock_movements','stock_transfers','stock_transfer_lines','stock_counts',"
                "'stock_count_lines','supplier_contacts','supplier_products','supplier_returns',"
                "'supplier_return_lines','supplier_credit_notes','purchase_orders','purchase_order_lines',"
                "'purchase_receipts','purchase_receipt_lines','supplier_invoices','supplier_invoice_lines',"
                "'supplier_payments','supplier_payment_allocations','background_jobs')"
            )
        )
        print("version:", version)
        print("trigger immuable:", bool(immutable), "| triggers sur stock_movements:", triggers)
        print("tables attendues presentes:", tables)
        if not (immutable and tables == 20):
            sys.exit(2)


async def main() -> None:
    _assert_test_target()
    await _purge()
    print("base recreee")
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd="/app",
        env={**os.environ, "DATABASE_URL": MIGRATED_URL, "MIGRATION_DATABASE_URL": MIGRATED_URL},
        capture_output=True,
        text=True,
    )
    print("upgrade head exit:", result.returncode)
    if result.returncode != 0:
        print(result.stdout[-2000:])
        print(result.stderr[-3000:])
        sys.exit(1)
    await _report()
    print("OK : chaîne de migrations complète et trigger immuable en place")


if __name__ == "__main__":
    asyncio.run(main())
