from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1 import api_router
from app.core.config import settings
from app.core.database import get_session
from app.core.logging import configure_logging
from app.core.security import decode_token, oauth2_scheme
from app.errors import register_error_handlers
from app.models.users import User


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    # TODO : créer les tables si nécessaire via Alembic (déjà fait en migration) ; pas de create_all ici.
    yield
    # nettoyage facultatif


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    openapi_url=f"{settings.api_prefix}/openapi.json",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Hôtes approuvés (utile pour les environnements stricts)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["*"])  # paramétrable via settings

register_error_handlers(app)

app.include_router(api_router.api_router, prefix=settings.api_prefix)


@app.get("/health", include_in_schema=False)
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", include_in_schema=False)
async def health_ready() -> dict[str, str]:
    return {"status": "ready"}


async def _is_superuser(
    token: str | None = Depends(oauth2_scheme),
    session: AsyncSession = Depends(get_session),
) -> bool:
    """Vrai si le jeton fourni appartient à un super-admin actif."""
    if not token:
        return False
    payload = decode_token(token)
    if not payload or payload.get("type") != "access" or payload.get("sub") is None:
        return False
    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError):
        return False
    user = await session.get(User, user_id)
    return bool(user is not None and user.is_active and user.is_superuser)


@app.get("/health/db", include_in_schema=False)
async def health_db(
    session: AsyncSession = Depends(get_session), is_superuser: bool = Depends(_is_superuser)
) -> dict[str, str | bool]:
    """Diagnostic (dev ou super-admin) : rôle PostgreSQL réellement utilisé par l'API."""
    if settings.app_env != "development" and not is_superuser:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    row = (
        await session.execute(
            text(
                """
                SELECT current_user,
                       current_database(),
                       has_table_privilege(current_user, 'public.stock_movements', 'SELECT'),
                       has_table_privilege(current_user, 'public.stock_movements', 'INSERT'),
                       has_table_privilege(current_user, 'public.stock_movements', 'UPDATE'),
                       has_table_privilege(current_user, 'public.stock_movements', 'DELETE'),
                       has_table_privilege(current_user, 'public.stock_movements', 'TRUNCATE')
                """
            )
        )
    ).one()
    return {
        "status": "ok",
        "db_user": row[0],
        "database": row[1],
        "movements_select": row[2],
        "movements_insert": row[3],
        "movements_update": row[4],
        "movements_delete": row[5],
        "movements_truncate": row[6],
    }
