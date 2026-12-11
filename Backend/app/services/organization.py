from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.organization import (
    CashRegister,
    Company,
    Currency,
    PaymentMethod,
    Site,
    Warehouse,
)
from app.schemas.organization import (
    CashRegisterIn,
    CompanyIn,
    PaymentMethodIn,
    SiteIn,
    WarehouseIn,
)


async def create_company(session: AsyncSession, data: CompanyIn) -> Company:
    company = Company(**data.model_dump())
    session.add(company)
    await session.flush()
    return company


async def get_company(session: AsyncSession, company_id: int) -> Company | None:
    return await session.get(Company, company_id)


async def list_companies(
    session: AsyncSession,
    page: int = 1,
    page_size: int = 50,
    sort: list[dict[str, str]] | None = None,
    filters: list[dict[str, Any]] | None = None,
    count_only: bool = False,
) -> list[Company]:
    """List companies avec pagination basique placeholder. À enrichir (tri, filtres dynamiques)."""
    stmt = select(Company)
    # TODO : appliquer sort et filters de manière générique dans un helper.
    if page_size == 0:
        result = await session.execute(stmt)
        return list(result.scalars().all())
    offset = (page - 1) * page_size
    result = await session.execute(stmt.offset(offset).limit(page_size))
    return list(result.scalars().all())


async def create_site(session: AsyncSession, data: SiteIn) -> Site:
    site = Site(**data.model_dump())
    session.add(site)
    await session.flush()
    return site


async def get_site(session: AsyncSession, site_id: int) -> Site | None:
    return await session.get(Site, site_id)


async def list_sites(
    session: AsyncSession,
    company_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
    sort: list[dict[str, str]] | None = None,
    filters: list[dict[str, Any]] | None = None,
    count_only: bool = False,
) -> list[Site]:
    stmt = select(Site)
    if company_id is not None:
        stmt = stmt.where(Site.company_id == company_id)
    if page_size == 0:
        result = await session.execute(stmt)
        return list(result.scalars().all())
    offset = (page - 1) * page_size
    result = await session.execute(stmt.offset(offset).limit(page_size))
    return list(result.scalars().all())


async def create_warehouse(session: AsyncSession, data: WarehouseIn) -> Warehouse:
    warehouse = Warehouse(**data.model_dump())
    session.add(warehouse)
    await session.flush()
    return warehouse


async def get_warehouse(session: AsyncSession, warehouse_id: int) -> Warehouse | None:
    return await session.get(Warehouse, warehouse_id)


async def list_warehouses(
    session: AsyncSession,
    site_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
    sort: list[dict[str, str]] | None = None,
    filters: list[dict[str, Any]] | None = None,
    count_only: bool = False,
) -> list[Warehouse]:
    stmt = select(Warehouse)
    if site_id is not None:
        stmt = stmt.where(Warehouse.site_id == site_id)
    if page_size == 0:
        result = await session.execute(stmt)
        return list(result.scalars().all())
    offset = (page - 1) * page_size
    result = await session.execute(stmt.offset(offset).limit(page_size))
    return list(result.scalars().all())


async def create_cash_register(session: AsyncSession, data: CashRegisterIn) -> CashRegister:
    cr = CashRegister(**data.model_dump())
    session.add(cr)
    await session.flush()
    return cr


async def get_cash_register(session: AsyncSession, cash_register_id: int) -> CashRegister | None:
    return await session.get(CashRegister, cash_register_id)


async def list_cash_registers(
    session: AsyncSession,
    site_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
    sort: list[dict[str, str]] | None = None,
    filters: list[dict[str, Any]] | None = None,
    count_only: bool = False,
) -> list[CashRegister]:
    stmt = select(CashRegister)
    if site_id is not None:
        stmt = stmt.where(CashRegister.site_id == site_id)
    if page_size == 0:
        result = await session.execute(stmt)
        return list(result.scalars().all())
    offset = (page - 1) * page_size
    result = await session.execute(stmt.offset(offset).limit(page_size))
    return list(result.scalars().all())


async def create_payment_method(session: AsyncSession, data: PaymentMethodIn) -> PaymentMethod:
    pm = PaymentMethod(**data.model_dump())
    session.add(pm)
    await session.flush()
    return pm


async def get_payment_method(session: AsyncSession, code: str) -> PaymentMethod | None:
    result = await session.execute(select(PaymentMethod).where(PaymentMethod.code == code))
    return result.scalar_one_or_none()


async def list_payment_methods(
    session: AsyncSession,
    page: int = 1,
    page_size: int = 50,
    sort: list[dict[str, str]] | None = None,
    filters: list[dict[str, Any]] | None = None,
    count_only: bool = False,
) -> list[PaymentMethod]:
    stmt = select(PaymentMethod)
    if page_size == 0:
        result = await session.execute(stmt)
        return list(result.scalars().all())
    offset = (page - 1) * page_size
    result = await session.execute(stmt.offset(offset).limit(page_size))
    return list(result.scalars().all())


async def list_currencies(
    session: AsyncSession,
    page: int = 1,
    page_size: int = 50,
    sort: list[dict[str, str]] | None = None,
    filters: list[dict[str, Any]] | None = None,
    count_only: bool = False,
) -> list[Currency]:
    stmt = select(Currency)
    if page_size == 0:
        result = await session.execute(stmt)
        return list(result.scalars().all())
    offset = (page - 1) * page_size
    result = await session.execute(stmt.offset(offset).limit(page_size))
    return list(result.scalars().all())
