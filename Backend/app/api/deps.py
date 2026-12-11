"""Dépendances FastAPI : contexte authentifié, permissions, filtrage société/site."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.security import decode_token, oauth2_scheme
from app.models.users import User
from app.repositories.base import apply_tenant_scope
from app.services.permissions import user_permission_codes, user_role_ids

# Réexporté pour les routes historiques : le filtrage tenant vit désormais dans
# `app.repositories.base` et y est appliqué par `BaseRepository`.
__all__ = [
    "RequestContext",
    "apply_tenant_scope",
    "build_context",
    "client_meta",
    "get_current_context",
    "get_current_user",
    "require_permission",
]


@dataclass
class RequestContext:
    user: User
    company_id: int | None
    site_id: int | None
    permissions: frozenset[str] = frozenset()
    role_ids: list[int] = field(default_factory=list)

    @property
    def is_superuser(self) -> bool:
        return self.user.is_superuser

    def has(self, permission: str) -> bool:
        return self.is_superuser or permission in self.permissions


def client_meta(request: Request) -> tuple[str | None, str | None]:
    forwarded = request.headers.get("x-forwarded-for")
    ip = forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else None)
    return ip, request.headers.get("user-agent")


async def build_context(
    session: AsyncSession, user: User, company_id: int | None, site_id: int | None
) -> RequestContext:
    """Construit le contexte (permissions + rôles) pour un utilisateur et un scope donnés."""
    permissions = await user_permission_codes(session, user, company_id, site_id)
    role_ids = await user_role_ids(session, user.id, company_id, site_id)
    return RequestContext(
        user=user,
        company_id=company_id,
        site_id=site_id,
        permissions=frozenset(permissions),
        role_ids=role_ids,
    )


async def get_current_context(
    token: str | None = Depends(oauth2_scheme),
    session: AsyncSession = Depends(get_session),
) -> RequestContext:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Non authentifié",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise credentials_error
    payload = decode_token(token)
    if payload is None or payload.get("type") != "access" or payload.get("sub") is None:
        raise credentials_error
    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError) as exc:
        raise credentials_error from exc
    user = await session.get(User, user_id)
    if user is None or not user.is_active or user.is_locked:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Utilisateur indisponible",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return await build_context(session, user, payload.get("company_id"), payload.get("site_id"))


async def get_current_user(ctx: RequestContext = Depends(get_current_context)) -> User:
    return ctx.user


def require_permission(permission: str) -> Callable[..., Awaitable[RequestContext]]:
    """Dépendance : exige la permission `module:action` (superuser toujours autorisé)."""

    async def _checker(ctx: RequestContext = Depends(get_current_context)) -> RequestContext:
        if not ctx.has(permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permission requise : {permission}",
            )
        return ctx

    return _checker
