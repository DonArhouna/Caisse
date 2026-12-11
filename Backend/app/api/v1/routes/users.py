from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import RequestContext, client_meta, require_permission
from app.core.database import get_session
from app.models.users import User
from app.schemas.users import (
    AdminPasswordResetIn,
    Page,
    UserCreateIn,
    UserLockIn,
    UserOut,
    UserRoleAssignmentOut,
    UserRolesIn,
    UserUpdateIn,
)
from app.services import users as users_service
from app.services.audit import log_action, serialize_details

router = APIRouter(prefix="/users", tags=["users"])


async def _serialize(session: AsyncSession, users: list[User], *, with_roles: bool = True) -> list[UserOut]:
    assignments = await users_service.assignments_for(session, [u.id for u in users]) if with_roles else {}
    result: list[UserOut] = []
    for user in users:
        result.append(
            UserOut(
                id=user.id,
                username=user.username,
                email=user.email,
                phone=user.phone,
                full_name=user.full_name,
                avatar_id=user.avatar_id,
                is_active=user.is_active,
                is_superuser=user.is_superuser,
                is_locked=user.is_locked,
                locked_until=user.locked_until,
                must_change_password=user.must_change_password,
                last_login_at=user.last_login_at,
                locale=user.locale,
                theme=user.theme,
                created_at=user.created_at,
                roles=[
                    UserRoleAssignmentOut(
                        id=user_role.id,
                        role_id=role.id,
                        role_code=role.code,
                        role_name=role.name,
                        company_id=user_role.company_id,
                        site_id=user_role.site_id,
                        is_active=user_role.is_active,
                    )
                    for user_role, role in assignments.get(user.id, [])
                ],
            )
        )
    return result


@router.get("", response_model=Page[UserOut], summary="Lister les utilisateurs de la société")
async def list_users(
    page: int = 1,
    page_size: int = 25,
    search: str | None = None,
    is_active: bool | None = None,
    sort: str = "email",
    order: str = "asc",
    ctx: RequestContext = Depends(require_permission("users:view")),
    session: AsyncSession = Depends(get_session),
):
    users, total = await users_service.list_users(
        session,
        ctx,
        page=page,
        page_size=page_size,
        search=search,
        is_active=is_active,
        sort=sort,
        order=order,
    )
    items = await _serialize(session, users)
    pages = (total + page_size - 1) // page_size if page_size else 0
    return Page[UserOut](items=items, total=total, page=page, page_size=page_size, pages=pages)


@router.post("", response_model=UserOut, status_code=201, summary="Créer un utilisateur")
async def create_user(
    payload: UserCreateIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("users:create")),
    session: AsyncSession = Depends(get_session),
):
    try:
        user = await users_service.create_user(session, ctx, payload)
    except users_service.LastSuperuserError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="users.created",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        resource_type="user",
        resource_id=user.id,
        description=f"Création de l'utilisateur {user.email}",
        details=serialize_details({"roles": [r.model_dump() for r in payload.roles]}),
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return (await _serialize(session, [user]))[0]


@router.get("/{user_id}", response_model=UserOut, summary="Détails d'un utilisateur")
async def get_user(
    user_id: int,
    ctx: RequestContext = Depends(require_permission("users:view")),
    session: AsyncSession = Depends(get_session),
):
    user = await users_service.get_user(session, ctx, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    return (await _serialize(session, [user]))[0]


@router.patch("/{user_id}", response_model=UserOut, summary="Modifier un utilisateur")
async def update_user(
    user_id: int,
    payload: UserUpdateIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("users:update")),
    session: AsyncSession = Depends(get_session),
):
    user = await users_service.get_user(session, ctx, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    try:
        await users_service.update_user(session, user, payload)
    except users_service.LastSuperuserError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="users.updated",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        resource_type="user",
        resource_id=user.id,
        description=f"Modification de l'utilisateur {user.email}",
        details=serialize_details(payload.model_dump(exclude_unset=True)),
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return (await _serialize(session, [user]))[0]


@router.delete("/{user_id}", status_code=204, summary="Désactiver un utilisateur")
async def delete_user(
    user_id: int,
    ctx: RequestContext = Depends(require_permission("users:delete")),
    session: AsyncSession = Depends(get_session),
):
    user = await users_service.get_user(session, ctx, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    if user.id == ctx.user.id:
        raise HTTPException(status_code=400, detail="Impossible de supprimer son propre compte")
    try:
        await users_service.soft_delete_user(session, user)
    except users_service.LastSuperuserError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await log_action(
        session,
        action="users.deleted",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        resource_type="user",
        resource_id=user.id,
        description=f"Désactivation de l'utilisateur {user.email}",
    )
    await session.commit()


@router.put("/{user_id}/roles", response_model=UserOut, summary="Affecter sociétés/sites et rôles")
async def set_user_roles(
    user_id: int,
    payload: UserRolesIn,
    ctx: RequestContext = Depends(require_permission("roles:assign")),
    session: AsyncSession = Depends(get_session),
):
    user = await users_service.get_user(session, ctx, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    try:
        await users_service.replace_roles(session, user, payload.roles)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await log_action(
        session,
        action="users.roles_changed",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        resource_type="user",
        resource_id=user.id,
        description="Changement des affectations (société/site/rôle)",
        details=serialize_details({"roles": [r.model_dump() for r in payload.roles]}),
    )
    await session.commit()
    return (await _serialize(session, [user]))[0]


@router.post("/{user_id}/lock", response_model=UserOut, summary="Verrouiller / déverrouiller")
async def lock_user(
    user_id: int,
    payload: UserLockIn,
    ctx: RequestContext = Depends(require_permission("users:update")),
    session: AsyncSession = Depends(get_session),
):
    user = await users_service.get_user(session, ctx, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    if user.id == ctx.user.id and payload.lock:
        raise HTTPException(status_code=400, detail="Impossible de verrouiller son propre compte")
    try:
        await users_service.set_locked(session, user, lock=payload.lock)
    except users_service.LastSuperuserError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await log_action(
        session,
        action="users.locked" if payload.lock else "users.unlocked",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        resource_type="user",
        resource_id=user.id,
        description=f"{'Verrouillage' if payload.lock else 'Déverrouillage'} de {user.email}",
    )
    await session.commit()
    return (await _serialize(session, [user]))[0]


@router.post("/{user_id}/reset-password", response_model=UserOut, summary="Réinitialiser un mot de passe")
async def admin_reset_password(
    user_id: int,
    payload: AdminPasswordResetIn,
    ctx: RequestContext = Depends(require_permission("users:reset_password")),
    session: AsyncSession = Depends(get_session),
):
    user = await users_service.get_user(session, ctx, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    await users_service.set_password(session, user, payload.new_password)
    await log_action(
        session,
        action="users.password_reset",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        resource_type="user",
        resource_id=user.id,
        description=f"Réinitialisation du mot de passe de {user.email}",
    )
    await session.commit()
    return (await _serialize(session, [user]))[0]
