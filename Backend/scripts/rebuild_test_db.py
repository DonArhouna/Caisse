"""Reconstruit la base de test depuis la chaîne de migrations (purge + upgrade head).

Utilisé après avoir modifié un schéma déjà appliqué sur `casse_pos_test` : la base
reprise en mode "head existant" garde un état incohérent (colonnes absentes ou
tables orphelines) que `alembic check` ne voit pas, car il compare au modèle.

GARDE-FOU : la base cible doit se terminer par `_test`. Sans cet accord, le
script refuse d'agir pour ne jamais détruire la base de développement
(`casse_pos`) par erreur d'environnement.
"""

import asyncio
import os
import re
import subprocess
import sys

import asyncpg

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
        await conn.execute(f'DROP DATABASE IF EXISTS "{TARGET}" WITH (FORCE)')
        await conn.execute(f'CREATE DATABASE "{TARGET}"')
    finally:
        await conn.close()


async def main() -> int:
    _assert_test_target()
    await _purge()
    print(f"base {TARGET} recreee")
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd="/app",
        env={**os.environ, "DATABASE_URL": MIGRATED_URL, "MIGRATION_DATABASE_URL": MIGRATED_URL},
        capture_output=True,
        text=True,
    )
    print("upgrade head exit:", result.returncode)
    if result.returncode != 0:
        print(result.stdout[-3000:])
        print(result.stderr[-3000:])
        return 1
    print("OK : base de test a jour")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
