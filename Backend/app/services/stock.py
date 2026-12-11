"""Stock : **point d'écriture unique** des quantités, journal, transferts, inventaires.

Invariants :

1. `stock_levels` n'est modifié que par `apply_movement()`, qui écrit dans la
   même transaction la ligne de `stock_movements` correspondante.
2. La ligne de niveau est lue `SELECT ... FOR UPDATE` : deux ventes concurrentes
   sur le même (article, dépôt) sont sérialisées par PostgreSQL. Combiné au
   contrôle de disponibilité, N ventes parallèles ne peuvent jamais dépasser le
   stock (paramètre société `allow_negative_stock` à `false` par défaut).
3. `stock_movements` est immuable (trigger PostgreSQL) : l'historique ne peut
   pas être réécrit.
4. Tous les montants sont en `Decimal` ; le CMUP est recalculé à chaque entrée
   valorisée et les sorties sont valorisées au CMUP courant.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.organization import Company, Site, Warehouse
from app.models.product import Product
from app.models.stock import (
    MOVEMENT_TYPES,
    SIGNED_TYPES,
    StockCount,
    StockCountLine,
    StockLevel,
    StockMovement,
    StockTransfer,
    StockTransferLine,
)
from app.services.numbering import next_document_code

QTY = Decimal("0.001")
COST = Decimal("0.0001")
MONEY = Decimal("0.01")


class StockError(ValueError):
    """Mouvement refusé (type inconnu, quantité nulle, dépôt d'une autre société)."""


class InsufficientStockError(StockError):
    """Sortie refusée : stock disponible insuffisant."""


def q_qty(value: Any) -> Decimal:
    return Decimal(str(value)).quantize(QTY, rounding=ROUND_HALF_UP)


def q_cost(value: Any) -> Decimal:
    return Decimal(str(value)).quantize(COST, rounding=ROUND_HALF_UP)


def q_money(value: Any) -> Decimal:
    return Decimal(str(value)).quantize(MONEY, rounding=ROUND_HALF_UP)


# ── Contexte / validations ────────────────────────────────────────────────


def _company(ctx) -> int:
    if ctx.company_id is None:
        raise StockError("Aucune société active : opération de stock impossible")
    return int(ctx.company_id)


async def _check_warehouse(session: AsyncSession, company_id: int, warehouse_id: int) -> Warehouse:
    warehouse = await session.get(Warehouse, warehouse_id)
    if warehouse is None:
        raise StockError("Dépôt introuvable")
    site = await session.get(Site, warehouse.site_id)
    if site is None or site.company_id != company_id:
        raise StockError("Dépôt d'une autre société")
    return warehouse


async def _allow_negative(session: AsyncSession, company_id: int) -> bool:
    value = await session.scalar(select(Company.allow_negative_stock).where(Company.id == company_id))
    return bool(value)


# ── Écriture unique ───────────────────────────────────────────────────────


async def _lock_level(
    session: AsyncSession, *, company_id: int, site_id: int | None, product_id: int, warehouse_id: int
) -> StockLevel:
    """Crée le niveau s'il n'existe pas, puis le verrouille (`FOR UPDATE`)."""
    await session.execute(
        insert(StockLevel)
        .values(
            company_id=company_id,
            site_id=site_id,
            product_id=product_id,
            warehouse_id=warehouse_id,
            quantity=Decimal("0"),
            quantity_reserved=Decimal("0"),
            average_cost=Decimal("0"),
        )
        .on_conflict_do_nothing()
    )
    stmt = (
        select(StockLevel)
        .where(
            StockLevel.company_id == company_id,
            StockLevel.product_id == product_id,
            StockLevel.warehouse_id == warehouse_id,
            StockLevel.deleted_at.is_(None),
        )
        .with_for_update()
    )
    level = (await session.execute(stmt)).scalar_one_or_none()
    if level is None:  # pragma: no cover - la ligne vient d'être créée
        raise StockError("Niveau de stock introuvable")
    return level


async def apply_movement(
    session: AsyncSession,
    ctx,
    *,
    product_id: int,
    warehouse_id: int,
    movement_type: str,
    quantity: Decimal | float | str,
    unit_cost: Decimal | float | str | None = None,
    source_type: str | None = None,
    source_id: int | None = None,
    reference: str | None = None,
    notes: str | None = None,
    allow_negative: bool | None = None,
    occurred_at: datetime | None = None,
) -> tuple[StockLevel, StockMovement]:
    """Écrit un mouvement **et** met à jour le niveau, sous verrou.

    `quantity` est toujours positive sauf pour `adjustment` et `inventory`, où
    c'est la valeur **signée** de l'écart qui est attendue.
    """
    if movement_type not in MOVEMENT_TYPES:
        raise StockError(f"Type de mouvement inconnu : {movement_type}")

    company_id = _company(ctx)
    warehouse = await _check_warehouse(session, company_id, warehouse_id)
    product = await session.get(Product, product_id)
    if product is None or product.company_id != company_id or product.deleted_at is not None:
        raise StockError("Article introuvable pour cette société")

    raw = q_qty(quantity)
    if raw == 0:
        raise StockError("La quantité d'un mouvement ne peut pas être nulle")

    fixed_sign = SIGNED_TYPES.get(movement_type)
    if fixed_sign is None:
        signed = raw  # ajustement / inventaire : le signe porte le sens
    else:
        if raw <= 0:
            raise StockError("La quantité doit être strictement positive")
        signed = raw * fixed_sign

    level = await _lock_level(
        session,
        company_id=company_id,
        site_id=warehouse.site_id,
        product_id=product_id,
        warehouse_id=warehouse_id,
    )

    before = Decimal(level.quantity or 0)
    after = q_qty(before + signed)

    allowed = await _allow_negative(session, company_id) if allow_negative is None else allow_negative
    if after < 0 and not allowed:
        raise InsufficientStockError(
            f"Stock insuffisant pour {product.code} dans le dépôt {warehouse.code} "
            f"(disponible : {before}, demandé : {abs(signed)})"
        )

    old_avg = Decimal(level.average_cost or 0)
    if signed > 0:
        if unit_cost is not None:
            entry_cost = q_cost(unit_cost)
        elif movement_type in ("adjustment", "inventory") and old_avg > 0:
            # Un ajustement entrant reprend le CMUP courant : il ne le modifie pas.
            entry_cost = old_avg
        else:
            entry_cost = q_cost(product.purchase_price or old_avg or 0)
        total_qty = before + signed
        new_avg = ((before * old_avg) + (signed * entry_cost)) / total_qty if total_qty > 0 else entry_cost
        level.average_cost = q_cost(new_avg)
        applied_cost = entry_cost
    else:
        applied_cost = old_avg  # sortie valorisée au CMUP courant

    level.quantity = after
    await session.flush()

    movement = StockMovement(
        company_id=company_id,
        site_id=warehouse.site_id,
        product_id=product_id,
        warehouse_id=warehouse_id,
        movement_type=movement_type,
        quantity=signed,
        quantity_before=before,
        quantity_after=after,
        unit_cost=applied_cost,
        value=q_money(signed * applied_cost),
        source_type=source_type,
        source_id=source_id,
        reference=reference,
        user_id=ctx.user.id,
        occurred_at=occurred_at or datetime.now(UTC),
        notes=notes,
    )
    session.add(movement)
    await session.flush()
    return level, movement


# ── Lectures ──────────────────────────────────────────────────────────────


async def list_levels(
    session: AsyncSession,
    ctx,
    *,
    warehouse_id: int | None = None,
    search: str | None = None,
    low_stock: bool = False,
    page: int = 1,
    page_size: int = 25,
    sort: str = "name",
    order: str = "asc",
    include_costs: bool = True,
) -> tuple[list[dict[str, Any]], int]:
    company_id = _company(ctx)
    stmt = (
        select(StockLevel, Product, Warehouse)
        .join(Product, Product.id == StockLevel.product_id)
        .join(Warehouse, Warehouse.id == StockLevel.warehouse_id)
        .where(
            StockLevel.company_id == company_id,
            StockLevel.deleted_at.is_(None),
            Product.deleted_at.is_(None),
        )
    )
    if warehouse_id is not None:
        stmt = stmt.where(StockLevel.warehouse_id == warehouse_id)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(or_(Product.code.ilike(pattern), Product.name.ilike(pattern), Product.barcode.ilike(pattern)))
    if low_stock:
        stmt = stmt.where(Product.stock_min.is_not(None), StockLevel.quantity <= Product.stock_min)

    total = int(await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    column = {"name": Product.name, "code": Product.code, "quantity": StockLevel.quantity}.get(sort, Product.name)
    ordering = column.desc() if order.lower() == "desc" else column.asc()
    rows = (await session.execute(stmt.order_by(ordering).offset((page - 1) * page_size).limit(page_size))).all()

    items = [
        {
            "product_id": product.id,
            "product_code": product.code,
            "product_name": product.name,
            "unit_of_measure": product.unit_of_measure,
            "warehouse_id": warehouse.id,
            "warehouse_code": warehouse.code,
            "warehouse_name": warehouse.name,
            "quantity": level.quantity,
            "quantity_reserved": level.quantity_reserved,
            "available": level.available,
            "average_cost": level.average_cost,
            "value": level.value,
            "stock_min": product.stock_min,
            "is_low": bool(product.stock_min is not None and level.quantity <= product.stock_min),
        }
        for level, product, warehouse in rows
    ]
    if not include_costs:
        for item in items:
            item.pop("average_cost", None)
            item.pop("value", None)
    return items, total


async def list_movements(
    session: AsyncSession,
    ctx,
    *,
    product_id: int | None = None,
    warehouse_id: int | None = None,
    movement_type: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = 1,
    page_size: int = 50,
    include_costs: bool = True,
) -> tuple[list[dict[str, Any]], int]:
    company_id = _company(ctx)
    stmt = (
        select(StockMovement, Product, Warehouse)
        .join(Product, Product.id == StockMovement.product_id)
        .join(Warehouse, Warehouse.id == StockMovement.warehouse_id)
        .where(StockMovement.company_id == company_id)
    )
    if product_id is not None:
        stmt = stmt.where(StockMovement.product_id == product_id)
    if warehouse_id is not None:
        stmt = stmt.where(StockMovement.warehouse_id == warehouse_id)
    if movement_type:
        stmt = stmt.where(StockMovement.movement_type == movement_type)
    if date_from:
        stmt = stmt.where(StockMovement.occurred_at >= datetime.combine(date_from, datetime.min.time(), UTC))
    if date_to:
        stmt = stmt.where(
            StockMovement.occurred_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time(), UTC)
        )

    total = int(await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = (
        await session.execute(
            stmt.order_by(StockMovement.occurred_at.desc(), StockMovement.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    items = [
        {
            "id": movement.id,
            "occurred_at": movement.occurred_at,
            "movement_type": movement.movement_type,
            "product_id": product.id,
            "product_code": product.code,
            "product_name": product.name,
            "warehouse_id": warehouse.id,
            "warehouse_code": warehouse.code,
            "quantity": movement.quantity,
            "quantity_before": movement.quantity_before,
            "quantity_after": movement.quantity_after,
            "unit_cost": movement.unit_cost,
            "value": movement.value,
            "source_type": movement.source_type,
            "source_id": movement.source_id,
            "reference": movement.reference,
            "user_id": movement.user_id,
            "notes": movement.notes,
        }
        for movement, product, warehouse in rows
    ]
    if not include_costs:
        for item in items:
            item.pop("unit_cost", None)
            item.pop("value", None)
    return items, total


async def valuation(
    session: AsyncSession,
    ctx,
    *,
    warehouse_id: int | None = None,
    at: date | None = None,
) -> dict[str, Any]:
    """Valorisation du stock (courante ou à une date donnée).

    La valeur d'un mouvement est enregistrée à l'écriture (quantité signée x
    coût appliqué) : la somme des valeurs jusqu'à la date donne donc la
    valorisation historique exacte, sans recalcul approximatif.
    """
    company_id = _company(ctx)
    if at is None:
        value_expr = func.sum(StockLevel.quantity * StockLevel.average_cost)
        stmt = (
            select(
                func.coalesce(func.sum(StockLevel.quantity), 0),
                func.coalesce(value_expr, 0),
            )
            .join(Product, Product.id == StockLevel.product_id)
            .where(
                StockLevel.company_id == company_id,
                StockLevel.deleted_at.is_(None),
                Product.deleted_at.is_(None),
            )
        )
        if warehouse_id is not None:
            stmt = stmt.where(StockLevel.warehouse_id == warehouse_id)
        quantity, value = (await session.execute(stmt)).one()
        return {"at": None, "quantity": q_qty(quantity), "value": q_money(value), "warehouse_id": warehouse_id}

    stmt = select(
        func.coalesce(func.sum(StockMovement.quantity), 0),
        func.coalesce(func.sum(StockMovement.value), 0),
    ).where(
        StockMovement.company_id == company_id,
        StockMovement.occurred_at < datetime.combine(at + timedelta(days=1), datetime.min.time(), UTC),
    )
    if warehouse_id is not None:
        stmt = stmt.where(StockMovement.warehouse_id == warehouse_id)
    quantity, value = (await session.execute(stmt)).one()
    return {"at": at, "quantity": q_qty(quantity), "value": q_money(value), "warehouse_id": warehouse_id}


# ── Transferts ────────────────────────────────────────────────────────────


async def create_transfer(
    session: AsyncSession,
    ctx,
    *,
    from_warehouse_id: int,
    to_warehouse_id: int,
    lines: list[Any],
    notes: str | None = None,
) -> StockTransfer:
    company_id = _company(ctx)
    await _check_warehouse(session, company_id, from_warehouse_id)
    await _check_warehouse(session, company_id, to_warehouse_id)
    if from_warehouse_id == to_warehouse_id:
        raise StockError("Les dépôts source et destination doivent être différents")
    if not lines:
        raise StockError("Un transfert doit contenir au moins une ligne")

    code = await next_document_code(session, company_id=company_id, site_id=ctx.site_id, kind="transfer", prefix="TR")
    transfer = StockTransfer(
        code=code,
        company_id=company_id,
        site_id=ctx.site_id,
        from_warehouse_id=from_warehouse_id,
        to_warehouse_id=to_warehouse_id,
        status="draft",
        notes=notes,
        created_by=ctx.user.id,
    )
    session.add(transfer)
    await session.flush()

    for line in lines:
        await _ensure_product(session, company_id, line.product_id)
        quantity = q_qty(line.quantity)
        if quantity <= 0:
            raise StockError("Quantité de transfert invalide")
        session.add(StockTransferLine(transfer_id=transfer.id, product_id=line.product_id, quantity=quantity))
    await session.flush()
    await session.refresh(transfer, ["lines"])
    return transfer


async def ship_transfer(session: AsyncSession, ctx, transfer: StockTransfer) -> StockTransfer:
    if transfer.status != "draft":
        raise StockError(f"Transfert non expédiable depuis le statut {transfer.status}")
    await session.refresh(transfer, ["lines"])
    for line in transfer.lines:
        level, _ = await apply_movement(
            session,
            ctx,
            product_id=line.product_id,
            warehouse_id=transfer.from_warehouse_id,
            movement_type="transfer_out",
            quantity=line.quantity,
            source_type="stock_transfer",
            source_id=transfer.id,
            reference=transfer.code,
        )
        line.quantity_shipped = line.quantity
        line.unit_cost = level.average_cost
    transfer.status = "shipped"
    transfer.shipped_at = datetime.now(UTC)
    transfer.shipped_by_id = ctx.user.id
    await session.flush()
    return transfer


async def receive_transfer(
    session: AsyncSession, ctx, transfer: StockTransfer, received: dict[int, Decimal] | None = None
) -> StockTransfer:
    """Réception avec écart : seules les quantités reçues entrent en stock."""
    if transfer.status != "shipped":
        raise StockError(f"Transfert non réceptionnable depuis le statut {transfer.status}")
    await session.refresh(transfer, ["lines"])
    for line in transfer.lines:
        quantity = q_qty(received.get(line.id, line.quantity_shipped) if received else line.quantity_shipped)
        if quantity < 0:
            raise StockError("Quantité reçue invalide")
        if quantity > Decimal(line.quantity_shipped):
            raise StockError("La quantité reçue dépasse la quantité expédiée")
        line.quantity_received = quantity
        if quantity > 0:
            await apply_movement(
                session,
                ctx,
                product_id=line.product_id,
                warehouse_id=transfer.to_warehouse_id,
                movement_type="transfer_in",
                quantity=quantity,
                unit_cost=line.unit_cost,
                source_type="stock_transfer",
                source_id=transfer.id,
                reference=transfer.code,
            )
    transfer.status = "received"
    transfer.received_at = datetime.now(UTC)
    transfer.received_by_id = ctx.user.id
    await session.flush()
    return transfer


async def get_transfer(session: AsyncSession, ctx, transfer_id: int) -> StockTransfer | None:
    """Transfert visible par la société du contexte (ou via un super-utilisateur)."""
    stmt = select(StockTransfer).where(StockTransfer.id == transfer_id, StockTransfer.deleted_at.is_(None))
    if ctx.company_id is not None:
        stmt = stmt.where(StockTransfer.company_id == ctx.company_id)
    elif not ctx.is_superuser:
        return None
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_count(session: AsyncSession, ctx, count_id: int) -> StockCount | None:
    stmt = select(StockCount).where(StockCount.id == count_id, StockCount.deleted_at.is_(None))
    if ctx.company_id is not None:
        stmt = stmt.where(StockCount.company_id == ctx.company_id)
    elif not ctx.is_superuser:
        return None
    return (await session.execute(stmt)).scalar_one_or_none()


# ── Inventaire ────────────────────────────────────────────────────────────


async def _ensure_product(session: AsyncSession, company_id: int, product_id: int) -> Product:
    product = await session.get(Product, product_id)
    if product is None or product.company_id != company_id or product.deleted_at is not None:
        raise StockError("Article introuvable pour cette société")
    return product


async def create_count(
    session: AsyncSession, ctx, *, warehouse_id: int, product_ids: list[int] | None = None, notes: str | None = None
) -> StockCount:
    company_id = _company(ctx)
    await _check_warehouse(session, company_id, warehouse_id)

    code = await next_document_code(session, company_id=company_id, site_id=ctx.site_id, kind="count", prefix="INV")
    count = StockCount(
        code=code,
        company_id=company_id,
        site_id=ctx.site_id,
        warehouse_id=warehouse_id,
        status="draft",
        notes=notes,
        created_by=ctx.user.id,
    )
    session.add(count)
    await session.flush()

    levels_stmt = select(StockLevel).where(
        StockLevel.company_id == company_id,
        StockLevel.warehouse_id == warehouse_id,
        StockLevel.deleted_at.is_(None),
    )
    if product_ids:
        levels_stmt = levels_stmt.where(StockLevel.product_id.in_(product_ids))
    levels = list((await session.execute(levels_stmt)).scalars().all())

    if not levels and product_ids:
        # Inventaire d'articles sans niveau existant : quantité attendue nulle.
        for product_id in product_ids:
            await _ensure_product(session, company_id, product_id)
            session.add(
                StockCountLine(
                    count_id=count.id,
                    product_id=product_id,
                    expected_quantity=Decimal("0"),
                    unit_cost=Decimal("0"),
                )
            )
    for level in levels:
        session.add(
            StockCountLine(
                count_id=count.id,
                product_id=level.product_id,
                expected_quantity=level.quantity,
                unit_cost=level.average_cost,
            )
        )
    await session.flush()
    await session.refresh(count, ["lines"])
    return count


async def set_counted_quantities(session: AsyncSession, count: StockCount, entries: list[Any]) -> StockCount:
    if count.status != "draft":
        raise StockError(f"Inventaire non modifiable depuis le statut {count.status}")
    await session.refresh(count, ["lines"])
    by_id = {line.id: line for line in count.lines}
    for entry in entries:
        line = by_id.get(entry.line_id)
        if line is None:
            raise StockError("Ligne d'inventaire inconnue")
        line.counted_quantity = q_qty(entry.counted_quantity)
    await session.flush()
    return count


async def validate_count(session: AsyncSession, ctx, count: StockCount) -> StockCount:
    """Génère les ajustements d'écart (permission `stock:validate` côté route)."""
    if count.status != "draft":
        raise StockError(f"Inventaire déjà traité (statut {count.status})")
    await session.refresh(count, ["lines"])

    for line in count.lines:
        if line.counted_quantity is None:
            continue
        difference = q_qty(line.counted_quantity) - q_qty(line.expected_quantity)
        if difference == 0:
            continue
        await apply_movement(
            session,
            ctx,
            product_id=line.product_id,
            warehouse_id=count.warehouse_id,
            movement_type="inventory",
            quantity=difference,
            unit_cost=line.unit_cost,
            source_type="stock_count",
            source_id=count.id,
            reference=count.code,
            notes="Écart d'inventaire",
        )

    count.status = "validated"
    count.validated_at = datetime.now(UTC)
    count.validated_by_id = ctx.user.id
    await session.flush()
    return count


# ── Alertes et tableau de bord ────────────────────────────────────────────


async def alerts(session: AsyncSession, ctx, *, expiry_days: int = 30) -> dict[str, list[dict[str, Any]]]:
    company_id = _company(ctx)
    totals = (
        select(StockLevel.product_id, func.coalesce(func.sum(StockLevel.quantity), 0).label("quantity"))
        .where(StockLevel.company_id == company_id, StockLevel.deleted_at.is_(None))
        .group_by(StockLevel.product_id)
        .subquery()
    )
    base = (
        select(Product.id, Product.code, Product.name, Product.stock_min, totals.c.quantity, Product.expiry_date)
        .join(totals, totals.c.product_id == Product.id, isouter=True)
        .where(Product.company_id == company_id, Product.deleted_at.is_(None), Product.is_active.is_(True))
    )

    low_rows = (
        await session.execute(
            base.where(
                Product.stock_min.is_not(None),
                func.coalesce(totals.c.quantity, 0) <= Product.stock_min,
            )
        )
    ).all()
    out_rows = (await session.execute(base.where(func.coalesce(totals.c.quantity, 0) <= 0))).all()
    soon = date.today() + timedelta(days=expiry_days)
    expiry_rows = (
        await session.execute(
            base.where(
                Product.tracks_expiry.is_(True),
                Product.expiry_date.is_not(None),
                Product.expiry_date <= soon,
            )
        )
    ).all()

    def serialize(rows):
        return [
            {
                "product_id": row[0],
                "product_code": row[1],
                "product_name": row[2],
                "stock_min": row[3],
                "quantity": q_qty(row[4] or 0),
                "expiry_date": row[5],
            }
            for row in rows
        ]

    return {
        "low_stock": serialize(low_rows),
        "out_of_stock": serialize(out_rows),
        "expiring_soon": serialize(expiry_rows),
    }


async def dashboard(session: AsyncSession, ctx) -> dict[str, Any]:
    company_id = _company(ctx)
    today = datetime.combine(date.today(), datetime.min.time(), UTC)
    totals = (
        await session.execute(
            select(
                func.coalesce(func.sum(StockLevel.quantity), 0),
                func.coalesce(func.sum(StockLevel.quantity * StockLevel.average_cost), 0),
                func.count(StockLevel.id),
            )
            .join(Product, Product.id == StockLevel.product_id)
            .where(
                StockLevel.company_id == company_id,
                StockLevel.deleted_at.is_(None),
                Product.deleted_at.is_(None),
            )
        )
    ).one()
    movements_today = int(
        await session.scalar(
            select(func.count(StockMovement.id)).where(
                StockMovement.company_id == company_id, StockMovement.occurred_at >= today
            )
        )
        or 0
    )
    alerts_data = await alerts(session, ctx)
    return {
        "total_quantity": q_qty(totals[0]),
        "total_value": q_money(totals[1]),
        "tracked_products": int(totals[2]),
        "movements_today": movements_today,
        "low_stock_count": len(alerts_data["low_stock"]),
        "out_of_stock_count": len(alerts_data["out_of_stock"]),
        "expiring_soon_count": len(alerts_data["expiring_soon"]),
    }
