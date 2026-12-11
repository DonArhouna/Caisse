"""Couche d'accès aux données — **le filtrage multi-société est obligatoire**.

Toute lecture passe par `apply_tenant_scope()` (ou par `BaseRepository`, qui
l'applique systématiquement). Un modèle qui n'est rattachable à aucune société
lève `TenantScopeError` : impossible d'oublier le filtre sur une nouvelle table
sans le décider explicitement (prédicat dédié dans le repository).
"""

from __future__ import annotations

from typing import Any, ClassVar, Protocol

from sqlalchemy import Select, false, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.users import User, UserRole

# Limite haute de sécurité pour une pagination demandée par le client.
MAX_PAGE_SIZE = 200


class TenantScopeError(RuntimeError):
    """Requête refusée : le modèle ne peut pas être filtré par société."""


class TenantContext(Protocol):
    """Ce que `apply_tenant_scope()` attend du contexte de requête."""

    company_id: int | None
    site_id: int | None

    @property
    def is_superuser(self) -> bool: ...


def _default_scope_predicate(model: type, ctx: TenantContext) -> Any:
    if hasattr(model, "company_id"):
        return model.company_id == ctx.company_id
    if model is User:
        # Les utilisateurs sont globaux : le rattachement passe par les affectations.
        return User.id.in_(
            select(UserRole.user_id).where(
                UserRole.company_id == ctx.company_id,
                UserRole.deleted_at.is_(None),
            )
        )
    raise TenantScopeError(
        f"{model.__name__} n'est pas rattachable à une société : "
        "passez un prédicat explicite (repository dédié) plutôt qu'une requête globale."
    )


def apply_tenant_scope(
    stmt: Select,
    model: type,
    ctx: TenantContext,
    *,
    include_site: bool = False,
    predicate: Any | None = None,
) -> Select:
    """Filtre un statement sur la société (et le site) du contexte.

    - société active : lignes de cette société uniquement ;
    - super-utilisateur sans société active : vue globale (administration) ;
    - utilisateur sans société active : ensemble vide (jamais de fuite).
    """
    if ctx.company_id is None:
        if ctx.is_superuser:
            return stmt
        return stmt.where(false())

    stmt = stmt.where(predicate if predicate is not None else _default_scope_predicate(model, ctx))

    if include_site and ctx.site_id is not None and hasattr(model, "site_id"):
        stmt = stmt.where(model.site_id == ctx.site_id)
    return stmt


def scope_for_roles(ctx: TenantContext) -> Any:
    """Prédicat des rôles : modèles système (company_id NULL) + rôles de la société."""
    from app.models.users import Role

    return or_(Role.company_id.is_(None), Role.company_id == ctx.company_id)


async def count_rows(session: AsyncSession, stmt: Select) -> int:
    count_stmt = select(func.count()).select_from(stmt.subquery())
    result = await session.execute(count_stmt)
    return result.scalar() or 0


def apply_sort[T](stmt: Select, sort: list[dict[str, str]] | None, model: type[T]) -> Select:
    """Tri dynamique — implémentation générique à brancher (mapping sûr champ → colonne)."""
    if not sort:
        return stmt
    # TODO : mapper chaque `field` vers une colonne réelle de `model` (anti-injection).
    return stmt


def apply_filters[T](stmt: Select, filters: list[dict[str, Any]] | None, model: type[T]) -> Select:
    """Filtres dynamiques — implémentation générique à brancher (eq, in)."""
    if not filters:
        return stmt
    # TODO : mapper les opérateurs autorisés vers des colonnes réelles de `model`.
    return stmt


async def paginate[T](
    session: AsyncSession,
    stmt: Select,
    page: int,
    page_size: int,
    model: type[T],
) -> tuple[list[T], int]:
    total = await count_rows(session, stmt)
    if page_size == 0:
        result = await session.execute(stmt)
        return list(result.scalars().all()), total
    offset = (page - 1) * page_size
    result = await session.execute(stmt.offset(offset).limit(page_size))
    return list(result.scalars().all()), total


class BaseRepository[T]:
    """Repository d'entité filtrée par la société active, par construction.

    Les sous-classes définissent `model`, éventuellement `scope_predicate()`,
    `include_site` et `order_by`. Aucune méthode n'expose de requête non filtrée.
    """

    model: type[T]
    include_site: ClassVar[bool] = False
    soft_delete: ClassVar[bool] = True
    default_order: ClassVar[Any] = None

    def __init__(self, session: AsyncSession, ctx: TenantContext) -> None:
        self.session = session
        self.ctx = ctx

    # ── Construction de requête ────────────────────────────────────────────
    def scope_predicate(self) -> Any | None:
        """Prédicat de rattachement spécifique (rôles système, par exemple)."""
        return None

    def base_query(self, *, include_site: bool | None = None) -> Select:
        stmt = select(self.model)
        if self.soft_delete and hasattr(self.model, "deleted_at"):
            stmt = stmt.where(self.model.deleted_at.is_(None))
        return apply_tenant_scope(
            stmt,
            self.model,
            self.ctx,
            include_site=self.include_site if include_site is None else include_site,
            predicate=self.scope_predicate(),
        )

    # ── Lectures ───────────────────────────────────────────────────────────
    async def count(self, stmt: Select | None = None) -> int:
        return await count_rows(self.session, stmt if stmt is not None else self.base_query())

    def _ordered(self, query: Select, order_by: Any = None) -> Select:
        ordering = order_by if order_by is not None else self.default_order
        if ordering is None:
            return query
        if isinstance(ordering, (tuple, list)):
            return query.order_by(*ordering)
        return query.order_by(ordering)

    async def list_all(self, stmt: Select | None = None, *, order_by: Any = None) -> list[T]:
        query = self._ordered(stmt if stmt is not None else self.base_query(), order_by)
        return list((await self.session.execute(query)).scalars().all())

    async def paginate(
        self,
        *,
        page: int = 1,
        page_size: int = 25,
        stmt: Select | None = None,
        order_by: Any = None,
    ) -> tuple[list[T], int]:
        query = stmt if stmt is not None else self.base_query()
        total = await count_rows(self.session, query)
        page = max(page, 1)
        page_size = max(min(page_size, MAX_PAGE_SIZE), 1)
        query = self._ordered(query, order_by)
        rows = await self.session.execute(query.offset((page - 1) * page_size).limit(page_size))
        return list(rows.scalars().all()), total

    async def get(self, entity_id: Any, *, include_site: bool | None = None) -> T | None:
        stmt = self.base_query(include_site=include_site).where(self.model.id == entity_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def first(self, stmt: Select) -> T | None:
        return (await self.session.execute(stmt)).scalars().first()

    # ── Écritures ──────────────────────────────────────────────────────────
    def assign_scope(self, entity: T) -> T:
        """Rattache l'entité à la société active (et refuse toute autre société)."""
        if hasattr(entity, "company_id"):
            current = getattr(entity, "company_id", None)
            if current is None:
                entity.company_id = self.ctx.company_id
            elif self.ctx.company_id is not None and current != self.ctx.company_id:
                raise TenantScopeError("Écriture refusée : l'entité appartient à une autre société")
        return entity

    async def add(self, entity: T) -> T:
        self.assign_scope(entity)
        self.session.add(entity)
        await self.session.flush()
        return entity
