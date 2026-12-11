"""Catégories hiérarchiques : arbre, profondeur limitée, anti-cycle, suppression protégée."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.category import Category
from app.models.product import Product
from app.repositories.base import BaseRepository

MAX_CATEGORY_DEPTH = 4


class CategoryError(ValueError):
    """Opération refusée (cycle, profondeur, catégorie utilisée)."""


class CategoryRepository(BaseRepository[Category]):
    model = Category
    default_order = (Category.sort_order, Category.name)


async def list_categories(
    session: AsyncSession,
    ctx,
    *,
    include_inactive: bool = False,
    parent_id: int | None = None,
    roots_only: bool = False,
) -> list[Category]:
    repo = CategoryRepository(session, ctx)
    stmt = repo.base_query()
    if not include_inactive:
        stmt = stmt.where(Category.is_active.is_(True))
    if roots_only:
        stmt = stmt.where(Category.parent_id.is_(None))
    elif parent_id is not None:
        stmt = stmt.where(Category.parent_id == parent_id)
    return await repo.list_all(stmt)


def build_tree(categories: list[Category]) -> list[dict[str, Any]]:
    """Construit l'arbre (les orphelins dont le parent est hors périmètre remontent à la racine)."""
    nodes: dict[int, dict[str, Any]] = {}
    for category in categories:
        nodes[category.id] = {
            "id": category.id,
            "code": category.code,
            "name": category.name,
            "description": category.description,
            "parent_id": category.parent_id,
            "color": category.color,
            "icon": category.icon,
            "sort_order": category.sort_order,
            "depth": category.depth,
            "is_active": category.is_active,
            "children": [],
        }
    roots: list[dict[str, Any]] = []
    for node in nodes.values():
        parent = nodes.get(node["parent_id"]) if node["parent_id"] else None
        if parent is not None and parent is not node:
            parent["children"].append(node)
        else:
            roots.append(node)

    def sort_recursive(items: list[dict[str, Any]]) -> None:
        items.sort(key=lambda item: (item["sort_order"], item["name"].lower()))
        for item in items:
            sort_recursive(item["children"])

    sort_recursive(roots)
    return roots


async def get_category(session: AsyncSession, ctx, category_id: int) -> Category | None:
    return await CategoryRepository(session, ctx).get(category_id)


async def _check_code_available(session: AsyncSession, ctx, code: str, *, exclude_id: int | None = None) -> None:
    stmt = select(Category.id).where(
        Category.company_id == ctx.company_id,
        Category.code == code,
        Category.deleted_at.is_(None),
    )
    if exclude_id is not None:
        stmt = stmt.where(Category.id != exclude_id)
    if (await session.execute(stmt)).scalar_one_or_none() is not None:
        raise CategoryError(f"Une catégorie avec le code {code} existe déjà")


async def _resolve_parent(
    session: AsyncSession, ctx, parent_id: int | None, *, moving: Category | None = None
) -> Category | None:
    if parent_id is None:
        return None
    parent = await get_category(session, ctx, parent_id)
    if parent is None:
        raise CategoryError("Catégorie parente introuvable")
    if moving is not None:
        if parent.id == moving.id:
            raise CategoryError("Une catégorie ne peut pas être son propre parent")
        ancestor: Category | None = parent
        seen: set[int] = set()
        while ancestor is not None:
            if ancestor.id in seen:  # arbre déjà corrompu : on refuse prudemment
                raise CategoryError("Cycle détecté dans la hiérarchie")
            seen.add(ancestor.id)
            if ancestor.id == moving.id:
                raise CategoryError("Déplacement refusé : la cible est un descendant de cette catégorie")
            ancestor = await get_category(session, ctx, ancestor.parent_id) if ancestor.parent_id else None
    if parent.depth + 1 >= MAX_CATEGORY_DEPTH:
        raise CategoryError(f"Profondeur maximale atteinte ({MAX_CATEGORY_DEPTH} niveaux)")
    return parent


async def create_category(session: AsyncSession, ctx, payload) -> Category:
    code = payload.code.strip().upper()
    await _check_code_available(session, ctx, code)
    parent = await _resolve_parent(session, ctx, payload.parent_id)
    category = Category(
        code=code,
        name=payload.name.strip(),
        description=payload.description,
        parent_id=parent.id if parent else None,
        color=payload.color,
        icon=payload.icon,
        sort_order=payload.sort_order,
        depth=(parent.depth + 1) if parent else 0,
        is_active=payload.is_active,
    )
    return await CategoryRepository(session, ctx).add(category)


async def _refresh_descendant_depths(session: AsyncSession, ctx, category: Category) -> None:
    """Recalcule la profondeur des descendants après un déplacement."""
    children = (
        (
            await session.execute(
                select(Category).where(Category.parent_id == category.id, Category.deleted_at.is_(None))
            )
        )
        .scalars()
        .all()
    )
    for child in children:
        child.depth = category.depth + 1
        await _refresh_descendant_depths(session, ctx, child)


async def update_category(session: AsyncSession, ctx, category: Category, payload) -> Category:
    data = payload.model_dump(exclude_unset=True)
    if data.get("code"):
        data["code"] = data["code"].strip().upper()
        if data["code"] != category.code:
            await _check_code_available(session, ctx, data["code"], exclude_id=category.id)
    if "parent_id" in data:
        parent = await _resolve_parent(session, ctx, data["parent_id"], moving=category)
        category.parent_id = parent.id if parent else None
        category.depth = (parent.depth + 1) if parent else 0
    for key, value in data.items():
        if key == "parent_id":
            continue
        if isinstance(value, str):
            value = value.strip()
        setattr(category, key, value)
    await session.flush()
    await _refresh_descendant_depths(session, ctx, category)
    await session.flush()
    return category


async def delete_category(session: AsyncSession, ctx, category: Category) -> None:
    children = (
        await session.execute(
            select(func.count())
            .select_from(Category)
            .where(Category.parent_id == category.id, Category.deleted_at.is_(None), Category.is_active.is_(True))
        )
    ).scalar() or 0
    if children:
        raise CategoryError("Impossible de supprimer : des sous-catégories actives existent")
    products = (
        await session.execute(
            select(func.count())
            .select_from(Product)
            .where(Product.category_id == category.id, Product.deleted_at.is_(None))
        )
    ).scalar() or 0
    if products:
        raise CategoryError(f"Impossible de supprimer : {products} article(s) utilisent cette catégorie")
    category.deleted_at = datetime.now(UTC)
    category.is_active = False
    await session.flush()
