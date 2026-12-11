"""Gestion des utilisateurs : CRUD, affectations société/site, verrouillage.

Toutes les lectures passent par `UserRepository`, donc par `apply_tenant_scope()`
(voir `app/repositories/base.py`) : un utilisateur n'est visible que s'il a une
affectation dans la société active.
"""

from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.users import Role, User, UserRole
from app.repositories.base import BaseRepository
from app.schemas.users import UserCreateIn, UserUpdateIn

SORTABLE = {
    "email": User.email,
    "full_name": User.full_name,
    "created_at": User.created_at,
    "last_login_at": User.last_login_at,
    "is_active": User.is_active,
}


class UserError(ValueError):
    """Erreur métier (statut HTTP 409 par défaut côté route)."""


class LastSuperuserError(UserError):
    """Opération refusée : cela supprimerait le dernier super-administrateur."""


class UserRepository(BaseRepository[User]):
    """Utilisateurs de la société active (rattachement via `user_roles`)."""

    model = User
    default_order = User.email


async def list_users(
    session: AsyncSession,
    ctx,
    *,
    page: int = 1,
    page_size: int = 25,
    search: str | None = None,
    is_active: bool | None = None,
    sort: str = "email",
    order: str = "asc",
) -> tuple[list[User], int]:
    repo = UserRepository(session, ctx)
    stmt = repo.base_query()
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(or_(User.email.ilike(pattern), User.full_name.ilike(pattern), User.username.ilike(pattern)))
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    column = SORTABLE.get(sort, User.email)
    return await repo.paginate(
        page=page,
        page_size=page_size,
        stmt=stmt,
        order_by=column.desc() if order.lower() == "desc" else column.asc(),
    )


async def get_user(session: AsyncSession, ctx, user_id: int) -> User | None:
    return await UserRepository(session, ctx).get(user_id)


async def assignments_for(session: AsyncSession, user_ids: list[int]) -> dict[int, list[tuple[UserRole, Role]]]:
    if not user_ids:
        return {}
    rows = (
        await session.execute(
            select(UserRole, Role)
            .join(Role, Role.id == UserRole.role_id)
            .where(UserRole.user_id.in_(user_ids), UserRole.deleted_at.is_(None))
        )
    ).all()
    result: dict[int, list[tuple[UserRole, Role]]] = {}
    for user_role, role in rows:
        result.setdefault(user_role.user_id, []).append((user_role, role))
    return result


async def _validate_roles(session: AsyncSession, assignments) -> list[Role]:
    role_ids = [a.role_id for a in assignments]
    if not role_ids:
        return []
    roles = list(
        (
            await session.execute(
                select(Role).where(Role.id.in_(role_ids), Role.deleted_at.is_(None), Role.is_active.is_(True))
            )
        )
        .scalars()
        .all()
    )
    if len(roles) != len(set(role_ids)):
        raise UserError("Un ou plusieurs rôles sont introuvables ou inactifs")
    return roles


async def count_other_active_superusers(session: AsyncSession, user: User) -> int:
    stmt = (
        select(func.count())
        .select_from(User)
        .where(
            User.is_superuser.is_(True),
            User.is_active.is_(True),
            User.deleted_at.is_(None),
            User.id != user.id,
        )
    )
    return int((await session.execute(stmt)).scalar() or 0)


async def ensure_not_last_superuser(session: AsyncSession, user: User, *, action: str) -> None:
    """Garde-fou : le dernier super-administrateur actif est indestructible."""
    if not user.is_superuser:
        return
    if await count_other_active_superusers(session, user) == 0:
        raise LastSuperuserError(
            f"Impossible de {action} : c'est le dernier super-administrateur actif de l'installation"
        )


async def create_user(session: AsyncSession, ctx, payload: UserCreateIn) -> User:
    existing = (
        await session.execute(select(User).where(func.lower(User.email) == payload.email.lower()))
    ).scalar_one_or_none()
    if existing is not None:
        raise UserError("Un utilisateur avec cet email existe déjà")
    await _validate_roles(session, payload.roles)
    user = User(
        email=payload.email.lower(),
        username=payload.username,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name,
        phone=payload.phone,
        is_active=payload.is_active,
        must_change_password=payload.must_change_password,
        password_changed_at=datetime.now(UTC),
    )
    await UserRepository(session, ctx).add(user)
    await replace_roles(session, user, payload.roles)
    return user


async def update_user(session: AsyncSession, user: User, payload: UserUpdateIn) -> User:
    data = payload.model_dump(exclude_unset=True)
    if data.get("is_active") is False and user.is_active:
        await ensure_not_last_superuser(session, user, action="désactiver ce compte")
    if data.get("email"):
        data["email"] = data["email"].lower()
        duplicate = (
            await session.execute(select(User).where(func.lower(User.email) == data["email"], User.id != user.id))
        ).scalar_one_or_none()
        if duplicate is not None:
            raise UserError("Un utilisateur avec cet email existe déjà")
    for key, value in data.items():
        setattr(user, key, value)
    await session.flush()
    return user


async def soft_delete_user(session: AsyncSession, user: User) -> None:
    await ensure_not_last_superuser(session, user, action="supprimer ce compte")
    user.deleted_at = datetime.now(UTC)
    user.is_active = False
    await session.flush()


async def replace_roles(session: AsyncSession, user: User, assignments) -> None:
    await _validate_roles(session, assignments)
    existing = list((await session.execute(select(UserRole).where(UserRole.user_id == user.id))).scalars().all())
    for row in existing:
        await session.delete(row)
    await session.flush()
    for assignment in assignments:
        session.add(
            UserRole(
                user_id=user.id,
                role_id=assignment.role_id,
                company_id=assignment.company_id,
                site_id=assignment.site_id,
                is_active=True,
            )
        )
    await session.flush()


async def set_locked(session: AsyncSession, user: User, *, lock: bool) -> User:
    if lock:
        await ensure_not_last_superuser(session, user, action="verrouiller ce compte")
    user.is_locked = lock
    user.locked_at = datetime.now(UTC) if lock else None
    user.locked_until = None
    if not lock:
        user.failed_login_attempts = 0
    await session.flush()
    return user


async def set_password(session: AsyncSession, user: User, new_password: str) -> None:
    user.hashed_password = hash_password(new_password)
    user.must_change_password = True
    user.password_changed_at = datetime.now(UTC)
    from app.services.auth import revoke_all_user_tokens

    await revoke_all_user_tokens(session, user.id, reason="admin_reset")
    await session.flush()
