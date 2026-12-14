"""Clients : CRUD, client de passage, créances calculées, relevé et balance âgée.

Le solde d'un client n'est jamais une colonne : il est **calculé** depuis le
journal (factures, paiements, avoirs, acomptes). Seul `Customer` est modifiable ;
les écritures de créance passent par `record_payment()` et les documents de vente.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.common import now_utc
from app.models.customer import (
    PASSAGE_CUSTOMER_CODE,
    Customer,
    CustomerCreditNote,
    CustomerDeposit,
)
from app.models.organization import PaymentMethod
from app.models.sale import Invoice, InvoicePayment
from app.models.taxes import TaxCode, TaxRegime
from app.repositories.base import BaseRepository
from app.utils.format import quantize_amount

BUCKETS = ("current", "1-30", "31-60", "61-90", "90+")
_BUCKET_KEYS = {
    "current": "current",
    "1-30": "bucket_1_30",
    "31-60": "bucket_31_60",
    "61-90": "bucket_61_90",
    "90+": "bucket_90_plus",
}
INACTIVE_INVOICE_STATUSES = ("draft", "cancelled", "voided", "refunded")
MAX_PAGE_SIZE = 200


class CustomerError(ValueError):
    """Donnée client invalide (code pris, client protégé, plafond dépassé…)."""


class CustomerRepository(BaseRepository[Customer]):
    model = Customer
    default_order = Customer.name


def _company(ctx) -> int:
    if ctx.company_id is None:
        raise CustomerError("Aucune société active")
    return int(ctx.company_id)


def _money(value: Any) -> Decimal:
    if value is None:
        return Decimal("0")
    return Decimal(str(value))


def _fmt(value: Any) -> str:
    """Montant API : chaîne à 2 décimales (jamais un float JSON)."""
    return str(_money(value).quantize(Decimal("0.01")))


def _bucket_for(due: datetime | date | None, today: date) -> str:
    due_date = due.date() if isinstance(due, datetime) else due
    if due_date is None or due_date >= today:
        return "current"
    days = (today - due_date).days
    if days <= 30:
        return "1-30"
    if days <= 60:
        return "31-60"
    if days <= 90:
        return "61-90"
    return "90+"


# ── CRUD ───────────────────────────────────────────────────────────────────


async def list_customers(
    session: AsyncSession,
    ctx,
    *,
    page: int = 1,
    page_size: int = 25,
    search: str | None = None,
    is_active: bool | None = None,
    customer_type: str | None = None,
    sort: str = "name",
    order: str = "asc",
) -> tuple[list[Customer], int]:
    repo = CustomerRepository(session, ctx)
    stmt = repo.base_query()
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Customer.code.ilike(pattern),
                Customer.name.ilike(pattern),
                Customer.email.ilike(pattern),
                Customer.phone.ilike(pattern),
                Customer.fiscal_id.ilike(pattern),
                Customer.external_id.ilike(pattern),
            )
        )
    if is_active is not None:
        stmt = stmt.where(Customer.is_active.is_(is_active))
    if customer_type is not None:
        stmt = stmt.where(Customer.type == customer_type)
    column = {
        "name": Customer.name,
        "code": Customer.code,
        "created_at": Customer.created_at,
        "credit_limit": Customer.credit_limit,
    }.get(sort, Customer.name)
    return await repo.paginate(
        page=page,
        page_size=min(max(page_size, 1), MAX_PAGE_SIZE),
        stmt=stmt,
        order_by=column.desc() if order.lower() == "desc" else column.asc(),
    )


async def get_customer(session: AsyncSession, ctx, customer_id: int) -> Customer | None:
    return await CustomerRepository(session, ctx).get(customer_id)


async def _check_code(session: AsyncSession, company_id: int, code: str, *, exclude_id: int | None = None) -> None:
    stmt = select(Customer.id).where(
        Customer.company_id == company_id, Customer.code == code, Customer.deleted_at.is_(None)
    )
    if exclude_id is not None:
        stmt = stmt.where(Customer.id != exclude_id)
    if (await session.execute(stmt)).scalar_one_or_none() is not None:
        raise CustomerError(f"Un client avec le code {code} existe déjà")


async def _validate_references(session: AsyncSession, company_id: int, data: dict[str, Any]) -> None:
    """Les codes de taxe / régime et le moyen de paiement doivent appartenir à la société."""
    if data.get("tax_code_id") is not None:
        tax_code = await session.get(TaxCode, data["tax_code_id"])
        if tax_code is None or tax_code.company_id != company_id or tax_code.deleted_at is not None:
            raise CustomerError("Code de taxe introuvable pour cette société")
    if data.get("tax_regime_id") is not None:
        regime = await session.get(TaxRegime, data["tax_regime_id"])
        if regime is None or regime.company_id != company_id or regime.deleted_at is not None:
            raise CustomerError("Régime de taxe introuvable pour cette société")
    if data.get("payment_method_id") is not None:
        method = await session.get(PaymentMethod, data["payment_method_id"])
        if method is None or method.company_id != company_id or method.deleted_at is not None:
            raise CustomerError("Moyen de paiement introuvable pour cette société")


async def create_customer(session: AsyncSession, ctx, payload) -> Customer:
    company_id = _company(ctx)
    code = payload.code.strip().upper()
    await _check_code(session, company_id, code)
    data = payload.model_dump(exclude_unset=True)
    await _validate_references(session, company_id, data)

    customer = Customer(**data)
    customer.code = code
    customer.company_id = company_id
    customer.site_id = ctx.site_id
    customer.credit_limit = quantize_amount(payload.credit_limit or 0, 2) or Decimal("0")
    customer.created_by = ctx.user.id
    CustomerRepository(session, ctx).assign_scope(customer)
    session.add(customer)
    await session.flush()
    return customer


async def update_customer(session: AsyncSession, ctx, customer: Customer, payload) -> Customer:
    if customer.is_passage:
        raise CustomerError("Le client de passage ne peut pas être modifié")
    data = payload.model_dump(exclude_unset=True)
    if data.get("code"):
        code = str(data["code"]).strip().upper()
        if code != customer.code:
            await _check_code(session, customer.company_id, code, exclude_id=customer.id)
        data["code"] = code
    if "credit_limit" in data:
        data["credit_limit"] = quantize_amount(data["credit_limit"] or 0, 2) or Decimal("0")
    await _validate_references(session, customer.company_id, data)
    for key, value in data.items():
        setattr(customer, key, value.strip() if isinstance(value, str) else value)
    customer.updated_by = ctx.user.id
    await session.flush()
    return customer


async def delete_customer(session: AsyncSession, ctx, customer: Customer) -> Customer:
    if customer.is_passage:
        raise CustomerError("Le client de passage ne peut pas être supprimé")
    balance = (await balances(session, customer.company_id, [customer.id])).get(customer.id, Decimal("0"))
    if balance > 0:
        raise CustomerError("Impossible de supprimer un client avec des créances non soldées")
    customer.deleted_at = now_utc()
    customer.is_active = False
    customer.updated_by = ctx.user.id
    await session.flush()
    return customer


async def ensure_passage_customer(session: AsyncSession, company_id: int) -> Customer:
    """Crée (si absente) le client générique « Client de passage » de la société."""
    existing = (
        await session.execute(
            select(Customer).where(
                Customer.company_id == company_id,
                Customer.code == PASSAGE_CUSTOMER_CODE,
                Customer.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    customer = Customer(
        code=PASSAGE_CUSTOMER_CODE,
        company_id=company_id,
        type="individual",
        name="Client de passage",
        credit_limit=Decimal("0"),
        payment_terms_days=0,
        is_passage=True,
        is_active=True,
    )
    session.add(customer)
    await session.flush()
    return customer


# ── Créances calculées depuis le journal ───────────────────────────────────


async def _sum(session: AsyncSession, stmt) -> Decimal:
    value = (await session.execute(stmt)).scalar()
    return _money(value)


def _invoice_scope(company_id: int, customer_ids: list[int]):
    return (
        Invoice.company_id == company_id,
        Invoice.customer_id.in_(customer_ids),
        Invoice.deleted_at.is_(None),
        Invoice.status.notin_(INACTIVE_INVOICE_STATUSES),
    )


async def balances(session: AsyncSession, company_id: int, customer_ids: list[int]) -> dict[int, Decimal]:
    """Solde dû par client = factures - paiements - avoirs - acomptes."""
    ids = [int(customer_id) for customer_id in customer_ids]
    if not ids:
        return {}

    invoice_rows = (
        await session.execute(
            select(Invoice.customer_id, func.coalesce(func.sum(Invoice.total_amount), 0))
            .where(*_invoice_scope(company_id, ids))
            .group_by(Invoice.customer_id)
        )
    ).all()
    payment_rows = (
        await session.execute(
            select(InvoicePayment.customer_id, func.coalesce(func.sum(InvoicePayment.amount), 0))
            .where(
                InvoicePayment.company_id == company_id,
                InvoicePayment.customer_id.in_(ids),
                InvoicePayment.deleted_at.is_(None),
            )
            .group_by(InvoicePayment.customer_id)
        )
    ).all()
    credit_rows = (
        await session.execute(
            select(CustomerCreditNote.customer_id, func.coalesce(func.sum(CustomerCreditNote.amount), 0))
            .where(
                CustomerCreditNote.company_id == company_id,
                CustomerCreditNote.customer_id.in_(ids),
                CustomerCreditNote.deleted_at.is_(None),
                CustomerCreditNote.status != "cancelled",
            )
            .group_by(CustomerCreditNote.customer_id)
        )
    ).all()
    deposit_rows = (
        await session.execute(
            select(CustomerDeposit.customer_id, func.coalesce(func.sum(CustomerDeposit.amount), 0))
            .where(
                CustomerDeposit.company_id == company_id,
                CustomerDeposit.customer_id.in_(ids),
                CustomerDeposit.deleted_at.is_(None),
                CustomerDeposit.status != "refunded",
            )
            .group_by(CustomerDeposit.customer_id)
        )
    ).all()

    result: dict[int, Decimal] = {customer_id: Decimal("0") for customer_id in ids}
    for customer_id, total in invoice_rows:
        result[int(customer_id)] += _money(total)
    for customer_id, total in payment_rows:
        result[int(customer_id)] -= _money(total)
    for customer_id, total in credit_rows:
        result[int(customer_id)] -= _money(total)
    for customer_id, total in deposit_rows:
        result[int(customer_id)] -= _money(total)
    return result


async def customer_balance(session: AsyncSession, customer: Customer) -> Decimal:
    return (await balances(session, customer.company_id, [customer.id])).get(customer.id, Decimal("0"))


async def invoice_journal_state(session: AsyncSession, invoice: Invoice) -> tuple[Decimal, Decimal, Decimal]:
    """État d'une facture recalculé depuis le journal : (payé, avoirs, restant dû).

    Source de vérité : `invoice_payments` (paiements et écritures inverses
    négatives) et `customer_credit_notes`. `paid_amount` / `remaining_amount`
    ne sont qu'un cache de ce calcul.
    """
    paid = await _sum(
        session,
        select(func.coalesce(func.sum(InvoicePayment.amount), 0)).where(
            InvoicePayment.invoice_id == invoice.id,
            InvoicePayment.deleted_at.is_(None),
        ),
    )
    credited = await _sum(
        session,
        select(func.coalesce(func.sum(CustomerCreditNote.amount), 0)).where(
            CustomerCreditNote.invoice_id == invoice.id,
            CustomerCreditNote.deleted_at.is_(None),
            CustomerCreditNote.status != "cancelled",
        ),
    )
    remaining = max(Decimal("0"), _money(invoice.total_amount) - paid - credited)
    return paid, credited, remaining


async def _invoice_remaining(session: AsyncSession, invoice: Invoice) -> Decimal:
    """Restant dû d'une facture, recalculé depuis les paiements et avoirs affectés."""
    return (await invoice_journal_state(session, invoice))[2]


async def recompute_invoice_cache(session: AsyncSession, invoice: Invoice) -> Invoice:
    """Réaligne le cache payé/restant/statut sur le journal (et flush).

    À appeler après toute écriture au journal qui n'est pas un paiement via
    `record_payment()` (avoir, écriture inverse insérée directement).
    """
    paid, credited, remaining = await invoice_journal_state(session, invoice)
    invoice.paid_amount = paid
    invoice.remaining_amount = remaining
    if invoice.status not in INACTIVE_INVOICE_STATUSES:
        if remaining <= 0:
            invoice.status = "paid"
        elif paid > 0 or credited > 0:
            invoice.status = "partially_paid"
        else:
            invoice.status = "issued"
    await session.flush()
    return invoice


async def _lock_invoice(session: AsyncSession, company_id: int, invoice_id: int) -> Invoice | None:
    """Verrouille la facture (`SELECT … FOR UPDATE`) avant de lire son restant.

    Sérialise deux paiements concurrents sur la même facture : le second attend
    le commit du premier, puis recalcule le restant depuis le journal.
    """
    stmt = (
        select(Invoice)
        .where(Invoice.id == invoice_id, Invoice.company_id == company_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def lock_customer(session: AsyncSession, company_id: int, customer_id: int) -> Customer | None:
    """Verrouille la ligne client (SELECT … FOR UPDATE) pour sérialiser le crédit."""
    stmt = (
        select(Customer)
        .where(
            Customer.id == customer_id,
            Customer.company_id == company_id,
            Customer.deleted_at.is_(None),
        )
        .with_for_update()
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def record_receivable(session: AsyncSession, ctx, customer_id: int, payload) -> Invoice:
    """Écrit une créance (facture à crédit) sous verrou client, dans la transaction courante.

    Le verrou `FOR UPDATE` et la vérification du plafond précèdent l'INSERT :
    deux créances concurrentes ne peuvent pas dépasser le plafond ensemble.
    """
    company_id = _company(ctx)
    customer = await lock_customer(session, company_id, customer_id)
    if customer is None:
        raise CustomerError("Client introuvable")
    if customer.is_passage:
        raise CustomerError("Le client de passage ne peut pas acheter à crédit")
    amount = quantize_amount(payload.amount, 2) or Decimal("0")
    if amount <= 0:
        raise CustomerError("Le montant de la créance doit être positif")

    balance = await customer_balance(session, customer)
    limit = _money(customer.credit_limit)
    if balance + amount > limit:
        raise CustomerError(f"Plafond de crédit dépassé : solde {balance} + {amount} > limite {limit}")

    issued_at = now_utc()
    due_date = payload.due_date or issued_at + timedelta(days=customer.payment_terms_days or 0)
    invoice = Invoice(
        code=(payload.code or f"CR-{uuid.uuid4().hex[:12].upper()}").strip().upper(),
        customer_id=customer.id,
        company_id=company_id,
        site_id=ctx.site_id,
        invoice_type="sales",
        status="issued",
        issue_date=issued_at,
        due_date=due_date,
        notes=payload.notes,
        subtotal=amount,
        tax_total=Decimal("0"),
        total_amount=amount,
        paid_amount=Decimal("0"),
        remaining_amount=amount,
        created_by=ctx.user.id,
    )
    session.add(invoice)
    await session.flush()
    return invoice


async def check_credit_limit(session: AsyncSession, ctx, customer: Customer, amount: Decimal) -> Decimal:
    """Service dédié (POS plus tard) : refuse une vente à crédit au-delà du plafond.

    Retourne le solde courant. Lève `CustomerError` si la limite serait dépassée.
    """
    requested = _money(amount)
    if requested <= 0:
        return await customer_balance(session, customer)
    if customer.is_passage:
        raise CustomerError("Le client de passage ne peut pas acheter à crédit")
    balance = await customer_balance(session, customer)
    limit = _money(customer.credit_limit)
    if balance + requested > limit:
        raise CustomerError(f"Plafond de crédit dépassé : solde {balance} + {requested} > limite {limit}")
    return balance


async def record_payment(session: AsyncSession, ctx, customer: Customer, payload) -> dict[str, Any]:
    """Enregistre un paiement (partiel) et l'affecte aux factures.

    Sans `is_deposit`, le montant affecté doit couvrir exactement le paiement et
    chaque affectation ne peut pas dépasser le restant dû. Avec `is_deposit`,
    le surplus devient un acompte client.
    """
    company_id = _company(ctx)
    amount = quantize_amount(payload.amount, 2) or Decimal("0")
    if amount <= 0:
        raise CustomerError("Le montant du paiement doit être positif")
    allocations = payload.allocations or []
    allocated = sum((quantize_amount(item.amount, 2) or Decimal("0") for item in allocations), Decimal("0"))
    if allocated > amount:
        raise CustomerError("La somme des affectations dépasse le montant du paiement")
    if not payload.is_deposit:
        if not allocations:
            raise CustomerError("Un paiement doit être affecté à au moins une facture")
        if allocated != amount:
            raise CustomerError("Le paiement doit être entièrement affecté aux factures")

    payment_date = payload.payment_date or now_utc()
    seen: dict[int, Decimal] = {}
    locked: dict[int, Invoice] = {}
    journal_paid: dict[int, Decimal] = {}
    planned: list[tuple[Invoice, Decimal]] = []
    for item in allocations:
        invoice = locked.get(item.invoice_id) or await _lock_invoice(session, company_id, item.invoice_id)
        locked[item.invoice_id] = invoice
        if (
            invoice is None
            or invoice.customer_id != customer.id
            or invoice.deleted_at is not None
            or invoice.status in INACTIVE_INVOICE_STATUSES
        ):
            raise CustomerError("Facture introuvable pour ce client")
        remaining = seen.get(invoice.id)
        if remaining is None:
            paid, _credited, remaining = await invoice_journal_state(session, invoice)
            journal_paid[invoice.id] = paid
        item_amount = quantize_amount(item.amount, 2) or Decimal("0")
        if item_amount > remaining:
            raise CustomerError(f"Le paiement dépasse le restant dû de la facture {invoice.code} ({remaining})")
        seen[invoice.id] = remaining - item_amount
        planned.append((invoice, item_amount))

    applied: dict[int, Decimal] = {}
    for invoice, item_amount in planned:
        session.add(
            InvoicePayment(
                invoice_id=invoice.id,
                customer_id=customer.id,
                company_id=company_id,
                site_id=invoice.site_id,
                payment_method_id=payload.payment_method_id,
                amount=item_amount,
                reference=payload.reference,
                payment_date=payment_date,
                paid_by_id=ctx.user.id,
                notes=payload.notes,
                created_by=ctx.user.id,
            )
        )
        applied[invoice.id] = applied.get(invoice.id, Decimal("0")) + item_amount
        new_remaining = seen[invoice.id]
        # Cache recalculé depuis le journal, jamais incrémenté depuis une valeur
        # potentiellement périmée : deux paiements concurrents restent cohérents.
        invoice.paid_amount = journal_paid[invoice.id] + applied[invoice.id]
        invoice.remaining_amount = new_remaining
        invoice.status = "paid" if new_remaining <= 0 else "partially_paid"
        if new_remaining <= 0:
            invoice.paid_date = payment_date

    deposit = None
    leftover = amount - allocated
    if payload.is_deposit and leftover > 0:
        deposit = CustomerDeposit(
            customer_id=customer.id,
            company_id=company_id,
            site_id=ctx.site_id,
            reference=f"DEP-{uuid.uuid4().hex[:12].upper()}",
            amount=leftover,
            payment_method_id=payload.payment_method_id,
            status="received",
            received_at=payment_date,
            received_by_id=ctx.user.id,
            created_by=ctx.user.id,
        )
        session.add(deposit)
    await session.flush()
    return {
        "customer_id": customer.id,
        "amount": amount,
        "allocated": allocated,
        "unallocated": leftover,
        "deposit_id": deposit.id if deposit else None,
        "payment_date": payment_date,
    }


# ── Relevé et balance âgée ─────────────────────────────────────────────────


async def statement(
    session: AsyncSession,
    ctx,
    customer: Customer,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    """Relevé client sur une période : factures (débit), paiements/avoirs (crédit)."""
    company_id = _company(ctx)
    start = datetime.combine(date_from, time.min, tzinfo=UTC) if date_from else None
    end = datetime.combine(date_to, time.max, tzinfo=UTC) if date_to else None

    invoice_stmt = select(Invoice).where(
        Invoice.company_id == company_id,
        Invoice.customer_id == customer.id,
        Invoice.deleted_at.is_(None),
        Invoice.status.notin_(INACTIVE_INVOICE_STATUSES),
    )
    if start is not None:
        invoice_stmt = invoice_stmt.where(func.coalesce(Invoice.issue_date, Invoice.created_at) >= start)
    if end is not None:
        invoice_stmt = invoice_stmt.where(func.coalesce(Invoice.issue_date, Invoice.created_at) <= end)
    invoices = list((await session.execute(invoice_stmt.order_by(Invoice.issue_date))).scalars().all())

    payment_stmt = select(InvoicePayment).where(
        InvoicePayment.company_id == company_id,
        InvoicePayment.customer_id == customer.id,
        InvoicePayment.deleted_at.is_(None),
    )
    if start is not None:
        payment_stmt = payment_stmt.where(InvoicePayment.payment_date >= start)
    if end is not None:
        payment_stmt = payment_stmt.where(InvoicePayment.payment_date <= end)
    payments = list((await session.execute(payment_stmt.order_by(InvoicePayment.payment_date))).scalars().all())

    credit_stmt = select(CustomerCreditNote).where(
        CustomerCreditNote.company_id == company_id,
        CustomerCreditNote.customer_id == customer.id,
        CustomerCreditNote.deleted_at.is_(None),
        CustomerCreditNote.status != "cancelled",
    )
    if start is not None:
        credit_stmt = credit_stmt.where(CustomerCreditNote.issued_at >= start)
    if end is not None:
        credit_stmt = credit_stmt.where(CustomerCreditNote.issued_at <= end)
    credits = list((await session.execute(credit_stmt.order_by(CustomerCreditNote.issued_at))).scalars().all())

    entries: list[dict[str, Any]] = []
    for invoice in invoices:
        entries.append(
            {
                "date": invoice.issue_date or invoice.created_at,
                "type": "invoice",
                "reference": invoice.code,
                "debit": _money(invoice.total_amount),
                "credit": Decimal("0"),
            }
        )
    for payment in payments:
        entries.append(
            {
                "date": payment.payment_date,
                "type": "payment",
                "reference": payment.reference or f"PAY-{payment.id}",
                "debit": Decimal("0"),
                "credit": _money(payment.amount),
            }
        )
    for credit in credits:
        entries.append(
            {
                "date": credit.issued_at,
                "type": "credit_note",
                "reference": credit.reference,
                "debit": Decimal("0"),
                "credit": _money(credit.amount),
            }
        )
    entries.sort(key=lambda entry: entry["date"])
    running = Decimal("0")
    for entry in entries:
        running += entry["debit"] - entry["credit"]
        entry["balance"] = running

    total_invoiced = sum((entry["debit"] for entry in entries), Decimal("0"))
    total_paid = sum((entry["credit"] for entry in entries), Decimal("0"))
    return {
        "customer_id": customer.id,
        "customer_code": customer.code,
        "date_from": date_from,
        "date_to": date_to,
        "total_invoiced": _fmt(total_invoiced),
        "total_paid": _fmt(total_paid),
        "balance": _fmt(total_invoiced - total_paid),
        "entries": [
            {
                **entry,
                "debit": _fmt(entry["debit"]),
                "credit": _fmt(entry["credit"]),
                "balance": _fmt(entry["balance"]),
            }
            for entry in entries
        ],
    }


async def customer_invoices(session: AsyncSession, ctx, customer: Customer) -> list[dict[str, Any]]:
    """Factures d'un client avec payé/avoirs/restant calculés depuis le journal."""
    company_id = _company(ctx)
    invoices = list(
        (
            await session.execute(
                select(Invoice)
                .where(*_invoice_scope(company_id, [customer.id]))
                .order_by(Invoice.issue_date.desc(), Invoice.id.desc())
            )
        )
        .scalars()
        .all()
    )
    if not invoices:
        return []
    invoice_ids = [invoice.id for invoice in invoices]
    paid_rows = (
        await session.execute(
            select(InvoicePayment.invoice_id, func.coalesce(func.sum(InvoicePayment.amount), 0))
            .where(InvoicePayment.invoice_id.in_(invoice_ids), InvoicePayment.deleted_at.is_(None))
            .group_by(InvoicePayment.invoice_id)
        )
    ).all()
    paid = {int(invoice_id): _money(total) for invoice_id, total in paid_rows}
    credit_rows = (
        await session.execute(
            select(CustomerCreditNote.invoice_id, func.coalesce(func.sum(CustomerCreditNote.amount), 0))
            .where(
                CustomerCreditNote.invoice_id.in_(invoice_ids),
                CustomerCreditNote.deleted_at.is_(None),
                CustomerCreditNote.status != "cancelled",
            )
            .group_by(CustomerCreditNote.invoice_id)
        )
    ).all()
    credited = {int(invoice_id): _money(total) for invoice_id, total in credit_rows if invoice_id is not None}
    return [
        {
            "id": invoice.id,
            "code": invoice.code,
            "status": invoice.status,
            "issue_date": invoice.issue_date,
            "due_date": invoice.due_date,
            "total_amount": _fmt(invoice.total_amount),
            "paid_amount": _fmt(paid.get(invoice.id, Decimal("0"))),
            "credited_amount": _fmt(credited.get(invoice.id, Decimal("0"))),
            "remaining_amount": _fmt(
                max(
                    Decimal("0"),
                    _money(invoice.total_amount)
                    - paid.get(invoice.id, Decimal("0"))
                    - credited.get(invoice.id, Decimal("0")),
                )
            ),
        }
        for invoice in invoices
    ]


async def customer_payments(session: AsyncSession, ctx, customer: Customer) -> list[dict[str, Any]]:
    """Paiements d'un client (journal append-only), du plus récent au plus ancien."""
    company_id = _company(ctx)
    rows = (
        await session.execute(
            select(InvoicePayment, Invoice.code)
            .join(Invoice, Invoice.id == InvoicePayment.invoice_id)
            .where(
                InvoicePayment.company_id == company_id,
                InvoicePayment.customer_id == customer.id,
                InvoicePayment.deleted_at.is_(None),
            )
            .order_by(InvoicePayment.payment_date.desc(), InvoicePayment.id.desc())
        )
    ).all()
    return [
        {
            "id": payment.id,
            "invoice_id": payment.invoice_id,
            "invoice_code": code,
            "amount": _fmt(payment.amount),
            "payment_date": payment.payment_date,
            "reference": payment.reference,
            "payment_method_id": payment.payment_method_id,
            "notes": payment.notes,
        }
        for payment, code in rows
    ]


async def aging(
    session: AsyncSession,
    ctx,
    *,
    customer_id: int | None = None,
    as_of: date | None = None,
) -> dict[str, Any]:
    """Balance âgée : non échu, 1-30, 31-60, 61-90, +90 jours (calcul depuis le journal)."""
    company_id = _company(ctx)
    today = as_of or date.today()
    stmt = select(Invoice).where(
        Invoice.company_id == company_id,
        Invoice.deleted_at.is_(None),
        Invoice.status.notin_(INACTIVE_INVOICE_STATUSES),
    )
    if customer_id is not None:
        stmt = stmt.where(Invoice.customer_id == customer_id)
    invoices = list((await session.execute(stmt)).scalars().all())
    invoice_ids = [invoice.id for invoice in invoices]
    if not invoice_ids:
        return {
            "as_of": today,
            "buckets": {bucket: Decimal("0") for bucket in BUCKETS},
            "total": Decimal("0"),
            "customers": [],
        }

    paid_rows = (
        await session.execute(
            select(InvoicePayment.invoice_id, func.coalesce(func.sum(InvoicePayment.amount), 0))
            .where(InvoicePayment.invoice_id.in_(invoice_ids), InvoicePayment.deleted_at.is_(None))
            .group_by(InvoicePayment.invoice_id)
        )
    ).all()
    paid = {int(invoice_id): _money(total) for invoice_id, total in paid_rows}
    credit_rows = (
        await session.execute(
            select(CustomerCreditNote.invoice_id, func.coalesce(func.sum(CustomerCreditNote.amount), 0))
            .where(
                CustomerCreditNote.invoice_id.in_(invoice_ids),
                CustomerCreditNote.deleted_at.is_(None),
                CustomerCreditNote.status != "cancelled",
            )
            .group_by(CustomerCreditNote.invoice_id)
        )
    ).all()
    credited = {int(invoice_id): _money(total) for invoice_id, total in credit_rows if invoice_id is not None}
    customer_ids = {invoice.customer_id for invoice in invoices}
    names = {
        customer.id: customer
        for customer in (await session.execute(select(Customer).where(Customer.id.in_(customer_ids)))).scalars()
    }

    totals = {bucket: Decimal("0") for bucket in BUCKETS}
    by_customer: dict[int, dict[str, Any]] = {}
    for invoice in invoices:
        remaining = (
            _money(invoice.total_amount) - paid.get(invoice.id, Decimal("0")) - credited.get(invoice.id, Decimal("0"))
        )
        if remaining <= 0:
            continue
        bucket = _bucket_for(invoice.due_date, today)
        totals[bucket] += remaining
        customer = names.get(invoice.customer_id)
        entry = by_customer.setdefault(
            invoice.customer_id,
            {
                "customer_id": invoice.customer_id,
                "customer_code": customer.code if customer else None,
                "customer_name": customer.name if customer else None,
                **{key: Decimal("0") for key in BUCKETS},
                "total": Decimal("0"),
            },
        )
        entry[bucket] += remaining
        entry["total"] += remaining

    return {
        "as_of": today,
        "buckets": totals,
        "total": sum(totals.values(), Decimal("0")),
        "customers": sorted(by_customer.values(), key=lambda item: item["total"], reverse=True),
    }


def aging_out_payload(result: dict[str, Any]) -> dict[str, Any]:
    """Forme stable pour l'API : noms de champs explicites (bucket_1_30…)."""
    buckets = result["buckets"]
    customers = []
    for entry in result["customers"]:
        row = {
            "customer_id": entry["customer_id"],
            "customer_code": entry["customer_code"],
            "customer_name": entry["customer_name"],
        }
        for bucket, key in _BUCKET_KEYS.items():
            row[key] = _fmt(entry[bucket])
        row["total"] = _fmt(entry["total"])
        customers.append(row)
    totals = {_BUCKET_KEYS[bucket]: _fmt(buckets[bucket]) for bucket in BUCKETS}
    totals["total"] = _fmt(result["total"])
    return {"as_of": result["as_of"], **totals, "customers": customers}
