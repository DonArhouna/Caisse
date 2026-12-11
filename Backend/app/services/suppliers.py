"""Fournisseurs : CRUD, contacts, articles fournis, dettes (balance âgée), relevé."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.product import Product
from app.models.supplier import (
    Supplier,
    SupplierContact,
    SupplierInvoice,
    SupplierPayment,
    SupplierProduct,
)
from app.repositories.base import BaseRepository, apply_tenant_scope
from app.utils.format import quantize_amount

BUCKETS = ("current", "1-30", "31-60", "61-90", "90+")


class SupplierError(ValueError):
    """Donnée fournisseur invalide (code déjà pris, société incohérente)."""


class SupplierRepository(BaseRepository[Supplier]):
    model = Supplier
    default_order = Supplier.name


def _company(ctx) -> int:
    if ctx.company_id is None:
        raise SupplierError("Aucune société active")
    return int(ctx.company_id)


async def list_suppliers(
    session: AsyncSession,
    ctx,
    *,
    page: int = 1,
    page_size: int = 25,
    search: str | None = None,
    is_active: bool | None = None,
    sort: str = "name",
    order: str = "asc",
) -> tuple[list[Supplier], int]:
    repo = SupplierRepository(session, ctx)
    stmt = repo.base_query()
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Supplier.code.ilike(pattern),
                Supplier.name.ilike(pattern),
                Supplier.email.ilike(pattern),
                Supplier.fiscal_id.ilike(pattern),
            )
        )
    if is_active is not None:
        stmt = stmt.where(Supplier.is_active.is_(is_active))
    column = {"name": Supplier.name, "code": Supplier.code, "created_at": Supplier.created_at}.get(sort, Supplier.name)
    return await repo.paginate(
        page=page,
        page_size=page_size,
        stmt=stmt,
        order_by=column.desc() if order.lower() == "desc" else column.asc(),
    )


async def get_supplier(session: AsyncSession, ctx, supplier_id: int) -> Supplier | None:
    return await SupplierRepository(session, ctx).get(supplier_id)


async def _check_code(session: AsyncSession, company_id: int, code: str, *, exclude_id: int | None = None) -> None:
    stmt = select(Supplier.id).where(
        Supplier.company_id == company_id, Supplier.code == code, Supplier.deleted_at.is_(None)
    )
    if exclude_id is not None:
        stmt = stmt.where(Supplier.id != exclude_id)
    if (await session.execute(stmt)).scalar_one_or_none() is not None:
        raise SupplierError(f"Un fournisseur avec le code {code} existe déjà")


async def create_supplier(session: AsyncSession, ctx, payload) -> Supplier:
    company_id = _company(ctx)
    code = payload.code.strip().upper()
    await _check_code(session, company_id, code)

    supplier = Supplier(**payload.model_dump(exclude={"contacts"}, exclude_unset=True))
    supplier.code = code
    supplier.company_id = company_id
    supplier.site_id = ctx.site_id
    supplier.credit_limit = quantize_amount(payload.credit_limit or 0, 2) or Decimal("0")
    repo = SupplierRepository(session, ctx)
    repo.assign_scope(supplier)
    session.add(supplier)
    await session.flush()
    if payload.contacts is not None:
        await _replace_contacts(session, supplier, payload.contacts)
    return supplier


async def update_supplier(session: AsyncSession, ctx, supplier: Supplier, payload) -> Supplier:
    data = payload.model_dump(exclude_unset=True, exclude={"contacts"})
    if data.get("code"):
        code = str(data["code"]).strip().upper()
        if code != supplier.code:
            await _check_code(session, supplier.company_id, code, exclude_id=supplier.id)
        data["code"] = code
    if "credit_limit" in data:
        data["credit_limit"] = quantize_amount(data["credit_limit"] or 0, 2) or Decimal("0")
    for key, value in data.items():
        setattr(supplier, key, value.strip() if isinstance(value, str) else value)
    await session.flush()
    if payload.contacts is not None:
        await _replace_contacts(session, supplier, payload.contacts)
    return supplier


async def delete_supplier(session: AsyncSession, ctx, supplier: Supplier) -> Supplier:
    from app.models.common import now_utc

    open_orders = int(
        await session.scalar(
            select(func.count())
            .select_from(SupplierInvoice)
            .where(
                SupplierInvoice.supplier_id == supplier.id,
                SupplierInvoice.deleted_at.is_(None),
                SupplierInvoice.remaining_amount > 0,
                SupplierInvoice.status != "cancelled",
            )
        )
        or 0
    )
    if open_orders:
        raise SupplierError("Impossible de supprimer un fournisseur avec des factures non soldées")
    supplier.deleted_at = now_utc()
    supplier.is_active = False
    await session.flush()
    return supplier


async def _replace_contacts(session: AsyncSession, supplier: Supplier, contacts: list[Any]) -> None:
    existing = list(
        (await session.execute(select(SupplierContact).where(SupplierContact.supplier_id == supplier.id)))
        .scalars()
        .all()
    )
    for row in existing:
        await session.delete(row)
    await session.flush()
    primary_set = False
    for contact in contacts:
        is_primary = bool(contact.is_primary) and not primary_set
        primary_set = primary_set or is_primary
        session.add(
            SupplierContact(
                supplier_id=supplier.id,
                name=contact.name,
                role=contact.role,
                email=contact.email,
                phone=contact.phone,
                mobile=contact.mobile,
                is_primary=is_primary,
                notes=contact.notes,
            )
        )
    await session.flush()


async def list_contacts(session: AsyncSession, supplier: Supplier) -> list[SupplierContact]:
    return list(
        (
            await session.execute(
                select(SupplierContact)
                .where(SupplierContact.supplier_id == supplier.id, SupplierContact.deleted_at.is_(None))
                .order_by(SupplierContact.is_primary.desc(), SupplierContact.name)
            )
        )
        .scalars()
        .all()
    )


# ── Articles fournis ──────────────────────────────────────────────────────


async def list_supplier_products(session: AsyncSession, ctx, supplier: Supplier) -> list[dict[str, Any]]:
    stmt = (
        select(SupplierProduct, Product)
        .join(Product, Product.id == SupplierProduct.product_id)
        .where(
            SupplierProduct.supplier_id == supplier.id,
            SupplierProduct.deleted_at.is_(None),
            Product.deleted_at.is_(None),
        )
        .order_by(SupplierProduct.is_primary.desc(), Product.name)
    )
    rows = (await session.execute(stmt)).all()
    return [
        {
            "id": link.id,
            "product_id": product.id,
            "product_code": product.code,
            "product_name": product.name,
            "supplier_reference": link.supplier_reference,
            "purchase_price": link.purchase_price,
            "lead_time_days": link.lead_time_days,
            "min_order_quantity": link.min_order_quantity,
            "is_primary": link.is_primary,
            "is_active": link.is_active,
        }
        for link, product in rows
    ]


async def link_product(session: AsyncSession, ctx, supplier: Supplier, payload) -> SupplierProduct:
    product = await session.get(Product, payload.product_id)
    if product is None or product.company_id != supplier.company_id or product.deleted_at is not None:
        raise SupplierError("Article introuvable pour cette société")

    existing = (
        await session.execute(
            select(SupplierProduct).where(
                SupplierProduct.supplier_id == supplier.id,
                SupplierProduct.product_id == product.id,
                SupplierProduct.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()

    link = existing or SupplierProduct(supplier_id=supplier.id, product_id=product.id, company_id=supplier.company_id)
    link.supplier_reference = payload.supplier_reference
    link.purchase_price = quantize_amount(payload.purchase_price or 0, 4) or Decimal("0")
    link.lead_time_days = payload.lead_time_days
    link.min_order_quantity = quantize_amount(payload.min_order_quantity or 1, 3) or Decimal("1")
    link.is_active = payload.is_active

    if payload.is_primary:
        others = (
            await session.execute(
                select(SupplierProduct).where(
                    SupplierProduct.product_id == product.id,
                    SupplierProduct.deleted_at.is_(None),
                )
            )
        ).scalars()
        for other in others:
            other.is_primary = False
        product.supplier_id = supplier.id
    link.is_primary = payload.is_primary

    if existing is None:
        session.add(link)
    await session.flush()
    return link


async def unlink_product(session: AsyncSession, supplier: Supplier, link_id: int) -> None:
    from app.models.common import now_utc

    link = await session.get(SupplierProduct, link_id)
    if link is None or link.supplier_id != supplier.id:
        raise SupplierError("Lien article/fournisseur introuvable")
    link.deleted_at = now_utc()
    link.is_active = False
    await session.flush()


# ── Dettes ────────────────────────────────────────────────────────────────


def _bucket_for(due: date | None, today: date) -> str:
    if due is None or due >= today:
        return "current"
    days = (today - due).days
    if days <= 30:
        return "1-30"
    if days <= 60:
        return "31-60"
    if days <= 90:
        return "61-90"
    return "90+"


async def aging(
    session: AsyncSession, ctx, *, supplier_id: int | None = None, as_of: date | None = None
) -> dict[str, Any]:
    """Balance âgée : non échu, 1-30, 31-60, 61-90, +90 jours."""
    company_id = _company(ctx)
    today = as_of or date.today()
    stmt = (
        select(SupplierInvoice, Supplier)
        .join(Supplier, Supplier.id == SupplierInvoice.supplier_id)
        .where(
            SupplierInvoice.company_id == company_id,
            SupplierInvoice.deleted_at.is_(None),
            SupplierInvoice.status != "cancelled",
            SupplierInvoice.remaining_amount > 0,
        )
    )
    if supplier_id is not None:
        stmt = stmt.where(SupplierInvoice.supplier_id == supplier_id)

    rows = (await session.execute(stmt)).all()
    totals = {bucket: Decimal("0") for bucket in BUCKETS}
    by_supplier: dict[int, dict[str, Any]] = {}

    for invoice, supplier in rows:
        bucket = _bucket_for(invoice.due_date, today)
        amount = Decimal(invoice.remaining_amount or 0)
        totals[bucket] += amount
        entry = by_supplier.setdefault(
            supplier.id,
            {
                "supplier_id": supplier.id,
                "supplier_code": supplier.code,
                "supplier_name": supplier.name,
                **{key: Decimal("0") for key in BUCKETS},
                "total": Decimal("0"),
            },
        )
        entry[bucket] += amount
        entry["total"] += amount

    grand_total = sum(totals.values())
    return {
        "as_of": today,
        "buckets": totals,
        "total": grand_total,
        "suppliers": sorted(by_supplier.values(), key=lambda item: item["total"], reverse=True),
    }


async def statement(session: AsyncSession, ctx, supplier: Supplier, *, date_from: date | None = None) -> dict[str, Any]:
    """Relevé fournisseur : factures, paiements et solde."""
    company_id = _company(ctx)
    invoice_stmt = select(SupplierInvoice).where(
        SupplierInvoice.company_id == company_id,
        SupplierInvoice.supplier_id == supplier.id,
        SupplierInvoice.deleted_at.is_(None),
    )
    payment_stmt = select(SupplierPayment).where(
        SupplierPayment.company_id == company_id,
        SupplierPayment.supplier_id == supplier.id,
        SupplierPayment.deleted_at.is_(None),
    )
    if date_from is not None:
        invoice_stmt = invoice_stmt.where(SupplierInvoice.issue_date >= date_from)
        payment_stmt = payment_stmt.where(SupplierPayment.payment_date >= date_from)

    invoices = list((await session.execute(invoice_stmt.order_by(SupplierInvoice.issue_date.desc()))).scalars())
    payments = list((await session.execute(payment_stmt.order_by(SupplierPayment.payment_date.desc()))).scalars())

    balance = sum((Decimal(invoice.remaining_amount or 0) for invoice in invoices), Decimal("0"))
    return {
        "supplier_id": supplier.id,
        "balance": balance,
        "total_invoiced": sum((Decimal(inv.total_amount or 0) for inv in invoices), Decimal("0")),
        "total_paid": sum((Decimal(pay.amount or 0) for pay in payments), Decimal("0")),
        "invoices": [
            {
                "id": inv.id,
                "code": inv.code,
                "reference": inv.reference,
                "issue_date": inv.issue_date,
                "due_date": inv.due_date,
                "status": inv.status,
                "total_amount": inv.total_amount,
                "paid_amount": inv.paid_amount,
                "remaining_amount": inv.remaining_amount,
            }
            for inv in invoices
        ],
        "payments": [
            {
                "id": pay.id,
                "code": pay.code,
                "payment_date": pay.payment_date,
                "amount": pay.amount,
                "reference": pay.reference,
            }
            for pay in payments
        ],
    }


async def supplier_scope_ids(session: AsyncSession, ctx) -> list[int]:
    """Identifiants des fournisseurs visibles (utile aux documents rattachés)."""
    stmt = apply_tenant_scope(select(Supplier.id).where(Supplier.deleted_at.is_(None)), Supplier, ctx, predicate=None)
    return list((await session.execute(stmt)).scalars().all())
