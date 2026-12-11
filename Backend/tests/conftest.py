"""Pytest : environnement de test et fixtures (base PostgreSQL réelle + API ASGI).

Deux familles de fixtures :
1. `client` / `api_client` : clients HTTP sur l'application FastAPI.
2. `db_session` : session SQLAlchemy sur une vraie base PostgreSQL de test
   (`<base>_test`), migrée via Alembic, annulée en fin de test.
"""

import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Valeurs d'environnement de test par défaut, appliquées dès l'import du conftest
# (avant que `app.core.config` ne soit importé par les modules de test).
_TEST_ENV = {
    "APP_NAME": "Caisse POS (test)",
    "APP_ENV": "testing",
    "API_PREFIX": "/api/v1",
    "DEBUG": "false",
    "HOST": "127.0.0.1",
    "PORT": "8000",
    "WORKERS": "1",
    "LOG_LEVEL": "WARNING",
    "LOG_FORMAT": "json",
    "SECRET_KEY": "test-secret-key-for-verification-only-32chars",
    "ACCESS_TOKEN_EXPIRE_MINUTES": "15",
    "REFRESH_TOKEN_EXPIRE_DAYS": "7",
    "PASSWORD_HASH_ALGORITHM": "argon2",
    "DATABASE_URL": "postgresql+asyncpg://casse_user:casse_pass@db:5432/casse_pos_test",
    "MIGRATION_DATABASE_URL": "postgresql+asyncpg://casse_user:casse_pass@db:5432/casse_pos_test",
    "POSTGRES_USER": "casse_user",
    "POSTGRES_PASSWORD": "casse_pass",
    "POSTGRES_DB": "casse_pos",
    "REDIS_URL": "redis://redis:6379/0",
    # File arq de test : base Redis distincte pour ne jamais alimenter le worker de dev.
    "ARQ_REDIS_URL": "redis://redis:6379/15",
    "UPLOAD_DIR": "/tmp/casse-test-uploads",
    "ALLOWED_IMAGE_MIME_TYPES": "image/jpeg,image/png,image/webp",
    "MAX_UPLOAD_SIZE_MB": "10",
    "ALLOWED_ORIGINS": "http://localhost:5173,http://localhost:3000",
    "SAGE_SYNC_ENABLED": "false",
    "SAGE_DEFAULT_JOURNAL_CODE": "VT",
    "ARGON2_TIME_COST": "3",
    "ARGON2_MEMORY_COST": "65536",
    "ARGON2_PARALLELISM": "4",
    "MAX_FAILED_LOGIN_ATTEMPTS": "5",
    "LOCKOUT_MINUTES": "15",
    "LOGIN_RATE_LIMIT_ATTEMPTS": "1000",
    "LOGIN_RATE_LIMIT_WINDOW_SECONDS": "60",
}

for _key, _value in _TEST_ENV.items():
    os.environ.setdefault(_key, _value)


def _derive_test_database_url() -> str:
    """Dérive l'URL de la base de test depuis le rôle propriétaire (`<base>_test`).

    Les tests ont besoin du rôle propriétaire (DDL, rollback, nettoyage), pas du
    rôle applicatif `casse_app` utilisé par l'API lancée.
    """
    from sqlalchemy.engine import make_url

    base = os.environ.get("MIGRATION_DATABASE_URL") or os.environ["DATABASE_URL"]
    url = make_url(base)
    database = url.database or "casse_pos"
    if not database.endswith("_test"):
        url = url.set(database=f"{database}_test")
    return url.render_as_string(hide_password=False)


# Toujours forcer la base dédiée de test (jamais la base de développement).
_TEST_DATABASE_URL = _derive_test_database_url()
os.environ["DATABASE_URL"] = _TEST_DATABASE_URL
os.environ["MIGRATION_DATABASE_URL"] = _TEST_DATABASE_URL


@pytest.fixture(scope="session", autouse=True)
def _set_test_env():
    return None


@pytest.fixture
def client() -> TestClient:
    """Client de test HTTP synchrone (health, OpenAPI…)."""
    from app.main import app

    return TestClient(app)


@pytest.fixture(scope="session")
def test_database_url() -> str:
    """URL de la base de test (doit être une base distincte, suffixée `_test`)."""
    url = os.environ["DATABASE_URL"]
    if not url.rstrip("/").endswith("_test"):
        raise RuntimeError(
            f"La base de test doit être une base dédiée terminée par '_test' (DATABASE_URL reçue : {url})."
        )
    return url


@pytest.fixture(scope="session")
def migrated_test_database(test_database_url: str) -> str:
    """Crée la base de test si nécessaire, puis applique `alembic upgrade head`."""
    from sqlalchemy.engine import make_url

    url = make_url(test_database_url)
    db_name = url.database

    async def _create_database_if_missing() -> None:
        import asyncpg

        admin_url = url.set(database="postgres")
        conn = await asyncpg.connect(
            user=admin_url.username,
            password=admin_url.password,
            host=admin_url.host,
            port=admin_url.port or 5432,
            database=admin_url.database,
        )
        try:
            exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", db_name)
            if not exists:
                await conn.execute(f'CREATE DATABASE "{db_name}"')
            # Rôle applicatif créé hors migration (scripts/create_app_role.sql).
            # `casse_app` est cluster-wide : on ne le crée que s'il est absent.
            role_exists = await conn.fetchval("SELECT 1 FROM pg_roles WHERE rolname = 'casse_app'")
            if not role_exists:
                await conn.execute("CREATE ROLE casse_app LOGIN PASSWORD 'casse_app_test_only'")
        finally:
            await conn.close()

    asyncio.run(_create_database_if_missing())

    env = {
        **os.environ,
        "DATABASE_URL": test_database_url,
        "MIGRATION_DATABASE_URL": test_database_url,
    }
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(PROJECT_ROOT),
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    return test_database_url


@pytest.fixture
async def db_session(migrated_test_database: str) -> AsyncGenerator[AsyncSession, None]:
    """Session SQLAlchemy sur la base de test, annulée (rollback) en fin de test.

    `join_transaction_mode="create_savepoint"` permet aux services d'appeler
    `commit()` sans perdre l'isolation : le rollback externe efface tout.
    """
    engine = create_async_engine(migrated_test_database, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            session = AsyncSession(bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint")
            try:
                yield session
            finally:
                await session.close()
                if transaction.is_active:
                    await transaction.rollback()
    finally:
        await engine.dispose()


@pytest.fixture
async def api_client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """Client HTTP ASGI branché sur la session de test (rollback garanti)."""
    from app.core.database import get_session
    from app.main import app

    async def _override_session():
        yield db_session

    app.dependency_overrides[get_session] = _override_session
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac
    finally:
        app.dependency_overrides.pop(get_session, None)


@pytest.fixture
async def async_client() -> AsyncGenerator[AsyncClient, None]:
    """Client ASGI sans base (endpoints publics uniquement)."""
    from app.main import app

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
