"""Fournisseurs et achats.

Tous les **montants** sont en `Numeric` (jamais de `float`) ; les **quantités**
sont en `Numeric(14, 3)` pour autoriser les unités fractionnaires (kg, litres).
Les documents (bon de commande, réception, facture) portent un statut explicite
validé côté serveur — aucune transition « sauvage » n'est possible.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.common import CommonMixin, now_utc, unique_active_index

PURCHASE_ORDER_STATUSES: tuple[str, ...] = (
    "draft",
    "sent",
    "partially_received",
    "received",
    "cancelled",
)


class Supplier(Base, CommonMixin):
    """Fournisseur : coordonnées, NIF, conditions de paiement, devise, synchro Sage."""

    __tablename__ = "suppliers"

    __table_args__ = (unique_active_index("uq_suppliers_company_code_active", "company_id", "code"),)

    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("sites.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    contact_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    mobile: Mapped[str | None] = mapped_column(String(50), nullable=True)
    address: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    country: Mapped[str | None] = mapped_column(String(100), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # NIF / identifiant fiscal.
    fiscal_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # Compte comptable (export Sage) et banque.
    accounting_account: Mapped[str | None] = mapped_column(String(30), nullable=True)
    bank_account: Mapped[str | None] = mapped_column(String(100), nullable=True)
    currency_code: Mapped[str | None] = mapped_column(String(3), ForeignKey("currencies.code"), nullable=True)
    payment_method_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("payment_methods.id"), nullable=True, index=True
    )
    payment_terms: Mapped[str | None] = mapped_column(String(50), nullable=True)  # libellé (« 30 jours fin de mois »)
    payment_terms_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    tax_regime_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)

    credit_limit: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    outstanding_balance: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    external_id: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    sage_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    sage_sync_status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)
    sage_last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    contacts = relationship("SupplierContact", back_populates="supplier", cascade="all, delete-orphan")
    product_links = relationship("SupplierProduct", back_populates="supplier", cascade="all, delete-orphan")

    @property
    def primary_contact(self) -> "SupplierContact | None":
        return next((contact for contact in self.contacts if contact.is_primary), None)


class SupplierContact(Base, CommonMixin):
    """Contact secondaire d'un fournisseur (commercial, comptabilité…)."""

    __tablename__ = "supplier_contacts"

    supplier_id: Mapped[int] = mapped_column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[str | None] = mapped_column(String(100), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    mobile: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    supplier = relationship("Supplier", back_populates="contacts")


class SupplierProduct(Base, CommonMixin):
    """Article chez un fournisseur : référence, prix d'achat, délai, fournisseur principal."""

    __tablename__ = "supplier_products"

    __table_args__ = (
        unique_active_index("uq_supplier_products_supplier_product_active", "supplier_id", "product_id"),
        Index("ix_supplier_products_company_product", "company_id", "product_id"),
    )

    supplier_id: Mapped[int] = mapped_column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    supplier_reference: Mapped[str | None] = mapped_column(String(50), nullable=True)
    purchase_price: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=Decimal("0"), nullable=False)
    currency_code: Mapped[str | None] = mapped_column(String(3), nullable=True)
    lead_time_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    min_order_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("1"), nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    supplier = relationship("Supplier", back_populates="product_links")
    product = relationship("Product", foreign_keys=[product_id])


class PurchaseOrder(Base, CommonMixin):
    """Bon de commande fournisseur, avec machine à états explicite."""

    __tablename__ = "purchase_orders"

    __table_args__ = (unique_active_index("uq_purchase_orders_company_code_active", "company_id", "code"),)

    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    supplier_id: Mapped[int] = mapped_column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int] = mapped_column(Integer, ForeignKey("sites.id"), nullable=False, index=True)
    warehouse_id: Mapped[int] = mapped_column(Integer, ForeignKey("warehouses.id"), nullable=False, index=True)
    reference: Mapped[str | None] = mapped_column(String(50), nullable=True)  # référence fournisseur
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)

    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    total_tax: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)

    ordered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ordered_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    expected_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)

    supplier = relationship("Supplier", foreign_keys=[supplier_id], backref="purchase_orders")
    warehouse = relationship("Warehouse", foreign_keys=[warehouse_id])
    lines = relationship("PurchaseOrderLine", back_populates="purchase_order", cascade="all, delete-orphan")
    receipts = relationship("PurchaseReceipt", back_populates="purchase_order")


class PurchaseOrderLine(Base, CommonMixin):
    """Ligne de bon de commande."""

    __tablename__ = "purchase_order_lines"

    purchase_order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("purchase_orders.id"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    product_code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    quantity_received: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0"), nullable=False)
    tax_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)

    purchase_order = relationship("PurchaseOrder", back_populates="lines")
    product = relationship("Product", foreign_keys=[product_id])

    @property
    def remaining(self) -> Decimal:
        return Decimal(self.quantity or 0) - Decimal(self.quantity_received or 0)


class PurchaseReceipt(Base, CommonMixin):
    """Réception (partielle ou totale) rattachée à un bon de commande."""

    __tablename__ = "purchase_receipts"

    __table_args__ = (unique_active_index("uq_purchase_receipts_company_code_active", "company_id", "code"),)

    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    purchase_order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("purchase_orders.id"), nullable=False, index=True
    )
    supplier_id: Mapped[int] = mapped_column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int] = mapped_column(Integer, ForeignKey("sites.id"), nullable=False, index=True)
    warehouse_id: Mapped[int] = mapped_column(Integer, ForeignKey("warehouses.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)  # draft, validated, cancelled
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    total_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    total_tax: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)

    purchase_order = relationship("PurchaseOrder", back_populates="receipts")
    supplier = relationship("Supplier", foreign_keys=[supplier_id])
    lines = relationship("PurchaseReceiptLine", back_populates="receipt", cascade="all, delete-orphan")


class PurchaseReceiptLine(Base, CommonMixin):
    """Ligne de réception (quantité attendue/reçue, coût unitaire, lot, péremption)."""

    __tablename__ = "purchase_receipt_lines"

    receipt_id: Mapped[int] = mapped_column(Integer, ForeignKey("purchase_receipts.id"), nullable=False, index=True)
    purchase_order_line_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("purchase_order_lines.id"), nullable=True, index=True
    )
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    product_code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    quantity_expected: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), nullable=False)
    quantity_received: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0"), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    lot_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    receipt = relationship("PurchaseReceipt", back_populates="lines")
    product = relationship("Product", foreign_keys=[product_id])


class SupplierInvoice(Base, CommonMixin):
    """Facture fournisseur (rattachée à une réception), avec reste dû et échéance."""

    __tablename__ = "supplier_invoices"

    __table_args__ = (unique_active_index("uq_supplier_invoices_company_code_active", "company_id", "code"),)

    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    purchase_receipt_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("purchase_receipts.id"), nullable=True, index=True
    )
    supplier_id: Mapped[int] = mapped_column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int] = mapped_column(Integer, ForeignKey("sites.id"), nullable=False, index=True)
    reference: Mapped[str | None] = mapped_column(String(50), nullable=True)  # numéro de facture fournisseur
    status: Mapped[str] = mapped_column(
        String(20), default="draft", nullable=False
    )  # draft, approved, partially_paid, paid, overdue, cancelled
    issue_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    total_tax: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    paid_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    remaining_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)

    supplier = relationship("Supplier", foreign_keys=[supplier_id], backref="supplier_invoices")
    receipt = relationship("PurchaseReceipt", foreign_keys=[purchase_receipt_id])
    lines = relationship("SupplierInvoiceLine", back_populates="invoice", cascade="all, delete-orphan")
    allocations = relationship("SupplierPaymentAllocation", back_populates="invoice")


class SupplierInvoiceLine(Base, CommonMixin):
    """Ligne de facture fournisseur."""

    __tablename__ = "supplier_invoice_lines"

    invoice_id: Mapped[int] = mapped_column(Integer, ForeignKey("supplier_invoices.id"), nullable=False, index=True)
    product_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("products.id"), nullable=True, index=True)
    product_code: Mapped[str | None] = mapped_column(String(30), nullable=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0"), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)

    invoice = relationship("SupplierInvoice", back_populates="lines")


class SupplierPayment(Base, CommonMixin):
    """Paiement fournisseur, partiel possible et affecté à une ou plusieurs factures."""

    __tablename__ = "supplier_payments"

    code: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    supplier_id: Mapped[int] = mapped_column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int] = mapped_column(Integer, ForeignKey("sites.id"), nullable=False, index=True)
    payment_method_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("payment_methods.id"), nullable=True, index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    payment_date: Mapped[date] = mapped_column(Date, default=now_utc, nullable=False)
    paid_by_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    supplier = relationship("Supplier", foreign_keys=[supplier_id])
    allocations = relationship("SupplierPaymentAllocation", back_populates="payment", cascade="all, delete-orphan")


class SupplierPaymentAllocation(Base, CommonMixin):
    """Affectation d'un paiement à une facture (montant partiel autorisé)."""

    __tablename__ = "supplier_payment_allocations"

    payment_id: Mapped[int] = mapped_column(Integer, ForeignKey("supplier_payments.id"), nullable=False, index=True)
    invoice_id: Mapped[int] = mapped_column(Integer, ForeignKey("supplier_invoices.id"), nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    payment = relationship("SupplierPayment", back_populates="allocations")
    invoice = relationship("SupplierInvoice", back_populates="allocations")


class SupplierReturn(Base, CommonMixin):
    """Retour fournisseur : sort du stock et génère un avoir."""

    __tablename__ = "supplier_returns"

    __table_args__ = (unique_active_index("uq_supplier_returns_company_code_active", "company_id", "code"),)

    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    supplier_id: Mapped[int] = mapped_column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int] = mapped_column(Integer, ForeignKey("sites.id"), nullable=False, index=True)
    warehouse_id: Mapped[int] = mapped_column(Integer, ForeignKey("warehouses.id"), nullable=False, index=True)
    purchase_receipt_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("purchase_receipts.id"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)  # draft, validated, cancelled
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    validated_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    credit_note_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("supplier_credit_notes.id"), nullable=True)

    lines = relationship("SupplierReturnLine", back_populates="supplier_return", cascade="all, delete-orphan")
    supplier = relationship("Supplier", foreign_keys=[supplier_id])


class SupplierReturnLine(Base, CommonMixin):
    """Ligne de retour fournisseur."""

    __tablename__ = "supplier_return_lines"

    return_id: Mapped[int] = mapped_column(Integer, ForeignKey("supplier_returns.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=Decimal("0"), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)

    supplier_return = relationship("SupplierReturn", back_populates="lines")


class SupplierCreditNote(Base, CommonMixin):
    """Avoir fournisseur : émis sur retour, imputable sur une facture."""

    __tablename__ = "supplier_credit_notes"

    __table_args__ = (unique_active_index("uq_supplier_credit_notes_company_code_active", "company_id", "code"),)

    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    supplier_id: Mapped[int] = mapped_column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int] = mapped_column(Integer, ForeignKey("sites.id"), nullable=False, index=True)
    supplier_invoice_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("supplier_invoices.id"), nullable=True, index=True
    )
    reference: Mapped[str | None] = mapped_column(String(30), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="issued", nullable=False)  # issued, applied, cancelled
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    issued_by_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)

    supplier = relationship("Supplier", foreign_keys=[supplier_id])
