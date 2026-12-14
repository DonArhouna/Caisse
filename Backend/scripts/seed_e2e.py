"""Seed minimal et reproductible de la base de test E2E (`casse_pos_test`).

Lancé par le service `api-test` (docker-compose) avant le démarrage de l'API :
la base est vidée puis remplie avec un jeu de données fixe. Les tests Playwright
ne touchent donc jamais la base de développement.

GARDE-FOU : refuse toute base dont le nom ne se termine pas par `_test`.
"""

import asyncio
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.models  # noqa: F401  (enregistre toutes les tables dans Base.metadata)
from app.core.config import settings
from app.core.database import Base
from app.core.security import hash_password
from app.models.organization import Company, Currency, Site, Warehouse
from app.models.product import Product
from app.models.stock import StockLevel, StockMovement
from app.models.users import Permission, Role, RolePermission, User, UserRole
from app.services.customers import ensure_passage_customer
from app.services.permissions import sync_permissions
from scripts.seed import seed_roles

COMPANY_CODE = "E2E"
ADMIN_EMAIL = "admin@e2e.local"
ADMIN_PASSWORD = "E2eAdmin!2026"
CASHIER_EMAIL = "caissier@e2e.local"
CASHIER_PASSWORD = "E2eCaissier!2026"
# Rôle limité : `suppliers:view` seulement (aucune création/modification).
ACCOUNTANT_EMAIL = "comptable@e2e.local"
ACCOUNTANT_PASSWORD = "E2eComptable!2026"
# Rôle achats limité : lecture seule (aucun bouton d'action sur les BC).
BUYER_EMAIL = "acheteur@e2e.local"
BUYER_PASSWORD = "E2eAcheteur!2026"
STOCK_PRODUCT_CODE = "E2E-STOCK"
BULK_PRODUCT_CODE = "E2E-BULK"
BULK_MOVEMENTS = 30


def _assert_test_database() -> str:
    database = make_url(settings.migration_url).database or ""
    if not database.endswith("_test"):
        raise SystemExit(
            f"❌ Refus : la base {database!r} ne se termine pas par '_test'. "
            "Ce seed ne remplit que des bases de test, jamais la base de dev."
        )
    return database


async def _truncate(session) -> None:
    tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
    await session.execute(text(f"TRUNCATE TABLE {tables} RESTART IDENTITY CASCADE"))


async def _seed(session) -> None:
    session.add(Currency(code="XOF", name="Franc CFA", symbol="FCFA", decimals=0, thousands_sep=" ", decimal_sep=","))
    await session.flush()

    company = Company(code=COMPANY_CODE, name="Société E2E", currency_code="XOF", barcode_prefix="29")
    session.add(company)
    await session.flush()
    await ensure_passage_customer(session, company.id)

    site = Site(code="E2E-S1", name="Site E2E", company_id=company.id)
    session.add(site)
    await session.flush()

    warehouse = Warehouse(code="E2E-WH1", name="Dépôt E2E", site_id=site.id)
    session.add(warehouse)
    await session.flush()

    low = Product(
        code=STOCK_PRODUCT_CODE,
        company_id=company.id,
        name="Article E2E stock bas",
        purchase_price=Decimal("4500"),
        sale_price=Decimal("9900"),
        stock_min=Decimal("10"),
        is_active=True,
    )
    bulk = Product(
        code=BULK_PRODUCT_CODE,
        company_id=company.id,
        name="Article E2E pagination",
        purchase_price=Decimal("1000"),
        sale_price=Decimal("2000"),
        is_active=True,
    )
    session.add_all([low, bulk])
    await session.flush()

    session.add(
        StockLevel(
            company_id=company.id,
            site_id=site.id,
            product_id=low.id,
            warehouse_id=warehouse.id,
            quantity=Decimal("0"),
            quantity_reserved=Decimal("0"),
            average_cost=Decimal("0"),
        )
    )
    session.add(
        StockLevel(
            company_id=company.id,
            site_id=site.id,
            product_id=bulk.id,
            warehouse_id=warehouse.id,
            quantity=Decimal(str(BULK_MOVEMENTS)),
            quantity_reserved=Decimal("0"),
            average_cost=Decimal("1000"),
        )
    )

    await sync_permissions(session)
    roles = {role.code: role for role in await seed_roles(session)}

    # L'admin E2E n'est PAS superutilisateur : il détient toutes les permissions
    # via un rôle. Un superutilisateur de plus fausserait les tests qui comptent
    # les super-administrateurs (garde-fou « dernier super-admin »).
    admin_role = Role(
        code="e2e_admin",
        name="Admin E2E",
        description="Rôle de test E2E (toutes les permissions)",
        company_id=None,
        is_system=True,
        is_active=True,
    )
    session.add(admin_role)
    await session.flush()
    for permission_id in (await session.execute(select(Permission.id))).scalars().all():
        session.add(RolePermission(role_id=admin_role.id, permission_id=permission_id))

    admin = User(
        email=ADMIN_EMAIL,
        full_name="Admin E2E",
        hashed_password=hash_password(ADMIN_PASSWORD),
        is_active=True,
        is_superuser=False,
        must_change_password=False,
    )
    cashier = User(
        email=CASHIER_EMAIL,
        full_name="Caissier E2E",
        hashed_password=hash_password(CASHIER_PASSWORD),
        is_active=True,
        must_change_password=False,
    )
    accountant = User(
        email=ACCOUNTANT_EMAIL,
        full_name="Comptable E2E",
        hashed_password=hash_password(ACCOUNTANT_PASSWORD),
        is_active=True,
        must_change_password=False,
    )
    buyer_role = Role(
        code="e2e_buyer_view",
        name="Achats lecture seule E2E",
        description="Lecture des achats, aucune action",
        company_id=company.id,
        is_system=False,
        is_active=True,
    )
    session.add(buyer_role)
    await session.flush()
    for code in ("purchases:view", "suppliers:view", "products:view", "stock:view"):
        permission_id = (await session.execute(select(Permission.id).where(Permission.code == code))).scalar_one()
        session.add(RolePermission(role_id=buyer_role.id, permission_id=permission_id))
    buyer = User(
        email=BUYER_EMAIL,
        full_name="Acheteur lecture E2E",
        hashed_password=hash_password(BUYER_PASSWORD),
        is_active=True,
        must_change_password=False,
    )
    session.add_all([admin, cashier, accountant, buyer])
    await session.flush()

    session.add(UserRole(user_id=admin.id, role_id=admin_role.id, company_id=company.id, is_active=True))
    session.add(UserRole(user_id=cashier.id, role_id=roles["cashier"].id, company_id=company.id, is_active=True))
    session.add(UserRole(user_id=accountant.id, role_id=roles["accountant"].id, company_id=company.id, is_active=True))
    session.add(UserRole(user_id=buyer.id, role_id=buyer_role.id, company_id=company.id, is_active=True))

    # 30 mouvements (auteur : l'admin E2E) : deux pages de 25 dans l'historique.
    start = datetime.now(UTC) - timedelta(minutes=BULK_MOVEMENTS)
    for index in range(1, BULK_MOVEMENTS + 1):
        session.add(
            StockMovement(
                company_id=company.id,
                site_id=site.id,
                product_id=bulk.id,
                warehouse_id=warehouse.id,
                movement_type="receipt",
                quantity=Decimal("1"),
                quantity_before=Decimal(str(index - 1)),
                quantity_after=Decimal(str(index)),
                unit_cost=Decimal("1000"),
                value=Decimal("1000"),
                reference=f"SEED-{index:02d}",
                user_id=admin.id,
                occurred_at=start + timedelta(minutes=index),
            )
        )


async def main() -> int:
    database = _assert_test_database()
    # Le seed vide et réécrit les tables : il utilise le rôle propriétaire
    # (`MIGRATION_DATABASE_URL`), jamais le rôle applicatif limité.
    engine = create_async_engine(settings.migration_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            await _truncate(session)
            await _seed(session)
            await session.commit()
    finally:
        await engine.dispose()
    print(f"✅ Seed E2E terminé sur {database}")
    print(f"   admin    : {ADMIN_EMAIL} / {ADMIN_PASSWORD}")
    print(f"   caissier : {CASHIER_EMAIL} / {CASHIER_PASSWORD}")
    print(f"   comptable: {ACCOUNTANT_EMAIL} / {ACCOUNTANT_PASSWORD}")
    print(f"   acheteur : {BUYER_EMAIL} / {BUYER_PASSWORD}")
    print(f"   articles : {STOCK_PRODUCT_CODE} (stock 0, seuil 10), {BULK_PRODUCT_CODE} ({BULK_MOVEMENTS} mouvements)")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
