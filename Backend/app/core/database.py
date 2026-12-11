from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings

# Convention de nommage stable pour les contraintes (Alembic autogenerate prévisible).
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    # Champs d'audit communs (surchargés dans chaque model via mixins).
    pass


def create_engine(url: str) -> AsyncEngine:
    # Pool sizing modéré pour le développement ; à régler selon charge réelle.
    return create_async_engine(
        url,
        echo=False,
        pool_size=20,
        max_overflow=10,
        pool_pre_ping=True,
        pool_recycle=1800,
    )


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def _get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = create_engine(settings.database_url)
    return _engine


def _get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            _get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autocommit=False,
            autoflush=False,
        )
    return _session_factory


def session_factory() -> async_sessionmaker[AsyncSession]:
    """Fabrique de sessions pour les processus hors requête (worker arq)."""
    return _get_session_factory()


async def get_session() -> AsyncSession:
    """Dépendance FastAPI : fournit une session par requête, la ferme en fin de vie."""
    async with _get_session_factory()() as session:
        yield session


# Utilisé par Alembic et partout où une connexion brute est nécessaire.
# Initialisé à la demande (lazy) pour éviter l'échec d'import avec une URL sync.
def get_engine() -> AsyncEngine:
    return _get_engine()
