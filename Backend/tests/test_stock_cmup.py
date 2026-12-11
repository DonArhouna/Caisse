"""CMUP : trois entrées valorisées en `Decimal`, sans aucun `float`.

Le coût moyen pondéré est recalculé à chaque entrée, arrondi à 4 décimales
(`Numeric(14, 4)`), et la valorisation du niveau est arrondie à 2 décimales.
"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.models.organization import Company, Site, Warehouse
from app.models.product import Product
from app.models.stock import StockLevel, StockMovement
from app.models.users import User
from app.services.stock import apply_movement
from tests.factories import ensure_currency


class Ctx:
    """Contexte applicatif minimal attendu par le service de stock."""

    def __init__(self, company_id: int, site_id: int, user_id: int = 1):
        self.user = SimpleNamespace(id=user_id)
        self.company_id = company_id
        self.site_id = site_id
        self.is_superuser = True


async def _world(session):
    await ensure_currency(session, "XOF", 0)
    company = Company(code="CMUP-OK", name="CMUP trois entrées", currency_code="XOF", barcode_prefix="20")
    session.add(company)
    await session.flush()
    site = Site(code="S1", name="Site 1", company_id=company.id)
    session.add(site)
    await session.flush()
    warehouse = Warehouse(code="WH1", name="Dépôt 1", site_id=site.id)
    session.add(warehouse)
    await session.flush()
    user = User(
        email="cmup3@test.local",
        full_name="User CMUP test",
        hashed_password="x",
        is_active=True,
    )
    session.add(user)
    await session.flush()
    return company, site, warehouse, user.id


@pytest.mark.asyncio
async def test_cmup_with_three_decimal_entries(db_session):
    company, site, warehouse, user_id = await _world(db_session)
    product = Product(
        code="CMUP-3",
        company_id=company.id,
        name="Article CMUP trois entrées",
        purchase_price=Decimal("1000"),
        sale_price=Decimal("1500"),
        is_active=True,
    )
    db_session.add(product)
    await db_session.flush()
    ctx = Ctx(company.id, site.id, user_id)

    entries = [
        (Decimal("7.5"), Decimal("1000.25")),
        (Decimal("3.25"), Decimal("1200.10")),
        (Decimal("2.125"), Decimal("999.99")),
    ]
    for quantity, cost in entries:
        await apply_movement(
            db_session,
            ctx,
            product_id=product.id,
            warehouse_id=warehouse.id,
            movement_type="receipt",
            quantity=quantity,
            unit_cost=cost,
        )

    level = (await db_session.execute(select(StockLevel).where(StockLevel.product_id == product.id))).scalar_one()
    assert isinstance(level.quantity, Decimal)
    assert isinstance(level.average_cost, Decimal)
    assert level.quantity == Decimal("12.875")
    # (7,5 x 1000,25 + 3,25 x 1200,10) / 10,75 = 1060,6698
    # (10,75 x 1060,6698 + 2,125 x 999,99) / 12,875 = 1050,6547
    assert level.average_cost == Decimal("1050.6547")
    assert level.value == Decimal("13527.18")

    movements = (
        (
            await db_session.execute(
                select(StockMovement).where(StockMovement.product_id == product.id).order_by(StockMovement.id)
            )
        )
        .scalars()
        .all()
    )
    assert [m.quantity_after for m in movements] == [Decimal("7.5"), Decimal("10.75"), Decimal("12.875")]
    assert [m.unit_cost for m in movements] == [
        Decimal("1000.2500"),
        Decimal("1200.1000"),
        Decimal("999.9900"),
    ]
    assert all(isinstance(m.value, Decimal) for m in movements)


@pytest.mark.asyncio
async def test_incoming_adjustment_keeps_current_cmup(db_session):
    """Un ajustement entrant sans coût reprend le CMUP courant : il ne le change pas."""
    company, site, warehouse, user_id = await _world(db_session)
    product = Product(
        code="CMUP-ADJ",
        company_id=company.id,
        name="Article ajustement CMUP",
        purchase_price=Decimal("999"),
        sale_price=Decimal("1500"),
        is_active=True,
    )
    db_session.add(product)
    await db_session.flush()
    ctx = Ctx(company.id, site.id, user_id)

    await apply_movement(
        db_session,
        ctx,
        product_id=product.id,
        warehouse_id=warehouse.id,
        movement_type="receipt",
        quantity=Decimal("10"),
        unit_cost=Decimal("1000"),
    )
    await apply_movement(
        db_session,
        ctx,
        product_id=product.id,
        warehouse_id=warehouse.id,
        movement_type="receipt",
        quantity=Decimal("10"),
        unit_cost=Decimal("1200"),
    )
    level = (await db_session.execute(select(StockLevel).where(StockLevel.product_id == product.id))).scalar_one()
    assert level.average_cost == Decimal("1100.0000")

    _, movement = await apply_movement(
        db_session,
        ctx,
        product_id=product.id,
        warehouse_id=warehouse.id,
        movement_type="adjustment",
        quantity=Decimal("5"),
    )

    # Le mouvement est valorisé au CMUP courant, et le CMUP reste inchangé.
    assert movement.unit_cost == Decimal("1100.0000")
    assert movement.value == Decimal("5500.00")
    assert level.quantity == Decimal("25")
    assert level.average_cost == Decimal("1100.0000")
