from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.common import CommonMixin, now_utc, unique_active_index


class CashSession(Base, CommonMixin):
    """Session de caisse : ouverture/fermeture, solde, écarts, ventilation paiements."""

    __tablename__ = "cash_sessions"

    __table_args__ = (unique_active_index("uq_cash_sessions_company_code_active", "company_id", "code"),)

    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    cash_register_id: Mapped[int] = mapped_column(Integer, ForeignKey("cash_registers.id"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int] = mapped_column(Integer, ForeignKey("sites.id"), nullable=False, index=True)
    opening_balance_expected: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    opening_balance_actual: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    closing_balance_expected: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    closing_balance_actual: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    cash_difference: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="opened", nullable=False)  # opened, closed
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, server_default=func.now(), nullable=False
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    cash_register = relationship("CashRegister", backref="sessions")
    user = relationship("User", foreign_keys=[user_id], backref="cash_sessions")
    company = relationship("Company", backref="cash_sessions")
    site = relationship("Site", backref="cash_sessions")
    payments = relationship("CashPayment", back_populates="session", cascade="all, delete-orphan")
    sales = relationship("Sale", back_populates="cash_session", viewonly=True)


class CashPayment(Base, CommonMixin):
    """Lignes de ventilation de paiement dans une session de caisse."""

    __tablename__ = "cash_payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(Integer, ForeignKey("cash_sessions.id"), nullable=False, index=True)
    payment_method_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("payment_methods.id"), nullable=False, index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)  # numéro de transaction, récépissé, etc.
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    session = relationship("CashSession", back_populates="payments")
    payment_method: Mapped[str] = mapped_column(String(20), nullable=False)  # redondance légère pour lecture rapide


class CashClosingReport(Base, CommonMixin):
    """Rapport de clôture (récapitulatif, export PDF/Z) lié à une session."""

    __tablename__ = "cash_closing_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(Integer, ForeignKey("cash_sessions.id"), nullable=False, index=True)
    report_type: Mapped[str] = mapped_column(String(30), nullable=False)  # summary, z_report, detailed
    report_data: Mapped[str | None] = mapped_column(String(10000), nullable=True)  # JSON/repré
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)  # chemin fichier PDF généré
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    generated_by_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)

    generated_by = relationship("User", foreign_keys=[generated_by_id])
