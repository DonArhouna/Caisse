"""Rôles personnalisés et permissions : CRUD, affectation, matrice."""

from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import ALL_PERMISSION_CODES
from app.models.users import Permission, Role, RolePermission, UserRole
from app.schemas.roles import RoleIn, RoleUpdateIn


class RoleError(ValueError):
    pass


async def list_roles(session: AsyncSession, company_id: int | None) -> list[Role]:
    """Rôles système (company_id NULL) + rôles de la société."""
    stmt = select(Role).where(Role.deleted_at.is_(None))
    if company_id is None:
        stmt = stmt.where(Role.company_id.is_(None))
    else:
        stmt = stmt.where(or_(Role.company_id.is_(None), Role.company_id == company_id))
    stmt = stmt.order_by(Role.company_id.nulls_first(), Role.name)
    return list((await session.execute(stmt)).scalars().all())


async def get_role(session: AsyncSession, role_id: int) -> Role | None:
    return (
        await session.execute(select(Role).where(Role.id == role_id, Role.deleted_at.is_(None)))
    ).scalar_one_or_none()


async def permission_codes_for(session: AsyncSession, role_ids: list[int]) -> dict[int, list[str]]:
    if not role_ids:
        return {}
    rows = (
        await session.execute(
            select(RolePermission.role_id, Permission.code)
            .join(Permission, Permission.id == RolePermission.permission_id)
            .where(RolePermission.role_id.in_(role_ids), RolePermission.deleted_at.is_(None))
        )
    ).all()
    result: dict[int, list[str]] = {rid: [] for rid in role_ids}
    for role_id, code in rows:
        result.setdefault(role_id, []).append(code)
    return {role_id: sorted(codes) for role_id, codes in result.items()}


async def _permission_ids(session: AsyncSession, codes: list[str]) -> list[int]:
    unknown = set(codes) - ALL_PERMISSION_CODES
    if unknown:
        raise RoleError(f"Permissions inconnues : {', '.join(sorted(unknown))}")
    if not codes:
        return []
    rows = (await session.execute(select(Permission).where(Permission.code.in_(codes)))).scalars().all()
    return [p.id for p in rows]


async def set_permissions(session: AsyncSession, role: Role, codes: list[str]) -> None:
    ids = await _permission_ids(session, codes)
    existing = list(
        (await session.execute(select(RolePermission).where(RolePermission.role_id == role.id))).scalars().all()
    )
    for row in existing:
        await session.delete(row)
    await session.flush()
    for permission_id in ids:
        session.add(RolePermission(role_id=role.id, permission_id=permission_id))
    await session.flush()


async def create_role(session: AsyncSession, payload: RoleIn) -> Role:
    duplicate = (
        await session.execute(
            select(Role).where(
                Role.code == payload.code,
                Role.company_id.is_(None) if payload.company_id is None else Role.company_id == payload.company_id,
                Role.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if duplicate is not None:
        raise RoleError("Un rôle avec ce code existe déjà pour cette société")
    role = Role(
        code=payload.code,
        name=payload.name,
        description=payload.description,
        company_id=payload.company_id,
        is_system=False,
        is_active=payload.is_active,
    )
    session.add(role)
    await session.flush()
    await set_permissions(session, role, payload.permissions)
    return role


async def update_role(session: AsyncSession, role: Role, payload: RoleUpdateIn) -> Role:
    data = payload.model_dump(exclude_unset=True)
    permissions = data.pop("permissions", None)
    if role.is_system and "is_active" in data and data["is_active"] is False:
        raise RoleError("Un rôle système ne peut pas être désactivé")
    for key, value in data.items():
        setattr(role, key, value)
    if permissions is not None:
        await set_permissions(session, role, permissions)
    await session.flush()
    return role


async def delete_role(session: AsyncSession, role: Role) -> None:
    if role.is_system:
        raise RoleError("Un rôle système ne peut pas être supprimé")
    used = (await session.execute(select(UserRole.id).where(UserRole.role_id == role.id).limit(1))).scalar_one_or_none()
    if used is not None:
        raise RoleError("Ce rôle est encore affecté à des utilisateurs")
    role.deleted_at = datetime.now(UTC)
    role.is_active = False
    await session.flush()
