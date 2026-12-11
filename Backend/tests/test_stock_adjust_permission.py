"""Permission dédiée `stock:adjust` : l'ajustement manuel est refusé sans elle.

`stock:create` couvre les transferts et les inventaires ; l'ajustement direct
d'une quantité (qui contourne un comptage) exige `stock:adjust`.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models.organization import Warehouse
from app.models.product import Product
from app.models.stock import StockMovement
from tests.factories import headers, login_token, make_company, make_role, make_site, make_user


async def _world(session, code: str):
    company = await make_company(session, code)
    site = await make_site(session, company)
    warehouse = Warehouse(code="WH1", name="Dépôt 1", site_id=site.id)
    session.add(warehouse)
    await session.flush()
    product = Product(
        code=f"{code}-P1",
        company_id=company.id,
        name="Article ajustement",
        purchase_price=Decimal("100"),
        is_active=True,
    )
    session.add(product)
    await session.flush()
    return company, site, warehouse, product


@pytest.mark.asyncio
async def test_adjustment_is_forbidden_without_stock_adjust(api_client, db_session):
    company, site, warehouse, product = await _world(db_session, "ADJ-NO")
    role = await make_role(db_session, "stock_creator", ["stock:view", "stock:create"], company_id=company.id)
    user = await make_user(db_session, "adj-no-perm@test.local", role=role, company=company, site=site)
    token = await login_token(api_client, user.email)

    response = await api_client.post(
        "/api/v1/stock/adjustments",
        json={"product_id": product.id, "warehouse_id": warehouse.id, "quantity": 5, "notes": "Sans permission"},
        headers=headers(token),
    )

    assert response.status_code == 403, response.text
    assert "stock:adjust" in response.json()["detail"]
    # Aucun mouvement n'a été écrit.
    movements = (
        (await db_session.execute(select(StockMovement).where(StockMovement.product_id == product.id))).scalars().all()
    )
    assert movements == []


@pytest.mark.asyncio
async def test_adjustment_is_allowed_with_stock_adjust(api_client, db_session):
    company, site, warehouse, product = await _world(db_session, "ADJ-OK")
    role = await make_role(db_session, "stock_adjuster", ["stock:view", "stock:adjust"], company_id=company.id)
    user = await make_user(db_session, "adj-perm@test.local", role=role, company=company, site=site)
    token = await login_token(api_client, user.email)

    response = await api_client.post(
        "/api/v1/stock/adjustments",
        json={"product_id": product.id, "warehouse_id": warehouse.id, "quantity": 5, "notes": "Avec permission"},
        headers=headers(token),
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert Decimal(str(body["quantity_after"])) == Decimal("5")
    movement = (
        await db_session.execute(select(StockMovement).where(StockMovement.product_id == product.id))
    ).scalar_one()
    assert movement.movement_type == "adjustment"
    assert movement.reference == "Avec permission"
