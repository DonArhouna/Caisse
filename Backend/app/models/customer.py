from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.common import CommonMixin, now_utc, unique_active_index


class Customer(Base, CommonMixin):
    """Client : informations, régime de taxe, paiement par défaut, dette, avoirs."""

    __tablename__ = "customers"

    __table_args__ = (unique_active_index("uq_customers_company_code_active", "company_id", "code"),)

    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)  # code client
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("sites.id"), nullable=True, index=True
    )  # paramètres par site
    type: Mapped[str] = mapped_column(
        String(30), default="individual", nullable=False
    )  # individual, company, government
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    mobile: Mapped[str | None] = mapped_column(String(50), nullable=True)
    address: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    country: Mapped[str | None] = mapped_column(String(100), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    fiscal_id: Mapped[str | None] = mapped_column(String(50), nullable=True)  # NIF/RCCM
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    tax_regime_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    payment_method_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("payment_methods.id"), nullable=True, index=True
    )  # moyen de paiement par défaut
    credit_limit: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    outstanding_balance: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0"), nullable=False
    )  # solde dû
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sage_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    sage_sync_status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)
    sage_last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    company = relationship("Company", backref="customers")
    default_payment_method = relationship("PaymentMethod", foreign_keys=[payment_method_id], backref="customers")
    sales = relationship("Sale", back_populates="customer", viewonly=True)
    invoices = relationship("Invoice", back_populates="customer", viewonly=True)
    proformas = relationship("Proforma", back_populates="customer", viewonly=True)


class CustomerNote(Base, CommonMixin):
    """Note interne sur un client (service, déduction, etc.)."""

    __tablename__ = "customer_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int] = mapped_column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    author_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    content: Mapped[str] = mapped_column(String(2000), nullable=False)
    is_internal: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    author = relationship("User", foreign_keys=[author_id])


class CustomerCreditNote(Base, CommonMixin):
    """Note de crédit / avoir client."""

    __tablename__ = "customer_credit_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int] = mapped_column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int] = mapped_column(Integer, ForeignKey("sites.id"), nullable=False, index=True)
    reference: Mapped[str] = mapped_column(String(30), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="issued", nullable=False)  # issued, applied, cancelled
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    issued_by_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    invoice_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("invoices.id"), nullable=True, index=True)

    issued_by = relationship("User", foreign_keys=[issued_by_id])


class CustomerDeposit(Base, CommonMixin):
    """Dépôt / acompte client."""

    __tablename__ = "customer_deposits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int] = mapped_column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int] = mapped_column(Integer, ForeignKey("sites.id"), nullable=False, index=True)
    reference: Mapped[str] = mapped_column(String(30), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    payment_method_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("payment_methods.id"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(20), default="received", nullable=False)  # received, applied, refunded
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    received_by_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)

    received_by = relationship("User", foreign_keys=[received_by_id])
