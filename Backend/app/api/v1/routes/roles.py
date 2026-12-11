from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import RequestContext, require_permission
from app.core.database import get_session
from app.core.permissions import permission_catalog
from app.models.users import Permission
from app.schemas.roles import (
    PermissionMatrixOut,
    PermissionMatrixRow,
    PermissionOut,
    RoleIn,
    RoleOut,
    RoleUpdateIn,
)
from app.services import roles as roles_service
from app.services.audit import log_action, serialize_details
from app.services.permissions import permission_matrix

router = APIRouter(tags=["roles"])


async def _serialize_roles(session: AsyncSession, roles) -> list[RoleOut]:
    codes = await roles_service.permission_codes_for(session, [r.id for r in roles])
    result: list[RoleOut] = []
    for role in roles:
        result.append(
            RoleOut(
                id=role.id,
                code=role.code,
                name=role.name,
                description=role.description,
                company_id=role.company_id,
                is_system=role.is_system,
                is_active=role.is_active,
                created_at=role.created_at,
                permissions=codes.get(role.id, []),
            )
        )
    return result


@router.get("/permissions", response_model=list[PermissionOut], summary="Catalogue des permissions")
async def list_permissions(
    ctx: RequestContext = Depends(require_permission("roles:view")),
    session: AsyncSession = Depends(get_session),
):
    rows = (
        (
            await session.execute(
                select(Permission)
                .where(Permission.deleted_at.is_(None), Permission.is_active.is_(True))
                .order_by(Permission.module, Permission.action)
            )
        )
        .scalars()
        .all()
    )
    if not rows:
        # Catalogue déclaré dans le code (utilisable avant le premier seed).
        return [
            PermissionOut(code=p.code, module=p.module, action=p.action, description=p.description)
            for p in permission_catalog()
        ]
    return [PermissionOut.model_validate(row) for row in rows]


@router.get("/roles", response_model=list[RoleOut], summary="Lister les rôles disponibles")
async def list_roles(
    company_id: int | None = None,
    ctx: RequestContext = Depends(require_permission("roles:view")),
    session: AsyncSession = Depends(get_session),
):
    scoped_company = company_id if company_id is not None else ctx.company_id
    roles = await roles_service.list_roles(session, scoped_company)
    return await _serialize_roles(session, roles)


@router.get("/roles/matrix", response_model=PermissionMatrixOut, summary="Matrice rôles / permissions")
async def matrix(
    company_id: int | None = None,
    ctx: RequestContext = Depends(require_permission("roles:view")),
    session: AsyncSession = Depends(get_session),
):
    scoped_company = company_id if company_id is not None else ctx.company_id
    roles = await roles_service.list_roles(session, scoped_company)
    serialized = await _serialize_roles(session, roles)
    rows = await permission_matrix(session, roles)
    catalog_rows = (
        (
            await session.execute(
                select(Permission).where(Permission.is_active.is_(True)).order_by(Permission.module, Permission.action)
            )
        )
        .scalars()
        .all()
    )
    permissions = (
        [PermissionOut.model_validate(p) for p in catalog_rows]
        if catalog_rows
        else [
            PermissionOut(code=p.code, module=p.module, action=p.action, description=p.description)
            for p in permission_catalog()
        ]
    )
    return PermissionMatrixOut(
        roles=serialized,
        permissions=permissions,
        matrix=[PermissionMatrixRow(**row) for row in rows],
    )


@router.post("/roles", response_model=RoleOut, status_code=201, summary="Créer un rôle")
async def create_role(
    payload: RoleIn,
    ctx: RequestContext = Depends(require_permission("roles:create")),
    session: AsyncSession = Depends(get_session),
):
    if payload.company_id is None and not ctx.is_superuser:
        payload.company_id = ctx.company_id
    try:
        role = await roles_service.create_role(session, payload)
    except roles_service.RoleError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await log_action(
        session,
        action="roles.created",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        resource_type="role",
        resource_id=role.id,
        description=f"Création du rôle {role.code}",
        details=serialize_details({"permissions": payload.permissions}),
    )
    await session.commit()
    return (await _serialize_roles(session, [role]))[0]


@router.patch("/roles/{role_id}", response_model=RoleOut, summary="Modifier un rôle")
async def update_role(
    role_id: int,
    payload: RoleUpdateIn,
    ctx: RequestContext = Depends(require_permission("roles:update")),
    session: AsyncSession = Depends(get_session),
):
    role = await roles_service.get_role(session, role_id)
    if role is None:
        raise HTTPException(status_code=404, detail="Rôle introuvable")
    try:
        await roles_service.update_role(session, role, payload)
    except roles_service.RoleError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await log_action(
        session,
        action="roles.updated",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        resource_type="role",
        resource_id=role.id,
        description=f"Modification du rôle {role.code}",
        details=serialize_details(payload.model_dump(exclude_unset=True)),
    )
    await session.commit()
    return (await _serialize_roles(session, [role]))[0]


@router.put("/roles/{role_id}/permissions", response_model=RoleOut, summary="Définir les permissions d'un rôle")
async def set_role_permissions(
    role_id: int,
    payload: RoleUpdateIn,
    ctx: RequestContext = Depends(require_permission("roles:update")),
    session: AsyncSession = Depends(get_session),
):
    role = await roles_service.get_role(session, role_id)
    if role is None:
        raise HTTPException(status_code=404, detail="Rôle introuvable")
    if payload.permissions is None:
        raise HTTPException(status_code=422, detail="Le champ permissions est requis")
    try:
        await roles_service.set_permissions(session, role, payload.permissions)
    except roles_service.RoleError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await log_action(
        session,
        action="roles.permissions_changed",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        resource_type="role",
        resource_id=role.id,
        description=f"Permissions du rôle {role.code}",
        details=serialize_details({"permissions": payload.permissions}),
    )
    await session.commit()
    return (await _serialize_roles(session, [role]))[0]


@router.delete("/roles/{role_id}", status_code=204, summary="Supprimer un rôle personnalisé")
async def delete_role(
    role_id: int,
    ctx: RequestContext = Depends(require_permission("roles:delete")),
    session: AsyncSession = Depends(get_session),
):
    role = await roles_service.get_role(session, role_id)
    if role is None:
        raise HTTPException(status_code=404, detail="Rôle introuvable")
    try:
        await roles_service.delete_role(session, role)
    except roles_service.RoleError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await log_action(
        session,
        action="roles.deleted",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        resource_type="role",
        resource_id=role_id,
        description=f"Suppression du rôle {role.code}",
    )
    await session.commit()
