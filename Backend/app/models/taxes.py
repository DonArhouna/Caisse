from datetime import date

from sqlalchemy import Boolean, Date, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.common import AuditMixin, UUIDPrimaryKeyMixin, unique_active_index


class TaxCode(Base, UUIDPrimaryKeyMixin, AuditMixin):
    """Code de taxe propre à une société (TVA 18 %, exonéré, export…).

    `company_id` scope le code ; `id` est un UUID (identifiant stable exposé à l'API).
    """

    __tablename__ = "tax_codes"

    __table_args__ = (unique_active_index("uq_tax_codes_company_code_active", "company_id", "code"),)

    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    rate: Mapped[float] = mapped_column(Numeric(6, 4), nullable=False)  # taux décimal (0.18 = 18 %)
    account_code: Mapped[str | None] = mapped_column(String(20), nullable=True)  # compte comptable Sage
    validity_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    validity_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_recoverable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)  # TVA récupérable
    type: Mapped[str] = mapped_column(String(20), nullable=False, default="vat")

    company = relationship("Company", back_populates="tax_codes", foreign_keys=[company_id])


class TaxRegime(Base, UUIDPrimaryKeyMixin, AuditMixin):
    """Régime de taxe propre à une société (assujetti, exonéré, export…)."""

    __tablename__ = "tax_regimes"

    __table_args__ = (unique_active_index("uq_tax_regimes_company_code_active", "company_id", "code"),)

    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    default_tax_codes: Mapped[str | None] = mapped_column(String(4000), nullable=True)  # JSON liste de codes
    applies_to_sales: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    applies_to_purchases: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    company = relationship("Company", back_populates="tax_regimes", foreign_keys=[company_id])
