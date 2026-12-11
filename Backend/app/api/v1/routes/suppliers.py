"""Fournisseurs, achats, réceptions, factures, paiements, retours et balance âgée."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import false, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import RequestContext, client_meta, require_permission
from app.core.database import get_session
from app.models.organization import Company
from app.models.supplier import PurchaseReceipt, Supplier, SupplierPayment
from app.schemas.purchasing import (
    AgingOut,
    AgingSupplierOut,
    InvoiceCreateIn,
    PaymentCreateIn,
    PurchaseOrderCreateIn,
    PurchaseOrderTransitionIn,
    PurchaseOrderUpdateIn,
    ReceiptCreateIn,
    SupplierCreateIn,
    SupplierProductIn,
    SupplierReturnIn,
    SupplierUpdateIn,
)
from app.services import purchasing, suppliers
from app.services.audit import log_action, serialize_details
from app.services.purchase_order_pdf import render_purchase_order_pdf

router = APIRouter(prefix="", tags=["achats"])

PERM = {
    "suppliers": "suppliers:view",
    "purchase_orders": "purchases:view",
    "validate": "stock:validate",
    "cancel": "stock:cancel",
    "export": "purchases:export",
}

STATUSES = {"draft", "sent", "partially_received", "received", "cancelled"}


def _contact_out(contact) -> dict:
    """Contact sérialisable : jamais d'instance ORM dans une réponse."""
    return {
        "id": contact.id,
        "name": contact.name,
        "role": contact.role,
        "email": contact.email,
        "phone": contact.phone,
        "mobile": contact.mobile,
        "is_primary": contact.is_primary,
        "notes": contact.notes,
    }


# ── Fournisseurs ──────────────────────────────────────────────────────────


@router.get("/suppliers", response_model=dict)
async def list_suppliers(
    page: int = 1,
    page_size: int = 25,
    search: str | None = None,
    is_active: bool | None = None,
    sort: str = "name",
    order: str = "asc",
    ctx: RequestContext = Depends(require_permission(PERM["suppliers"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    rows, total = await suppliers.list_suppliers(
        session, ctx, page=page, page_size=page_size, search=search, is_active=is_active, sort=sort, order=order
    )
    items = [
        {
            "id": supplier.id,
            "code": supplier.code,
            "name": supplier.name,
            "fiscal_id": supplier.fiscal_id,
            "email": supplier.email,
            "payment_terms": supplier.payment_terms,
            "payment_terms_days": supplier.payment_terms_days,
            "credit_limit": supplier.credit_limit,
            "outstanding_balance": supplier.outstanding_balance,
            "currency_code": supplier.currency_code,
            "external_id": supplier.external_id,
            "sage_sync_status": supplier.sage_sync_status,
            "is_active": supplier.is_active,
        }
        for supplier in rows
    ]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size,
    }


@router.post("/suppliers", response_model=dict, status_code=201, summary="Créer un fournisseur")
async def create_supplier(
    payload: SupplierCreateIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("suppliers:create")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    supplier = await suppliers.create_supplier(session, ctx, payload)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="suppliers.created",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="supplier",
        resource_id=supplier.id,
        description=f"Création du fournisseur {supplier.code}",
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return {
        "id": supplier.id,
        "code": supplier.code,
        "name": supplier.name,
        "contacts": [_contact_out(contact) for contact in await suppliers.list_contacts(session, supplier)],
    }


@router.get("/suppliers/{supplier_id}", response_model=dict, summary="Fiche fournisseur")
async def get_supplier_detail(
    supplier_id: int,
    with_products: bool = True,
    ctx: RequestContext = Depends(require_permission(PERM["suppliers"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    supplier = await suppliers.get_supplier(session, ctx, supplier_id)
    if supplier is None:
        raise HTTPException(status_code=404, detail="Fournisseur introuvable")
    data = {
        "id": supplier.id,
        "code": supplier.code,
        "name": supplier.name,
        "contact_name": supplier.contact_name,
        "email": supplier.email,
        "phone": supplier.phone,
        "mobile": supplier.mobile,
        "address": supplier.address,
        "city": supplier.city,
        "country": supplier.country,
        "postal_code": supplier.postal_code,
        "fiscal_id": supplier.fiscal_id,
        "accounting_account": supplier.accounting_account,
        "bank_account": supplier.bank_account,
        "currency_code": supplier.currency_code,
        "payment_method_id": supplier.payment_method_id,
        "payment_terms": supplier.payment_terms,
        "payment_terms_days": supplier.payment_terms_days,
        "tax_regime_code": supplier.tax_regime_code,
        "notes": supplier.notes,
        "credit_limit": supplier.credit_limit,
        "outstanding_balance": supplier.outstanding_balance,
        "is_active": supplier.is_active,
        "external_id": supplier.external_id,
        "sage_code": supplier.sage_code,
        "sage_sync_status": supplier.sage_sync_status,
        "sage_last_sync_at": supplier.sage_last_sync_at,
        "contacts": [_contact_out(contact) for contact in await suppliers.list_contacts(session, supplier)],
    }
    if with_products:
        data["products"] = [
            {
                "id": product["id"],
                "product_id": product["product_id"],
                "product_code": product["product_code"],
                "product_name": product["product_name"],
                "supplier_reference": product["supplier_reference"],
                "purchase_price": product["purchase_price"] if ctx.has("stock:view_costs") else None,
                "lead_time_days": product["lead_time_days"],
                "min_order_quantity": product["min_order_quantity"],
                "is_primary": product["is_primary"],
            }
            for product in await suppliers.list_supplier_products(session, ctx, supplier)
        ]
    return data


@router.patch("/suppliers/{supplier_id}", response_model=dict, summary="Modifier un fournisseur")
async def update_supplier(
    supplier_id: int,
    payload: SupplierUpdateIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("suppliers:update")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    supplier = await suppliers.get_supplier(session, ctx, supplier_id)
    if supplier is None:
        raise HTTPException(status_code=404, detail="Fournisseur introuvable")
    supplier = await suppliers.update_supplier(session, ctx, supplier, payload)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="suppliers.updated",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="supplier",
        resource_id=supplier.id,
        description=f"Modification du fournisseur {supplier.code}",
        ip_address=ip,
        user_agent=user_agent,
        details=serialize_details(payload.model_dump(exclude_unset=True, exclude={"contacts"}, mode="json")),
    )
    await session.commit()
    return {"id": supplier.id, "code": supplier.code, "name": supplier.name}


@router.delete("/suppliers/{supplier_id}", status_code=204, summary="Supprimer un fournisseur (soft delete)")
async def delete_supplier(
    supplier_id: int,
    request: Request,
    ctx: RequestContext = Depends(require_permission("suppliers:delete")),
    session: AsyncSession = Depends(get_session),
) -> None:
    supplier = await suppliers.get_supplier(session, ctx, supplier_id)
    if supplier is None:
        raise HTTPException(status_code=404, detail="Fournisseur introuvable")
    supplier = await suppliers.delete_supplier(session, ctx, supplier)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="suppliers.deleted",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="supplier",
        resource_id=supplier.id,
        description=f"Suppression du fournisseur {supplier.code}",
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()


@router.post("/suppliers/{supplier_id}/products", status_code=201, summary="Associer un article à un fournisseur")
async def link_supplier_product(
    supplier_id: int,
    payload: SupplierProductIn,
    ctx: RequestContext = Depends(require_permission("suppliers:update")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    supplier = await suppliers.get_supplier(session, ctx, supplier_id)
    if supplier is None:
        raise HTTPException(status_code=404, detail="Fournisseur introuvable")
    link = await suppliers.link_product(session, ctx, supplier, payload)
    await session.commit()
    return {
        "id": link.id,
        "product_id": link.product_id,
        "purchase_price": link.purchase_price if ctx.has("stock:view_costs") else None,
        "is_primary": link.is_primary,
    }


@router.delete("/suppliers/{supplier_id}/products/{link_id}", status_code=204, summary="Déassocier un article")
async def unlink_supplier_product(
    supplier_id: int,
    link_id: int,
    ctx: RequestContext = Depends(require_permission("suppliers:update")),
    session: AsyncSession = Depends(get_session),
) -> None:
    supplier = await suppliers.get_supplier(session, ctx, supplier_id)
    if supplier is None:
        raise HTTPException(status_code=404, detail="Fournisseur introuvable")
    await suppliers.unlink_product(session, supplier, link_id)
    await session.commit()


# ── Bons de commande ──────────────────────────────────────────────────────


def _order_out(session, order, *, include_costs: bool = True, supplier_name: str | None = None) -> dict:
    lines = [
        {
            "id": line.id,
            "product_id": line.product_id,
            "product_code": line.product_code,
            "description": line.description,
            "quantity": line.quantity,
            "quantity_received": line.quantity_received,
            "remaining": line.remaining,
            "unit_price": line.unit_price if include_costs else None,
            "tax_rate": line.tax_rate,
            "line_total": line.line_total if include_costs else None,
        }
        for line in order.lines
    ]
    return {
        "id": order.id,
        "code": order.code,
        "supplier_id": order.supplier_id,
        "supplier_name": supplier_name,
        "site_id": order.site_id,
        "warehouse_id": order.warehouse_id,
        "status": order.status,
        "reference": order.reference,
        "notes": order.notes,
        "subtotal": order.subtotal if include_costs else None,
        "total_tax": order.total_tax if include_costs else None,
        "total_amount": order.total_amount if include_costs else None,
        "ordered_at": order.ordered_at,
        "sent_at": order.sent_at,
        "expected_at": order.expected_at,
        "cancelled_at": order.cancelled_at,
        "cancel_reason": order.cancel_reason,
        "lines": lines,
    }


@router.get("/purchase-orders", response_model=dict, summary="Lister les bons de commande")
async def list_purchase_orders(
    page: int = 1,
    page_size: int = 25,
    status: str | None = None,
    supplier_id: int | None = None,
    search: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    ctx: RequestContext = Depends(require_permission(PERM["purchase_orders"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    if status and status not in STATUSES:
        raise HTTPException(status_code=400, detail=f"Statut inconnu : {status}")
    orders, total = await purchasing.list_purchase_orders(
        session,
        ctx,
        page=page,
        page_size=page_size,
        status=status,
        supplier_id=supplier_id,
        search=search,
        date_from=date_from,
        date_to=date_to,
    )
    for order in orders:
        await session.refresh(order, ["lines"])
    supplier_ids = {order.supplier_id for order in orders}
    names: dict[int, str] = {}
    if supplier_ids:
        rows = (await session.execute(select(Supplier.id, Supplier.name).where(Supplier.id.in_(supplier_ids)))).all()
        names = {row[0]: row[1] for row in rows}
    return {
        "items": [
            _order_out(
                session,
                order,
                include_costs=ctx.has("stock:view_costs"),
                supplier_name=names.get(order.supplier_id),
            )
            for order in orders
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size,
    }


@router.post("/purchase-orders", response_model=dict, status_code=201, summary="Créer un bon de commande")
async def create_purchase_order(
    payload: PurchaseOrderCreateIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("purchases:create")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    order = await purchasing.create_purchase_order(session, ctx, payload)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="purchases.order_created",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="purchase_order",
        resource_id=order.id,
        description=f"Création du bon de commande {order.code}",
        details=serialize_details({"supplier_id": payload.supplier_id, "total": str(order.total_amount)}),
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return _order_out(session, order, include_costs=ctx.has("stock:view_costs"))


@router.get("/purchase-orders/{order_id}.pdf", summary="Bon de commande en PDF")
async def purchase_order_pdf(
    order_id: int,
    ctx: RequestContext = Depends(require_permission(PERM["purchase_orders"])),
    session: AsyncSession = Depends(get_session),
) -> Response:
    order = await purchasing.get_purchase_order(session, ctx, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Bon de commande introuvable")
    await session.refresh(order, ["lines"])
    supplier = await session.get(Supplier, order.supplier_id)
    company = await session.get(Company, order.company_id)
    pdf = render_purchase_order_pdf(order, supplier.name if supplier else None, company.name if company else None)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{order.code}.pdf"'},
    )


@router.get("/purchase-orders/{order_id}", response_model=dict, summary="Détail d'un bon de commande")
async def get_order_detail(
    order_id: int,
    ctx: RequestContext = Depends(require_permission(PERM["purchase_orders"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    order = await purchasing.get_purchase_order(session, ctx, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Bon de commande introuvable")
    order = await purchasing.recompute_order_status(session, order)
    supplier = await session.get(Supplier, order.supplier_id)
    return _order_out(
        session, order, include_costs=ctx.has("stock:view_costs"), supplier_name=supplier.name if supplier else None
    )


@router.patch("/purchase-orders/{order_id}", response_model=dict, summary="Modifier un brouillon de bon de commande")
async def update_order(
    order_id: int,
    payload: PurchaseOrderUpdateIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("purchases:update")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    order = await purchasing.get_purchase_order(session, ctx, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Bon de commande introuvable")
    order = await purchasing.update_purchase_order(session, ctx, order, payload)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="purchases.order_updated",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="purchase_order",
        resource_id=order.id,
        description=f"Modification du bon de commande {order.code}",
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    supplier = await session.get(Supplier, order.supplier_id)
    return _order_out(
        session, order, include_costs=ctx.has("stock:view_costs"), supplier_name=supplier.name if supplier else None
    )


@router.post("/purchase-orders/{order_id}/transition", response_model=dict, summary="Transition de statut")
async def transition_order(
    order_id: int,
    payload: PurchaseOrderTransitionIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("purchases:update")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    order = await purchasing.get_purchase_order(session, ctx, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Bon de commande introuvable")
    if payload.status not in STATUSES:
        raise HTTPException(status_code=400, detail=f"Statut inconnu : {payload.status}")
    order = await purchasing.transition_purchase_order(session, ctx, order, payload.status, payload.reason)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="purchases.order_transitioned",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="purchase_order",
        resource_id=order.id,
        description=f"Bon de commande {order.code} → {order.status}",
        details=serialize_details({"target": payload.status, "reason": payload.reason}),
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return {"id": order.id, "code": order.code, "status": order.status}


# ── Réceptions ────────────────────────────────────────────────────────────


@router.post(
    "/purchase-orders/{order_id}/receipts",
    response_model=dict,
    status_code=201,
    summary="Créer une réception (brouillon)",
)
async def create_receipt(
    order_id: int,
    payload: ReceiptCreateIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("purchases:create")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    order = await purchasing.get_purchase_order(session, ctx, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Bon de commande introuvable")
    receipt = await purchasing.create_receipt(session, ctx, order, payload)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="purchases.receipt_created",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="purchase_receipt",
        resource_id=receipt.id,
        description=f"Création de la réception {receipt.code}",
        ip_address=ip,
        user_agent=user_agent,
        details=serialize_details({"purchase_order_id": order_id, "lines": len(payload.lines)}),
    )
    await session.commit()
    await session.refresh(receipt, ["lines"])
    return {
        "id": receipt.id,
        "code": receipt.code,
        "status": receipt.status,
        "total_quantity": receipt.total_quantity,
        "total_amount": receipt.total_amount if ctx.has("stock:view_costs") else None,
        "lines": [
            {
                "id": line.id,
                "product_id": line.product_id,
                "product_code": line.product_code,
                "quantity_expected": line.quantity_expected,
                "quantity_received": line.quantity_received,
                "unit_cost": line.unit_cost if ctx.has("stock:view_costs") else None,
                "line_total": line.line_total if ctx.has("stock:view_costs") else None,
            }
            for line in receipt.lines
        ],
    }


@router.post(
    "/receipts/{receipt_id}/validate", response_model=dict, summary="Valider la réception (stock, CMUP, statut BC)"
)
async def validate_receipt(
    receipt_id: int,
    request: Request,
    ctx: RequestContext = Depends(require_permission(PERM["validate"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    receipt = await session.get(
        __import__("app.models.supplier", fromlist=["PurchaseReceipt"]).PurchaseReceipt, receipt_id
    )
    if receipt is None or receipt.company_id != ctx.company_id:
        raise HTTPException(status_code=404, detail="Réception introuvable")
    receipt = await purchasing.validate_receipt(session, ctx, receipt)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="purchases.receipt_validated",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="purchase_receipt",
        resource_id=receipt.id,
        description=f"Réception {receipt.code} validée",
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return {"id": receipt.id, "code": receipt.code, "status": receipt.status, "received_at": receipt.received_at}


@router.get("/receipts", response_model=dict, summary="Lister les réceptions")
async def list_receipts(
    purchase_order_id: int | None = None,
    page: int = 1,
    page_size: int = 25,
    ctx: RequestContext = Depends(require_permission(PERM["purchase_orders"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    receipts, total = await purchasing.list_receipts(
        session, ctx, purchase_order_id=purchase_order_id, page=page, page_size=page_size
    )
    for receipt in receipts:
        await session.refresh(receipt, ["lines"])
    return {
        "items": [
            {
                "id": receipt.id,
                "code": receipt.code,
                "purchase_order_id": receipt.purchase_order_id,
                "supplier_id": receipt.supplier_id,
                "warehouse_id": receipt.warehouse_id,
                "status": receipt.status,
                "total_quantity": receipt.total_quantity,
                "total_amount": receipt.total_amount if ctx.has("stock:view_costs") else None,
                "received_at": receipt.received_at,
            }
            for receipt in receipts
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size,
    }


# ── Factures fournisseur ──────────────────────────────────────────────────


@router.post(
    "/receipts/{receipt_id}/invoices",
    response_model=dict,
    status_code=201,
    summary="Facturer une réception (contrôle de cohérence)",
)
async def create_invoice(
    receipt_id: int,
    payload: InvoiceCreateIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("purchases:create")),
    session: AsyncSession = Depends(get_session),
) -> dict:

    receipt = await session.get(PurchaseReceipt, receipt_id)
    if receipt is None or receipt.company_id != ctx.company_id:
        raise HTTPException(status_code=404, detail="Réception introuvable")
    invoice = await purchasing.create_invoice_from_receipt(session, ctx, receipt, payload)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="purchases.invoice_created",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="supplier_invoice",
        resource_id=invoice.id,
        description=f"Facture {invoice.code} sur réception {receipt.code}",
        details=serialize_details({"receipt_id": receipt_id, "total": str(invoice.total_amount)}),
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return {
        "id": invoice.id,
        "code": invoice.code,
        "total_amount": invoice.total_amount if ctx.has("stock:view_costs") else None,
        "status": invoice.status,
    }


@router.get("/invoices", response_model=dict, summary="Lister les factures fournisseur")
async def list_invoices(
    supplier_id: int | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 25,
    ctx: RequestContext = Depends(require_permission(PERM["purchase_orders"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    invoices, total = await purchasing.list_invoices(
        session, ctx, supplier_id=supplier_id, status=status, page=page, page_size=page_size
    )
    return {
        "items": [
            {
                "id": invoice.id,
                "code": invoice.code,
                "supplier_id": invoice.supplier_id,
                "purchase_receipt_id": invoice.purchase_receipt_id,
                "reference": invoice.reference,
                "status": invoice.status,
                "issue_date": invoice.issue_date,
                "due_date": invoice.due_date,
                "subtotal": invoice.subtotal if ctx.has("stock:view_costs") else None,
                "total_tax": invoice.total_tax if ctx.has("stock:view_costs") else None,
                "total_amount": invoice.total_amount if ctx.has("stock:view_costs") else None,
                "paid_amount": invoice.paid_amount,
                "remaining_amount": invoice.remaining_amount,
            }
            for invoice in invoices
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size,
    }


# ── Paiements fournisseur ─────────────────────────────────────────────────


@router.post("/payments", response_model=dict, status_code=201, summary="Enregistrer un paiement (affectations)")
async def create_payment(
    payload: PaymentCreateIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("payments:create")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    payment = await purchasing.create_payment(session, ctx, payload)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="payments.supplier_created",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="supplier_payment",
        resource_id=payment.id,
        description=f"Paiement fournisseur {payment.code} — {payment.amount}",
        details=serialize_details({"supplier_id": payload.supplier_id, "amount": str(payment.amount)}),
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return {
        "id": payment.id,
        "code": payment.code,
        "supplier_id": payment.supplier_id,
        "amount": payment.amount,
        "payment_date": payment.payment_date,
        "reference": payment.reference,
        "allocations": [
            {"invoice_id": allocation.invoice_id, "amount": allocation.amount} for allocation in payment.allocations
        ],
    }


@router.get("/payments", response_model=dict, summary="Lister les paiements fournisseur")
async def list_payments(
    supplier_id: int | None = None,
    page: int = 1,
    page_size: int = 25,
    ctx: RequestContext = Depends(require_permission("payments:view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    stmt = select(SupplierPayment).where(SupplierPayment.deleted_at.is_(None))
    if ctx.company_id is not None:
        stmt = stmt.where(SupplierPayment.company_id == ctx.company_id)
    elif not ctx.is_superuser:
        stmt = stmt.where(false())
    if supplier_id is not None:
        stmt = stmt.where(SupplierPayment.supplier_id == supplier_id)
    total = int(await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = (
        await session.execute(
            stmt.order_by(SupplierPayment.payment_date.desc()).offset((page - 1) * page_size).limit(page_size)
        )
    ).scalars()
    return {
        "items": [
            {
                "id": payment.id,
                "code": payment.code,
                "supplier_id": payment.supplier_id,
                "amount": payment.amount,
                "payment_date": payment.payment_date,
                "reference": payment.reference,
            }
            for payment in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size,
    }


# ── Retours fournisseurs ──────────────────────────────────────────────────


@router.post("/returns", response_model=dict, status_code=201, summary="Retour fournisseur (sort de stock + avoir)")
async def create_return(
    payload: SupplierReturnIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("purchases:create")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    supplier_return = await purchasing.create_return(session, ctx, payload)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="purchases.supplier_return_validated",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="supplier_return",
        resource_id=supplier_return.id,
        description=f"Retour fournisseur {supplier_return.code}",
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return {
        "id": supplier_return.id,
        "code": supplier_return.code,
        "status": supplier_return.status,
        "total_amount": supplier_return.total_amount,
        "credit_note_id": supplier_return.credit_note_id,
    }


# ── Dettes et relevés ─────────────────────────────────────────────────────


@router.get("/aging", response_model=AgingOut, summary="Balance âgée (non échu, 1-30, 31-60, 61-90, +90)")
async def aging_balance(
    supplier_id: int | None = None,
    as_of: date | None = None,
    ctx: RequestContext = Depends(require_permission(PERM["purchase_orders"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    data = await suppliers.aging(session, ctx, supplier_id=supplier_id, as_of=as_of)
    return {
        "as_of": data["as_of"],
        "current": data["buckets"]["current"],
        "bucket_1_30": data["buckets"]["1-30"],
        "bucket_31_60": data["buckets"]["31-60"],
        "bucket_61_90": data["buckets"]["61-90"],
        "bucket_90_plus": data["buckets"]["90+"],
        "total": data["total"],
        "suppliers": data["suppliers"],
    }


@router.get("/suppliers/{supplier_id}/statement", response_model=dict, summary="Relevé par fournisseur")
async def statement(
    supplier_id: int,
    date_from: date | None = None,
    ctx: RequestContext = Depends(require_permission(PERM["purchase_orders"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    supplier = await suppliers.get_supplier(session, ctx, supplier_id)
    if supplier is None:
        raise HTTPException(status_code=404, detail="Fournisseur introuvable")
    return await suppliers.statement(session, ctx, supplier, date_from=date_from)


@router.get("/suppliers/{supplier_id}/aging", response_model=AgingSupplierOut, summary="Balance âgée d'un fournisseur")
async def supplier_aging(
    supplier_id: int,
    as_of: date | None = None,
    ctx: RequestContext = Depends(require_permission(PERM["purchase_orders"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    data = await suppliers.aging(session, ctx, supplier_id=supplier_id, as_of=as_of)
    if not data["suppliers"]:
        return {
            "supplier_id": supplier_id,
            "supplier_code": None,
            "supplier_name": None,
            "current": Decimal("0"),
            "bucket_1_30": Decimal("0"),
            "bucket_31_60": Decimal("0"),
            "bucket_61_90": Decimal("0"),
            "bucket_90_plus": Decimal("0"),
            "total": Decimal("0"),
        }
    entry = data["suppliers"][0]
    return {
        "supplier_id": entry["supplier_id"],
        "supplier_code": entry["supplier_code"],
        "supplier_name": entry["supplier_name"],
        "current": entry["current"],
        "bucket_1_30": entry["1-30"],
        "bucket_31_60": entry["31-60"],
        "bucket_61_90": entry["61-90"],
        "bucket_90_plus": entry["90+"],
        "total": entry["total"],
    }
