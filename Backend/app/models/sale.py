from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.common import CommonMixin, now_utc, unique_active_index


class Sale(Base, CommonMixin):
    """Vente / ticket POS : lignes, PV, taxes, moyen(s) de paiement, caisse, dépôt, client."""

    __tablename__ = "sales"

    __table_args__ = (unique_active_index("uq_sales_company_code_active", "company_id", "code"),)

    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)  # numéro de ticket
    cash_session_id: Mapped[int] = mapped_column(Integer, ForeignKey("cash_sessions.id"), nullable=False, index=True)
    cash_register_id: Mapped[int] = mapped_column(Integer, ForeignKey("cash_registers.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int] = mapped_column(Integer, ForeignKey("sites.id"), nullable=False, index=True)
    warehouse_id: Mapped[int] = mapped_column(Integer, ForeignKey("warehouses.id"), nullable=False, index=True)
    customer_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("customers.id"), nullable=True, index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)  # caissier
    payment_method_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("payment_methods.id"), nullable=True, index=True
    )  # moyen principal si unique
    status: Mapped[str] = mapped_column(
        String(20), default="completed", nullable=False
    )  # completed, voided, refunded, pending
    sale_type: Mapped[str] = mapped_column(
        String(30), default="point_of_sale", nullable=False
    )  # point_of_sale, invoice, proforma, quote, credit_note
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    tax_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    total_paid: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    total_change: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    voided_by_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    voided_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at_pos: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    cash_session = relationship("CashSession", back_populates="sales")
    cash_register = relationship("CashRegister", backref="sales")
    company = relationship("Company", backref="sales")
    site = relationship("Site", backref="sales")
    warehouse = relationship("Warehouse", backref="sales")
    customer = relationship("Customer", back_populates="sales")
    user = relationship("User", foreign_keys=[user_id], backref="sales")
    lines = relationship("SaleLine", back_populates="sale", cascade="all, delete-orphan")
    payments = relationship("SalePayment", back_populates="sale", cascade="all, delete-orphan")


class SaleLine(Base, CommonMixin):
    """Ligne de vente : produit, quantité, prix unitaire, remise, taxe(s), total."""

    __tablename__ = "sale_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sale_id: Mapped[int] = mapped_column(Integer, ForeignKey("sales.id"), nullable=False, index=True)
    product_code: Mapped[str] = mapped_column(
        String(30), nullable=False, index=True
    )  # code produit (champ métier, dénormalisé)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False
    )  # prix unitaire hors taxe (ou TTC selon config)
    discount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0"), nullable=False
    )  # montant de remise ligne
    discount_percent: Mapped[Decimal] = mapped_column(
        Numeric(6, 4), default=Decimal("0"), nullable=False
    )  # pour affichage
    tax_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), default=Decimal("0"), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    warehouse_id: Mapped[int] = mapped_column(Integer, ForeignKey("warehouses.id"), nullable=False)

    sale = relationship("Sale", back_populates="lines")
    product = relationship("Product", foreign_keys=[product_id], backref="sale_lines")


class SalePayment(Base, CommonMixin):
    """Paiements d'une vente : ventilation par moyen, référence transaction, change."""

    __tablename__ = "sale_payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sale_id: Mapped[int] = mapped_column(Integer, ForeignKey("sales.id"), nullable=False, index=True)
    payment_method_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("payment_methods.id"), nullable=False, index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)  # numéro transaction carte, etc.
    change: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0"), nullable=False
    )  # pour paiement espèces si montant donné > total
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    sale = relationship("Sale", back_populates="payments")


class Invoice(Base, CommonMixin):
    """Facture client : numérotation séquentielle, lignes, taxes, paiement, états, avoirs, annulation."""

    __tablename__ = "invoices"

    __table_args__ = (unique_active_index("uq_invoices_company_code_active", "company_id", "code"),)

    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)  # numéro facture (série)
    customer_id: Mapped[int] = mapped_column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int] = mapped_column(Integer, ForeignKey("sites.id"), nullable=False, index=True)
    invoice_type: Mapped[str] = mapped_column(
        String(30), default="sales", nullable=False
    )  # sales, proforma, debit_note
    status: Mapped[str] = mapped_column(
        String(20), default="draft", nullable=False
    )  # draft, issued, paid, partially_paid, overdue, cancelled, voided
    issue_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    tax_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    paid_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    remaining_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    payment_method_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("payment_methods.id"), nullable=True, index=True
    )
    sage_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    sage_sync_status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)
    sage_last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    voided_by_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    voided_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)

    customer = relationship("Customer", back_populates="invoices")
    company = relationship("Company", backref="invoices")
    site = relationship("Site", backref="invoices")
    lines = relationship("InvoiceLine", back_populates="invoice", cascade="all, delete-orphan")
    payments = relationship("InvoicePayment", back_populates="invoice", cascade="all, delete-orphan")
    credit_notes_applied = relationship(
        "CustomerCreditNote",
        primaryjoin="and_(CustomerCreditNote.status=='applied', foreign(CustomerCreditNote.invoice_id)==Invoice.id)",
        viewonly=True,
    )


class InvoiceLine(Base, CommonMixin):
    """Lignes de facture : produit/service, quantité, prix, remise, taxe(s), total."""

    __tablename__ = "invoice_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[int] = mapped_column(Integer, ForeignKey("invoices.id"), nullable=False, index=True)
    product_code: Mapped[str] = mapped_column(
        String(30), nullable=False, index=True
    )  # code produit (champ métier, dénormalisé)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    discount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    discount_percent: Mapped[Decimal] = mapped_column(Numeric(6, 4), default=Decimal("0"), nullable=False)
    tax_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), default=Decimal("0"), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)

    invoice = relationship("Invoice", back_populates="lines")
    product = relationship("Product", foreign_keys=[product_id], backref="invoice_lines")


class InvoicePayment(Base, CommonMixin):
    """Paiements facture client."""

    __tablename__ = "invoice_payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[int] = mapped_column(Integer, ForeignKey("invoices.id"), nullable=False, index=True)
    customer_id: Mapped[int] = mapped_column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int] = mapped_column(Integer, ForeignKey("sites.id"), nullable=False, index=True)
    payment_method_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("payment_methods.id"), nullable=True, index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    payment_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    paid_by_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    paid_by = relationship("User", foreign_keys=[paid_by_id])
    invoice = relationship("Invoice", back_populates="payments")


class Proforma(Base, CommonMixin):
    """Proforma / devis : lignes, montants, évolution vers facture."""

    __tablename__ = "proformas"

    __table_args__ = (unique_active_index("uq_proformas_company_code_active", "company_id", "code"),)

    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    customer_id: Mapped[int] = mapped_column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int] = mapped_column(Integer, ForeignKey("sites.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(20), default="draft", nullable=False
    )  # draft, sent, accepted, converted_to_invoice
    issue_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    tax_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    converted_to_invoice_code: Mapped[str | None] = mapped_column(String(30), nullable=True)
    lines = relationship("ProformaLine", back_populates="proforma", cascade="all, delete-orphan")

    customer = relationship("Customer", back_populates="proformas")
    company = relationship("Company", backref="proformas")


class ProformaLine(Base, CommonMixin):
    """Lignes de proforma."""

    __tablename__ = "proforma_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    proforma_id: Mapped[int] = mapped_column(Integer, ForeignKey("proformas.id"), nullable=False, index=True)
    product_code: Mapped[str] = mapped_column(
        String(30), nullable=False, index=True
    )  # code produit (champ métier, dénormalisé)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    discount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    discount_percent: Mapped[Decimal] = mapped_column(Numeric(6, 4), default=Decimal("0"), nullable=False)
    tax_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), default=Decimal("0"), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)

    proforma = relationship("Proforma", back_populates="lines")
    product = relationship("Product", foreign_keys=[product_id], backref="proforma_lines")
