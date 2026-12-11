"""Tests d'intégration sur une vraie base PostgreSQL migrée (Alembic)."""

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.models.organization import CashRegister, Company, Currency, Site, Warehouse
from app.models.product import Product


@pytest.fixture
async def currency(db_session):
    """Devise de référence requise par Company.currency_code."""
    dev = Currency(code="XAF", name="Franc CFA", symbol="FCFA")
    db_session.add(dev)
    await db_session.flush()
    return dev


@pytest.mark.asyncio
async def test_company_site_warehouse_cash_register_chain(db_session, currency):
    """Chaîne Société → Site → Dépôt → Caisse persistée et relue depuis la base."""
    company = Company(code="SOC-001", name="Société Test", currency_code=currency.code)
    db_session.add(company)
    await db_session.flush()

    site = Site(code="SIT-001", company_id=company.id, name="Site principal")
    db_session.add(site)
    await db_session.flush()

    warehouse = Warehouse(code="DEP-001", site_id=site.id, name="Dépôt principal")
    db_session.add(warehouse)
    await db_session.flush()

    cash = CashRegister(
        code="CAI-001",
        site_id=site.id,
        name="Caisse 1",
        default_warehouse_id=warehouse.id,
    )
    db_session.add(cash)
    await db_session.flush()

    assert company.id and site.id and warehouse.id and cash.id

    result = await db_session.execute(
        select(CashRegister)
        .options(selectinload(CashRegister.site).selectinload(Site.company))
        .where(CashRegister.id == cash.id)
    )
    loaded = result.scalar_one()
    assert loaded.site.company_id == company.id
    assert loaded.site.company.code == "SOC-001"
    assert loaded.default_warehouse_id == warehouse.id


@pytest.mark.asyncio
async def test_site_code_unique_per_company(db_session, currency):
    """(company_id, code) unique sur les sites, code réutilisable d'une société à l'autre."""
    first = Company(code="SOC-A", name="Société A", currency_code=currency.code)
    second = Company(code="SOC-B", name="Société B", currency_code=currency.code)
    db_session.add_all([first, second])
    await db_session.flush()

    db_session.add(Site(code="SIT-X", company_id=first.id, name="Site A"))
    db_session.add(Site(code="SIT-X", company_id=second.id, name="Site B"))
    await db_session.flush()

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(Site(code="SIT-X", company_id=first.id, name="Doublon"))
            await db_session.flush()


@pytest.mark.asyncio
async def test_product_code_unique_per_company(db_session, currency):
    """(company_id, code) unique sur les articles : doublon interdit dans une société."""
    company = Company(code="SOC-P", name="Société P", currency_code=currency.code)
    other = Company(code="SOC-Q", name="Société Q", currency_code=currency.code)
    db_session.add_all([company, other])
    await db_session.flush()

    db_session.add(Product(code="ART-1", company_id=company.id, name="Article"))
    await db_session.flush()

    # Même code dans une autre société : autorisé.
    db_session.add(Product(code="ART-1", company_id=other.id, name="Article bis"))
    await db_session.flush()

    # Même code dans la même société : refusé par la contrainte d'unicité.
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(Product(code="ART-1", company_id=company.id, name="Doublon"))
            await db_session.flush()
