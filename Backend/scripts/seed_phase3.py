"""Seed achats / stock pour les environnements de dev (idempotent).

Crée (si absent) un article, un fournisseur, un bon de commande, une réception
validée (stock + CMUP), une facture et un paiement, pour la société `DEMO`.
"""

import asyncio
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.core.database import session_factory
from app.models.organization import Company, Site, Warehouse
from app.models.product import Product
from app.models.stock import StockLevel
from app.models.supplier import PurchaseOrder, Supplier, SupplierInvoice
from app.models.users import User
from app.services import purchasing

_CONTEXT_CLASSES = {"Ctx"}


class Ctx:
    """Contexte minimal (utilisateur + société + site) pour les services."""

    def __init__(self, user, company_id: int, site_id: int):
        self.user = user
        self.company_id = company_id
        self.site_id = site_id
        self.is_superuser = user.is_superuser
        self.permissions = set()


class _Line:
    def __init__(self, product_id, quantity, unit_price, tax_rate, description=None):
        self.product_id = product_id
        self.quantity = Decimal(quantity)
        self.unit_price = Decimal(unit_price)
        self.tax_rate = Decimal(tax_rate)
        self.description = description


class _OrderIn:
    def __init__(self, supplier_id, warehouse_id, lines, reference=None, expected_at=None):
        self.supplier_id = supplier_id
        self.warehouse_id = warehouse_id
        self.lines = lines
        self.reference = reference
        self.expected_at = expected_at
        self.notes = "Seed démo"


class _ReceiptLine:
    def __init__(self, purchase_order_line_id, quantity_received):
        self.purchase_order_line_id = purchase_order_line_id
        self.quantity_received = Decimal(quantity_received)


class _ReceiptIn:
    def __init__(self, lines, notes=None):
        self.lines = lines
        self.notes = notes


class _InvoiceIn:
    def __init__(self, reference, issue_date, due_date, lines=None):
        self.reference = reference
        self.issue_date = issue_date
        self.due_date = due_date
        self.notes = None
        self.lines = lines


class _Allocation:
    def __init__(self, invoice_id, amount):
        self.invoice_id = invoice_id
        self.amount = Decimal(amount)


class _PaymentIn:
    def __init__(self, supplier_id, amount, allocations, reference="VIR-DEMO"):
        self.supplier_id = supplier_id
        self.amount = Decimal(amount)
        self.reference = reference
        self.payment_date = date.today()
        self.payment_method_id = None
        self.notes = None
        self.allocations = allocations


async def _first(session, model, *where, order_by=None):
    stmt = select(model).where(*where)
    if order_by is not None:
        stmt = stmt.order_by(order_by)
    return (await session.execute(stmt.limit(1))).scalar_one_or_none()


async def main() -> None:
    async with session_factory()() as session:
        company = await _first(session, Company, Company.code == "DEMO")
        if company is None:
            print("Société DEMO introuvable : lancez d'abord le seed de départ.")
            return

        site = await _first(session, Site, Site.company_id == company.id)
        if site is None:
            print("Aucun site pour DEMO : alimenter les achats impossible.")
            return
        warehouse = await _first(session, Warehouse, Warehouse.site_id == site.id)
        if warehouse is None:
            print("Aucun dépôt pour le site : alimenter les achats impossible.")
            return
        admin = await _first(session, User, User.is_superuser.is_(True))
        if admin is None:
            print("Aucun super-administrateur : alimenter les achats impossible.")
            return

        ctx = Ctx(admin, company.id, site.id)

        article = await _first(session, Product, Product.company_id == company.id, Product.code == "SCHIT-BIO")
        if article is None:
            article = Product(
                code="SCHIT-BIO",
                company_id=company.id,
                name="Sachet de chaux biodegradable 25 kg",
                purchase_price=Decimal("4500"),
                sale_price=Decimal("9900"),
                is_active=True,
            )
            session.add(article)
            await session.flush()
            print(f"Article créé : {article.code} (id={article.id})")

        supplier = await _first(session, Supplier, Supplier.company_id == company.id, Supplier.code == "SGS-BIO")
        if supplier is None:
            supplier = Supplier(
                code="SGS-BIO",
                company_id=company.id,
                name="SGS Distribution S.A.",
                email="achats@sgs-distrib.example",
                fiscal_id="NIF-2026-0001",
                payment_terms="30 jours",
                payment_terms_days=30,
                credit_limit=Decimal("500000"),
            )
            session.add(supplier)
            await session.flush()
            print(f"Fournisseur créé : {supplier.code} (id={supplier.id})")

        level = await _first(
            session,
            StockLevel,
            StockLevel.company_id == company.id,
            StockLevel.product_id == article.id,
            StockLevel.warehouse_id == warehouse.id,
        )
        if level is None:
            session.add(
                StockLevel(
                    company_id=company.id,
                    site_id=site.id,
                    product_id=article.id,
                    warehouse_id=warehouse.id,
                    quantity=Decimal("0"),
                    average_cost=Decimal("0"),
                )
            )
            await session.flush()

        order = await _first(
            session,
            PurchaseOrder,
            PurchaseOrder.company_id == company.id,
            PurchaseOrder.supplier_id == supplier.id,
            PurchaseOrder.warehouse_id == warehouse.id,
        )

        validated = None
        if order is not None and order.status in {"draft", "sent"}:
            order = await purchasing.recompute_order_status(session, order)

        if validated is None:
            if order is None:
                order = await purchasing.create_purchase_order(
                    session,
                    ctx,
                    _OrderIn(
                        supplier.id,
                        warehouse.id,
                        [_Line(article.id, "12", "4500", "18")],
                    ),
                )
                await session.flush()
                print(f"Bon de commande créé : {order.code} (id={order.id}, total={order.total_amount})")
            else:
                print(f"Bon de commande existant conservé : {order.code} ({order.status})")

        if validated is None and order is not None and order.status in {"draft", "sent", "partially_received"}:
            receipt = await purchasing.create_receipt(
                session,
                ctx,
                order,
                _ReceiptIn([_ReceiptLine(order.lines[0].id, "10")], "Livraison de démonstration"),
            )
            await session.flush()
            validated = await purchasing.validate_receipt(session, ctx, receipt)
            print(f"Réception validée : {receipt.code} — stock de {article.code} = {validated.total_quantity}")

        if validated is not None:
            invoice = await _first(
                session,
                SupplierInvoice,
                SupplierInvoice.company_id == company.id,
                SupplierInvoice.supplier_id == supplier.id,
                SupplierInvoice.reference == "FACT-SGS-001",
            )
            if invoice is None:
                invoice = await purchasing.create_invoice_from_receipt(
                    session,
                    ctx,
                    validated,
                    _InvoiceIn(
                        "FACT-SGS-001",
                        date.today(),
                        date.today() + timedelta(days=30),
                    ),
                )
                await session.flush()
                print(f"Facture créée : {invoice.code} — total {invoice.total_amount}")

                payment = await purchasing.create_payment(
                    session,
                    ctx,
                    _PaymentIn(
                        supplier.id,
                        invoice.total_amount,
                        [_Allocation(invoice.id, invoice.total_amount)],
                    ),
                )
                print(f"Paiement enregistré : {payment.code} — solde restant {invoice.remaining_amount}")

        await session.commit()
        print("Seed achats/stock terminé.")


if __name__ == "__main__":
    asyncio.run(main())
