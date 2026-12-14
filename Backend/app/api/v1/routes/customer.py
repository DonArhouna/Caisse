"""Clients : CRUD, recherche/pagination, relevé, balance âgée, paiements et plafond.

Les soldes (balance), la liste des factures (payé/restant) et la liste des
paiements ne sont renvoyés qu'avec `customers:view_balances`.
"""

from __future__ import annotations

import csv
from datetime import date
from io import StringIO

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import RequestContext, client_meta, require_permission
from app.core.database import get_session
from app.models.customer import Customer
from app.schemas.customers import (
    CreditCheckIn,
    CustomerCreateIn,
    CustomerPaymentIn,
    CustomerReceivableIn,
    CustomerUpdateIn,
)
from app.services import customers
from app.services.audit import log_action, serialize_details

router = APIRouter(prefix="", tags=["clients"])

# Données de contact jamais recopiées dans le journal d'audit.
CONTACT_AUDIT_FIELDS = frozenset({"email", "phone", "mobile"})


def _audit_details(data: dict) -> str:
    return serialize_details({key: value for key, value in data.items() if key not in CONTACT_AUDIT_FIELDS})


def _customer_out(customer: Customer, *, balance=None) -> dict:
    data = {
        "id": customer.id,
        "code": customer.code,
        "name": customer.name,
        "type": customer.type,
        "contact_name": customer.contact_name,
        "email": customer.email,
        "phone": customer.phone,
        "mobile": customer.mobile,
        "address": customer.address,
        "city": customer.city,
        "country": customer.country,
        "postal_code": customer.postal_code,
        "fiscal_id": customer.fiscal_id,
        "rccm": customer.rccm,
        "notes": customer.notes,
        "tax_code_id": str(customer.tax_code_id) if customer.tax_code_id else None,
        "tax_regime_id": str(customer.tax_regime_id) if customer.tax_regime_id else None,
        "payment_method_id": customer.payment_method_id,
        "payment_terms": customer.payment_terms,
        "payment_terms_days": customer.payment_terms_days,
        "credit_limit": str(customer.credit_limit),
        "is_active": customer.is_active,
        "is_passage": customer.is_passage,
        "external_id": customer.external_id,
        "sage_code": customer.sage_code,
        "sage_sync_status": customer.sage_sync_status,
        "sage_last_sync_at": customer.sage_last_sync_at,
    }
    if balance is not None:
        data["balance"] = str(balance)
    return data


async def _get_or_404(session: AsyncSession, ctx: RequestContext, customer_id: int) -> Customer:
    customer = await customers.get_customer(session, ctx, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Client introuvable")
    return customer


# ── Routes fixes (déclarées avant les routes paramétrées) ──────────────────


@router.get("/customers/export", summary="Exporter les clients (CSV)")
async def export_customers(
    search: str | None = None,
    is_active: bool | None = None,
    type: str | None = None,
    ctx: RequestContext = Depends(require_permission("customers:export")),
    session: AsyncSession = Depends(get_session),
) -> Response:
    rows, _ = await customers.list_customers(
        session, ctx, page=1, page_size=customers.MAX_PAGE_SIZE, search=search, is_active=is_active, customer_type=type
    )
    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "code",
            "name",
            "type",
            "email",
            "phone",
            "fiscal_id",
            "rccm",
            "payment_terms",
            "payment_terms_days",
            "credit_limit",
            "external_id",
            "is_active",
        ]
    )
    for customer in rows:
        writer.writerow(
            [
                customer.code,
                customer.name,
                customer.type,
                customer.email or "",
                customer.phone or "",
                customer.fiscal_id or "",
                customer.rccm or "",
                customer.payment_terms or "",
                customer.payment_terms_days,
                customer.credit_limit,
                customer.external_id or "",
                "1" if customer.is_active else "0",
            ]
        )
    return Response(
        content="\ufeff" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="clients.csv"'},
    )


@router.get("/customers/aging", summary="Balance âgée clients")
async def customers_aging(
    as_of: date | None = None,
    ctx: RequestContext = Depends(require_permission("customers:view_balances")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    result = await customers.aging(session, ctx, as_of=as_of)
    return customers.aging_out_payload(result)


@router.get("/customers", response_model=dict, summary="Lister les clients")
async def list_customers(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=customers.MAX_PAGE_SIZE),
    search: str | None = None,
    is_active: bool | None = None,
    type: str | None = None,
    sort: str = "name",
    order: str = "asc",
    ctx: RequestContext = Depends(require_permission("customers:view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    rows, total = await customers.list_customers(
        session,
        ctx,
        page=page,
        page_size=page_size,
        search=search,
        is_active=is_active,
        customer_type=type,
        sort=sort,
        order=order,
    )
    include_balance = ctx.has("customers:view_balances")
    balances = (
        await customers.balances(session, customers._company(ctx), [row.id for row in rows]) if include_balance else {}
    )
    return {
        "items": [_customer_out(row, balance=balances.get(row.id) if include_balance else None) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size,
    }


@router.post("/customers", response_model=dict, status_code=201, summary="Créer un client")
async def create_customer(
    payload: CustomerCreateIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("customers:create")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    customer = await customers.create_customer(session, ctx, payload)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="customers.created",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="customer",
        resource_id=customer.id,
        description=f"Création du client {customer.code}",
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    balance = await customers.customer_balance(session, customer) if ctx.has("customers:view_balances") else None
    return _customer_out(customer, balance=balance)


@router.get("/customers/{customer_id}", response_model=dict, summary="Fiche client")
async def get_customer(
    customer_id: int,
    ctx: RequestContext = Depends(require_permission("customers:view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    customer = await _get_or_404(session, ctx, customer_id)
    balance = None
    if ctx.has("customers:view_balances"):
        balance = await customers.customer_balance(session, customer)
    return _customer_out(customer, balance=balance)


@router.get("/customers/{customer_id}/invoices", summary="Factures d'un client (restant dû)")
async def customer_invoices(
    customer_id: int,
    ctx: RequestContext = Depends(require_permission("customers:view_balances")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    customer = await _get_or_404(session, ctx, customer_id)
    return {"items": await customers.customer_invoices(session, ctx, customer)}


@router.get("/customers/{customer_id}/payments", summary="Paiements d'un client")
async def customer_payments(
    customer_id: int,
    ctx: RequestContext = Depends(require_permission("customers:view_balances")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    customer = await _get_or_404(session, ctx, customer_id)
    return {"items": await customers.customer_payments(session, ctx, customer)}


@router.patch("/customers/{customer_id}", response_model=dict, summary="Modifier un client")
async def update_customer(
    customer_id: int,
    payload: CustomerUpdateIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("customers:update")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    customer = await _get_or_404(session, ctx, customer_id)
    customer = await customers.update_customer(session, ctx, customer, payload)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="customers.updated",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="customer",
        resource_id=customer.id,
        description=f"Modification du client {customer.code}",
        details=_audit_details(payload.model_dump(exclude_unset=True, mode="json")),
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    balance = None
    if ctx.has("customers:view_balances"):
        balance = await customers.customer_balance(session, customer)
    return _customer_out(customer, balance=balance)


@router.delete("/customers/{customer_id}", status_code=204, summary="Supprimer un client (soft delete)")
async def delete_customer(
    customer_id: int,
    request: Request,
    ctx: RequestContext = Depends(require_permission("customers:delete")),
    session: AsyncSession = Depends(get_session),
) -> None:
    customer = await _get_or_404(session, ctx, customer_id)
    customer = await customers.delete_customer(session, ctx, customer)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="customers.deleted",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="customer",
        resource_id=customer.id,
        description=f"Suppression du client {customer.code}",
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()


@router.get("/customers/{customer_id}/statement", summary="Relevé client (période)")
async def customer_statement(
    customer_id: int,
    date_from: date | None = None,
    date_to: date | None = None,
    ctx: RequestContext = Depends(require_permission("customers:view_balances")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    customer = await _get_or_404(session, ctx, customer_id)
    return await customers.statement(session, ctx, customer, date_from=date_from, date_to=date_to)


@router.get("/customers/{customer_id}/aging", summary="Balance âgée d'un client")
async def customer_aging(
    customer_id: int,
    as_of: date | None = None,
    ctx: RequestContext = Depends(require_permission("customers:view_balances")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    customer = await _get_or_404(session, ctx, customer_id)
    result = await customers.aging(session, ctx, customer_id=customer.id, as_of=as_of)
    return customers.aging_out_payload(result)


@router.post("/customers/{customer_id}/payments", status_code=201, summary="Encaisser un paiement client")
async def create_customer_payment(
    customer_id: int,
    payload: CustomerPaymentIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("customers:update")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    customer = await _get_or_404(session, ctx, customer_id)
    result = await customers.record_payment(session, ctx, customer, payload)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="customers.payment_recorded",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="customer",
        resource_id=customer.id,
        description=f"Paiement client {customer.code}",
        details=serialize_details(
            {"amount": payload.amount, "allocated": result["allocated"], "deposit": result["deposit_id"]}
        ),
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    payload_out = {
        "customer_id": result["customer_id"],
        "amount": str(result["amount"]),
        "allocated": str(result["allocated"]),
        "unallocated": str(result["unallocated"]),
        "deposit_id": result["deposit_id"],
        "payment_date": result["payment_date"],
    }
    if ctx.has("customers:view_balances"):
        payload_out["balance"] = str(await customers.customer_balance(session, customer))
    return payload_out


@router.post(
    "/customers/{customer_id}/receivables",
    status_code=201,
    summary="Écrire une créance à crédit (contrôle du plafond sous verrou)",
)
async def create_customer_receivable(
    customer_id: int,
    payload: CustomerReceivableIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("customers:update")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    invoice = await customers.record_receivable(session, ctx, customer_id, payload)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="customers.receivable_created",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="invoice",
        resource_id=invoice.id,
        description=f"Créance client {invoice.code}",
        details=serialize_details({"amount": invoice.total_amount}),
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    data = {
        "id": invoice.id,
        "code": invoice.code,
        "customer_id": invoice.customer_id,
        "amount": str(invoice.total_amount),
        "due_date": invoice.due_date,
    }
    if ctx.has("customers:view_balances"):
        customer = await session.get(Customer, invoice.customer_id)
        data["balance"] = str(await customers.customer_balance(session, customer))
    return data


@router.post("/customers/{customer_id}/credit-check", summary="Vérifier le plafond de crédit")
async def credit_check(
    customer_id: int,
    payload: CreditCheckIn,
    ctx: RequestContext = Depends(require_permission("customers:view_balances")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    customer = await _get_or_404(session, ctx, customer_id)
    balance = await customers.check_credit_limit(session, ctx, customer, payload.amount)
    return {
        "allowed": True,
        "balance": str(balance),
        "credit_limit": str(customer.credit_limit),
        "available": str(customer.credit_limit - balance),
    }
