from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import RequestContext, client_meta, require_permission
from app.core.database import get_session
from app.schemas.catalog import CategoryIn, CategoryNode, CategoryUpdateIn
from app.services import categories as categories_service
from app.services.audit import log_action, serialize_details

router = APIRouter(prefix="/categories", tags=["categories"])


def _node(category) -> CategoryNode:
    return CategoryNode(
        id=category.id,
        code=category.code,
        name=category.name,
        description=category.description,
        parent_id=category.parent_id,
        color=category.color,
        icon=category.icon,
        sort_order=category.sort_order,
        depth=category.depth,
        is_active=category.is_active,
    )


@router.get("", response_model=list[CategoryNode], summary="Lister les catégories (arbre ou liste)")
async def list_categories(
    tree: bool = True,
    include_inactive: bool = False,
    roots_only: bool = False,
    parent_id: int | None = None,
    ctx: RequestContext = Depends(require_permission("categories:view")),
    session: AsyncSession = Depends(get_session),
) -> list[CategoryNode]:
    rows = await categories_service.list_categories(
        session, ctx, include_inactive=include_inactive, roots_only=roots_only, parent_id=parent_id
    )
    if tree:
        return [CategoryNode(**node) for node in categories_service.build_tree(rows)]
    return [_node(category) for category in rows]


@router.post("", response_model=CategoryNode, status_code=201, summary="Créer une catégorie")
async def create_category(
    payload: CategoryIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("categories:create")),
    session: AsyncSession = Depends(get_session),
) -> CategoryNode:
    try:
        category = await categories_service.create_category(session, ctx, payload)
    except categories_service.CategoryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="categories.created",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="category",
        resource_id=category.id,
        description=f"Création de la catégorie {category.code}",
        details=serialize_details(payload.model_dump(exclude={"description"})),
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return _node(category)


@router.get("/{category_id}", response_model=CategoryNode, summary="Détails d'une catégorie")
async def get_category(
    category_id: int,
    ctx: RequestContext = Depends(require_permission("categories:view")),
    session: AsyncSession = Depends(get_session),
) -> CategoryNode:
    category = await categories_service.get_category(session, ctx, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Catégorie introuvable")
    return _node(category)


@router.patch("/{category_id}", response_model=CategoryNode, summary="Modifier une catégorie")
async def update_category(
    category_id: int,
    payload: CategoryUpdateIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("categories:update")),
    session: AsyncSession = Depends(get_session),
) -> CategoryNode:
    category = await categories_service.get_category(session, ctx, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Catégorie introuvable")
    try:
        await categories_service.update_category(session, ctx, category, payload)
    except categories_service.CategoryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="categories.updated",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        resource_type="category",
        resource_id=category.id,
        description=f"Modification de la catégorie {category.code}",
        details=serialize_details(payload.model_dump(exclude_unset=True)),
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return _node(category)


@router.delete("/{category_id}", status_code=204, summary="Supprimer une catégorie (soft delete)")
async def delete_category(
    category_id: int,
    request: Request,
    ctx: RequestContext = Depends(require_permission("categories:delete")),
    session: AsyncSession = Depends(get_session),
) -> None:
    category = await categories_service.get_category(session, ctx, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Catégorie introuvable")
    try:
        await categories_service.delete_category(session, ctx, category)
    except categories_service.CategoryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="categories.deleted",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        resource_type="category",
        resource_id=category.id,
        description=f"Suppression de la catégorie {category.code}",
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
