"""Résolution et synchronisation des permissions `module:action`."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import ALL_PERMISSION_CODES, permission_catalog
from app.models.users import Permission, RolePermission, User, UserRole


async def sync_permissions(session: AsyncSession) -> dict[str, int]:
    """Insère les permissions manquantes du catalogue, désactive les obsolètes.

    Idempotent : peut être appelé au démarrage ou par le seed.
    """
    catalog = permission_catalog()
    existing = {perm.code: perm for perm in (await session.execute(select(Permission))).scalars().all()}
    created = 0
    for definition in catalog:
        perm = existing.get(definition.code)
        if perm is None:
            session.add(
                Permission(
                    code=definition.code,
                    module=definition.module,
                    action=definition.action,
                    description=definition.description,
                    is_active=True,
                )
            )
            created += 1
        else:
            perm.module = definition.module
            perm.action = definition.action
            perm.description = definition.description
            perm.is_active = True
    deactivated = 0
    for code, perm in existing.items():
        if code not in ALL_PERMISSION_CODES and perm.is_active:
            perm.is_active = False
            deactivated += 1
    await session.flush()
    return {"created": created, "deactivated": deactivated, "total": len(catalog)}


async def user_role_ids(
    session: AsyncSession,
    user_id: int,
    company_id: int | None,
    site_id: int | None,
) -> list[int]:
    """Rôles applicables dans le contexte demandé.

    - rôles globaux (company_id NULL) : toujours applicables ;
    - rôles de la société : applicables sur tous ses sites ;
    - rôles de site : uniquement lorsque le site actif correspond.
    """
    stmt = select(UserRole).where(UserRole.user_id == user_id, UserRole.is_active.is_(True))
    rows = list((await session.execute(stmt)).scalars().all())
    selected: list[int] = []
    for row in rows:
        if row.company_id is not None and row.company_id != company_id:
            continue
        if row.site_id is not None and row.site_id != site_id:
            continue
        if row.role_id not in selected:
            selected.append(row.role_id)
    return selected


async def user_permission_codes(
    session: AsyncSession,
    user: User,
    company_id: int | None,
    site_id: int | None,
) -> set[str]:
    if user.is_superuser:
        return set(ALL_PERMISSION_CODES)
    role_ids = await user_role_ids(session, user.id, company_id, site_id)
    if not role_ids:
        return set()
    stmt = (
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(
            RolePermission.role_id.in_(role_ids),
            RolePermission.deleted_at.is_(None),
            Permission.is_active.is_(True),
        )
    )
    return set((await session.execute(stmt)).scalars().all())


async def permission_matrix(session: AsyncSession, roles) -> list[dict]:
    """Matrice rôles / permissions consommée par l'UI (cases à cocher)."""
    codes = sorted(ALL_PERMISSION_CODES)
    role_ids = [r.id for r in roles]
    granted: dict[int, set[str]] = {rid: set() for rid in role_ids}
    if role_ids:
        rows = (
            await session.execute(
                select(RolePermission.role_id, Permission.code)
                .join(Permission, Permission.id == RolePermission.permission_id)
                .where(RolePermission.role_id.in_(role_ids), RolePermission.deleted_at.is_(None))
            )
        ).all()
        for role_id, code in rows:
            granted.setdefault(role_id, set()).add(code)
    return [
        {
            "permission": code,
            "module": code.split(":", 1)[0],
            "action": code.split(":", 1)[1],
            "roles": {str(role.id): code in granted[role.id] for role in roles},
        }
        for code in codes
    ]
