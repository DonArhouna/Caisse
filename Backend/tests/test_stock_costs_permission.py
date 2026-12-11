"""Coûts du stock : permission `stock:view_costs` et masquage côté API.

Un Caissier (stock:view seulement) voit les quantités mais pas le CMUP ni la
valeur. Un rôle qui possède `stock:view_costs` les voit.
"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.core.permissions import DEFAULT_ROLES, expand_permissions
from app.models.organization import Warehouse
from app.models.product import Product
from app.models.supplier import (
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseReceipt,
    Supplier,
    SupplierInvoice,
    SupplierProduct,
)
from app.services.stock import apply_movement
from tests.factories import headers, login_token, make_company, make_role, make_site, make_user


class Ctx:
    def __init__(self, company_id: int, site_id: int, user_id: int = 1):
        self.user = SimpleNamespace(id=user_id)
        self.company_id = company_id
        self.site_id = site_id
        self.is_superuser = True


async def _world(session, code: str):
    company = await make_company(session, code)
    site = await make_site(session, company)
    warehouse = Warehouse(code="WH1", name="Dépôt 1", site_id=site.id)
    session.add(warehouse)
    await session.flush()
    product = Product(
        code=f"{code}-P1",
        company_id=company.id,
        name="Article coût",
        purchase_price=Decimal("100"),
        is_active=True,
    )
    session.add(product)
    await session.flush()
    ctx = Ctx(company.id, site.id, 1)
    await apply_movement(
        session,
        ctx,
        product_id=product.id,
        warehouse_id=warehouse.id,
        movement_type="receipt",
        quantity=Decimal("5"),
        unit_cost=Decimal("100"),
    )
    return company, site, warehouse, product


@pytest.mark.asyncio
async def test_cashier_cannot_see_cost_columns(api_client, db_session):
    company, site, _warehouse, product = await _world(db_session, "COST-NO")
    cashier_permissions = sorted(expand_permissions(list(DEFAULT_ROLES["cashier"]["permissions"])))
    role = await make_role(db_session, "cashier", cashier_permissions, company_id=company.id)
    user = await make_user(db_session, "cashier-cost@test.local", role=role, company=company, site=site)
    token = await login_token(api_client, user.email)

    levels = await api_client.get("/api/v1/stock/levels", headers=headers(token))
    assert levels.status_code == 200, levels.text
    level = levels.json()["items"][0]
    assert level["product_id"] == product.id
    assert "average_cost" not in level
    assert "value" not in level
    assert Decimal(str(level["quantity"])) == Decimal("5")

    movements = await api_client.get("/api/v1/stock/movements", headers=headers(token))
    assert movements.status_code == 200, movements.text
    movement = movements.json()["items"][0]
    assert "unit_cost" not in movement
    assert "value" not in movement

    valuation = await api_client.get("/api/v1/stock/valuation", headers=headers(token))
    assert valuation.status_code == 403, valuation.text
    assert "stock:view_costs" in valuation.json()["detail"]


@pytest.mark.asyncio
async def test_view_costs_permission_shows_cost_columns(api_client, db_session):
    company, site, _warehouse, _product = await _world(db_session, "COST-OK")
    role = await make_role(db_session, "cost_reader", ["stock:view", "stock:view_costs"], company_id=company.id)
    user = await make_user(db_session, "cost-reader@test.local", role=role, company=company, site=site)
    token = await login_token(api_client, user.email)

    levels = await api_client.get("/api/v1/stock/levels", headers=headers(token))
    assert levels.status_code == 200, levels.text
    level = levels.json()["items"][0]
    assert Decimal(str(level["average_cost"])) == Decimal("100")
    assert Decimal(str(level["value"])) == Decimal("500")

    valuation = await api_client.get("/api/v1/stock/valuation", headers=headers(token))
    assert valuation.status_code == 200, valuation.text
    assert Decimal(str(valuation.json()["value"])) == Decimal("500")


async def _purchasing_world(session, code: str):
    """Société + dépôt + article + fournisseur + BC, réception et facture."""
    company, site, warehouse, product = await _world(session, code)
    supplier = Supplier(
        code=f"{code}-SUP",
        company_id=company.id,
        name="Fournisseur coût",
        credit_limit=Decimal("0"),
        outstanding_balance=Decimal("0"),
    )
    session.add(supplier)
    await session.flush()

    order = PurchaseOrder(
        code=f"{code}-BC1",
        supplier_id=supplier.id,
        company_id=company.id,
        site_id=site.id,
        warehouse_id=warehouse.id,
        status="sent",
        subtotal=Decimal("100"),
        total_tax=Decimal("0"),
        total_amount=Decimal("100"),
    )
    session.add(order)
    await session.flush()
    session.add(
        PurchaseOrderLine(
            purchase_order_id=order.id,
            product_id=product.id,
            product_code=product.code,
            quantity=Decimal("1"),
            quantity_received=Decimal("0"),
            unit_price=Decimal("100"),
            tax_rate=Decimal("0"),
            line_total=Decimal("100"),
        )
    )

    receipt = PurchaseReceipt(
        code=f"{code}-RC1",
        purchase_order_id=order.id,
        supplier_id=supplier.id,
        company_id=company.id,
        site_id=site.id,
        warehouse_id=warehouse.id,
        status="validated",
        total_quantity=Decimal("1"),
        total_amount=Decimal("100"),
        total_tax=Decimal("0"),
    )
    session.add(receipt)
    await session.flush()

    session.add(
        SupplierInvoice(
            code=f"{code}-FF1",
            purchase_receipt_id=receipt.id,
            supplier_id=supplier.id,
            company_id=company.id,
            site_id=site.id,
            status="approved",
            subtotal=Decimal("100"),
            total_tax=Decimal("0"),
            total_amount=Decimal("100"),
            paid_amount=Decimal("0"),
            remaining_amount=Decimal("100"),
        )
    )
    session.add(
        SupplierProduct(
            supplier_id=supplier.id,
            product_id=product.id,
            company_id=company.id,
            purchase_price=Decimal("100"),
            is_primary=True,
        )
    )
    await session.flush()
    return company, site, product, supplier


@pytest.mark.asyncio
async def test_cashier_products_hide_purchase_price_and_exports(api_client, db_session):
    company, site, _product, _supplier = await _purchasing_world(db_session, "COST-PROD")
    cashier_permissions = sorted(expand_permissions(list(DEFAULT_ROLES["cashier"]["permissions"])))
    role = await make_role(db_session, "cashier", cashier_permissions, company_id=company.id)
    user = await make_user(db_session, "cashier-cost-prod@test.local", role=role, company=company, site=site)
    token = await login_token(api_client, user.email)

    listing = await api_client.get("/api/v1/products", headers=headers(token))
    assert listing.status_code == 200, listing.text
    assert listing.json()["items"][0]["purchase_price"] is None

    detail = await api_client.get(f"/api/v1/products/{_product.id}", headers=headers(token))
    assert detail.status_code == 200, detail.text
    assert detail.json()["purchase_price"] is None

    # Le Caissier n'a pas `purchases:view` : aucun coût d'achat accessible.
    for path in ("/api/v1/purchase-orders", "/api/v1/receipts", "/api/v1/invoices"):
        response = await api_client.get(path, headers=headers(token))
        assert response.status_code == 403, (path, response.text)

    # Un rôle exportateur sans `stock:view_costs` exporte une colonne vide.
    exporter_role = await make_role(db_session, "exporter", ["products:view", "products:export"], company_id=company.id)
    exporter = await make_user(db_session, "exporter-cost@test.local", role=exporter_role, company=company, site=site)
    exporter_token = await login_token(api_client, exporter.email)
    export = await api_client.get("/api/v1/products/export.csv", headers=headers(exporter_token))
    assert export.status_code == 200, export.text
    rows = export.text.lstrip("\ufeff").splitlines()
    header = rows[0].split(";")
    values = rows[1].split(";")
    assert values[header.index("purchase_price")] == ""


@pytest.mark.asyncio
async def test_purchasing_without_view_costs_hides_prices(api_client, db_session):
    company, site, _product, supplier = await _purchasing_world(db_session, "COST-BUY")
    role = await make_role(
        db_session,
        "buyer",
        ["purchases:view", "suppliers:view", "stock:view", "products:view"],
        company_id=company.id,
    )
    user = await make_user(db_session, "buyer-cost@test.local", role=role, company=company, site=site)
    token = await login_token(api_client, user.email)

    orders = await api_client.get("/api/v1/purchase-orders", headers=headers(token))
    assert orders.status_code == 200, orders.text
    order = orders.json()["items"][0]
    assert order["total_amount"] is None
    assert order["lines"][0]["unit_price"] is None
    assert order["lines"][0]["line_total"] is None

    receipts = await api_client.get("/api/v1/receipts", headers=headers(token))
    assert receipts.status_code == 200, receipts.text
    assert receipts.json()["items"][0]["total_amount"] is None

    invoices = await api_client.get("/api/v1/invoices", headers=headers(token))
    assert invoices.status_code == 200, invoices.text
    invoice = invoices.json()["items"][0]
    assert invoice["subtotal"] is None
    assert invoice["total_amount"] is None

    supplier_detail = await api_client.get(f"/api/v1/suppliers/{supplier.id}", headers=headers(token))
    assert supplier_detail.status_code == 200, supplier_detail.text
    assert supplier_detail.json()["products"][0]["purchase_price"] is None
