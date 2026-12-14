from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.common import CommonMixin, now_utc, unique_active_index


class CashSession(Base, CommonMixin):
    """Session de caisse : ouverture/fermeture, solde, écarts, ventilation paiements.

    Une seule session ouverte par caisse : garanti par l'index unique partiel
    `uq_cash_sessions_register_open` (pas seulement par le code applicatif).
    Une session fermée est immuable (trigger `cash_sessions_immutable`).
    """

    __tablename__ = "cash_sessions"

    __table_args__ = (
        unique_active_index("uq_cash_sessions_company_code_active", "company_id", "code"),
        Index(
            "uq_cash_sessions_register_open",
            "cash_register_id",
            unique=True,
            postgresql_where=text("status = 'open' AND deleted_at IS NULL"),
        ),
    )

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
    closing_comment: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), default="open", server_default=text("'open'"), nullable=False
    )  # open, closed
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, server_default=func.now(), nullable=False
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True, index=True)

    cash_register = relationship("CashRegister", backref="sessions")
    user = relationship("User", foreign_keys=[user_id], backref="cash_sessions")
    closed_by = relationship("User", foreign_keys=[closed_by_id])
    company = relationship("Company", backref="cash_sessions")
    site = relationship("Site", backref="cash_sessions")
    payments = relationship("CashPayment", back_populates="session", cascade="all, delete-orphan")
    movements = relationship("CashMovement", back_populates="session", cascade="all, delete-orphan")
    sales = relationship("Sale", back_populates="cash_session", viewonly=True)


class CashPayment(Base, CommonMixin):
    """Encaissements d'une session (journal append-only).

    Les ventes de la phase 5 inséreront ces lignes ; les tests les insèrent
    directement. Un remboursement espèces est une ligne négative avec un moyen
    de paiement `is_cash`.
    """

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


class CashMovement(Base, CommonMixin):
    """Mouvement de caisse : entrée (apport) ou sortie (dépense, retrait).

    Journal append-only : correction par écriture inverse, jamais par UPDATE.
    """

    __tablename__ = "cash_movements"

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_cash_movements_amount_positive"),
        CheckConstraint("movement_type IN ('in', 'out')", name="ck_cash_movements_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(Integer, ForeignKey("cash_sessions.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int] = mapped_column(Integer, ForeignKey("sites.id"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    movement_type: Mapped[str] = mapped_column(String(10), nullable=False)  # in, out
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)

    session = relationship("CashSession", back_populates="movements")
    user = relationship("User", foreign_keys=[user_id])


class CashZReport(Base, CommonMixin):
    """Rapport Z figé, un par session (append-only).

    Tous les totaux sont recopiés au moment de la fermeture : le PDF est rendu
    depuis cet enregistrement, jamais depuis un recalcul.
    """

    __tablename__ = "cash_z_reports"

    __table_args__ = (
        UniqueConstraint("session_id", name="uq_cash_z_reports_session"),
        UniqueConstraint("company_id", "number", name="uq_cash_z_reports_company_number"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(Integer, ForeignKey("cash_sessions.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int] = mapped_column(Integer, ForeignKey("sites.id"), nullable=False, index=True)
    cash_register_id: Mapped[int] = mapped_column(Integer, ForeignKey("cash_registers.id"), nullable=False)
    cashier_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    closed_by_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    number: Mapped[str] = mapped_column(String(30), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    closed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    opening_balance: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    theoretical_cash: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    counted_cash: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    difference: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    payments_cash: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    payments_card: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    payments_mobile: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    payments_cheque: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    payments_credit: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    total_in: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    total_out: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    total_refund: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    comment: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    breakdown_json: Mapped[str | None] = mapped_column(String(4000), nullable=True)

    session = relationship("CashSession", backref="z_report")
    cashier = relationship("User", foreign_keys=[cashier_id])
    closed_by = relationship("User", foreign_keys=[closed_by_id])


class CashClosingReport(Base, CommonMixin):
    """Ancien récapitulatif de clôture (conservé pour compatibilité de schéma)."""

    __tablename__ = "cash_closing_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(Integer, ForeignKey("cash_sessions.id"), nullable=False, index=True)
    report_type: Mapped[str] = mapped_column(String(30), nullable=False)  # summary, z_report, detailed
    report_data: Mapped[str | None] = mapped_column(String(10000), nullable=True)  # JSON/repré
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)  # chemin fichier PDF généré
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    generated_by_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)

    generated_by = relationship("User", foreign_keys=[generated_by_id])
