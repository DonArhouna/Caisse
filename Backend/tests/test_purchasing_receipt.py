"""Réception fournisseur : validation atomique (stock + CMUP + statut du BC).

Le test vérifie qu'une réception dont la **deuxième** ligne échoue ne laisse
aucune trace : ni mouvement de stock, ni niveau, ni CMUP, ni quantité reçue,
ni changement de statut du bon de commande.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.database import get_session
from app.main import app
from app.models.organization import Company, Site, Warehouse
from app.models.product import Product
from app.models.stock import StockLevel, StockMovement
from app.models.supplier import PurchaseOrder, PurchaseReceipt, Supplier
from app.models.users import User
from app.services.purchasing import (
    PurchaseError,
    create_purchase_order,
    create_receipt,
    transition_purchase_order,
    validate_receipt,
)
from app.services.stock import StockError
from tests.factories import ensure_currency, make_company, make_role, make_site, make_user


class Ctx:
    """Contexte applicatif minimal attendu par les services d'achat et de stock."""

    def __init__(self, company_id: int, site_id: int, user_id: int = 1):
        self.user = SimpleNamespace(id=user_id)
        self.company_id = company_id
        self.site_id = site_id
        self.is_superuser = True


async def _world(session):
    await ensure_currency(session, "XOF", 0)
    company = Company(code="ATOM-OK", name="Achats atomiques", currency_code="XOF", barcode_prefix="20")
    session.add(company)
    await session.flush()
    site = Site(code="S1", name="Site 1", company_id=company.id)
    session.add(site)
    await session.flush()
    warehouse = Warehouse(code="WH1", name="Dépôt 1", site_id=site.id)
    session.add(warehouse)
    await session.flush()
    user = User(
        email="achats@test.local",
        full_name="User achats test",
        hashed_password="x",
        is_active=True,
    )
    session.add(user)
    await session.flush()
    return company, site, warehouse, user.id


@pytest.mark.asyncio
async def test_receipt_validation_rolls_back_everything_when_one_line_fails(db_session):
    company, site, warehouse, user_id = await _world(db_session)
    supplier = Supplier(code="SUP-ATOM", company_id=company.id, name="Fournisseur atomique")
    first = Product(
        code="ATOM-001", company_id=company.id, name="Article 1", purchase_price=Decimal("100"), is_active=True
    )
    second = Product(
        code="ATOM-002", company_id=company.id, name="Article 2", purchase_price=Decimal("200"), is_active=True
    )
    db_session.add_all([supplier, first, second])
    await db_session.flush()
    ctx = Ctx(company.id, site.id, user_id)
    first_id, second_id = first.id, second.id

    order = await create_purchase_order(
        db_session,
        ctx,
        SimpleNamespace(
            supplier_id=supplier.id,
            warehouse_id=warehouse.id,
            reference=None,
            notes=None,
            expected_at=None,
            lines=[
                SimpleNamespace(
                    product_id=first_id,
                    quantity=Decimal("5"),
                    unit_price=Decimal("100"),
                    tax_rate=Decimal("0"),
                    description=None,
                ),
                SimpleNamespace(
                    product_id=second_id,
                    quantity=Decimal("4"),
                    unit_price=Decimal("200"),
                    tax_rate=Decimal("0"),
                    description=None,
                ),
            ],
        ),
    )
    await db_session.refresh(order, ["lines"])
    receipt = await create_receipt(
        db_session,
        ctx,
        order,
        SimpleNamespace(
            notes=None,
            lines=[
                SimpleNamespace(purchase_order_line_id=order.lines[0].id, quantity_received=Decimal("5")),
                SimpleNamespace(purchase_order_line_id=order.lines[1].id, quantity_received=Decimal("4")),
            ],
        ),
    )
    await db_session.refresh(receipt, ["lines"])
    # Une réception ne se valide que sur un BC envoyé (ou partiellement reçu).
    order = await transition_purchase_order(db_session, ctx, order, "sent")
    receipt_id, order_id = receipt.id, order.id
    # Le bon de commande et la réception existent avant la validation.
    await db_session.commit()

    # La 2e ligne échoue : l'article est supprimé entre la saisie et la validation.
    second.deleted_at = datetime.now(UTC)
    await db_session.commit()

    with pytest.raises(StockError, match="Article introuvable"):
        await validate_receipt(db_session, ctx, receipt)

    # La 1re ligne a bien été écrite avant l'échec de la 2e : la transaction est partielle.
    partial = (
        (
            await db_session.execute(
                select(StockMovement).where(
                    StockMovement.source_type == "purchase_receipt",
                    StockMovement.source_id == receipt_id,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(partial) == 1
    assert partial[0].product_id == first_id

    # Rollback total : plus rien de la réception validée.
    await db_session.rollback()

    movements = (
        (
            await db_session.execute(
                select(StockMovement).where(
                    StockMovement.source_type == "purchase_receipt",
                    StockMovement.source_id == receipt_id,
                )
            )
        )
        .scalars()
        .all()
    )
    assert movements == []
    levels = (
        (await db_session.execute(select(StockLevel).where(StockLevel.product_id.in_([first_id, second_id]))))
        .scalars()
        .all()
    )
    assert levels == []

    stored_receipt = await db_session.get(PurchaseReceipt, receipt_id)
    assert stored_receipt.status == "draft"
    assert stored_receipt.received_at is None

    stored_order = await db_session.get(PurchaseOrder, order_id)
    await db_session.refresh(stored_order, ["lines"])
    assert stored_order.status == "sent"
    assert [line.quantity_received for line in stored_order.lines] == [Decimal("0"), Decimal("0")]


async def _sent_order(session, ctx, supplier, warehouse, product, quantity=Decimal("5")):
    order = await create_purchase_order(
        session,
        ctx,
        SimpleNamespace(
            supplier_id=supplier.id,
            warehouse_id=warehouse.id,
            reference=None,
            notes=None,
            expected_at=None,
            lines=[
                SimpleNamespace(
                    product_id=product.id,
                    quantity=quantity,
                    unit_price=Decimal("100"),
                    tax_rate=Decimal("0"),
                    description=None,
                )
            ],
        ),
    )
    await session.refresh(order, ["lines"])
    return await transition_purchase_order(session, ctx, order, "sent")


@pytest.mark.asyncio
async def test_receipt_cannot_exceed_ordered_quantity(db_session):
    company, site, warehouse, user_id = await _world(db_session)
    supplier = Supplier(code="SUP-OVER", company_id=company.id, name="Fournisseur sur-réception")
    product = Product(code="OVER-001", company_id=company.id, name="Article sur-réception", is_active=True)
    db_session.add_all([supplier, product])
    await db_session.flush()
    ctx = Ctx(company.id, site.id, user_id)
    order = await _sent_order(db_session, ctx, supplier, warehouse, product, Decimal("5"))

    with pytest.raises(PurchaseError, match="restant dû"):
        await create_receipt(
            db_session,
            ctx,
            order,
            SimpleNamespace(
                notes=None,
                lines=[SimpleNamespace(purchase_order_line_id=order.lines[0].id, quantity_received=Decimal("6"))],
            ),
        )

    assert (
        await db_session.execute(select(StockMovement).where(StockMovement.product_id == product.id))
    ).scalars().all() == []


@pytest.mark.asyncio
async def test_partial_receipt_sets_order_partially_received(db_session):
    company, site, warehouse, user_id = await _world(db_session)
    supplier = Supplier(code="SUP-PART", company_id=company.id, name="Fournisseur partiel")
    product = Product(code="PART-001", company_id=company.id, name="Article partiel", is_active=True)
    db_session.add_all([supplier, product])
    await db_session.flush()
    ctx = Ctx(company.id, site.id, user_id)
    order = await _sent_order(db_session, ctx, supplier, warehouse, product, Decimal("5"))

    receipt = await create_receipt(
        db_session,
        ctx,
        order,
        SimpleNamespace(
            notes=None,
            lines=[SimpleNamespace(purchase_order_line_id=order.lines[0].id, quantity_received=Decimal("3"))],
        ),
    )
    await validate_receipt(db_session, ctx, receipt)

    stored_order = await db_session.get(PurchaseOrder, order.id)
    await db_session.refresh(stored_order, ["lines"])
    assert stored_order.status == "partially_received"
    assert stored_order.lines[0].quantity_received == Decimal("3")

    level = (await db_session.execute(select(StockLevel).where(StockLevel.product_id == product.id))).scalar_one()
    assert level.quantity == Decimal("3")


@pytest.mark.asyncio
async def test_http_receipt_validation_is_atomic_with_real_commit(migrated_test_database):
    """Validation par l'endpoint HTTP, avec commits réels sur la base de test.

    La première ligne serait valide, la seconde échoue : la réponse est 4xx et
    rien n'est écrit (journal, niveau de stock, réception, bon de commande).
    """
    engine = create_async_engine(migrated_test_database, poolclass=NullPool)
    ids: dict[str, int] = {}
    try:
        async with AsyncSession(engine, expire_on_commit=False) as setup:
            company = await make_company(setup, "HTTP-ATOM")
            site = await make_site(setup, company)
            warehouse = Warehouse(code="WH1", name="Dépôt 1", site_id=site.id)
            setup.add(warehouse)
            await setup.flush()
            role = await make_role(
                setup,
                "http_receiver",
                ["purchases:view", "purchases:create", "purchases:update", "stock:validate"],
                company_id=company.id,
            )
            user = await make_user(setup, "http-atomic@test.local", role=role, company=company, site=site)
            supplier = Supplier(code="SUP-HTTP", company_id=company.id, name="Fournisseur HTTP")
            first = Product(code="HTTP-001", company_id=company.id, name="Article 1", is_active=True)
            second = Product(code="HTTP-002", company_id=company.id, name="Article 2", is_active=True)
            setup.add_all([supplier, first, second])
            await setup.flush()

            ctx = Ctx(company.id, site.id, user.id)
            order = await create_purchase_order(
                setup,
                ctx,
                SimpleNamespace(
                    supplier_id=supplier.id,
                    warehouse_id=warehouse.id,
                    reference=None,
                    notes=None,
                    expected_at=None,
                    lines=[
                        SimpleNamespace(
                            product_id=first.id,
                            quantity=Decimal("5"),
                            unit_price=Decimal("100"),
                            tax_rate=Decimal("0"),
                            description=None,
                        ),
                        SimpleNamespace(
                            product_id=second.id,
                            quantity=Decimal("4"),
                            unit_price=Decimal("200"),
                            tax_rate=Decimal("0"),
                            description=None,
                        ),
                    ],
                ),
            )
            await setup.refresh(order, ["lines"])
            order = await transition_purchase_order(setup, ctx, order, "sent")
            receipt = await create_receipt(
                setup,
                ctx,
                order,
                SimpleNamespace(
                    notes=None,
                    lines=[
                        SimpleNamespace(purchase_order_line_id=order.lines[0].id, quantity_received=Decimal("5")),
                        SimpleNamespace(purchase_order_line_id=order.lines[1].id, quantity_received=Decimal("4")),
                    ],
                ),
            )
            await setup.commit()
            ids = {
                "company": company.id,
                "site": site.id,
                "warehouse": warehouse.id,
                "user": user.id,
                "role": role.id,
                "supplier": supplier.id,
                "first": first.id,
                "second": second.id,
                "order": order.id,
                "receipt": receipt.id,
            }

        # La deuxième ligne échoue : article supprimé entre la saisie et la validation.
        async with AsyncSession(engine, expire_on_commit=False) as session:
            product = await session.get(Product, ids["second"])
            product.deleted_at = datetime.now(UTC)
            await session.commit()

        async def _override_session():
            async with AsyncSession(engine, expire_on_commit=False) as session:
                yield session

        app.dependency_overrides[get_session] = _override_session
        try:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as ac:
                login = await ac.post(
                    "/api/v1/auth/login",
                    json={"email": "http-atomic@test.local", "password": "MotDePasse@2026!"},
                )
                assert login.status_code == 200, login.text
                token = login.json()["access_token"]
                response = await ac.post(
                    f"/api/v1/receipts/{ids['receipt']}/validate",
                    headers={"Authorization": f"Bearer {token}"},
                )
        finally:
            app.dependency_overrides.pop(get_session, None)

        assert 400 <= response.status_code < 500, response.text

        async with AsyncSession(engine, expire_on_commit=False) as check:
            movements = (
                (
                    await check.execute(
                        select(StockMovement).where(
                            StockMovement.source_type == "purchase_receipt",
                            StockMovement.source_id == ids["receipt"],
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert movements == []
            levels = (
                (
                    await check.execute(
                        select(StockLevel).where(StockLevel.product_id.in_([ids["first"], ids["second"]]))
                    )
                )
                .scalars()
                .all()
            )
            assert levels == []
            receipt = await check.get(PurchaseReceipt, ids["receipt"])
            assert receipt.status == "draft"
            assert receipt.received_at is None
            order = await check.get(PurchaseOrder, ids["order"])
            await check.refresh(order, ["lines"])
            assert order.status == "sent"
            assert [line.quantity_received for line in order.lines] == [Decimal("0"), Decimal("0")]
    finally:
        async with AsyncSession(engine, expire_on_commit=False) as cleanup:
            if ids:
                params = ids
                for statement in (
                    "DELETE FROM refresh_tokens WHERE user_id = :user",
                    "DELETE FROM login_history WHERE user_id = :user",
                    "DELETE FROM audit_entries WHERE actor_user_id = :user",
                    "DELETE FROM purchase_receipt_lines WHERE receipt_id = :receipt",
                    "DELETE FROM purchase_receipts WHERE id = :receipt",
                    "DELETE FROM purchase_order_lines WHERE purchase_order_id = :order",
                    "DELETE FROM purchase_orders WHERE id = :order",
                    "DELETE FROM stock_levels WHERE company_id = :company",
                    "DELETE FROM stock_movements WHERE company_id = :company",
                    "DELETE FROM products WHERE company_id = :company",
                    "DELETE FROM suppliers WHERE company_id = :company",
                    "DELETE FROM user_roles WHERE user_id = :user",
                    "DELETE FROM role_permissions WHERE role_id = :role",
                    "DELETE FROM roles WHERE id = :role",
                    "DELETE FROM users WHERE id = :user",
                    "DELETE FROM numbering_series WHERE company_id = :company OR site_id = :site",
                    "DELETE FROM warehouses WHERE id = :warehouse",
                    "DELETE FROM sites WHERE id = :site",
                    "DELETE FROM companies WHERE id = :company",
                ):
                    await cleanup.execute(text(statement), params)
                await cleanup.commit()
        await engine.dispose()
