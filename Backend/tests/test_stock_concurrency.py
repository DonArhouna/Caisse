"""Taux de passation avec concurrence : N transactions concurrentes, 1 session chacune.

Chaque tâche ouvre sa **propre connexion et sa propre session** (`NullPool`, aucune
session de test partagée), comme N requêtes HTTP simultanées sur le même article et
le même dépôt. L'invariant testé : les sorties ne peuvent pas dépasser le stock,
et la somme des mouvements correspond exactement aux ventes acceptées.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.models.organization import Company, Currency, Site, Warehouse
from app.models.product import Product
from app.models.stock import StockLevel, StockMovement
from app.models.users import User
from app.services.stock import InsufficientStockError, apply_movement

PARALLEL = 20  # 20 x 8 = 160 demandés pour 100 en stock : 12 acceptées, 8 refusées.
BASE_STOCK = 100
SALE_QUANTITY = Decimal("8")
CMUP = Decimal("1000")


async def _setup_company(session) -> tuple[int, int, int, int]:
    session.add(Currency(code="XOF", name="XOF", symbol="FCFA", decimals=0))
    company = Company(code="CONC-STOCK", name="Test concurrence stock", currency_code="XOF", barcode_prefix="20")
    session.add(company)
    await session.flush()
    site = Site(code="S1", name="Site 1", company_id=company.id)
    session.add(site)
    await session.flush()
    warehouse = Warehouse(code="WH1", name="Dépôt 1", site_id=site.id)
    session.add(warehouse)
    await session.flush()
    user = User(
        email="concurrence@test.local",
        full_name="User concurrence test",
        hashed_password="x",
        is_active=True,
    )
    session.add(user)
    await session.flush()
    return company.id, site.id, warehouse.id, user.id


class _Ctx:
    """Contexte applicatif minimal attendu par le service de stock."""

    def __init__(self, company_id: int, site_id: int, user_id: int = 1):
        self.user = SimpleNamespace(id=user_id)
        self.company_id = company_id
        self.site_id = site_id
        self.is_superuser = True


@pytest.mark.asyncio
async def test_parallel_sales_never_exceed_stock(migrated_test_database):
    # Garde-fou explicite : ce test ne doit jamais s'exécuter sur la base de dev.
    # `migrated_test_database` (conftest) dérive <base>_test et lève sinon.
    assert migrated_test_database.rstrip("/").endswith("_test"), migrated_test_database
    engine = create_async_engine(migrated_test_database, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    company_id = site_id = warehouse_id = product_id = None
    try:
        # On repart d'une base propre : le journal est append-only et les tests
        # peuvent se rejouer sur une base qui contient des restes d'un run precedent.
        async with factory() as reset:
            await reset.execute(
                text(
                    "TRUNCATE TABLE stock_movements, stock_levels, products, warehouses, "
                    "sites, companies, users, currencies RESTART IDENTITY CASCADE"
                )
            )
            await reset.commit()
        # 1. Préparation dans une transaction unique.
        async with factory() as setup:
            company_id, site_id, warehouse_id, _user_id = await _setup_company(setup)
            product = Product(
                code="CONC-001",
                company_id=company_id,
                name="Article concurrence",
                purchase_price=CMUP,
                sale_price=Decimal("1500"),
                is_active=True,
            )
            setup.add(product)
            await setup.flush()
            product_id = product.id
            setup.add(
                StockLevel(
                    company_id=company_id,
                    site_id=site_id,
                    product_id=product_id,
                    warehouse_id=warehouse_id,
                    quantity=Decimal(BASE_STOCK),
                    average_cost=CMUP,
                )
            )
            await setup.commit()

        ctx = _Ctx(company_id, site_id, _user_id)

        # 2. Ventes parallèles, chacune avec sa propre session.
        async def sale() -> tuple[str, object]:
            async with factory() as session:
                try:
                    _, movement = await apply_movement(
                        session,
                        ctx,
                        product_id=product_id,
                        warehouse_id=warehouse_id,
                        movement_type="sale",
                        quantity=SALE_QUANTITY,
                        unit_cost=CMUP,
                    )
                    await session.commit()
                    return ("ok", movement)
                except InsufficientStockError as exc:
                    await session.rollback()
                    return ("refus", exc)

        results = await asyncio.gather(*(sale() for _ in range(PARALLEL)))
        accepted = [result for result, _ in results if result == "ok"]
        rejected = [result for result, _ in results if result == "refus"]
        for _result, exc in results:
            if exc is not None:
                break

        expected_accepted = BASE_STOCK // int(SALE_QUANTITY)
        assert len(accepted) == expected_accepted, (
            f"Seul {len(accepted)} ventes acceptées parmi {PARALLEL} (attendu {expected_accepted})"
        )
        assert len(rejected) == PARALLEL - expected_accepted
        assert all("Stock insuffisant" in str(exc) for result, exc in results if result == "refus")

        # 3. Stock final, CMUP et journal cohérents.
        async with factory() as check:
            level = (
                await check.execute(
                    select(StockLevel).where(
                        StockLevel.company_id == company_id,
                        StockLevel.product_id == product_id,
                        StockLevel.warehouse_id == warehouse_id,
                    )
                )
            ).scalar_one()
            assert level.quantity == BASE_STOCK - expected_accepted * int(SALE_QUANTITY)
            assert level.average_cost == CMUP

            moves = (
                (await check.execute(select(StockMovement).where(StockMovement.product_id == product_id)))
                .scalars()
                .all()
            )
            assert len(moves) == expected_accepted
            assert all(m.movement_type == "sale" for m in moves)
            assert sum(abs(m.quantity) for m in moves) == expected_accepted * int(SALE_QUANTITY)

        # 4. Entrée ultérieure : le CMUP est recalculé à 1200.
        async with factory() as setup2:
            _, movement = await apply_movement(
                setup2,
                ctx,
                product_id=product_id,
                warehouse_id=warehouse_id,
                movement_type="receipt",
                quantity=Decimal("10"),
                unit_cost=Decimal("1200"),
            )
            await setup2.commit()
            assert movement.quantity_before == Decimal(BASE_STOCK - expected_accepted * int(SALE_QUANTITY))
            assert movement.quantity_after == Decimal(BASE_STOCK - expected_accepted * int(SALE_QUANTITY) + 10)
            assert movement.unit_cost == Decimal("1200")
    finally:
        # TRUNCATE ne déclenche pas les triggers ligne DELETE : c'est la seule
        # façon de nettoyer un journal append-only entre deux exécutions.
        async with factory() as cleanup:
            await cleanup.execute(
                text(
                    "TRUNCATE TABLE stock_movements, stock_levels, products, warehouses, "
                    "sites, companies, currencies RESTART IDENTITY CASCADE"
                )
            )
            await cleanup.commit()
        await engine.dispose()
