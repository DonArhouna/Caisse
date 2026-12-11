"""Compare le modèle SQLAlchemy avec la base cible et affiche les écarts.

Usage (dans le conteneur, depuis /app) :
    python -m scripts.schema_diff
"""

import asyncio
import os
import sys

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy.ext.asyncio import create_async_engine

import app.models  # noqa: F401  (enregistre tous les modèles dans Base.metadata)
from app.core.database import Base


async def main() -> int:
    url = os.environ["DATABASE_URL"]
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            diff = await conn.run_sync(
                lambda sync_conn: compare_metadata(MigrationContext.configure(sync_conn), Base.metadata)
            )
    finally:
        await engine.dispose()

    if not diff:
        print("OK : le modèle correspond exactement à la base (aucun écart)")
        return 0

    print(f"Écarts : {len(diff)}")
    for item in diff:
        print("  -", item)
    return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
