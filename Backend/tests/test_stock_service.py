"""Stock : écriture unique, CMUP, transferts, inventaires, alertes, immuabilité."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from app.models.organization import Company, Currency, Site, Warehouse
from app.models.product import Product
from app.models.stock import StockLevel, StockMovement
from app.models.users import User
from app.services.stock import (
    InsufficientStockError,
    apply_movement,
    create_count,
    create_transfer,
    receive_transfer,
    ship_transfer,
    validate_count,
    valuation,
)
from app.services.stock import (
    dashboard as compute_dashboard,
)


async def _world(session):
    """Société/site/dépôt de test ; à supprimer en fin de test."""
    session.add(Currency(code="XOF", name="XOF", symbol="FCFA", decimals=0))
    company = Company(code="STOCK-OK", name="Stock OK", currency_code="XOF", barcode_prefix="20")
    session.add(company)
    await session.flush()
    site = Site(code="S1", name="Site 1", company_id=company.id)
    session.add(site)
    await session.flush()
    warehouse = Warehouse(code="WH1", name="Dépôt 1", site_id=site.id)
    session.add(warehouse)
    await session.flush()
    user = User(
        email="stock@test.local",
        full_name="User stock test",
        hashed_password="x",
        is_active=True,
    )
    session.add(user)
    await session.flush()
    return company, site, warehouse, user.id


class Ctx:
    def __init__(self, company_id: int, site_id: int, user_id: int = 1):
        self.user = SimpleNamespace(id=user_id)
        self.company_id = company_id
        self.site_id = site_id
        self.is_superuser = True


async def _level(session, product_id: int, warehouse_id: int) -> StockLevel:
    return (
        await session.execute(
            select(StockLevel).where(StockLevel.product_id == product_id, StockLevel.warehouse_id == warehouse_id)
        )
    ).scalar_one()


async def _cleanup(session, *models) -> None:
    # Aucun nettoyage necessaire : la fixture db_session annule la transaction
    # externe en fin de test, ce qui invalide toutes les ecritures (y compris
    # le journal append-only). Le DELETE/TRUNCATE ici echecait car le trigger
    # interdit de supprimer des mouvements references par les produits.
    return None


@pytest.mark.asyncio
async def test_cmup_and_movements_are_consistent(db_session):
    company, site, warehouse, _user_id = await _world(db_session)
    product = Product(
        code="CMUP-001",
        company_id=company.id,
        name="Article CMUP",
        purchase_price=Decimal("1000"),
        sale_price=Decimal("1500"),
        is_active=True,
    )
    db_session.add(product)
    await db_session.flush()
    ctx = Ctx(company.id, site.id, _user_id)
    product_id, warehouse_id = product.id, warehouse.id

    # 10 unités à 1000, puis 10 à 1200 → CMUP 1100.
    await apply_movement(
        db_session,
        ctx,
        product_id=product_id,
        warehouse_id=warehouse_id,
        movement_type="receipt",
        quantity=Decimal("10"),
        unit_cost=Decimal("1000"),
    )
    await apply_movement(
        db_session,
        ctx,
        product_id=product_id,
        warehouse_id=warehouse_id,
        movement_type="receipt",
        quantity=Decimal("10"),
        unit_cost=Decimal("1200"),
    )
    level = await _level(db_session, product_id, warehouse_id)
    assert level.quantity == Decimal("20")
    assert level.average_cost == Decimal("1100.0000")
    assert level.value == Decimal("22000.00")

    # Sortie valorisée au CMUP (5 unités à 1100).
    _, movement = await apply_movement(
        db_session,
        ctx,
        product_id=product_id,
        warehouse_id=warehouse_id,
        movement_type="sale",
        quantity=Decimal("5"),
    )
    assert movement.unit_cost == Decimal("1100.0000")
    assert movement.value == Decimal("-5500.00")
    assert (movement.quantity_before, movement.quantity_after) == (Decimal("20"), Decimal("15"))

    # Valorisation courante : 15 x 1100.
    current = await valuation(db_session, ctx)
    assert current["value"] == Decimal("16500.00")
    assert current["quantity"] == Decimal("15")

    moves = (
        (
            await db_session.execute(
                select(StockMovement).where(StockMovement.product_id == product_id).order_by(StockMovement.id)
            )
        )
        .scalars()
        .all()
    )
    assert [m.quantity_after for m in moves[:2]] == [Decimal("10"), Decimal("20")]
    assert moves[-1].quantity_before == Decimal("20")

    await _cleanup(
        db_session,
        Product.__table__,
        Warehouse.__table__,
        Site.__table__,
        Company.__table__,
        Currency.__table__,
    )


@pytest.mark.asyncio
async def test_negative_stock_refused_by_default(db_session):
    company, site, warehouse, _user_id = await _world(db_session)
    product = Product(
        code="NEG-001",
        company_id=company.id,
        name="Article négatif",
        purchase_price=Decimal("100"),
        is_active=True,
    )
    db_session.add(product)
    await db_session.flush()
    ctx = Ctx(company.id, site.id, _user_id)

    with pytest.raises(InsufficientStockError):
        await apply_movement(
            db_session,
            ctx,
            product_id=product.id,
            warehouse_id=warehouse.id,
            movement_type="sale",
            quantity=Decimal("1"),
        )
    await db_session.rollback()
    assert (
        await db_session.execute(select(StockLevel).where(StockLevel.product_id == product.id))
    ).scalar_one_or_none() is None

    await _cleanup(
        db_session,
        Product.__table__,
        Warehouse.__table__,
        Site.__table__,
        Company.__table__,
        Currency.__table__,
    )


@pytest.mark.asyncio
async def test_transfer_with_discrepancy(db_session):
    company, site, warehouse, _user_id = await _world(db_session)
    other = Warehouse(code="WH2", name="Dépôt 2", site_id=site.id)
    db_session.add(other)
    await db_session.flush()
    product = Product(
        code="TR-001",
        company_id=company.id,
        name="Article transfert",
        purchase_price=Decimal("200"),
        is_active=True,
    )
    db_session.add(product)
    await db_session.flush()
    ctx = Ctx(company.id, site.id, _user_id)
    product_id, source_id, target_id = product.id, warehouse.id, other.id

    await apply_movement(
        db_session,
        ctx,
        product_id=product_id,
        warehouse_id=source_id,
        movement_type="receipt",
        quantity=Decimal("10"),
        unit_cost=Decimal("200"),
    )

    transfer = await create_transfer(
        db_session,
        ctx,
        from_warehouse_id=source_id,
        to_warehouse_id=target_id,
        lines=[SimpleNamespace(product_id=product_id, quantity=Decimal("6"))],
    )
    await db_session.refresh(transfer, ["lines"])
    assert transfer.status == "draft"
    transfer = await ship_transfer(db_session, ctx, transfer)
    assert transfer.status == "shipped"
    assert transfer.lines[0].quantity_shipped == Decimal("6")

    # Réception partielle (4 sur 6) : écart de 2.
    transfer = await receive_transfer(db_session, ctx, transfer, {transfer.lines[0].id: Decimal("4")})
    assert transfer.status == "received"
    assert transfer.lines[0].quantity_received == Decimal("4")
    assert transfer.lines[0].discrepancy == Decimal("2")

    src = await _level(db_session, product_id, source_id)
    dst = await _level(db_session, product_id, target_id)
    assert src.quantity == Decimal("4")
    assert dst.quantity == Decimal("4")

    movements = (
        (await db_session.execute(select(StockMovement).where(StockMovement.product_id == product_id))).scalars().all()
    )
    assert {"receipt", "transfer_out", "transfer_in"} <= {m.movement_type for m in movements}

    await _cleanup(
        db_session,
        Product.__table__,
        Warehouse.__table__,
        Site.__table__,
        Company.__table__,
        Currency.__table__,
    )


@pytest.mark.asyncio
async def test_inventory_validated_generates_adjustment(db_session):
    company, site, warehouse, _user_id = await _world(db_session)
    product = Product(
        code="INV-001",
        company_id=company.id,
        name="Article inventaire",
        purchase_price=Decimal("300"),
        is_active=True,
    )
    db_session.add(product)
    await db_session.flush()
    ctx = Ctx(company.id, site.id, _user_id)
    product_id, warehouse_id = product.id, warehouse.id

    await apply_movement(
        db_session,
        ctx,
        product_id=product_id,
        warehouse_id=warehouse_id,
        movement_type="receipt",
        quantity=Decimal("10"),
        unit_cost=Decimal("300"),
    )

    count = await create_count(db_session, ctx, warehouse_id=warehouse_id)
    await db_session.refresh(count, ["lines"])
    assert len(count.lines) == 1
    line = count.lines[0]
    assert line.expected_quantity == Decimal("10")
    line.counted_quantity = Decimal("8")
    db_session.add(line)
    await db_session.flush()

    count = await validate_count(db_session, ctx, count)
    assert count.status == "validated"
    assert count.validated_by_id == _user_id

    level = await _level(db_session, product_id, warehouse_id)
    assert level.quantity == Decimal("8")

    inventory = [
        m
        for m in (await db_session.execute(select(StockMovement).where(StockMovement.product_id == product_id)))
        .scalars()
        .all()
        if m.movement_type == "inventory"
    ]
    assert len(inventory) == 1
    assert inventory[0].quantity == Decimal("-2")
    assert inventory[0].reference == count.code

    await _cleanup(
        db_session,
        Product.__table__,
        Warehouse.__table__,
        Site.__table__,
        Company.__table__,
        Currency.__table__,
    )


@pytest.mark.asyncio
async def test_alerts_and_dashboard(db_session):
    company, site, warehouse, _user_id = await _world(db_session)
    low = Product(
        code="ALT-001",
        company_id=company.id,
        name="Article alerte",
        purchase_price=Decimal("50"),
        stock_min=Decimal("10"),
        is_active=True,
    )
    out = Product(
        code="ALT-002", company_id=company.id, name="Article en rupture", purchase_price=Decimal("50"), is_active=True
    )
    soon = Product(
        code="ALT-003",
        company_id=company.id,
        name="Article périmé",
        purchase_price=Decimal("50"),
        tracks_expiry=True,
        expiry_date=date.today() + timedelta(days=5),
        is_active=True,
    )
    db_session.add_all([low, out, soon])
    await db_session.flush()
    ctx = Ctx(company.id, site.id, _user_id)

    await apply_movement(
        db_session,
        ctx,
        product_id=low.id,
        warehouse_id=warehouse.id,
        movement_type="receipt",
        quantity=Decimal("10"),
        unit_cost=Decimal("50"),
    )

    from app.services.stock import alerts as compute_alerts

    data = await compute_alerts(db_session, ctx, expiry_days=30)
    assert "ALT-001" in {row["product_code"] for row in data["low_stock"]}
    assert "ALT-002" in {row["product_code"] for row in data["out_of_stock"]}
    assert "ALT-003" in {row["product_code"] for row in data["expiring_soon"]}

    summary = await compute_dashboard(db_session, ctx)
    assert summary["movements_today"] == 1
    assert summary["total_value"] == Decimal("500.00")

    await _cleanup(
        db_session,
        Product.__table__,
        Warehouse.__table__,
        Site.__table__,
        Company.__table__,
        Currency.__table__,
    )


@pytest.mark.asyncio
async def test_movements_are_immutable_by_db_trigger(db_session):
    """Le trigger PostgreSQL interdit UPDATE / DELETE sur stock_movements."""
    company, site, warehouse, _user_id = await _world(db_session)
    product = Product(
        code="IMM-001",
        company_id=company.id,
        name="Article immuable",
        purchase_price=Decimal("100"),
        is_active=True,
    )
    db_session.add(product)
    await db_session.flush()
    ctx = Ctx(company.id, site.id, _user_id)
    await apply_movement(
        db_session,
        ctx,
        product_id=product.id,
        warehouse_id=warehouse.id,
        movement_type="receipt",
        quantity=Decimal("3"),
        unit_cost=Decimal("100"),
    )
    await db_session.flush()
    movement_id = (await db_session.execute(select(StockMovement))).scalars().first().id

    with pytest.raises(Exception) as excinfo:
        await db_session.execute(text(f"UPDATE stock_movements SET quantity = 99 WHERE id = {movement_id}"))
        await db_session.commit()
    await db_session.rollback()
    message = str(excinfo.value).lower()
    # Le trigger PostgreSQL refuse tout UPDATE/DELETE avec un message français.
    assert "append-only" in message or "interdit" in message or "immutable" in message
    assert "update" in message

    await _cleanup(
        db_session,
        Product.__table__,
        Warehouse.__table__,
        Site.__table__,
        Company.__table__,
        Currency.__table__,
    )
