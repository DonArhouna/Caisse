from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import RequestContext, require_permission
from app.core.database import get_session
from app.schemas.common import parse_filters, parse_sort
from app.schemas.organization import (
    CashRegisterIn,
    CashRegisterOut,
    CompanyIn,
    CompanyOut,
    CurrencyOut,
    PaymentMethodIn,
    PaymentMethodOut,
    SiteIn,
    SiteListResponse,
    SiteOut,
    WarehouseIn,
    WarehouseOut,
)
from app.services.organization import (
    create_cash_register,
    create_company,
    create_payment_method,
    create_site,
    create_warehouse,
    get_cash_register,
    get_company,
    get_payment_method,
    get_site,
    get_warehouse,
    list_cash_registers,
    list_companies,
    list_currencies,
    list_payment_methods,
    list_sites,
    list_warehouses,
)

router = APIRouter()


# === Companies ===


@router.post("/companies", response_model=CompanyOut, summary="Créer une société")
async def post_company(data: CompanyIn, session: AsyncSession = Depends(get_session)) -> CompanyOut:
    company = await create_company(session, data)
    return CompanyOut.model_validate(company)


@router.get("/companies", response_model=list[CompanyOut], summary="Lister les sociétés")
async def get_companies(
    page: int = 1,
    page_size: int = 50,
    sort: str | None = None,
    filter: str | None = None,
    ctx: RequestContext = Depends(require_permission("companies:view")),
    session: AsyncSession = Depends(get_session),
) -> list[CompanyOut]:
    companies = await list_companies(
        session, page=page, page_size=page_size, sort=parse_sort(sort), filters=parse_filters(filter)
    )
    if not ctx.is_superuser and ctx.company_id is not None:
        companies = [c for c in companies if c.id == ctx.company_id]
    elif not ctx.is_superuser:
        companies = []
    return [CompanyOut.model_validate(c) for c in companies]


@router.get("/companies/{company_id}", response_model=CompanyOut, summary="Détails société")
async def get_company_route(company_id: int, session: AsyncSession = Depends(get_session)) -> CompanyOut:
    company = await get_company(session, company_id)
    if company is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Société introuvable")
    return CompanyOut.model_validate(company)


# === Sites ===


@router.post("/sites", response_model=SiteOut, summary="Créer un site")
async def post_site(data: SiteIn, session: AsyncSession = Depends(get_session)) -> SiteOut:
    site = await create_site(session, data)
    return SiteOut.model_validate(site)


@router.get("/sites", response_model=SiteListResponse, summary="Lister les sites")
async def get_sites(
    company_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
    sort: str | None = None,
    filter: str | None = None,
    session: AsyncSession = Depends(get_session),
) -> SiteListResponse:
    sites = await list_sites(
        session,
        company_id=company_id,
        page=page,
        page_size=page_size,
        sort=parse_sort(sort),
        filters=parse_filters(filter),
    )
    return SiteListResponse(
        items=[SiteOut.model_validate(s) for s in sites], total=0, page=page, page_size=page_size, pages=0
    )


@router.get("/sites/{site_id}", response_model=SiteOut, summary="Détails site")
async def get_site_route(site_id: int, session: AsyncSession = Depends(get_session)) -> SiteOut:
    site = await get_site(session, site_id)
    if site is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Site introuvable")
    return SiteOut.model_validate(site)


# === Warehouses ===


@router.post("/warehouses", response_model=WarehouseOut, summary="Créer un dépôt")
async def post_warehouse(data: WarehouseIn, session: AsyncSession = Depends(get_session)) -> WarehouseOut:
    warehouse = await create_warehouse(session, data)
    return WarehouseOut.model_validate(warehouse)


@router.get("/warehouses", response_model=list[WarehouseOut], summary="Lister les dépôts")
async def get_warehouses(
    site_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
    sort: str | None = None,
    filter: str | None = None,
    session: AsyncSession = Depends(get_session),
) -> list[WarehouseOut]:
    warehouses = await list_warehouses(
        session, site_id=site_id, page=page, page_size=page_size, sort=parse_sort(sort), filters=parse_filters(filter)
    )
    return [WarehouseOut.model_validate(w) for w in warehouses]


@router.get("/warehouses/{warehouse_id}", response_model=WarehouseOut, summary="Détails dépôt")
async def get_warehouse_route(warehouse_id: int, session: AsyncSession = Depends(get_session)) -> WarehouseOut:
    warehouse = await get_warehouse(session, warehouse_id)
    if warehouse is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Dépôt introuvable")
    return WarehouseOut.model_validate(warehouse)


# === Cash registers ===


@router.post("/cash-registers", response_model=CashRegisterOut, summary="Créer une caisse")
async def post_cash_register(
    data: CashRegisterIn,
    ctx: RequestContext = Depends(require_permission("settings:update")),
    session: AsyncSession = Depends(get_session),
) -> CashRegisterOut:
    cash_register = await create_cash_register(session, data)
    return CashRegisterOut.model_validate(cash_register)


@router.get("/cash-registers", response_model=list[CashRegisterOut], summary="Lister les caisses")
async def get_cash_registers(
    site_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
    sort: str | None = None,
    filter: str | None = None,
    ctx: RequestContext = Depends(require_permission("cash:view")),
    session: AsyncSession = Depends(get_session),
) -> list[CashRegisterOut]:
    registers = await list_cash_registers(
        session, site_id=site_id, page=page, page_size=page_size, sort=parse_sort(sort), filters=parse_filters(filter)
    )
    return [CashRegisterOut.model_validate(r) for r in registers]


@router.get("/cash-registers/{cash_register_id}", response_model=CashRegisterOut, summary="Détails caisse")
async def get_cash_register_route(
    cash_register_id: int,
    ctx: RequestContext = Depends(require_permission("cash:view")),
    session: AsyncSession = Depends(get_session),
) -> CashRegisterOut:
    cash_register = await get_cash_register(session, cash_register_id)
    if cash_register is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Caisse introuvable")
    return CashRegisterOut.model_validate(cash_register)


# === Payment methods ===


@router.post("/payment-methods", response_model=PaymentMethodOut, summary="Créer un moyen de paiement")
async def post_payment_method(data: PaymentMethodIn, session: AsyncSession = Depends(get_session)) -> PaymentMethodOut:
    pm = await create_payment_method(session, data)
    return PaymentMethodOut.model_validate(pm)


@router.get("/payment-methods", response_model=list[PaymentMethodOut], summary="Lister les moyens de paiement")
async def get_payment_methods(
    page: int = 1,
    page_size: int = 50,
    sort: str | None = None,
    filter: str | None = None,
    session: AsyncSession = Depends(get_session),
) -> list[PaymentMethodOut]:
    pms = await list_payment_methods(
        session, page=page, page_size=page_size, sort=parse_sort(sort), filters=parse_filters(filter)
    )
    return [PaymentMethodOut.model_validate(pm) for pm in pms]


@router.get("/payment-methods/{code}", response_model=PaymentMethodOut, summary="Détails moyen de paiement")
async def get_payment_method_route(code: str, session: AsyncSession = Depends(get_session)) -> PaymentMethodOut:
    pm = await get_payment_method(session, code)
    if pm is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Moyen de paiement introuvable")
    return PaymentMethodOut.model_validate(pm)


# === Currencies (référence) ===


@router.get("/currencies", response_model=list[CurrencyOut], summary="Lister les devises")
async def get_currencies(
    page: int = 1,
    page_size: int = 50,
    sort: str | None = None,
    filter: str | None = None,
    session: AsyncSession = Depends(get_session),
) -> list[CurrencyOut]:
    currencies = await list_currencies(
        session, page=page, page_size=page_size, sort=parse_sort(sort), filters=parse_filters(filter)
    )
    return [CurrencyOut.model_validate(c) for c in currencies]
