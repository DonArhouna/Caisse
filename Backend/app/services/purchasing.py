"""Achats : bons de commande, réceptions, factures, paiements, retours fournisseur.

Une réception **validée** met à jour dans **une seule transaction** :
le stock (via `stock.apply_movement`), le CMUP (calculé par le service de stock),
les quantités reçues des lignes et le statut du bon de commande.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.organization import Site, Warehouse
from app.models.product import Product
from app.models.supplier import (
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseReceipt,
    PurchaseReceiptLine,
    Supplier,
    SupplierCreditNote,
    SupplierInvoice,
    SupplierInvoiceLine,
    SupplierPayment,
    SupplierPaymentAllocation,
    SupplierReturn,
    SupplierReturnLine,
)
from app.services import stock as stock_service
from app.services.numbering import next_document_code
from app.utils.format import quantize_amount

ZERO = Decimal("0")


class PurchaseError(ValueError):
    """Opération d'achat refusée (transition invalide, quantité, cohérence)."""


ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"sent", "cancelled"},
    "sent": {"partially_received", "received", "cancelled"},
    "partially_received": {"received", "cancelled"},
    "received": set(),
    "cancelled": set(),
}


def _company(ctx) -> int:
    if ctx.company_id is None:
        raise PurchaseError("Aucune société active")
    return int(ctx.company_id)


def _money(value: Any) -> Decimal:
    return quantize_amount(value or 0, 2) or ZERO


def _qty(value: Any) -> Decimal:
    return quantize_amount(value or 0, 3) or ZERO


def _price(value: Any) -> Decimal:
    return quantize_amount(value or 0, 4) or ZERO


async def _check_warehouse(session: AsyncSession, company_id: int, warehouse_id: int) -> Warehouse:
    warehouse = await session.get(Warehouse, warehouse_id)
    if warehouse is None:
        raise PurchaseError("Dépôt introuvable")
    site = await session.get(Site, warehouse.site_id)
    if site is None or site.company_id != company_id:
        raise PurchaseError("Dépôt d'une autre société")
    return warehouse


async def _supplier_or_404(session: AsyncSession, company_id: int, supplier_id: int) -> Supplier:
    supplier = await session.get(Supplier, supplier_id)
    if supplier is None or supplier.company_id != company_id or supplier.deleted_at is not None:
        raise PurchaseError("Fournisseur introuvable pour cette société")
    return supplier


# ── Bons de commande ──────────────────────────────────────────────────────


def compute_totals(lines: list[Any]) -> tuple[Decimal, Decimal, Decimal]:
    """Sous-total HT, TVA, total TTC — en `Decimal`, arrondi à 2 décimales."""
    subtotal = ZERO
    tax_total = ZERO
    for line in lines:
        base = _money(_qty(line.quantity) * _price(line.unit_price))
        tax = _money(base * _price(line.tax_rate) / Decimal("100"))
        subtotal += base
        tax_total += tax
    return _money(subtotal), _money(tax_total), _money(subtotal + tax_total)


async def create_purchase_order(session: AsyncSession, ctx, payload) -> PurchaseOrder:
    company_id = _company(ctx)
    await _supplier_or_404(session, company_id, payload.supplier_id)
    await _check_warehouse(session, company_id, payload.warehouse_id)
    if not payload.lines:
        raise PurchaseError("Un bon de commande doit contenir au moins une ligne")
    if ctx.site_id is None:
        raise PurchaseError("Un site actif est requis pour créer un bon de commande")

    for line in payload.lines:
        product = await session.get(Product, line.product_id)
        if product is None or product.company_id != company_id or product.deleted_at is not None:
            raise PurchaseError("Article introuvable pour cette société")
        if _qty(line.quantity) <= 0:
            raise PurchaseError("Quantité de commande invalide")

    subtotal, tax_total, total = compute_totals(payload.lines)
    code = await next_document_code(
        session, company_id=company_id, site_id=ctx.site_id, kind="purchase_order", prefix="BC"
    )
    order = PurchaseOrder(
        code=code,
        supplier_id=payload.supplier_id,
        company_id=company_id,
        site_id=ctx.site_id,
        warehouse_id=payload.warehouse_id,
        reference=payload.reference,
        status="draft",
        notes=payload.notes,
        subtotal=subtotal,
        total_tax=tax_total,
        total_amount=total,
        expected_at=payload.expected_at,
        ordered_at=datetime.now(UTC),
        ordered_by_id=ctx.user.id,
        created_by=ctx.user.id,
    )
    session.add(order)
    await session.flush()

    for line in payload.lines:
        product = await session.get(Product, line.product_id)
        base = _money(_qty(line.quantity) * _price(line.unit_price))
        session.add(
            PurchaseOrderLine(
                purchase_order_id=order.id,
                product_id=line.product_id,
                product_code=product.code if product else "",
                description=line.description or (product.name if product else None),
                quantity=_qty(line.quantity),
                unit_price=_price(line.unit_price),
                tax_rate=_price(line.tax_rate),
                line_total=base,
            )
        )
    await session.flush()
    await session.refresh(order, ["lines"])
    return order


async def update_purchase_order(session: AsyncSession, ctx, order: PurchaseOrder, payload) -> PurchaseOrder:
    """Modifie un brouillon : en-tête et lignes remplacés, totaux recalculés."""
    if order.status != "draft":
        raise PurchaseError(f"Modification impossible depuis le statut {order.status}")
    company_id = _company(ctx)
    if payload.supplier_id is not None:
        await _supplier_or_404(session, company_id, payload.supplier_id)
        order.supplier_id = payload.supplier_id
    if payload.warehouse_id is not None:
        await _check_warehouse(session, company_id, payload.warehouse_id)
        order.warehouse_id = payload.warehouse_id
    if payload.reference is not None:
        order.reference = payload.reference
    if payload.notes is not None:
        order.notes = payload.notes
    if payload.expected_at is not None:
        order.expected_at = payload.expected_at

    if payload.lines is not None:
        if not payload.lines:
            raise PurchaseError("Un bon de commande doit contenir au moins une ligne")
        for line in payload.lines:
            product = await session.get(Product, line.product_id)
            if product is None or product.company_id != company_id or product.deleted_at is not None:
                raise PurchaseError("Article introuvable pour cette société")
            if _qty(line.quantity) <= 0:
                raise PurchaseError("Quantité de commande invalide")
        await session.refresh(order, ["lines"])
        for line in list(order.lines):
            await session.delete(line)
        await session.flush()
        for line in payload.lines:
            product = await session.get(Product, line.product_id)
            session.add(
                PurchaseOrderLine(
                    purchase_order_id=order.id,
                    product_id=line.product_id,
                    product_code=product.code if product else "",
                    description=line.description or (product.name if product else None),
                    quantity=_qty(line.quantity),
                    unit_price=_price(line.unit_price),
                    tax_rate=_price(line.tax_rate),
                    line_total=_money(_qty(line.quantity) * _price(line.unit_price)),
                )
            )
        subtotal, tax_total, total = compute_totals(payload.lines)
        order.subtotal = subtotal
        order.total_tax = tax_total
        order.total_amount = total
    await session.flush()
    await session.refresh(order, ["lines"])
    return order


async def list_purchase_orders(
    session: AsyncSession,
    ctx,
    *,
    page: int = 1,
    page_size: int = 25,
    status: str | None = None,
    supplier_id: int | None = None,
    search: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> tuple[list[PurchaseOrder], int]:
    company_id = _company(ctx)
    stmt = select(PurchaseOrder).where(PurchaseOrder.company_id == company_id, PurchaseOrder.deleted_at.is_(None))
    if ctx.site_id is not None:
        stmt = stmt.where(PurchaseOrder.site_id == ctx.site_id)
    if status:
        stmt = stmt.where(PurchaseOrder.status == status)
    if supplier_id is not None:
        stmt = stmt.where(PurchaseOrder.supplier_id == supplier_id)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(or_(PurchaseOrder.code.ilike(pattern), PurchaseOrder.reference.ilike(pattern)))
    if date_from is not None:
        stmt = stmt.where(PurchaseOrder.ordered_at >= datetime.combine(date_from, datetime.min.time(), tzinfo=UTC))
    if date_to is not None:
        stmt = stmt.where(
            PurchaseOrder.ordered_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time(), tzinfo=UTC)
        )
    total = int(await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = (
        await session.execute(
            stmt.order_by(PurchaseOrder.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
    ).scalars()
    return list(rows), total


async def get_purchase_order(session: AsyncSession, ctx, order_id: int) -> PurchaseOrder | None:
    company_id = ctx.company_id
    stmt = select(PurchaseOrder).where(
        PurchaseOrder.id == order_id,
        PurchaseOrder.deleted_at.is_(None),
    )
    if company_id is not None:
        stmt = stmt.where(PurchaseOrder.company_id == company_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def transition_purchase_order(
    session: AsyncSession, ctx, order: PurchaseOrder, target: str, reason: str | None = None
) -> PurchaseOrder:
    if target not in ALLOWED_TRANSITIONS.get(order.status, set()):
        raise PurchaseError(f"Transition {order.status} → {target} refusée")
    if target == "sent":
        order.status = "sent"
        order.sent_at = datetime.now(UTC)
    elif target == "cancelled":
        received = int(
            await session.scalar(
                select(func.count())
                .select_from(PurchaseReceipt)
                .where(
                    PurchaseReceipt.purchase_order_id == order.id,
                    PurchaseReceipt.status == "validated",
                    PurchaseReceipt.deleted_at.is_(None),
                )
            )
            or 0
        )
        if received:
            raise PurchaseError("Impossible d'annuler un bon de commande déjà partiellement reçu")
        order.status = "cancelled"
        order.cancelled_at = datetime.now(UTC)
        order.cancel_reason = reason
    elif target in {"received", "partially_received"}:
        # Statuts pilotés par les réceptions : uniquement via `recompute_order_status`.
        raise PurchaseError("Le statut de réception est calculé automatiquement")
    await session.flush()
    return order


async def recompute_order_status(session: AsyncSession, order: PurchaseOrder) -> PurchaseOrder:
    await session.refresh(order, ["lines"])
    remaining = sum((Decimal(line.remaining) for line in order.lines), ZERO)
    received = sum((Decimal(line.quantity_received or 0) for line in order.lines), ZERO)
    if remaining <= 0:
        order.status = "received"
    elif received > 0:
        order.status = "partially_received"
    await session.flush()
    return order


# ── Réceptions ────────────────────────────────────────────────────────────


async def create_receipt(session: AsyncSession, ctx, order: PurchaseOrder, payload) -> PurchaseReceipt:
    if order.status not in {"draft", "sent", "partially_received"}:
        raise PurchaseError(f"Réception impossible depuis le statut {order.status}")
    await session.refresh(order, ["lines"])
    lines_by_id = {line.id: line for line in order.lines}
    if not payload.lines:
        raise PurchaseError("Une réception doit contenir au moins une ligne")

    prepared: list[tuple[PurchaseOrderLine, Decimal]] = []
    for item in payload.lines:
        line = lines_by_id.get(item.purchase_order_line_id)
        if line is None:
            raise PurchaseError("Ligne de commande inconnue")
        quantity = _qty(item.quantity_received)
        if quantity <= 0:
            raise PurchaseError("Quantité reçue invalide")
        if quantity > Decimal(line.remaining) and not settings.allow_over_receipt:
            raise PurchaseError(
                f"Quantité reçue supérieure au restant dû pour {line.product_code} (restant : {line.remaining})"
            )
        prepared.append((line, quantity))

    warehouse_id = order.warehouse_id
    requested_warehouse = getattr(payload, "warehouse_id", None)
    if requested_warehouse is not None:
        warehouse = await _check_warehouse(session, order.company_id, requested_warehouse)
        if warehouse.site_id != order.site_id:
            raise PurchaseError("Le dépôt de réception doit appartenir au site du bon de commande")
        warehouse_id = warehouse.id

    code = await next_document_code(
        session, company_id=order.company_id, site_id=order.site_id, kind="purchase_receipt", prefix="RC"
    )
    receipt = PurchaseReceipt(
        code=code,
        purchase_order_id=order.id,
        supplier_id=order.supplier_id,
        company_id=order.company_id,
        site_id=order.site_id,
        warehouse_id=warehouse_id,
        status="draft",
        notes=payload.notes,
        received_by_id=ctx.user.id,
        created_by=ctx.user.id,
    )
    session.add(receipt)
    await session.flush()

    total_quantity = ZERO
    total_amount = ZERO
    total_tax = ZERO
    for line, quantity in prepared:
        unit_cost = _price(line.unit_price)
        base = _money(quantity * unit_cost)
        tax = _money(base * _price(line.tax_rate) / Decimal("100"))
        total_quantity += quantity
        total_amount += base
        total_tax += tax
        session.add(
            PurchaseReceiptLine(
                receipt_id=receipt.id,
                purchase_order_line_id=line.id,
                product_id=line.product_id,
                product_code=line.product_code,
                quantity_expected=Decimal(line.remaining),
                quantity_received=quantity,
                unit_cost=unit_cost,
                tax_rate=line.tax_rate,
                line_total=base,
            )
        )
    receipt.total_quantity = _qty(total_quantity)
    receipt.total_amount = _money(total_amount)
    receipt.total_tax = _money(total_tax)
    await session.flush()
    await session.refresh(receipt, ["lines"])
    return receipt


async def validate_receipt(session: AsyncSession, ctx, receipt: PurchaseReceipt) -> PurchaseReceipt:
    """Valide la réception : stock + CMUP + statut du bon de commande, en une transaction."""
    if receipt.status != "draft":
        raise PurchaseError(f"Réception déjà traitée (statut {receipt.status})")

    order = await session.get(PurchaseOrder, receipt.purchase_order_id)
    if order is None:
        raise PurchaseError("Bon de commande introuvable")
    if order.status not in {"sent", "partially_received"}:
        raise PurchaseError(
            f"Réception impossible : le bon de commande est au statut {order.status} "
            "(attendu : envoyé ou partiellement reçu)"
        )
    await session.refresh(order, ["lines"])
    lines_by_id = {line.id: line for line in order.lines}
    await session.refresh(receipt, ["lines"])

    # Tout contrôler avant la première écriture : une ligne refusée ne laisse rien.
    prepared: list[tuple[PurchaseReceiptLine, PurchaseOrderLine | None, Decimal]] = []
    for line in receipt.lines:
        order_line = lines_by_id.get(line.purchase_order_line_id)
        if order_line is not None:
            new_received = _qty(order_line.quantity_received) + _qty(line.quantity_received)
            if new_received > _qty(order_line.quantity) and not settings.allow_over_receipt:
                raise PurchaseError(
                    f"Quantité reçue supérieure à la quantité commandée pour {line.product_code} "
                    f"(commandée : {order_line.quantity}, déjà reçue : {order_line.quantity_received}, "
                    f"cette réception : {line.quantity_received})"
                )
            prepared.append((line, order_line, new_received))
        else:
            prepared.append((line, None, _qty(line.quantity_received)))

    for line, order_line, new_received in prepared:
        await stock_service.apply_movement(
            session,
            ctx,
            product_id=line.product_id,
            warehouse_id=receipt.warehouse_id,
            movement_type="receipt",
            quantity=line.quantity_received,
            unit_cost=line.unit_cost,
            source_type="purchase_receipt",
            source_id=receipt.id,
            reference=receipt.code,
        )
        if order_line is not None:
            order_line.quantity_received = new_received

    receipt.status = "validated"
    receipt.received_at = datetime.now(UTC)
    receipt.received_by_id = ctx.user.id
    await session.flush()
    await recompute_order_status(session, order)
    return receipt


async def list_receipts(
    session: AsyncSession, ctx, *, purchase_order_id: int | None = None, page: int = 1, page_size: int = 25
) -> tuple[list[PurchaseReceipt], int]:
    company_id = _company(ctx)
    stmt = select(PurchaseReceipt).where(PurchaseReceipt.company_id == company_id, PurchaseReceipt.deleted_at.is_(None))
    if purchase_order_id is not None:
        stmt = stmt.where(PurchaseReceipt.purchase_order_id == purchase_order_id)
    total = int(await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = (
        await session.execute(
            stmt.order_by(PurchaseReceipt.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
    ).scalars()
    return list(rows), total


# ── Factures fournisseur ──────────────────────────────────────────────────


async def create_invoice_from_receipt(session: AsyncSession, ctx, receipt: PurchaseReceipt, payload) -> SupplierInvoice:
    """Contrôle de cohérence avec la réception (quantités et prix)."""
    if receipt.status != "validated":
        raise PurchaseError("La réception doit être validée avant facturation")
    await session.refresh(receipt, ["lines"])
    receipt_lines = {line.product_id: line for line in receipt.lines}

    supplier = await _supplier_or_404(session, receipt.company_id, receipt.supplier_id)
    issue_date = payload.issue_date or date.today()
    due_date = payload.due_date or issue_date + timedelta(days=int(supplier.payment_terms_days or 0))

    prepared: list[dict[str, Any]] = []
    for item in payload.lines or []:
        reference = receipt_lines.get(item.product_id)
        if reference is None:
            raise PurchaseError("Article absent de la réception facturée")
        if _qty(item.quantity) > _qty(reference.quantity_received):
            raise PurchaseError(f"Quantité facturée supérieure à la quantité reçue pour {reference.product_code}")
        if abs(_price(item.unit_price) - _price(reference.unit_cost)) > Decimal("0.01"):
            raise PurchaseError(
                f"Prix facturé incohérent avec la réception pour {reference.product_code} "
                f"(reçu à {reference.unit_cost}, facturé à {item.unit_price})"
            )
        prepared.append(
            {
                "product_id": item.product_id,
                "product_code": reference.product_code,
                "description": item.description,
                "quantity": _qty(item.quantity),
                "unit_price": _price(item.unit_price),
                "tax_rate": _price(item.tax_rate),
            }
        )

    if not prepared:  # facture totale par défaut
        prepared = [
            {
                "product_id": line.product_id,
                "product_code": line.product_code,
                "description": None,
                "quantity": _qty(line.quantity_received),
                "unit_price": _price(line.unit_cost),
                "tax_rate": line.tax_rate,
            }
            for line in receipt.lines
        ]

    subtotal = sum((_money(item["quantity"] * item["unit_price"]) for item in prepared), ZERO)
    tax_total = sum(
        (_money(_money(item["quantity"] * item["unit_price"]) * item["tax_rate"] / 100) for item in prepared), ZERO
    )
    total = _money(subtotal + tax_total)

    code = await next_document_code(
        session, company_id=receipt.company_id, site_id=receipt.site_id, kind="supplier_invoice", prefix="FF"
    )
    invoice = SupplierInvoice(
        code=code,
        purchase_receipt_id=receipt.id,
        supplier_id=receipt.supplier_id,
        company_id=receipt.company_id,
        site_id=receipt.site_id,
        reference=payload.reference,
        status="approved",
        issue_date=issue_date,
        due_date=due_date,
        notes=payload.notes,
        subtotal=_money(subtotal),
        total_tax=_money(tax_total),
        total_amount=total,
        paid_amount=ZERO,
        remaining_amount=total,
        created_by=ctx.user.id,
    )
    session.add(invoice)
    await session.flush()

    for item in prepared:
        session.add(
            SupplierInvoiceLine(
                invoice_id=invoice.id,
                product_id=item["product_id"],
                product_code=item["product_code"],
                description=item["description"],
                quantity=item["quantity"],
                unit_price=item["unit_price"],
                tax_rate=item["tax_rate"],
                line_total=_money(item["quantity"] * item["unit_price"]),
            )
        )
    await session.flush()
    return invoice


async def list_invoices(
    session: AsyncSession,
    ctx,
    *,
    supplier_id: int | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[SupplierInvoice], int]:
    company_id = _company(ctx)
    stmt = select(SupplierInvoice).where(SupplierInvoice.company_id == company_id, SupplierInvoice.deleted_at.is_(None))
    if supplier_id is not None:
        stmt = stmt.where(SupplierInvoice.supplier_id == supplier_id)
    if status:
        stmt = stmt.where(SupplierInvoice.status == status)
    total = int(await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = (
        await session.execute(
            stmt.order_by(SupplierInvoice.issue_date.desc().nullslast(), SupplierInvoice.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars()
    return list(rows), total


# ── Paiements ─────────────────────────────────────────────────────────────


async def create_payment(session: AsyncSession, ctx, payload) -> SupplierPayment:
    company_id = _company(ctx)
    await _supplier_or_404(session, company_id, payload.supplier_id)
    amount = _money(payload.amount)
    if amount <= 0:
        raise PurchaseError("Montant de paiement invalide")
    if not payload.allocations:
        raise PurchaseError("Affectez le paiement à au moins une facture")

    allocations: list[tuple[SupplierInvoice, Decimal]] = []
    allocated = ZERO
    for item in payload.allocations:
        invoice = await session.get(SupplierInvoice, item.invoice_id)
        if (
            invoice is None
            or invoice.company_id != company_id
            or invoice.supplier_id != payload.supplier_id
            or invoice.deleted_at is not None
        ):
            raise PurchaseError("Facture introuvable pour ce fournisseur")
        if invoice.status == "cancelled":
            raise PurchaseError("Facture annulée : paiement impossible")
        remaining = Decimal(invoice.remaining_amount or 0)
        part = _money(item.amount)
        if part <= 0:
            raise PurchaseError("Montant d'affectation invalide")
        if part > remaining:
            raise PurchaseError(f"Affectation supérieure au restant dû de {invoice.code} (restant : {remaining})")
        allocated += part
        allocations.append((invoice, part))

    if allocated > amount:
        raise PurchaseError("Le total des affectations dépasse le montant du paiement")

    code = await next_document_code(
        session, company_id=company_id, site_id=ctx.site_id, kind="supplier_payment", prefix="PA"
    )
    payment = SupplierPayment(
        code=code,
        supplier_id=payload.supplier_id,
        company_id=company_id,
        site_id=ctx.site_id or 0,
        payment_method_id=payload.payment_method_id,
        amount=amount,
        reference=payload.reference,
        payment_date=payload.payment_date or date.today(),
        paid_by_id=ctx.user.id,
        notes=payload.notes,
        created_by=ctx.user.id,
    )
    session.add(payment)
    await session.flush()

    for invoice, part in allocations:
        invoice.paid_amount = _money(Decimal(invoice.paid_amount or 0) + part)
        invoice.remaining_amount = _money(Decimal(invoice.total_amount or 0) - Decimal(invoice.paid_amount))
        invoice.status = "paid" if invoice.remaining_amount <= 0 else "partially_paid"
        session.add(SupplierPaymentAllocation(payment_id=payment.id, invoice_id=invoice.id, amount=part))

    await session.flush()
    await session.refresh(payment, ["allocations"])
    return payment


# ── Retours et avoirs ─────────────────────────────────────────────────────


async def create_return(session: AsyncSession, ctx, payload) -> SupplierReturn:
    company_id = _company(ctx)
    await _supplier_or_404(session, company_id, payload.supplier_id)
    await _check_warehouse(session, company_id, payload.warehouse_id)
    if not payload.lines:
        raise PurchaseError("Un retour doit contenir au moins une ligne")
    if ctx.site_id is None:
        raise PurchaseError("Un site actif est requis")

    for line in payload.lines:
        product = await session.get(Product, line.product_id)
        if product is None or product.company_id != company_id or product.deleted_at is not None:
            raise PurchaseError("Article introuvable pour cette société")

    code = await next_document_code(
        session, company_id=company_id, site_id=ctx.site_id, kind="supplier_return", prefix="RT"
    )
    total = ZERO
    prepared = []
    for line in payload.lines:
        quantity = _qty(line.quantity)
        if quantity <= 0:
            raise PurchaseError("Quantité de retour invalide")
        unit_cost = _price(line.unit_cost)
        amount = _money(quantity * unit_cost)
        total += amount
        prepared.append((line.product_id, quantity, unit_cost, amount))

    supplier_return = SupplierReturn(
        code=code,
        supplier_id=payload.supplier_id,
        company_id=company_id,
        site_id=ctx.site_id,
        warehouse_id=payload.warehouse_id,
        purchase_receipt_id=payload.purchase_receipt_id,
        status="validated",
        reason=payload.reason,
        total_amount=_money(total),
        returned_at=datetime.now(UTC),
        validated_by_id=ctx.user.id,
        created_by=ctx.user.id,
    )
    session.add(supplier_return)
    await session.flush()

    for product_id, quantity, unit_cost, amount in prepared:
        await stock_service.apply_movement(
            session,
            ctx,
            product_id=product_id,
            warehouse_id=payload.warehouse_id,
            movement_type="supplier_return",
            quantity=quantity,
            unit_cost=unit_cost,
            source_type="supplier_return",
            source_id=supplier_return.id,
            reference=supplier_return.code,
        )
        session.add(
            SupplierReturnLine(
                return_id=supplier_return.id,
                product_id=product_id,
                quantity=quantity,
                unit_cost=unit_cost,
                line_total=amount,
            )
        )

    credit_code = await next_document_code(
        session, company_id=company_id, site_id=ctx.site_id, kind="supplier_credit_note", prefix="AV"
    )
    credit = SupplierCreditNote(
        code=credit_code,
        supplier_id=payload.supplier_id,
        company_id=company_id,
        site_id=ctx.site_id,
        supplier_invoice_id=payload.supplier_invoice_id,
        reference=supplier_return.code,
        reason=payload.reason or "Retour fournisseur",
        amount=_money(total),
        status="issued",
        issued_by_id=ctx.user.id,
    )
    session.add(credit)
    await session.flush()
    supplier_return.credit_note_id = credit.id
    await session.flush()
    await session.refresh(supplier_return, ["lines"])
    return supplier_return
